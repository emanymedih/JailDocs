"""B02 end-to-end parsing, candidate review, provenance and idempotent commit."""

import os
from pathlib import Path
from uuid import uuid4

from app.api import app
from app.db import SessionLocal
from app.models import Material, ProjectAccess, ReviewEvent
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

TEST_DATA = Path(os.environ["JAILDOCS_DATA_DIR"])
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"


def headers() -> dict[str, str]:
    token = (TEST_DATA / "config" / "session.token").read_text(encoding="utf-8")
    return {"Authorization": f"Bearer {token}"}


def upload_csv(client: TestClient, filename: str) -> tuple[dict, dict]:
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
    content = (FIXTURES / filename).read_bytes()
    uploaded = client.post(
        f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=procurement",
        headers=auth,
        files={"file": (filename, content, "text/csv")},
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
        assert len(parsed["items"][0]["provenance"]) == 6
        parsed_again = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"], "doc_kind": "UPD"},
        )
        assert parsed_again.json()["id"] == parsed["id"]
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
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(ReviewEvent)) == 1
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
