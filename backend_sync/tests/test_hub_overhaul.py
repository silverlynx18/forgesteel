"""End-to-end verification tests for WP01-WP05 Multi-System TTRPG Hub."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compendium_indexer import DEFAULT_DB
from database import Base, create_db_engine, get_db
from server import app
from systems.draw_steel import roll_draw_steel_power
from systems.dnd_5e import roll_dnd_5e
from systems.shadowdark import default_shadowdark_state, torch_status, update_torch_state
from systems.sw_ffg import (
    cancel_sw_ffg_symbols,
    default_sw_ffg_state,
    flip_destiny_pool,
    parse_oggdude_character_xml,
    roll_sw_ffg_pool,
)
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def hub_client(tmp_path: Path):
    db_file = tmp_path / "test_hub.db"
    eng = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def _override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        eng.dispose()


def test_wp01_live_compendium_four_systems_zero_leakage():
    """Verify live canonical DB has all 4 systems indexed and strictly isolated."""
    assert DEFAULT_DB.exists(), "Canonical data/forgesteel.db must exist"
    conn = sqlite3.connect(str(DEFAULT_DB))
    counts = dict(conn.execute("SELECT system_id, COUNT(*) FROM compendium_entries GROUP BY system_id").fetchall())
    conn.close()
    for sys_id in ("draw-steel", "sw-ffg", "dnd-5e", "shadowdark"):
        assert counts.get(sys_id, 0) > 100, f"Expected >100 entries for {sys_id}, got {counts.get(sys_id)}"

    # Query via live API (no override -> uses canonical DB)
    client = TestClient(app)
    for sys_id, term in [
        ("draw-steel", "Shadow"),
        ("sw-ffg", "Blaster"),
        ("dnd-5e", "Fireball"),
        ("shadowdark", "Torch"),
    ]:
        resp = client.get(f"/api/compendium/search?system_id={sys_id}&q={term}&limit=10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] > 0, f"No compendium hits for {sys_id}:{term}"
        assert all(r["system_id"] == sys_id for r in data["results"]), "Cross-system leakage detected!"


def test_wp02_multi_gm_isolation_and_open_collaborative_editing(hub_client: TestClient):
    # User A logs in and creates an FFG Star Wars campaign (becomes GM)
    r = hub_client.post("/api/auth/dev-login", json={"discord_id": "disc-owen", "username": "owen", "display_name": "Owen"})
    assert r.status_code == 200
    c1 = hub_client.post("/api/campaigns", json={"name": "Outer Rim Smugglers", "system_id": "sw-ffg"}).json()
    assert c1["my_role"] == "gm"

    # Owen creates a character and a GM-only secret lore note
    ch = hub_client.post(f"/api/campaigns/{c1['id']}/characters", json={"name": "Dash Rendar", "summary_json": {"species": "Human"}}).json()
    secret = hub_client.post(f"/api/campaigns/{c1['id']}/lore", json={"category": "npc", "title": "Imperial Mole", "markdown_body": "Top secret", "gm_only": True})
    assert secret.status_code == 201
    pub = hub_client.post(f"/api/campaigns/{c1['id']}/lore", json={"category": "location", "title": "Nar Shaddaa", "markdown_body": "Smuggler moon", "gm_only": False})
    assert pub.status_code == 201

    # User B (friend) logs in with a separate client session
    friend = TestClient(app)
    assert friend.post("/api/auth/dev-login", json={"discord_id": "disc-will", "username": "will", "display_name": "Will"}).status_code == 200
    assert friend.post(f"/api/campaigns/join/{c1['invite_code']}").status_code == 200

    # Open collaborative editing: Will CAN edit Owen's character sheet (no lockouts!)
    edit = friend.put(f"/api/campaigns/{c1['id']}/characters/{ch['id']}", json={"name": "Dash Rendar (Injured)"})
    assert edit.status_code == 200
    assert edit.json()["updated_by"] == "disc-will"

    # Strict per-campaign GM-only lore isolation: Will sees public lore, NEVER GM-only lore
    will_lore = friend.get(f"/api/campaigns/{c1['id']}/lore").json()
    assert [x["title"] for x in will_lore] == ["Nar Shaddaa"]

    # Will cannot create GM-only lore in Owen's campaign
    deny = friend.post(f"/api/campaigns/{c1['id']}/lore", json={"category": "npc", "title": "Sneaky", "gm_only": True})
    assert deny.status_code == 403

    # Will creates his OWN Shadowdark campaign where HE is GM
    c2 = friend.post("/api/campaigns", json={"name": "Cursed Crypt", "system_id": "shadowdark"}).json()
    assert c2["my_role"] == "gm"
    assert friend.post(f"/api/campaigns/{c2['id']}/lore", json={"category": "quest", "title": "Lich Phylactery", "gm_only": True}).status_code == 201
    # Owen is NOT GM of Cursed Crypt so Owen cannot see Will's GM-only lore
    assert hub_client.get(f"/api/campaigns/{c2['id']}/lore").json() == []


def test_wp04_sw_ffg_dice_cancellation_destiny_and_oggdude():
    # Exact symbol cancellation
    net = cancel_sw_ffg_symbols({"s": 3, "f": 2, "a": 1, "t": 3, "tr": 1, "de": 1, "ls": 2, "ds": 1})
    assert net["succeeded"] is True
    assert net["net_success"] == 1
    assert net["net_failure"] == 0
    assert net["net_advantage"] == 0
    assert net["net_threat"] == 2
    assert net["triumph"] == 1
    assert net["despair"] == 1

    # Deterministic pool roll
    rolled = roll_sw_ffg_pool({"ability": 2, "proficiency": 1, "difficulty": 2, "force": 1}, rng=random.Random(42))
    assert rolled["system"] == "sw-ffg"
    assert len(rolled["rolled_dice"]) == 6

    # Atomic Destiny Pool flips
    st = default_sw_ffg_state()
    st = flip_destiny_pool(st, "light_to_dark")
    assert st["destiny_pool"] == {"light": 1, "dark": 2}
    st = flip_destiny_pool(st, "light_to_dark")
    assert st["destiny_pool"] == {"light": 0, "dark": 3}
    with pytest.raises(ValueError):
        flip_destiny_pool(st, "light_to_dark")

    # OggDude XML importer
    sample_xml = """<Character><Description><CharName>Kaelen Vos</CharName></Description>
    <Species><SpeciesKey>HUMAN</SpeciesKey></Species><Career><CareerKey>SMUGGLER</CareerKey></Career>
    <Characteristics><CharCharacteristic><Name>Agility</Name><Rank><Species>2</Species><Purchased>1</Purchased></Rank></CharCharacteristic></Characteristics>
    </Character>"""
    parsed = parse_oggdude_character_xml(sample_xml)
    assert parsed["name"] == "Kaelen Vos"
    assert parsed["sheet_json"]["characteristics"]["Agility"] == 3


def test_wp03_and_wp05_draw_steel_5e_shadowdark_and_spa_served(hub_client: TestClient):
    ds = roll_draw_steel_power(modifier=2, edges=2, banes=0, rng=random.Random(7))
    assert ds["system"] == "draw-steel"
    assert ds["tier"] in (1, 2, 3)

    r5e = roll_dnd_5e("1d20+5", mode="advantage", rng=random.Random(7))
    assert r5e["kept"] == max(r5e["rolls"])
    assert r5e["total"] == r5e["kept"] + 5

    st = default_shadowdark_state()
    st = update_torch_state(st, "light", holder="Dwarf", now=1000.0)
    live = torch_status(st, now=1600.0)  # 10 minutes elapsed
    assert live["lit"] is True
    assert live["remaining_seconds"] == 3000
    assert live["formatted"] == "50:00"

    # Verify both Multi-System Hub UI (/) and built Forge Steel React SPA (/forgesteel/) serve HTTP 200
    assert hub_client.get("/").status_code == 200
    spa = hub_client.get("/forgesteel/")
    assert spa.status_code == 200
    assert "Forge Steel" in spa.text or "root" in spa.text


def test_audit_import_and_obsidian_lore_sync(hub_client: TestClient, tmp_path: Path, monkeypatch):
    import hub_router
    monkeypatch.setattr(hub_router, "OBSIDIAN_CAMPAIGNS_DIR", tmp_path / "obsidian_campaigns")

    assert hub_client.post("/api/auth/dev-login", json={"discord_id": "disc-owen", "username": "owen", "display_name": "Owen"}).status_code == 200
    c = hub_client.post("/api/campaigns", json={"name": "Audit Test Campaign", "system_id": "draw-steel"}).json()

    # Test .ds-hero import
    ds_hero = {"name": "Imported Rachet", "ancestry": {"name": "Wode Elf"}, "class": {"name": "Shadow", "level": 2}}
    imp = hub_client.post(f"/api/campaigns/{c['id']}/characters/import", json={"format": "ds-hero", "content": ds_hero, "player_name": "Owen"})
    assert imp.status_code == 201
    assert imp.json()["name"] == "Imported Rachet"
    assert imp.json()["summary_json"]["class"] == "Shadow"

    # Test Obsidian lore export
    assert hub_client.post(f"/api/campaigns/{c['id']}/lore", json={"category": "faction", "title": "Black Ash Guild", "markdown_body": "Secret guild notes", "gm_only": True}).status_code == 201
    sync = hub_client.post(f"/api/campaigns/{c['id']}/lore/sync-obsidian")
    assert sync.status_code == 200
    data = sync.json()
    assert data["exported_count"] == 1
    assert Path(data["files"][0]).exists()
