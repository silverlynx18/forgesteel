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

from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database import get_db
from hub_models import CampaignCharacter, Campaign, AppStateEntry, new_id, utcnow
from sqlalchemy.orm.attributes import flag_modified

router = APIRouter(prefix="/api/forgesteel", tags=["ForgeSteel Bridge"])



def _normalize_ability_usages(obj: Any) -> None:
    """Recursively upgrade legacy Forge Steel ability usage 'Action' -> 'Main Action'."""
    if isinstance(obj, dict):
        t = obj.get("type")
        if isinstance(t, dict) and t.get("usage") == "Action":
            t["usage"] = "Main Action"
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _normalize_ability_usages(v)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _normalize_ability_usages(item)


def _normalize_hero_payload(hero: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure settingIDs include core/orden and legacy ability usages are normalized."""
    raw_ids = hero.get("settingIDs") or hero.get("sourcebookIDs") or []
    cleaned = [s for s in raw_ids if isinstance(s, str) and s.strip()]
    for req in ("core", "orden"):
        if req not in cleaned:
            cleaned.insert(0, req)
    hero["settingIDs"] = cleaned
    _normalize_ability_usages(hero)
    return hero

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
        return _normalize_hero_payload(hero)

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
            return _normalize_hero_payload(hero)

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
    imp_path = sj.get("imported_file_path") if isinstance(sj, dict) else None
    if isinstance(imp_path, str) and imp_path.lower().endswith(".pdf") and Path(imp_path).exists():
        hero["_importedPdf"] = {
            "url": f"/api/forgesteel/hero/{char.id}/file",
            "filename": sj.get("original_filename") or Path(imp_path).name,
            "isRetainer": "retainer" in (char.name or "").lower(),
        }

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
    """Fetch a single character as native Forge Steel Hero JSON."""
    char = db.query(CampaignCharacter).filter(
        CampaignCharacter.id == character_id, CampaignCharacter.is_deleted == False
    ).first()
    if not char:
        raise HTTPException(status_code=404, detail=f"Character '{character_id}' not found")
    folder_map = _build_folder_map(db)
    hero = _synthesize_forge_hero(char)
    hero["folder"] = folder_map.get(char.campaign_id, char.campaign_id or "")
    return {"character": {"id": char.id, "name": char.name, "campaign_id": char.campaign_id, "system_id": char.system_id}, "hero": hero}


@router.put("/hero/{character_id}")
def save_forge_hero(character_id: str, hero: Dict[str, Any], db: Session = Depends(get_db)):
    """Upsert full native Forge Steel Hero JSON directly in SQLite."""
    char = db.query(CampaignCharacter).filter(
        CampaignCharacter.id == character_id
    ).first()
    if not char:
        camp_id = _resolve_campaign_id(db, hero.get("folder"))
        new_name = (hero.get("name") or "Unnamed Hero").strip() if isinstance(hero.get("name"), str) else "Unnamed Hero"
        char = CampaignCharacter(
            id=character_id,
            campaign_id=camp_id,
            system_id="draw-steel",
            name=new_name or "Unnamed Hero",
            player_name="Forge Steel",
            sheet_json=hero,
            summary_json=_extract_summary_from_hero(hero),
            updated_by="forgesteel-spa",
        )
        db.add(char)
        db.commit()
        db.refresh(char)
        return {"status": "created", "character_id": char.id, "name": char.name}

    was_deleted = bool(char.is_deleted)
    if was_deleted:
        char.is_deleted = False
        char.campaign_id = _resolve_campaign_id(db, hero.get("folder"))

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
    return {"status": "created" if was_deleted else "saved", "character_id": char.id, "name": char.name}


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


ALLOWED_STATE_KEYS = {
    "homebrewSourcebooks",
    "hiddenSourcebookIDs",
    "playbook",
    "session",
    "options",
}


def _build_folder_map(db: Session) -> Dict[str, str]:
    """Map campaign IDs to clean human-readable folder labels for Forge Steel's Hero List."""
    campaigns = db.query(Campaign).filter(Campaign.is_deleted == False).all()
    return {c.id: c.name for c in campaigns}


def _resolve_campaign_id(db: Session, folder: Optional[str]) -> str:
    """Resolve a Forge Steel hero folder name back to a campaign_id (or default Draw Steel campaign)."""
    if folder:
        by_id = db.query(Campaign).filter(Campaign.id == folder, Campaign.is_deleted == False).first()
        if by_id:
            return by_id.id
        by_name = db.query(Campaign).filter(Campaign.name == folder, Campaign.is_deleted == False).first()
        if by_name:
            return by_name.id
    default_camp = (
        db.query(Campaign)
        .filter(Campaign.system_id == "draw-steel", Campaign.is_deleted == False)
        .order_by(Campaign.created_at.asc())
        .first()
    )
    return default_camp.id if default_camp else "sovereign-vanguard-draw-steel"


@router.get("/state")
def get_native_forgesteel_state(db: Session = Depends(get_db)):
    """Load complete Forge Steel React SPA state directly from SQLite (replaces localforage bridge)."""
    folder_map = _build_folder_map(db)
    chars = (
        db.query(CampaignCharacter)
        .filter(
            CampaignCharacter.is_deleted == False,
            CampaignCharacter.system_id == "draw-steel",
        )
        .order_by(CampaignCharacter.name.asc())
        .all()
    )
    heroes = []
    for c in chars:
        h = _synthesize_forge_hero(c)
        h["folder"] = folder_map.get(c.campaign_id, c.campaign_id or "")
        heroes.append(h)

    entries = db.query(AppStateEntry).all()
    state_map = {e.key: e.value_json for e in entries}
    return {
        "heroes": heroes,
        "homebrewSourcebooks": state_map.get("homebrewSourcebooks") or [],
        "hiddenSourcebookIDs": state_map.get("hiddenSourcebookIDs") or [],
        "playbook": state_map.get("playbook"),
        "session": state_map.get("session"),
        "options": state_map.get("options"),
    }


@router.put("/state/{state_key}")
def put_native_forgesteel_state(state_key: str, payload: Dict[str, Any], db: Session = Depends(get_db)):
    """Persist a Forge Steel SPA state key (playbook, session, homebrewSourcebooks, hiddenSourcebookIDs, options)."""
    if state_key not in ALLOWED_STATE_KEYS:
        raise HTTPException(status_code=400, detail=f"Unsupported state key '{state_key}'")
    value = payload.get("value")
    entry = db.query(AppStateEntry).filter(AppStateEntry.key == state_key).first()
    if entry:
        entry.value_json = value
        flag_modified(entry, "value_json")
        entry.updated_at = utcnow()
    else:
        entry = AppStateEntry(key=state_key, value_json=value)
        db.add(entry)
    db.commit()
    return {"status": "saved", "key": state_key}


@router.delete("/hero/{character_id}")
def delete_forge_hero(character_id: str, db: Session = Depends(get_db)):
    """Soft-delete a hero from SQLite when deleted inside Forge Steel."""
    char = db.query(CampaignCharacter).filter(
        CampaignCharacter.id == character_id, CampaignCharacter.is_deleted == False
    ).first()
    if not char:
        raise HTTPException(status_code=404, detail=f"Character '{character_id}' not found")
    char.is_deleted = True
    char.updated_at = utcnow()
    db.commit()
    return {"status": "deleted", "character_id": character_id}


@router.get("/hero/{character_id}/file")
def get_forge_hero_file(character_id: str, db: Session = Depends(get_db)):
    """Serve an imported PDF character sheet inline for PDF-only Draw Steel characters/retainers."""
    char = db.query(CampaignCharacter).filter(
        CampaignCharacter.id == character_id, CampaignCharacter.is_deleted == False
    ).first()
    if not char:
        raise HTTPException(status_code=404, detail=f"Character '{character_id}' not found")
    sj = char.sheet_json or {}
    imp_path = sj.get("imported_file_path") if isinstance(sj, dict) else None
    if not isinstance(imp_path, str) or not Path(imp_path).exists():
        raise HTTPException(status_code=404, detail="No imported sheet file found for this character")
    p = Path(imp_path).resolve()
    fname = sj.get("original_filename") or p.name
    media = "application/pdf" if p.suffix.lower() == ".pdf" else "application/octet-stream"
    return FileResponse(
        str(p),
        media_type=media,
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )
