"""B02 end-to-end parsing, candidate review, provenance and idempotent commit."""

import os
import sqlite3
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from app.api import app
from app.db import SessionLocal
from app.models import (
    FieldObservation,
    Material,
    ProjectAccess,
    ProjectMaterialPosition,
    ReviewEvent,
)
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import delete, func, select

TEST_DATA = Path(os.environ["JAILDOCS_DATA_DIR"])
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"


def headers() -> dict[str, str]:
    token = (TEST_DATA / "config" / "session.token").read_text(encoding="utf-8")
    return {"Authorization": f"Bearer {token}"}


def upload_csv(
    client: TestClient, filename: str, content: bytes | None = None
) -> tuple[dict, dict]:
    auth = headers()
    project = client.post(
        "/api/v1/projects", headers=auth, json={"name": f"Procurement {uuid4()}"}
    ).json()
    zone = client.post(
        "/api/v1/zones",
        headers=auth,
        json={"project_id": project["id"], "name": "АБК"},
    ).json()
    batch = client.post(
        "/api/v1/upload-batches",
        headers=auth,
        json={
            "project_id": project["id"],
            "default_zone_id": zone["id"],
            "items": [{"client_item_key": "procurement", "display_name": filename}],
        },
    ).json()
    if content is None:
        content = (FIXTURES / filename).read_bytes()
    uploaded = client.post(
        f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=procurement",
        headers=auth,
        files={
            "file": (
                filename,
                content,
                "application/pdf" if filename.endswith("pdf") else "text/csv",
            )
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    return project, uploaded.json()


def add_materials(client: TestClient, project: dict, count: int) -> None:
    names = [
        "Кабель КПСнг(А)-FRHF 1x2x0,5",
        "Кабель КПСнг(А)-FRHF 1x2x1,0",
        "Кабель КПСнг(А)-FRLS 1x2x0,5",
        "Труба ПВХ гофрированная Ø20",
        "Труба ПВХ гладкая Ø20",
        "Скоба СМД 19–20",
        "Огнезащитный состав",
        "Коробка монтажная",
        "Гильза кабельная",
        "Маркировка кабеля",
    ]
    auth = headers()
    for name in names[:count]:
        response = client.post(
            "/api/v1/materials",
            headers=auth,
            json={"project_id": project["id"], "name": name},
        )
        assert response.status_code == 201


def test_a02_parse_keeps_ten_rows_and_review_commit_is_atomic_and_idempotent():
    with TestClient(app) as client:
        project, upload = upload_csv(client, "upd_10.csv")
        add_materials(client, project, 10)
        parsed_response = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "doc_kind": "UPD"},
        )
        assert parsed_response.status_code == 201, parsed_response.text
        parsed = parsed_response.json()
        assert len(parsed["items"]) == 10
        assert parsed["items"][0]["raw_name"].startswith("Кабель КПСнг")
        assert parsed["items"][0]["raw_quantity"] == "300"
        assert parsed["items"][0]["unit_id"] is not None
        assert parsed["items"][-1]["review_status"] == "incomplete"
        assert parsed["items"][0]["candidates"]
        assert parsed["items"][0]["material_id"] is None
        positions_before = {row["registry_position_id"] for row in parsed["items"]}
        assert len(positions_before) == 10
        registry = client.get(
            "/api/v1/project-material-positions",
            headers=headers(),
            params={"project_id": project["id"]},
        )
        assert registry.status_code == 200, registry.text
        assert {row["id"] for row in registry.json()} == positions_before
        assert all(row["document_status"] == "no_files" for row in registry.json())
        assert all(row["material_id"] is None for row in registry.json())
        assert len(parsed["items"][0]["provenance"]) == 6
        parsed_again = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "doc_kind": "UPD"},
        )
        assert parsed_again.json()["id"] == parsed["id"]
        assert {
            row["registry_position_id"] for row in parsed_again.json()["items"]
        } == positions_before
        accepted = sorted(
            observation_id
            for item in parsed["items"]
            for observation_id in item["provenance"].values()
        )
        first = parsed["items"][0]
        body = {
            "expected_staging_version": parsed["staging_version"],
            "accepted_observation_ids": accepted,
            "decisions": {
                first["source_row_key"]: {
                    "action": "confirm_existing",
                    "material_id": first["candidates"][0]["material_id"],
                }
            },
        }
        key_headers = headers() | {"Idempotency-Key": f"commit-{uuid4()}"}
        url = f"/api/v1/staging/{parsed['staging_id']}/commit"
        committed = client.post(url, headers=key_headers, json=body)
        assert committed.status_code == 200, committed.text
        same = client.post(url, headers=key_headers, json=body)
        assert same.status_code == 200
        final = same.json()
        assert final["items"][0]["material_id"] == first["candidates"][0]["material_id"]
        first_position = client.get(
            f"/api/v1/project-material-positions/{first['registry_position_id']}",
            headers=headers(),
        ).json()
        assert first_position["material_id"] == final["items"][0]["material_id"]
        assert first_position["id"] in positions_before
        with SessionLocal() as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(ReviewEvent)
                    .where(
                        ReviewEvent.project_id == project["id"],
                        ReviewEvent.action == "procurement_review_commit",
                    )
                )
                == 1
            )
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(Material)
                    .where(Material.project_id == project["id"])
                )
                == 10
            )
        stale = client.post(
            url,
            headers=headers() | {"Idempotency-Key": f"stale-{uuid4()}"},
            json=body,
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "VERSION_CONFLICT"


def test_uc01_fourteen_rows_separate_candidates_proposals_and_unmatched():
    with TestClient(app) as client:
        project, upload = upload_csv(client, "procurement_uc01_14.csv")
        add_materials(client, project, 10)
        response = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "doc_kind": "UPD"},
        )
        assert response.status_code == 201, response.text
        items = response.json()["items"]
        assert len(items) == 14
        assert sum(bool(item["candidates"]) for item in items) == 10, [
            (item["source_row_key"], item["raw_name"]) for item in items if item["candidates"]
        ]
        assert sum(item["proposal_available"] for item in items) == 2
        assert sum(not item["candidates"] and not item["proposal_available"] for item in items) == 2
        assert all(item["material_id"] is None for item in items)
        assert len({item["registry_position_id"] for item in items}) == 14
        accepted = sorted(
            observation_id for item in items for observation_id in item["provenance"].values()
        )
        decisions = {
            item["source_row_key"]: {
                "action": "create_material" if item["proposal_available"] else "leave_unmatched"
            }
            for item in items
        }
        doc = response.json()
        committed = client.post(
            f"/api/v1/staging/{doc['staging_id']}/commit",
            headers=headers() | {"Idempotency-Key": f"uc01-{uuid4()}"},
            json={
                "expected_staging_version": doc["staging_version"],
                "accepted_observation_ids": accepted,
                "decisions": decisions,
            },
        )
        assert committed.status_code == 200, committed.text
        assert sum(item["match_status"] == "confirmed" for item in committed.json()["items"]) == 2
        with SessionLocal() as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(Material)
                    .where(Material.project_id == project["id"])
                )
                == 12
            )


