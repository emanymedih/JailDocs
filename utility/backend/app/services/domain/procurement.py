"""Procurement parsing and review persistence; REST handlers are transport adapters."""

import hashlib
import json
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.errors import AppError, conflict, not_found, validation
from app.models import (
    Actor,
    Blob,
    ExtractionRun,
    FieldObservation,
    ImportComponent,
    Job,
    Material,
    MaterialMatchCandidate,
    ProcurementDocument,
    ProcurementItem,
    ProjectMaterialPosition,
    ReviewEvent,
    Staging,
    Unit,
    UploadEvent,
    now_utc,
)
from app.security import require_project_access
from app.services.domain.completeness import position_completeness
from app.services.domain.quality import document_status, position_documents
from app.services.procurement import (
    manual_pdf_rows,
    parse_procurement_table,
    suggest_material_matches,
)
from pypdf.errors import PdfReadError
from sqlalchemy import select
from sqlalchemy.orm import Session

UNIT_CODES = {
    "м": "m",
    "метр": "m",
    "метры": "m",
    "шт": "pcs",
    "шт.": "pcs",
    "штука": "pcs",
    "штуки": "pcs",
    "уп": "pack",
    "уп.": "pack",
    "упаковка": "pack",
    "компл": "set",
    "компл.": "set",
    "комплект": "set",
    "кг": "kg",
    "килограмм": "kg",
    "т": "tonne",
    "тонна": "tonne",
    "м2": "m2",
    "м²": "m2",
    "м3": "m3",
    "м³": "m3",
    "л": "l",
    "литр": "l",
}


