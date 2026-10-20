"""Content-addressed immutable local file storage and verified backups."""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from uuid import uuid4

from app.db import data_dir

MAX_FILE_BYTES = 100 * 1024 * 1024


def blob_path(sha256: str) -> Path:
    return data_dir() / "blobs" / sha256[:2] / sha256 / "content"


def save_blob(content: bytes) -> tuple[str, int, Path]:
    if not content or len(content) > MAX_FILE_BYTES:
        raise ValueError("File must contain 1 byte to 100 MiB")
    digest = hashlib.sha256(content).hexdigest()
    target = blob_path(digest)
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Existing blob failed hash verification")
        return digest, len(content), target
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".upload-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if hashlib.sha256(Path(temp_name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("Temporary blob hash mismatch")
        try:
            os.link(temp_name, target)
        except FileExistsError:
            pass
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Stored blob hash mismatch")
    finally:
        Path(temp_name).unlink(missing_ok=True)
    return digest, len(content), target


def validate_source_container(filename: str, content: bytes) -> None:
    """Reject obvious format mismatch and unsafe/oversized Office ZIP containers."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf" and not content[:1024].lstrip().startswith(b"%PDF-"):
        raise ValueError("PDF signature is missing")
    if suffix not in {".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm", ".zip"}:
        return
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("ZIP container is damaged") from exc
    if len(entries) > 10_000 or sum(entry.file_size for entry in entries) > 500 * 1024 * 1024:
        raise ValueError("ZIP container exceeds inspection limits")
    for entry in entries:
        member = PurePosixPath(entry.filename)
        if member.is_absolute() or ".." in member.parts or "\\" in entry.filename:
            raise ValueError("ZIP container contains an unsafe member path")
        if entry.file_size > 0 and entry.compress_size == 0:
            raise ValueError("ZIP container has an invalid compressed member")
        if entry.compress_size and entry.file_size / entry.compress_size > 1_000:
            raise ValueError("ZIP member compression ratio exceeds the limit")


def backup(destination: Path, database_path: Path | None = None) -> Path:
    """Create a consistent SQLite snapshot plus all reachable immutable blobs."""
    source = database_path or data_dir() / "jaildocs.sqlite3"
    destination.mkdir(parents=True, exist_ok=False)
    snapshot = destination / "jaildocs.sqlite3"
    with sqlite3.connect(source) as src, sqlite3.connect(snapshot) as dst:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()
        if result is None or result[0] != "ok":
            raise RuntimeError("SQLite integrity_check failed")
        missing = dst.execute("PRAGMA foreign_key_check").fetchall()
        if missing:
            raise RuntimeError("SQLite foreign_key_check failed")
        blobs = dst.execute("SELECT id, sha256, size_bytes FROM blobs ORDER BY sha256").fetchall()
    manifest: list[dict[str, object]] = []
    for blob_id, digest, size in blobs:
        source_blob = blob_path(digest)
        if (
            not source_blob.is_file()
            or hashlib.sha256(source_blob.read_bytes()).hexdigest() != digest
        ):
            raise RuntimeError(f"Missing or corrupt blob {blob_id}")
        target = destination / "blobs" / digest[:2] / digest / "content"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_blob, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Backup copy failed hash verification for {blob_id}")
        manifest.append({"id": blob_id, "sha256": digest, "size_bytes": size})
    (destination / "manifest.json").write_text(
        json.dumps(
            {"schema_version": 1, "complete": True, "blobs": manifest}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    return snapshot


def backup_path() -> Path:
    path = data_dir() / "backups" / f"backup-{uuid4()}"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
