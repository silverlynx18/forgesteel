"""WP-104: Zero-CDN Forge Steel Party Readiness & Encounter Telemetry Studio."""
from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, PlainTextResponse

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "forgesteel.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _readiness(stamina_pct: float, rec_pct: float) -> str:
    if stamina_pct <= 35.0 or rec_pct <= 15.0:
        return "CRITICAL"
    if stamina_pct <= 70.0 or rec_pct <= 50.0:
        return "WINDED"
    return "READY"


def query_party_roster(
    include_retainers: bool = True,
    readiness_filter: str | None = None,
) -> dict[str, Any]:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        parties = [dict(r) for r in conn.execute("SELECT id, name, description FROM parties WHERE COALESCE(is_deleted,0)=0").fetchall()]
        heroes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, party_id, name, ancestry, hero_class, level,
                       stamina_current, stamina_max, stamina_temp,
                       recoveries_current, recoveries_max, speed, stability, victories
                FROM heroes WHERE COALESCE(is_deleted,0)=0 ORDER BY level DESC, name
                """
            ).fetchall()
        ]
        retainers = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, party_id, name, retainer_type, level,
                       stamina_current, stamina_max, stamina_temp,
                       recoveries_current, recoveries_max
                FROM retainers WHERE COALESCE(is_deleted,0)=0 ORDER BY name
                """
            ).fetchall()
        ]
    finally:
        conn.close()

    roster: list[dict[str, Any]] = []
    for h in heroes:
        s_max = max(1, int(h.get("stamina_max") or 1))
        s_cur = int(h.get("stamina_current") or 0)
        r_max = max(1, int(h.get("recoveries_max") or 1))
        r_cur = int(h.get("recoveries_current") or 0)
        s_pct = round((s_cur / s_max) * 100.0, 1)
        r_pct = round((r_cur / r_max) * 100.0, 1)
        roster.append(
            {
                "id": h["id"],
                "role": "HERO",
                "name": h["name"],
                "ancestry_or_type": h.get("ancestry") or "Unknown",
                "hero_class": h.get("hero_class") or "Unknown",
                "level": int(h.get("level") or 1),
                "stamina_current": s_cur,
                "stamina_max": s_max,
                "stamina_pct": s_pct,
                "recoveries_current": r_cur,
                "recoveries_max": r_max,
                "recoveries_pct": r_pct,
                "victories": int(h.get("victories") or 0),
                "readiness": _readiness(s_pct, r_pct),
            }
        )

    if include_retainers:
        for rt in retainers:
            s_max = max(1, int(rt.get("stamina_max") or 1))
            s_cur = int(rt.get("stamina_current") or 0)
            r_max = max(1, int(rt.get("recoveries_max") or 6))
            r_cur = int(rt.get("recoveries_current") if rt.get("recoveries_current") is not None else r_max)
            s_pct = round((s_cur / s_max) * 100.0, 1)
            r_pct = round((r_cur / r_max) * 100.0, 1)
            roster.append(
                {
                    "id": rt["id"],
                    "role": "RETAINER",
                    "name": rt["name"],
                    "ancestry_or_type": rt.get("retainer_type") or "Retainer",
                    "hero_class": "Retainer",
                    "level": int(rt.get("level") or 1),
                    "stamina_current": s_cur,
                    "stamina_max": s_max,
                    "stamina_pct": s_pct,
                    "recoveries_current": r_cur,
                    "recoveries_max": r_max,
                    "recoveries_pct": r_pct,
                    "victories": 0,
                    "readiness": _readiness(s_pct, r_pct),
                }
            )

    if readiness_filter and readiness_filter.upper() != "ALL":
        target = readiness_filter.upper()
        roster = [m for m in roster if m["readiness"] == target]

    avg_stam = round(sum(m["stamina_pct"] for m in roster) / len(roster), 1) if roster else 0.0
    avg_rec = round(sum(m["recoveries_pct"] for m in roster) / len(roster), 1) if roster else 0.0
    total_vic = sum(m["victories"] for m in roster)
    crit_n = sum(1 for m in roster if m["readiness"] == "CRITICAL")

    return {
        "party": parties[0] if parties else {"id": "default", "name": "Party", "description": ""},
        "member_count": len(roster),
        "hero_count": sum(1 for m in roster if m["role"] == "HERO"),
        "retainer_count": sum(1 for m in roster if m["role"] == "RETAINER"),
        "avg_stamina_pct": avg_stam,
        "avg_recoveries_pct": avg_rec,
        "total_victories": total_vic,
        "critical_count": crit_n,
        "respite_recommended": crit_n > 0 or avg_rec < 50.0,
        "members": roster,
    }


def render_roster_csv(data: dict[str, Any]) -> str:
    buf = io.StringIO()
    fieldnames = [
        "id",
        "role",
        "name",
        "ancestry_or_type",
        "hero_class",
        "level",
        "stamina_current",
        "stamina_max",
        "stamina_pct",
        "recoveries_current",
        "recoveries_max",
        "recoveries_pct",
        "victories",
        "readiness",
    ]
    w = csv.DictWriter(buf, fieldnames=fieldnames)
    w.writeheader()
    for row in data["members"]:
        w.writerow(row)
    return buf.getvalue()


app = FastAPI(title="Forge Steel Party Readiness & Encounter Telemetry Studio", version="0.1.0")


@app.get("/party-roster", response_class=HTMLResponse)
def party_roster_page() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "roster.html").read_text(encoding="utf-8"))


@app.get("/api/party-roster")
def api_party_roster(
    include_retainers: bool = Query(default=True),
    readiness: str | None = Query(default=None),
) -> dict[str, Any]:
    return query_party_roster(include_retainers=include_retainers, readiness_filter=readiness)


@app.get("/api/party-roster/export.csv", response_class=PlainTextResponse)
def api_party_roster_csv(
    include_retainers: bool = Query(default=True),
    readiness: str | None = Query(default=None),
) -> PlainTextResponse:
    data = query_party_roster(include_retainers=include_retainers, readiness_filter=readiness)
    return PlainTextResponse(
        content=render_roster_csv(data),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="forgesteel_party_roster.csv"'},
    )
