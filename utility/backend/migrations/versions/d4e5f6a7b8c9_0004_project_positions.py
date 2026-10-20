"""Stable project material positions from parsed procurement rows.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_material_positions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "source_procurement_item_id",
            sa.String(36),
            sa.ForeignKey("procurement_items.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("material_id", sa.String(36), sa.ForeignKey("materials.id", ondelete="RESTRICT")),
        sa.Column("review_status", sa.String(24), nullable=False, server_default="needs_review"),
        sa.Column("provenance_map", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('material', 'equipment', 'unknown')", name="ck_position_kind"),
        sa.CheckConstraint(
            "review_status IN ('needs_review', 'reviewed')", name="ck_position_review"
        ),
        sa.CheckConstraint("row_version > 0", name="ck_position_version"),
    )
    op.create_index(
        "ix_project_material_positions_project_id", "project_material_positions", ["project_id"]
    )
    op.create_index(
        "ix_project_material_positions_project_status",
        "project_material_positions",
        ["project_id", "review_status"],
    )
    # Source row and confirmed canonical material must belong to the same project.
    for suffix, clause in (
        ("insert", "INSERT"),
        ("update", "UPDATE OF project_id, source_procurement_item_id, material_id"),
    ):
        op.execute(
            f"CREATE TRIGGER trg_position_project_{suffix} BEFORE {clause} "
            "ON project_material_positions "
            "WHEN NOT EXISTS (SELECT 1 FROM procurement_items i "
            "JOIN procurement_documents d ON d.id = i.procurement_document_id "
            "WHERE i.id = NEW.source_procurement_item_id AND d.project_id = NEW.project_id) "
            "OR (NEW.material_id IS NOT NULL AND NOT EXISTS "
            "(SELECT 1 FROM materials m WHERE m.id = NEW.material_id "
            "AND m.project_id = NEW.project_id)) "
            "BEGIN SELECT RAISE(ABORT, 'position project mismatch'); END"
        )
    conn = op.get_bind()
    existing = conn.execute(
        sa.text(
            "SELECT i.id, d.project_id, i.raw_name, i.material_id, i.match_status, "
            "i.review_status, i.provenance_map FROM procurement_items i "
            "JOIN procurement_documents d ON d.id = i.procurement_document_id "
            "ORDER BY i.id"
        )
    ).mappings()
    for row in existing:
        conn.execute(
            sa.text(
                "INSERT INTO project_material_positions "
                "(id, project_id, source_procurement_item_id, display_name, kind, material_id, "
                "review_status, provenance_map, row_version, created_at) "
                "VALUES (:id, :project, :source, :name, 'unknown', :material, "
                ":review, :provenance, 1, :created)"
            ),
            {
                "id": str(uuid4()),
                "project": row["project_id"],
                "source": row["id"],
                "name": row["raw_name"] or "Позиция без названия",
                "material": row["material_id"] if row["match_status"] == "confirmed" else None,
                "review": "reviewed" if row["review_status"] == "reviewed" else "needs_review",
                "provenance": row["provenance_map"],
                "created": datetime.now(UTC).replace(tzinfo=None),
            },
        )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_position_project_update")
    op.execute("DROP TRIGGER IF EXISTS trg_position_project_insert")
    op.drop_index(
        "ix_project_material_positions_project_status", table_name="project_material_positions"
    )
    op.drop_index(
        "ix_project_material_positions_project_id", table_name="project_material_positions"
    )
    op.drop_table("project_material_positions")
