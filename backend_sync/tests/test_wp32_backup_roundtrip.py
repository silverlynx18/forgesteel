"""WP-32 lossless backup/restore round-trip tests.

Proves that ``backend_sync/backup_verify.py`` exports every supported table and
JSON field without loss and restores it identically across all seven native
TTRPG systems, both legacy Draw Steel hero data and the full campaign
lifecycle (characters, lore, rolls, encounters, clocks, ledger, recaps, polls).
"""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

import backup_verify
from database import Base, create_db_engine
from hub_models import (
    SYSTEM_IDS,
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
    new_id,
)
from models import Hero, HeroRetainerAssignment, Party, PartyResource, Retainer

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_SYSTEMS = {
    "draw-steel",
    "sw-ffg",
    "sw-d6",
    "dnd-5e",
    "shadowdark",
    "dolmenwood",
    "avatar-legends",
}
BASE_TIME = datetime(2026, 12, 14, 18, 32, 5, 123456)


def _make_db(tmp_path: Path, name: str = "source.db") -> Path:
    db_path = tmp_path / name
    engine = create_db_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=engine)
    engine.dispose()
    return db_path


def _open_session(db_path: Path) -> Session:
    engine = create_db_engine(f"sqlite:///{db_path}")
    return Session(engine)


def _seed_campaign(db: Session, system_id: str, idx: int = 0) -> str:
    """Populate one campaign with every related table and rich JSON values."""
    ts = BASE_TIME + timedelta(seconds=idx)

    gid = f"discord-gm-{system_id}-{idx}"
    pid = f"discord-player-{system_id}-{idx}"
    db.add(HubUser(discord_id=gid, username=f"gm_{system_id}", display_name="GM Ünïcødé", avatar_url="https://example.test/a.png", created_at=ts, last_login_at=ts))
    db.add(HubUser(discord_id=pid, username=f"pl_{system_id}", display_name="Player 星", avatar_url=None, created_at=ts, last_login_at=ts))
    db.flush()

    party_id = f"party-{system_id}-{idx}"
    db.add(Party(id=party_id, name=f"Legacy Party {system_id} ✓", description="Legacy desc — 日本語", user_id=gid, created_at=ts, updated_at=ts, is_deleted=False, version=3))
    db.add(PartyResource(party_id=party_id, stamina=11, stamina_max=40, gold=1234, supplies=7, created_at=ts, updated_at=ts, version=5))
    db.flush()

    hero_id = f"hero-{system_id}-{idx}"
    retainer_id = f"retainer-{system_id}-{idx}"
    db.add(Hero(
        id=hero_id, party_id=party_id, name="Brazel the Bashful",
        ancestry="Dwarf", hero_class="Fury", level=4,
        stats={"might": 3, "agility": 0, "reason": -1, "intuition": 1, "presence": 2},
        stamina_max=42, stamina_current=37, stamina_temp=5,
        recoveries_max=8, recoveries_current=6, speed=5, stability=2, victories=9,
        user_id=gid, created_at=ts, updated_at=ts, is_deleted=False, version=2,
    ))
    db.add(Retainer(
        id=retainer_id, party_id=party_id, name="Barris the Shield",
        retainer_type="Soldier", level=2,
        stats={"might": 2, "agility": 0, "reason": 0, "intuition": 1, "presence": 0},
        stamina_max=18, stamina_current=14, stamina_temp=2,
        recoveries_max=4, recoveries_current=3,
        abilities=[{"id": "a1", "name": "Shield Slam", "type": "action", "roll_bonus": 2,
                    "tier_1": "3 damage", "tier_2": "6 damage", "tier_3": "9 damage + prone",
                    "description": "Bash with shield.", "unicode": "Æthelflæd 日本語"}],
        user_id=pid, created_at=ts, updated_at=ts, is_deleted=False, version=1,
    ))
    db.flush()
    assign_id = f"assign-{system_id}-{idx}"
    db.add(HeroRetainerAssignment(
        id=assign_id, hero_id=hero_id, retainer_id=retainer_id,
        session_id="session-01", role_description="Vanguard", active=True,
        assigned_at=ts, created_at=ts, updated_at=ts, is_deleted=False, version=1,
    ))

    cid = f"camp-{system_id}-{idx}-{uuid.uuid4().hex[:8]}"
    db.add(Campaign(
        id=cid, name=f"WP32 {system_id} ✓", system_id=system_id,
        description="Unicode desc — 星 Ünïcødé", banner_url=None, discord_webhook_url=None,
        invite_code=uuid.uuid4().hex[:8].upper(),
        state_json={
            "hero_tokens": 3, "victories": 7, "legacy_party_id": party_id,
            "charter": {"pitch": "Escape Rengali", "house_rules": "Wild Die", "starting_level": 2},
            "flags": {"gm_hidden": True, "noted": False, "missing": None},
            "nested": [{"k": 1}, {"k": 2.5}, {"k": "three"}, {"k": "日本語"}],
        },
        created_by=gid, created_at=ts, updated_at=ts, is_deleted=False,
    ))
    db.flush()
    db.add(CampaignMember(id=new_id("mem-"), campaign_id=cid, discord_id=gid, role="gm", joined_at=ts))
    db.add(CampaignMember(id=new_id("mem-"), campaign_id=cid, discord_id=pid, role="player", joined_at=ts))

    char_id = f"char-{system_id}-{idx}"
    sheet = {
        "system_id": system_id, "level": 3,
        "stats": {"might": -1, "agility": 2, "reason": 0},
        "abilities": [{"name": "Shield Slam", "tier_1": "3", "tier_2": "6", "tier_3": "9"}],
        "counters": {"wounds": 4, "strain": 0},
        "unicode": "Ünïcødé — 星",
        "booleans": {"alive": True, "dead": False},
        "nulls": None,
        "floats": [1.5, -0.25, 0.0],
    }
    summary = {
        "display_name": "Æthelflæd 日本語", "tags": ["front-line", "gm-approved"],
        "flags": {"inspiration": True, "cursed": False, "notes": None},
    }
    db.add(CampaignCharacter(
        id=char_id, campaign_id=cid, system_id=system_id, name=f"Hero of {system_id}",
        player_discord_id=pid, player_name="Owen", portrait_url=None, mini_model_path="/mnt/x.glb",
        summary_json=summary, sheet_json=sheet, updated_by=pid,
        created_at=ts, updated_at=ts, is_deleted=False,
    ))

    lore_id = new_id("lore-")
    db.add(CampaignLore(
        id=lore_id, campaign_id=cid, category="npc", title="Ser Tarvaxilor",
        markdown_body="# Line\n\nUnicode 星 — `code`", gm_only=True,
        tags_json=["npc", "ally", "gm-only"], updated_by=gid,
        created_at=ts, updated_at=ts, is_deleted=False,
    ))

    roll_id = new_id("roll-")
    db.add(RollLog(
        id=roll_id, campaign_id=cid, character_id=char_id, discord_id=pid,
        username="Player 星", system_id=system_id, label="Power Roll ✓",
        expression="2d10+3", gm_only=False,
        result_json={"dice": [7, 9], "total": 19, "critical": True, "tier": 3, "notes": None},
        created_at=ts,
    ))

    enc_id = new_id("enc-")
    db.add(Encounter(
        id=enc_id, campaign_id=cid, name="Hangar Bay 4", status="active",
        round_number=2, turn_index=1, notes="Unicode ✓", gm_only=False,
        created_at=ts, updated_at=ts,
    ))
    db.flush()
    db.add(Combatant(
        id=new_id("cbt-"), encounter_id=enc_id, campaign_id=cid, name="Stormtrooper",
        kind="monster", character_id=None, compendium_id="comp-1", initiative=12,
        hp_current=8, hp_max=12, ac_or_defense="13", conditions_json=["prone", "slowed"],
        notes="Visible", gm_hidden=False, sort_order=1,
    ))
    db.add(Combatant(
        id=new_id("cbt-"), encounter_id=enc_id, campaign_id=cid, name="ISB Sniper",
        kind="monster", character_id=char_id, compendium_id=None, initiative=16,
        hp_current=15, hp_max=15, ac_or_defense="", conditions_json=[],
        notes="Hidden 星", gm_hidden=True, sort_order=2,
    ))

    db.add(CampaignClock(
        id=new_id("clk-"), campaign_id=cid, title="Imperial Heat", kind="front",
        segments_filled=2, segments_total=6, status="active", gm_only=True,
        notes="Escalating", updated_by=gid, created_at=ts, updated_at=ts,
    ))
    db.add(LedgerEntry(
        id=new_id("ldg-"), campaign_id=cid, kind="loot", title="Silver Longsword",
        quantity=1, weight_coins=40, holder="Party Pool", notes="Forging 星",
        gm_only=False, updated_by=pid, created_at=ts,
    ))
    db.add(SessionRecap(
        id=new_id("rec-"), campaign_id=cid, session_number=5, title="Session 5 ✓",
        played_at="2026-12-10", summary_md="We escaped.", gm_notes_md="Secret prep",
        highlights="Natural 20!", updated_by=gid, created_at=ts, updated_at=ts,
    ))

    poll_id = new_id("poll-")
    db.add(SchedulePoll(
        id=poll_id, campaign_id=cid, title="Next Session", timezone_name="America/New_York",
        duration_minutes=180, min_players=3,
        slots_json=["2026-12-20T19:00", "2026-12-21T19:00"],
        vote_options_json=[{"slot": "2026-12-20T19:00", "votes": 2}],
        status="collecting", confirmed_slot=None, discord_channel_id=None,
        discord_message_id=None, notes="Poll notes", created_by=gid, created_at=ts, updated_at=ts,
    ))
    db.flush()
    db.add(ScheduleAvailability(
        id=new_id("avl-"), poll_id=poll_id, discord_id=pid, display_name="Player 星",
        available_slots_json=["2026-12-20T19:00"], updated_at=ts,
    ))
    db.add(ScheduleVote(
        id=new_id("vot-"), poll_id=poll_id, discord_id=pid, display_name="Player 星",
        slot="2026-12-20T19:00", created_at=ts,
    ))

    db.commit()
    return cid


