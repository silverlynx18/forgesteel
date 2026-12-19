"""Tests for native Forge Steel SQLite persistence (Phase 1) & targeted voter-only Calendar invites (Phase 3)."""

import sys
import uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture()
def native_client():
    from database import Base, engine
    import hub_models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    from server import app
    with TestClient(app) as client:
        yield client


def test_native_state_and_hero_upsert_roundtrip(native_client: TestClient):
    from database import SessionLocal
    from hub_models import CampaignCharacter

    new_hero_id = f"test-native-hero-{uuid.uuid4().hex[:8]}"
    try:
        # 1. Root serves native Forge Steel React SPA directly (no hub_ui.html bridge)
        root = native_client.get("/")
        assert root.status_code == 200
        assert "Forge Steel" in root.text

        # 2. GET /api/forgesteel/state returns heroes + app state keys
        st = native_client.get("/api/forgesteel/state")
        assert st.status_code == 200
        data = st.json()
        assert "heroes" in data and isinstance(data["heroes"], list)
        assert "homebrewSourcebooks" in data
        assert "hiddenSourcebookIDs" in data

        # 3. PUT /api/forgesteel/hero/{id} upserts a brand-new native hero
        payload = {
            "id": new_hero_id,
            "name": "Phase1 Native Hero",
            "folder": "The Sovereign Vanguard",
            "settingIDs": ["core", "orden"],
            "ancestry": None,
            "culture": None,
            "class": None,
            "career": None,
            "complication": None,
            "features": [],
            "state": {"staminaDamage": 0, "victories": 2, "notes": "Native test"},
            "abilityCustomizations": [],
        }
        put_res = native_client.put(f"/api/forgesteel/hero/{new_hero_id}", json=payload)
        assert put_res.status_code == 200
        assert put_res.json()["status"] == "created"

        # 4. Update existing hero
        payload["name"] = "Phase1 Native Hero Updated"
        upd_res = native_client.put(f"/api/forgesteel/hero/{new_hero_id}", json=payload)
        assert upd_res.status_code == 200
        assert upd_res.json()["status"] == "saved"

        # 5. Persist app_state key (options) and read back via /state
        opt_res = native_client.put("/api/forgesteel/state/options", json={"value": {"theme": "dark"}})
        assert opt_res.status_code == 200
        st2 = native_client.get("/api/forgesteel/state").json()
        assert st2["options"] == {"theme": "dark"}
        assert any(h["id"] == new_hero_id and h["name"] == "Phase1 Native Hero Updated" for h in st2["heroes"])

        # 6. Delete hero cleanly
        del_res = native_client.delete(f"/api/forgesteel/hero/{new_hero_id}")
        assert del_res.status_code == 200
        assert del_res.json()["status"] == "deleted"
        st3 = native_client.get("/api/forgesteel/state").json()
        assert not any(h["id"] == new_hero_id for h in st3["heroes"])
    finally:
        db = SessionLocal()
        try:
            db.query(CampaignCharacter).filter(CampaignCharacter.id == new_hero_id).delete()
            db.commit()
        finally:
            db.close()


def test_targeted_calendar_invites_only_voted_members(native_client: TestClient):
    from database import SessionLocal
    from hub_models import Campaign, CampaignMember, HubUser, SchedulePoll, ScheduleVote, new_id

    suffix = uuid.uuid4().hex[:6]
    gm_id = f"cal-gm-{suffix}"
    mem_a = f"member-a-{suffix}"
    mem_b = f"member-b-{suffix}"
    out_c = f"outsider-c-{suffix}"
    camp_id = None
    poll_id = None

    try:
        login = native_client.post("/api/auth/dev-login", json={"discord_id": gm_id, "username": gm_id, "display_name": "Cal GM"})
        assert login.status_code == 200

        c_res = native_client.post("/api/campaigns", json={
            "name": f"Targeted Cal Test {suffix}",
            "system_id": "draw-steel",
            "description": "Verify voter + campaign-member intersection",
        })
        assert c_res.status_code == 201
        camp_id = c_res.json()["id"]

        db = SessionLocal()
        try:
            db.add(HubUser(discord_id=mem_a, username=mem_a, display_name="Player A"))
            db.add(HubUser(discord_id=mem_b, username=mem_b, display_name="Player B"))
            db.flush()
            db.add(CampaignMember(id=new_id("mem-"), campaign_id=camp_id, discord_id=mem_a, role="player"))
            db.add(CampaignMember(id=new_id("mem-"), campaign_id=camp_id, discord_id=mem_b, role="player"))
            db.commit()
        finally:
            db.close()

        assert native_client.put(f"/api/campaigns/{camp_id}/members/{mem_a}/calendar-email", json={"email": "playera@example.com"}).status_code == 200
        assert native_client.put(f"/api/campaigns/{camp_id}/members/{mem_b}/calendar-email", json={"email": "playerb@example.com"}).status_code == 200

        p_res = native_client.post(f"/api/campaigns/{camp_id}/polls", json={
            "title": "Session 12",
            "slots_json": ["2026-12-21T19:00", "2026-12-22T19:00"],
            "duration_minutes": 180,
            "min_players": 1,
        })
        assert p_res.status_code == 201
        pj = p_res.json()
        poll_id = pj.get("id") or pj["poll"]["id"]

        db = SessionLocal()
        try:
            db.add(ScheduleVote(id=new_id("vot-"), poll_id=poll_id, discord_id=mem_a, display_name="Player A", slot="2026-12-21T19:00"))
            db.add(ScheduleVote(id=new_id("vot-"), poll_id=poll_id, discord_id=out_c, display_name="Outsider C", slot="2026-12-21T19:00"))
            db.commit()
        finally:
            db.close()

        conf = native_client.post(f"/api/campaigns/{camp_id}/polls/{poll_id}/confirm", json={"slot": "2026-12-21T19:00"})
        assert conf.status_code == 200
        body = conf.json()
        recip_ids = [r["discord_id"] for r in body["targeted_recipients"]]
        assert recip_ids == [mem_a]
        assert body["excluded_non_members_count"] == 1
        assert body["excluded_non_voters_count"] >= 1
        assert "playera%40example.com" in body["google_calendar_url"]
        assert "playerb%40example.com" not in body["google_calendar_url"]

        ics = native_client.get(f"/api/campaigns/{camp_id}/polls/{poll_id}/invite.ics")
        assert ics.status_code == 200
        assert "mailto:playera@example.com" in ics.text
        assert "mailto:playerb@example.com" not in ics.text
    finally:
        db = SessionLocal()
        try:
            if poll_id:
                db.query(ScheduleVote).filter(ScheduleVote.poll_id == poll_id).delete()
                db.query(SchedulePoll).filter(SchedulePoll.id == poll_id).delete()
            if camp_id:
                db.query(CampaignMember).filter(CampaignMember.campaign_id == camp_id).delete()
                db.query(Campaign).filter(Campaign.id == camp_id).delete()
            db.query(HubUser).filter(HubUser.discord_id.in_([gm_id, mem_a, mem_b])).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
