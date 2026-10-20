"""Versioned project rules and reproducible position completeness assessments."""

import hashlib
import json
from datetime import date
from typing import Any

from app import schemas as s
from app.db import data_dir
from app.errors import conflict, not_found, validation
from app.models import (
    Actor,
    Blob,
    Material,
    MaterialQualityLink,
    PositionAssessment,
    PositionQualityLink,
    PositionRuleSet,
    ProjectMaterialPosition,
    QualityDocument,
    now_utc,
)
from app.security import require_project_access
from app.services.domain.quality import metadata_fields, quality_validity
from app.storage import file_sha256
from sqlalchemy import func, select
from sqlalchemy.orm import Session

LABELS = {
    "rules_not_configured": "Правила не заданы",
    "needs_check": "Требуется проверка комплектности",
    "stale": "Оценка устарела — пересчитайте",
    "sufficient": "Достаточно по утверждённым правилам",
    "insufficient": "Не хватает подтверждений",
    "demo_ok": "Учебная проверка пройдена",
    "demo_incomplete": "Учебная проверка: есть замечания",
}


def owner(db: Session, actor: Actor, project_id: str) -> None:
    require_project_access(db, actor, project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can change rules or assess positions")


def rule_set_view(rule_set: PositionRuleSet) -> dict[str, Any]:
    return {
        "id": rule_set.id,
        "project_id": rule_set.project_id,
        "version": rule_set.version,
        "name": rule_set.name,
        "mode": rule_set.mode,
        "review_status": rule_set.review_status,
        "rules": json.loads(rule_set.rules_json),
        "created_at": rule_set.created_at,
        "approved_at": rule_set.approved_at,
        "approved_by": rule_set.approved_by,
        "approval_basis": rule_set.approval_basis,
    }


def active_rules(db: Session, project_id: str) -> PositionRuleSet | None:
    return db.scalar(
        select(PositionRuleSet)
        .where(
            PositionRuleSet.project_id == project_id,
            PositionRuleSet.mode == "project",
            PositionRuleSet.review_status == "reviewed",
        )
        .order_by(PositionRuleSet.version.desc())
        .limit(1)
    )


def create_rules(db: Session, actor: Actor, body: s.CreatePositionRuleSet) -> PositionRuleSet:
    project_id = str(body.project_id)
    owner(db, actor, project_id)
    version = (
        db.scalar(
            select(func.max(PositionRuleSet.version)).where(
                PositionRuleSet.project_id == project_id,
            )
        )
        or 0
    )
    result = PositionRuleSet(
        project_id=project_id,
        version=version + 1,
        name=body.name,
        mode=body.mode,
        review_status="draft",
        created_by=actor.id,
        rules_json=json.dumps(
            [rule.model_dump(mode="json") for rule in body.rules],
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    db.add(result)
    db.flush()
    return result


def approve_rules(
    db: Session,
    actor: Actor,
    rule_set_id: str,
    body: s.ApprovePositionRuleSet,
) -> PositionRuleSet:
    rule_set = db.get(PositionRuleSet, rule_set_id)
    if rule_set is None:
        raise not_found("Rule set")
    owner(db, actor, rule_set.project_id)
    if rule_set.mode == "demo":
        raise validation("Demonstration rules cannot be approved as project requirements")
    if rule_set.version != body.expected_version or rule_set.review_status != "draft":
        raise conflict("Rule set version or approval state has changed", "VERSION_CONFLICT")
    active = active_rules(db, rule_set.project_id)
    if active and active.version >= rule_set.version:
        raise conflict("Create a new version to replace the active rules", "VERSION_CONFLICT")
    rule_set.review_status = "reviewed"
    rule_set.approved_by = actor.id
    rule_set.approved_at = now_utc()
    rule_set.approval_basis = body.approval_basis
    db.commit()
    return rule_set


def input_snapshot(
    db: Session,
    position: ProjectMaterialPosition,
    rule_set: PositionRuleSet | None,
    start: date,
    end: date,
) -> dict[str, Any]:
    material = db.get(Material, position.material_id) if position.material_id else None
    documents = []
    for link, document, blob in db.execute(
        select(PositionQualityLink, QualityDocument, Blob)
        .join(QualityDocument, QualityDocument.id == PositionQualityLink.quality_document_id)
        .join(Blob, Blob.id == QualityDocument.blob_id)
        .where(PositionQualityLink.position_id == position.id)
        .order_by(PositionQualityLink.id)
    ):
        documents.append(
            {
                "link_id": link.id,
                "link_version": link.row_version,
                "status": link.status,
                "scope": link.relation_scope,
                "evidence": link.evidence_basis,
                "review_event_id": link.review_event_id,
                "document_id": document.id,
                "document_version": document.row_version,
                "title": document.official_title,
                "category": document.internal_category,
                "review_status": document.review_status,
                "metadata": metadata_fields(document),
                "provenance": document.provenance_map,
                "sha256": blob.sha256,
                "file_exists": (
                    data_dir() / "blobs" / blob.sha256[:2] / blob.sha256 / "content"
                ).is_file(),
            }
        )
    material_links = (
        [
            {
                "id": link.id,
                "document_id": link.quality_document_id,
                "scope": link.relation_scope,
                "status": link.status,
                "version": link.row_version,
                "evidence": link.evidence_basis,
            }
            for link in db.scalars(
                select(MaterialQualityLink)
                .where(
                    MaterialQualityLink.material_id == position.material_id,
                )
                .order_by(MaterialQualityLink.id)
            )
        ]
        if material
        else []
    )
    return {
        "position": {
            "id": position.id,
            "version": position.row_version,
            "kind": position.kind,
            "review_status": position.review_status,
            "material_id": position.material_id,
        },
        "material": None
        if material is None
        else {
            "id": material.id,
            "version": material.row_version,
            "group": material.material_group,
            "manufacturer": material.manufacturer,
            "review_status": material.review_status,
            "active": material.is_active,
            "name": material.name,
            "article": material.article,
        },
        "documents": documents,
        "material_links": material_links,
        "rule_set_id": rule_set.id if rule_set else None,
        "rule_set_version": rule_set.version if rule_set else None,
        "reference_start": start.isoformat(),
        "reference_end": end.isoformat(),
    }


def snapshot_hash(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def finding(
    code: str,
    message: str,
    rule: s.PositionRule | None = None,
    *,
    observed: Any = None,
    unknown: bool = False,
    affected_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "rule_id": rule.rule_id if rule else None,
        "severity": (rule.unknown_severity if unknown else rule.missing_severity)
        if rule
        else "BLOCKER",
        "expected": rule.description if rule else message,
        "observed": observed,
        "affected_ids": affected_ids or [],
        "action": message,
    }


def evaluate(
    db: Session,
    position: ProjectMaterialPosition,
    rule_set: PositionRuleSet | None,
    start: date,
    end: date,
    snapshot: dict[str, Any],
) -> list[dict[str, Any]]:
    if rule_set is None:
        return [finding("RULES_NOT_CONFIGURED", "Настройте и утвердите правила проекта")]
    findings: list[dict[str, Any]] = []
    material = snapshot["material"]
    if (
        position.review_status != "reviewed"
        or material is None
        or material["review_status"] != "reviewed"
        or not material["active"]
    ):
        findings.append(
            finding(
                "IDENTITY_REVIEW_REQUIRED",
                "Проверьте название позиции и связь с карточкой материала",
            )
        )
    applicable = 0
    for raw_rule in json.loads(rule_set.rules_json):
        rule = s.PositionRule.model_validate(raw_rule)
        if not rule.enabled:
            continue
        if rule.position_kind != "any" and position.kind != rule.position_kind:
            if position.kind == "unknown":
                findings.append(
                    finding("SELECTOR_UNKNOWN", "Укажите вид позиции", rule, unknown=True)
                )
            continue
        selectors = (("group", rule.material_group), ("manufacturer", rule.manufacturer))
        mismatch = any(
            expected and material and material[key] is not None and material[key] != expected
            for key, expected in selectors
        )
        if mismatch:
            continue
        if any(expected and (not material or material[key] is None) for key, expected in selectors):
            findings.append(
                finding(
                    "SELECTOR_UNKNOWN",
                    "Уточните группу или изготовителя материала",
                    rule,
                    unknown=True,
                )
            )
            continue
        applicable += 1
        # Unsupported requirements remain blockers and can never yield a green result.
        if rule.relation_scope == "batch" or rule.required_attachment_count:
            item = finding(
                "REQUIREMENT_NOT_SUPPORTED",
                "Требуется проверка партии/приложений в следующем блоке B03",
                rule,
            )
            item["severity"] = "BLOCKER"
            findings.append(item)
            continue
        matching = [
            row
            for row in snapshot["documents"]
            if (row["category"] in rule.accepted_categories or row["review_status"] != "reviewed")
            and row["scope"] == rule.relation_scope
        ]
        eligible = [
            row
            for row in matching
            if row["status"] == "confirmed"
            and row["review_status"] == "reviewed"
            and row["evidence"]
        ]
        reasons: list[dict[str, Any]] = []
        satisfied = False
        for row in eligible:
            issues: list[str] = []
            if rule.relation_scope == "series" and not any(
                link["document_id"] == row["document_id"]
                and link["status"] == "confirmed"
                and link["scope"] == "series"
                and link["evidence"]
                for link in snapshot["material_links"]
            ):
                issues.append("SERIES_REVIEW_REQUIRED")
            missing_fields = [
                name for name in rule.required_fields if not row["metadata"].get(name)
            ]
            if missing_fields:
                issues.append("MISSING_FIELDS")
            document = db.get(QualityDocument, row["document_id"])
            assert document is not None
            validity = quality_validity(document, start, end)
            if rule.date_policy == "reference_interval" and validity != "valid":
                issues.append("VALIDITY_" + validity.upper())
            path = data_dir() / "blobs" / row["sha256"][:2] / row["sha256"] / "content"
            try:
                intact = file_sha256(path) == row["sha256"]
            except OSError:
                intact = False
            if not intact:
                issues.append("BROKEN_BLOB")
            reasons.append(
                {
                    "document_id": document.id,
                    "link_id": row["link_id"],
                    "issues": issues,
                    "missing_fields": missing_fields,
                    "validity": validity,
                    "date_policy": rule.date_policy,
                    "evidence": row["evidence"],
                    "metadata_provenance": row["provenance"],
                }
            )
            if not issues:
                satisfied = True
                break
        if not satisfied:
            unknown = any(
                issue in {"VALIDITY_UNKNOWN", "MISSING_FIELDS"}
                for row in reasons
                for issue in row["issues"]
            )
            findings.append(
                finding(
                    "DOCUMENT_REQUIREMENT_UNMET",
                    "Загрузите и подтвердите применимый документ; проверьте реквизиты и срок",
                    rule,
                    observed={
                        "documents": reasons,
                        "candidates": [
                            row["link_id"] for row in matching if row["status"] != "confirmed"
                        ],
                    },
                    unknown=unknown,
                    affected_ids=[row["document_id"] for row in matching],
                )
            )
    if applicable == 0:
        findings.append(finding("NO_APPLICABLE_RULES", "Добавьте правило для этой позиции"))
    return findings


def assess_position(
    db: Session,
    actor: Actor,
    position_id: str,
    body: s.AssessPosition,
) -> PositionAssessment:
    position = db.get(ProjectMaterialPosition, position_id)
    if position is None:
        raise not_found("Project material position")
    owner(db, actor, position.project_id)
    rule_set = active_rules(db, position.project_id)
    if body.demo_rule_set_id:
        rule_set = db.get(PositionRuleSet, str(body.demo_rule_set_id))
        if rule_set is None or rule_set.project_id != position.project_id:
            raise not_found("Rule set")
        if rule_set.mode != "demo":
            raise validation("Only demo rule sets can be explicitly selected")
    start = body.reference_interval.start if body.reference_interval else date.today()
    end = body.reference_interval.end if body.reference_interval else start
    snapshot = input_snapshot(db, position, rule_set, start, end)
    findings = evaluate(db, position, rule_set, start, end, snapshot)
    status = (
        "BLOCKER"
        if any(f["severity"] == "BLOCKER" for f in findings)
        else ("WARNING" if findings else "OK")
    )
    state = "sufficient" if not findings else "insufficient"
    if rule_set is None:
        state = "rules_not_configured"
    elif rule_set.mode == "demo":
        state = "demo_ok" if not findings else "demo_incomplete"
    report = PositionAssessment(
        project_id=position.project_id,
        position_id=position.id,
        rule_set_id=rule_set.id if rule_set else None,
        reference_start=start,
        reference_end=end,
        date_mode="explicit" if body.reference_interval else "current",
        inputs_hash=snapshot_hash(snapshot),
        source_versions_json=json.dumps(snapshot, ensure_ascii=False),
        findings_json=json.dumps(findings, ensure_ascii=False),
        status=status,
        state=state,
        created_by=actor.id,
    )
    db.add(report)
    db.flush()
    return report


def assessment_view(db: Session, report: PositionAssessment) -> dict[str, Any]:
    position = db.get(ProjectMaterialPosition, report.position_id)
    assert position is not None
    rule_set = db.get(PositionRuleSet, report.rule_set_id) if report.rule_set_id else None
    current_rules = (
        rule_set if rule_set and rule_set.mode == "demo" else active_rules(db, report.project_id)
    )
    start = date.today() if report.date_mode == "current" else report.reference_start
    end = start if report.date_mode == "current" else report.reference_end
    stale = (
        snapshot_hash(input_snapshot(db, position, current_rules, start, end)) != report.inputs_hash
    )
    return {
        "id": report.id,
        "position_id": report.position_id,
        "project_id": report.project_id,
        "rule_set_id": report.rule_set_id,
        "rule_set_version": rule_set.version if rule_set else None,
        "mode": rule_set.mode if rule_set else None,
        "state": "stale" if stale else report.state,
        "label": LABELS["stale" if stale else report.state],
        "assessed_state": report.state,
        "status": report.status,
        "stale": stale,
        "date_mode": report.date_mode,
        "reference_start": report.reference_start,
        "reference_end": report.reference_end,
        "checked_at": report.checked_at,
        "findings": json.loads(report.findings_json),
        "source_versions": json.loads(report.source_versions_json),
    }


def position_completeness(db: Session, position: ProjectMaterialPosition) -> dict[str, Any]:
    # Explicit historical/demo checks never replace the indicator for the current date.
    report = db.scalar(
        select(PositionAssessment)
        .outerjoin(
            PositionRuleSet,
            PositionRuleSet.id == PositionAssessment.rule_set_id,
        )
        .where(
            PositionAssessment.position_id == position.id,
            PositionAssessment.date_mode == "current",
            (PositionRuleSet.mode == "project") | PositionAssessment.rule_set_id.is_(None),
        )
        .order_by(PositionAssessment.checked_at.desc())
        .limit(1)
    )
    if report:
        return assessment_view(db, report)
    state = "needs_check" if active_rules(db, position.project_id) else "rules_not_configured"
    return {"id": None, "state": state, "label": LABELS[state], "findings": [], "stale": False}
