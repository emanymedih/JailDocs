"""Stage 2 procurement records and reviewable material candidates.

Revision ID: c3d4e5f6a7b8
Revises: a7c1e2f3b4d5
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "a7c1e2f3b4d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(table: str, column: str, values: tuple[str, ...]) -> None:
    listed = ", ".join(f"'{value}'" for value in values)
    condition = f"NEW.{column} IS NULL OR NEW.{column} NOT IN ({listed})"
    for event, clause in (("insert", "INSERT"), ("update", f"UPDATE OF {column}")):
        op.execute(
            f"CREATE TRIGGER trg_{table}_{column}_{event} BEFORE {clause} ON {table} "
            f"WHEN {condition} BEGIN SELECT RAISE(ABORT, 'invalid {table}.{column}'); END"
        )


def upgrade() -> None:
    with op.batch_alter_table("materials") as batch:
        batch.add_column(sa.Column("manufacturer", sa.String(240), nullable=True))
        batch.add_column(sa.Column("brand", sa.String(240), nullable=True))
        batch.add_column(sa.Column("model", sa.String(240), nullable=True))
        batch.add_column(sa.Column("article", sa.String(240), nullable=True))
        batch.add_column(sa.Column("unit_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("material_group", sa.String(120), nullable=True))
        batch.add_column(sa.Column("technical_identity_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("notes", sa.Text(), nullable=True))
        batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"))
        batch.add_column(
            sa.Column("review_status", sa.String(24), nullable=False, server_default="reviewed")
        )
        batch.add_column(sa.Column("provenance_map", sa.Text(), nullable=True))
        batch.add_column(sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"))
        batch.create_foreign_key(
            "fk_materials_unit_id_units", "units", ["unit_id"], ["id"], ondelete="RESTRICT"
        )

    # Common purchase units used by procurement rows; raw unit text is retained regardless.
    for unit_id, code, name, dimension, scale in (
        ("00000000-0000-4000-8000-000000000005", "kg", "кг", "mass", 3),
        ("00000000-0000-4000-8000-000000000006", "tonne", "т", "mass", 3),
        ("00000000-0000-4000-8000-000000000007", "m2", "м²", "area", 3),
        ("00000000-0000-4000-8000-000000000008", "m3", "м³", "volume", 3),
        ("00000000-0000-4000-8000-000000000009", "l", "л", "volume", 3),
    ):
        op.execute(
            sa.text(
                "INSERT OR IGNORE INTO units (id, code, name, dimension, allowed_scale) "
                "VALUES (:id, :code, :name, :dimension, :scale)"
            ).bindparams(id=unit_id, code=code, name=name, dimension=dimension, scale=scale)
        )

    op.create_table(
        "procurement_documents",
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
        sa.Column("doc_kind", sa.String(24), nullable=False),
        sa.Column("extraction_status", sa.String(24), nullable=False, server_default="parsed"),
        sa.Column("provenance_map", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_procurement_documents_project_id", "procurement_documents", ["project_id"])
    op.create_table(
        "procurement_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "procurement_document_id",
            sa.String(36),
            sa.ForeignKey("procurement_documents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_row_key", sa.String(240), nullable=False),
        sa.Column("line_no", sa.String(120)),
        sa.Column("raw_name", sa.Text(), nullable=False),
        sa.Column("raw_article", sa.String(240)),
        sa.Column("raw_manufacturer", sa.String(240)),
        sa.Column("quantity_scaled", sa.Integer()),
        sa.Column("unit_id", sa.String(36), sa.ForeignKey("units.id", ondelete="RESTRICT")),
        sa.Column("raw_quantity", sa.String(120)),
        sa.Column("raw_unit", sa.String(120)),
        sa.Column("material_id", sa.String(36), sa.ForeignKey("materials.id", ondelete="RESTRICT")),
        sa.Column("match_status", sa.String(24), nullable=False, server_default="unmatched"),
        sa.Column("review_status", sa.String(24), nullable=False, server_default="needs_review"),
        sa.Column("provenance_map", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("errors_json", sa.Text(), nullable=False, server_default="[]"),
        sa.UniqueConstraint("procurement_document_id", "source_row_key"),
    )
    op.create_index(
        "ix_procurement_items_procurement_document_id",
        "procurement_items",
        ["procurement_document_id"],
    )
    op.create_table(
        "material_match_candidates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "procurement_item_id",
            sa.String(36),
            sa.ForeignKey("procurement_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "material_id",
            sa.String(36),
            sa.ForeignKey("materials.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("factors_json", sa.Text(), nullable=False),
        sa.Column("blocking_conflicts_json", sa.Text(), nullable=False),
        sa.Column("matcher_version", sa.String(40), nullable=False),
        sa.Column("decision", sa.String(24), nullable=False, server_default="candidate"),
        sa.Column("review_state", sa.String(24), nullable=False, server_default="needs_review"),
        sa.UniqueConstraint("procurement_item_id", "material_id", "matcher_version"),
    )
    op.create_index(
        "ix_material_match_candidates_procurement_item_id",
        "material_match_candidates",
        ["procurement_item_id"],
    )
    op.create_index(
        "ix_material_match_candidates_material_id", "material_match_candidates", ["material_id"]
    )
    _enum("procurement_documents", "doc_kind", ("UPD", "invoice", "delivery_note"))
    _enum("procurement_documents", "extraction_status", ("new", "parsed", "reviewed", "error"))
    _enum("materials", "review_status", ("new", "needs_review", "reviewed"))
    _enum("procurement_items", "match_status", ("unmatched", "candidate", "confirmed", "rejected"))
    _enum("procurement_items", "review_status", ("incomplete", "needs_review", "reviewed"))
    _enum("material_match_candidates", "decision", ("candidate", "confirmed", "rejected"))
    _enum("material_match_candidates", "review_state", ("needs_review", "reviewed"))
    for event, clause in (("insert", "INSERT"), ("update", "UPDATE OF quantity_scaled")):
        op.execute(
            f"CREATE TRIGGER trg_procurement_items_quantity_scaled_{event} "
            f"BEFORE {clause} ON procurement_items WHEN NEW.quantity_scaled < 0 "
            "BEGIN SELECT RAISE(ABORT, 'quantity_scaled must be nonnegative'); END"
        )
    for event, clause in (
        ("insert", "INSERT"),
        ("update", "UPDATE OF material_id, match_status"),
    ):
        op.execute(
            f"CREATE TRIGGER trg_procurement_items_match_consistency_{event} "
            f"BEFORE {clause} ON procurement_items WHEN "
            "(NEW.match_status = 'confirmed' AND NEW.material_id IS NULL) OR "
            "(NEW.material_id IS NOT NULL AND NEW.match_status <> 'confirmed') "
            "BEGIN SELECT RAISE(ABORT, 'confirmed match requires a material'); END"
        )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_procurement_items_match_consistency_insert")
    op.execute("DROP TRIGGER IF EXISTS trg_procurement_items_match_consistency_update")
    op.execute("DROP TRIGGER IF EXISTS trg_procurement_items_quantity_scaled_insert")
    op.execute("DROP TRIGGER IF EXISTS trg_procurement_items_quantity_scaled_update")
    op.execute("DROP TRIGGER IF EXISTS trg_materials_review_status_insert")
    op.execute("DROP TRIGGER IF EXISTS trg_materials_review_status_update")
    op.drop_table("material_match_candidates")
    op.drop_table("procurement_items")
    op.drop_table("procurement_documents")
    with op.batch_alter_table("materials") as batch:
        batch.drop_column("row_version")
        batch.drop_column("provenance_map")
        batch.drop_column("review_status")
        batch.drop_column("is_active")
        batch.drop_column("notes")
        batch.drop_column("technical_identity_json")
        batch.drop_column("material_group")
        batch.drop_column("unit_id")
        batch.drop_column("article")
        batch.drop_column("model")
        batch.drop_column("brand")
        batch.drop_column("manufacturer")
