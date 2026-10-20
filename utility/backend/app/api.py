# ruff: noqa: B008
"""Stage 1 local API: project-scoped intake, immutable sources, persisted jobs."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import schemas as s
from app.db import SessionLocal
from app.models import (
    Actor,
    Blob,
    Discipline,
    ImportComponent,
    Job,
    OutboxEvent,
    Project,
    ProjectAccess,
    ProjectDiscipline,
    Staging,
    UploadBatch,
    UploadBatchItem,
    UploadEvent,
    Zone,
    now_utc,
)
from app.security import authenticate, get_db, require_project_access, token_path
from app.storage import MAX_FILE_BYTES, backup, backup_path, save_blob, validate_source_container


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    command.upgrade(config, "head")
    token_path()
    with SessionLocal() as db:
        db.query(Job).filter(Job.state == "processing").update(
            {"state": "queued", "lease_until": None}, synchronize_session=False
        )
        db.commit()
    worker = asyncio.create_task(intake_worker())
    yield
    worker.cancel()
    try:
        await worker
    except asyncio.CancelledError:
        pass


async def intake_worker() -> None:
    """Persistently drain intake jobs; actual parsing is implemented later."""
    while True:
        await asyncio.sleep(0.5)
        with SessionLocal() as db:
            job = db.scalar(
                select(Job).where(Job.state == "queued").order_by(Job.created_at).limit(1)
            )
            if job is None:
                continue
            job.state = "processing"
            job.attempts += 1
            job.lease_until = now_utc() + timedelta(seconds=30)
            db.commit()
            db.refresh(job)
            job.state = "needs_review"
            job.lease_until = None
            job.updated_at = now_utc()
            item = db.scalar(
                select(UploadBatchItem).where(
                    UploadBatchItem.upload_event_id == job.upload_event_id
                )
            )
            if item is not None and item.state == "uploaded":
                item.state = "needs_review"
            outbox = db.scalar(select(OutboxEvent).where(OutboxEvent.job_id == job.id))
            if outbox is not None:
                outbox.delivered = True
            db.commit()


app = FastAPI(
    title="JailDocs local API",
    version="0.1.0",
    lifespan=lifespan,
    responses={422: {"model": s.ErrorEnvelope}},
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_origin_guard(request: Request, call_next: Any) -> Any:
    origin = request.headers.get("origin")
    if origin:
        parsed = urlsplit(origin)
        allowed_origins = {"127.0.0.1", "localhost", "testserver"}
        if parsed.scheme != "http" or parsed.hostname not in allowed_origins:
            return JSONResponse(status_code=403, content={"detail": "Origin is not allowed"})
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    envelope = s.ErrorEnvelope(
        error=s.ErrorDetail(code="VALIDATION_ERROR", message="Request violates its contract"),
        request_id=uuid4(),
    )
    return JSONResponse(status_code=422, content=envelope.model_dump(mode="json"))


@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    codes = {
        401: ("UNAUTHORIZED", "A valid local session is required"),
        403: ("FORBIDDEN", "Request is not allowed"),
        404: ("NOT_FOUND", "Requested item was not found"),
        409: ("CONFLICT", "Request conflicts with the current item state"),
        422: ("VALIDATION_ERROR", "Request violates its contract"),
    }
    code, message = codes.get(exc.status_code, ("REQUEST_ERROR", "Request could not be completed"))
    envelope = s.ErrorEnvelope(error=s.ErrorDetail(code=code, message=message), request_id=uuid4())
    return JSONResponse(status_code=exc.status_code, content=envelope.model_dump(mode="json"))


@app.get("/api/v1/health")
def health() -> dict[str, object]:
    return {"status": "ready", "stage": 1, "persistence_enabled": True, "spec_version": "1.4"}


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
        raise HTTPException(status_code=422, detail="Project name must contain 1 to 240 characters")
    project = Project(name=name)
    db.add(project)
    db.flush()
    db.add(ProjectAccess(actor_id=actor.id, project_id=project.id, role="owner_ui"))
    db.commit()
    return {"id": project.id, "name": project.name}


@app.post("/api/v1/upload-batches", status_code=201)
def create_batch(
    body: s.CreateUploadBatch, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, object]:
    require_project_access(db, actor, str(body.project_id))
    if body.default_zone_id:
        zone = db.get(Zone, str(body.default_zone_id))
        if zone is None or zone.project_id != str(body.project_id):
            raise HTTPException(status_code=422, detail="Unknown default zone for project")
    if body.default_discipline_id:
        discipline = db.get(Discipline, str(body.default_discipline_id))
        attached = db.get(
            ProjectDiscipline, (str(body.project_id), str(body.default_discipline_id))
        )
        if discipline is None or attached is None:
            raise HTTPException(status_code=422, detail="Unknown discipline for project")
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
        "items": [
            {
                "id": item.id,
                "client_item_key": item.client_item_key,
                "display_name": item.display_name,
                "state": item.state,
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
        raise HTTPException(status_code=404, detail="Batch not found")
    require_project_access(db, actor, batch.project_id)
    return batch_result(db, batch)


@app.post("/api/v1/uploads", status_code=201)
async def upload_file(
    batch_id: UUID,
    client_item_key: str,
    file: UploadFile = File(...),
    actor: Actor = Depends(authenticate),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    batch = db.scalar(
        select(UploadBatch)
        .options(selectinload(UploadBatch.items))
        .where(UploadBatch.id == str(batch_id))
    )
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    require_project_access(db, actor, batch.project_id)
    item = next((row for row in batch.items if row.client_item_key == client_item_key), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Batch item not found")
    if item.state in {"uploaded", "processing", "needs_review", "imported", "reused"}:
        return {"item_id": item.id, "state": item.state, "reused_request": True}
    claimed = db.execute(
        update(UploadBatchItem)
        .where(UploadBatchItem.id == item.id, UploadBatchItem.state.in_(["pending", "failed"]))
        .values(state="uploading", error_code=None, error_message=None)
    )
    if claimed.rowcount != 1:  # type: ignore[attr-defined]
        raise HTTPException(status_code=409, detail="Batch item is already being uploaded")
    db.commit()
    db.refresh(item)
    try:
        content = await file.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise ValueError("File exceeds 100 MiB limit")
        validate_source_container(item.display_name, content)
        digest, size, _path = save_blob(content)
        blob = db.scalar(select(Blob).where(Blob.sha256 == digest))
        reused = blob is not None
        if blob is None:
            blob = Blob(sha256=digest, size_bytes=size)
            db.add(blob)
            db.flush()
        event = UploadEvent(
            project_id=batch.project_id,
            blob_id=blob.id,
            actor_id=actor.id,
            display_name=item.display_name,
            media_type=file.content_type or "application/octet-stream",
        )
        db.add(event)
        db.flush()
        component = ImportComponent(upload_event_id=event.id, project_id=batch.project_id)
        job = Job(
            project_id=batch.project_id, upload_event_id=event.id, kind="intake", state="queued"
        )
        db.add_all([component, job])
        db.flush()
        db.add(OutboxEvent(job_id=job.id))
        db.flush()
        db.add(Staging(project_id=batch.project_id, upload_event_id=event.id))
        item.upload_event_id = event.id
        item.state = "reused" if reused else "uploaded"
        db.commit()
        return {
            "item_id": item.id,
            "upload_id": event.id,
            "blob_id": blob.id,
            "sha256": digest,
            "size_bytes": size,
            "state": item.state,
            "processing": "queued_for_review",
        }
    except (ValueError, OSError) as exc:
        db.rollback()
        db.refresh(item)
        item.state = "failed"
        item.error_code = "UPLOAD_FAILED"
        item.error_message = str(exc)[:240]
        db.commit()
        raise HTTPException(
            status_code=422, detail="File could not be stored within upload limits"
        ) from exc
    finally:
        await file.close()


@app.post("/api/v1/ingest/auto", status_code=202)
def ingest(
    body: s.IngestAuto, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    require_project_access(db, actor, str(body.project_id))
    event = db.get(UploadEvent, str(body.upload_id))
    if event is None or event.project_id != str(body.project_id):
        raise HTTPException(status_code=404, detail="Upload not found")
    job = Job(project_id=event.project_id, upload_event_id=event.id, kind="intake", state="queued")
    db.add(job)
    db.flush()
    db.add(OutboxEvent(job_id=job.id))
    db.commit()
    return {"job_id": job.id, "state": job.state, "stage": "intake_only"}


@app.post("/api/v1/backups", status_code=201)
def create_backup(
    actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, str]:
    # Backup is local-only and requires an authenticated local session.
    del actor, db
    try:
        target = backup_path()
        backup(target)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Backup verification failed") from exc
    return {"state": "verified", "path": str(target), "manifest": str(target / "manifest.json")}


@app.get("/api/v1/jobs/{job_id}")
def get_job(
    job_id: UUID, actor: Actor = Depends(authenticate), db: Session = Depends(get_db)
) -> dict[str, object]:
    job = db.get(Job, str(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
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


@app.post("/api/v1/staging/{staging_id}/commit", responses=RESPONSES, status_code=501)
def commit(staging_id: UUID, body: s.CommitStaging) -> JSONResponse:
    del staging_id, body
    return JSONResponse(
        status_code=501, content={"detail": "Review commit is implemented in stage 2"}
    )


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
