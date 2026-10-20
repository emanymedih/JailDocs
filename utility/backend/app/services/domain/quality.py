"""Project-scoped quality files and reviewable links to UPD registry positions."""

import hashlib
import json
from datetime import date
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from app import schemas as s
from app.db import data_dir
from app.errors import AppError, conflict, not_found, validation
from app.models import (
    Actor,
    Blob,
    ImportComponent,
    MaterialQualityLink,
    PositionExport,
    PositionQualityLink,
    ProcurementDocument,
    ProjectMaterialPosition,
    QualityDocument,
    ReviewEvent,
    Staging,
    UploadEvent,
)
from app.security import require_project_access
from app.storage import MAX_FILE_BYTES, save_blob
from sqlalchemy import select
from sqlalchemy.orm import Session


def position_documents(db: Session, position_ids: list[str]) -> dict[str, list[dict[str, object]]]:
    if not position_ids:
        return {}
    rows = db.execute(
        select(PositionQualityLink, QualityDocument, ImportComponent)
        .join(QualityDocument, QualityDocument.id == PositionQualityLink.quality_document_id)
        .join(ImportComponent, ImportComponent.id == QualityDocument.component_id)
        .where(PositionQualityLink.position_id.in_(position_ids))
    ).all()
    result: dict[str, list[dict[str, object]]] = {position_id: [] for position_id in position_ids}
    for link, document, component in rows:
        result[link.position_id].append(
            {
                "link_id": link.id,
                "quality_document_id": document.id,
                "upload_id": component.upload_event_id,
                "official_title": document.official_title,
                "internal_category": document.internal_category,
                "review_status": document.review_status,
                "relation_scope": link.relation_scope,
                "status": link.status,
                "evidence_basis": link.evidence_basis,
                "row_version": link.row_version,
                "document_version": document.row_version,
                "metadata": metadata_fields(document),
                "metadata_provenance": json.loads(document.provenance_map),
                "validity": quality_validity(document, date.today(), date.today()),
            }
        )
    for documents in result.values():
        documents.sort(key=lambda row: str(row["link_id"]))
    return result


def document_status(documents: list[dict[str, object]]) -> tuple[str, str]:
    if not documents:
        return "no_files", "Нет подтверждающих файлов"
    candidates = sum(row["status"] == "candidate" for row in documents)
    confirmed = sum(row["status"] == "confirmed" for row in documents)
    if candidates:
        return "needs_review", f"На проверке: {candidates}; подтверждено: {confirmed}"
    if not confirmed:
        return "no_files", "Нет подтверждённых применимых файлов"
    return "rules_not_configured", f"Подтверждено: {confirmed}; правила комплектности не заданы"


