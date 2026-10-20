# ruff: noqa: B008
"""Local API: project-scoped intake, immutable sources, and reviewed procurement imports."""

import asyncio
import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI, File, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import schemas as s
from app.db import SessionLocal, data_dir, engine
from app.errors import AppError, conflict, not_found, validation
from app.models import (
    Actor,
    Blob,
    Crew,
    Discipline,
    IdempotencyRecord,
    ImportComponent,
    Job,
    Material,
    OutboxEvent,
    PositionAssessment,
    PositionExport,
    PositionRuleSet,
    ProcurementDocument,
    Project,
    ProjectAccess,
    ProjectDiscipline,
    ProjectMaterialPosition,
    QualityDocument,
    Staging,
    Unit,
    UploadBatch,
    UploadBatchItem,
    UploadEvent,
    Zone,
    now_utc,
)
from app.security import (
    authenticate,
    get_db,
    require_owner,
    require_project_access,
    token_path,
)
from app.services.domain.completeness import (
    active_rules,
    approve_rules,
    assess_position,
    assessment_view,
    create_rules,
    rule_set_view,
)
from app.services.domain.procurement import (
    commit_document_review,
    parse_document,
    read_document,
    read_project_positions,
    set_position_kind,
)
from app.services.domain.quality import (
    attach_document,
    build_position_export,
    position_documents,
    review_position_document,
    review_quality_metadata,
    set_quality_link_status,
)
from app.storage import MAX_FILE_BYTES, backup, backup_path, file_sha256, save_blob, validate_upload

logger = logging.getLogger("jaildocs")

WORKER_ID = f"worker-{os.getpid()}-{uuid4().hex[:8]}"
LEASE = timedelta(seconds=30)
MAX_ATTEMPTS = 3
STALE_UPLOAD = timedelta(minutes=15)
MAINTENANCE_EVERY = 30.0
# At most this many uploads hold file bytes in memory at once (each up to 100 MiB).
UPLOAD_SLOTS = threading.BoundedSemaphore(4)
BACKUP_LOCK = threading.Lock()
DONE_STATES = {"uploaded", "processing", "needs_review", "imported"}
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
if os.environ.get("JAILDOCS_TEST_MODE"):
    ALLOWED_HOSTS.append("testserver")  # Starlette TestClient only; never set in production


# --- worker ------------------------------------------------------------------------------


def mark_stale_uploads(db: Session, older_than: timedelta | None) -> int:
    """Fail items stuck in ``uploading`` (process killed mid-request) so they can be retried."""
    stmt = update(UploadBatchItem).where(UploadBatchItem.state == "uploading")
    if older_than is not None:
        stale_before = now_utc() - older_than
        stmt = stmt.where(
            func.coalesce(UploadBatchItem.state_changed_at, UploadBatchItem.created_at)
            < stale_before
        )
    result = db.execute(
        stmt.values(
            state="failed",
            error_code="UPLOAD_INTERRUPTED",
            error_message="Upload was interrupted; retry this file",
            state_changed_at=now_utc(),
        )
    )
    return int(result.rowcount)  # type: ignore[attr-defined]


def recover_after_restart(db: Session) -> None:
    """Nothing can legitimately be running right after start: requeue jobs, fail uploads."""
    db.execute(
        update(Job)
        .where(Job.state == "running")
        .values(state="queued", lease_owner=None, lease_until=None)
    )
    mark_stale_uploads(db, None)
    db.commit()


def reclaim_expired_leases(db: Session) -> int:
    result = db.execute(
        update(Job)
        .where(Job.state == "running", Job.lease_until < now_utc())
        .values(state="queued", lease_owner=None, lease_until=None)
    )
    db.commit()
    return int(result.rowcount)  # type: ignore[attr-defined]


def claim_next_job(db: Session) -> str | None:
    """Compare-and-set claim: only one worker can move a job from queued to running."""
    candidate = db.scalar(
        select(Job.id).where(Job.state == "queued").order_by(Job.created_at).limit(1)
    )
    if candidate is None:
        db.commit()
        return None
    claimed = db.execute(
        update(Job)
        .where(Job.id == candidate, Job.state == "queued")
        .values(
            state="running",
            attempts=Job.attempts + 1,
            lease_owner=WORKER_ID,
            lease_until=now_utc() + LEASE,
            heartbeat_at=now_utc(),
        )
    )
    db.commit()
    return candidate if claimed.rowcount == 1 else None  # type: ignore[attr-defined]


def complete_intake_job(db: Session, job_id: str) -> None:
    """Record the source for its supported domain parser or manual classification review."""
    job = db.get(Job, job_id)
    if job is None or job.state != "running" or job.lease_owner != WORKER_ID:
        db.rollback()
        return  # the lease was lost; whoever owns the job now finishes it
    job.state = "needs_review"
    job.lease_owner = None
    job.lease_until = None
    item = db.scalar(
        select(UploadBatchItem).where(UploadBatchItem.upload_event_id == job.upload_event_id)
    )
    if item is not None and item.state == "uploaded":
        item.state = "needs_review"
        item.state_changed_at = now_utc()
    outbox = db.scalar(select(OutboxEvent).where(OutboxEvent.job_id == job.id))
    if outbox is not None:
        outbox.delivered = True  # no consumer exists yet; later stages attach index tasks
    db.commit()


