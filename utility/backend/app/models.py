"""Persistence models. Source bytes and audit events are append-only (migration triggers)."""

from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime


def uid() -> str:
    return str(uuid4())


def now_utc() -> datetime:
    return datetime.now(UTC)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    zones: Mapped[list["Zone"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    project: Mapped[Project] = relationship(back_populates="zones")
    __table_args__ = (UniqueConstraint("project_id", "name"),)


class ZoneAlias(Base):
    __tablename__ = "zone_aliases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(240), nullable=False)
    __table_args__ = (UniqueConstraint("zone_id", "alias"),)


class Discipline(Base):
    __tablename__ = "disciplines"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)


class ProjectDiscipline(Base):
    __tablename__ = "project_disciplines"
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    discipline_id: Mapped[str] = mapped_column(
        ForeignKey("disciplines.id", ondelete="RESTRICT"), primary_key=True
    )


class Crew(Base):
    __tablename__ = "crews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(240), nullable=False)


class Unit(Base):
    """Measurement unit. A pack ("уп.") never carries a hidden factor to metres (SPEC section 9)."""

    __tablename__ = "units"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    dimension: Mapped[str] = mapped_column(String(16), nullable=False, default="count")
    allowed_scale: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(240))
    brand: Mapped[str | None] = mapped_column(String(240))
    model: Mapped[str | None] = mapped_column(String(240))
    article: Mapped[str | None] = mapped_column(String(240))
    unit_id: Mapped[str | None] = mapped_column(ForeignKey("units.id", ondelete="RESTRICT"))
    material_group: Mapped[str | None] = mapped_column(String(120))
    technical_identity_json: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )
    review_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="reviewed", server_default="reviewed"
    )
    provenance_map: Mapped[str | None] = mapped_column(Text)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class MaterialAlias(Base):
    __tablename__ = "material_aliases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    material_id: Mapped[str] = mapped_column(
        ForeignKey("materials.id", ondelete="CASCADE"), index=True
    )
    alias: Mapped[str] = mapped_column(String(500), nullable=False)
    __table_args__ = (UniqueConstraint("material_id", "alias"),)


class Actor(Base):
    __tablename__ = "actors"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    display_name: Mapped[str] = mapped_column(String(240), nullable=False)
    # owner_ui may confirm facts; agent may only propose (SPEC section 9). Enforced by trigger.
    principal: Mapped[str] = mapped_column(
        String(16), nullable=False, default="owner_ui", server_default="owner_ui"
    )


class ProjectAccess(Base):
    __tablename__ = "project_access"
    actor_id: Mapped[str] = mapped_column(
        ForeignKey("actors.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="owner_ui")


class Blob(Base):
    """Physical bytes by SHA-256. The path is derived from the hash (docs/decisions DEV-01)."""

    __tablename__ = "blobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class UploadBatch(Base):
    __tablename__ = "upload_batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    actor_id: Mapped[str] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    default_zone_id: Mapped[str | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"))
    default_discipline_id: Mapped[str | None] = mapped_column(
        ForeignKey("disciplines.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    items: Mapped[list["UploadBatchItem"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan", order_by="UploadBatchItem.created_at"
    )


class UploadBatchItem(Base):
    __tablename__ = "upload_batch_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    batch_id: Mapped[str] = mapped_column(
        ForeignKey("upload_batches.id", ondelete="CASCADE"), index=True
    )
    client_item_key: Mapped[str] = mapped_column(String(240), nullable=False)
    display_name: Mapped[str] = mapped_column(String(500), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    # SPEC section 37: reuse is an additional mark, not a pipeline state.
    reused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    upload_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("upload_events.id", ondelete="RESTRICT"), index=True
    )
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    state_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=now_utc)
    batch: Mapped[UploadBatch] = relationship(back_populates="items")
    __table_args__ = (UniqueConstraint("batch_id", "client_item_key"),)


