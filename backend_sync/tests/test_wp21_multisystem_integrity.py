"""WP-21 regression suite: multi-system schema, persistence round-trips, and
Cloudflare public-edge Discord middleware edge cases.

Coverage:
1. All seven native TTRPG systems are registered, have isolated campaign state,
   and survive campaign + character persistence round-trips (including nested
   JSON, unicode, lists, booleans, and null values).
2. Legacy Party/Hero/Retainer/Assignment persistence round-trips through the
   API, the composite roster endpoint, the bidirectional sync protocol, and a
   fresh SQLAlchemy session reading SQLite directly.
3. The public-edge Discord gate enforces every edge-detection trigger and
   allowlist, rejects missing/expired/tampered/unknown sessions, and permits
   authenticated guild members.
4. Discord guild-membership verification uses the defined API base and handles
   missing tokens/membership; OAuth callback magic-owner promotion uses the
   real CampaignMember columns.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import auth_discord
import hub_router
from database import Base, create_db_engine, get_db
from hub_models import (
    SYSTEM_IDS,
    Campaign,
    CampaignCharacter,
    CampaignMember,
    HubUser,
)
from models import Hero, HeroRetainerAssignment, Party, Retainer
from server import app


EXPECTED_SYSTEMS = {
    "draw-steel",
    "sw-ffg",
    "sw-d6",
    "dnd-5e",
    "shadowdark",
    "dolmenwood",
    "avatar-legends",
}

# Minimal system-specific state marker expected in each campaign's default state_json.
SYSTEM_STATE_MARKERS = {
    "draw-steel": "victories",
    "sw-ffg": "destiny_pool",
    "sw-d6": "imperial_heat",
    "dnd-5e": "initiative_tracker",
    "shadowdark": "torch",
    "dolmenwood": "forging_days_remaining",
    "avatar-legends": "white_lotus_cover",
}


@pytest.fixture()
def isolated_app(tmp_path: Path):
    """Full-stack TestClient backed by a fresh on-disk SQLite DB.

    Saves/restores any pre-existing dependency override rather than clearing,
    so module-level overrides in sibling test files are not disturbed.
    """
    db_file = tmp_path / "wp21_integrity.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db
    try:
        yield TestClient(app), TestSession, db_file
    finally:
        if previous is not None:
            app.dependency_overrides[get_db] = previous
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def _login(client: TestClient, discord_id: str, username: str = "tester", display_name: str = "Tester"):
    r = client.post(
        "/api/auth/dev-login",
        json={"discord_id": discord_id, "username": username, "display_name": display_name},
    )
    assert r.status_code == 200, r.text
    return r


# =============================================================================
# 1. Native TTRPG system schema & isolation
# =============================================================================


def test_wp21_all_seven_systems_registered_and_isolated():
    assert set(SYSTEM_IDS) == EXPECTED_SYSTEMS
    assert len(SYSTEM_IDS) == len(set(SYSTEM_IDS)) == 7

    # Every system's campaign default state is derived from its own engine helper.
    for sys_id, marker in SYSTEM_STATE_MARKERS.items():
        state = hub_router._default_state_for_system(sys_id)
        assert isinstance(state, dict)
        assert marker in state, f"{sys_id} default state missing marker {marker!r}: {state}"

    # System states must not bleed into one another (e.g. FFG destiny pool only on sw-ffg).
    assert "destiny_pool" not in hub_router._default_state_for_system("draw-steel")
    assert "torch" not in hub_router._default_state_for_system("sw-ffg")
    assert "imperial_heat" not in hub_router._default_state_for_system("avatar-legends")


@pytest.mark.parametrize("system_id", sorted(EXPECTED_SYSTEMS))
def test_wp21_campaign_and_character_roundtrip_per_system(isolated_app, system_id):
    client, TestSession, _ = isolated_app
    _login(client, f"wp21-user-{system_id}", "roundtrip")

    create = client.post(
        "/api/campaigns",
        json={
            "name": f"WP21 {system_id} campaign",
            "system_id": system_id,
            "description": "Integrity round-trip — unicode ✓",
        },
    )
    assert create.status_code == 201, create.text
    camp = create.json()
    cid = camp["id"]
    assert camp["system_id"] == system_id
    assert camp["my_role"] == "gm"
    assert SYSTEM_STATE_MARKERS[system_id] in camp["state_json"]

    # Character payload exercises nested JSON types and unicode.
    summary = {
        "display_name": "Æthelflæd 日本語",
        "tags": ["front-line", "gm-approved"],
        "flags": {"inspiration": True, "cursed": False, "notes": None},
        "nested": [{"k": 1}, {"k": 2.5}, {"k": "three"}],
    }
    sheet = {
        "system_id": system_id,
        "level": 3,
        "stats": {"might": -1, "agility": 2, "reason": 0},
        "abilities": [{"name": "Shield Slam", "tier_1": "3", "tier_2": "6", "tier_3": "9"}],
        "counters": {"wounds": 4, "strain": 0},
        "unicode": "Ünïcødé — 星",
    }
    ch_resp = client.post(
        f"/api/campaigns/{cid}/characters",
        json={
            "name": f"Hero of {system_id}",
            "player_name": "Owen",
            "summary_json": summary,
            "sheet_json": sheet,
        },
    )
    assert ch_resp.status_code == 201, ch_resp.text
    ch = ch_resp.json()
    assert ch["system_id"] == system_id
    assert ch["summary_json"] == summary
    assert ch["sheet_json"] == sheet

    # Read back through a fresh SQLAlchemy session from SQLite.
    db = TestSession()
    try:
        camp_row = db.query(Campaign).filter(Campaign.id == cid).one()
        assert camp_row.system_id == system_id
        assert SYSTEM_STATE_MARKERS[system_id] in camp_row.state_json
        assert camp_row.state_json == hub_router._default_state_for_system(system_id)

        char_row = db.query(CampaignCharacter).filter(CampaignCharacter.id == ch["id"]).one()
        assert char_row.system_id == system_id
        assert char_row.summary_json == summary
        assert char_row.sheet_json == sheet
    finally:
        db.close()

    # API list round-trip preserves the stored JSON exactly.
    listed = client.get(f"/api/campaigns/{cid}/characters")
    assert listed.status_code == 200
    rows = listed.json()
    assert len(rows) == 1
    assert rows[0]["id"] == ch["id"]
    assert rows[0]["summary_json"] == summary
    assert rows[0]["sheet_json"] == sheet

    # Partial update replaces only supplied JSON blobs; unspecified summary stays intact.
    updated_sheet = dict(sheet)
    updated_sheet["level"] = 4
    update = client.put(
        f"/api/campaigns/{cid}/characters/{ch['id']}",
        json={"name": "Renamed Hero", "sheet_json": updated_sheet},
    )
    assert update.status_code == 200, update.text
    upd = update.json()
    assert upd["name"] == "Renamed Hero"
    assert upd["sheet_json"] == updated_sheet
    assert upd["summary_json"] == summary
    assert upd["system_id"] == system_id

    # Campaign response reflects character_count after create.
    fetched = client.get(f"/api/campaigns/{cid}").json()
    assert fetched["character_count"] == 1
    assert fetched["system_id"] == system_id


def test_wp21_unknown_system_rejected_and_cross_campaign_character_isolated(isolated_app):
    client, _, _ = isolated_app
    _login(client, "wp21-validate-user", "validator")

    bad = client.post("/api/campaigns", json={"name": "Bad System", "system_id": "pathfinder-2e"})
    assert bad.status_code == 422

    c1 = client.post("/api/campaigns", json={"name": "Camp A", "system_id": "draw-steel"}).json()
    c2 = client.post("/api/campaigns", json={"name": "Camp B", "system_id": "sw-d6"}).json()
    ch = client.post(
        f"/api/campaigns/{c1['id']}/characters",
        json={"name": "Scoped Hero", "sheet_json": {"ok": True}},
    ).json()

    # Character from campaign A must not appear in campaign B and cannot be updated via B's URL.
    assert client.get(f"/api/campaigns/{c2['id']}/characters").json() == []
    cross = client.put(
        f"/api/campaigns/{c2['id']}/characters/{ch['id']}",
        json={"name": "Hijacked"},
    )
    assert cross.status_code == 404

    missing = client.post(
        "/api/campaigns/camp-does-not-exist/characters",
        json={"name": "Ghost"},
    )
    assert missing.status_code == 404


# =============================================================================
# 2. Legacy hero/party persistence round-trips
# =============================================================================


def test_wp21_legacy_party_hero_retainer_assignment_roundtrip(isolated_app):
    client, TestSession, _ = isolated_app

    party = client.post(
        "/api/parties",
        json={"name": "The Ember Vanguard", "description": "Legacy party ✓", "user_id": "owen"},
    )
    assert party.status_code == 201, party.text
    pid = party.json()["id"]

    hero_payload = {
        "name": "Brazel the Bashful",
        "party_id": pid,
        "ancestry": "Dwarf",
        "hero_class": "Fury",
        "level": 4,
        "stats": {"might": 3, "agility": 0, "reason": -1, "intuition": 1, "presence": 2},
        "stamina_max": 42,
        "stamina_current": 37,
        "stamina_temp": 5,
        "recoveries_max": 8,
        "recoveries_current": 6,
        "speed": 5,
        "stability": 2,
        "victories": 9,
        "user_id": "owen",
    }
    hero_resp = client.post("/api/heroes", json=hero_payload)
    assert hero_resp.status_code == 201, hero_resp.text
    hero = hero_resp.json()
    hid = hero["id"]
    for key, value in hero_payload.items():
        assert hero[key] == value, f"hero create lost field {key}"

    retainer_payload = {
        "name": "Barris the Shield",
        "party_id": pid,
        "retainer_type": "Soldier",
        "level": 2,
        "stats": {"might": 2, "agility": 0, "reason": 0, "intuition": 1, "presence": 0},
        "stamina_max": 18,
        "stamina_current": 14,
        "stamina_temp": 2,
        "recoveries_max": 4,
        "recoveries_current": 3,
        "abilities": [
            {
                "id": "ability-1",
                "name": "Shield Slam",
                "type": "action",
                "distance": "Melee 1",
                "target": "1 creature",
                "characteristic": "might",
                "roll_bonus": 2,
                "tier_1": "3 damage",
                "tier_2": "6 damage",
                "tier_3": "9 damage + prone",
                "description": "Bash with shield.",
            }
        ],
        "user_id": "owen",
    }
    ret_resp = client.post("/api/retainers", json=retainer_payload)
    assert ret_resp.status_code == 201, ret_resp.text
    retainer = ret_resp.json()
    rid = retainer["id"]
    for key, value in retainer_payload.items():
        assert retainer[key] == value, f"retainer create lost field {key}"

    assign_resp = client.post(
        "/api/assignments",
        json={
            "hero_id": hid,
            "retainer_id": rid,
            "session_id": "session-01",
            "role_description": "Vanguard",
        },
    )
    assert assign_resp.status_code == 201, assign_resp.text
    aid = assign_resp.json()["id"]

    # Composite roster endpoint round-trip.
    roster_resp = client.get(f"/api/parties/{pid}/roster")
    assert roster_resp.status_code == 200, roster_resp.text
    roster = roster_resp.json()
    assert roster["party"]["name"] == party.json()["name"]
    assert [h["id"] for h in roster["heroes"]] == [hid]
    assert roster["heroes"][0]["stats"] == hero_payload["stats"]
    assert [r["id"] for r in roster["shared_retainers"]] == [rid]
    assert roster["shared_retainers"][0]["abilities"] == retainer_payload["abilities"]
    assert [a["id"] for a in roster["assignments"]] == [aid]
    assert roster["assignments"][0]["role_description"] == "Vanguard"

    # Fresh session verifies SQLite rows directly (JSON columns decoded).
    db = TestSession()
    try:
        prow = db.query(Party).filter(Party.id == pid).one()
        hrow = db.query(Hero).filter(Hero.id == hid).one()
        rrow = db.query(Retainer).filter(Retainer.id == rid).one()
        arow = db.query(HeroRetainerAssignment).filter(HeroRetainerAssignment.id == aid).one()
        assert prow.name == party.json()["name"]
        assert hrow.stats == hero_payload["stats"]
        assert hrow.stamina_current == 37
        assert rrow.stats == retainer_payload["stats"]
        assert rrow.abilities == retainer_payload["abilities"]
        assert arow.hero_id == hid and arow.retainer_id == rid
    finally:
        db.close()

    # Update round-trip bumps version and preserves untouched fields.
    upd = client.put(
        f"/api/heroes/{hid}",
        json={"stamina_current": 30, "stats": {"might": 4, "agility": 1, "reason": -1, "intuition": 1, "presence": 2}},
    )
    assert upd.status_code == 200, upd.text
    upd_hero = upd.json()
    assert upd_hero["stamina_current"] == 30
    assert upd_hero["stats"]["might"] == 4
    assert upd_hero["name"] == "Brazel the Bashful"
    assert upd_hero["version"] == hero["version"] + 1

    # Soft delete hides from roster but keeps tombstone row.
    deleted = client.delete(f"/api/heroes/{hid}")
    assert deleted.status_code == 204
    assert client.get(f"/api/parties/{pid}/roster").json()["heroes"] == []
    assert client.get(f"/api/heroes/{hid}").status_code == 404


def test_wp21_legacy_offline_sync_rich_payload_roundtrip(isolated_app):
    client, TestSession, _ = isolated_app
    hero_id = "wp21-sync-hero-1"
    retainer_id = "wp21-sync-ret-1"
    party_id = "wp21-sync-party-1"
    rich_stats = {"might": 2, "agility": -1, "reason": 3, "intuition": 0, "presence": 1}
    rich_abilities = [{"id": "a1", "name": "Cleave", "type": "action", "roll_bonus": 3, "tier_3": "9 dmg"}]

    sync = client.post(
        "/api/sync",
        json={
            "client_id": "wp21-browser",
            "last_synced_at": None,
            "changes": {
                "parties": [{"id": party_id, "name": "Offline Ember", "description": "synced ✓"}],
                "heroes": [
                    {
                        "id": hero_id,
                        "party_id": party_id,
                        "name": "Sync Hero",
                        "hero_class": "Tactician",
                        "ancestry": "Polder",
                        "level": 3,
                        "stats": rich_stats,
                        "stamina_current": 19,
                        "victories": 4,
                    }
                ],
                "retainers": [
                    {
                        "id": retainer_id,
                        "party_id": party_id,
                        "name": "Sync Retainer",
                        "retainer_type": "Sage",
                        "level": 2,
                        "stats": rich_stats,
                        "abilities": rich_abilities,
                    }
                ],
                "assignments": [
                    {
                        "id": "wp21-sync-assign-1",
                        "hero_id": hero_id,
                        "retainer_id": retainer_id,
                        "session_id": "s-1",
                        "role_description": "Lorekeeper",
                    }
                ],
            },
        },
    )
    assert sync.status_code == 200, sync.text
    data = sync.json()
    assert data["applied_count"] == 4
    assert data["conflicts"] == []

    # Server changes include the exact stored hero stats; retainer abilities are
    # normalized through the AbilitySchema defaults on response serialization.
    assert data["server_changes"]["heroes"][0]["stats"] == rich_stats
    returned_ability = data["server_changes"]["retainers"][0]["abilities"][0]
    assert returned_ability["id"] == "a1"
    assert returned_ability["name"] == "Cleave"
    assert returned_ability["type"] == "action"
    assert returned_ability["roll_bonus"] == 3
    assert returned_ability["tier_3"] == "9 dmg"
    assert returned_ability["tier_1"] is None  # schema default

    db = TestSession()
    try:
        hrow = db.query(Hero).filter(Hero.id == hero_id).one()
        rrow = db.query(Retainer).filter(Retainer.id == retainer_id).one()
        assert hrow.stats == rich_stats
        assert rrow.abilities == rich_abilities
        assert hrow.party_id == party_id and rrow.party_id == party_id
    finally:
        db.close()

    # Fresh GET round-trips through Pydantic and back to JSON.
    assert client.get(f"/api/heroes/{hero_id}").json()["stats"] == rich_stats
    assert client.get(f"/api/retainers/{retainer_id}").json()["abilities"][0]["name"] == "Cleave"
    assert client.get(f"/api/heroes/{hero_id}/retainers").json()[0]["abilities"][0]["tier_3"] == "9 dmg"
    assert client.get(f"/api/parties/{party_id}/roster").json()["assignments"][0]["session_id"] == "s-1"


# =============================================================================
# 3. Cloudflare public-edge Discord gate edge cases
# =============================================================================


@pytest.fixture()
def edge_db(isolated_app):
    client, TestSession, _ = isolated_app
    # Seed one known guild member in the fresh DB.
    db = TestSession()
    try:
        auth_discord.upsert_user(db, discord_id="wp21-member", username="member", display_name="Member")
        auth_discord.upsert_user(db, discord_id="wp21-other", username="other", display_name="Other")
    finally:
        db.close()
    return client, TestSession


def _expired_token(discord_id: str) -> str:
    payload = json.dumps({"sub": discord_id, "exp": int(time.time()) - 60}, separators=(",", ":")).encode()
    b64 = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    sig = hmac.new(auth_discord._session_secret(), b64.encode(), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _tampered_token(discord_id: str) -> str:
    token = auth_discord.sign_session(discord_id)
    b64, sig = token.rsplit(".", 1)
    bad_sig = ("0" * 64) if sig != "0" * 64 else ("1" * 64)
    return f"{b64}.{bad_sig}"


@pytest.mark.parametrize(
    "headers",
    [
        {"CF-Connecting-IP": "203.0.113.9"},
        {"CF-Ray": "8a1b2c3d4e5f-EWR"},
        {"Host": "games.ryuns.net"},
        {"Host": "GAMES.RYUNS.NET:443"},
    ],
)
def test_wp21_public_edge_detection_triggers_require_session(edge_db, headers):
    client, _ = edge_db
    r = client.get("/api/campaigns", headers=headers)
    assert r.status_code == 401, f"edge trigger {headers} must require session, got {r.status_code}"
    assert r.json()["detail"] == "Sign in with Discord required."


def test_wp21_public_edge_allowlist_and_non_api_paths(edge_db, monkeypatch):
    client, TestSession = edge_db
    edge = {"CF-Connecting-IP": "203.0.113.11", "Host": "games.ryuns.net"}
    monkeypatch.delenv("DISCORD_CLIENT_ID", raising=False)
    monkeypatch.delenv("DISCORD_CLIENT_SECRET", raising=False)

    assert client.get("/api/health", headers=edge).status_code == 200
    me = client.get("/api/auth/me", headers=edge)
    assert me.status_code == 200 and me.json()["public_discord_only"] is True

    # OAuth login is allowlisted (503 because creds intentionally unset, never 401).
    login = client.get("/api/auth/discord/login", headers=edge)
    assert login.status_code == 503
    # Callback is allowlisted (422 missing code, never gate 401).
    callback = client.get("/api/auth/discord/callback", headers=edge)
    assert callback.status_code == 422
    logout = client.post("/api/auth/logout", headers=edge)
    assert logout.status_code == 200

    # Public calendar feed is allowed outside the session gate.
    db = TestSession()
    try:
        camp = Campaign(id="camp-wp21-public", name="Public Feed", system_id="draw-steel", invite_code="PUBFEED1")
        db.add(camp)
        db.commit()
    finally:
        db.close()
    ics = client.get("/api/campaigns/camp-wp21-public/calendar.ics", headers=edge)
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text

    # Non-API paths are not intercepted by the API gate.
    assert client.get("/", headers=edge).status_code == 200


def test_wp21_public_edge_session_cookie_edge_cases(edge_db):
    client, _ = edge_db
    edge = {"CF-Connecting-IP": "203.0.113.20"}

    # Valid signer for a non-existent HubUser -> 403 (membership row required).
    client.cookies.set("fs_hub_session", auth_discord.sign_session("wp21-ghost"))
    ghost = client.get("/api/campaigns", headers=edge)
    assert ghost.status_code == 403
    assert ghost.json()["detail"] == "Discord server membership required."

    # Expired signature -> 401.
    client.cookies.set("fs_hub_session", _expired_token("wp21-member"))
    assert client.get("/api/campaigns", headers=edge).status_code == 401

    # Tampered HMAC -> 401.
    client.cookies.set("fs_hub_session", _tampered_token("wp21-member"))
    assert client.get("/api/campaigns", headers=edge).status_code == 401

    # Garbage token without a dot -> 401.
    client.cookies.set("fs_hub_session", "not-a-token")
    assert client.get("/api/campaigns", headers=edge).status_code == 401

    # Valid session for a seeded member -> 200 and can create/read campaigns.
    client.cookies.set("fs_hub_session", auth_discord.sign_session("wp21-member"))
    ok = client.get("/api/campaigns", headers=edge)
    assert ok.status_code == 200
    created = client.post("/api/campaigns", json={"name": "Edge Campaign", "system_id": "shadowdark"}, headers=edge)
    assert created.status_code == 201

    # Dev-login remains forbidden on the public edge even with a valid session.
    dev = client.post(
        "/api/auth/dev-login",
        json={"discord_id": "wp21-other", "username": "other"},
        headers=edge,
    )
    assert dev.status_code == 403

    # Same dev-login succeeds off-edge for LAN/Tailscale usage.
    off_edge = TestClient(app)
    local = off_edge.post(
        "/api/auth/dev-login",
        json={"discord_id": "wp21-local", "username": "local"},
    )
    assert local.status_code == 200


def test_wp21_non_edge_requests_not_gated(edge_db):
    client, _ = edge_db
    # Default TestClient Host is "testserver" with no Cloudflare headers.
    assert client.get("/api/campaigns").status_code == 200
    dev = client.post("/api/auth/dev-login", json={"discord_id": "wp21-lan", "username": "lan"})
    assert dev.status_code == 200


# =============================================================================
# 4. Discord guild verification & OAuth callback regression
# =============================================================================


class _FakeResponse:
    def __init__(self, status_code: int, payload: Any):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class _FakeAsyncClient:
    def __init__(self, handler, calls):
        self._handler = handler
        self._calls = calls

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url, headers=None):
        self._calls.append(url)
        return self._handler(url, headers)


def test_wp21_verify_bot_guild_membership_uses_api_base_and_handles_outcomes(edge_db, monkeypatch):
    client, TestSession = edge_db
    db = TestSession()
    try:
        # Existing HubUser short-circuits to True.
        assert asyncio.run(auth_discord.verify_bot_guild_membership("wp21-member", db)) is True

        # Unknown user with no bot token configured -> False, no HTTP attempted.
        monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
        assert asyncio.run(auth_discord.verify_bot_guild_membership("wp21-discord-unknown", db)) is False

        # Unknown user with bot token: guild list + member check against DISCORD_API_BASE.
        monkeypatch.setenv("DISCORD_BOT_TOKEN", "test-bot-token")
        calls = []

        def member_handler(url, headers):
            assert headers == {"Authorization": "Bot test-bot-token"}
            if url == f"{auth_discord.DISCORD_API_BASE}/users/@me/guilds":
                return _FakeResponse(200, [{"id": "guild-1"}, {"id": "guild-2"}])
            if url == f"{auth_discord.DISCORD_API_BASE}/guilds/guild-1/members/wp21-missing":
                return _FakeResponse(404, {"message": "Unknown Member"})
            if url == f"{auth_discord.DISCORD_API_BASE}/guilds/guild-2/members/wp21-missing":
                return _FakeResponse(200, {"user": {"id": "wp21-missing"}})
            raise AssertionError(f"Unexpected URL: {url}")

        monkeypatch.setattr(auth_discord.httpx, "AsyncClient", lambda *a, **k: _FakeAsyncClient(member_handler, calls))
        assert asyncio.run(auth_discord.verify_bot_guild_membership("wp21-missing", db)) is True
        assert calls == [
            f"{auth_discord.DISCORD_API_BASE}/users/@me/guilds",
            f"{auth_discord.DISCORD_API_BASE}/guilds/guild-1/members/wp21-missing",
            f"{auth_discord.DISCORD_API_BASE}/guilds/guild-2/members/wp21-missing",
        ]

        # No memberships and failed guild listing both return False.
        calls.clear()

        def no_membership_handler(url, headers):
            if url.endswith("/users/@me/guilds"):
                return _FakeResponse(200, [{"id": "guild-1"}])
            return _FakeResponse(404, {"message": "Unknown Member"})

        monkeypatch.setattr(auth_discord.httpx, "AsyncClient", lambda *a, **k: _FakeAsyncClient(no_membership_handler, calls))
        assert asyncio.run(auth_discord.verify_bot_guild_membership("wp21-nope", db)) is False

        monkeypatch.setattr(
            auth_discord.httpx,
            "AsyncClient",
            lambda *a, **k: _FakeAsyncClient(lambda url, headers: _FakeResponse(401, {"message": "401"}), calls),
        )
        assert asyncio.run(auth_discord.verify_bot_guild_membership("wp21-nope", db)) is False
    finally:
        db.close()


def test_wp21_discord_callback_owner_promotion_uses_member_columns(edge_db, monkeypatch):
    client, TestSession = edge_db
    db = TestSession()
    try:
        campaign = Campaign(id="camp-wp21-owner", name="Owner Target", system_id="draw-steel", invite_code="OWNER123")
        db.add(campaign)
        db.commit()
    finally:
        db.close()

    async def fake_exchange(code: str, redirect_uri: str):
        assert code == "oauth-code"
        return {
            "id": "181215414229925888",
            "username": "owen",
            "global_name": "Owen",
            "avatar": None,
        }

    monkeypatch.setattr(hub_router, "exchange_discord_code", fake_exchange)
    monkeypatch.setenv("DISCORD_REDIRECT_URI", "http://testserver/api/auth/discord/callback")

    resp = client.get(
        "/api/auth/discord/callback",
        params={"code": "oauth-code", "state": "state-1"},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303, 307, 308), resp.text
    assert "fs_hub_session" in resp.cookies

    # Magic owner is upserted and promoted to GM on the existing campaign using discord_id.
    db = TestSession()
    try:
        user = db.query(HubUser).filter(HubUser.discord_id == "181215414229925888").one()
        assert user.username == "owen"
        member = (
            db.query(CampaignMember)
            .filter(
                CampaignMember.campaign_id == "camp-wp21-owner",
                CampaignMember.discord_id == user.discord_id,
            )
            .one()
        )
        assert member.role == "gm"
    finally:
        db.close()
