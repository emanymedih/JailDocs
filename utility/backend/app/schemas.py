"""Transport contracts shared by REST and the MCP contract stub."""

from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Version = Annotated[int, Field(strict=True, ge=1)]
Limit = Annotated[int, Field(strict=True, ge=1, le=100)]
Quantity = Annotated[str, StringConstraints(pattern=r"^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DateRange(Contract):
    start: date
    end: date

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.start > self.end:
            raise ValueError("start must be on or before end")
        return self


class SearchMaterials(Contract):
    query: Text
    project_id: UUID | None = None
    limit: Limit = 20


class GetMaterial(Contract):
    material_id: UUID


class FindQualityDocuments(Contract):
    material_id: UUID | None = None
    query: Text | None = None
    project_id: UUID | None = None

    @model_validator(mode="after")
    def criterion(self) -> Self:
        if self.material_id is None and self.query is None:
            raise ValueError("material_id or query is required")
        return self


class GetQualityDocument(Contract):
    document_id: UUID


class SearchFilters(Contract):
    project_id: UUID
    zone_id: UUID | None = None
    discipline_id: UUID | None = None
    entity_type: Text | None = None
    category: Text | None = None
    include_history: bool = False


class SearchSources(Contract):
    query: Text
    filters: SearchFilters
    top_k: Limit = 20


class ListWorkingDocuments(Contract):
    project_id: UUID
    zone_id: UUID | None = None
    discipline_id: UUID | None = None
    doc_type: Text | None = None
    number: Text | None = None
    cursor: Text | None = None


class GetWorkingDocument(Contract):
    workdoc_id: UUID


class GetCurrentWorkFile(GetWorkingDocument):
    pass


class ListActualWork(Contract):
    zone_id: UUID
    discipline_id: UUID
    material_id: UUID | None = None
    period: DateRange | None = None
    status: Literal["reported", "confirmed"] | None = None


class GetProcurementSummary(GetMaterial):
    pass


class Target(Contract):
    target_type: Literal["material", "working_document", "project", "zone", "discipline"]
    target_id: UUID
    context_id: UUID | None = None


class CheckCompleteness(Target):
    reference_date: date | None = None
    interval: DateRange | None = None

    @model_validator(mode="after")
    def date_policy(self) -> Self:
        if self.reference_date is not None and self.interval is not None:
            raise ValueError("use reference_date or interval")
        return self


class PrepareWorkUpload(Contract):
    workdoc_id: UUID
    expected_revision_id: UUID | None
    filename: Text
    size_bytes: Annotated[int, Field(strict=True, gt=0, le=100 * 1024 * 1024)]

    @model_validator(mode="after")
    def basename(self) -> Self:
        if any(char in self.filename for char in ("/", "\\", "\x00", ":")):
            raise ValueError("filename must be a basename")
        if not self.filename.lower().endswith(".docx"):
            raise ValueError("working revision requires DOCX")
        return self


class CreateWorkRevision(Contract):
    workdoc_id: UUID
    upload_id: UUID
    expected_revision_id: UUID | None
    context_id: UUID
    expected_context_version: Version
    change_note: Text
    idempotency_key: Text


class BuildQualityPackage(Target):
    selection_mode: Literal["selected", "all_confirmed_applicable"] = "selected"
    include_candidates: bool = False


class BatchItemInput(Contract):
    client_item_key: Text
    display_name: Text


class CreateUploadBatch(Contract):
    project_id: UUID
    default_zone_id: UUID
    default_discipline_id: UUID | None = None
    items: Annotated[list[BatchItemInput], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_items(self) -> Self:
        keys = [item.client_item_key for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("client_item_key must be unique in a batch")
        return self


class CreateProject(Contract):
    name: Text


class CreateZone(Contract):
    project_id: UUID
    name: Text


class CreateCrew(Contract):
    project_id: UUID
    name: Text


class CreateMaterial(Contract):
    project_id: UUID
    name: Text
    manufacturer: Text | None = None
    brand: Text | None = None
    model: Text | None = None
    article: Text | None = None
    unit_id: UUID | None = None
    material_group: Text | None = None
    technical_identity: dict[str, JsonValue] | None = None
    notes: str | None = None


class CreateUnit(Contract):
    code: Text
    name: Text
    dimension: Literal["length", "area", "volume", "count", "mass"] = "count"
    allowed_scale: Annotated[int, Field(strict=True, ge=0, le=6)] = 0


class IngestAuto(Contract):
    project_id: UUID
    upload_id: UUID


class CommitStaging(Contract):
    expected_staging_version: Version
    accepted_observation_ids: list[UUID]
    decisions: dict[str, JsonValue]


class ParseProcurement(Contract):
    upload_id: UUID
    doc_kind: Literal["UPD", "invoice", "delivery_note"] = "UPD"


class ManualPdfRow(Contract):
    page: Annotated[int, Field(strict=True, ge=1, le=200)]
    name: Text
    line_no: Text | None = None
    article: Text | None = None
    manufacturer: Text | None = None
    quantity: Text | None = None
    unit: Text | None = None


class ManualProcurementRows(Contract):
    upload_id: UUID
    doc_kind: Literal["UPD", "invoice", "delivery_note"] = "UPD"
    rows: Annotated[list[ManualPdfRow], Field(min_length=1, max_length=1000)]


class SetPositionKind(Contract):
    kind: Literal["material", "equipment", "unknown"]
    expected_version: Version


class AttachPositionDocument(Contract):
    upload_id: UUID
    relation_scope: Literal["series", "system", "other"] = "series"


class ReviewPositionDocument(Contract):
    expected_version: Version
    official_title: Text
    internal_category: Literal[
        "certificate",
        "declaration",
        "passport",
        "quality_passport",
        "information_letter",
        "refusal_letter",
        "sgr",
        "technical_description",
        "other",
    ]
    evidence_basis: Text


class ExportPositionDocuments(Contract):
    include_candidates: bool = False


class ErrorDetail(Contract):
    code: Text
    message: Text
    field_path: str | None = None
    entity_id: UUID | None = None
    retryable: bool = False
    details: dict[str, JsonValue] = Field(default_factory=dict)


class ErrorEnvelope(Contract):
    error: ErrorDetail
    request_id: UUID


class ResourceRef(Contract):
    uri: Text
    mime_type: Text
    sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    display_name: Text


class SourceRef(Contract):
    observation_id: UUID
    blob_id: UUID
    anchor: dict[str, JsonValue]


class LinkResult(Contract):
    id: UUID
    status: Literal["candidate", "confirmed", "rejected"]
    evidence: list[SourceRef]


class MCPEnvelope(Contract):
    schema_version: Literal["1"] = "1"
    entity_id: UUID | None
    entity_type: Text
    display_name: Text
    facts: dict[str, JsonValue]
    links: list[LinkResult]
    sources: list[SourceRef]
    files: list[ResourceRef]
    warnings: list[str]
    cursor: str | None = None


class Health(Contract):
    status: Literal["ready"] = "ready"
    stage: Literal[2] = 2
    spec_version: Literal["1.4"] = "1.4"
    persistence_enabled: Literal[True] = True


QualityCategory = Literal[
    "certificate",
    "declaration",
    "passport",
    "quality_passport",
    "information_letter",
    "refusal_letter",
    "sgr",
    "technical_description",
    "other",
]


class QualityMetadata(Contract):
    document_number: Text | None = None
    issue_date: date | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    issuer: Text | None = None
    manufacturer: Text | None = None
    scope_text: Text | None = None

    @model_validator(mode="after")
    def date_order(self) -> Self:
        if self.valid_from and self.valid_to and self.valid_from > self.valid_to:
            raise ValueError("valid_from must be on or before valid_to")
        return self


class ReviewQualityMetadata(Contract):
    expected_version: Version
    fields: QualityMetadata
    evidence_basis: Text


class SetQualityLinkStatus(Contract):
    expected_version: Version
    status: Literal["candidate", "rejected"]
    reason: Text


class PositionRule(Contract):
    rule_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
    description: Text
    position_kind: Literal["any", "material", "equipment"] = "any"
    material_group: Text | None = None
    manufacturer: Text | None = None
    accepted_categories: Annotated[list[QualityCategory], Field(min_length=1, max_length=9)]
    relation_scope: Literal["series", "batch", "system", "other"] = "series"
    date_policy: Literal["ignore", "reference_interval"] = "reference_interval"
    required_fields: list[
        Literal[
            "document_number",
            "issue_date",
            "issuer",
            "manufacturer",
            "scope_text",
        ]
    ] = Field(default_factory=list)
    required_attachment_count: Annotated[int, Field(strict=True, ge=0, le=100)] = 0
    missing_severity: Literal["WARNING", "BLOCKER"] = "BLOCKER"
    unknown_severity: Literal["WARNING", "BLOCKER"] = "BLOCKER"
    enabled: bool = True


class CreatePositionRuleSet(Contract):
    project_id: UUID
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    mode: Literal["demo", "project"] = "project"
    rules: Annotated[list[PositionRule], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_rules(self) -> Self:
        if len({rule.rule_id for rule in self.rules}) != len(self.rules):
            raise ValueError("rule_id must be unique in a version")
        if not any(rule.enabled for rule in self.rules):
            raise ValueError("at least one rule must be enabled")
        return self


class ApprovePositionRuleSet(Contract):
    expected_version: Version
    approval_basis: Text


class AssessPosition(Contract):
    reference_interval: DateRange | None = None
    demo_rule_set_id: UUID | None = None