class UploadEvent(Base):
    __tablename__ = "upload_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    blob_id: Mapped[str] = mapped_column(ForeignKey("blobs.id", ondelete="RESTRICT"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    display_name: Mapped[str] = mapped_column(String(500), nullable=False)
    media_type: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class ImportComponent(Base):
    """A logical document inside a blob. UNIQUE(project, blob, kind, component_key) (R-08)."""

    __tablename__ = "import_components"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    upload_event_id: Mapped[str] = mapped_column(
        ForeignKey("upload_events.id", ondelete="RESTRICT"), index=True
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    # SQLite does not reflect ON DELETE from a column FK added by ALTER TABLE. The migration
    # keeps the database FK restrictive and this metadata mirrors Alembic's reflected schema.
    blob_id: Mapped[str] = mapped_column(ForeignKey("blobs.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    component_key: Mapped[str] = mapped_column(
        String(120), nullable=False, default="whole", server_default="whole"
    )
    display_name: Mapped[str | None] = mapped_column(String(500))
    state: Mapped[str] = mapped_column(String(40), nullable=False, default="needs_review")
    __table_args__ = (
        Index(
            "uq_import_components_identity",
            "project_id",
            "blob_id",
            "kind",
            "component_key",
            unique=True,
        ),
    )


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    upload_event_id: Mapped[str] = mapped_column(
        ForeignKey("upload_events.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[str] = mapped_column(String(80), nullable=False)
    # queued, running, needs_review, committed, failed, canceled (SPEC section 16).
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    error_code: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc, onupdate=now_utc)


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"), index=True)
    component_id: Mapped[str | None] = mapped_column(ForeignKey("import_components.id"))
    method: Mapped[str | None] = mapped_column(String(40))
    parser_or_model: Mapped[str | None] = mapped_column(String(120))
    parser_version: Mapped[str | None] = mapped_column(String(80))
    parameters_json: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class FieldObservation(Base):
    __tablename__ = "field_observations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    upload_event_id: Mapped[str] = mapped_column(
        ForeignKey("upload_events.id", ondelete="RESTRICT"), index=True
    )
    extraction_run_id: Mapped[str | None] = mapped_column(ForeignKey("extraction_runs.id"))
    component_id: Mapped[str | None] = mapped_column(ForeignKey("import_components.id"))
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("actors.id"))
    record_key: Mapped[str | None] = mapped_column(String(240))
    field_path: Mapped[str] = mapped_column(String(240), nullable=False)
    raw_value: Mapped[str] = mapped_column(Text, nullable=False)
    value_json: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str | None] = mapped_column(String(40))
    confidence: Mapped[float | None] = mapped_column(Float)
    anchor_json: Mapped[str | None] = mapped_column(Text)
    snippet: Mapped[str | None] = mapped_column(Text)
    missing_reason: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="candidate")


class Staging(Base):
    __tablename__ = "staging"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    upload_event_id: Mapped[str] = mapped_column(
        ForeignKey("upload_events.id", ondelete="RESTRICT"), index=True
    )
    component_id: Mapped[str | None] = mapped_column(ForeignKey("import_components.id"))
    extraction_run_id: Mapped[str | None] = mapped_column(ForeignKey("extraction_runs.id"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="needs_review")
    proposed_fields_json: Mapped[str | None] = mapped_column(Text)
    raw_tables_json: Mapped[str | None] = mapped_column(Text)
    errors_json: Mapped[str | None] = mapped_column(Text)


class ReviewEvent(Base):
    """Append-only audit record; UPDATE and DELETE are rejected by triggers."""

    __tablename__ = "review_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    staging_id: Mapped[str] = mapped_column(
        ForeignKey("staging.id", ondelete="RESTRICT"), index=True
    )
    actor_id: Mapped[str] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    principal: Mapped[str | None] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    subject_type: Mapped[str | None] = mapped_column(String(60))
    subject_id: Mapped[str | None] = mapped_column(String(36))
    accepted_observation_ids_json: Mapped[str | None] = mapped_column(Text)
    expected_version: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor_id: Mapped[str] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    key: Mapped[str] = mapped_column(String(240), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result_id: Mapped[str] = mapped_column(String(36), nullable=False)
    __table_args__ = (UniqueConstraint("actor_id", "operation", "key"),)


class ProcurementDocument(Base):
    __tablename__ = "procurement_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    component_id: Mapped[str] = mapped_column(
        ForeignKey("import_components.id", ondelete="RESTRICT"), unique=True
    )
    blob_id: Mapped[str] = mapped_column(ForeignKey("blobs.id", ondelete="RESTRICT"))
    doc_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(24), nullable=False, default="parsed")
    provenance_map: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class ProcurementItem(Base):
    __tablename__ = "procurement_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    procurement_document_id: Mapped[str] = mapped_column(
        ForeignKey("procurement_documents.id", ondelete="RESTRICT"), index=True
    )
    source_row_key: Mapped[str] = mapped_column(String(240), nullable=False)
    line_no: Mapped[str | None] = mapped_column(String(120))
    raw_name: Mapped[str] = mapped_column(Text, nullable=False)
    raw_article: Mapped[str | None] = mapped_column(String(240))
    raw_manufacturer: Mapped[str | None] = mapped_column(String(240))
    quantity_scaled: Mapped[int | None] = mapped_column(Integer)
    unit_id: Mapped[str | None] = mapped_column(ForeignKey("units.id", ondelete="RESTRICT"))
    raw_quantity: Mapped[str | None] = mapped_column(String(120))
    raw_unit: Mapped[str | None] = mapped_column(String(120))
    material_id: Mapped[str | None] = mapped_column(ForeignKey("materials.id", ondelete="RESTRICT"))
    match_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unmatched")
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review")
    provenance_map: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    errors_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    __table_args__ = (UniqueConstraint("procurement_document_id", "source_row_key"),)


