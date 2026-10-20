import asyncio
import json
import os
import re
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from app.api import app
from app.registry import TOOLS
from app.schemas import (
    CreateUploadBatch,
    CreateWorkRevision,
    DateRange,
    ErrorEnvelope,
    FindQualityDocuments,
    PrepareWorkUpload,
    Quantity,
    SearchSources,
)
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openapi_spec_validator import validate
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]


def test_health_discloses_stage_and_no_persistence():
    with TestClient(app) as client:
        assert client.get("/api/v1/health").json() == {
            "status": "contract_only",
            "stage": 0,
            "spec_version": "1.4",
            "persistence_enabled": False,
        }


def test_valid_batch_never_reports_fake_success():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/upload-batches",
            json={
                "project_id": str(uuid4()),
                "items": [{"client_item_key": "1", "display_name": "УПД.pdf"}],
            },
        )
    assert response.status_code == 501
    assert ErrorEnvelope.model_validate(response.json()).error.code == "NOT_IMPLEMENTED"


def test_validation_error_does_not_echo_input():
    with TestClient(app) as client:
        response = client.post("/api/v1/upload-batches", json={"secret": "sensitive"})
    assert response.status_code == 422
    ErrorEnvelope.model_validate(response.json())
    assert "sensitive" not in response.text


def test_project_scope_and_unique_batch_item_required():
    with pytest.raises(ValidationError):
        SearchSources.model_validate({"query": "00884/26", "filters": {}})
    with pytest.raises(ValidationError):
        CreateUploadBatch.model_validate(
            {
                "project_id": str(uuid4()),
                "items": [{"client_item_key": "same", "display_name": "a.pdf"}] * 2,
            }
        )


def test_ambiguous_search_and_dates_rejected():
    with pytest.raises(ValidationError):
        FindQualityDocuments()
    with pytest.raises(ValidationError):
        DateRange.model_validate({"start": "2026-09-21", "end": "2026-09-05"})


@pytest.mark.parametrize("filename", ["../a.docx", "C:\\a.docx", "a/b.docx", "a.pdf"])
def test_upload_ticket_rejects_paths_and_other_formats(filename):
    with pytest.raises(ValidationError):
        PrepareWorkUpload.model_validate(
            {
                "workdoc_id": str(uuid4()),
                "expected_revision_id": None,
                "filename": filename,
                "size_bytes": 100,
            }
        )


def test_revision_requires_explicit_expected_revision_and_real_version():
    body = {
        "workdoc_id": str(uuid4()),
        "upload_id": str(uuid4()),
        "context_id": str(uuid4()),
        "expected_context_version": 1,
        "change_note": "Review edit",
        "idempotency_key": "revision-1",
    }
    with pytest.raises(ValidationError):
        CreateWorkRevision.model_validate(body)
    assert CreateWorkRevision.model_validate({**body, "expected_revision_id": None})
    with pytest.raises(ValidationError):
        CreateWorkRevision.model_validate(
            {
                **body,
                "expected_revision_id": None,
                "expected_context_version": True,
            }
        )


def test_quantity_transport_uses_exact_strings():
    from pydantic import TypeAdapter

    adapter = TypeAdapter(Quantity)
    assert adapter.validate_python("239.9") == "239.9"
    for value in [239.9, "239,9", "1.0000001", "NaN", "-1"]:
        with pytest.raises(ValidationError):
            adapter.validate_python(value)


def test_openapi_is_valid_and_all_preview_writes_are_unavailable():
    schema = app.openapi()
    validate(schema)
    for path, methods in schema["paths"].items():
        if path.endswith("health"):
            continue
        for operation in methods.values():
            assert "501" in operation["responses"]
            assert not any(code.startswith("2") for code in operation["responses"])


def test_mcp_catalog_covers_spec_and_marks_write_permissions():
    spec = (ROOT / "SPEC.md").read_text(encoding="utf-8")
    section = spec.split("## 23 ", 1)[1].split("## 24 ", 1)[0]
    expected = set(re.findall(r"^\| ([a-z]+_[a-z_]+) \|", section, flags=re.MULTILINE))
    assert expected == {tool.name for tool in TOOLS}
    assert {tool.name for tool in TOOLS if not tool.read_only} == {
        "prepare_work_upload",
        "create_work_revision",
        "build_quality_package",
    }


def test_real_mcp_stdio_handshake_tools_and_failure():
    async def exercise():
        env = {**os.environ, "PYTHONPATH": str(ROOT / "backend")}
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp_server"],
            env=env,
        )
        async with asyncio.timeout(20):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    assert {tool.name for tool in listed.tools} == {t.name for t in TOOLS}
                    assert len(listed.tools) == 14
                    assert len((await session.list_resource_templates()).resourceTemplates) == 3
                    result = await session.call_tool("get_material", {"material_id": str(uuid4())})
                    assert result.isError is True
                    assert json.loads(result.content[0].text)["error"]["code"] == "NOT_IMPLEMENTED"
                    invalid = await session.call_tool("get_material", {"material_id": "not-a-uuid"})
                    assert invalid.isError is True

    asyncio.run(exercise())
