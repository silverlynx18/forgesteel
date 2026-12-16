"""Forge Steel Campaign & Backup Integrity Studio (WP-83, strictly read-only)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
STATIC_DIR = HERE / "static"
DEFAULT_DB = REPO_ROOT / "data" / "forgesteel.db"
FALLBACK_DB = REPO_ROOT / "forgesteel.db"
BACKUPS_DIR = REPO_ROOT / "data" / "backups"

app = FastAPI(title="Forge Steel Campaign & Backup Integrity Studio", version="1.0.0")


def resolve_db_path() -> Path:
    if DEFAULT_DB.exists():
        return DEFAULT_DB
    if FALLBACK_DB.exists():
        return FALLBACK_DB
    raise FileNotFoundError("No Forge Steel SQLite database found")


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_backups(backups_dir: Path = BACKUPS_DIR) -> list[dict[str, Any]]:
    if not backups_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(backups_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not p.is_file() or p.name.startswith("."):
            continue
        st = p.stat()
        kind = p.suffix.lstrip(".").lower() or "file"
        # Hash JSON snapshots live; skip hashing >20MB sqlite blobs on overview to stay instant
        digest = _sha256_file(p)[:16] if st.st_size <= 5 * 1024 * 1024 else "large-blob"
        items.append(
            {
                "filename": p.name,
                "kind": kind,
                "size_bytes": st.st_size,
                "modified_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "sha256_prefix": digest,
            }
        )
    return items


def run_db_verification(db_path: Path) -> dict[str, Any]:
    conn = _connect_ro(db_path)
    try:
        quick = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
        fk_issues = [dict(r) for r in conn.execute("PRAGMA foreign_key_check").fetchall()]
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        json_checked = 0
        json_errors: list[str] = []
        for tbl, col in (("heroes", "stats"), ("retainers", "stats"), ("retainers", "abilities")):
            if tbl not in tables:
                continue
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info('{tbl}')").fetchall()]
            if col not in cols:
                continue
            for row in conn.execute(f"SELECT id, {col} FROM '{tbl}'").fetchall():
                raw = row[1]
                if raw is None or raw == "":
                    continue
                json_checked += 1
                try:
                    json.loads(raw)
                except Exception as exc:
                    json_errors.append(f"{tbl}.{row[0]}.{col}: {exc}")

        fk_by_table: dict[str, int] = {}
        for item in fk_issues:
            tbl_name = str(item.get("table", "unknown"))
            fk_by_table[tbl_name] = fk_by_table.get(tbl_name, 0) + 1
        ok = (quick == ["ok"]) and (len(fk_issues) == 0) and (len(json_errors) == 0)
        return {
            "status": "PASS" if ok else "WARN",
            "quick_check": quick,
            "foreign_key_issues": len(fk_issues),
            "fk_by_table": fk_by_table,
            "json_blobs_checked": json_checked,
            "json_errors": json_errors[:10],
            "checked_at_utc": datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        }
    finally:
        conn.close()


@app.get("/integrity", response_class=HTMLResponse)
def integrity_page() -> HTMLResponse:
    html_path = STATIC_DIR / "integrity.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Integrity Studio HTML not found")
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/api/integrity/overview")
def integrity_overview() -> dict[str, Any]:
    db_path = resolve_db_path()
    conn = _connect_ro(db_path)
    try:
        tables = sorted(
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        )
        table_counts = {t: int(conn.execute(f"SELECT COUNT(*) FROM '{t}'").fetchone()[0]) for t in tables}
        quick = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
        fk_count = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        conn.close()

    st = db_path.stat()
    backups = collect_backups()
    return {
        "database_name": db_path.name,
        "database_size_bytes": st.st_size,
        "database_modified_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "quick_check": quick[0] if quick else "unknown",
        "foreign_key_issues": fk_count,
        "table_count": len(tables),
        "total_rows": sum(table_counts.values()),
        "table_counts": table_counts,
        "backups_count": len(backups),
        "backups": backups,
    }


@app.get("/api/integrity/roster")
def integrity_roster() -> dict[str, Any]:
    db_path = resolve_db_path()
    conn = _connect_ro(db_path)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        parties = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT id, name, description, version FROM parties WHERE COALESCE(is_deleted, 0) = 0 ORDER BY name"
                ).fetchall()
            ]
            if "parties" in tables
            else []
        )
        heroes = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT id, party_id, name, ancestry, hero_class, level, stamina_current, stamina_max, recoveries_current, recoveries_max, victories "
                    "FROM heroes WHERE COALESCE(is_deleted, 0) = 0 ORDER BY name"
                ).fetchall()
            ]
            if "heroes" in tables
            else []
        )
        retainers = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT id, party_id, name, retainer_type, level, stamina_current, stamina_max "
                    "FROM retainers WHERE COALESCE(is_deleted, 0) = 0 ORDER BY name"
                ).fetchall()
            ]
            if "retainers" in tables
            else []
        )
        assignments = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT id, hero_id, retainer_id, role_description, active "
                    "FROM hero_retainer_assignments WHERE COALESCE(is_deleted, 0) = 0 ORDER BY id"
                ).fetchall()
            ]
            if "hero_retainer_assignments" in tables
            else []
        )
    finally:
        conn.close()

    return {
        "parties": parties,
        "heroes": heroes,
        "retainers": retainers,
        "assignments": assignments,
    }


@app.post("/api/integrity/verify-db")
def verify_db_endpoint() -> dict[str, Any]:
    return run_db_verification(resolve_db_path())
