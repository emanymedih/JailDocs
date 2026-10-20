"""SQLite connection and metadata for the local utility."""

import os
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def data_dir() -> Path:
    root = Path(os.environ.get("JAILDOCS_DATA_DIR", "app_data")).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def make_engine(url: str | None = None) -> Engine:
    target = url or f"sqlite:///{data_dir() / 'jaildocs.sqlite3'}"
    engine = create_engine(target, connect_args={"check_same_thread": False, "timeout": 5})

    @event.listens_for(engine, "connect")
    def configure(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA synchronous=FULL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    if target.startswith("sqlite:"):
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    return engine


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