def _fresh_query_row(db_path: Path, model, pk):
    db = _open_session(db_path)
    try:
        return db.query(model).filter(model.id == pk).one()
    finally:
        db.close()


def test_wp32_backup_cli_all_seven_systems_supported():
    assert set(backup_verify.MODEL_BY_TABLE) >= {
        "users", "campaigns", "campaign_members", "characters", "campaign_lore",
        "roll_log", "encounters", "combatants", "campaign_clocks", "ledger_entries",
        "session_recaps", "schedule_polls", "schedule_availability", "schedule_votes",
        "parties", "party_resources", "heroes", "retainers", "hero_retainer_assignments",
    }
    assert set(SYSTEM_IDS) == EXPECTED_SYSTEMS


@pytest.mark.parametrize("system_id", sorted(EXPECTED_SYSTEMS))
def test_wp32_campaign_lossless_roundtrip_per_system(tmp_path, system_id):
    src_db = _make_db(tmp_path, f"src-{system_id}.db")
    db = _open_session(src_db)
    try:
        cid = _seed_campaign(db, system_id)
    finally:
        db.commit()
        db.close()

    backup_path = tmp_path / f"backup-{system_id}.json"
    original = backup_verify.export_database(src_db, campaign_id=cid)
    backup_verify._write_json(backup_path, original)

    restored_db = tmp_path / f"restored-{system_id}.db"
    backup_verify.import_database(restored_db, backup_path)

    reexported = backup_verify.export_database(restored_db, campaign_id=cid)
    assert backup_verify.canonical_tables(original) == backup_verify.canonical_tables(reexported)
    assert backup_verify.diff_tables(original, reexported) == []

    # Every expected table has rows in this seeded campaign.
    for table in (
        "users", "parties", "party_resources", "heroes", "retainers",
        "hero_retainer_assignments", "campaigns", "campaign_members", "characters",
        "campaign_lore", "roll_log", "encounters", "combatants", "campaign_clocks",
        "ledger_entries", "session_recaps", "schedule_polls", "schedule_availability",
        "schedule_votes",
    ):
        assert original["counts"][table] > 0, f"{system_id}: no rows exported for {table}"

    # Direct DB read-back proves nested JSON, unicode, booleans, nulls and timestamps
    # survive identically (zero field loss).
    src_db_sess = _open_session(src_db)
    try:
        src_char = src_db_sess.query(CampaignCharacter).filter(CampaignCharacter.campaign_id == cid).one()
        src_camp = src_db_sess.query(Campaign).filter(Campaign.id == cid).one()
        src_ts = src_char.created_at
        src_sheet, src_summary, src_state = src_char.sheet_json, src_char.summary_json, src_camp.state_json
    finally:
        src_db_sess.close()

    restored_sess = _open_session(restored_db)
    try:
        dst_char = restored_sess.query(CampaignCharacter).filter(CampaignCharacter.campaign_id == cid).one()
        dst_camp = restored_sess.query(Campaign).filter(Campaign.id == cid).one()
        assert dst_char.sheet_json == src_sheet
        assert dst_char.summary_json == src_summary
        assert dst_camp.state_json == src_state
        assert dst_char.created_at == src_ts
        assert dst_char.system_id == system_id
        assert dst_camp.system_id == system_id
        assert dst_char.is_deleted is False
        assert dst_camp.is_deleted is False
        # Exact JSON type preservation (bool/null/float/list/dict/unicode).
        assert dst_char.sheet_json["booleans"] == {"alive": True, "dead": False}
        assert dst_char.sheet_json["nulls"] is None
        assert dst_char.sheet_json["floats"] == [1.5, -0.25, 0.0]
        assert dst_char.sheet_json["unicode"] == "Ünïcødé — 星"

        # Legacy linked rows restored too.
        hero = restored_sess.query(Hero).filter(Hero.party_id == src_state["legacy_party_id"]).one()
        assert hero.stats == {"might": 3, "agility": 0, "reason": -1, "intuition": 1, "presence": 2}
        retainer = restored_sess.query(Retainer).filter(Retainer.party_id == hero.party_id).one()
        assert retainer.abilities[0]["unicode"] == "Æthelflæd 日本語"
        res = restored_sess.query(PartyResource).filter(PartyResource.party_id == hero.party_id).one()
        assert (res.stamina, res.gold, res.supplies, res.version) == (11, 1234, 7, 5)
    finally:
        restored_sess.close()

    # CLI contract: `verify --in` proves the backup file matches the live DB.
    ok = backup_verify.main(["verify", "--db", str(src_db), "--in", str(backup_path), "--campaign", cid])
    assert ok == 0


