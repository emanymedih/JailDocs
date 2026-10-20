"""Content-addressed immutable local file storage, upload validation and verified backups."""

import codecs
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from threading import Lock
from uuid import uuid4

from app.db import data_dir
from app.errors import AppError

MAX_FILE_BYTES = 100 * 1024 * 1024
APP_VERSION = "0.1.0"
BACKUP_SCHEMA_VERSION = 2

_CHUNK = 1024 * 1024
_ZIP_MAX_ENTRIES = 10_000
_ZIP_MAX_UNPACKED = 500 * 1024 * 1024
_ZIP_MAX_RATIO = 1_000
_BLOB_LOCKS = tuple(Lock() for _ in range(64))

# SPEC section 4: PDF, DOCX, images for OCR, XLSX/CSV. The extension is only a hint that must
# agree with the detected content; the content decides.
_EXTENSIONS: dict[str, frozenset[str]] = {
    "pdf": frozenset({".pdf"}),
    "docx": frozenset({".docx"}),
    "xlsx": frozenset({".xlsx"}),
    "png": frozenset({".png"}),
    "jpeg": frozenset({".jpg", ".jpeg"}),
    "tiff": frozenset({".tif", ".tiff"}),
    "csv": frozenset({".csv"}),
}


def blob_path(sha256: str) -> Path:
    return data_dir() / "blobs" / sha256[:2] / sha256 / "content"


def database_file() -> Path:
    return data_dir() / "jaildocs.sqlite3"


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _fsync_dir(path: Path) -> None:
    """Make a new directory entry durable (POSIX only; Windows has no directory fsync)."""
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _storage_unavailable() -> AppError:
    return AppError(
        503, "STORAGE_UNAVAILABLE", "Local storage is unavailable or full", retryable=True
    )


def save_blob(content: bytes) -> tuple[str, int, Path]:
    """Store bytes under their SHA-256. Existing identical bytes are re-verified and reused."""
    if not content:
        raise AppError(422, "INVALID_FILE", "File is empty", field_path="file")
    if len(content) > MAX_FILE_BYTES:
        raise AppError(413, "FILE_TOO_LARGE", "File exceeds the 100 MiB limit", field_path="file")
    digest = hashlib.sha256(content).hexdigest()
    # Concurrent requests in the local server must never replace the same target
    # while another Windows thread is hashing or making it read-only.
    with _BLOB_LOCKS[int(digest[:2], 16) % len(_BLOB_LOCKS)]:
        return _save_blob_for_digest(content, digest)


def _save_blob_for_digest(content: bytes, digest: str) -> tuple[str, int, Path]:
    target = blob_path(digest)
    try:
        if target.exists():
            if file_sha256(target) != digest:
                raise AppError(500, "BROKEN_BLOB", "Stored blob failed hash verification")
            return digest, len(content), target
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".upload-", dir=target.parent)
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                # Same volume, atomic. Identical bytes make a concurrent winner harmless.
                os.replace(temp, target)
            except OSError:
                if not (target.exists() and file_sha256(target) == digest):
                    raise
        finally:
            temp.unlink(missing_ok=True)
        _fsync_dir(target.parent)
        if file_sha256(target) != digest:
            target.unlink(missing_ok=True)
            raise AppError(500, "BROKEN_BLOB", "Stored blob failed hash verification")
        try:
            target.chmod(0o444)  # immutability by convention; the DB triggers enforce metadata
        except OSError:
            pass
    except OSError as exc:
        raise _storage_unavailable() from exc
    return digest, len(content), target


