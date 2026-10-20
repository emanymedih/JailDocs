# ruff: noqa: E402
import asyncio
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

TEST_DATA = os.environ["JAILDOCS_DATA_DIR"]  # configured once by conftest.py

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


def token() -> str:
    return (Path(TEST_DATA) / "config" / "session.token").read_text(encoding="utf-8")


def test_health_discloses_stage_and_persistence():
    with TestClient(app) as client:
        assert client.get("/api/v1/health").json() == {
            "status": "ready",
            "stage": 2,
            "spec_version": "1.4",
            "persistence_enabled": True,
        }
        if (ROOT / "frontend" / "dist" / "index.html").is_file():
            page = client.get("/")
            assert page.status_code == 200
            assert "JailDocs" in page.text


def test_upload_batch_requires_session_and_valid_project_scope():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/upload-batches",
            json={
                "project_id": str(uuid4()),
                "default_zone_id": str(uuid4()),
                "items": [{"client_item_key": "1", "display_name": "УПД.pdf"}],
            },
        )
        assert response.status_code == 401
        headers = {"Authorization": f"Bearer {token()}"}
        denied = client.post(
            "/api/v1/upload-batches",
            headers=headers,
            json={
                "project_id": str(uuid4()),
                "default_zone_id": str(uuid4()),
                "items": [{"client_item_key": "1", "display_name": "УПД.pdf"}],
            },
        )
    assert denied.status_code == 404


def test_catalogs_are_project_scoped_and_upload_requires_zone():
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        project = client.post(
            "/api/v1/projects", headers=headers, json={"name": "Каталог проекта"}
        ).json()
        other_project = client.post(
            "/api/v1/projects", headers=headers, json={"name": "Другой проект"}
        ).json()
        zone_response = client.post(
            "/api/v1/zones",
            headers=headers,
            json={"project_id": project["id"], "name": "Секция А"},
        )
        assert zone_response.status_code == 201
        zone = zone_response.json()
        assert client.get(f"/api/v1/zones/{zone['id']}", headers=headers).json() == zone
        assert client.get(f"/api/v1/zones?project_id={project['id']}", headers=headers).json() == [
            zone
        ]
        assert (
            client.get(f"/api/v1/zones?project_id={other_project['id']}", headers=headers).json()
            == []
        )
        assert (
            client.post(
                "/api/v1/zones",
                headers=headers,
                json={"project_id": other_project["id"], "name": "Секция А"},
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/upload-batches",
                headers=headers,
                json={
                    "project_id": project["id"],
                    "items": [{"client_item_key": "no-zone", "display_name": "УПД.pdf"}],
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/upload-batches",
                headers=headers,
                json={
                    "project_id": project["id"],
                    "default_zone_id": str(uuid4()),
                    "items": [{"client_item_key": "wrong-zone", "display_name": "УПД.pdf"}],
                },
            ).status_code
            == 422
        )


def test_crew_material_and_unit_catalog_routes():
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        project = client.post(
            "/api/v1/projects", headers=headers, json={"name": "Справочники"}
        ).json()
        for path, name in (("crews", "Монтажники"), ("materials", "Кабель FRLS")):
            created = client.post(
                f"/api/v1/{path}",
                headers=headers,
                json={"project_id": project["id"], "name": name},
            )
            assert created.status_code == 201
            row = created.json()
            assert client.get(f"/api/v1/{path}/{row['id']}", headers=headers).json() == row
            assert client.get(
                f"/api/v1/{path}?project_id={project['id']}", headers=headers
            ).json() == [row]

        units = client.get("/api/v1/units", headers=headers)
        assert units.status_code == 200
        assert {unit["code"] for unit in units.json()} >= {"m", "pcs", "pack", "set"}
        created_unit = client.post(
            "/api/v1/units",
            headers=headers,
            json={"code": "box", "name": "кор.", "dimension": "count", "allowed_scale": 0},
        )
        assert created_unit.status_code == 201
        assert (
            client.get(f"/api/v1/units/{created_unit.json()['id']}", headers=headers).json()
            == created_unit.json()
        )
        with sqlite3.connect(Path(TEST_DATA) / "jaildocs.sqlite3") as connection:
            connection.execute("DELETE FROM units WHERE id = ?", (created_unit.json()["id"],))


def test_validation_error_does_not_echo_input():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/upload-batches",
            headers={"Authorization": f"Bearer {token()}"},
            json={"secret": "sensitive"},
        )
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
                "default_zone_id": str(uuid4()),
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