def test_wp32_full_database_roundtrip_includes_soft_deleted_and_multiple_campaigns(tmp_path):
    src_db = _make_db(tmp_path, "full-src.db")
    db = _open_session(src_db)
    try:
        c1 = _seed_campaign(db, "draw-steel", idx=1)
        c2 = _seed_campaign(db, "shadowdark", idx=2)
        # Soft-deleted campaign + character must survive too (lossless, not filtered out).
        ts = BASE_TIME + timedelta(seconds=99)
        db.add(Campaign(
            id="camp-soft-deleted", name="Deleted Campaign", system_id="dnd-5e",
            state_json={"note": "tombstone ✓"}, invite_code="DELETED1",
            created_at=ts, updated_at=ts, is_deleted=True,
        ))
        db.add(CampaignCharacter(
            id="char-soft-deleted", campaign_id="camp-soft-deleted", system_id="dnd-5e",
            name="Gone Hero", summary_json={"x": None}, sheet_json={"deleted": True},
            created_at=ts, updated_at=ts, is_deleted=True,
        ))
        db.commit()
    finally:
        db.close()

    backup_path = tmp_path / "full-backup.json"
    payload = backup_verify.export_database(src_db)
    backup_verify._write_json(backup_path, payload)
    assert payload["scope"] == "all"
    assert payload["counts"]["campaigns"] == 3
    assert payload["counts"]["characters"] == 3  # 2 active + 1 soft-deleted

    restored_db = tmp_path / "full-restored.db"
    stats = backup_verify.import_database(restored_db, backup_path)
    assert stats["campaigns"] == 3

    reexported = backup_verify.export_database(restored_db)
    assert backup_verify.canonical_tables(payload) == backup_verify.canonical_tables(reexported)
    assert backup_verify.diff_tables(payload, reexported) == []

    deleted_char = _fresh_query_row(restored_db, CampaignCharacter, "char-soft-deleted")
    assert deleted_char.is_deleted is True
    assert deleted_char.sheet_json == {"deleted": True}
    deleted_camp = _fresh_query_row(restored_db, Campaign, "camp-soft-deleted")
    assert deleted_camp.is_deleted is True
    assert deleted_camp.state_json == {"note": "tombstone ✓"}
    # Campaign-scoped verify still passes on either campaign.
    assert backup_verify.roundtrip_verify(restored_db, campaign_id=c1)["ok"]
    assert backup_verify.roundtrip_verify(restored_db, campaign_id=c2)["ok"]