def fail_job(db: Session, job_id: str, code: str) -> None:
    job = db.get(Job, job_id)
    if job is None:
        db.rollback()
        return
    exhausted = job.attempts >= MAX_ATTEMPTS
    job.state = "failed" if exhausted else "queued"
    job.error_code = code
    job.lease_owner = None
    job.lease_until = None
    if exhausted:
        item = db.scalar(
            select(UploadBatchItem).where(UploadBatchItem.upload_event_id == job.upload_event_id)
        )
        if item is not None and item.state in {"uploaded", "processing"}:
            item.state = "failed"
            item.error_code = code
            item.error_message = "Processing failed; retry or re-upload the file"
            item.state_changed_at = now_utc()
    db.commit()


def run_maintenance() -> None:
    with SessionLocal() as db:
        reclaim_expired_leases(db)
        mark_stale_uploads(db, STALE_UPLOAD)
        db.commit()


def process_next_job() -> bool:
    """Run one job. Returns False when the queue is empty."""
    with SessionLocal() as db:
        job_id = claim_next_job(db)
    if job_id is None:
        return False
    try:
        with SessionLocal() as db:
            complete_intake_job(db, job_id)
    except Exception:
        logger.exception("intake job %s failed", job_id)
        with SessionLocal() as db:
            fail_job(db, job_id, "INTAKE_FAILED")
    return True


async def intake_worker() -> None:
    """Drain intake jobs. An iteration failure is logged and retried, never fatal."""
    last_maintenance = 0.0
    while True:
        try:
            if time.monotonic() - last_maintenance > MAINTENANCE_EVERY:
                await asyncio.to_thread(run_maintenance)
                last_maintenance = time.monotonic()
            worked = await asyncio.to_thread(process_next_job)
        except Exception:
            logger.exception("intake worker iteration failed; retrying")
            await asyncio.sleep(2)
            continue
        if not worked:
            await asyncio.sleep(0.5)


def backup_before_upgrade(config: Config) -> None:
    """SPEC section 26: a verified full copy must exist before any schema upgrade."""
    head = ScriptDirectory.from_config(config).get_current_head()
    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    if current is not None and current != head:
        target = backup_path()
        backup(target)
        logger.warning("Schema %s -> %s: verified backup %s", current, head, target.name)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    backup_before_upgrade(config)
    command.upgrade(config, "head")
    token_path()
    with SessionLocal() as db:
        recover_after_restart(db)
    worker = asyncio.create_task(intake_worker())
    yield
    worker.cancel()
    try:
        await worker
    except asyncio.CancelledError:
        pass


# --- app, middleware, errors -------------------------------------------------------------

app = FastAPI(
    title="JailDocs local API",
    version="0.1.0",
    lifespan=lifespan,
    responses={422: {"model": s.ErrorEnvelope}},
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


def request_id_of(request: Request) -> UUID:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, UUID) else uuid4()


def envelope_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    *,
    retryable: bool = False,
    field_path: str | None = None,
) -> JSONResponse:
    envelope = s.ErrorEnvelope(
        error=s.ErrorDetail(code=code, message=message, retryable=retryable, field_path=field_path),
        request_id=request_id_of(request),
    )
    return JSONResponse(status_code=status, content=envelope.model_dump(mode="json"))


@app.middleware("http")
async def local_guard(request: Request, call_next: Any) -> Any:
    request.state.request_id = uuid4()
    origin = request.headers.get("origin")
    if origin:
        parsed = urlsplit(origin)
        if parsed.scheme != "http" or parsed.hostname not in ALLOWED_HOSTS:
            return envelope_response(request, 403, "FORBIDDEN", "Origin is not allowed")
    if request.url.path == "/api/v1/uploads":
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_FILE_BYTES + 1024 * 1024:
            return envelope_response(
                request, 413, "FILE_TOO_LARGE", "File exceeds the 100 MiB limit", field_path="file"
            )
    response = await call_next(request)
    response.headers["X-Request-ID"] = str(request_id_of(request))
    return response


@app.exception_handler(AppError)
async def app_error(request: Request, exc: AppError) -> JSONResponse:
    return envelope_response(
        request,
        exc.status,
        exc.code,
        exc.message,
        retryable=exc.retryable,
        field_path=exc.field_path,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, _exc: RequestValidationError) -> JSONResponse:
    return envelope_response(request, 422, "VALIDATION_ERROR", "Request violates its contract")


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    codes = {
        401: ("UNAUTHORIZED", "A valid local session is required"),
        403: ("FORBIDDEN", "Request is not allowed"),
        404: ("NOT_FOUND", "Requested item was not found"),
        405: ("METHOD_NOT_ALLOWED", "Method is not allowed for this route"),
        409: ("CONFLICT", "Request conflicts with the current item state"),
        422: ("VALIDATION_ERROR", "Request violates its contract"),
    }
    code, message = codes.get(exc.status_code, ("REQUEST_ERROR", "Request could not be completed"))
    return envelope_response(request, exc.status_code, code, message)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error on %s", request.url.path, exc_info=exc)
    return envelope_response(request, 500, "INTERNAL_ERROR", "Unexpected server error")


# --- idempotency -------------------------------------------------------------------------


def body_digest(body: BaseModel) -> str:
    return hashlib.sha256(body.model_dump_json().encode("utf-8")).hexdigest()


def idempotency_key(request: Request) -> str | None:
    key = request.headers.get("idempotency-key")
    if key is not None and not 1 <= len(key) <= 240:
        raise validation("Idempotency-Key must contain 1 to 240 characters", "Idempotency-Key")
    return key


