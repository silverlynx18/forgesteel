"""Tests for the 3 newly added native systems (SW D6, Dolmenwood, Avatar Legends) and Full Campaign Lifecycle."""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from server import app
from systems.sw_d6 import roll_sw_d6
from systems.dolmenwood import compute_encumbrance, roll_dolmenwood
from systems.avatar_legends import roll_avatar_legends


def test_sw_d6_engine_wild_die_and_force_point():
    rng = random.Random(42)
    res = roll_sw_d6("4D+1", difficulty=15, multiple_actions=2, force_point=True, character_point=True, rng=rng)
    assert res["system"] == "sw-d6"
    assert res["effective_dice"] == 6  # (4 - 1 MAP) * 2 Force Point
    assert res["pips"] == 2
    assert res["force_point"] is True
    assert len(res["cp_rolls"]) >= 1


def test_dolmenwood_encumbrance_and_rolls():
    assert compute_encumbrance(400)["speed_ft"] == 40
    assert compute_encumbrance(560)["speed_ft"] == 30
    assert compute_encumbrance(801)["speed_ft"] == 20
    assert compute_encumbrance(1250)["speed_ft"] == 10
    r1 = roll_dolmenwood(mode="skill_d6", target=2, rng=random.Random(1))
    assert r1["mode"] == "skill_d6"
    r2 = roll_dolmenwood(mode="morale_2d6", target=7, rng=random.Random(2))
    assert r2["mode"] == "morale_2d6"


def test_avatar_legends_pbta_tiers():
    res = roll_avatar_legends(stat_name="Passion", stat_value=2, forward=1, rng=random.Random(7))
    assert res["system"] == "avatar-legends"
    assert res["tier"] in ("Strong Hit (10+)", "Weak Hit (7–9)", "Miss (6-)")


def test_full_campaign_lifecycle_and_gm_isolation():
    gm_client = TestClient(app)
    player_client = TestClient(app)

    assert gm_client.post("/api/auth/dev-login", json={"discord_id": "test-gm-lc", "username": "gm_lc", "display_name": "GM LC"}).status_code == 200
    assert player_client.post("/api/auth/dev-login", json={"discord_id": "test-pl-lc", "username": "pl_lc", "display_name": "Player LC"}).status_code == 200

    # Create a Star Wars D6 campaign as GM
    c_resp = gm_client.post("/api/campaigns", json={"name": "Test Rengali Lifecycle", "system_id": "sw-d6", "description": "Lifecycle test"})
    assert c_resp.status_code == 201
    camp = c_resp.json()
    cid = camp["id"]

    # Join as player
    assert player_client.post(f"/api/campaigns/join/{camp['invite_code']}").status_code == 200

    # Session 0 Charter
    ch = gm_client.patch(f"/api/campaigns/{cid}/charter", json={"pitch": "Escape Rengali", "house_rules": "Wild Die rules"}).json()
    assert ch["charter"]["pitch"] == "Escape Rengali"

    # Add character + Live Encounter + Add Party + GM-Hidden Monster + Next Turn
    assert gm_client.post(f"/api/campaigns/{cid}/characters", json={"name": "Cadet Vex", "summary_json": {"hp_max": 18}}).status_code == 201
    enc = gm_client.post(f"/api/campaigns/{cid}/encounters", json={"name": "Hangar Bay 4"}).json()
    eid = enc["id"]
    enc_party = gm_client.post(f"/api/campaigns/{cid}/encounters/{eid}/add-party").json()
    assert len(enc_party["combatants"]) == 1

    # Add visible stormtrooper + GM-hidden ISB sniper
    assert gm_client.post(f"/api/campaigns/{cid}/encounters/{eid}/combatants", json={"name": "Stormtrooper", "kind": "monster", "hp_current": 12, "hp_max": 12, "initiative": 10}).status_code == 201
    assert gm_client.post(f"/api/campaigns/{cid}/encounters/{eid}/combatants", json={"name": "ISB Sniper", "kind": "monster", "hp_current": 15, "hp_max": 15, "initiative": 14, "gm_hidden": True}).status_code == 201

    # Player sees 2 combatants (hidden sniper stripped); GM sees 3
    gm_encs = gm_client.get(f"/api/campaigns/{cid}/encounters").json()
    pl_encs = player_client.get(f"/api/campaigns/{cid}/encounters").json()
    assert len(gm_encs[0]["combatants"]) == 3
    assert len(pl_encs[0]["combatants"]) == 2

    # Advance turn
    t1 = gm_client.post(f"/api/campaigns/{cid}/encounters/{eid}/next-turn").json()
    assert t1["turn_index"] == 1

    # Progress Clocks with GM isolation
    clk_pub = gm_client.post(f"/api/campaigns/{cid}/clocks", json={"title": "Imperial Heat", "segments_total": 8}).json()
    assert gm_client.post(f"/api/campaigns/{cid}/clocks", json={"title": "Secret ISB Trap", "segments_total": 4, "gm_only": True}).status_code == 201
    assert len(gm_client.get(f"/api/campaigns/{cid}/clocks").json()) == 2
    assert len(player_client.get(f"/api/campaigns/{cid}/clocks").json()) == 1
    ticked = gm_client.patch(f"/api/campaigns/{cid}/clocks/{clk_pub['id']}", json={"segments_filled": 3}).json()
    assert ticked["segments_filled"] == 3

    # Ledger + Dolmenwood coin encumbrance summary
    assert gm_client.post(f"/api/campaigns/{cid}/ledger", json={"title": "Blast Vest", "holder": "Cadet Vex", "weight_coins": 450, "quantity": 1}).status_code == 201
    ldg = gm_client.get(f"/api/campaigns/{cid}/ledger").json()
    assert ldg["encumbrance_by_holder"]["Cadet Vex"]["speed_ft"] == 30

    # Session Recaps with GM-only prep notes stripped for players
    assert gm_client.post(f"/api/campaigns/{cid}/recaps", json={"session_number": 1, "title": "The Breakout", "summary_md": "Escaped in a shuttle.", "gm_notes_md": "Kornov survived."}).status_code == 201
    assert gm_client.get(f"/api/campaigns/{cid}/recaps").json()[0]["gm_notes_md"] == "Kornov survived."
    assert player_client.get(f"/api/campaigns/{cid}/recaps").json()[0]["gm_notes_md"] == ""

    # Hidden GM Roll isolation
    assert player_client.post(f"/api/campaigns/{cid}/roll", json={"label": "Cheat", "gm_only": True, "params": {"code": "3D"}}).status_code == 403
    assert gm_client.post(f"/api/campaigns/{cid}/roll", json={"label": "ISB Perception", "gm_only": True, "params": {"code": "4D"}}).status_code == 201
    assert gm_client.post(f"/api/campaigns/{cid}/roll", json={"label": "Blaster", "gm_only": False, "params": {"code": "4D+1"}}).status_code == 201
    assert len(gm_client.get(f"/api/campaigns/{cid}/rolls").json()) == 2
    assert len(player_client.get(f"/api/campaigns/{cid}/rolls").json()) == 1

    # Cleanup test campaign
    gm_client.delete(f"/api/campaigns/{cid}")
