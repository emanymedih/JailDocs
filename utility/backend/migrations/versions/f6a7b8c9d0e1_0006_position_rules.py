"""Versioned position rules, dated quality sources and immutable assessments.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6a7b8c9d0e1"
down_revision: str | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def fk(name: str, target: str, nullable: bool = False) -> sa.Column[str]:
    return sa.Column(
        name, sa.String(36), sa.ForeignKey(target, ondelete="RESTRICT"), nullable=nullable
    )


def upgrade() -> None:
    for column in (
        sa.Column("document_number", sa.String(240)),
        sa.Column("issue_date", sa.Date()),
        sa.Column("valid_from", sa.Date()),
        sa.Column("valid_to", sa.Date()),
        sa.Column("issuer", sa.Text()),
        sa.Column("manufacturer", sa.Text()),
        sa.Column("scope_text", sa.Text()),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("provenance_map", sa.Text(), nullable=False, server_default="{}"),
    ):
        op.add_column("quality_documents", column)
    for action in ("INSERT", "UPDATE"):
        op.execute(
            f"CREATE TRIGGER trg_quality_metadata_{action.lower()} BEFORE {action} "
            "ON quality_documents WHEN NEW.row_version < 1 OR "
            "(NEW.valid_from IS NOT NULL AND NEW.valid_to IS NOT NULL "
            "AND NEW.valid_from > NEW.valid_to) "
            "BEGIN SELECT RAISE(ABORT, 'invalid quality metadata'); END"
        )
    op.create_table(
        "material_quality_links",
        sa.Column("id", sa.String(36), primary_key=True),
        fk("project_id", "projects.id"),
        fk("material_id", "materials.id"),
        fk("quality_document_id", "quality_documents.id"),
        sa.Column("relation_scope", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("evidence_basis", sa.Text(), nullable=False),
        fk("review_event_id", "review_events.id"),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("material_id", "quality_document_id", "relation_scope"),
        sa.CheckConstraint("relation_scope='series'", name="ck_material_quality_scope"),
        sa.CheckConstraint(
            "status IN ('candidate','confirmed','rejected')", name="ck_material_quality_status"
        ),
        sa.CheckConstraint(
            "row_version > 0 AND length(trim(evidence_basis)) > 0",
            name="ck_material_quality_evidence",
        ),
    )
    for action in ("INSERT", "UPDATE"):
        op.execute(
            f"CREATE TRIGGER trg_material_quality_project_{action.lower()} BEFORE {action} "
            "ON material_quality_links WHEN NOT EXISTS (SELECT 1 FROM materials m "
            "WHERE m.id=NEW.material_id AND m.project_id=NEW.project_id) OR NOT EXISTS "
            "(SELECT 1 FROM quality_documents q WHERE q.id=NEW.quality_document_id "
            "AND q.project_id=NEW.project_id) OR NOT EXISTS (SELECT 1 FROM review_events e "
            "WHERE e.id=NEW.review_event_id AND e.project_id=NEW.project_id) "
            "BEGIN SELECT RAISE(ABORT, 'material quality project mismatch'); END"
        )
    op.create_table(
        "position_rule_sets",
        sa.Column("id", sa.String(36), primary_key=True),
        fk("project_id", "projects.id"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(240), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("review_status", sa.String(24), nullable=False),
        sa.Column("rules_json", sa.Text(), nullable=False),
        fk("created_by", "actors.id"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        fk("approved_by", "actors.id", True),
        sa.Column("approved_at", sa.DateTime()),
        sa.Column("approval_basis", sa.Text()),
        sa.UniqueConstraint("project_id", "version"),
        sa.CheckConstraint("version > 0", name="ck_rules_version"),
        sa.CheckConstraint("mode IN ('demo','project')", name="ck_rules_mode"),
        sa.CheckConstraint("review_status IN ('draft','reviewed')", name="ck_rules_status"),
        sa.CheckConstraint(
            "review_status <> 'reviewed' OR (mode='project' AND approved_by IS NOT NULL "
            "AND approved_at IS NOT NULL AND approval_basis IS NOT NULL "
            "AND length(trim(approval_basis)) > 0)",
            name="ck_rules_approval",
        ),
    )
    op.create_index("ix_position_rule_sets_project_id", "position_rule_sets", ["project_id"])
    op.execute(
        "CREATE TRIGGER trg_rules_immutable BEFORE UPDATE ON position_rule_sets "
        "WHEN OLD.review_status='reviewed' OR NEW.id<>OLD.id "
        "OR NEW.project_id<>OLD.project_id OR NEW.version<>OLD.version "
        "OR NEW.name<>OLD.name OR NEW.mode<>OLD.mode OR NEW.rules_json<>OLD.rules_json "
        "OR NEW.created_by<>OLD.created_by OR NEW.created_at<>OLD.created_at "
        "BEGIN SELECT RAISE(ABORT, 'create a new rule set version'); END"
    )
    op.execute(
        "CREATE TRIGGER trg_rules_no_delete BEFORE DELETE ON position_rule_sets "
        "BEGIN SELECT RAISE(ABORT, 'rule set history is immutable'); END"
    )
    op.create_table(
        "position_assessments",
        sa.Column("id", sa.String(36), primary_key=True),
        fk("project_id", "projects.id"),
        fk("position_id", "project_material_positions.id"),
        fk("rule_set_id", "position_rule_sets.id", True),
        sa.Column("reference_start", sa.Date(), nullable=False),
        sa.Column("reference_end", sa.Date(), nullable=False),
        sa.Column("date_mode", sa.String(16), nullable=False),
        sa.Column("inputs_hash", sa.String(64), nullable=False),
        sa.Column("source_versions_json", sa.Text(), nullable=False),
        sa.Column("findings_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        fk("created_by", "actors.id"),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("reference_start <= reference_end", name="ck_assessment_dates"),
        sa.CheckConstraint("date_mode IN ('current','explicit')", name="ck_assessment_date_mode"),
        sa.CheckConstraint("status IN ('OK','WARNING','BLOCKER')", name="ck_assessment_status"),
        sa.CheckConstraint(
            "state IN ('sufficient','insufficient','demo_ok','demo_incomplete',"
            "'rules_not_configured')",
            name="ck_assessment_state",
        ),
    )
    op.create_index("ix_position_assessments_position_id", "position_assessments", ["position_id"])
    op.execute(
        "CREATE TRIGGER trg_assessment_project BEFORE INSERT ON position_assessments "
        "WHEN NOT EXISTS (SELECT 1 FROM project_material_positions p "
        "WHERE p.id=NEW.position_id AND p.project_id=NEW.project_id) OR "
        "(NEW.rule_set_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM position_rule_sets r "
        "WHERE r.id=NEW.rule_set_id AND r.project_id=NEW.project_id)) "
        "BEGIN SELECT RAISE(ABORT, 'assessment project mismatch'); END"
    )
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER trg_assessment_no_{action.lower()} BEFORE {action} "
            "ON position_assessments BEGIN SELECT RAISE(ABORT, 'assessment is immutable'); END"
        )


def downgrade() -> None:
    for table in ("position_assessments", "position_rule_sets", "material_quality_links"):
        op.drop_table(table)
    for action in ("insert", "update"):
        op.execute(f"DROP TRIGGER trg_quality_metadata_{action}")
    for name in (
        "provenance_map",
        "row_version",
        "scope_text",
        "manufacturer",
        "issuer",
        "valid_to",
        "valid_from",
        "issue_date",
        "document_number",
    ):
        op.drop_column("quality_documents", name)