def test_conflicting_token_candidate_is_visible_but_never_auto_confirmed():
    with TestClient(app) as client:
        project, upload = upload_csv(client, "upd_10.csv")
        auth = headers()
        client.post(
            "/api/v1/materials",
            headers=auth,
            json={"project_id": project["id"], "name": "Скоба СМО 19–20"},
        )
        client.post(
            "/api/v1/materials",
            headers=auth,
            json={"project_id": project["id"], "name": "Кабель КПСнг(А)-FRLS 1x2x0,5"},
        )
        parsed = client.post(
            "/api/v1/procurement-documents/parse",
            headers=auth,
            json={"upload_id": upload["upload_id"], "doc_kind": "UPD"},
        ).json()
        bracket = next(item for item in parsed["items"] if "СМД" in item["raw_name"])
        assert bracket["material_id"] is None
        assert any(
            any(
                "СМД" in conflict and "СМО" in conflict
                for conflict in candidate["blocking_conflicts"]
            )
            for candidate in bracket["candidates"]
        )
        cable = next(item for item in parsed["items"] if "FRHF" in item["raw_name"])
        assert any(
            any(
                "FRHF" in conflict and "FRLS" in conflict
                for conflict in candidate["blocking_conflicts"]
            )
            for candidate in cable["candidates"]
        )
        with SessionLocal() as db:
            db.execute(delete(ProjectAccess).where(ProjectAccess.project_id == project["id"]))
            db.commit()
        scoped = client.get(f"/api/v1/procurement-documents/{parsed['id']}", headers=auth)
        assert scoped.status_code == 404
        hidden = client.get(
            f"/api/v1/project-material-positions/{bracket['registry_position_id']}",
            headers=auth,
        )
        assert hidden.status_code == 404
        source = client.get(f"/api/v1/procurement-documents/{parsed['id']}/file", headers=auth)
        assert source.status_code == 404
        assert (
            client.get(f"/api/v1/uploads/{upload['upload_id']}/file", headers=auth).status_code
            == 404
        )


