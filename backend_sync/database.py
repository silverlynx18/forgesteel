"""Database configuration and session management for Forge Steel.

SQLite hardening notes
----------------------
A single SQLite file is shared by every party member in a live session (up to
10 concurrent browser connections).  The default ``rollback journal`` mode takes
an exclusive lock for the whole write transaction, so concurrent writers fail
with ``sqlite3.OperationalError: database is locked``.

Every engine built here therefore gets:

* ``journal_mode=WAL``   - readers never block the writer and vice versa.
* ``busy_timeout=30000`` - wait up to 30s for a lock instead of erroring out.
* ``synchronous=NORMAL`` - durable under WAL, far cheaper than FULL.
* ``foreign_keys=ON``    - SQLite ships this OFF by default; the ORM models
                           rely on ``ondelete=CASCADE`` to keep the roster
                           consistent.

Use :func:`create_db_engine` for any new database (including test harnesses) so
those pragmas are never forgotten.
"""

import os
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session

# Central database URL, defaults to local SQLite file for Forge Steel
DATABASE_URL = os.getenv("FORGESTEEL_DATABASE_URL", "sqlite:///./forgesteel.db")

# Milliseconds a writer will block waiting for the SQLite write lock.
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
    """Build an engine with the concurrency pragmas applied for SQLite URLs."""
    if url.startswith("sqlite"):
        connect_args = dict(kwargs.pop("connect_args", None) or {})
        connect_args.setdefault("check_same_thread", False)
        # seconds; mirrors busy_timeout at the pysqlite/driver layer
        connect_args.setdefault("timeout", SQLITE_BUSY_TIMEOUT_MS / 1000.0)
        kwargs["connect_args"] = connect_args

    created = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        event.listen(created, "connect", _apply_sqlite_pragmas)

    return created


# Create engine with thread-safety for SQLite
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
