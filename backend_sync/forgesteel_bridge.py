"""Forge Steel SPA Bridge: hydration + save-back between localforage (SPA) and DB (characters table).

Probes/diagnosis:
- Dist assets at /forgesteel/assets/* served via StaticFiles mount — verified HTTP 200
- Base path /forgesteel/ correct (vite.config base)
- Root cause of empty /forgesteel/ = localforage 'forgesteel-heroes' empty on fresh browser, DB has
  characters but SPA never fetched them. This bridge injects DB heroes into localforage on ?hero_id load
  and persists edits back to DB.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from hub_models import CampaignCharacter, Campaign, new_id, utcnow
from sqlalchemy.orm.attributes import flag_modified

router = APIRouter(prefix="/api/forgesteel", tags=["ForgeSteel Bridge"])


def _guid() -> str:
    return str(uuid.uuid4())


def _synthesize_forge_hero(char: CampaignCharacter) -> Dict[str, Any]:
    """Build a minimal valid Forge Steel Hero JSON from a DB character row.

    If char.sheet_json already looks like a full Hero (has 'id','settingIDs','state'), return it
    with folder/name patched. Otherwise synthesize from summary_json/sheet_json.
    """
    sj = char.sheet_json or {}
    summary = char.summary_json or {}

    # If sj is already a full Hero (has state + folder or settingIDs), treat as native
    if isinstance(sj, dict) and "state" in sj and ("settingIDs" in sj or "settingIDs" in sj or "id" in sj):
        hero = dict(sj)
        hero["id"] = char.id  # keep stable DB id as hero id for round-trip
        hero["name"] = char.name
        hero["folder"] = char.campaign_id
        # ensure required keys
        hero.setdefault("settingIDs", ["core", "orden"])
        hero.setdefault("picture", None)
        hero.setdefault("ancestry", None)
        hero.setdefault("culture", None)
        hero.setdefault("class", None)
        hero.setdefault("career", None)
        hero.setdefault("complication", None)
        hero.setdefault("features", [])
        hero.setdefault("abilityCustomizations", [])
        if "state" not in hero or not isinstance(hero["state"], dict):
            hero["state"] = _default_hero_state()
        return hero

    # Handle {"imported": true} stub or generic stub
    if sj == {"imported": True} or sj == {"imported": True, "raw_json": None} or (isinstance(sj, dict) and len(sj) == 1 and "imported" in sj):
        sj = {}

    # Pull raw_json if uploaded ds-hero was stored there
    raw_json = None
    if isinstance(sj, dict) and "raw_json" in sj and isinstance(sj["raw_json"], dict):
        raw_json = sj["raw_json"]
        # raw_json might itself be a full Hero
        if "state" in raw_json:
            hero = dict(raw_json)
            hero["id"] = char.id
            hero["name"] = char.name
            hero["folder"] = char.campaign_id
            hero.setdefault("settingIDs", ["core", "orden"])
            return hero

    # Extract display values
    ancestry_name = summary.get("ancestry") or (sj.get("ancestry") if isinstance(sj.get("ancestry"), str) else "") or ""
    class_name = summary.get("class") or (sj.get("class") if isinstance(sj.get("class"), str) else "") or ""
    level = summary.get("level") or sj.get("level") or 1
    try:
        level = int(level)
    except Exception:
        level = 1

    stats = sj.get("stats") or summary.get("stats") or {}
    if not isinstance(stats, dict):
        stats = {}

    # Build minimal ancestry/culture/class scaffolding so sheet isn't empty.
    # Keep null if unknown — SPA handles null ancestry/class — but provide name hints via features/notes.
    ancestry = None
    if ancestry_name:
        ancestry = {
            "id": f"ancestry-{re.sub(r'[^a-z0-9-]', '-', ancestry_name.lower()).strip('-') or 'unknown'}",
            "name": ancestry_name,
            "description": f"Imported from Hub: {ancestry_name}",
            "features": [],
            "ancestryPoints": 0,
        }
    hero_class = None
    if class_name:
        hero_class = {
            "id": f"class-{re.sub(r'[^a-z0-9-]', '-', class_name.lower()).strip('-') or 'unknown'}",
            "name": class_name,
            "description": f"Imported from Hub: {class_name}",
            "subclassName": "Subclass",
            "subclassCount": 1,
            "primaryCharacteristicsOptions": [],
            "primaryCharacteristics": [],
            "featuresByLevel": [{"level": n, "features": []} for n in range(1, 11)],
            "abilities": [],
            "subclasses": [],
            "level": level,
            "characteristics": [],
        }

    # Seed hero state from summary/sheet stamina if present
    stamina_max = summary.get("stamina_max") or summary.get("stamina") or sj.get("stamina_max") or 21
    recoveries_max = summary.get("recoveries_max") or summary.get("recoveries") or sj.get("recoveries_max") or 8
    try:
        stamina_max = int(stamina_max)
    except Exception:
        stamina_max = 21
    try:
        recoveries_max = int(recoveries_max)
    except Exception:
        recoveries_max = 8

    state = _default_hero_state()
    # Store import provenance in notes so user sees source
    notes_parts = []
    if ancestry_name:
        notes_parts.append(f"Ancestry: {ancestry_name}")
    if class_name:
        notes_parts.append(f"Class: {class_name}")
    if summary.get("career"):
        notes_parts.append(f"Career: {summary.get('career')}")
    notes_parts.append(f"Imported from Hub campaign {char.campaign_id} • Level {level}")
    if sj and sj != {}:
        notes_parts.append(f"Sheet keys: {', '.join(list(sj.keys())[:8])}")
    state["notes"] = " • ".join(notes_parts)

    hero: Dict[str, Any] = {
        "id": char.id,
        "name": char.name,
        "picture": None,
        "folder": char.campaign_id,
        "settingIDs": ["core", "orden"],
        "ancestry": ancestry,
        "culture": None,
        "class": hero_class,
        "career": None,
        "complication": None,
        "features": [],
        "state": state,
        "abilityCustomizations": [],
    }
    # Preserve original sheet for debugging/round-trip
    hero["_hub_sheet_json"] = sj
    hero["_hub_summary_json"] = summary
    if stats:
        hero["_hub_stats"] = stats

    return hero


def _default_hero_state() -> Dict[str, Any]:
    return {
        "staminaDamage": 0,
        "staminaTemp": 0,
        "recoveriesUsed": 0,
        "surges": 0,
        "victories": 0,
        "xp": 0,
        "heroTokens": 0,
        "renown": 0,
        "wealth": 1,
        "projectPoints": 0,
        "conditions": [],
        "inventory": [],
        "projects": [],
        "controlledSlots": [],
        "notes": "",
        "encounterState": "ready",
        "hidden": False,
        "defeated": False,
    }


def _extract_summary_from_hero(hero: Dict[str, Any]) -> Dict[str, Any]:
    """Derive summary_json from a Hero JSON for DB storage."""
    summary: Dict[str, Any] = {}
    if hero.get("ancestry") and isinstance(hero["ancestry"], dict):
        summary["ancestry"] = hero["ancestry"].get("name") or ""
    if hero.get("class") and isinstance(hero["class"], dict):
        summary["class"] = hero["class"].get("name") or ""
        summary["level"] = hero["class"].get("level") or hero.get("level") or 1
    if hero.get("career") and isinstance(hero["career"], dict):
        summary["career"] = hero["career"].get("name") or ""
    if not summary.get("level"):
        summary["level"] = hero.get("level") or 1
    # include stamina meta if present
    if hero.get("state"):
        st = hero["state"]
        if "staminaDamage" in st:
            summary["staminaDamage"] = st.get("staminaDamage")
        if "victories" in st:
            summary["victories"] = st.get("victories")
    return summary


@router.get("/hero/{character_id}")
def get_forge_hero(character_id: str, db: Session = Depends(get_db)):
    """Hydrate a single character into a Forge Steel Hero JSON (for ?hero_id= hydration)."""
    char = db.query(CampaignCharacter).filter(
        CampaignCharacter.id == character_id, CampaignCharacter.is_deleted == False
    ).first()
    if not char:
        raise HTTPException(status_code=404, detail=f"Character '{character_id}' not found")
    hero = _synthesize_forge_hero(char)
    return {"character": {"id": char.id, "name": char.name, "campaign_id": char.campaign_id, "system_id": char.system_id}, "hero": hero}


@router.put("/hero/{character_id}")
def save_forge_hero(character_id: str, hero: Dict[str, Any], db: Session = Depends(get_db)):
    """Persist edits from SPA back to DB characters.sheet_json.

    Accepts full Hero JSON as body (any shape with at least name/id). Updates name, sheet_json, summary_json.
    """
    char = db.query(CampaignCharacter).filter(
        CampaignCharacter.id == character_id, CampaignCharacter.is_deleted == False
    ).first()
    if not char:
        raise HTTPException(status_code=404, detail=f"Character '{character_id}' not found")

    # Update name if provided
    new_name = hero.get("name")
    if new_name and isinstance(new_name, str) and new_name.strip():
        char.name = new_name.strip()

    # Store full hero JSON as sheet_json (preserves every edit)
    char.sheet_json = hero
    flag_modified(char, "sheet_json")

    # Derive summary
    try:
        summary = _extract_summary_from_hero(hero)
        # merge with existing summary to not drop fields
        existing = dict(char.summary_json or {})
        existing.update(summary)
        char.summary_json = existing
        flag_modified(char, "summary_json")
    except Exception:
        pass

    char.updated_at = utcnow()
    db.commit()
    db.refresh(char)
    return {"status": "saved", "character_id": char.id, "name": char.name}


@router.get("/heroes")
def list_forge_heroes(system_id: Optional[str] = None, db: Session = Depends(get_db)):
    """List all characters as hydrate-ready heroes (for diagnostics)."""
    q = db.query(CampaignCharacter).filter(CampaignCharacter.is_deleted == False)
    if system_id:
        q = q.filter(CampaignCharacter.system_id == system_id)
    rows = q.order_by(CampaignCharacter.updated_at.desc()).limit(100).all()
    return [
        {"id": c.id, "name": c.name, "campaign_id": c.campaign_id, "system_id": c.system_id, "summary": c.summary_json}
        for c in rows
    ]


@router.get("/diagnose")
def diagnose_forge_bridge(db: Session = Depends(get_db)):
    """Verification endpoint: checks dist assets, DB hero counts, and bridge health."""
    from pathlib import Path
    dist_dir = Path(__file__).resolve().parent.parent / "dist"
    dist_exists = dist_dir.exists()
    index_exists = (dist_dir / "index.html").exists() if dist_exists else False
    assets = []
    if dist_exists and (dist_dir / "assets").exists():
        assets = [p.name for p in (dist_dir / "assets").iterdir() if p.is_file()][:20]
    char_count = db.query(CampaignCharacter).filter(CampaignCharacter.is_deleted == False).count()
    draw_count = db.query(CampaignCharacter).filter(CampaignCharacter.is_deleted == False, CampaignCharacter.system_id == "draw-steel").count()
    campaign_count = db.query(Campaign).filter(Campaign.is_deleted == False).count()
    return {
        "dist_exists": dist_exists,
        "dist_index_exists": index_exists,
        "dist_assets_sample": assets,
        "characters_total": char_count,
        "characters_draw_steel": draw_count,
        "campaigns": campaign_count,
        "bridge": "ok",
        "endpoints": ["/api/forgesteel/hero/{id} GET", "/api/forgesteel/hero/{id} PUT", "/api/forgesteel/heroes GET", "/api/forgesteel/diagnose GET"],
    }