def test_registry_kind_review_and_project_scope():
    with TestClient(app) as client:
        project, upload = upload_csv(client, "upd_10.csv")
        parsed = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"]},
        ).json()
        position_id = parsed["items"][0]["registry_position_id"]
        url = f"/api/v1/project-material-positions/{position_id}"
        changed = client.patch(
            url, headers=headers(), json={"kind": "equipment", "expected_version": 1}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["row_version"] == 2
        assert client.get(url, headers=headers()).json()["kind"] == "equipment"
        assert (
            client.patch(
                url, headers=headers(), json={"kind": "material", "expected_version": 1}
            ).status_code
            == 409
        )
        another = client.post(
            "/api/v1/projects", headers=headers(), json={"name": f"Other {uuid4()}"}
        ).json()
        assert (
            client.get(
                "/api/v1/project-material-positions",
                headers=headers(),
                params={"project_id": another["id"]},
            ).json()
            == []
        )
        with SessionLocal() as db:
            assert db.get(ProjectMaterialPosition, position_id).project_id == project["id"]
        with sqlite3.connect(TEST_DATA / "jaildocs.sqlite3") as connection:
            with pytest.raises(sqlite3.IntegrityError, match="position project mismatch"):
                connection.execute(
                    "UPDATE project_material_positions SET project_id=? WHERE id=?",
                    (another["id"], position_id),
                )


def test_0004_backfills_existing_rows_without_changing_review_links(tmp_path: Path):
    with TestClient(app) as client:
        project, upload = upload_csv(client, "upd_10.csv")
        add_materials(client, project, 1)
        parsed = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"]},
        ).json()
        first = parsed["items"][0]
        reviewed = client.post(
            f"/api/v1/staging/{parsed['staging_id']}/commit",
            headers=headers() | {"Idempotency-Key": f"backfill-{uuid4()}"},
            json={
                "expected_staging_version": parsed["staging_version"],
                "accepted_observation_ids": list(first["provenance"].values()),
                "decisions": {
                    first["source_row_key"]: {
                        "action": "confirm_existing",
                        "material_id": first["candidates"][0]["material_id"],
                    }
                },
            },
        )
        assert reviewed.status_code == 200, reviewed.text
        # Existing rows from stage 2 are represented by a copy downgraded to 0003.
        target = tmp_path / "existing.sqlite3"
        with (
            sqlite3.connect(TEST_DATA / "jaildocs.sqlite3") as source,
            sqlite3.connect(target) as copy,
        ):
            source.backup(copy)
    utility = Path(__file__).resolve().parents[2]
    env = {**os.environ, "JAILDOCS_DATABASE_URL": f"sqlite:///{target}"}
    for action, version in (("downgrade", "c3d4e5f6a7b8"), ("upgrade", "head")):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(utility / "alembic.ini"), action, version],
            cwd=utility,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        position = connection.execute(
            "SELECT p.project_id, p.material_id, p.source_procurement_item_id "
            "FROM project_material_positions p WHERE p.source_procurement_item_id=?",
            (first["id"],),
        ).fetchone()
        assert position == (project["id"], first["candidates"][0]["material_id"], first["id"])
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM project_material_positions WHERE project_id=?",
                (project["id"],),
            ).fetchone()[0]
            == 10
        )
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_text_pdf_creates_positions_and_page_anchors_before_review():
    with TestClient(app) as client:
        project, upload = upload_csv(client, "upd_text_2.pdf")
        response = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"]},
        )
        assert response.status_code == 201, response.text
        items = response.json()["items"]
        source = client.get(
            f"/api/v1/procurement-documents/{response.json()['id']}/file", headers=headers()
        )
        assert source.status_code == 200
        assert source.content == (FIXTURES / "upd_text_2.pdf").read_bytes()
        assert len(items) == 2
        assert items[0]["raw_name"].startswith("Кабель")
        assert items[1]["raw_name"].startswith("Скоба")
        assert all(item["source_row_key"].startswith("pdf:p1:r") for item in items)
        assert (
            len(
                client.get(
                    "/api/v1/project-material-positions",
                    headers=headers(),
                    params={"project_id": project["id"]},
                ).json()
            )
            == 2
        )


def test_image_only_pdf_reports_ocr_required_without_fabricated_positions():
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    output = BytesIO()
    writer.write(output)
    with TestClient(app) as client:
        project, upload = upload_csv(client, "scan.pdf", output.getvalue())
        original = client.get(f"/api/v1/uploads/{upload['upload_id']}/file", headers=headers())
        assert original.status_code == 200 and original.content == output.getvalue()
        response = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"]},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "OCR_REQUIRED"
        registry = client.get(
            "/api/v1/project-material-positions",
            headers=headers(),
            params={"project_id": project["id"]},
        )
        assert registry.json() == []
        rows = [{"page": 1, "name": "Ручная позиция кабеля", "quantity": "12", "unit": "м"}]
        invalid = client.post(
            "/api/v1/procurement-documents/manual-rows",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "rows": [{**rows[0], "page": 2}]},
        )
        assert invalid.status_code == 422
        added = client.post(
            "/api/v1/procurement-documents/manual-rows",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "rows": rows},
        )
        assert added.status_code == 201, added.text
        position_id = added.json()["items"][0]["registry_position_id"]
        assert (
            client.get(
                "/api/v1/project-material-positions",
                headers=headers(),
                params={"project_id": project["id"]},
            ).json()[0]["id"]
            == position_id
        )
        replay = client.post(
            "/api/v1/procurement-documents/manual-rows",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "rows": rows},
        )
        assert replay.json()["items"][0]["registry_position_id"] == position_id
        with SessionLocal() as db:
            observation = db.scalar(
                select(FieldObservation).where(
                    FieldObservation.record_key == "pdf:p1:manual:r1",
                    FieldObservation.field_path == "procurement_items.raw_name",
                )
            )
            assert observation is not None
            assert observation.method == "manual" and observation.actor_id is not None
