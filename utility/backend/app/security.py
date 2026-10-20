# ruff: noqa: B008
"""Local session token and project access checks."""

import os
import secrets
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, data_dir
from app.errors import AppError, not_found
from app.models import Actor, ProjectAccess


def token_path() -> Path:
    """Return the session token file, creating it atomically with owner-only permissions.

    POSIX honours the 0o600 mode. On Windows the mode is ignored, so the file inherits the ACL of
    the data directory: keep the data directory inside the user's profile.
    """
    path = data_dir() / "config" / "session.token"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temp = path.with_name(f".session-{secrets.token_hex(4)}.tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(secrets.token_urlsafe(32))
        os.replace(temp, path)
    return path


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def authenticate(
    authorization: str | None = Header(default=None), db: Session = Depends(get_db)
) -> Actor:
    expected = token_path().read_text(encoding="utf-8").strip().encode("utf-8")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer":
        supplied = ""
    # Compare bytes: str comparison raises TypeError for non-ASCII input and would give a 500.
    if not secrets.compare_digest(supplied.strip().encode("utf-8"), expected):
        raise AppError(401, "UNAUTHORIZED", "A valid local session is required")
    actor = db.scalar(
        select(Actor).where(Actor.principal == "owner_ui").order_by(Actor.id).limit(1)
    )
    if actor is None:
        actor = Actor(display_name="Local owner", principal="owner_ui")
        db.add(actor)
    db.commit()  # end the transaction now: it holds the SQLite write lock until closed
    return actor


def require_owner(actor: Actor = Depends(authenticate)) -> Actor:
    if actor.principal != "owner_ui":
        raise AppError(403, "FORBIDDEN", "An owner session is required")
    return actor


def require_project_access(db: Session, actor: Actor, project_id: str) -> None:
    allowed = db.scalar(
        select(ProjectAccess.project_id).where(
            ProjectAccess.actor_id == actor.id, ProjectAccess.project_id == project_id
        )
    )
    if allowed is None:
        raise not_found("Project")
