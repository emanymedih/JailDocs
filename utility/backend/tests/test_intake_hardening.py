"""Reliability and safety behaviour of the stage 1 intake (UM-T02, B-01, B-08, SPEC 16 and 22)."""

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from app.api import (
    app,
    claim_next_job,
    fail_job,
    process_next_job,
    reclaim_expired_leases,
    recover_after_restart,
)
from app.db import SessionLocal
from app.models import Job, UploadBatchItem, now_utc
from fastapi.testclient import TestClient
from sqlalchemy import select, update

TEST_DATA = os.environ["JAILDOCS_DATA_DIR"]  # configured once by conftest.py
HEAD_REVISION = "f6a7b8c9d0e1"


def auth() -> dict[str, str]:
    token = (Path(TEST_DATA) / "config" / "session.token").read_text(encoding="utf-8")
    return {"Authorization": f"Bearer {token}"}


def pdf(tag: str) -> bytes:
    return f"%PDF-1.7\n{tag}-{uuid4()}".encode()


def new_batch(client: TestClient, keys: list[str], names: list[str] | None = None) -> dict:
    project = client.post("/api/v1/projects", headers=auth(), json={"name": f"P {uuid4()}"}).json()
    zone = client.post(
        "/api/v1/zones", headers=auth(), json={"project_id": project["id"], "name": "Zone A"}
    ).json()
    items = [
        {"client_item_key": key, "display_name": (names or [f"{key}.pdf" for key in keys])[i]}
        for i, key in enumerate(keys)
    ]
    created = client.post(
        "/api/v1/upload-batches",
        headers=auth(),
        json={"project_id": project["id"], "default_zone_id": zone["id"], "items": items},
    )
    assert created.status_code == 201
    return created.json() | {"project_id": project["id"]}


def upload(client: TestClient, batch: dict, key: str, name: str, content: bytes):
    return client.post(
        f"/api/v1/uploads?batch_id={batch['id']}&client_item_key={key}",
        headers=auth(),
        files={"file": (name, content, "application/octet-stream")},
    )


def item_of(client: TestClient, batch: dict, key: str) -> dict:
    refreshed = client.get(f"/api/v1/upload-batches/{batch['id']}", headers=auth()).json()
    return next(item for item in refreshed["items"] if item["client_item_key"] == key)


def test_non_ascii_or_malformed_authorization_is_401_not_500():
    with TestClient(app) as client:
        for value in (b"Bearer \xc3\xa9", b"Basic abc", b"", auth()["Authorization"][7:].encode()):
            response = client.get("/api/v1/session", headers={"Authorization": value})
            assert response.status_code == 401, value
            assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_errors_use_the_envelope_with_a_matching_request_id_header():
    with TestClient(app) as client:
        response = client.get("/api/v1/session")
    body = response.json()
    assert response.status_code == 401
    assert response.headers["x-request-id"] == body["request_id"]
    assert set(body["error"]) >= {"code", "message", "retryable"}


def test_foreign_origin_is_rejected_with_the_envelope():
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/session", headers={**auth(), "Origin": "http://evil.example"}
        )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_upload_is_judged_by_content_not_by_the_declared_name():
    with TestClient(app) as client:
        batch = new_batch(client, ["exe", "zip"], ["note.txt", "readme.txt"])
        exe = upload(client, batch, "exe", "note.txt", b"MZ" + b"\x00" * 64)
        assert (exe.status_code, exe.json()["error"]["code"]) == (415, "UNSUPPORTED_FILE")
        damaged = upload(client, batch, "zip", "readme.txt", b"PK\x03\x04garbage")
        assert (damaged.status_code, damaged.json()["error"]["code"]) == (422, "INVALID_FILE")
        failed = item_of(client, batch, "exe")
        assert failed["state"] == "failed" and failed["error"]["code"] == "UNSUPPORTED_FILE"
        assert TEST_DATA not in json.dumps(failed)  # no filesystem paths in item errors
        retried = upload(client, batch, "exe", "fixed.pdf", pdf("fixed"))
        assert retried.status_code == 201
        assert item_of(client, batch, "exe")["error"] is None


