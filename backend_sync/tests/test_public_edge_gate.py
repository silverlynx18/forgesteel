import os
import sys
from pathlib import Path

_BACKEND = str(Path(__file__).resolve().parent.parent)
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from server import app
from database import Base, get_db
from auth_discord import upsert_user, sign_session


def test_public_cloudflare_edge_blocks_strangers_and_allows_synced_guild_members(tmp_path):
    db_file = tmp_path / "edge_test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        db = TestingSessionLocal()
        upsert_user(db, discord_id="555000111222", username="guildmate", display_name="Guild Mate")
        db.close()

        client = TestClient(app)
        cf_headers = {"CF-Connecting-IP": "203.0.113.10", "Host": "games.ryuns.net"}

        r1 = client.get("/api/campaigns", headers=cf_headers)
        assert r1.status_code == 401

        r2 = client.get("/api/auth/me", headers=cf_headers)
        assert r2.status_code == 200
        assert r2.json()["public_discord_only"] is True

        r3 = client.post("/api/auth/dev-login", json={"discord_id": "999", "username": "stranger"}, headers=cf_headers)
        assert r3.status_code in (401, 403)

        cookie = sign_session("555000111222")
        client.cookies.set("fs_hub_session", cookie)
        r4 = client.get("/api/campaigns", headers=cf_headers)
        assert r4.status_code == 200
        r5 = client.post("/api/auth/dev-login", json={"discord_id": "999", "username": "stranger"}, headers=cf_headers)
        assert r5.status_code == 403
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
