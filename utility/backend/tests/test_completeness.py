"""B03 rules, dates, audit, stale indicators and safe unsupported requirements."""

import os
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from app.api import app
from app.db import SessionLocal
from app.models import Actor, PositionAssessment, ProjectAccess
from app.security import authenticate
from fastapi.testclient import TestClient
from test_position_quality import upload_quality
from test_procurement_api import headers, upload_csv


def ready_position(client):
    project, upload = upload_csv(client, "upd_text_2.pdf")
    doc = client.post(
        "/api/v1/procurement-documents/parse",
        headers=headers(),
        json={"upload_id": upload["upload_id"]},
    ).json()
    item = doc["items"][0]
    accepted = list(item["provenance"].values())
    response = client.post(
        f"/api/v1/staging/{doc['staging_id']}/commit",
        headers=headers() | {"Idempotency-Key": str(uuid4())},
        json={
            "expected_staging_version": doc["staging_version"],
            "accepted_observation_ids": accepted,
            "decisions": {item["source_row_key"]: {"action": "create_material"}},
        },
    )
    assert response.status_code == 200, response.text
    position_id = item["registry_position_id"]
    quality = upload_quality(client, project)
    response = client.post(
        f"/api/v1/project-material-positions/{position_id}/documents",
        headers=headers(),
        json={"upload_id": quality["upload_id"]},
    )
    assert response.status_code == 201, response.text
    return project, position_id, response.json(), quality


def get_link(client, position_id, link_id):
    card = client.get(f"/api/v1/project-material-positions/{position_id}", headers=headers()).json()
    return next(link for link in card["documents"] if link["link_id"] == link_id)