def test_openapi_is_valid_and_later_domain_operations_remain_closed():
    schema = app.openapi()
    validate(schema)
    for path, methods in schema["paths"].items():
        if path.endswith("health"):
            continue
        for operation in methods.values():
            if "501" in operation["responses"]:
                assert not any(code.startswith("2") for code in operation["responses"])


def test_upload_deduplicates_bytes_and_persists_project_scoped_records():
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token()}"}
        project = client.post(
            "/api/v1/projects", headers=headers, json={"name": "ЦВСИГ — АБК"}
        ).json()
        zone = client.post(
            "/api/v1/zones",
            headers=headers,
            json={"project_id": project["id"], "name": "АБК"},
        ).json()
        items = [
            {"client_item_key": "first", "display_name": "УПД № 7.pdf"},
            {"client_item_key": "repeat", "display_name": "копия УПД.pdf"},
            {"client_item_key": "bad", "display_name": "empty.pdf"},
        ]
        batch = client.post(
            "/api/v1/upload-batches",
            headers=headers,
            json={"project_id": project["id"], "default_zone_id": zone["id"], "items": items},
        ).json()
        one = client.post(
            f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=first",
            headers=headers,
            files={"file": ("УПД № 7.pdf", b"%PDF-1.7\nsource-bytes", "application/pdf")},
        )
        two = client.post(
            f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=repeat",
            headers=headers,
            files={"file": ("copy.pdf", b"%PDF-1.7\nsource-bytes", "application/pdf")},
        )
        assert (one.status_code, two.status_code) == (201, 200)  # 200 = bytes already known
        assert one.json()["sha256"] == two.json()["sha256"]
        assert one.json()["reused"] is False and two.json()["reused"] is True
        with sqlite3.connect(Path(TEST_DATA) / "jaildocs.sqlite3") as connection:
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                connection.execute("DELETE FROM blobs")
            connection.rollback()
        refreshed = client.get(f"/api/v1/upload-batches/{batch['id']}", headers=headers).json()
        assert {item["state"] for item in refreshed["items"]} <= {
            "uploaded",
            "needs_review",
            "pending",
        }
        assert refreshed["reused_count"] == 1  # reuse is a mark, not a pipeline state
        bad = client.post(
            f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=bad",
            headers=headers,
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        assert bad.status_code == 422
        assert bad.json()["error"]["code"] == "INVALID_FILE"
        retried = client.post(
            f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=bad",
            headers=headers,
            files={"file": ("fixed.pdf", b"%PDF-1.7\nfixed-source", "application/pdf")},
        )
        assert retried.status_code == 201
        backup_result = client.post("/api/v1/backups", headers=headers).json()
        assert backup_result["state"] == "verified"
        assert TEST_DATA not in json.dumps(backup_result)  # no absolute paths in API responses
        backup_dir = Path(TEST_DATA, "backups", backup_result["backup_id"])
        manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["complete"] is True
        assert (backup_dir / "jaildocs.sqlite3").is_file()
    # A second app lifecycle exercises migration idempotence and persisted project data.
    with TestClient(app) as restarted:
        headers = {"Authorization": f"Bearer {token()}"}
        assert any(
            project["name"] == "ЦВСИГ — АБК"
            for project in restarted.get("/api/v1/projects", headers=headers).json()
        )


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
