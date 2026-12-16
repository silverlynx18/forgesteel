"""Tests for WP-83 Forge Steel Campaign & Backup Integrity Studio."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integrity_studio import app

client = TestClient(app)


def test_integrity_html_zero_cdn():
    resp = client.get("/integrity")
    assert resp.status_code == 200
    body = resp.text
    assert "Forge Steel Campaign" in body
    assert "https://" not in body
    assert "cdn." not in body.lower()
    assert "<script src=" not in body.lower()


def test_integrity_overview():
    resp = client.get("/api/integrity/overview")
    assert resp.status_code == 200
    data = resp.json()
    assert data["quick_check"] == "ok"
    assert data["foreign_key_issues"] == 0
    assert data["table_count"] >= 4
    assert data["backups_count"] >= 1


def test_integrity_roster():
    resp = client.get("/api/integrity/roster")
    assert resp.status_code == 200
    data = resp.json()
    assert "parties" in data and "heroes" in data and "retainers" in data
    assert len(data["heroes"]) >= 1


def test_verify_db_endpoint():
    resp = client.post("/api/integrity/verify-db")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "PASS"
    assert data["quick_check"] == ["ok"]
    assert data["foreign_key_issues"] == 0
    assert data["json_errors"] == []
