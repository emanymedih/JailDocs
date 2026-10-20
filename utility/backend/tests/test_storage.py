"""Upload validation, blob storage and backup behaviour of app.storage."""

import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest
from app import storage
from app.db import data_dir
from app.errors import AppError


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


DOCX = zip_bytes({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"})
XLSX = zip_bytes({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<w/>"})


def reject(filename: str, content: bytes) -> AppError:
    with pytest.raises(AppError) as caught:
        storage.validate_upload(filename, content)
    return caught.value


@pytest.mark.parametrize(
    ("filename", "content", "kind"),
    [
        ("Акт.docx", DOCX, "docx"),
        ("ЦВСИГ.xlsx", XLSX, "xlsx"),
        ("УПД № 7.pdf", b"%PDF-1.7\nsource", "pdf"),
        ("scan.PNG", b"\x89PNG\r\n\x1a\nxxxx", "png"),
        ("scan.jpg", b"\xff\xd8\xff\xe0xxxx", "jpeg"),
        ("scan.tif", b"II*\x00xxxx", "tiff"),
        ("реестр.csv", "а;б\n1;2\n".encode(), "csv"),
        ("реестр.csv", "а;б\n1;2\n".encode("cp1251"), "csv"),
    ],
)
def test_supported_content_is_accepted(filename, content, kind):
    assert storage.validate_upload(filename, content) == kind


@pytest.mark.parametrize(
    ("filename", "content", "status", "code"),
    [
        # The uploaded bytes decide; a harmless label must not skip validation.
        ("note.txt", b"PK\x03\x04garbage", 422, "INVALID_FILE"),
        ("note.bin", zip_bytes({"../evil": b"x"}), 422, "INVALID_FILE"),
        ("a.docx", zip_bytes({"readme.txt": b"hi"}), 415, "UNSUPPORTED_FILE"),
        ("setup.exe", b"MZ" + b"\x00" * 64, 415, "UNSUPPORTED_FILE"),
        ("page.html", b"<script>alert(1)</script>", 415, "UNSUPPORTED_FILE"),
        ("fake.pdf", b"MZ" + b"\x00" * 64, 415, "UNSUPPORTED_FILE"),
        ("a.pdf", DOCX, 415, "UNSUPPORTED_FILE"),
        ("table.csv", b"\x00\x01\x02", 415, "UNSUPPORTED_FILE"),
        (
            "macro.docx",
            zip_bytes(
                {
                    "[Content_Types].xml": b"x",
                    "word/document.xml": b"x",
                    "word/vbaProject.bin": b"x",
                }
            ),
            415,
            "UNSUPPORTED_FILE",
        ),
        (
            "bomb.docx",
            zip_bytes(
                {
                    "[Content_Types].xml": b"x",
                    "word/document.xml": b"x",
                    "a.xml": b"\x00" * (8 * 1024 * 1024),
                }
            ),
            422,
            "INVALID_FILE",
        ),
    ],
    ids=[
        "invalid-zip", "path-traversal", "unsupported-docx-archive", "executable", "html",
        "fake-pdf", "docx-as-pdf", "binary-csv", "macro-docx", "zip-bomb-docx",
    ],
)
def test_unsafe_or_mismatched_content_is_rejected(filename, content, status, code):
    error = reject(filename, content)
    assert (error.status, error.code) == (status, code)


def test_save_blob_deduplicates_and_makes_bytes_read_only():
    first, size, path = storage.save_blob(b"%PDF-1.7 dedupe")
    second, _, again = storage.save_blob(b"%PDF-1.7 dedupe")
    assert first == second and path == again and size == len(b"%PDF-1.7 dedupe")
    assert not (path.stat().st_mode & 0o222)  # no write bit: immutable by convention
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".")]


def test_save_blob_size_limits_use_domain_errors():
    with pytest.raises(AppError) as empty:
        storage.save_blob(b"")
    assert (empty.value.status, empty.value.code) == (422, "INVALID_FILE")
    with pytest.raises(AppError) as large:
        storage.save_blob(b"x" * (storage.MAX_FILE_BYTES + 1))
    assert (large.value.status, large.value.code) == (413, "FILE_TOO_LARGE")


def test_corrupt_existing_blob_is_a_domain_error_not_a_crash():
    _, _, path = storage.save_blob(b"%PDF-1.7 will be damaged")
    path.chmod(0o644)
    path.write_bytes(b"tampered")
    with pytest.raises(AppError) as caught:
        storage.save_blob(b"%PDF-1.7 will be damaged")
    assert caught.value.code == "BROKEN_BLOB"
    assert str(data_dir()) not in caught.value.message  # messages never leak paths


def make_database(path: Path, blobs: list[tuple[str, str, int]]) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("CREATE TABLE blobs(id TEXT, sha256 TEXT, size_bytes INTEGER)")
    connection.execute("CREATE TABLE alembic_version(version_num TEXT)")
    connection.execute("INSERT INTO alembic_version VALUES('rev-1')")
    connection.executemany("INSERT INTO blobs VALUES(?, ?, ?)", blobs)
    connection.commit()
    return connection


def test_backup_is_self_contained_and_published_atomically(tmp_path):
    digest, size, _ = storage.save_blob(b"%PDF-1.7 backup me")
    source = tmp_path / "source.sqlite3"
    connection = make_database(source, [("b1", digest, size)])
    target = tmp_path / "backups" / "one"
    snapshot = storage.backup(target, database_path=source)
    names = {p.name for p in target.rglob("*") if p.is_file()}
    assert not any(name.endswith(("-wal", "-shm")) for name in names)
    assert not target.with_name("one.partial").exists()
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["database"]["sha256"] == storage.file_sha256(snapshot)
    assert manifest["database"]["alembic_revision"] == "rev-1"
    assert manifest["blobs"] == [{"id": "b1", "sha256": digest, "size_bytes": size}]
    copied = target / "blobs" / digest[:2] / digest / "content"
    assert copied.read_bytes() == b"%PDF-1.7 backup me"
    assert sqlite3.connect(snapshot).execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    connection.close()


def test_failed_backup_publishes_nothing(tmp_path):
    source = tmp_path / "source.sqlite3"
    connection = make_database(source, [("missing", "0" * 64, 5)])
    target = tmp_path / "backups" / "broken"
    with pytest.raises(AppError) as caught:
        storage.backup(target, database_path=source)
    assert caught.value.code == "BROKEN_BLOB"
    assert not target.exists() and not target.with_name("broken.partial").exists()
    connection.close()