def _zip_entries(content: bytes) -> list[zipfile.ZipInfo]:
    """Inspect declared ZIP metadata. Parsers must still enforce streaming limits themselves."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, OSError, NotImplementedError) as exc:
        raise AppError(422, "INVALID_FILE", "ZIP container is damaged", field_path="file") from exc
    if len(entries) > _ZIP_MAX_ENTRIES or sum(e.file_size for e in entries) > _ZIP_MAX_UNPACKED:
        raise AppError(422, "INVALID_FILE", "ZIP container exceeds inspection limits")
    for entry in entries:
        member = PurePosixPath(entry.filename)
        if member.is_absolute() or ".." in member.parts or "\\" in entry.filename:
            raise AppError(422, "INVALID_FILE", "ZIP container contains an unsafe member path")
        if entry.flag_bits & 0x1:
            raise AppError(422, "INVALID_FILE", "Encrypted ZIP members are not supported")
        if entry.file_size > 0 and entry.compress_size == 0:
            raise AppError(422, "INVALID_FILE", "ZIP container has an invalid compressed member")
        if entry.compress_size and entry.file_size / entry.compress_size > _ZIP_MAX_RATIO:
            raise AppError(422, "INVALID_FILE", "ZIP member compression ratio exceeds the limit")
    return entries


def _ooxml_kind(content: bytes) -> str | None:
    names = {entry.filename for entry in _zip_entries(content)}
    if any(name.lower().endswith("vbaproject.bin") for name in names):
        raise AppError(415, "UNSUPPORTED_FILE", "Macro-enabled Office files are not supported")
    if "[Content_Types].xml" not in names:
        return None
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    return None


def _looks_like_csv(content: bytes) -> bool:
    sample = content[:8192]
    if b"\x00" in sample:
        return False
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            codecs.getincrementaldecoder(encoding)().decode(sample, final=False)
        except UnicodeDecodeError:
            continue
        return True
    return False


def detect_kind(suffix: str, content: bytes) -> str | None:
    if content.startswith(b"PK"):
        return _ooxml_kind(content)
    if b"%PDF-" in content[:1024]:
        return "pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if content.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if suffix == ".csv" and _looks_like_csv(content):
        return "csv"
    return None


def validate_upload(filename: str, content: bytes) -> str:
    """Return the detected kind or raise. Content decides; the extension must agree with it."""
    suffix = Path(filename).suffix.lower()
    kind = detect_kind(suffix, content)
    if kind is None:
        raise AppError(415, "UNSUPPORTED_FILE", "File type is not supported", field_path="file")
    if suffix not in _EXTENSIONS[kind]:
        raise AppError(
            415, "UNSUPPORTED_FILE", "File extension does not match its content", field_path="file"
        )
    return kind


def _copy_verified(source: Path, target: Path, digest: str) -> int:
    if not source.is_file():
        raise AppError(500, "BROKEN_BLOB", f"Blob {digest[:12]} is missing from storage")
    target.parent.mkdir(parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    copied = 0
    with source.open("rb") as src, target.open("xb") as dst:
        while chunk := src.read(_CHUNK):
            hasher.update(chunk)
            dst.write(chunk)
            copied += len(chunk)
        dst.flush()
        os.fsync(dst.fileno())
    if hasher.hexdigest() != digest:
        raise AppError(500, "BROKEN_BLOB", f"Blob {digest[:12]} failed hash verification")
    return copied


def backup(destination: Path, database_path: Path | None = None) -> Path:
    """Create a verified SQLite snapshot plus every registered blob, published atomically.

    The copy is built in ``<destination>.partial`` and renamed only after integrity, foreign key
    and hash checks pass, so a failure never leaves something that looks like a finished backup.
    """
    source = database_path or database_file()
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.with_name(destination.name + ".partial")
    if destination.exists():
        raise AppError(409, "CONFLICT", "Backup target already exists")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        snapshot = staging / "jaildocs.sqlite3"
        src = sqlite3.connect(source)
        dst = sqlite3.connect(snapshot)
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")  # keep the snapshot self-contained
            check = dst.execute("PRAGMA integrity_check").fetchone()
            if check is None or check[0] != "ok":
                raise AppError(500, "BACKUP_FAILED", "SQLite integrity_check failed")
            if dst.execute("PRAGMA foreign_key_check").fetchall():
                raise AppError(500, "BACKUP_FAILED", "SQLite foreign_key_check failed")
            blobs = dst.execute(
                "SELECT id, sha256, size_bytes FROM blobs ORDER BY sha256"
            ).fetchall()
            try:
                row = dst.execute("SELECT version_num FROM alembic_version").fetchone()
            except sqlite3.OperationalError:
                row = None
        finally:
            dst.close()
            src.close()
        needed = snapshot.stat().st_size + sum(int(size) for _, _, size in blobs)
        if shutil.disk_usage(staging).free < needed * 1.1:
            raise AppError(
                503,
                "STORAGE_UNAVAILABLE",
                "Not enough free disk space for a backup",
                retryable=True,
            )
        manifest_blobs: list[dict[str, object]] = []
        for blob_id, digest, size in blobs:
            copied = _copy_verified(
                blob_path(digest), staging / "blobs" / digest[:2] / digest / "content", digest
            )
            if copied != size:
                raise AppError(500, "BROKEN_BLOB", f"Blob {digest[:12]} has an unexpected size")
            manifest_blobs.append({"id": blob_id, "sha256": digest, "size_bytes": size})
        manifest = {
            "schema_version": BACKUP_SCHEMA_VERSION,
            "complete": True,
            "app_version": APP_VERSION,
            "created_at": datetime.now(UTC).isoformat(),
            "database": {
                "file": snapshot.name,
                "sha256": file_sha256(snapshot),
                "size_bytes": snapshot.stat().st_size,
                "alembic_revision": row[0] if row else None,
            },
            "blobs": manifest_blobs,
        }
        manifest_file = staging / "manifest.json"
        with manifest_file.open("w", encoding="utf-8") as stream:
            stream.write(json.dumps(manifest, ensure_ascii=False, indent=2))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staging, destination)
    except OSError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise _storage_unavailable() from exc
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return destination / "jaildocs.sqlite3"


def backup_path() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return data_dir() / "backups" / f"backup-{stamp}-{uuid4().hex[:8]}"