class ProjectMaterialPosition(Base):
    """Stable project registry row created for each parsed procurement source row."""

    __tablename__ = "project_material_positions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_procurement_item_id: Mapped[str] = mapped_column(
        ForeignKey("procurement_items.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    material_id: Mapped[str | None] = mapped_column(ForeignKey("materials.id", ondelete="RESTRICT"))
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review")
    provenance_map: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    __table_args__ = (
        Index("ix_project_material_positions_project_status", "project_id", "review_status"),
    )


class QualityDocument(Base):
    __tablename__ = "quality_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    component_id: Mapped[str] = mapped_column(
        ForeignKey("import_components.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    blob_id: Mapped[str] = mapped_column(ForeignKey("blobs.id", ondelete="RESTRICT"))
    official_title: Mapped[str | None] = mapped_column(Text)
    internal_category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review")
    title_review_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("review_events.id", ondelete="RESTRICT")
    )
    document_number: Mapped[str | None] = mapped_column(String(240))
    issue_date: Mapped[date | None] = mapped_column(Date)
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    issuer: Mapped[str | None] = mapped_column(Text)
    manufacturer: Mapped[str | None] = mapped_column(Text)
    scope_text: Mapped[str | None] = mapped_column(Text)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    provenance_map: Mapped[str] = mapped_column(
        Text, nullable=False, default="{}", server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class PositionQualityLink(Base):
    __tablename__ = "position_quality_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    position_id: Mapped[str] = mapped_column(
        ForeignKey("project_material_positions.id", ondelete="RESTRICT"), nullable=False
    )
    quality_document_id: Mapped[str] = mapped_column(
        ForeignKey("quality_documents.id", ondelete="RESTRICT"), nullable=False
    )
    relation_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="series")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="candidate")
    evidence_basis: Mapped[str | None] = mapped_column(Text)
    review_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("review_events.id", ondelete="RESTRICT")
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    __table_args__ = (
        UniqueConstraint("position_id", "quality_document_id", "relation_scope"),
        Index("ix_position_quality_links_position_status", "position_id", "status"),
    )


class PositionExport(Base):
    __tablename__ = "position_exports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    position_id: Mapped[str] = mapped_column(
        ForeignKey("project_material_positions.id", ondelete="RESTRICT"), nullable=False
    )
    output_blob_id: Mapped[str] = mapped_column(
        ForeignKey("blobs.id", ondelete="RESTRICT"), nullable=False
    )
    manifest_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)


class MaterialMatchCandidate(Base):
    __tablename__ = "material_match_candidates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    procurement_item_id: Mapped[str] = mapped_column(
        ForeignKey("procurement_items.id", ondelete="CASCADE"), index=True
    )
    material_id: Mapped[str] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), index=True
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    factors_json: Mapped[str] = mapped_column(Text, nullable=False)
    blocking_conflicts_json: Mapped[str] = mapped_column(Text, nullable=False)
    matcher_version: Mapped[str] = mapped_column(String(40), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False, default="candidate")
    review_state: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review")
    __table_args__ = (UniqueConstraint("procurement_item_id", "material_id", "matcher_version"),)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    delivered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MaterialQualityLink(Base):
    __tablename__ = "material_quality_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id", ondelete="RESTRICT"))
    quality_document_id: Mapped[str] = mapped_column(
        ForeignKey("quality_documents.id", ondelete="RESTRICT")
    )
    relation_scope: Mapped[str] = mapped_column(String(24), default="series")
    status: Mapped[str] = mapped_column(String(24), default="candidate")
    evidence_basis: Mapped[str] = mapped_column(Text)
    review_event_id: Mapped[str] = mapped_column(
        ForeignKey("review_events.id", ondelete="RESTRICT")
    )
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("material_id", "quality_document_id", "relation_scope"),)


class PositionRuleSet(Base):
    """Immutable rule content; approval activates a new project version."""

    __tablename__ = "position_rule_sets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(240))
    mode: Mapped[str] = mapped_column(String(16))
    review_status: Mapped[str] = mapped_column(String(24), default="draft")
    rules_json: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approval_basis: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class PositionAssessment(Base):
    """Append-only result with a fingerprint of all evaluated inputs."""

    __tablename__ = "position_assessments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    position_id: Mapped[str] = mapped_column(
        ForeignKey("project_material_positions.id", ondelete="RESTRICT"), index=True
    )
    rule_set_id: Mapped[str | None] = mapped_column(
        ForeignKey("position_rule_sets.id", ondelete="RESTRICT")
    )
    reference_start: Mapped[date] = mapped_column(Date)
    reference_end: Mapped[date] = mapped_column(Date)
    date_mode: Mapped[str] = mapped_column(String(16))
    inputs_hash: Mapped[str] = mapped_column(String(64))
    source_versions_json: Mapped[str] = mapped_column(Text)
    findings_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(32))
    created_by: Mapped[str] = mapped_column(ForeignKey("actors.id", ondelete="RESTRICT"))
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now_utc)
