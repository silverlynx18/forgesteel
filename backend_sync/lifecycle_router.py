"""Full Campaign Lifecycle Router: Session 0 Charter, Live Combat/Encounters, Clocks/Quests, Loot/XP Ledger, Session Recaps."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from auth_discord import get_current_user, get_optional_user
from database import DEFAULT_DB_PATH, get_db
from hub_models import (
    Campaign,
    CampaignCharacter,
    CampaignClock,
    CampaignMember,
    ClockCreate,
    ClockResponse,
    ClockUpdate,
    Combatant,
    CombatantCreate,
    CombatantResponse,
    CombatantUpdate,
    Encounter,
    EncounterCreate,
    EncounterResponse,
    EncounterUpdate,
    HubUser,
    LedgerCreate,
    LedgerEntry,
    LedgerResponse,
    LedgerUpdate,
    RecapCreate,
    RecapResponse,
    RecapUpdate,
    SessionRecap,
    new_id,
    utcnow,
)
from systems import compute_encumbrance

lifecycle_router = APIRouter()


def _camp_or_404(db: Session, campaign_id: str) -> Campaign:
    c = db.query(Campaign).filter(Campaign.id == campaign_id, Campaign.is_deleted == False).first()
    if not c:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
    return c


def _is_gm(db: Session, campaign_id: str, user: Optional[HubUser]) -> bool:
    if not user:
        return False
    m = (
        db.query(CampaignMember)
        .filter(CampaignMember.campaign_id == campaign_id, CampaignMember.discord_id == user.discord_id)
        .first()
    )
    return bool(m and m.role == "gm")


def _require_gm(db: Session, campaign_id: str, user: HubUser) -> None:
    if not _is_gm(db, campaign_id, user):
        raise HTTPException(status_code=403, detail="Only a GM of this campaign can modify GM-only content.")


def _serialize_encounter(db: Session, enc: Encounter, is_gm: bool) -> EncounterResponse:
    q = db.query(Combatant).filter(Combatant.encounter_id == enc.id)
    if not is_gm:
        q = q.filter(Combatant.gm_hidden == False)
    cbts = q.order_by(Combatant.initiative.desc(), Combatant.sort_order.asc(), Combatant.name.asc()).all()
    return EncounterResponse(
        id=enc.id,
        campaign_id=enc.campaign_id,
        name=enc.name,
        status=enc.status,
        round_number=enc.round_number,
        turn_index=enc.turn_index,
        notes=enc.notes,
        gm_only=enc.gm_only,
        combatants=[CombatantResponse.model_validate(c) for c in cbts],
        created_at=enc.created_at,
        updated_at=enc.updated_at,
    )


# =============================================================================
# Session 0 Charter (House Rules, Safety Tools, Bench Policy, Schedule)
# =============================================================================

@lifecycle_router.patch("/api/campaigns/{campaign_id}/charter", tags=["Lifecycle"])
def update_campaign_charter(
    campaign_id: str,
    payload: Dict[str, Any] = Body(...),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _camp_or_404(db, campaign_id)
    state = dict(camp.state_json or {})
    charter = dict(state.get("charter") or {})
    for k in ("pitch", "house_rules", "safety_tools", "seat_policy", "schedule", "next_session", "starting_level"):
        if k in payload:
            charter[k] = payload[k]
    state["charter"] = charter
    camp.state_json = state
    flag_modified(camp, "state_json")
    camp.updated_at = utcnow()
    db.commit()
    db.refresh(camp)
    return {"campaign_id": camp.id, "charter": charter}


# =============================================================================
# Live Combat & Encounter Tracker (with 1-Click Compendium Monster Spawn)
# =============================================================================

@lifecycle_router.get("/api/campaigns/{campaign_id}/encounters", response_model=List[EncounterResponse], tags=["Combat"])
def list_encounters(
    campaign_id: str,
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    gm = _is_gm(db, campaign_id, user)
    q = db.query(Encounter).filter(Encounter.campaign_id == campaign_id)
    if not gm:
        q = q.filter(Encounter.gm_only == False)
    encs = q.order_by(Encounter.updated_at.desc()).all()
    return [_serialize_encounter(db, e, gm) for e in encs]


@lifecycle_router.post("/api/campaigns/{campaign_id}/encounters", response_model=EncounterResponse, status_code=201, tags=["Combat"])
def create_encounter(
    campaign_id: str,
    payload: EncounterCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    if payload.gm_only:
        _require_gm(db, campaign_id, user)
    enc = Encounter(
        id=new_id("enc-"),
        campaign_id=campaign_id,
        name=payload.name,
        status=payload.status,
        round_number=1,
        turn_index=0,
        notes=payload.notes,
        gm_only=payload.gm_only,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(enc)
    db.commit()
    db.refresh(enc)
    return _serialize_encounter(db, enc, _is_gm(db, campaign_id, user))


@lifecycle_router.patch("/api/campaigns/{campaign_id}/encounters/{encounter_id}", response_model=EncounterResponse, tags=["Combat"])
def update_encounter(
    campaign_id: str,
    encounter_id: str,
    payload: EncounterUpdate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    enc = db.query(Encounter).filter(Encounter.id == encounter_id, Encounter.campaign_id == campaign_id).first()
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    if enc.gm_only or payload.gm_only:
        _require_gm(db, campaign_id, user)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(enc, k, v)
    enc.updated_at = utcnow()
    db.commit()
    db.refresh(enc)
    return _serialize_encounter(db, enc, _is_gm(db, campaign_id, user))


@lifecycle_router.post("/api/campaigns/{campaign_id}/encounters/{encounter_id}/add-party", response_model=EncounterResponse, tags=["Combat"])
def add_party_to_encounter(
    campaign_id: str,
    encounter_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    enc = db.query(Encounter).filter(Encounter.id == encounter_id, Encounter.campaign_id == campaign_id).first()
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    existing_char_ids = {
        c.character_id
        for c in db.query(Combatant).filter(Combatant.encounter_id == enc.id, Combatant.character_id.isnot(None)).all()
    }
    chars = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.campaign_id == campaign_id, CampaignCharacter.is_deleted == False)
        .order_by(CampaignCharacter.name.asc())
        .all()
    )
    for idx, ch in enumerate(chars):
        if ch.id in existing_char_ids:
            continue
        s = ch.summary_json or {}
        hp_max = int(s.get("stamina_max") or s.get("hp_max") or s.get("wound_threshold") or 20)
        hp_cur = int(s.get("stamina_current") or s.get("hp_current") or hp_max)
        ac = str(s.get("ac") or s.get("soak") or "")
        db.add(
            Combatant(
                id=new_id("cbt-"),
                encounter_id=enc.id,
                campaign_id=campaign_id,
                name=ch.name,
                kind="pc",
                character_id=ch.id,
                initiative=12,
                hp_current=hp_cur,
                hp_max=hp_max,
                ac_or_defense=ac,
                conditions_json=[],
                notes=s.get("class") or s.get("career") or "",
                gm_hidden=False,
                sort_order=idx,
            )
        )
    enc.updated_at = utcnow()
    db.commit()
    db.refresh(enc)
    return _serialize_encounter(db, enc, _is_gm(db, campaign_id, user))


@lifecycle_router.post("/api/campaigns/{campaign_id}/encounters/{encounter_id}/combatants", response_model=CombatantResponse, status_code=201, tags=["Combat"])
def add_combatant(
    campaign_id: str,
    encounter_id: str,
    payload: CombatantCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    enc = db.query(Encounter).filter(Encounter.id == encounter_id, Encounter.campaign_id == campaign_id).first()
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    if payload.gm_hidden:
        _require_gm(db, campaign_id, user)

    name = payload.name
    hp_max = payload.hp_max
    hp_cur = payload.hp_current
    ac = payload.ac_or_defense
    notes = payload.notes

    # Optional 1-click spawn from FTS5 Compendium
    if payload.compendium_id:
        conn = sqlite3.connect(str(DEFAULT_DB_PATH))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT name, category, data_json FROM compendium_entries WHERE id = ?", (payload.compendium_id,)).fetchone()
        conn.close()
        if row:
            name = payload.name or row["name"]
            try:
                data = json.loads(row["data_json"] or "{}")
            except Exception:
                data = {}
            if isinstance(data, dict):
                raw_hp = data.get("stamina") or data.get("hit_points") or data.get("hp") or data.get("wounds") or hp_max
                try:
                    hp_max = int(str(raw_hp).split()[0])
                    hp_cur = hp_max
                except Exception:
                    pass
                raw_ac = data.get("armor_class") or data.get("ac") or data.get("soak") or ac
                if isinstance(raw_ac, list) and raw_ac:
                    raw_ac = raw_ac[0].get("value", "") if isinstance(raw_ac[0], dict) else raw_ac[0]
                ac = str(raw_ac or ac)
                if not notes:
                    notes = f"Spawned from Compendium ({row['category']})"

    cbt = Combatant(
        id=new_id("cbt-"),
        encounter_id=enc.id,
        campaign_id=campaign_id,
        name=name,
        kind=payload.kind,
        character_id=payload.character_id,
        compendium_id=payload.compendium_id,
        initiative=payload.initiative,
        hp_current=hp_cur,
        hp_max=hp_max,
        ac_or_defense=ac,
        conditions_json=payload.conditions_json,
        notes=notes,
        gm_hidden=payload.gm_hidden,
        sort_order=0,
    )
    db.add(cbt)
    enc.updated_at = utcnow()
    db.commit()
    db.refresh(cbt)
    return CombatantResponse.model_validate(cbt)


@lifecycle_router.patch("/api/campaigns/{campaign_id}/encounters/{encounter_id}/combatants/{combatant_id}", response_model=CombatantResponse, tags=["Combat"])
def update_combatant(
    campaign_id: str,
    encounter_id: str,
    combatant_id: str,
    payload: CombatantUpdate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    cbt = (
        db.query(Combatant)
        .filter(Combatant.id == combatant_id, Combatant.encounter_id == encounter_id, Combatant.campaign_id == campaign_id)
        .first()
    )
    if not cbt:
        raise HTTPException(status_code=404, detail="Combatant not found.")
    if cbt.gm_hidden or payload.gm_hidden:
        _require_gm(db, campaign_id, user)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(cbt, k, v)
    db.commit()
    db.refresh(cbt)
    return CombatantResponse.model_validate(cbt)


@lifecycle_router.delete("/api/campaigns/{campaign_id}/encounters/{encounter_id}/combatants/{combatant_id}", tags=["Combat"])
def delete_combatant(
    campaign_id: str,
    encounter_id: str,
    combatant_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    cbt = (
        db.query(Combatant)
        .filter(Combatant.id == combatant_id, Combatant.encounter_id == encounter_id, Combatant.campaign_id == campaign_id)
        .first()
    )
    if not cbt:
        raise HTTPException(status_code=404, detail="Combatant not found.")
    db.delete(cbt)
    db.commit()
    return {"deleted": combatant_id}


@lifecycle_router.post("/api/campaigns/{campaign_id}/encounters/{encounter_id}/next-turn", response_model=EncounterResponse, tags=["Combat"])
def advance_encounter_turn(
    campaign_id: str,
    encounter_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    enc = db.query(Encounter).filter(Encounter.id == encounter_id, Encounter.campaign_id == campaign_id).first()
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    total = db.query(Combatant).filter(Combatant.encounter_id == enc.id).count()
    if total > 0:
        next_idx = enc.turn_index + 1
        if next_idx >= total:
            enc.turn_index = 0
            enc.round_number += 1
        else:
            enc.turn_index = next_idx
    enc.updated_at = utcnow()
    db.commit()
    db.refresh(enc)
    return _serialize_encounter(db, enc, _is_gm(db, campaign_id, user))


# =============================================================================
# Progress Clocks, Active Quests & GM Fronts
# =============================================================================

@lifecycle_router.get("/api/campaigns/{campaign_id}/clocks", response_model=List[ClockResponse], tags=["Lifecycle"])
def list_clocks(
    campaign_id: str,
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    gm = _is_gm(db, campaign_id, user)
    q = db.query(CampaignClock).filter(CampaignClock.campaign_id == campaign_id)
    if not gm:
        q = q.filter(CampaignClock.gm_only == False)
    return q.order_by(CampaignClock.created_at.asc()).all()


@lifecycle_router.post("/api/campaigns/{campaign_id}/clocks", response_model=ClockResponse, status_code=201, tags=["Lifecycle"])
def create_clock(
    campaign_id: str,
    payload: ClockCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    if payload.gm_only:
        _require_gm(db, campaign_id, user)
    clk = CampaignClock(
        id=new_id("clk-"),
        campaign_id=campaign_id,
        title=payload.title,
        kind=payload.kind,
        segments_filled=max(0, min(payload.segments_total, payload.segments_filled)),
        segments_total=payload.segments_total,
        status=payload.status,
        gm_only=payload.gm_only,
        notes=payload.notes,
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(clk)
    db.commit()
    db.refresh(clk)
    return clk


@lifecycle_router.patch("/api/campaigns/{campaign_id}/clocks/{clock_id}", response_model=ClockResponse, tags=["Lifecycle"])
def update_clock(
    campaign_id: str,
    clock_id: str,
    payload: ClockUpdate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    clk = db.query(CampaignClock).filter(CampaignClock.id == clock_id, CampaignClock.campaign_id == campaign_id).first()
    if not clk:
        raise HTTPException(status_code=404, detail="Clock not found.")
    if clk.gm_only or payload.gm_only:
        _require_gm(db, campaign_id, user)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(clk, k, v)
    clk.segments_filled = max(0, min(clk.segments_total, clk.segments_filled))
    clk.updated_by = user.discord_id
    clk.updated_at = utcnow()
    db.commit()
    db.refresh(clk)
    return clk


@lifecycle_router.delete("/api/campaigns/{campaign_id}/clocks/{clock_id}", tags=["Lifecycle"])
def delete_clock(
    campaign_id: str,
    clock_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    clk = db.query(CampaignClock).filter(CampaignClock.id == clock_id, CampaignClock.campaign_id == campaign_id).first()
    if not clk:
        raise HTTPException(status_code=404, detail="Clock not found.")
    if clk.gm_only:
        _require_gm(db, campaign_id, user)
    db.delete(clk)
    db.commit()
    return {"deleted": clock_id}


# =============================================================================
# Party Loot, Currency, Coin Encumbrance & XP Ledger
# =============================================================================

@lifecycle_router.get("/api/campaigns/{campaign_id}/ledger", tags=["Lifecycle"])
def list_ledger(
    campaign_id: str,
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    gm = _is_gm(db, campaign_id, user)
    q = db.query(LedgerEntry).filter(LedgerEntry.campaign_id == campaign_id)
    if not gm:
        q = q.filter(LedgerEntry.gm_only == False)
    rows = q.order_by(LedgerEntry.holder.asc(), LedgerEntry.title.asc()).all()
    by_holder: Dict[str, int] = {}
    for r in rows:
        by_holder[r.holder] = by_holder.get(r.holder, 0) + (r.weight_coins * max(1, r.quantity))
    encumbrance = {h: compute_encumbrance(w) for h, w in by_holder.items()}
    return {
        "entries": [LedgerResponse.model_validate(r).model_dump(mode="json") for r in rows],
        "encumbrance_by_holder": encumbrance,
    }


@lifecycle_router.post("/api/campaigns/{campaign_id}/ledger", response_model=LedgerResponse, status_code=201, tags=["Lifecycle"])
def create_ledger_entry(
    campaign_id: str,
    payload: LedgerCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    if payload.gm_only:
        _require_gm(db, campaign_id, user)
    row = LedgerEntry(
        id=new_id("ldg-"),
        campaign_id=campaign_id,
        kind=payload.kind,
        title=payload.title,
        quantity=payload.quantity,
        weight_coins=payload.weight_coins,
        holder=payload.holder,
        notes=payload.notes,
        gm_only=payload.gm_only,
        updated_by=user.discord_id,
        created_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@lifecycle_router.delete("/api/campaigns/{campaign_id}/ledger/{entry_id}", tags=["Lifecycle"])
def delete_ledger_entry(
    campaign_id: str,
    entry_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    row = db.query(LedgerEntry).filter(LedgerEntry.id == entry_id, LedgerEntry.campaign_id == campaign_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Ledger entry not found.")
    db.delete(row)
    db.commit()
    return {"deleted": entry_id}


# =============================================================================
# Session Recaps & GM Prep Notes
# =============================================================================

@lifecycle_router.get("/api/campaigns/{campaign_id}/recaps", response_model=List[RecapResponse], tags=["Lifecycle"])
def list_recaps(
    campaign_id: str,
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    gm = _is_gm(db, campaign_id, user)
    rows = (
        db.query(SessionRecap)
        .filter(SessionRecap.campaign_id == campaign_id)
        .order_by(SessionRecap.session_number.desc(), SessionRecap.created_at.desc())
        .all()
    )
    out = []
    for r in rows:
        item = RecapResponse.model_validate(r)
        if not gm:
            item.gm_notes_md = ""
        out.append(item)
    return out


@lifecycle_router.post("/api/campaigns/{campaign_id}/recaps", response_model=RecapResponse, status_code=201, tags=["Lifecycle"])
def create_recap(
    campaign_id: str,
    payload: RecapCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    gm = _is_gm(db, campaign_id, user)
    row = SessionRecap(
        id=new_id("rec-"),
        campaign_id=campaign_id,
        session_number=payload.session_number,
        title=payload.title,
        played_at=payload.played_at,
        summary_md=payload.summary_md,
        gm_notes_md=payload.gm_notes_md if gm else "",
        highlights=payload.highlights,
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return RecapResponse.model_validate(row)