def parse_document(
    db: Session,
    actor: Actor,
    upload_id: str,
    doc_kind: str,
    content_root: Path,
    manual_rows: list[dict[str, str | int | None]] | None = None,
) -> ProcurementDocument:
    event = db.get(UploadEvent, upload_id)
    if event is None:
        raise not_found("Upload")
    require_project_access(db, actor, event.project_id)
    component = db.scalar(
        select(ImportComponent).where(
            ImportComponent.project_id == event.project_id,
            ImportComponent.blob_id == event.blob_id,
            ImportComponent.kind.in_(("unknown", "procurement")),
            ImportComponent.component_key == "whole",
        )
    )
    if component is None:
        raise not_found("Import component")
    existing = db.scalar(
        select(ProcurementDocument).where(ProcurementDocument.component_id == component.id)
    )
    if existing is not None:
        if existing.doc_kind != doc_kind:
            raise conflict(
                "This source component was already classified as another procurement type",
                "IDEMPOTENCY_CONFLICT",
            )
        if manual_rows is not None:
            previous = db.scalars(
                select(ProcurementItem).where(
                    ProcurementItem.procurement_document_id == existing.id
                )
            ).all()
            by_source = {item.source_row_key: item for item in previous}
            if len(previous) != len(manual_rows) or any(
                (item := by_source.get(f"pdf:p{row['page']}:manual:r{index}")) is None
                or item.raw_name != str(row["name"]).strip()
                or item.line_no != (str(row["line_no"]).strip() if row.get("line_no") else None)
                or item.raw_article != (str(row["article"]).strip() if row.get("article") else None)
                or item.raw_manufacturer
                != (str(row["manufacturer"]).strip() if row.get("manufacturer") else None)
                or item.raw_quantity
                != (str(row["quantity"]).strip() if row.get("quantity") else None)
                or item.raw_unit != (str(row["unit"]).strip() if row.get("unit") else None)
                for index, row in enumerate(manual_rows, start=1)
            ):
                raise conflict(
                    "Manual rows differ from the already imported source", "IDEMPOTENCY_CONFLICT"
                )
        return existing
    blob = db.get(Blob, event.blob_id)
    if blob is None:
        raise not_found("Blob")
    source_path = content_root / "blobs" / blob.sha256[:2] / blob.sha256 / "content"
    try:
        content = source_path.read_bytes()
        if hashlib.sha256(content).hexdigest() != blob.sha256:
            raise AppError(500, "BROKEN_BLOB", "Stored source failed hash verification")
        if manual_rows is None:
            rows = parse_procurement_table(event.display_name, content)
        else:
            if not event.display_name.casefold().endswith(".pdf"):
                raise validation("Manual page rows require a PDF source")
            rows = manual_pdf_rows(content, manual_rows)
    except AppError:
        raise
    except ValueError as exc:
        if "no selectable text" in str(exc):
            raise AppError(
                422, "OCR_REQUIRED", "Scanned UPD requires OCR or manual review"
            ) from exc
        raise AppError(
            422, "PROCUREMENT_PARSE_FAILED", "Procurement table could not be parsed"
        ) from exc
    except (OSError, KeyError, IndexError, PdfReadError) as exc:
        raise AppError(
            422, "PROCUREMENT_PARSE_FAILED", "Procurement table could not be parsed"
        ) from exc

    document = ProcurementDocument(
        project_id=event.project_id,
        component_id=component.id,
        blob_id=blob.id,
        doc_kind=doc_kind,
        extraction_status="parsed",
    )
    component.kind = "procurement"
    db.add(document)
    db.flush()
    job = db.scalar(
        select(Job).where(Job.upload_event_id == upload_id).order_by(Job.created_at.desc()).limit(1)
    )
    if job is None:
        raise not_found("Import job")
    method = "manual" if manual_rows is not None else "deterministic_parser"
    run = ExtractionRun(
        job_id=job.id,
        component_id=component.id,
        method=method,
        parser_or_model="owner_page_rows" if manual_rows is not None else "procurement_table",
        parser_version="1",
        state="completed",
        finished_at=now_utc(),
    )
    db.add(run)
    db.flush()
    staging = db.scalar(select(Staging).where(Staging.component_id == component.id))
    if staging is None:
        staging = Staging(
            project_id=event.project_id,
            upload_event_id=event.id,
            component_id=component.id,
            extraction_run_id=run.id,
            version=1,
            state="needs_review",
        )
        db.add(staging)
    else:
        staging.extraction_run_id = run.id
        staging.version += 1
        staging.state = "needs_review"

    units = {row.code.casefold(): row for row in db.scalars(select(Unit)).all()}
    materials = [
        {
            "id": row.id,
            "name": row.name,
            "article": row.article,
            "manufacturer": row.manufacturer,
            "brand": row.brand,
            "model": row.model,
        }
        for row in db.scalars(
            select(Material).where(
                Material.project_id == event.project_id,
                Material.is_active.is_(True),
                Material.review_status == "reviewed",
            )
        ).all()
    ]
    table_summary: list[dict[str, object]] = []
    all_errors: list[dict[str, str]] = []
    for source in rows:
        errors = list(source.errors)
        unit_code = UNIT_CODES.get((source.raw_unit or "").strip().casefold())
        unit = units.get(unit_code) if unit_code else None
        if source.raw_unit and unit is None and "unit_unrecognized" not in errors:
            errors.append("unit_not_in_catalog")
        quantity_scaled = source.quantity_scaled
        if unit is not None and source.raw_quantity:
            try:
                quantity_value = Decimal(
                    source.raw_quantity.strip().replace(" ", "").replace(",", ".")
                )
                quantity_scale = max(0, -int(quantity_value.normalize().as_tuple().exponent))
            except InvalidOperation:
                quantity_scale = 0
            if quantity_scale > unit.allowed_scale:
                errors.append("quantity_precision_exceeds_unit")
                quantity_scaled = None
        item = ProcurementItem(
            procurement_document_id=document.id,
            source_row_key=source.source_row_key,
            line_no=source.line_no,
            raw_name=source.raw_name,
            raw_article=source.raw_article,
            raw_manufacturer=source.raw_manufacturer,
            quantity_scaled=quantity_scaled,
            unit_id=unit.id if unit is not None else None,
            raw_quantity=source.raw_quantity,
            raw_unit=source.raw_unit,
            match_status="unmatched",
            review_status="incomplete" if errors else "needs_review",
            provenance_map="{}",
            errors_json=json.dumps(errors, ensure_ascii=False),
        )
        db.add(item)
        db.flush()
        observations: dict[str, str] = {}
        values = {
            "line_no": source.line_no,
            "raw_name": source.raw_name,
            "raw_article": source.raw_article,
            "raw_manufacturer": source.raw_manufacturer,
            "raw_quantity": source.raw_quantity,
            "raw_unit": source.raw_unit,
        }
        anchors = {
            "line_no": source.field_anchors.get("line_no"),
            "raw_name": source.field_anchors.get("name"),
            "raw_article": source.field_anchors.get("article"),
            "raw_manufacturer": source.field_anchors.get("manufacturer"),
            "raw_quantity": source.field_anchors.get("quantity"),
            "raw_unit": source.field_anchors.get("unit"),
        }
        for field, value in values.items():
            observation = FieldObservation(
                project_id=event.project_id,
                upload_event_id=event.id,
                extraction_run_id=run.id,
                component_id=component.id,
                record_key=source.source_row_key,
                field_path=f"procurement_items.{field}",
                raw_value=value or "",
                value_json=json.dumps(value, ensure_ascii=False),
                method=method,
                actor_id=actor.id if manual_rows is not None else None,
                confidence=None if manual_rows is not None else 1.0,
                anchor_json=json.dumps(anchors[field], ensure_ascii=False)
                if anchors[field] is not None
                else None,
                missing_reason="not_present" if value is None or not value.strip() else None,
                status="candidate",
            )
            db.add(observation)
            db.flush()
            observations[field] = observation.id
        item.provenance_map = json.dumps(observations, ensure_ascii=False)
        position = ProjectMaterialPosition(
            project_id=event.project_id,
            source_procurement_item_id=item.id,
            display_name=source.raw_name or "Позиция без названия",
            kind="unknown",
            review_status="needs_review",
            provenance_map=item.provenance_map,
        )
        db.add(position)
        db.flush()
        candidates = suggest_material_matches(
            source.raw_name, source.raw_article, source.raw_manufacturer, materials
        )
        for candidate in candidates:
            db.add(
                MaterialMatchCandidate(
                    procurement_item_id=item.id,
                    material_id=candidate.material_id,
                    score=candidate.score,
                    factors_json=json.dumps(candidate.factors, ensure_ascii=False),
                    blocking_conflicts_json=json.dumps(
                        candidate.blocking_conflicts, ensure_ascii=False
                    ),
                    matcher_version="baseline-1",
                )
            )
        if candidates:
            item.match_status = "candidate"
        table_summary.append(
            {
                "item_id": item.id,
                "registry_position_id": position.id,
                "source_row_key": source.source_row_key,
                "observation_ids": observations,
                "proposal_available": not candidates
                and bool(source.raw_name and source.raw_article and source.raw_manufacturer),
            }
        )
        all_errors.extend(
            {"source_row_key": source.source_row_key, "code": error} for error in errors
        )
    staging.raw_tables_json = json.dumps(table_summary, ensure_ascii=False)
    staging.errors_json = json.dumps(all_errors, ensure_ascii=False)
    job.state = "needs_review"
    db.commit()
    db.refresh(document)
    return document


