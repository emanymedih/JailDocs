"""First B03 slice: explicit quality files and review per registry position."""

import hashlib
import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from app.api import app
from app.db import SessionLocal, data_dir
from app.models import Blob, QualityDocument
from fastapi.testclient import TestClient
from test_procurement_api import headers, upload_csv

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"


def upload_quality(
    client: TestClient, project: dict, filename: str = "certificate_cable.pdf"
) -> dict:
    zone = client.get(
        "/api/v1/zones", headers=headers(), params={"project_id": project["id"]}
    ).json()[0]
    batch = client.post(
        "/api/v1/upload-batches",
        headers=headers(),
        json={
            "project_id": project["id"],
            "default_zone_id": zone["id"],
            "items": [{"client_item_key": "quality", "display_name": filename}],
        },
    ).json()
    return client.post(
        f"/api/v1/uploads?batch_id={batch['id']}&client_item_key=quality",
        headers=headers(),
        files={
            "file": (
                filename,
                (FIXTURES / filename).read_bytes(),
                "application/pdf",
            )
        },
    ).json()


def test_attach_review_and_isolate_quality_document():
    with TestClient(app) as client:
        project, upload = upload_csv(client, "upd_text_2.pdf")
        parsed = client.post(
            "/api/v1/procurement-documents/parse",
            headers=headers(),
            json={"upload_id": upload["upload_id"]},
        ).json()
        first, second = [item["registry_position_id"] for item in parsed["items"]]
        quality = upload_quality(client, project)
        route = f"/api/v1/project-material-positions/{first}/documents"
        attached = client.post(route, headers=headers(), json={"upload_id": quality["upload_id"]})
        assert attached.status_code == 201, attached.text
        link = attached.json()
        assert link["status"] == "candidate" and link["official_title"] is None
        assert (
            client.post(route, headers=headers(), json={"upload_id": quality["upload_id"]}).json()[
                "link_id"
            ]
            == link["link_id"]
        )
        first_card = client.get(
            f"/api/v1/project-material-positions/{first}", headers=headers()
        ).json()
        assert first_card["document_status"] == "needs_review"
        empty_export = client.post(
            f"/api/v1/project-material-positions/{first}/documents/export",
            headers=headers() | {"Idempotency-Key": f"empty-{uuid4()}"},
            json={"include_candidates": False},
        )
        assert empty_export.status_code == 409
        assert (
            client.get(f"/api/v1/project-material-positions/{second}", headers=headers()).json()[
                "documents"
            ]
            == []
        )
        invalid = client.post(
            f"/api/v1/position-quality-links/{link['link_id']}/review",
            headers=headers(),
            json={
                "expected_version": 1,
                "official_title": "Сертификат соответствия",
                "internal_category": "certificate",
                "evidence_basis": "",
            },
        )
        assert invalid.status_code == 422
        whitespace = client.post(
            f"/api/v1/position-quality-links/{link['link_id']}/review",
            headers=headers(),
            json={
                "expected_version": 1,
                "official_title": "   ",
                "internal_category": "certificate",
                "evidence_basis": "   ",
            },
        )
        assert whitespace.status_code == 422
        reviewed = client.post(
            f"/api/v1/position-quality-links/{link['link_id']}/review",
            headers=headers(),
            json={
                "expected_version": 1,
                "official_title": "Сертификат соответствия",
                "internal_category": "certificate",
                "evidence_basis": "стр. 1, KB-01, марка кабеля",
            },
        )
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["status"] == "confirmed"
        first_card = client.get(
            f"/api/v1/project-material-positions/{first}", headers=headers()
        ).json()
        assert first_card["document_status"] == "rules_not_configured"
        assert first_card["documents"][0]["evidence_basis"] == "стр. 1, KB-01, марка кабеля"
        original = client.get(
            f"/api/v1/quality-documents/{link['quality_document_id']}/file", headers=headers()
        )
        assert original.status_code == 200
        assert original.content == (FIXTURES / "certificate_cable.pdf").read_bytes()
        assert (
            client.post(
                route, headers=headers(), json={"upload_id": upload["upload_id"]}
            ).status_code
            == 422
        )
        letter = upload_quality(client, project, "information_letter.pdf")
        letter_link = client.post(route, headers=headers(), json={"upload_id": letter["upload_id"]})
        assert letter_link.status_code == 201 and letter_link.json()["status"] == "candidate"
        export_url = f"/api/v1/project-material-positions/{first}/documents/export"
        export_body = {"include_candidates": False}
        keyed = headers() | {"Idempotency-Key": f"position-export-{uuid4()}"}
        created = client.post(export_url, headers=keyed, json=export_body)
        assert created.status_code == 202, created.text
        assert (
            client.post(export_url, headers=keyed, json=export_body).json()["id"]
            == created.json()["id"]
        )
        export_id = created.json()["id"]
        response = client.get(f"/api/v1/exports/{export_id}/file", headers=headers())
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            names = archive.namelist()
            assert len(names) == 2 and "manifest.json" in names
            assert all("upd_text_2" not in name for name in names)
            filename = next(name for name in names if name != "manifest.json")
            assert archive.read(filename) == (FIXTURES / "certificate_cable.pdf").read_bytes()
            manifest = json.loads(archive.read("manifest.json"))
        assert manifest["position_id"] == first
        assert manifest["files"][0]["quality_document_id"] == link["quality_document_id"]
        assert manifest["files"][0]["status"] == "confirmed"
        assert (
            manifest["files"][0]["sha256"]
            == hashlib.sha256((FIXTURES / "certificate_cable.pdf").read_bytes()).hexdigest()
        )
        assert (
            client.get(f"/api/v1/exports/{export_id}", headers=headers()).json()["manifest"]
            == manifest
        )
        candidates_export = client.post(
            export_url,
            headers=headers() | {"Idempotency-Key": f"candidate-{uuid4()}"},
            json={"include_candidates": True},
        )
        assert candidates_export.status_code == 202
        with ZipFile(
            BytesIO(
                client.get(
                    f"/api/v1/exports/{candidates_export.json()['id']}/file", headers=headers()
                ).content
            )
        ) as archive:
            assert any(name.startswith("candidate/") for name in archive.namelist())
            candidates_manifest = json.loads(archive.read("manifest.json"))
            assert any(row["status"] == "candidate" for row in candidates_manifest["files"])
        with SessionLocal() as db:
            source_document = db.get(QualityDocument, link["quality_document_id"])
            assert source_document is not None
            source_blob = db.get(Blob, source_document.blob_id)
            assert source_blob is not None
            source_path = (
                data_dir() / "blobs" / source_blob.sha256[:2] / source_blob.sha256 / "content"
            )
        missing_path = source_path.with_name("content.testing-hidden")
        source_path.rename(missing_path)
        try:
            broken = client.post(
                export_url,
                headers=headers() | {"Idempotency-Key": f"missing-{uuid4()}"},
                json=export_body,
            )
            assert broken.status_code == 500
            assert broken.json()["error"]["code"] == "BROKEN_BLOB"
        finally:
            missing_path.rename(source_path)
        second_link = client.post(
            f"/api/v1/project-material-positions/{second}/documents",
            headers=headers(),
            json={"upload_id": quality["upload_id"]},
        ).json()
        assert second_link["status"] == "candidate"
        conflict = client.post(
            f"/api/v1/position-quality-links/{second_link['link_id']}/review",
            headers=headers(),
            json={
                "expected_version": 1,
                "official_title": "Другое название",
                "internal_category": "certificate",
                "evidence_basis": "стр. 1",
            },
        )
        assert conflict.status_code == 409
        other_project = client.post(
            "/api/v1/projects", headers=headers(), json={"name": f"Other {uuid4()}"}
        ).json()
        assert (
            client.get(
                "/api/v1/uploads", headers=headers(), params={"project_id": other_project["id"]}
            ).json()
            == []
        )
        assert (
            client.post(
                f"/api/v1/project-material-positions/{first}/documents",
                headers=headers(),
                json={"upload_id": str(uuid4())},
            ).status_code
            == 404
        )
