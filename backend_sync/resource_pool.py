"""Concurrency-safe shared party resource pool (stamina / gold / supplies).

Design
------
A party of up to ten players shares one resource pool.  Every player client can
spend or grant resources at the same instant, which means the writes race.
Three independent layers keep the balances correct:

1. **Per-party in-process locks.**  ``party_guard`` serialises mutations for the
   same party inside this worker process, so requests queue instead of fighting.
   Locks are acquired in sorted ``party_id`` order, so a two-party transfer can
   never deadlock against the reverse transfer.

2. **Guarded atomic SQL.**  Balances are never read into Python, modified, and
   written back (that pattern silently loses updates).  Each mutation is a
   single ``UPDATE ... WHERE party_id = :pid AND gold + :delta >= 0`` statement,
   so SQLite evaluates the affordability check and the write under one write
   lock.  ``rowcount == 0`` means "the pool could not afford this" and the whole
   delta is rejected without partial application.

3. **WAL + busy_timeout + retry.**  ``database.create_db_engine`` runs SQLite in
   WAL mode with a 30s busy timeout, and ``_atomic`` retries with exponential
   backoff if the driver still reports a lock.  ``database is locked`` therefore
   never surfaces to a player.

Stamina is capped at ``stamina_max``; gold and supplies are unbounded upwards
but can never go negative.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from contextlib import contextmanager
from typing import Dict, Iterable, Iterator, List, Sequence, Tuple

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from models import Party, PartyResource, utc_now

logger = logging.getLogger(__name__)

#: Statement attempts before a lock error is considered fatal.
MAX_LOCK_RETRIES = 8
#: First retry delay (seconds); doubles per attempt up to ``LOCK_BACKOFF_CAP``.
LOCK_BACKOFF_BASE = 0.02
LOCK_BACKOFF_CAP = 0.5
#: How long a request waits for its party's in-process lock.
LOCK_ACQUIRE_TIMEOUT = 30.0

DEFAULT_STAMINA_MAX = 100


class ResourcePoolError(Exception):
    """Base class for resource pool failures mapped to HTTP errors."""

    status_code = 400


class PartyNotFound(ResourcePoolError):
    """The referenced party does not exist or has been soft-deleted."""

    status_code = 404


class InsufficientResources(ResourcePoolError):
    """A spend or transfer exceeded what the pool actually holds."""

    status_code = 409

    def __init__(self, party_id: str, detail: str):
        super().__init__(detail)
        self.party_id = party_id
        self.detail = detail


# ---------------------------------------------------------------------------
# Per-party lock registry
# ---------------------------------------------------------------------------

_registry_lock = threading.Lock()
_party_locks: Dict[str, threading.RLock] = {}


def get_party_lock(party_id: str) -> threading.RLock:
    """Return the process-wide re-entrant lock for ``party_id``."""
    with _registry_lock:
        lock = _party_locks.get(party_id)
        if lock is None:
            lock = threading.RLock()
            _party_locks[party_id] = lock
        return lock


@contextmanager
def party_guard(*party_ids: str) -> Iterator[None]:
    """Hold the locks for every given party, ordered to prevent deadlock."""
    ordered: List[str] = sorted({pid for pid in party_ids if pid})
    acquired: List[threading.RLock] = []
    try:
        for pid in ordered:
            lock = get_party_lock(pid)
            if not lock.acquire(timeout=LOCK_ACQUIRE_TIMEOUT):
                raise ResourcePoolError(
                    f"Timed out waiting for the resource lock on party {pid}"
                )
            acquired.append(lock)
        yield
    finally:
        for lock in reversed(acquired):
            lock.release()


# ---------------------------------------------------------------------------
# SQL statements
# ---------------------------------------------------------------------------

_ENSURE_ROW = text(
    """
    INSERT INTO party_resources
        (party_id, stamina, stamina_max, gold, supplies, created_at, updated_at, version)
    SELECT :pid, 0, :stamina_max, 0, 0, :now, :now, 1
     WHERE NOT EXISTS (SELECT 1 FROM party_resources WHERE party_id = :pid)
    """
)

_ADJUST = text(
    """
    UPDATE party_resources
       SET stamina = CASE
                       WHEN stamina + :d_stamina > stamina_max THEN stamina_max
                       WHEN stamina + :d_stamina < 0 THEN 0
                       ELSE stamina + :d_stamina
                     END,
           gold     = gold + :d_gold,
           supplies = supplies + :d_supplies,
           updated_at = :now,
           version  = version + 1
     WHERE party_id = :pid
       AND stamina + :d_stamina >= 0
       AND gold + :d_gold >= 0
       AND supplies + :d_supplies >= 0
    """
)

_SEED = text(
    """
    UPDATE party_resources
       SET stamina = :stamina,
           stamina_max = :stamina_max,
           gold = :gold,
           supplies = :supplies,
           updated_at = :now,
           version = version + 1
     WHERE party_id = :pid
    """
)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _is_lock_error(exc: OperationalError) -> bool:
    message = str(getattr(exc, "orig", exc)).lower()
    return (
        "database is locked" in message
        or "database table is locked" in message
        or "database is busy" in message
    )


def _atomic(
    db: Session,
    statements: Sequence[Tuple[object, dict]],
    *,
    party_id: str,
    label: str,
    require_all: bool = True,
) -> List[int]:
    """Run ``statements`` as one retried transaction; return their rowcounts.

    With ``require_all`` (the default) a zero rowcount on any statement means a
    guard rejected the mutation, so the transaction is rolled back and
    :class:`InsufficientResources` is raised.  Pass ``require_all=False`` for
    idempotent statements such as "insert the row if it is missing".
    """
    delay = LOCK_BACKOFF_BASE

    for attempt in range(1, MAX_LOCK_RETRIES + 1):
        rowcounts: List[int] = []
        try:
            for statement, params in statements:
                rowcounts.append(db.execute(statement, params).rowcount)
            if require_all and any(count == 0 for count in rowcounts):
                db.rollback()
                raise InsufficientResources(
                    party_id,
                    f"{label} rejected: the party does not hold enough of the requested resource",
                )
            db.commit()
            return rowcounts
        except OperationalError as exc:
            db.rollback()
            if not _is_lock_error(exc) or attempt == MAX_LOCK_RETRIES:
                raise
            logger.warning(
                "%s hit a SQLite lock (attempt %d/%d), retrying in %.3fs",
                label,
                attempt,
                MAX_LOCK_RETRIES,
                delay,
            )
            time.sleep(delay + random.uniform(0, delay / 2))
            delay = min(delay * 2, LOCK_BACKOFF_CAP)

    raise ResourcePoolError(f"{label} exhausted {MAX_LOCK_RETRIES} retries")  # pragma: no cover


def _require_party(db: Session, party_id: str) -> Party:
    party = db.query(Party).filter(Party.id == party_id).first()
    if party is None or party.is_deleted:
        raise PartyNotFound(f"Party {party_id} not found")
    return party


def _ensure_row(db: Session, party_id: str, stamina_max: int = DEFAULT_STAMINA_MAX) -> None:
    _atomic(
        db,
        [(_ENSURE_ROW, {"pid": party_id, "stamina_max": stamina_max, "now": utc_now()})],
        party_id=party_id,
        label="ensure resource pool",
        require_all=False,
    )


def _reload(db: Session, party_id: str) -> PartyResource:
    db.expire_all()
    pool = db.get(PartyResource, party_id, populate_existing=True)
    if pool is None:  # pragma: no cover - only if the row vanished mid-call
        raise PartyNotFound(f"Resource pool for party {party_id} not found")
    return pool


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_pool(db: Session, party_id: str) -> PartyResource:
    """Return the pool for ``party_id``, creating an empty one on first access."""
    _require_party(db, party_id)
    with party_guard(party_id):
        pool = db.get(PartyResource, party_id)
        if pool is None:
            _ensure_row(db, party_id)
            pool = _reload(db, party_id)
        return pool


def seed_pool(
    db: Session,
    party_id: str,
    *,
    stamina: int = 0,
    stamina_max: int = DEFAULT_STAMINA_MAX,
    gold: int = 0,
    supplies: int = 0,
) -> PartyResource:
    """Create or overwrite the pool with explicit starting balances."""
    _require_party(db, party_id)
    with party_guard(party_id):
        _ensure_row(db, party_id, stamina_max)
        _atomic(
            db,
            [
                (
                    _SEED,
                    {
                        "pid": party_id,
                        "stamina": max(0, min(stamina, stamina_max)),
                        "stamina_max": max(0, stamina_max),
                        "gold": max(0, gold),
                        "supplies": max(0, supplies),
                        "now": utc_now(),
                    },
                )
            ],
            party_id=party_id,
            label="seed resource pool",
        )
        return _reload(db, party_id)


def adjust_pool(
    db: Session,
    party_id: str,
    *,
    stamina: int = 0,
    gold: int = 0,
    supplies: int = 0,
) -> PartyResource:
    """Apply a signed delta atomically; raise 409 if the pool cannot afford it."""
    if stamina == 0 and gold == 0 and supplies == 0:
        return get_pool(db, party_id)

    _require_party(db, party_id)
    with party_guard(party_id):
        _ensure_row(db, party_id)
        _atomic(
            db,
            [
                (
                    _ADJUST,
                    {
                        "pid": party_id,
                        "d_stamina": int(stamina),
                        "d_gold": int(gold),
                        "d_supplies": int(supplies),
                        "now": utc_now(),
                    },
                )
            ],
            party_id=party_id,
            label="adjust resource pool",
        )
        return _reload(db, party_id)


def transfer(
    db: Session,
    from_party_id: str,
    to_party_id: str,
    *,
    stamina: int = 0,
    gold: int = 0,
    supplies: int = 0,
) -> Tuple[PartyResource, PartyResource]:
    """Move resources between two pools in one all-or-nothing transaction."""
    if from_party_id == to_party_id:
        raise ResourcePoolError("Cannot transfer resources to the same party")

    _require_party(db, from_party_id)
    _require_party(db, to_party_id)

    with party_guard(from_party_id, to_party_id):
        _ensure_row(db, from_party_id)
        _ensure_row(db, to_party_id)
        now = utc_now()
        _atomic(
            db,
            [
                (
                    _ADJUST,
                    {
                        "pid": from_party_id,
                        "d_stamina": -abs(int(stamina)),
                        "d_gold": -abs(int(gold)),
                        "d_supplies": -abs(int(supplies)),
                        "now": now,
                    },
                ),
                (
                    _ADJUST,
                    {
                        "pid": to_party_id,
                        "d_stamina": abs(int(stamina)),
                        "d_gold": abs(int(gold)),
                        "d_supplies": abs(int(supplies)),
                        "now": now,
                    },
                ),
            ],
            party_id=from_party_id,
            label="transfer resources",
        )
        return _reload(db, from_party_id), _reload(db, to_party_id)