def read_document(db: Session, actor: Actor, document_id: str) -> dict[str, object]:
    document = db.get(ProcurementDocument, document_id)
    if document is None:
        raise not_found("Procurement document")
    require_project_access(db, actor, document.project_id)
    staging = db.scalar(select(Staging).where(Staging.component_id == document.component_id))
    items = list(
        db.scalars(
            select(ProcurementItem).where(ProcurementItem.procurement_document_id == document.id)
        ).all()
    )
    items.sort(
        key=lambda item: (
            (0, int(item.source_row_key.rsplit("r", 1)[-1]))
            if item.source_row_key.rsplit("r", 1)[-1].isdigit()
            else (1, item.source_row_key)
        )
    )
    candidate_rows = db.scalars(
        select(MaterialMatchCandidate).where(
            MaterialMatchCandidate.procurement_item_id.in_([item.id for item in items])
        )
    ).all()
    candidates_by_item: dict[str, list[MaterialMatchCandidate]] = {}
    for row in candidate_rows:
        candidates_by_item.setdefault(row.procurement_item_id, []).append(row)
    candidate_materials = db.scalars(
        select(Material).where(Material.id.in_({row.material_id for row in candidate_rows}))
    ).all()
    material_by_id = {material.id: material for material in candidate_materials}
    positions = db.scalars(
        select(ProjectMaterialPosition).where(
            ProjectMaterialPosition.source_procurement_item_id.in_([item.id for item in items])
        )
    ).all()
    position_by_item = {position.source_procurement_item_id: position for position in positions}
    result_items: list[dict[str, object]] = []
    for item in items:
        candidates = sorted(
            candidates_by_item.get(item.id, []), key=lambda row: (-row.score, row.material_id)
        )
        result_items.append(
            {
                "id": item.id,
                "registry_position_id": position_by_item[item.id].id,
                "registry_kind": position_by_item[item.id].kind,
                "source_row_key": item.source_row_key,
                "line_no": item.line_no,
                "raw_name": item.raw_name,
                "raw_article": item.raw_article,
                "raw_manufacturer": item.raw_manufacturer,
                "raw_quantity": item.raw_quantity,
                "raw_unit": item.raw_unit,
                "quantity_scaled": item.quantity_scaled,
                "unit_id": item.unit_id,
                "material_id": item.material_id,
                "match_status": item.match_status,
                "review_status": item.review_status,
                "proposal_available": not item.material_id
                and not json.loads(item.errors_json)
                and bool(item.raw_name and item.raw_article and item.raw_manufacturer)
                and not db.scalar(
                    select(MaterialMatchCandidate.id)
                    .where(MaterialMatchCandidate.procurement_item_id == item.id)
                    .limit(1)
                ),
                "errors": json.loads(item.errors_json),
                "provenance": json.loads(item.provenance_map),
                "candidates": [
                    {
                        "material_id": row.material_id,
                        "material_name": material_by_id[row.material_id].name,
                        "manufacturer": material_by_id[row.material_id].manufacturer,
                        "article": material_by_id[row.material_id].article,
                        "score": row.score,
                        "factors": json.loads(row.factors_json),
                        "blocking_conflicts": json.loads(row.blocking_conflicts_json),
                    }
                    for row in candidates
                ],
            }
        )
    return {
        "id": document.id,
        "project_id": document.project_id,
        "doc_kind": document.doc_kind,
        "extraction_status": document.extraction_status,
        "staging_id": staging.id if staging is not None else None,
        "staging_version": staging.version if staging is not None else None,
        "staging_state": staging.state if staging is not None else None,
        "items": result_items,
    }


