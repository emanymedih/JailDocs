"""SQLite connection, UTC datetime type and metadata for the local utility."""

import os
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import DateTime, Engine, create_engine, event
from sqlalchemy.engine import Connection, Dialect
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator[datetime]):
    """Store UTC as naive text (SQLite has no tz support) and always return aware UTC values."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed; use timezone-aware UTC")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


def data_dir() -> Path:
    """Data root. The default is anchored to the project, never to the current directory."""
    configured = os.environ.get("JAILDOCS_DATA_DIR")
    root = (
        Path(configured).expanduser()
        if configured
        else Path(__file__).resolve().parents[2] / "app_data"
    )
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def make_engine(url: str | None = None) -> Engine:
    target = url or f"sqlite:///{data_dir() / 'jaildocs.sqlite3'}"
    engine = create_engine(target, connect_args={"check_same_thread": False, "timeout": 15})

    if target.startswith("sqlite:"):

        @event.listens_for(engine, "connect")
        def configure(dbapi_connection: object, _record: object) -> None:
            # Hand transaction control to SQLAlchemy so every transaction can start with
            # BEGIN IMMEDIATE (SPEC section 18). A deferred read-then-write transaction fails
            # at once with "database is locked" when another writer commits in between,
            # ignoring busy_timeout. Trade-off: reads also take the write lock briefly.
            dbapi_connection.isolation_level = None  # type: ignore[attr-defined]
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=FULL")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.close()

        @event.listens_for(engine, "begin")
        def begin_immediate(connection: Connection) -> None:
            connection.exec_driver_sql("BEGIN IMMEDIATE")

        raw = engine.raw_connection()  # autocommit connection: WAL cannot change inside a tx
        try:
            raw.driver_connection.execute("PRAGMA journal_mode=WAL")  # type: ignore[union-attr]
        finally:
            raw.close()
    return engine


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