def test_wp32_campaign_export_isolates_scope_and_conflict_modes(tmp_path):
    src_db = _make_db(tmp_path, "scope-src.db")
    db = _open_session(src_db)
    try:
        c1 = _seed_campaign(db, "sw-ffg", idx=1)
        c2 = _seed_campaign(db, "sw-d6", idx=2)
        db.commit()
    finally:
        db.close()

    payload = backup_verify.export_database(src_db, campaign_id=c1)
    assert payload["scope"] == "campaign"
    assert [row["id"] for row in payload["tables"]["campaigns"]] == [c1]
    assert c2 not in {row["campaign_id"] for row in payload["tables"]["characters"]}
    assert payload["counts"]["campaigns"] == 1

    restored_db = tmp_path / "scope-restored.db"
    backup_verify.import_database(restored_db, payload)

    # Importing same payload again: error by default, skip is idempotent, replace overwrites.
    with pytest.raises(ValueError, match="conflict"):
        backup_verify.import_database(restored_db, payload)
    skipped = backup_verify.import_database(restored_db, payload, on_conflict="skip")
    assert sum(skipped.values()) == 0
    replaced = backup_verify.import_database(restored_db, payload, on_conflict="replace")
    assert replace_stats_total(replaced) == sum(payload["counts"].values())
    assert backup_verify.roundtrip_verify(restored_db, campaign_id=c1)["ok"]