def commit_document_review(
    db: Session,
    actor: Actor,
    staging: Staging,
    expected_version: int,
    accepted_observation_ids: set[str],
    decisions: Mapping[str, object],
) -> ProcurementDocument:
    require_project_access(db, actor, staging.project_id)
    if staging.version != expected_version:
        raise conflict("Staging version has changed", "VERSION_CONFLICT")
    if staging.state == "committed":
        raise conflict("This staging record has already been committed", "VERSION_CONFLICT")
    document = db.scalar(
        select(ProcurementDocument).where(ProcurementDocument.component_id == staging.component_id)
    )
    if document is None:
        raise not_found("Procurement document")
    observation_query = select(FieldObservation).where(
        FieldObservation.component_id == staging.component_id
    )
    if accepted_observation_ids:
        observation_query = observation_query.where(
            FieldObservation.id.in_(accepted_observation_ids)
        )
    else:
        observation_query = observation_query.where(FieldObservation.id == "")
    observations = db.scalars(observation_query).all()
    if len(observations) != len(accepted_observation_ids):
        raise validation("Accepted observations must belong to this procurement document")
    for observation in observations:
        observation.status = "accepted"
    items = db.scalars(
        select(ProcurementItem).where(ProcurementItem.procurement_document_id == document.id)
    ).all()
    by_key = {item.source_row_key: item for item in items}
    positions = db.scalars(
        select(ProjectMaterialPosition).where(
            ProjectMaterialPosition.source_procurement_item_id.in_([item.id for item in items])
        )
    ).all()
    by_item = {position.source_procurement_item_id: position for position in positions}
    event = ReviewEvent(
        project_id=document.project_id,
        staging_id=staging.id,
        actor_id=actor.id,
        principal=actor.principal,
        action="procurement_review_commit",
        subject_type="procurement_document",
        subject_id=document.id,
        accepted_observation_ids_json=json.dumps(sorted(accepted_observation_ids)),
        expected_version=expected_version,
    )
    db.add(event)
    db.flush()
    decision_reasons: dict[str, str] = {}
    for source_key, raw_decision in decisions.items():
        item = by_key.get(source_key)
        if item is None or not isinstance(raw_decision, dict):
            raise validation("Review decision references an unknown procurement row")
        action = raw_decision.get("action")
        created_material: Material | None = None
        item_observations = json.loads(item.provenance_map)
        if (
            action in {"confirm_existing", "create_material"}
            and item_observations.get("raw_name") not in accepted_observation_ids
        ):
            raise validation("Accept the source name field before confirming a material match")
        if action == "confirm_existing":
            material_id = raw_decision.get("material_id")
            candidate = (
                db.scalar(
                    select(MaterialMatchCandidate).where(
                        MaterialMatchCandidate.procurement_item_id == item.id,
                        MaterialMatchCandidate.material_id == material_id,
                    )
                )
                if isinstance(material_id, str)
                else None
            )
            if candidate is None:
                raise validation("Confirmed material must be one of this row's candidates")
            conflicts = json.loads(candidate.blocking_conflicts_json)
            if conflicts and not (
                isinstance(raw_decision.get("reason"), str) and raw_decision["reason"].strip()
            ):
                raise validation("A reason is required to override a technical conflict")
            if isinstance(raw_decision.get("reason"), str):
                decision_reasons[source_key] = raw_decision["reason"].strip()
            candidate.decision = "confirmed"
            candidate.review_state = "reviewed"
            item.material_id = candidate.material_id
            item.match_status = "confirmed"
        elif action == "create_material":
            name = raw_decision.get("canonical_name", item.raw_name)
            if not isinstance(name, str) or not name.strip():
                raise validation("A canonical material name is required")
            material = Material(
                project_id=document.project_id,
                name=name.strip(),
                article=item.raw_article,
                manufacturer=item.raw_manufacturer,
                unit_id=item.unit_id,
                review_status="reviewed",
                provenance_map=None,
            )
            db.add(material)
            db.flush()
            item.material_id = material.id
            item.match_status = "confirmed"
            created_material = material
        elif action == "leave_unmatched":
            item.material_id = None
            item.match_status = "unmatched"
        elif action == "reject_candidates":
            candidates = db.scalars(
                select(MaterialMatchCandidate).where(
                    MaterialMatchCandidate.procurement_item_id == item.id
                )
            ).all()
            for candidate in candidates:
                candidate.decision = "rejected"
                candidate.review_state = "reviewed"
            item.material_id = None
            item.match_status = "rejected"
        else:
            raise validation("Unsupported procurement review action")
        item.review_status = "incomplete" if json.loads(item.errors_json) else "reviewed"
        provenance = json.loads(item.provenance_map)
        item.provenance_map = json.dumps(
            {
                field: {"observation_id": observation_id, "review_event_id": event.id}
                for field, observation_id in provenance.items()
            },
            ensure_ascii=False,
        )
        position = by_item[item.id]
        position.material_id = item.material_id
        position.review_status = "reviewed" if item.review_status == "reviewed" else "needs_review"
        position.provenance_map = item.provenance_map
        position.row_version += 1
        if created_material is not None:
            created_material.provenance_map = json.dumps(
                {"raw_name": json.loads(item.provenance_map).get("raw_name")},
                ensure_ascii=False,
            )
    if decision_reasons:
        event.reason = json.dumps(decision_reasons, ensure_ascii=False)
    staging.state = "committed"
    document.extraction_status = "reviewed"
    db.flush()
    return document


