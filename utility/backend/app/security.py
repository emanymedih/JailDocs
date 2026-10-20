# ruff: noqa: B008
"""Local session token and project access checks."""

import secrets
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, data_dir
from app.models import Actor, ProjectAccess


def token_path() -> Path:
    path = data_dir() / "config" / "session.token"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        path.chmod(0o600)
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
    expected = token_path().read_text(encoding="utf-8").strip()
    supplied = authorization.removeprefix("Bearer ") if authorization else ""
    if not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Valid local session token required")
    actor = db.scalar(select(Actor).order_by(Actor.id).limit(1))
    if actor is None:
        actor = Actor(display_name="Local owner")
        db.add(actor)
        db.commit()
        db.refresh(actor)
    return actor


def require_project_access(db: Session, actor: Actor, project_id: str) -> None:
    allowed = db.scalar(
        select(ProjectAccess.project_id).where(
            ProjectAccess.actor_id == actor.id, ProjectAccess.project_id == project_id
        )
    )
    if allowed is None:
        raise HTTPException(status_code=404, detail="Project not found")