def replace_stats_total(stats):
    return sum(stats.values())


def test_wp32_cli_export_import_verify_and_tamper_detection(tmp_path):
    src_db = _make_db(tmp_path, "cli-src.db")
    db = _open_session(src_db)
    try:
        cid = _seed_campaign(db, "avatar-legends", idx=7)
        db.commit()
    finally:
        db.close()

    backup_path = tmp_path / "cli-backup.json"
    restored_db = tmp_path / "cli-restored.db"
    script = REPO_ROOT / "backend_sync" / "backup_verify.py"
    py = sys.executable

    def run(*args):
        return subprocess.run([py, str(script), *args], capture_output=True, text=True, cwd=str(REPO_ROOT))

    r_export = run("--db", str(src_db), "export", "--campaign", cid, "--out", str(backup_path))
    assert r_export.returncode == 0, r_export.stderr
    assert backup_path.exists()
    assert "exported scope=campaign" in r_export.stdout

    r_import = run("--db", str(restored_db), "import", "--in", str(backup_path))
    assert r_import.returncode == 0, r_import.stderr
    assert "imported into" in r_import.stdout

    r_verify_in = run("--db", str(src_db), "verify", "--in", str(backup_path), "--campaign", cid)
    assert r_verify_in.returncode == 0, r_verify_in.stdout + r_verify_in.stderr
    assert r_verify_in.stdout.startswith("PASS:")

    r_verify_rt = run("--db", str(restored_db), "verify", "--campaign", cid)
    assert r_verify_rt.returncode == 0, r_verify_rt.stdout + r_verify_rt.stderr
    assert "PASS: lossless round-trip" in r_verify_rt.stdout

    # Tamper one nested field; verify must detect the loss and exit non-zero.
    data = json.loads(backup_path.read_text(encoding="utf-8"))
    data["tables"]["characters"][0]["sheet_json"]["level"] = 999
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    r_bad = run("--db", str(src_db), "verify", "--in", str(tampered), "--campaign", cid)
    assert r_bad.returncode == 1
    assert r_bad.stdout.startswith("FAIL:")
    assert "characters" in r_bad.stdout

    # Backup subcommand writes both JSON and a consistent SQLite snapshot, and self-verifies.
    out_dir = tmp_path / "backups"
    r_backup = run("--db", str(src_db), "backup", "--out-dir", str(out_dir), "--prefix", "smoke")
    assert r_backup.returncode == 0, r_backup.stdout + r_backup.stderr
    assert (out_dir / "smoke.json").exists()
    assert (out_dir / "smoke.sqlite").exists()
    assert (out_dir / "smoke.sqlite").stat().st_mode & 0o777 == 0o600


def test_wp32_roundtrip_verify_function_reports_failure_on_corrupt_db(tmp_path):
    src_db = _make_db(tmp_path, "corrupt-src.db")
    db = _open_session(src_db)
    try:
        cid = _seed_campaign(db, "dolmenwood", idx=3)
        db.commit()
    finally:
        db.close()

    result = backup_verify.roundtrip_verify(src_db, campaign_id=cid)
    assert result["ok"] is True
    assert result["diffs"] == []

    # JSON file with a removed row must fail diff_tables.
    payload = backup_verify.export_database(src_db, campaign_id=cid)
    assert payload["tables"]["heroes"]
    payload["tables"]["heroes"] = []
    payload["counts"]["heroes"] = 0
    diffs = backup_verify.diff_tables(backup_verify.export_database(src_db, campaign_id=cid), payload)
    assert diffs
    assert any("heroes" in d for d in diffs)
