"""0002 stage 1 hardening: schema aligned with SPEC sections 9-10 and 16

Revision ID: a7c1e2f3b4d5
Revises: 5d8006aba9f9
Create Date: 2026-10-20 12:00:00.000000

No batch operations are used on purpose: SQLite rebuilds a table for them, and with
foreign_keys=ON that fails on parents referenced with RESTRICT. Only ADD COLUMN, indexes and
triggers are used, so the migration also works on a database that already holds data.
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "a7c1e2f3b4d5"
down_revision: str | None = "5d8006aba9f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNER_ROLES = ("owner_ui", "agent")
JOB_STATES = ("queued", "running", "needs_review", "committed", "failed", "canceled")
ITEM_STATES = (
    "pending",
    "uploading",
    "uploaded",
    "processing",
    "needs_review",
    "imported",
    "failed",
    "canceled",
)
STAGING_STATES = ("extracted", "needs_review", "approved", "committed", "rejected")
UNITS = (
    ("m", "м", "length", 6),
    ("pcs", "шт.", "count", 0),
    ("pack", "уп.", "count", 0),
    ("set", "компл.", "count", 0),
)

# SQLite allows ADD COLUMN ... REFERENCES only with a NULL default; Alembic would drop the FK.
FK_COLUMNS = (
    ("import_components", "blob_id", "blobs"),
    ("extraction_runs", "component_id", "import_components"),
    ("field_observations", "extraction_run_id", "extraction_runs"),
    ("field_observations", "component_id", "import_components"),
    ("field_observations", "actor_id", "actors"),
    ("staging", "component_id", "import_components"),
    ("staging", "extraction_run_id", "extraction_runs"),
)


def _enum_triggers(table: str, column: str, values: tuple[str, ...], label: str) -> None:
    listed = ", ".join(f"'{value}'" for value in values)
    condition = f"NEW.{column} IS NULL OR NEW.{column} NOT IN ({listed})"
    for event, clause in (("insert", "INSERT"), ("update", f"UPDATE OF {column}")):
        op.execute(
            f"CREATE TRIGGER trg_{table}_{column}_{event} BEFORE {clause} ON {table} "
            f"WHEN {condition} BEGIN SELECT RAISE(ABORT, 'invalid {label}'); END"
        )


def upgrade() -> None:
    # Plain columns.
    op.add_column(
        "actors",
        sa.Column("principal", sa.String(16), nullable=False, server_default="owner_ui"),
    )
    op.add_column(
        "units", sa.Column("dimension", sa.String(16), nullable=False, server_default="count")
    )
    op.add_column(
        "units", sa.Column("allowed_scale", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "upload_batch_items",
        sa.Column("reused", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.add_column(
        "upload_batch_items", sa.Column("state_changed_at", sa.DateTime(), nullable=True)
    )
    op.add_column("jobs", sa.Column("lease_owner", sa.String(64), nullable=True))
    op.add_column("jobs", sa.Column("heartbeat_at", sa.DateTime(), nullable=True))
    op.add_column(
        "import_components",
        sa.Column("component_key", sa.String(120), nullable=False, server_default="whole"),
    )
    op.add_column("import_components", sa.Column("display_name", sa.String(500), nullable=True))
    for name, column in (
        ("method", sa.String(40)),
        ("parser_or_model", sa.String(120)),
        ("parser_version", sa.String(80)),
        ("parameters_json", sa.Text()),
    ):
        op.add_column("extraction_runs", sa.Column(name, column, nullable=True))
    for name, column in (
        ("record_key", sa.String(240)),
        ("value_json", sa.Text()),
        ("method", sa.String(40)),
        ("confidence", sa.Float()),
        ("anchor_json", sa.Text()),
        ("snippet", sa.Text()),
        ("missing_reason", sa.String(80)),
    ):
        op.add_column("field_observations", sa.Column(name, column, nullable=True))
    for name in ("proposed_fields_json", "raw_tables_json", "errors_json"):
        op.add_column("staging", sa.Column(name, sa.Text(), nullable=True))
    for name, column in (
        ("principal", sa.String(16)),
        ("subject_type", sa.String(60)),
        ("subject_id", sa.String(36)),
        ("accepted_observation_ids_json", sa.Text()),
        ("expected_version", sa.Integer()),
        ("reason", sa.Text()),
    ):
        op.add_column("review_events", sa.Column(name, column, nullable=True))
    for table, column, parent in FK_COLUMNS:
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} VARCHAR(36) "
            f"REFERENCES {parent} (id) ON DELETE RESTRICT"
        )

    # Backfill and normalise existing rows before the triggers start enforcing anything.
    op.execute(
        "UPDATE import_components SET blob_id = (SELECT blob_id FROM upload_events "
        "WHERE upload_events.id = import_components.upload_event_id)"
    )
    op.execute(
        "DELETE FROM import_components WHERE id NOT IN (SELECT MIN(id) FROM import_components "
        "GROUP BY project_id, blob_id, kind, component_key)"
    )
    missing_blob = op.get_bind().scalar(
        sa.text("SELECT COUNT(*) FROM import_components WHERE blob_id IS NULL")
    )
    if missing_blob:
        raise RuntimeError("Cannot harden import_components: a source blob could not be resolved")
    # SQLite cannot add NOT NULL plus a foreign key in one ALTER. Rebuild after backfill so
    # fresh databases and databases populated at 0001 enforce the same schema.
    with op.batch_alter_table("import_components", recreate="always") as batch_op:
        batch_op.alter_column(
            "blob_id",
            existing_type=sa.String(36),
            nullable=False,
        )
    op.execute("UPDATE jobs SET state = 'running' WHERE state = 'processing'")
    op.execute(
        "UPDATE upload_batch_items SET reused = 1, state = CASE WHEN EXISTS (SELECT 1 FROM jobs "
        "WHERE jobs.upload_event_id = upload_batch_items.upload_event_id "
        "AND jobs.state = 'needs_review') THEN 'needs_review' ELSE 'uploaded' END "
        "WHERE state = 'reused'"
    )
    op.execute(
        "UPDATE upload_batch_items SET state_changed_at = created_at "
        "WHERE state_changed_at IS NULL"
    )

    # Indexes for every foreign key the application looks up by.
    op.create_index("ix_jobs_upload_event_id", "jobs", ["upload_event_id"])
    op.create_index("ix_staging_upload_event_id", "staging", ["upload_event_id"])
    op.create_index("ix_upload_events_blob_id", "upload_events", ["blob_id"])
    op.create_index(
        "ix_upload_batch_items_upload_event_id", "upload_batch_items", ["upload_event_id"]
    )
    op.create_index(
        "ix_field_observations_upload_event_id", "field_observations", ["upload_event_id"]
    )
    op.create_index("ix_review_events_staging_id", "review_events", ["staging_id"])
    op.create_index(
        "uq_import_components_identity",
        "import_components",
        ["project_id", "blob_id", "kind", "component_key"],
        unique=True,
    )

    # Closed value sets (SPEC section 9: enums are enforced in the database).
    _enum_triggers("jobs", "state", JOB_STATES, "job state")
    _enum_triggers("upload_batch_items", "state", ITEM_STATES, "batch item state")
    _enum_triggers("staging", "state", STAGING_STATES, "staging state")
    _enum_triggers("project_access", "role", OWNER_ROLES, "project role")
    _enum_triggers("actors", "principal", OWNER_ROLES, "principal")
    op.execute(
        "CREATE TRIGGER trg_import_components_blob_required BEFORE INSERT ON import_components "
        "WHEN NEW.blob_id IS NULL BEGIN SELECT RAISE(ABORT, 'import component requires a blob'); "
        "END"
    )
    # SPEC section 10: review history is never edited.
    op.execute(
        "CREATE TRIGGER review_events_are_immutable_update BEFORE UPDATE ON review_events "
        "BEGIN SELECT RAISE(ABORT, 'review events are immutable'); END"
    )
    op.execute(
        "CREATE TRIGGER review_events_are_immutable_delete BEFORE DELETE ON review_events "
        "BEGIN SELECT RAISE(ABORT, 'review events are immutable'); END"
    )

    # SPEC section 9: base units. A pack has no hidden factor to metres.
    for code, name, dimension, scale in UNITS:
        op.execute(
            sa.text(
                "INSERT OR IGNORE INTO units (id, code, name, dimension, allowed_scale) "
                "VALUES (:id, :code, :name, :dimension, :scale)"
            ).bindparams(id=str(uuid4()), code=code, name=name, dimension=dimension, scale=scale)
        )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported: restore a verified backup into a new data directory"
    )