def test_same_item_replay_is_ok_but_different_bytes_conflict():
    with TestClient(app) as client:
        batch = new_batch(client, ["a"])
        content = pdf("replay")
        assert upload(client, batch, "a", "a.pdf", content).status_code == 201
        replay = upload(client, batch, "a", "a.pdf", content)
        assert replay.status_code == 200 and replay.json()["reused_request"] is True
        other = upload(client, batch, "a", "a.pdf", pdf("different"))
        assert (other.status_code, other.json()["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")


def test_ingest_auto_does_not_queue_duplicate_jobs():
    with TestClient(app) as client:
        batch = new_batch(client, ["a", "b"])
        first = upload(client, batch, "a", "a.pdf", pdf("one")).json()
        second = upload(client, batch, "b", "b.pdf", pdf("two")).json()
        body = {"project_id": batch["project_id"], "upload_id": first["upload_id"]}
        jobs = {
            client.post("/api/v1/ingest/auto", headers=auth(), json=body).json()["job_id"]
            for _ in range(3)
        }
        assert len(jobs) == 1
        key = {"Idempotency-Key": f"ingest-{uuid4()}"}
        again = client.post("/api/v1/ingest/auto", headers=auth() | key, json=body)
        assert again.status_code == 202
        changed = {**body, "upload_id": second["upload_id"]}
        clash = client.post("/api/v1/ingest/auto", headers=auth() | key, json=changed)
        assert (clash.status_code, clash.json()["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")


def test_interrupted_upload_is_recovered_and_can_be_retried():
    with TestClient(app) as client:
        batch = new_batch(client, ["stuck"])
        with SessionLocal() as db:  # simulate a process killed while the item was uploading
            db.execute(
                update(UploadBatchItem)
                .where(UploadBatchItem.batch_id == batch["id"])
                .values(state="uploading")
            )
            db.commit()
        blocked = upload(client, batch, "stuck", "a.pdf", pdf("x"))
        assert blocked.status_code == 409
        with SessionLocal() as db:
            recover_after_restart(db)
        item = item_of(client, batch, "stuck")
        assert item["state"] == "failed" and item["error"]["code"] == "UPLOAD_INTERRUPTED"
        assert upload(client, batch, "stuck", "a.pdf", pdf("again")).status_code == 201


def test_worker_drains_jobs_and_marks_items_for_review():
    with TestClient(app) as client:
        batch = new_batch(client, ["a", "b", "c"])
        for key in "abc":
            assert upload(client, batch, key, f"{key}.pdf", pdf(key)).status_code == 201
    # Outside the client context the background worker is stopped; finish deterministically.
    for _ in range(200):
        if not process_next_job():
            break
    with SessionLocal() as db:
        states = set(
            db.scalars(select(UploadBatchItem.state).where(UploadBatchItem.batch_id == batch["id"]))
        )
        stale = db.scalars(select(Job.id).where(Job.state.in_(["queued", "running"]))).all()
    assert states == {"needs_review"}
    assert not stale


def test_expired_lease_is_requeued_and_a_live_one_is_kept():
    with TestClient(app) as client:
        batch = new_batch(client, ["a", "b"])
        events = [upload(client, batch, k, f"{k}.pdf", pdf(k)).json()["upload_id"] for k in "ab"]
    with SessionLocal() as db:
        jobs = db.scalars(select(Job).where(Job.upload_event_id.in_(events))).all()
        dead, live = jobs[0], jobs[1]
        dead.state, dead.lease_owner = "running", "ghost"
        dead.lease_until = now_utc() - timedelta(minutes=5)
        live.state, live.lease_owner = "running", "other"
        live.lease_until = now_utc() + timedelta(minutes=5)
        db.commit()
        assert reclaim_expired_leases(db) >= 1
        assert db.get(Job, dead.id).state == "queued" and db.get(Job, dead.id).lease_owner is None
        assert db.get(Job, live.id).state == "running"
        db.execute(update(Job).where(Job.id == live.id).values(state="queued", lease_owner=None))
        db.commit()


def test_claim_is_exclusive_and_failures_exhaust_into_failed():
    with TestClient(app) as client:
        batch = new_batch(client, ["a"])
        event = upload(client, batch, "a", "a.pdf", pdf("claim")).json()["upload_id"]
    with SessionLocal() as db:
        while claim_next_job(db) is not None:
            pass  # drain whatever earlier tests queued
        job = db.scalar(select(Job).where(Job.upload_event_id == event))
        job.state, job.attempts = "queued", 2
        db.commit()
        claimed = claim_next_job(db)
        assert claimed == job.id and db.get(Job, job.id).attempts == 3
        assert claim_next_job(db) is None  # nobody else can take a running job
        fail_job(db, job.id, "INTAKE_FAILED")
        assert db.get(Job, job.id).state == "failed"
    with TestClient(app) as client:
        assert item_of(client, batch, "a")["state"] == "failed"


def test_concurrent_identical_uploads_share_one_blob_and_one_component():
    content = pdf("race")
    keys = [f"k{i}" for i in range(6)]
    with TestClient(app) as client:
        batch = new_batch(client, keys)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(
                pool.map(lambda key: upload(client, batch, key, f"{key}.pdf", content), keys)
            )
    assert {r.status_code for r in results} <= {200, 201}, [
        (r.status_code, r.text) for r in results
    ]
    with sqlite3.connect(Path(TEST_DATA) / "jaildocs.sqlite3") as connection:
        digest = results[0].json()["sha256"]
        blobs = connection.execute("SELECT count(*) FROM blobs WHERE sha256=?", (digest,))
        components = connection.execute(
            "SELECT count(*) FROM import_components WHERE project_id=?", (batch["project_id"],)
        )
        assert blobs.fetchone()[0] == 1
        assert components.fetchone()[0] == 1  # UNIQUE(project, blob, kind, component_key)


def test_backup_manifest_matches_snapshot_and_responses_hide_paths():
    with TestClient(app) as client:
        batch = new_batch(client, ["a"])
        assert upload(client, batch, "a", "a.pdf", pdf("backup")).status_code == 201
        result = client.post("/api/v1/backups", headers=auth()).json()
    assert TEST_DATA not in json.dumps(result)
    directory = Path(TEST_DATA, "backups", result["backup_id"])
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    from app.storage import file_sha256

    assert manifest["database"]["sha256"] == file_sha256(directory / "jaildocs.sqlite3")
    assert manifest["database"]["alembic_revision"] == HEAD_REVISION
    assert not list(directory.glob("*-wal")) and not list(directory.glob("*-shm"))


def test_datetimes_are_utc_aware_and_base_units_are_seeded():
    with TestClient(app) as client:
        batch = new_batch(client, ["a"])
        assert batch["created_at"].endswith("+00:00")
    with sqlite3.connect(Path(TEST_DATA) / "jaildocs.sqlite3") as connection:
        units = dict(connection.execute("SELECT code, allowed_scale FROM units"))
    assert {key: units[key] for key in ("m", "pcs", "pack", "set")} == {
        "m": 6,
        "pcs": 0,
        "pack": 0,
        "set": 0,
    }
    assert {key: units[key] for key in ("kg", "tonne", "m2", "m3", "l")} == {
        "kg": 3,
        "tonne": 3,
        "m2": 3,
        "m3": 3,
        "l": 3,
    }


@pytest.mark.parametrize("state", ["bogus", "processing"])
def test_database_rejects_unknown_job_states(state):
    with TestClient(app) as client:
        batch = new_batch(client, ["a"])
        upload(client, batch, "a", "a.pdf", pdf("trigger"))
    with sqlite3.connect(Path(TEST_DATA) / "jaildocs.sqlite3") as connection:
        with pytest.raises(sqlite3.IntegrityError, match="invalid job state"):
            connection.execute(
                "UPDATE jobs SET state=? WHERE rowid=(SELECT min(rowid) FROM jobs)", (state,)
            )
