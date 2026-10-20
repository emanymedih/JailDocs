"""Quality sources and reviewed links to project registry positions.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: str | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quality_documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "component_id",
            sa.String(36),
            sa.ForeignKey("import_components.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "blob_id", sa.String(36), sa.ForeignKey("blobs.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("official_title", sa.Text()),
        sa.Column("internal_category", sa.String(32), nullable=False, server_default="other"),
        sa.Column("review_status", sa.String(24), nullable=False, server_default="needs_review"),
        sa.Column(
            "title_review_event_id",
            sa.String(36),
            sa.ForeignKey("review_events.id", ondelete="RESTRICT"),
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "review_status IN ('needs_review', 'reviewed')", name="ck_quality_review"
        ),
        sa.CheckConstraint(
            "internal_category IN ('certificate', 'declaration', 'passport', 'quality_passport', "
            "'information_letter', 'refusal_letter', 'sgr', 'technical_description', 'other')",
            name="ck_quality_category",
        ),
    )
    op.create_index("ix_quality_documents_project_id", "quality_documents", ["project_id"])
    for suffix, clause in (
        ("insert", "INSERT"),
        ("update", "UPDATE OF project_id, component_id, blob_id"),
    ):
        op.execute(
            f"CREATE TRIGGER trg_quality_source_{suffix} BEFORE {clause} "
            "ON quality_documents WHEN NOT EXISTS (SELECT 1 FROM import_components c "
            "WHERE c.id=NEW.component_id AND c.project_id=NEW.project_id "
            "AND c.blob_id=NEW.blob_id) "
            "BEGIN SELECT RAISE(ABORT, 'quality source project mismatch'); END"
        )
    op.create_table(
        "position_quality_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "position_id",
            sa.String(36),
            sa.ForeignKey("project_material_positions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "quality_document_id",
            sa.String(36),
            sa.ForeignKey("quality_documents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("relation_scope", sa.String(24), nullable=False, server_default="series"),
        sa.Column("status", sa.String(24), nullable=False, server_default="candidate"),
        sa.Column("evidence_basis", sa.Text()),
        sa.Column(
            "review_event_id", sa.String(36), sa.ForeignKey("review_events.id", ondelete="RESTRICT")
        ),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("position_id", "quality_document_id", "relation_scope"),
        sa.CheckConstraint(
            "relation_scope IN ('series', 'batch', 'system', 'other')",
            name="ck_position_quality_scope",
        ),
        sa.CheckConstraint(
            "status IN ('candidate', 'confirmed', 'rejected')", name="ck_position_quality_status"
        ),
        sa.CheckConstraint("row_version > 0", name="ck_position_quality_version"),
        sa.CheckConstraint(
            "status <> 'confirmed' OR (review_event_id IS NOT NULL AND "
            "evidence_basis IS NOT NULL AND length(trim(evidence_basis)) > 0)",
            name="ck_confirmed_quality_evidence",
        ),
    )
    op.create_index(
        "ix_position_quality_links_project_id", "position_quality_links", ["project_id"]
    )
    op.create_index(
        "ix_position_quality_links_position_status",
        "position_quality_links",
        ["position_id", "status"],
    )
    for suffix, clause in (
        ("insert", "INSERT"),
        ("update", "UPDATE OF project_id, position_id, quality_document_id"),
    ):
        op.execute(
            f"CREATE TRIGGER trg_position_quality_project_{suffix} BEFORE {clause} "
            "ON position_quality_links "
            "WHEN NOT EXISTS (SELECT 1 FROM project_material_positions p "
            "WHERE p.id=NEW.position_id AND p.project_id=NEW.project_id) "
            "OR NOT EXISTS (SELECT 1 FROM quality_documents q "
            "WHERE q.id=NEW.quality_document_id AND q.project_id=NEW.project_id) "
            "BEGIN SELECT RAISE(ABORT, 'quality link project mismatch'); END"
        )
    op.create_table(
        "position_exports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "position_id",
            sa.String(36),
            sa.ForeignKey("project_material_positions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "output_blob_id",
            sa.String(36),
            sa.ForeignKey("blobs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("manifest_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_position_exports_project_id", "position_exports", ["project_id"])
    for suffix, clause in (
        ("insert", "INSERT"),
        ("update", "UPDATE OF project_id, position_id"),
    ):
        op.execute(
            f"CREATE TRIGGER trg_position_export_project_{suffix} BEFORE {clause} "
            "ON position_exports WHEN NOT EXISTS (SELECT 1 FROM project_material_positions p "
            "WHERE p.id=NEW.position_id AND p.project_id=NEW.project_id) "
            "BEGIN SELECT RAISE(ABORT, 'export project mismatch'); END"
        )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_position_export_project_update")
    op.execute("DROP TRIGGER IF EXISTS trg_position_export_project_insert")
    op.drop_index("ix_position_exports_project_id", table_name="position_exports")
    op.drop_table("position_exports")
    op.execute("DROP TRIGGER IF EXISTS trg_position_quality_project_update")
    op.execute("DROP TRIGGER IF EXISTS trg_position_quality_project_insert")
    op.drop_index("ix_position_quality_links_position_status", table_name="position_quality_links")
    op.drop_index("ix_position_quality_links_project_id", table_name="position_quality_links")
    op.drop_table("position_quality_links")
    op.execute("DROP TRIGGER IF EXISTS trg_quality_source_update")
    op.execute("DROP TRIGGER IF EXISTS trg_quality_source_insert")
    op.drop_index("ix_quality_documents_project_id", table_name="quality_documents")
    op.drop_table("quality_documents")
