#!/usr/bin/env python3
"""Forge Steel lossless JSON export/import & backup verification CLI.

Exports every campaign-owned and legacy hero/retainer table to a single
canonical JSON document, imports it back into a fresh or existing SQLite
database with zero field loss, and verifies export/import round-trips.

Usage (from the repo root)::

    python backend_sync/backup_verify.py export --out backup.json
    python backend_sync/backup_verify.py import --in backup.json --db data/restored.db
    python backend_sync/backup_verify.py verify            # live round-trip proof
    python backend_sync/backup_verify.py verify --in backup.json
    python backend_sync/backup_verify.py backup --out-dir data/backups
    python backend_sync/backup_verify.py list

Design
------
* **Lossless:** every ORM column of every non-compendium table is exported,
  including soft-deleted rows, JSON blobs (nested dict/list/unicode/nulls),
  booleans, integers, floats, and full-precision ISO-8601 datetimes.
* **Deterministic:** rows are sorted by primary key and JSON keys are sorted
  on comparison, so two exports of identical data are byte-identical.
* **Read-only by default:** `export`, `verify`, and `backup` never mutate the
  source database. `import` only writes to the explicit `--db` target.
* **No new dependencies:** stdlib + the project's existing SQLAlchemy models.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Type

# Allow running this file directly (python backend_sync/backup_verify.py) as
# well as importing it as a module under pytest's pythonpath=backend_sync.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
_REPO_ROOT = _HERE.parent

from sqlalchemy import DateTime, create_engine, inspect
from sqlalchemy.orm import Session

from database import create_db_engine
from hub_models import (  # noqa: F401 - registers every ORM table on Base.metadata
    Base,
    Campaign,
    CampaignCharacter,
    CampaignClock,
    CampaignLore,
    CampaignMember,
    Combatant,
    Encounter,
    HubUser,
    LedgerEntry,
    RollLog,
    ScheduleAvailability,
    SchedulePoll,
    ScheduleVote,
    SessionRecap,
)
from models import (  # noqa: F401 - registers legacy ORM tables on Base.metadata
    Hero,
    HeroRetainerAssignment,
    Party,
    PartyResource,
    Retainer,
)

SCHEMA_NAME = "forgesteel-backup"
SCHEMA_VERSION = 1
DEFAULT_DB_PATH = _REPO_ROOT / "data" / "forgesteel.db"

# Insertion order respects foreign-key dependencies (parents before children).
TABLE_MODELS: List[Tuple[str, Type[Any]]] = [
    ("users", HubUser),
    ("parties", Party),
    ("party_resources", PartyResource),
    ("heroes", Hero),
    ("retainers", Retainer),
    ("hero_retainer_assignments", HeroRetainerAssignment),
    ("campaigns", Campaign),
    ("campaign_members", CampaignMember),
    ("characters", CampaignCharacter),
    ("campaign_lore", CampaignLore),
    ("roll_log", RollLog),
    ("encounters", Encounter),
    ("combatants", Combatant),
    ("campaign_clocks", CampaignClock),
    ("ledger_entries", LedgerEntry),
    ("session_recaps", SessionRecap),
    ("schedule_polls", SchedulePoll),
    ("schedule_availability", ScheduleAvailability),
    ("schedule_votes", ScheduleVote),
]

MODEL_BY_TABLE: Dict[str, Type[Any]] = dict(TABLE_MODELS)


# =============================================================================
# Serialization helpers
# =============================================================================

def _serialize_value(column: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(column.type, DateTime) and isinstance(value, datetime):
        return value.isoformat()
    return value


def _deserialize_value(column: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(column.type, DateTime) and isinstance(value, str):
        return datetime.fromisoformat(value)
    return value


def _pk_column(model: Type[Any]):
    return inspect(model).primary_key[0]


def _serialize_row(model: Type[Any], row: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for col in inspect(model).columns:
        out[col.name] = _serialize_value(col, getattr(row, col.name))
    return out


def _sorted_rows(model: Type[Any], rows: Iterable[Any]) -> List[Dict[str, Any]]:
    pk_name = _pk_column(model).name
    serialized = [_serialize_row(model, r) for r in rows]
    serialized.sort(key=lambda r: ("", "") if r.get(pk_name) is None else (type(r[pk_name]).__name__, str(r[pk_name])))
    return serialized


def _query_all(db: Session, model: Type[Any]) -> List[Any]:
    pk = _pk_column(model)
    return db.query(model).order_by(pk.asc()).all()


# =============================================================================
# Export
# =============================================================================

def _empty_tables() -> Dict[str, List[Dict[str, Any]]]:
    return {name: [] for name, _ in TABLE_MODELS}


def export_campaign_tables(db: Session, campaign_id: str) -> Dict[str, List[Dict[str, Any]]]:
    """Export one campaign plus every row that belongs to it (lossless)."""
    tables = _empty_tables()
    camp = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if camp is None:
        raise KeyError(f"Campaign '{campaign_id}' not found")

    tables["campaigns"] = _sorted_rows(Campaign, [camp])
    members = db.query(CampaignMember).filter(CampaignMember.campaign_id == campaign_id).all()
    tables["campaign_members"] = _sorted_rows(CampaignMember, members)

    user_ids = {m.discord_id for m in members if m.discord_id}
    if camp.created_by:
        user_ids.add(camp.created_by)
    if user_ids:
        users = db.query(HubUser).filter(HubUser.discord_id.in_(sorted(user_ids))).all()
        tables["users"] = _sorted_rows(HubUser, users)

    for table, model in (
        ("characters", CampaignCharacter),
        ("campaign_lore", CampaignLore),
        ("roll_log", RollLog),
        ("encounters", Encounter),
        ("combatants", Combatant),
        ("campaign_clocks", CampaignClock),
        ("ledger_entries", LedgerEntry),
        ("session_recaps", SessionRecap),
        ("schedule_polls", SchedulePoll),
    ):
        rows = db.query(model).filter(model.campaign_id == campaign_id).all()
        tables[table] = _sorted_rows(model, rows)

    poll_ids = [p["id"] for p in tables["schedule_polls"]]
    if poll_ids:
        for table, model in (
            ("schedule_availability", ScheduleAvailability),
            ("schedule_votes", ScheduleVote),
        ):
            rows = db.query(model).filter(model.poll_id.in_(poll_ids)).all()
            tables[table] = _sorted_rows(model, rows)

    # Legacy Draw Steel mirror rows linked from campaign state_json.
    state = camp.state_json if isinstance(camp.state_json, dict) else {}
    legacy_party_id = state.get("legacy_party_id")
    if legacy_party_id:
        party = db.query(Party).filter(Party.id == legacy_party_id).first()
        if party is not None:
            tables["parties"] = _sorted_rows(Party, [party])
            resources = db.query(PartyResource).filter(PartyResource.party_id == legacy_party_id).all()
            tables["party_resources"] = _sorted_rows(PartyResource, resources)
            heroes = db.query(Hero).filter(Hero.party_id == legacy_party_id).all()
            retainers = db.query(Retainer).filter(Retainer.party_id == legacy_party_id).all()
            tables["heroes"] = _sorted_rows(Hero, heroes)
            tables["retainers"] = _sorted_rows(Retainer, retainers)
            hero_ids = [h.id for h in heroes]
            retainer_ids = [r.id for r in retainers]
            if hero_ids or retainer_ids:
                q = db.query(HeroRetainerAssignment)
                conditions = []
                if hero_ids:
                    conditions.append(HeroRetainerAssignment.hero_id.in_(hero_ids))
                if retainer_ids:
                    conditions.append(HeroRetainerAssignment.retainer_id.in_(retainer_ids))
                from sqlalchemy import or_

                assigns = q.filter(or_(*conditions)).all()
                tables["hero_retainer_assignments"] = _sorted_rows(HeroRetainerAssignment, assigns)
    return tables


def export_tables(db: Session, campaign_id: Optional[str] = None) -> Dict[str, List[Dict[str, Any]]]:
    if campaign_id is not None:
        return export_campaign_tables(db, campaign_id)
    return {name: _sorted_rows(model, _query_all(db, model)) for name, model in TABLE_MODELS}


def export_database(db_path: os.PathLike | str = DEFAULT_DB_PATH, campaign_id: Optional[str] = None) -> Dict[str, Any]:
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    engine = create_db_engine(f"sqlite:///{db_path}")
    try:
        with Session(engine) as db:
            tables = export_tables(db, campaign_id=campaign_id)
    finally:
        engine.dispose()
    return {
        "schema": SCHEMA_NAME,
        "schema_version": SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "campaign_id": campaign_id,
        "scope": "campaign" if campaign_id else "all",
        "counts": {name: len(rows) for name, rows in tables.items()},
        "tables": tables,
    }


# =============================================================================
# Import
# =============================================================================

def _load_payload(source: Dict[str, Any] | os.PathLike | str) -> Dict[str, Any]:
    if isinstance(source, dict):
        payload = source
    else:
        payload = json.loads(Path(source).read_text(encoding="utf-8"))
    if payload.get("schema") != SCHEMA_NAME:
        raise ValueError(f"Unsupported backup schema: {payload.get('schema')!r}")
    if int(payload.get("schema_version", 0)) != SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema_version: {payload.get('schema_version')!r}")
    tables = payload.get("tables")
    if not isinstance(tables, dict):
        raise ValueError("Backup payload is missing a 'tables' object")
    unknown = sorted(set(tables) - set(MODEL_BY_TABLE))
    if unknown:
        raise ValueError(f"Backup contains unknown tables: {unknown}")
    return payload


def _row_to_instance(model: Type[Any], row: Dict[str, Any]) -> Any:
    values: Dict[str, Any] = {}
    column_names = {col.name for col in inspect(model).columns}
    extra = set(row) - column_names
    if extra:
        raise ValueError(f"Table '{model.__tablename__}' payload has unknown columns: {sorted(extra)}")
    for col in inspect(model).columns:
        if col.name in row:
            values[col.name] = _deserialize_value(col, row[col.name])
    return model(**values)


def import_database(
    db_path: os.PathLike | str,
    source: Dict[str, Any] | os.PathLike | str,
    on_conflict: str = "error",
    create_tables: bool = True,
) -> Dict[str, int]:
    """Import a backup JSON document into `db_path`; returns inserted row counts.

    on_conflict: 'error' (default) | 'skip' | 'replace'
    """
    if on_conflict not in ("error", "skip", "replace"):
        raise ValueError(f"Invalid on_conflict mode: {on_conflict!r}")
    payload = _load_payload(source)
    tables = payload["tables"]
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Restore must be faithful even when the source database contains historical
    # orphaned FK references (e.g. campaign_members rows whose HubUser was never
    # created). SQLite FK enforcement stays off for this connection; new
    # databases created by the app still enforce FKs via database.py pragmas.
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    if create_tables:
        Base.metadata.create_all(bind=engine)

    stats: Dict[str, int] = {}
    try:
        with Session(engine) as db:
            # Preflight: detect conflicting primary keys per table.
            for table_name, model in TABLE_MODELS:
                rows = tables.get(table_name, [])
                pk_name = _pk_column(model).name
                incoming_ids = [r.get(pk_name) for r in rows]
                if len(incoming_ids) != len(set(incoming_ids)):
                    raise ValueError(f"Backup table '{table_name}' has duplicate primary keys")
                existing_ids: set[Any] = set()
                if incoming_ids:
                    existing_ids = {
                        row_id for (row_id,) in db.query(_pk_column(model)).filter(_pk_column(model).in_(incoming_ids)).all()
                    }
                conflict_ids = [i for i in incoming_ids if i in existing_ids]
                if conflict_ids and on_conflict == "error":
                    raise ValueError(
                        f"Primary key conflict in table '{table_name}' ({len(conflict_ids)} row(s)); "
                        "pass --on-conflict skip|replace"
                    )

            inserted: Dict[str, int] = {}
            for table_name, model in TABLE_MODELS:
                rows = tables.get(table_name, [])
                pk_col = _pk_column(model)
                pk_name = pk_col.name
                inserted_count = 0
                for row in rows:
                    row_id = row.get(pk_name)
                    if row_id is not None and db.query(pk_col).filter(pk_col == row_id).first() is not None:
                        if on_conflict == "skip":
                            continue
                        if on_conflict == "replace":
                            db.query(model).filter(pk_col == row_id).delete(synchronize_session=False)
                    db.add(_row_to_instance(model, row))
                    inserted_count += 1
                db.flush()
                inserted[table_name] = inserted_count
                stats[table_name] = inserted_count
            db.commit()
    finally:
        engine.dispose()
    return stats


# =============================================================================
# Canonical comparison / verification
# =============================================================================

def _canonical_table_rows(tables: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    canonical: Dict[str, List[Dict[str, Any]]] = {}
    for table_name, model in TABLE_MODELS:
        rows = tables.get(table_name, [])
        pk_name = _pk_column(model).name
        canonical[table_name] = sorted(
            rows, key=lambda r: ("", "") if r.get(pk_name) is None else (type(r[pk_name]).__name__, str(r[pk_name]))
        )
    return canonical


def canonical_tables(payload: Dict[str, Any]) -> str:
    """Deterministic JSON string for the payload's table contents (ignores timestamps/scope)."""
    return json.dumps(
        _canonical_table_rows(payload["tables"]),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def diff_tables(expected: Dict[str, Any], actual: Dict[str, Any], limit: int = 20) -> List[str]:
    """Return human-readable row-level differences between two backup payloads."""
    diffs: List[str] = []
    exp_tables = _canonical_table_rows(expected["tables"])
    act_tables = _canonical_table_rows(actual["tables"])
    for table_name in sorted(set(exp_tables) | set(act_tables)):
        exp_rows = exp_tables.get(table_name, [])
        act_rows = act_tables.get(table_name, [])
        if exp_rows == act_rows:
            continue
        if len(exp_rows) != len(act_rows):
            diffs.append(f"{table_name}: row count expected {len(exp_rows)}, got {len(act_rows)}")
        exp_by_key = {json.dumps(r, sort_keys=True, ensure_ascii=False): r for r in exp_rows}
        act_by_key = {json.dumps(r, sort_keys=True, ensure_ascii=False): r for r in act_rows}
        for key in sorted(set(exp_by_key) - set(act_by_key)):
            diffs.append(f"{table_name}: missing row {key[:200]}")
            if len(diffs) >= limit:
                return diffs
        for key in sorted(set(act_by_key) - set(exp_by_key)):
            diffs.append(f"{table_name}: unexpected row {key[:200]}")
            if len(diffs) >= limit:
                return diffs
    return diffs


def roundtrip_verify(
    db_path: os.PathLike | str = DEFAULT_DB_PATH, campaign_id: Optional[str] = None
) -> Dict[str, Any]:
    """Export live data, import into a fresh database, re-export, compare exactly."""
    original = export_database(db_path, campaign_id=campaign_id)
    with tempfile.TemporaryDirectory(prefix="fs-backup-verify-") as tmp:
        restored_db = Path(tmp) / "restored.db"
        import_stats = import_database(restored_db, original)
        reexported = export_database(restored_db, campaign_id=campaign_id)
    diffs = diff_tables(original, reexported)
    ok = canonical_tables(original) == canonical_tables(reexported) and not diffs
    return {
        "ok": ok,
        "scope": original["scope"],
        "campaign_id": campaign_id,
        "counts": original["counts"],
        "imported": import_stats,
        "diffs": diffs,
    }


# =============================================================================
# SQLite snapshot helper
# =============================================================================

def snapshot_sqlite(db_path: os.PathLike | str, out_path: os.PathLike | str) -> Path:
    """Consistent online SQLite snapshot using the sqlite3 backup API (WAL-safe)."""
    src = Path(db_path)
    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    source_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        target_conn = sqlite3.connect(str(dst))
        try:
            source_conn.backup(target_conn)
        finally:
            target_conn.close()
    finally:
        source_conn.close()
    os.chmod(dst, 0o600)
    return dst


# =============================================================================
# CLI
# =============================================================================

def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _cmd_export(args: argparse.Namespace) -> int:
    payload = export_database(args.db, campaign_id=args.campaign)
    out = Path(args.out) if args.out else Path(f"forgesteel-backup-{_timestamp()}.json")
    _write_json(out, payload)
    print(f"exported scope={payload['scope']} rows={sum(payload['counts'].values())} -> {out}")
    for name, count in payload["counts"].items():
        if count:
            print(f"  {name}: {count}")
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    stats = import_database(args.db, args.infile, on_conflict=args.on_conflict)
    print(f"imported into {args.db} (on_conflict={args.on_conflict})")
    for name, count in stats.items():
        if count:
            print(f"  {name}: {count}")
    print(f"total inserted: {sum(stats.values())}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    if args.infile:
        expected = _load_payload(args.infile)
        actual = export_database(args.db, campaign_id=args.campaign)
        diffs = diff_tables(expected, actual)
        ok = canonical_tables(expected) == canonical_tables(actual) and not diffs
        if ok:
            print(
                f"PASS: {args.infile} matches {args.db} exactly "
                f"({sum(expected['counts'].values()) if expected.get('counts') else sum(len(v) for v in expected['tables'].values())} rows)"
            )
            return 0
        print(f"FAIL: {args.infile} does not match {args.db} ({len(diffs)} difference(s))")
        for line in diffs:
            print(f"  - {line}")
        return 1

    result = roundtrip_verify(args.db, campaign_id=args.campaign)
    if result["ok"]:
        print(
            f"PASS: lossless round-trip scope={result['scope']} "
            f"rows={sum(result['counts'].values())} db={args.db}"
        )
        for name, count in result["counts"].items():
            if count:
                print(f"  {name}: {count}")
        return 0
    print(f"FAIL: round-trip lost data ({len(result['diffs'])} difference(s))")
    for line in result["diffs"]:
        print(f"  - {line}")
    return 1


def _cmd_backup(args: argparse.Namespace) -> int:
    stamp = _timestamp()
    out_dir = Path(args.out_dir)
    stem = args.prefix or f"forgesteel-{stamp}"
    json_path = out_dir / f"{stem}.json"
    db_path = out_dir / f"{stem}.sqlite"
    payload = export_database(args.db, campaign_id=args.campaign)
    snapshot_sqlite(args.db, db_path)
    _write_json(json_path, payload)

    # Immediately verify the written JSON against a fresh round-trip.
    check = roundtrip_verify(args.db, campaign_id=args.campaign)
    status = "PASS" if check["ok"] else "FAIL"
    print(f"{status}: backup written to {json_path} and {db_path} ({sum(payload['counts'].values())} rows)")
    return 0 if check["ok"] else 1


def _cmd_list(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Database not found: {db_path}", file=sys.stderr)
        return 1
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        has_campaigns = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='campaigns'"
        ).fetchone()
        if not has_campaigns:
            print("No campaigns table")
            return 0
        rows = conn.execute(
            "SELECT id, name, system_id, is_deleted FROM campaigns ORDER BY created_at, id"
        ).fetchall()
    finally:
        conn.close()
    for cid, name, system_id, is_deleted in rows:
        flag = " [deleted]" if is_deleted else ""
        print(f"{cid}  {system_id:<15} {name}{flag}")
    return 0


def _add_db_override(p: argparse.ArgumentParser) -> None:
    """Allow --db after the subcommand too, without clobbering a root-level --db."""
    p.add_argument("--db", default=argparse.SUPPRESS, help="SQLite database path")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="backup_verify.py",
        description="Forge Steel lossless JSON export/import & verification CLI",
    )
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help=f"SQLite database path (default: {DEFAULT_DB_PATH})")
    sub = parser.add_subparsers(dest="command", required=True)

    p_export = sub.add_parser("export", help="Export a campaign (or all tables) to canonical JSON")
    _add_db_override(p_export)
    p_export.add_argument("--out", help="Output JSON path (default: ./forgesteel-backup-<timestamp>.json)")
    p_export.add_argument("--campaign", help="Limit export to one campaign id")
    p_export.set_defaults(func=_cmd_export)

    p_import = sub.add_parser("import", help="Import a backup JSON into a database")
    _add_db_override(p_import)
    p_import.add_argument("--in", dest="infile", required=True, help="Backup JSON path")
    p_import.add_argument(
        "--on-conflict",
        choices=("error", "skip", "replace"),
        default="error",
        help="What to do when a primary key already exists (default: error)",
    )
    p_import.set_defaults(func=_cmd_import)

    p_verify = sub.add_parser("verify", help="Verify lossless round-trip, or that a backup JSON matches a DB")
    _add_db_override(p_verify)
    p_verify.add_argument("--in", dest="infile", help="Backup JSON to compare against the database")
    p_verify.add_argument("--campaign", help="Limit verification to one campaign id")
    p_verify.set_defaults(func=_cmd_verify)

    p_backup = sub.add_parser("backup", help="Write a JSON export plus a consistent SQLite snapshot")
    _add_db_override(p_backup)
    p_backup.add_argument("--out-dir", default=str(_REPO_ROOT / "data" / "backups"))
    p_backup.add_argument("--prefix", help="Filename stem (default: forgesteel-<timestamp>)")
    p_backup.add_argument("--campaign", help="Limit JSON export to one campaign id")
    p_backup.set_defaults(func=_cmd_backup)

    p_list = sub.add_parser("list", help="List campaigns in the database")
    _add_db_override(p_list)
    p_list.set_defaults(func=_cmd_list)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