def read_project_positions(db: Session, actor: Actor, project_id: str) -> list[dict[str, object]]:
    require_project_access(db, actor, project_id)
    rows = db.execute(
        select(ProjectMaterialPosition, ProcurementItem, ProcurementDocument)
        .join(
            ProcurementItem,
            ProjectMaterialPosition.source_procurement_item_id == ProcurementItem.id,
        )
        .join(
            ProcurementDocument, ProcurementItem.procurement_document_id == ProcurementDocument.id
        )
        .where(ProjectMaterialPosition.project_id == project_id)
        .order_by(ProcurementDocument.created_at, ProcurementItem.source_row_key)
    ).all()
    documents = position_documents(db, [position.id for position, _, _ in rows])
    return [
        {
            "id": position.id,
            "project_id": position.project_id,
            "kind": position.kind,
            "display_name": position.display_name,
            "review_status": position.review_status,
            "row_version": position.row_version,
            "material_id": position.material_id,
            "source": {
                "procurement_item_id": item.id,
                "procurement_document_id": document.id,
                "source_row_key": item.source_row_key,
                "doc_kind": document.doc_kind,
                "raw_name": item.raw_name,
                "raw_article": item.raw_article,
                "raw_quantity": item.raw_quantity,
                "raw_unit": item.raw_unit,
                "errors": json.loads(item.errors_json),
            },
            "documents": documents.get(position.id, []),
            "document_status": document_status(documents.get(position.id, []))[0],
            "document_status_label": document_status(documents.get(position.id, []))[1],
            "completeness": position_completeness(db, position),
        }
        for position, item, document in rows
    ]


