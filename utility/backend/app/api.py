"""Stage 0 HTTP surface: health plus explicitly unavailable contract examples."""

from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import schemas as s

app = FastAPI(title="JailDocs contract preview", version="0.0.0")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


def unavailable() -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content=s.ErrorEnvelope(
            error=s.ErrorDetail(
                code="NOT_IMPLEMENTED",
                message="Stage 0 contract preview. Domain operations are unavailable.",
            ),
            request_id=uuid4(),
        ).model_dump(mode="json"),
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    # Do not reflect source contents or credentials in an error envelope.
    return JSONResponse(
        status_code=422,
        content=s.ErrorEnvelope(
            error=s.ErrorDetail(code="VALIDATION_ERROR", message="Request violates its contract"),
            request_id=uuid4(),
        ).model_dump(mode="json"),
    )


@app.get("/api/v1/health", response_model=s.Health)
def health() -> s.Health:
    return s.Health()


RESPONSES: dict[int | str, dict[str, Any]] = {
    501: {"model": s.ErrorEnvelope},
    422: {"model": s.ErrorEnvelope},
}


@app.post("/api/v1/upload-batches", responses=RESPONSES, status_code=501)
def create_batch(body: s.CreateUploadBatch) -> JSONResponse:
    return unavailable()


@app.get("/api/v1/upload-batches/{batch_id}", responses=RESPONSES, status_code=501)
def get_batch(batch_id: UUID) -> JSONResponse:
    return unavailable()


@app.post("/api/v1/ingest/auto", responses=RESPONSES, status_code=501)
def ingest(body: s.IngestAuto) -> JSONResponse:
    return unavailable()


@app.post("/api/v1/staging/{staging_id}/commit", responses=RESPONSES, status_code=501)
def commit(staging_id: UUID, body: s.CommitStaging) -> JSONResponse:
    return unavailable()


@app.post("/api/v1/search", responses=RESPONSES, status_code=501)
def search(body: s.SearchSources) -> JSONResponse:
    return unavailable()


@app.post("/api/v1/completeness/check", responses=RESPONSES, status_code=501)
def completeness(body: s.CheckCompleteness) -> JSONResponse:
    return unavailable()


@app.post(
    "/api/v1/working-documents/{workdoc_id}/upload-ticket", responses=RESPONSES, status_code=501
)
def upload_ticket(workdoc_id: UUID, body: s.PrepareWorkUpload) -> JSONResponse:
    return unavailable()


@app.post("/api/v1/working-documents/{workdoc_id}/revisions", responses=RESPONSES, status_code=501)
def revision(workdoc_id: UUID, body: s.CreateWorkRevision) -> JSONResponse:
    return unavailable()
