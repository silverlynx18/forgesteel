"""Tests for Unfiltered System Character Pool and Symbiotic Google Calendar + Discord Scheduler."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from database import DEFAULT_DB_PATH
from server import app


def test_unfiltered_character_pool_and_pdf_upload():
    client = TestClient(app)
    assert client.post("/api/auth/dev-login", json={"discord_id": "pool-test-user", "username": "pool_u", "display_name": "Pool User"}).status_code == 200

    # List unfiltered Draw Steel character pool
    res = client.get("/api/characters", params={"system_id": "draw-steel"})
    assert res.status_code == 200
    names = [c["name"] for c in res.json()]
    assert "Bedivere the Iron Hand" in names
    assert "Brazel the Bashful" in names

    # Upload a mock PDF character sheet straight into the unfiltered pool
    up = client.post(
        "/api/systems/draw-steel/upload-sheet",
        params={"player_name": "Tester"},
        files={"file": ("TempTestHero.pdf", b"%PDF-1.4 mock sheet bytes", "application/pdf")},
    )
    assert up.status_code == 201
    ch = up.json()
    assert ch["name"] == "TempTestHero"
    assert ch["summary_json"]["format"] == "PDF Character Sheet"

    # Cleanup
    conn = sqlite3.connect(str(DEFAULT_DB_PATH))
    conn.execute("DELETE FROM characters WHERE id = ?", (ch["id"],))
    conn.execute("DELETE FROM users WHERE discord_id = 'pool-test-user'")
    conn.commit()
    conn.close()


def test_scheduling_poll_ics_and_discord_vote_flow():
    gm = TestClient(app)
    p1 = TestClient(app)
    assert gm.post("/api/auth/dev-login", json={"discord_id": "sched-gm", "username": "sgm", "display_name": "Finn"}).status_code == 200
    assert p1.post("/api/auth/dev-login", json={"discord_id": "sched-p1", "username": "sp1", "display_name": "Will"}).status_code == 200

    c = gm.post("/api/campaigns", json={"name": "Temp Sched Test", "system_id": "draw-steel"}).json()
    cid = c["id"]
    assert p1.post(f"/api/campaigns/join/{c['invite_code']}").status_code == 200

    slots = ["2026-12-18T18:00", "2026-12-19T18:00", "2026-12-20T18:00"]
    poll = gm.post(f"/api/campaigns/{cid}/polls", json={"title": "Session 12", "duration_minutes": 180, "min_players": 2, "slots_json": slots}).json()
    pid = poll["poll"]["id"]

    # GM marks 18th & 19th free
    hm1 = gm.put(f"/api/campaigns/{cid}/polls/{pid}/availability", json={"available_slots": ["2026-12-18T18:00", "2026-12-19T18:00"]}).json()
    assert hm1["top_slots"][0]["gm_available"] is True

    # Player imports Google Calendar .ics where Dec 18 18:00-20:00 is BUSY
    sample_ics = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\n"
        "DTSTART:20261218T180000\r\n"
        "DTEND:20261218T200000\r\n"
        "SUMMARY:Dinner\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    hm2 = p1.post(f"/api/campaigns/{cid}/polls/{pid}/import-ics", json={"ics_text": sample_ics}).json()
    assert hm2["ics_import"]["busy_slots_skipped"] == 1
    assert hm2["ics_import"]["free_slots_filled"] == 2
    # Dec 19 has BOTH GM + Player -> ranked #1
    assert hm2["top_slots"][0]["slot"] == "2026-12-19T18:00"
    assert hm2["top_slots"][0]["count"] == 2

    # Post top times to Discord vote
    dv = gm.post(f"/api/campaigns/{cid}/polls/{pid}/post-discord-vote", json={}).json()
    assert dv["poll"]["status"] == "voting"
    assert "2026-12-19T18:00" in dv["discord_preview"]

    # Cast vote & confirm winning slot
    assert p1.post(f"/api/campaigns/{cid}/polls/{pid}/vote", json={"slot": "2026-12-19T18:00"}).status_code == 200
    conf = gm.post(f"/api/campaigns/{cid}/polls/{pid}/confirm", json={"slot": "2026-12-19T18:00"}).json()
    assert conf["poll"]["status"] == "confirmed"
    assert "calendar.google.com/calendar/render" in conf["google_calendar_url"]

    # Verify RFC 5545 .ics campaign feed contains the confirmed session
    ics_resp = gm.get(f"/api/campaigns/{cid}/calendar.ics")
    assert ics_resp.status_code == 200
    assert "BEGIN:VEVENT" in ics_resp.text
    assert "DTSTART:20261219T180000" in ics_resp.text

    # Cleanup
    conn = sqlite3.connect(str(DEFAULT_DB_PATH))
    conn.execute("DELETE FROM campaigns WHERE id = ?", (cid,))
    conn.execute("DELETE FROM users WHERE discord_id IN ('sched-gm', 'sched-p1')")
    conn.commit()
    conn.close()
