"""Database configuration and session management for Forge Steel Multi-System TTRPG Hub."""

import os
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session

# Canonical SQLite database path: /home/owen/apps/forgesteel/data/forgesteel.db
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = REPO_ROOT / "data" / "forgesteel.db"
DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("FORGESTEEL_DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")
SQLITE_BUSY_TIMEOUT_MS = 30_000


def _apply_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    """Configure every new SQLite connection for concurrent multi-client use."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def create_db_engine(url: str, **kwargs) -> Engine:
    """Build an engine with concurrency pragmas applied for SQLite URLs."""
    if url.startswith("sqlite"):
        connect_args = dict(kwargs.pop("connect_args", None) or {})
        connect_args.setdefault("check_same_thread", False)
        connect_args.setdefault("timeout", SQLITE_BUSY_TIMEOUT_MS / 1000.0)
        kwargs["connect_args"] = connect_args

    created = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(created, "connect", _apply_sqlite_pragmas)
    return created


engine = create_db_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency for database session lifecycle."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(target_engine=None):
    """Initialize database tables."""
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
