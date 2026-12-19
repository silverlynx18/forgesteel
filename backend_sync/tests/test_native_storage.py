"""Tests for native Forge Steel SQLite persistence (Phase 1: zero-bridge refactor)."""

import os, sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture()
def native_client(tmp_path, monkeypatch):
    db_file = tmp_path / "native_test.db"
    monkeypatch.setenv("FORGESTEEL_DB_PATH", str(db_file))
    from database import Base, engine
    import hub_models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    from server import app
    with TestClient(app) as client:
        yield client


def test_native_state_and_hero_upsert_roundtrip(native_client: TestClient):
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
    new_hero_id = "test-native-hero-001"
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
