from fastapi.testclient import TestClient

from backend_sync.roster_studio import app

client = TestClient(app)


def test_party_roster_html_is_zero_cdn():
    resp = client.get("/party-roster")
    assert resp.status_code == 200
    body = resp.text
    assert "Forge Steel Party Readiness" in body
    assert "http://" not in body
    assert "https://" not in body
    assert "cdn." not in body


def test_party_roster_json_and_respite_detection():
    resp = client.get("/api/party-roster", params={"include_retainers": "true"})
    assert resp.status_code == 200
    d = resp.json()
    assert d["hero_count"] == 5
    assert d["retainer_count"] == 2
    assert d["member_count"] == 7
    assert d["respite_recommended"] is True  # cenifonia is at 0/8 recoveries


def test_party_roster_csv_export():
    resp = client.get("/api/party-roster/export.csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    lines = [ln for ln in resp.text.strip().splitlines() if ln]
    assert len(lines) == 8  # header + 7 members
    assert lines[0].startswith("id,role,name,ancestry_or_type,hero_class")