def replay_idempotent(
    db: Session, actor: Actor, operation: str, request: Request, digest: str
) -> str | None:
    key = idempotency_key(request)
    if key is None:
        return None
    row = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.actor_id == actor.id,
            IdempotencyRecord.operation == operation,
            IdempotencyRecord.key == key,
        )
    )
    if row is None:
        return None
    if row.request_hash != digest:
        raise conflict(
            "Idempotency-Key was already used with a different request", "IDEMPOTENCY_CONFLICT"
        )
    return row.result_id


def remember_idempotent(
    db: Session, actor: Actor, operation: str, request: Request, digest: str, result_id: str
) -> None:
    key = idempotency_key(request)
    if key is not None:
        db.add(
            IdempotencyRecord(
                actor_id=actor.id,
                operation=operation,
                key=key,
                request_hash=digest,
                result_id=result_id,
            )
        )


# --- routes ------------------------------------------------------------------------------


@app.get("/api/v1/health")
def health() -> dict[str, object]:
    return {"status": "ready", "stage": 3, "persistence_enabled": True, "spec_version": "1.5"}


@app.get("/api/v1/session")
def session_info(actor: Actor = Depends(authenticate)) -> dict[str, str]:
    return {"actor_id": actor.id, "display_name": actor.display_name}


@app.get("/api/v1/projects")
def list_projects(
    actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> list[dict[str, str]]:
    rows = db.scalars(
        select(Project)
        .join(ProjectAccess)
        .where(ProjectAccess.actor_id == actor.id)
        .order_by(Project.name)
    ).all()
    return [{"id": row.id, "name": row.name} for row in rows]


@app.post("/api/v1/projects", status_code=201)
def create_project(
    body: s.CreateProject, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    name = body.name.strip()
    if len(name) > 240:
        raise validation("Project name must contain 1 to 240 characters", "name")
    project = Project(name=name)
    db.add(project)
    db.flush()
    db.add(ProjectAccess(actor_id=actor.id, project_id=project.id, role="owner_ui"))
    db.commit()
    return {"id": project.id, "name": project.name}


@app.get("/api/v1/zones")
def list_zones(
    project_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    require_project_access(db, actor, str(project_id))
    rows = db.scalars(
        select(Zone).where(Zone.project_id == str(project_id)).order_by(Zone.name)
    ).all()
    return [{"id": row.id, "project_id": row.project_id, "name": row.name} for row in rows]


@app.get("/api/v1/zones/{zone_id}")
def read_zone(
    zone_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    row = db.get(Zone, str(zone_id))
    if row is None:
        raise not_found("Zone")
    require_project_access(db, actor, row.project_id)
    return {"id": row.id, "project_id": row.project_id, "name": row.name}


@app.post("/api/v1/zones", status_code=201)
def create_zone(
    body: s.CreateZone, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    project_id = str(body.project_id)
    require_project_access(db, actor, project_id)
    row = Zone(project_id=project_id, name=body.name)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("A zone with this name already exists in the project") from exc
    return {"id": row.id, "project_id": row.project_id, "name": row.name}


@app.get("/api/v1/crews")
def list_crews(
    project_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    require_project_access(db, actor, str(project_id))
    rows = db.scalars(
        select(Crew).where(Crew.project_id == str(project_id)).order_by(Crew.name)
    ).all()
    return [{"id": row.id, "project_id": row.project_id, "name": row.name} for row in rows]


@app.get("/api/v1/crews/{crew_id}")
def read_crew(
    crew_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    row = db.get(Crew, str(crew_id))
    if row is None:
        raise not_found("Crew")
    require_project_access(db, actor, row.project_id)
    return {"id": row.id, "project_id": row.project_id, "name": row.name}


@app.post("/api/v1/crews", status_code=201)
def create_crew(
    body: s.CreateCrew, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    project_id = str(body.project_id)
    require_project_access(db, actor, project_id)
    row = Crew(project_id=project_id, name=body.name)
    db.add(row)
    db.commit()
    return {"id": row.id, "project_id": row.project_id, "name": row.name}


@app.get("/api/v1/materials")
def list_materials(
    project_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    require_project_access(db, actor, str(project_id))
    rows = db.scalars(
        select(Material).where(Material.project_id == str(project_id)).order_by(Material.name)
    ).all()
    return [{"id": row.id, "project_id": row.project_id, "name": row.name} for row in rows]


@app.get("/api/v1/materials/{material_id}")
def read_material(
    material_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    row = db.get(Material, str(material_id))
    if row is None:
        raise not_found("Material")
    require_project_access(db, actor, row.project_id)
    return {"id": row.id, "project_id": row.project_id, "name": row.name}


@app.post("/api/v1/materials", status_code=201)
def create_material(
    body: s.CreateMaterial, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    project_id = str(body.project_id)
    require_project_access(db, actor, project_id)
    unit_id = str(body.unit_id) if body.unit_id is not None else None
    if unit_id is not None and db.get(Unit, unit_id) is None:
        raise validation("Unknown measurement unit", "unit_id")
    row = Material(
        project_id=project_id,
        name=body.name,
        manufacturer=body.manufacturer,
        brand=body.brand,
        model=body.model,
        article=body.article,
        unit_id=unit_id,
        material_group=body.material_group,
        technical_identity_json=json.dumps(body.technical_identity, ensure_ascii=False)
        if body.technical_identity is not None
        else None,
        notes=body.notes,
        review_status="reviewed",
    )
    db.add(row)
    db.commit()
    return {"id": row.id, "project_id": row.project_id, "name": row.name}


@app.get("/api/v1/units")
def list_units(
    actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> list[dict[str, str | int]]:
    rows = db.scalars(select(Unit).order_by(Unit.code)).all()
    return [
        {
            "id": row.id,
            "code": row.code,
            "name": row.name,
            "dimension": row.dimension,
            "allowed_scale": row.allowed_scale,
        }
        for row in rows
    ]


@app.get("/api/v1/units/{unit_id}")
def read_unit(
    unit_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str | int]:
    row = db.get(Unit, str(unit_id))
    if row is None:
        raise not_found("Unit")
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "dimension": row.dimension,
        "allowed_scale": row.allowed_scale,
    }


@app.post("/api/v1/units", status_code=201)
def create_unit(
    body: s.CreateUnit, actor: Actor = Depends(require_owner), db: Session = Depends(get_db)
) -> dict[str, str | int]:
    row = Unit(
        code=body.code,
        name=body.name,
        dimension=body.dimension,
        allowed_scale=body.allowed_scale,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("A unit with this code already exists") from exc
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "dimension": row.dimension,
        "allowed_scale": row.allowed_scale,
    }


@app.post("/api/v1/upload-batches", status_code=201)
def create_batch(
    request: Request,
    body: s.CreateUploadBatch,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    require_project_access(db, actor, str(body.project_id))
    digest = body_digest(body)
    replay = replay_idempotent(db, actor, "upload-batches", request, digest)
    if replay is not None:
        existing = db.get(UploadBatch, replay)
        if existing is not None:
            return batch_result(db, existing)
    if body.default_zone_id:
        zone = db.get(Zone, str(body.default_zone_id))
        if zone is None or zone.project_id != str(body.project_id):
            raise validation("Unknown default zone for project", "default_zone_id")
    if body.default_discipline_id:
        discipline = db.get(Discipline, str(body.default_discipline_id))
        attached = db.get(
            ProjectDiscipline, (str(body.project_id), str(body.default_discipline_id))
        )
        if discipline is None or attached is None:
            raise validation("Unknown discipline for project", "default_discipline_id")
    batch = UploadBatch(
        project_id=str(body.project_id),
        actor_id=actor.id,
        default_zone_id=str(body.default_zone_id) if body.default_zone_id else None,
        default_discipline_id=str(body.default_discipline_id)
        if body.default_discipline_id
        else None,
    )
    db.add(batch)
    db.flush()
    for item in body.items:
        batch.items.append(
            UploadBatchItem(
                client_item_key=item.client_item_key,
                display_name=item.display_name,
                state="pending",
            )
        )
    remember_idempotent(db, actor, "upload-batches", request, digest, batch.id)
    db.commit()
    return batch_result(db, batch)


def batch_result(db: Session, batch: UploadBatch) -> dict[str, object]:
    db.refresh(batch)
    db.refresh(batch, attribute_names=["items"])
    counts: dict[str, int] = {}
    for item in batch.items:
        counts[item.state] = counts.get(item.state, 0) + 1
    return {
        "id": batch.id,
        "project_id": batch.project_id,
        "created_at": batch.created_at.isoformat(),
        "counts": counts,
        "reused_count": sum(1 for item in batch.items if item.reused),
        "items": [
            {
                "id": item.id,
                "client_item_key": item.client_item_key,
                "display_name": item.display_name,
                "state": item.state,
                "upload_id": item.upload_event_id,
                "reused": item.reused,
                "error": {"code": item.error_code, "message": item.error_message}
                if item.error_code
                else None,
            }
            for item in batch.items
        ],
    }


@app.get("/api/v1/upload-batches/{batch_id}")
def get_batch(
    batch_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, object]:
    batch = db.scalar(
        select(UploadBatch)
        .options(selectinload(UploadBatch.items))
        .where(UploadBatch.id == str(batch_id))
    )
    if batch is None:
        raise not_found("Batch")
    require_project_access(db, actor, batch.project_id)
    return batch_result(db, batch)


def mark_item_failed(item_id: str, code: str, message: str) -> None:
    """Record a failure on a fresh session so it survives whatever broke the request session."""
    with SessionLocal() as fresh:
        fresh.execute(
            update(UploadBatchItem)
            .where(UploadBatchItem.id == item_id, UploadBatchItem.state == "uploading")
            .values(
                state="failed",
                error_code=code,
                error_message=message,
                state_changed_at=now_utc(),
            )
        )
        fresh.commit()


def read_upload(file: UploadFile) -> bytes:
    content = file.file.read(MAX_FILE_BYTES + 1)
    if not content:
        raise AppError(422, "INVALID_FILE", "File is empty", field_path="file")
    if len(content) > MAX_FILE_BYTES:
        raise AppError(413, "FILE_TOO_LARGE", "File exceeds the 100 MiB limit", field_path="file")
    return content


def persist_upload(
    db: Session,
    *,
    project_id: str,
    actor_id: str,
    item_id: str,
    display_name: str,
    media_type: str,
    digest: str,
    size: int,
) -> dict[str, object]:
    """One short transaction: blob row, event, component, job, outbox, staging, item state."""
    blob = db.scalar(select(Blob).where(Blob.sha256 == digest))
    if blob is None:
        blob = Blob(sha256=digest, size_bytes=size)
        db.add(blob)
        db.flush()
    reused = (
        db.scalar(
            select(UploadEvent.id)
            .where(UploadEvent.project_id == project_id, UploadEvent.blob_id == blob.id)
            .limit(1)
        )
        is not None
    )
    event = UploadEvent(
        project_id=project_id,
        blob_id=blob.id,
        actor_id=actor_id,
        display_name=display_name,
        media_type=media_type,
    )
    db.add(event)
    db.flush()
    component = db.scalar(
        select(ImportComponent).where(
            ImportComponent.project_id == project_id,
            ImportComponent.blob_id == blob.id,
            ImportComponent.kind.in_(("unknown", "procurement", "quality")),
            ImportComponent.component_key == "whole",
        )
    )
    new_component = component is None
    if component is None:
        component = ImportComponent(
            upload_event_id=event.id,
            project_id=project_id,
            blob_id=blob.id,
            kind="unknown",
            component_key="whole",
            display_name=display_name,
        )
        db.add(component)
        db.flush()
    job = Job(project_id=project_id, upload_event_id=event.id, kind="intake", state="queued")
    db.add(job)
    db.flush()
    db.add(OutboxEvent(job_id=job.id))
    if new_component:
        db.add(Staging(project_id=project_id, upload_event_id=event.id, component_id=component.id))
    item = db.get(UploadBatchItem, item_id)
    if item is None:
        raise RuntimeError("Batch item disappeared during upload")
    item.upload_event_id = event.id
    item.state = "uploaded"
    item.reused = reused
    item.error_code = None
    item.error_message = None
    item.state_changed_at = now_utc()
    db.commit()
    return {
        "item_id": item_id,
        "upload_id": event.id,
        "blob_id": blob.id,
        "sha256": digest,
        "size_bytes": size,
        "state": "uploaded",
        "reused": reused,
        "processing": "queued_for_review",
    }


def repeat_upload(
    db: Session,
    response: Response,
    file: UploadFile,
    item_id: str,
    state: str,
    event_id: str | None,
) -> dict[str, object]:
    """The item already holds a file: the same bytes are a replay, different bytes a conflict."""
    content = read_upload(file)
    digest = hashlib.sha256(content).hexdigest()
    existing = (
        db.scalar(
            select(Blob.sha256)
            .join(UploadEvent, UploadEvent.blob_id == Blob.id)
            .where(UploadEvent.id == event_id)
        )
        if event_id
        else None
    )
    db.rollback()
    if digest != existing:
        raise conflict("Batch item already holds a different file", "IDEMPOTENCY_CONFLICT")
    response.status_code = 200
    return {"item_id": item_id, "state": state, "reused_request": True}


@app.post("/api/v1/uploads", status_code=201)
def upload_file(
    response: Response,
    batch_id: UUID,
    client_item_key: str,
    file: UploadFile = File(...),
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    # A sync endpoint runs in the thread pool, so hashing and disk I/O never block the loop.
    batch = db.scalar(
        select(UploadBatch)
        .options(selectinload(UploadBatch.items))
        .where(UploadBatch.id == str(batch_id))
    )
    if batch is None:
        raise not_found("Batch")
    require_project_access(db, actor, batch.project_id)
    item = next((row for row in batch.items if row.client_item_key == client_item_key), None)
    if item is None:
        raise not_found("Batch item")
    project_id, actor_id = batch.project_id, actor.id
    item_id, label = item.id, item.display_name
    previous_state, previous_event_id = item.state, item.upload_event_id
    filename = file.filename or label
    media_type = file.content_type or "application/octet-stream"
    if previous_state not in DONE_STATES:
        claimed = db.execute(
            update(UploadBatchItem)
            .where(UploadBatchItem.id == item_id, UploadBatchItem.state.in_(["pending", "failed"]))
            .values(
                state="uploading",
                error_code=None,
                error_message=None,
                state_changed_at=now_utc(),
            )
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            db.rollback()
            raise conflict("Batch item is already being uploaded")
    db.commit()  # release the SQLite write lock before any slow file I/O
    if previous_state in DONE_STATES:
        return repeat_upload(db, response, file, item_id, previous_state, previous_event_id)

    try:
        with UPLOAD_SLOTS:
            content = read_upload(file)
            validate_upload(filename, content)  # the uploaded bytes decide, not the label
            digest, size, _path = save_blob(content)
            del content
    except AppError as exc:
        mark_item_failed(item_id, exc.code, exc.message)
        raise
    except Exception as exc:
        logger.exception("Storing upload for item %s failed", item_id)
        mark_item_failed(item_id, "UPLOAD_FAILED", "File could not be stored")
        raise AppError(500, "UPLOAD_FAILED", "File could not be stored", retryable=True) from exc

    for _attempt in range(2):
        try:
            result = persist_upload(
                db,
                project_id=project_id,
                actor_id=actor_id,
                item_id=item_id,
                display_name=label,
                media_type=media_type,
                digest=digest,
                size=size,
            )
        except IntegrityError:
            db.rollback()  # lost a race on blob or component identity: the retry sees the winner
            continue
        except Exception as exc:
            db.rollback()
            logger.exception("Recording upload for item %s failed", item_id)
            busy = isinstance(exc, OperationalError)
            mark_item_failed(
                item_id,
                "STORAGE_UNAVAILABLE" if busy else "UPLOAD_FAILED",
                "File could not be recorded; retry this file",
            )
            raise AppError(
                503 if busy else 500,
                "STORAGE_UNAVAILABLE" if busy else "UPLOAD_FAILED",
                "File could not be recorded; retry this file",
                retryable=True,
            ) from exc
        response.status_code = 200 if result["reused"] else 201
        return result
    mark_item_failed(item_id, "UPLOAD_FAILED", "File could not be recorded; retry this file")
    raise AppError(
        500, "UPLOAD_FAILED", "File could not be recorded; retry this file", retryable=True
    )


@app.post("/api/v1/ingest/auto", status_code=202)
def ingest(
    request: Request,
    body: s.IngestAuto,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    require_project_access(db, actor, str(body.project_id))
    event = db.get(UploadEvent, str(body.upload_id))
    if event is None or event.project_id != str(body.project_id):
        raise not_found("Upload")
    digest = body_digest(body)
    replay = replay_idempotent(db, actor, "ingest/auto", request, digest)
    if replay is not None:
        replayed = db.get(Job, replay)
        if replayed is not None:
            return {"job_id": replayed.id, "state": replayed.state, "stage": "intake_only"}
    # Repeating the request returns the existing intake job instead of queueing another one.
    job = db.scalar(
        select(Job)
        .where(
            Job.upload_event_id == event.id,
            Job.kind == "intake",
            Job.state.in_(["queued", "running", "needs_review"]),
        )
        .order_by(Job.created_at)
        .limit(1)
    )
    if job is None:
        job = Job(
            project_id=event.project_id, upload_event_id=event.id, kind="intake", state="queued"
        )
        db.add(job)
        db.flush()
        db.add(OutboxEvent(job_id=job.id))
    remember_idempotent(db, actor, "ingest/auto", request, digest, job.id)
    db.commit()
    return {"job_id": job.id, "state": job.state, "stage": "intake_only"}


@app.post("/api/v1/backups", status_code=201)
def create_backup(_owner: Actor = Depends(require_owner)) -> dict[str, str]:
    # Owner-only, one at a time; responses never expose absolute filesystem paths.
    # (No docstring on purpose: FastAPI would copy it into the OpenAPI snapshot.)
    if not BACKUP_LOCK.acquire(blocking=False):
        raise conflict("A backup is already running")
    try:
        target = backup_path()
        try:
            backup(target)
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Backup failed")
            raise AppError(
                500, "BACKUP_FAILED", "Backup verification failed", retryable=True
            ) from exc
    finally:
        BACKUP_LOCK.release()
    return {
        "state": "verified",
        "backup_id": target.name,
        "manifest": f"backups/{target.name}/manifest.json",
    }


@app.get("/api/v1/jobs/{job_id}")
def get_job(
    job_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, object]:
    job = db.get(Job, str(job_id))
    if job is None:
        raise not_found("Job")
    require_project_access(db, actor, job.project_id)
    return {
        "id": job.id,
        "state": job.state,
        "kind": job.kind,
        "attempts": job.attempts,
        "updated_at": job.updated_at.isoformat(),
    }


# Domain operations stay closed until their stage implements validated services.
RESPONSES: dict[int | str, dict[str, Any]] = {501: {"description": "Implemented in a later stage"}}


@app.post("/api/v1/procurement-documents/parse", status_code=201)
def parse_procurement(
    body: s.ParseProcurement,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    document = parse_document(db, actor, str(body.upload_id), body.doc_kind, data_dir())
    return read_document(db, actor, document.id)


@app.post("/api/v1/procurement-documents/manual-rows", status_code=201)
def add_manual_procurement_rows(
    body: s.ManualProcurementRows,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    if actor.principal != "owner_ui":
        raise validation("Manual source rows require owner review")
    rows: list[dict[str, str | int | None]] = [row.model_dump() for row in body.rows]
    document = parse_document(
        db, actor, str(body.upload_id), body.doc_kind, data_dir(), manual_rows=rows
    )
    return read_document(db, actor, document.id)


@app.get("/api/v1/procurement-documents/{document_id}")
def get_procurement_document(
    document_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return read_document(db, actor, str(document_id))


@app.get("/api/v1/procurement-documents/{document_id}/file")
def open_procurement_source(
    document_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> FileResponse:
    document = db.get(ProcurementDocument, str(document_id))
    if document is None:
        raise not_found("Procurement document")
    require_project_access(db, actor, document.project_id)
    component = db.get(ImportComponent, document.component_id)
    event = db.get(UploadEvent, component.upload_event_id) if component is not None else None
    if event is None or event.blob_id != document.blob_id:
        raise AppError(500, "BROKEN_SOURCE", "Source metadata is incomplete")
    return _verified_upload_file(db, event)


def _verified_upload_file(db: Session, event: UploadEvent) -> FileResponse:
    blob = db.get(Blob, event.blob_id)
    if blob is None:
        raise AppError(500, "BROKEN_SOURCE", "Source metadata is incomplete")
    path = data_dir() / "blobs" / blob.sha256[:2] / blob.sha256 / "content"
    if not path.is_file() or file_sha256(path) != blob.sha256:
        raise AppError(500, "BROKEN_BLOB", "Stored source failed hash verification")
    is_pdf = event.display_name.casefold().endswith(".pdf")
    return FileResponse(
        path,
        media_type="application/pdf" if is_pdf else "application/octet-stream",
        filename=event.display_name,
        content_disposition_type="inline" if is_pdf else "attachment",
    )


@app.get("/api/v1/uploads/{upload_id}/file")
def open_uploaded_source(
    upload_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> FileResponse:
    event = db.get(UploadEvent, str(upload_id))
    if event is None:
        raise not_found("Upload")
    require_project_access(db, actor, event.project_id)
    return _verified_upload_file(db, event)


@app.get("/api/v1/uploads")
def list_project_uploads(
    project_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> list[dict[str, str]]:
    require_project_access(db, actor, str(project_id))
    events = db.scalars(
        select(UploadEvent)
        .where(UploadEvent.project_id == str(project_id))
        .order_by(UploadEvent.created_at.desc())
        .limit(100)
    ).all()
    return [
        {
            "id": event.id,
            "display_name": event.display_name,
            "created_at": event.created_at.isoformat(),
        }
        for event in events
    ]


@app.get("/api/v1/project-material-positions")
def list_project_material_positions(
    project_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return read_project_positions(db, actor, str(project_id))


@app.get("/api/v1/project-material-positions/{position_id}")
def get_project_material_position(
    position_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    position = db.get(ProjectMaterialPosition, str(position_id))
    if position is None:
        raise not_found("Project material position")
    return next(
        row
        for row in read_project_positions(db, actor, position.project_id)
        if row["id"] == str(position_id)
    )


@app.patch("/api/v1/project-material-positions/{position_id}")
def classify_project_material_position(
    position_id: UUID,
    body: s.SetPositionKind,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return set_position_kind(db, actor, str(position_id), body.kind, body.expected_version)


@app.post("/api/v1/project-material-positions/{position_id}/documents", status_code=201)
def attach_position_document(
    position_id: UUID,
    body: s.AttachPositionDocument,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    link = attach_document(db, actor, str(position_id), str(body.upload_id), body.relation_scope)
    return next(
        row
        for row in position_documents(db, [link.position_id])[link.position_id]
        if row["link_id"] == link.id
    )


@app.post("/api/v1/position-quality-links/{link_id}/review")
def review_quality_link(
    link_id: UUID,
    body: s.ReviewPositionDocument,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    link = review_position_document(
        db,
        actor,
        str(link_id),
        body.expected_version,
        body.official_title,
        body.internal_category,
        body.evidence_basis,
    )
    return next(
        row
        for row in position_documents(db, [link.position_id])[link.position_id]
        if row["link_id"] == link.id
    )


@app.patch("/api/v1/quality-documents/{document_id}/metadata")
def update_quality_metadata(
    document_id: UUID,
    body: s.ReviewQualityMetadata,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return review_quality_metadata(db, actor, str(document_id), body)


@app.post("/api/v1/position-quality-links/{link_id}/status")
def change_quality_link_status(
    link_id: UUID,
    body: s.SetQualityLinkStatus,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    link = set_quality_link_status(db, actor, str(link_id), body)
    return next(
        row
        for row in position_documents(db, [link.position_id])[link.position_id]
        if row["link_id"] == link.id
    )


@app.get("/api/v1/position-rule-sets")
def list_position_rule_sets(
    project_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    require_project_access(db, actor, str(project_id))
    active = active_rules(db, str(project_id))
    return {
        "active_id": active.id if active else None,
        "items": [
            rule_set_view(row)
            for row in db.scalars(
                select(PositionRuleSet)
                .where(
                    PositionRuleSet.project_id == str(project_id),
                )
                .order_by(PositionRuleSet.version.desc())
            )
        ],
    }


@app.post("/api/v1/position-rule-sets", status_code=201)
def create_position_rule_set(
    request: Request,
    body: s.CreatePositionRuleSet,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    require_project_access(db, actor, str(body.project_id))
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can create rules")
    digest = body_digest(body)
    replay = replay_idempotent(db, actor, "position_rules", request, digest)
    if replay:
        result = db.get(PositionRuleSet, replay)
        if result is None or result.project_id != str(body.project_id):
            raise not_found("Rule set")
    else:
        result = create_rules(db, actor, body)
        remember_idempotent(db, actor, "position_rules", request, digest, result.id)
        db.commit()
    return rule_set_view(result)


@app.post("/api/v1/position-rule-sets/{rule_set_id}/approve")
def approve_position_rule_set(
    rule_set_id: UUID,
    body: s.ApprovePositionRuleSet,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return rule_set_view(approve_rules(db, actor, str(rule_set_id), body))


@app.post("/api/v1/project-material-positions/{position_id}/assess", status_code=201)
def check_position_completeness(
    request: Request,
    position_id: UUID,
    body: s.AssessPosition,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    position = db.get(ProjectMaterialPosition, str(position_id))
    if position is None:
        raise not_found("Project material position")
    require_project_access(db, actor, position.project_id)
    if actor.principal != "owner_ui":
        raise validation("Only the project owner can assess positions")
    digest = hashlib.sha256(f"{position_id}:{body_digest(body)}".encode()).hexdigest()
    replay = replay_idempotent(db, actor, "position_assess", request, digest)
    if replay:
        report = db.get(PositionAssessment, replay)
        if report is None or report.position_id != str(position_id):
            raise not_found("Position assessment")
    else:
        report = assess_position(db, actor, str(position_id), body)
        remember_idempotent(db, actor, "position_assess", request, digest, report.id)
        db.commit()
    return assessment_view(db, report)


@app.get("/api/v1/position-assessments/{assessment_id}")
def get_position_assessment(
    assessment_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    report = db.get(PositionAssessment, str(assessment_id))
    if report is None:
        raise not_found("Position assessment")
    require_project_access(db, actor, report.project_id)
    return assessment_view(db, report)


@app.get("/api/v1/quality-documents/{document_id}/file")
def open_quality_source(
    document_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> FileResponse:
    document = db.get(QualityDocument, str(document_id))
    if document is None:
        raise not_found("Quality document")
    require_project_access(db, actor, document.project_id)
    component = db.get(ImportComponent, document.component_id)
    event = db.get(UploadEvent, component.upload_event_id) if component is not None else None
    if event is None or event.blob_id != document.blob_id:
        raise AppError(500, "BROKEN_SOURCE", "Quality source metadata is incomplete")
    return _verified_upload_file(db, event)


@app.post("/api/v1/project-material-positions/{position_id}/documents/export", status_code=202)
def export_position_documents(
    position_id: UUID,
    body: s.ExportPositionDocuments,
    request: Request,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    position = db.get(ProjectMaterialPosition, str(position_id))
    if position is None:
        raise not_found("Project material position")
    require_project_access(db, actor, position.project_id)
    digest = hashlib.sha256(f"{position_id}:{body_digest(body)}".encode()).hexdigest()
    replay = replay_idempotent(db, actor, "position_export", request, digest)
    if replay is not None:
        export = db.get(PositionExport, replay)
        if export is None or export.position_id != str(position_id):
            raise conflict("Stored export result is unavailable", "IDEMPOTENCY_CONFLICT")
    else:
        export = build_position_export(db, actor, str(position_id), body.include_candidates)
        remember_idempotent(db, actor, "position_export", request, digest, export.id)
        db.commit()
    return {"id": export.id, "status": "ready", "position_id": export.position_id}


@app.get("/api/v1/exports/{export_id}")
def get_position_export(
    export_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    export = db.get(PositionExport, str(export_id))
    if export is None:
        raise not_found("Export")
    require_project_access(db, actor, export.project_id)
    return {
        "id": export.id,
        "status": "ready",
        "position_id": export.position_id,
        "manifest": json.loads(export.manifest_json),
    }


@app.get("/api/v1/exports/{export_id}/file")
def download_position_export(
    export_id: UUID,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> FileResponse:
    export = db.get(PositionExport, str(export_id))
    if export is None:
        raise not_found("Export")
    require_project_access(db, actor, export.project_id)
    blob = db.get(Blob, export.output_blob_id)
    if blob is None:
        raise AppError(500, "BROKEN_BLOB", "Export bytes are missing")
    path = data_dir() / "blobs" / blob.sha256[:2] / blob.sha256 / "content"
    if not path.is_file() or file_sha256(path) != blob.sha256:
        raise AppError(500, "BROKEN_BLOB", "Export failed hash verification")
    return FileResponse(
        path, media_type="application/zip", filename=f"position-{export.position_id}.zip"
    )


@app.post("/api/v1/staging/{staging_id}/commit")
def commit(
    staging_id: UUID,
    body: s.CommitStaging,
    request: Request,
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    staging = db.get(Staging, str(staging_id))
    if staging is None:
        raise not_found("Staging")
    require_project_access(db, actor, staging.project_id)
    digest = body_digest(body)
    replay = replay_idempotent(db, actor, "procurement_review", request, digest)
    if replay is not None:
        document = db.get(ProcurementDocument, replay)
        if document is None:
            raise conflict("Stored review result is no longer available", "IDEMPOTENCY_CONFLICT")
        return read_document(db, actor, document.id)
    document = commit_document_review(
        db,
        actor,
        staging,
        body.expected_staging_version,
        {str(value) for value in body.accepted_observation_ids},
        body.decisions,
    )
    remember_idempotent(db, actor, "procurement_review", request, digest, document.id)
    db.commit()
    return read_document(db, actor, document.id)


@app.post("/api/v1/search", responses=RESPONSES, status_code=501)
def search(body: s.SearchSources) -> JSONResponse:
    del body
    return JSONResponse(status_code=501, content={"detail": "Search is implemented in stage 4"})


@app.post("/api/v1/completeness/check", responses=RESPONSES, status_code=501)
def completeness(body: s.CheckCompleteness) -> JSONResponse:
    del body
    return JSONResponse(
        status_code=501, content={"detail": "Completeness is implemented in stage 7"}
    )


@app.post(
    "/api/v1/working-documents/{workdoc_id}/upload-ticket", responses=RESPONSES, status_code=501
)
def upload_ticket(workdoc_id: UUID, body: s.PrepareWorkUpload) -> JSONResponse:
    del workdoc_id, body
    return JSONResponse(
        status_code=501, content={"detail": "Working documents are implemented in stage 6"}
    )


@app.post("/api/v1/working-documents/{workdoc_id}/revisions", responses=RESPONSES, status_code=501)
def revision(workdoc_id: UUID, body: s.CreateWorkRevision) -> JSONResponse:
    del workdoc_id, body
    return JSONResponse(
        status_code=501, content={"detail": "Working documents are implemented in stage 6"}
    )


ui_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if ui_dist.is_dir():
    app.mount("/", StaticFiles(directory=ui_dist, html=True), name="frontend")