def metadata(client, position_id, link, **overrides):
    current = get_link(client, position_id, link["link_id"])
    body = {
        "document_number": "TEST-CERT-001",
        "valid_from": "2020-01-01",
        "valid_to": "2099-12-31",
        "scope_text": "KB-01, стр. 1",
    } | overrides
    response = client.patch(
        f"/api/v1/quality-documents/{link['quality_document_id']}/metadata",
        headers=headers(),
        json={
            "expected_version": current["document_version"],
            "fields": body,
            "evidence_basis": "стр. 1",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm(client, position_id, link):
    current = get_link(client, position_id, link["link_id"])
    response = client.post(
        f"/api/v1/position-quality-links/{link['link_id']}/review",
        headers=headers(),
        json={
            "expected_version": current["row_version"],
            "official_title": "Сертификат соответствия",
            "internal_category": "certificate",
            "evidence_basis": "KB-01, стр. 1",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def new_rules(client, project, mode="project", **overrides):
    rule = {
        "rule_id": "cable-cert",
        "description": "Серийный сертификат для кабеля",
        "accepted_categories": ["certificate"],
        "required_fields": ["document_number"],
    }
    response = client.post(
        "/api/v1/position-rule-sets",
        headers=headers(),
        json={
            "project_id": project["id"],
            "name": "Учебные требования" if mode == "demo" else "Правила",
            "mode": mode,
            "rules": [rule | overrides],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def approve(client, rule_set):
    response = client.post(
        f"/api/v1/position-rule-sets/{rule_set['id']}/approve",
        headers=headers(),
        json={
            "expected_version": rule_set["version"],
            "approval_basis": "Утверждено владельцем в тесте",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def assess(client, position_id, **body):
    response = client.post(
        f"/api/v1/project-material-positions/{position_id}/assess", headers=headers(), json=body
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_rules_workflow_demo_approval_and_stale_results():
    with TestClient(app) as client:
        project, position, link, _ = ready_position(client)
        assert assess(client, position)["state"] == "rules_not_configured"
        demo = new_rules(client, project, "demo")
        assert (
            client.post(
                f"/api/v1/position-rule-sets/{demo['id']}/approve",
                headers=headers(),
                json={"expected_version": demo["version"], "approval_basis": "test"},
            ).status_code
            == 422
        )
        metadata(client, position, link)
        confirm(client, position, link)
        assert assess(client, position, demo_rule_set_id=demo["id"])["state"] == "demo_ok"
        assert assess(client, position)["state"] == "rules_not_configured"
        rules = new_rules(client, project)
        assert assess(client, position)["state"] == "rules_not_configured"
        approve(client, rules)
        report = assess(client, position)
        assert report["state"] == "sufficient" and report["status"] == "OK"
        assert report["rule_set_version"] == rules["version"] and not report["stale"]
        assert report["source_versions"]["material_links"][0]["status"] == "confirmed"
        # A draft is inert; activation invalidates previous reports without rewriting history.
        next_rules = new_rules(client, project, accepted_categories=["quality_passport"])
        url = f"/api/v1/position-assessments/{report['id']}"
        assert not client.get(url, headers=headers()).json()["stale"]
        approve(client, next_rules)
        historical = client.get(url, headers=headers()).json()
        assert historical["stale"] and historical["assessed_state"] == "sufficient"
        assert historical["state"] == "stale"
        assert assess(client, position)["state"] == "insufficient"
        with SessionLocal() as db:
            original = db.get(PositionAssessment, report["id"])
            assert original.state == "sufficient"
        # No downgrade by approving an older draft.
        old_draft = new_rules(client, project)
        newer = new_rules(client, project)
        approve(client, newer)
        assert (
            client.post(
                f"/api/v1/position-rule-sets/{old_draft['id']}/approve",
                headers=headers(),
                json={"expected_version": old_draft["version"], "approval_basis": "x"},
            ).status_code
            == 409
        )


def test_dates_metadata_and_rejected_links_cannot_close_requirement():
    with TestClient(app) as client:
        project, position, link, _ = ready_position(client)
        approve(client, new_rules(client, project))
        candidate = assess(client, position)
        assert candidate["state"] == "insufficient"
        assert candidate["findings"][0]["observed"]["candidates"] == [link["link_id"]]
        metadata(client, position, link, valid_to="2021-12-31")
        confirmed = confirm(client, position, link)
        expired = assess(client, position)
        assert "VALIDITY_EXPIRED" in expired["findings"][0]["observed"]["documents"][0]["issues"]
        interval = {"start": "2021-01-01", "end": "2021-12-31"}
        assert assess(client, position, reference_interval=interval)["state"] == "sufficient"
        # Historical assessment cannot replace current indicator.
        card = client.get(
            f"/api/v1/project-material-positions/{position}", headers=headers()
        ).json()
        assert card["completeness"]["id"] == expired["id"]
        assert get_link(client, position, link["link_id"])["status"] == "confirmed"
        changed = metadata(client, position, link, valid_from="2022-01-01", valid_to=None)
        assert changed["provenance"]["valid_to"]["missing_reason"] == "not_provided"
        assert get_link(client, position, link["link_id"])["status"] == "candidate"
        assert client.get(
            f"/api/v1/position-assessments/{expired['id']}", headers=headers()
        ).json()["stale"]
        confirmed = confirm(client, position, link)
        unknown = assess(client, position)
        assert "VALIDITY_UNKNOWN" in unknown["findings"][0]["observed"]["documents"][0]["issues"]
        future = assess(client, position, reference_interval=interval)
        assert "VALIDITY_FUTURE" in future["findings"][0]["observed"]["documents"][0]["issues"]
        # Optimistic writes and interval validation.
        assert (
            client.patch(
                f"/api/v1/quality-documents/{link['quality_document_id']}/metadata",
                headers=headers(),
                json={"expected_version": 1, "fields": {}, "evidence_basis": "x"},
            ).status_code
            == 409
        )
        assert (
            client.patch(
                f"/api/v1/quality-documents/{link['quality_document_id']}/metadata",
                headers=headers(),
                json={
                    "expected_version": confirmed["document_version"],
                    "fields": {"valid_from": "2024-01-01", "valid_to": "2023-01-01"},
                    "evidence_basis": "x",
                },
            ).status_code
            == 422
        )
        rejected = client.post(
            f"/api/v1/position-quality-links/{link['link_id']}/status",
            headers=headers(),
            json={
                "expected_version": confirmed["row_version"],
                "status": "rejected",
                "reason": "Другая модель",
            },
        )
        assert rejected.status_code == 200
        assert assess(client, position)["state"] == "insufficient"
        empty = client.post(
            f"/api/v1/project-material-positions/{position}/documents/export",
            headers=headers() | {"Idempotency-Key": str(uuid4())},
            json={},
        )
        assert empty.status_code == 409


@pytest.mark.parametrize(
    "override,code",
    [
        ({"relation_scope": "batch"}, "REQUIREMENT_NOT_SUPPORTED"),
        ({"required_attachment_count": 1}, "REQUIREMENT_NOT_SUPPORTED"),
        ({"material_group": "unknown-group"}, "SELECTOR_UNKNOWN"),
        ({"position_kind": "equipment"}, "SELECTOR_UNKNOWN"),
    ],
)
def test_unsupported_or_unknown_requirements_never_green(override, code):
    with TestClient(app) as client:
        project, position, link, _ = ready_position(client)
        metadata(client, position, link)
        confirm(client, position, link)
        approve(client, new_rules(client, project, **override))
        report = assess(client, position)
        assert report["state"] == "insufficient"
        assert code in {row["code"] for row in report["findings"]}


def test_scope_reupload_and_project_access():
    with TestClient(app) as client:
        project, position, link, _ = ready_position(client)
        repeated = upload_quality(client, project)
        attached = client.post(
            f"/api/v1/project-material-positions/{position}/documents",
            headers=headers(),
            json={"upload_id": repeated["upload_id"], "relation_scope": "system"},
        )
        assert attached.status_code == 201, attached.text
        system = attached.json()
        assert system["quality_document_id"] == link["quality_document_id"]
        assert system["link_id"] != link["link_id"]
        metadata(client, position, system)
        confirm(client, position, system)
        rules = new_rules(client, project)
        approve(client, rules)
        assert assess(client, position)["state"] == "insufficient"
        approve(client, new_rules(client, project, relation_scope="system"))
        report = assess(client, position)
        assert report["state"] == "sufficient"
        other_project, other_position, _, _ = ready_position(client)
        demo = new_rules(client, other_project, "demo")
        assert (
            client.post(
                f"/api/v1/project-material-positions/{position}/assess",
                headers=headers(),
                json={"demo_rule_set_id": demo["id"]},
            ).status_code
            == 404
        )
        # A scoped owner cannot read or mutate another project's metadata, rules or reports.
        with SessionLocal() as db:
            scoped = Actor(display_name="Scoped", principal="owner_ui")
            db.add(scoped)
            db.flush()
            db.add(ProjectAccess(actor_id=scoped.id, project_id=other_project["id"]))
            db.commit()
        app.dependency_overrides[authenticate] = lambda: scoped
        try:
            assert (
                client.get(
                    f"/api/v1/position-assessments/{report['id']}", headers=headers()
                ).status_code
                == 404
            )
            assert (
                client.get(
                    "/api/v1/position-rule-sets",
                    params={"project_id": project["id"]},
                    headers=headers(),
                ).status_code
                == 404
            )
            assert (
                client.patch(
                    f"/api/v1/quality-documents/{link['quality_document_id']}/metadata",
                    headers=headers(),
                    json={"expected_version": 1, "fields": {}, "evidence_basis": "x"},
                ).status_code
                == 404
            )
        finally:
            app.dependency_overrides.clear()
        with SessionLocal() as db:
            agent = Actor(display_name="Agent", principal="agent")
            db.add(agent)
            db.flush()
            db.add(ProjectAccess(actor_id=agent.id, project_id=project["id"]))
            db.commit()
        app.dependency_overrides[authenticate] = lambda: agent
        try:
            assert (
                client.post(
                    f"/api/v1/project-material-positions/{position}/assess",
                    headers=headers(),
                    json={},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    f"/api/v1/position-rule-sets/{rules['id']}/approve",
                    headers=headers(),
                    json={"expected_version": rules["version"], "approval_basis": "x"},
                ).status_code
                == 422
            )
        finally:
            app.dependency_overrides.clear()


def test_current_date_rollover_and_immutable_database(monkeypatch):
    from app.services.domain import completeness

    with TestClient(app) as client:
        project, position, link, _ = ready_position(client)
        metadata(client, position, link)
        confirm(client, position, link)
        rules = approve(client, new_rules(client, project))
        report = assess(client, position)

        class Tomorrow(date):
            @classmethod
            def today(cls):
                return date.today() + timedelta(days=1)

        monkeypatch.setattr(completeness, "date", Tomorrow)
        assert client.get(f"/api/v1/position-assessments/{report['id']}", headers=headers()).json()[
            "stale"
        ]
        with sqlite3.connect(Path(os.environ["JAILDOCS_DATA_DIR"]) / "jaildocs.sqlite3") as db:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(
                    "UPDATE position_rule_sets SET rules_json='[]' WHERE id=?", (rules["id"],)
                )
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("DELETE FROM position_assessments WHERE id=?", (report["id"],))


def test_populated_0005_upgrade_preserves_quality_and_audit(tmp_path):
    with TestClient(app) as client:
        _, position, link, _ = ready_position(client)
        confirm(client, position, link)
        target = tmp_path / "upgrade.sqlite3"
        with (
            sqlite3.connect(Path(os.environ["JAILDOCS_DATA_DIR"]) / "jaildocs.sqlite3") as source,
            sqlite3.connect(target) as copied,
        ):
            source.backup(copied)
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "JAILDOCS_DATABASE_URL": f"sqlite:///{target}"}
    for operation, version in (
        ("downgrade", "e5f6a7b8c9d0"),
        ("upgrade", "head"),
        ("upgrade", "head"),
    ):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", operation, version],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    with sqlite3.connect(target) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute(
            "SELECT status FROM position_quality_links WHERE id=?", (link["link_id"],)
        ).fetchone() == ("confirmed",)
        assert db.execute(
            "SELECT row_version, provenance_map FROM quality_documents WHERE id=?",
            (link["quality_document_id"],),
        ).fetchone() == (1, "{}")


def test_idempotency_and_corrupt_blob_blocks_sufficiency():
    from app.db import data_dir
    from app.models import Blob, QualityDocument

    with TestClient(app) as client:
        project, position, link, _ = ready_position(client)
        metadata(client, position, link)
        confirm(client, position, link)
        body = {
            "project_id": project["id"],
            "name": "Idempotent",
            "mode": "project",
            "rules": [
                {
                    "rule_id": "cert",
                    "description": "Сертификат",
                    "accepted_categories": ["certificate"],
                }
            ],
        }
        keyed = headers() | {"Idempotency-Key": str(uuid4())}
        first = client.post("/api/v1/position-rule-sets", headers=keyed, json=body)
        second = client.post("/api/v1/position-rule-sets", headers=keyed, json=body)
        assert first.status_code == second.status_code == 201
        assert first.json()["id"] == second.json()["id"]
        assert (
            client.post(
                "/api/v1/position-rule-sets", headers=keyed, json=body | {"name": "changed"}
            ).status_code
            == 409
        )
        approve(client, first.json())
        route = f"/api/v1/project-material-positions/{position}/assess"
        keyed = headers() | {"Idempotency-Key": str(uuid4())}
        first_report = client.post(route, headers=keyed, json={}).json()
        assert first_report["state"] == "sufficient"
        assert client.post(route, headers=keyed, json={}).json()["id"] == first_report["id"]
        with SessionLocal() as db:
            document = db.get(QualityDocument, link["quality_document_id"])
            blob = db.get(Blob, document.blob_id)
            path = data_dir() / "blobs" / blob.sha256[:2] / blob.sha256 / "content"
        original = path.read_bytes()
        path.chmod(0o644)
        try:
            path.write_bytes(b"corrupt")
            report = assess(client, position)
            assert report["state"] == "insufficient"
            assert "BROKEN_BLOB" in report["findings"][0]["observed"]["documents"][0]["issues"]
        finally:
            path.write_bytes(original)
            path.chmod(0o444)