def set_position_kind(
    db: Session, actor: Actor, position_id: str, kind: str, expected_version: int
) -> dict[str, object]:
    position = db.get(ProjectMaterialPosition, position_id)
    if position is None:
        raise not_found("Project material position")
    require_project_access(db, actor, position.project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can classify a registry position")
    if position.row_version != expected_version:
        raise conflict("Position version has changed", "VERSION_CONFLICT")
    if position.kind != kind:
        staging = db.scalar(
            select(Staging)
            .join(ProcurementDocument, Staging.component_id == ProcurementDocument.component_id)
            .join(
                ProcurementItem, ProcurementItem.procurement_document_id == ProcurementDocument.id
            )
            .where(ProcurementItem.id == position.source_procurement_item_id)
        )
        if staging is None:
            raise not_found("Procurement staging")
        position.kind = kind
        position.row_version += 1
        db.add(
            ReviewEvent(
                project_id=position.project_id,
                staging_id=staging.id,
                actor_id=actor.id,
                principal=actor.principal,
                action="position_kind_review",
                subject_type="project_material_position",
                subject_id=position.id,
                accepted_observation_ids_json="[]",
                expected_version=expected_version,
                reason=f"kind={kind}",
            )
        )
        db.commit()
    return {"id": position.id, "kind": position.kind, "row_version": position.row_version}