def attach_document(
    db: Session, actor: Actor, position_id: str, upload_id: str, relation_scope: str = "series"
) -> PositionQualityLink:
    if relation_scope not in {"series", "system", "other"}:
        raise validation("Batch applicability requires a typed supply lot link")
    position = db.get(ProjectMaterialPosition, position_id)
    if position is None:
        raise not_found("Project material position")
    require_project_access(db, actor, position.project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can attach a quality source")
    event = db.get(UploadEvent, upload_id)
    if event is None or event.project_id != position.project_id:
        raise not_found("Upload")
    # A source UPD can never enter the quality package by being attached as a PDF.
    procurement = db.scalar(
        select(ProcurementDocument.id).where(
            ProcurementDocument.project_id == position.project_id,
            ProcurementDocument.blob_id == event.blob_id,
        )
    )
    if procurement is not None:
        raise validation("A procurement source cannot be attached as a quality document")
    component = db.scalar(
        select(ImportComponent).where(
            ImportComponent.project_id == position.project_id,
            ImportComponent.blob_id == event.blob_id,
            ImportComponent.component_key == "whole",
            ImportComponent.kind.in_(("unknown", "quality")),
        )
    )
    if component is None:
        raise not_found("Import component")
    document = db.scalar(
        select(QualityDocument).where(QualityDocument.component_id == component.id)
    )
    if document is None:
        component.kind = "quality"
        document = QualityDocument(
            project_id=position.project_id,
            component_id=component.id,
            blob_id=event.blob_id,
            internal_category="other",
            review_status="needs_review",
        )
        db.add(document)
        db.flush()
    link = db.scalar(
        select(PositionQualityLink).where(
            PositionQualityLink.position_id == position_id,
            PositionQualityLink.quality_document_id == document.id,
            PositionQualityLink.relation_scope == relation_scope,
        )
    )
    if link is None:
        link = PositionQualityLink(
            project_id=position.project_id,
            position_id=position_id,
            quality_document_id=document.id,
            relation_scope=relation_scope,
            status="candidate",
        )
        db.add(link)
    db.commit()
    db.refresh(link)
    return link


def review_position_document(
    db: Session,
    actor: Actor,
    link_id: str,
    expected_version: int,
    official_title: str,
    internal_category: str,
    evidence_basis: str,
) -> PositionQualityLink:
    link = db.get(PositionQualityLink, link_id)
    if link is None:
        raise not_found("Position quality link")
    require_project_access(db, actor, link.project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can confirm applicability")
    if link.row_version != expected_version:
        raise conflict("Quality link version has changed", "VERSION_CONFLICT")
    if link.status == "confirmed":
        raise conflict("Quality link is already confirmed", "VERSION_CONFLICT")
    if not official_title.strip() or not evidence_basis.strip():
        raise validation("A literal title and applicability evidence are required")
    document = db.get(QualityDocument, link.quality_document_id)
    if document is None:
        raise not_found("Quality document")
    if document.review_status == "reviewed" and (
        document.official_title != official_title or document.internal_category != internal_category
    ):
        raise conflict("This source has already been reviewed with different document fields")
    component = db.get(ImportComponent, document.component_id)
    staging = (
        db.scalar(select(Staging).where(Staging.component_id == component.id))
        if component
        else None
    )
    if staging is None:
        raise not_found("Quality staging")
    event = ReviewEvent(
        project_id=link.project_id,
        staging_id=staging.id,
        actor_id=actor.id,
        principal=actor.principal,
        action="position_quality_confirm",
        subject_type="position_quality_link",
        subject_id=link.id,
        accepted_observation_ids_json="[]",
        expected_version=expected_version,
        reason=json.dumps(
            {
                "official_title": official_title,
                "category": internal_category,
                "evidence": evidence_basis,
            },
            ensure_ascii=False,
        ),
    )
    db.add(event)
    db.flush()
    document.official_title = official_title
    document.internal_category = internal_category
    document.review_status = "reviewed"
    if document.title_review_event_id is None:
        document.title_review_event_id = event.id
    document.row_version += 1
    link.status = "confirmed"
    link.evidence_basis = evidence_basis
    link.review_event_id = event.id
    link.row_version += 1
    position = db.get(ProjectMaterialPosition, link.position_id)
    if link.relation_scope == "series" and position and position.material_id:
        material_link = db.scalar(
            select(MaterialQualityLink).where(
                MaterialQualityLink.material_id == position.material_id,
                MaterialQualityLink.quality_document_id == document.id,
                MaterialQualityLink.relation_scope == "series",
            )
        )
        if material_link is None:
            material_link = MaterialQualityLink(
                project_id=link.project_id,
                material_id=position.material_id,
                quality_document_id=document.id,
                relation_scope="series",
                evidence_basis=evidence_basis,
                review_event_id=event.id,
                status="confirmed",
            )
            db.add(material_link)
        else:
            material_link.status = "confirmed"
            material_link.evidence_basis = evidence_basis
            material_link.review_event_id = event.id
            material_link.row_version += 1
    db.commit()
    db.refresh(link)
    return link


def build_position_export(
    db: Session, actor: Actor, position_id: str, include_candidates: bool
) -> PositionExport:
    position = db.get(ProjectMaterialPosition, position_id)
    if position is None:
        raise not_found("Project material position")
    require_project_access(db, actor, position.project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can export quality files")
    statuses = ["confirmed", "candidate"] if include_candidates else ["confirmed"]
    links = db.scalars(
        select(PositionQualityLink)
        .where(
            PositionQualityLink.position_id == position_id,
            PositionQualityLink.status.in_(statuses),
        )
        .order_by(PositionQualityLink.id)
    ).all()
    if not links:
        raise AppError(409, "NO_CONFIRMED_DOCUMENTS", "This position has no selected quality files")
    manifest: dict[str, object] = {
        "position_id": position_id,
        "project_id": position.project_id,
        "include_candidates": include_candidates,
        "files": [],
    }
    records: list[dict[str, object]] = []
    contents: dict[str, bytes] = {}
    total_size = 0
    for link in links:
        document = db.get(QualityDocument, link.quality_document_id)
        component = db.get(ImportComponent, document.component_id) if document else None
        event = db.get(UploadEvent, component.upload_event_id) if component else None
        blob = db.get(Blob, document.blob_id) if document else None
        if not document or not event or not blob or document.project_id != position.project_id:
            raise AppError(500, "BROKEN_SOURCE", "Quality source metadata is incomplete")
        if (
            db.scalar(
                select(ProcurementDocument.id).where(
                    ProcurementDocument.project_id == position.project_id,
                    ProcurementDocument.blob_id == blob.id,
                )
            )
            is not None
        ):
            raise AppError(
                409, "SOURCE_IN_QUALITY_PACKAGE", "Procurement source cannot be exported"
            )
        path = data_dir() / "blobs" / blob.sha256[:2] / blob.sha256 / "content"
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise AppError(500, "BROKEN_BLOB", "Quality source is missing") from exc
        if hashlib.sha256(content).hexdigest() != blob.sha256:
            raise AppError(500, "BROKEN_BLOB", "Quality source failed hash verification")
        safe_name = (
            "".join(
                char if char.isalnum() or char in "._-" else "_"
                for char in Path(event.display_name).name
            )[:120]
            or "document"
        )
        prefix = "candidate" if link.status == "candidate" else "confirmed"
        archive_path = f"{prefix}/{document.id}-{safe_name}"
        if archive_path not in contents:
            total_size += len(content)
            if total_size > MAX_FILE_BYTES:
                raise AppError(413, "EXPORT_TOO_LARGE", "Selected quality package exceeds 100 MiB")
        contents.setdefault(archive_path, content)
        records.append(
            {
                "quality_document_id": document.id,
                "link_id": link.id,
                "link_version": link.row_version,
                "status": link.status,
                "official_title": document.official_title,
                "category": document.internal_category,
                "document_version": document.row_version,
                "relation_scope": link.relation_scope,
                "metadata": metadata_fields(document),
                "filename": archive_path,
                "sha256": blob.sha256,
                "evidence_basis": link.evidence_basis,
            }
        )
    manifest["files"] = records
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in sorted(contents.items()):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, content)
        info = ZipInfo("manifest.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = ZIP_DEFLATED
        archive.writestr(info, manifest_bytes)
    digest, size, _ = save_blob(output.getvalue())
    output_blob = db.scalar(select(Blob).where(Blob.sha256 == digest))
    if output_blob is None:
        output_blob = Blob(sha256=digest, size_bytes=size)
        db.add(output_blob)
        db.flush()
    export = PositionExport(
        project_id=position.project_id,
        position_id=position_id,
        output_blob_id=output_blob.id,
        manifest_json=manifest_bytes.decode(),
    )
    db.add(export)
    db.flush()
    return export


def metadata_fields(document: QualityDocument) -> dict[str, str | None]:
    return {
        name: value.isoformat() if isinstance(value, date) else value
        for name in s.QualityMetadata.model_fields
        for value in [getattr(document, name)]
    }


def quality_validity(document: QualityDocument, start: date, end: date) -> str:
    """Both interval boundaries must be covered; absent bounds remain unknown."""
    if document.valid_from and document.valid_from > start:
        return "future"
    if document.valid_to and document.valid_to < end:
        return "expired"
    if document.valid_from is None or document.valid_to is None:
        return "unknown"
    return "valid"


def quality_review_event(
    db: Session,
    actor: Actor,
    document: QualityDocument,
    action: str,
    subject_type: str,
    subject_id: str,
    expected_version: int,
    reason: str,
) -> ReviewEvent:
    require_project_access(db, actor, document.project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can review quality records")
    staging = db.scalar(select(Staging).where(Staging.component_id == document.component_id))
    if staging is None:
        raise not_found("Quality staging")
    event = ReviewEvent(
        project_id=document.project_id,
        staging_id=staging.id,
        actor_id=actor.id,
        principal=actor.principal,
        action=action,
        subject_type=subject_type,
        subject_id=subject_id,
        accepted_observation_ids_json="[]",
        expected_version=expected_version,
        reason=reason,
    )
    db.add(event)
    db.flush()
    return event


def review_quality_metadata(
    db: Session,
    actor: Actor,
    document_id: str,
    body: s.ReviewQualityMetadata,
) -> dict[str, object]:
    document = db.get(QualityDocument, document_id)
    if document is None:
        raise not_found("Quality document")
    require_project_access(db, actor, document.project_id)
    if document.row_version != body.expected_version:
        raise conflict("Quality document version has changed", "VERSION_CONFLICT")
    event = quality_review_event(
        db,
        actor,
        document,
        "quality_metadata_review",
        "quality_document",
        document.id,
        body.expected_version,
        body.model_dump_json(),
    )
    provenance = json.loads(document.provenance_map)
    for name, value in body.fields.model_dump().items():
        setattr(document, name, value)
        provenance[name] = {
            "review_event_id": event.id,
            "method": "manual",
            "missing_reason": "not_provided" if value is None else None,
        }
    document.provenance_map = json.dumps(provenance, ensure_ascii=False)
    document.row_version += 1
    # Changed scope/dates can affect every previously confirmed position of this source.
    for link in db.scalars(
        select(PositionQualityLink).where(
            PositionQualityLink.quality_document_id == document.id,
            PositionQualityLink.status == "confirmed",
        )
    ):
        link.status = "candidate"
        link.row_version += 1
    for material_link in db.scalars(
        select(MaterialQualityLink).where(
            MaterialQualityLink.quality_document_id == document.id,
            MaterialQualityLink.status == "confirmed",
        )
    ):
        material_link.status = "candidate"
        material_link.row_version += 1
    db.commit()
    return {
        "id": document.id,
        "row_version": document.row_version,
        "metadata": metadata_fields(document),
        "provenance": provenance,
    }


def set_quality_link_status(
    db: Session,
    actor: Actor,
    link_id: str,
    body: s.SetQualityLinkStatus,
) -> PositionQualityLink:
    link = db.get(PositionQualityLink, link_id)
    if link is None:
        raise not_found("Position quality link")
    require_project_access(db, actor, link.project_id)
    if link.row_version != body.expected_version:
        raise conflict("Quality link version has changed", "VERSION_CONFLICT")
    document = db.get(QualityDocument, link.quality_document_id)
    if document is None:
        raise not_found("Quality document")
    event = quality_review_event(
        db,
        actor,
        document,
        "quality_link_status",
        "position_quality_link",
        link.id,
        body.expected_version,
        body.model_dump_json(),
    )
    link.status = body.status
    link.review_event_id = event.id
    link.row_version += 1
    db.commit()
    return link
