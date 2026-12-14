"""FastAPI router for the Multi-System TTRPG Campaign Hub (WP01-WP05)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import httpx
from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from auth_discord import (
    is_public_edge_request,
    verify_bot_guild_membership,
    build_discord_authorize_url,
    clear_session_cookie,
    discord_oauth_configured,
    exchange_discord_code,
    get_current_user,
    get_optional_user,
    set_session_cookie,
    upsert_user,
)
from database import DEFAULT_DB_PATH, get_db
from hub_models import (
    Campaign,
    CampaignCharacter,
    CampaignCreate,
    CampaignLore,
    CampaignMember,
    CampaignMemberResponse,
    CampaignResponse,
    CampaignUpdate,
    CharacterCreate,
    CharacterResponse,
    CharacterUpdate,
    DevLoginRequest,
    HubUser,
    LoreCreate,
    LoreResponse,
    LoreUpdate,
    RollLog,
    RollRequest,
    RollResponse,
    SYSTEM_IDS,
    UserResponse,
    new_id,
    utcnow,
)
from models import Hero, Party
from systems import (
    default_avatar_legends_state,
    default_dnd5e_state,
    default_dolmenwood_state,
    default_shadowdark_state,
    default_sw_d6_state,
    default_sw_ffg_state,
    flip_destiny_pool,
    parse_draw_steel_hero,
    parse_oggdude_character_xml,
    roll_avatar_legends,
    roll_dnd_5e,
    roll_dolmenwood,
    roll_draw_steel_power,
    roll_shadowdark,
    roll_sw_d6,
    roll_sw_ffg_pool,
    torch_status,
    update_torch_state,
)
from lifecycle_router import lifecycle_router
from scheduling_router import scheduling_router



router = APIRouter()

MESHY_MINIS_DIR = Path(os.getenv("MESHY_MINIS_DIR", "/mnt/storage/3d-prints/meshy-miniatures"))
_OAUTH_STATES: Dict[str, str] = {}


# =============================================================================
# WebSocket Live Broadcast Manager (per campaign)
# =============================================================================

class CampaignConnectionManager:
    def __init__(self) -> None:
        self._rooms: Dict[str, Set[WebSocket]] = {}

    async def connect(self, campaign_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._rooms.setdefault(campaign_id, set()).add(ws)

    def disconnect(self, campaign_id: str, ws: WebSocket) -> None:
        room = self._rooms.get(campaign_id)
        if room:
            room.discard(ws)
            if not room:
                self._rooms.pop(campaign_id, None)

    async def broadcast(self, campaign_id: str, event: Dict[str, Any]) -> None:
        room = list(self._rooms.get(campaign_id, set()))
        dead: List[WebSocket] = []
        for ws in room:
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(campaign_id, ws)


ws_manager = CampaignConnectionManager()


def _schedule_broadcast(campaign_id: str, event: Dict[str, Any]) -> None:
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(ws_manager.broadcast(campaign_id, event))
    except RuntimeError:
        pass


# =============================================================================
# Helpers
# =============================================================================

def _default_state_for_system(system_id: str) -> Dict[str, Any]:
    if system_id == "sw-ffg":
        return default_sw_ffg_state()
    if system_id == "sw-d6":
        return default_sw_d6_state()
    if system_id == "shadowdark":
        return default_shadowdark_state()
    if system_id == "dolmenwood":
        return default_dolmenwood_state()
    if system_id == "avatar-legends":
        return default_avatar_legends_state()
    if system_id == "dnd-5e":
        return default_dnd5e_state()
    return {"hero_tokens": 0, "victories": 0}


def _get_campaign_or_404(db: Session, campaign_id: str) -> Campaign:
    camp = db.query(Campaign).filter(Campaign.id == campaign_id, Campaign.is_deleted == False).first()
    if not camp:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
    return camp


def _get_member_role(db: Session, campaign_id: str, discord_id: Optional[str]) -> Optional[str]:
    if not discord_id:
        return None
    mem = (
        db.query(CampaignMember)
        .filter(CampaignMember.campaign_id == campaign_id, CampaignMember.discord_id == discord_id)
        .first()
    )
    return mem.role if mem else None


def _ensure_campaign_member(db: Session, campaign_id: str, user: HubUser) -> CampaignMember:
    """Trusted friend group: auto-enroll authenticated users as players on campaign access if not already listed."""
    mem = (
        db.query(CampaignMember)
        .filter(CampaignMember.campaign_id == campaign_id, CampaignMember.discord_id == user.discord_id)
        .first()
    )
    if not mem:
        mem = CampaignMember(campaign_id=campaign_id, discord_id=user.discord_id, role="player", joined_at=utcnow())
        db.add(mem)
        db.commit()
        db.refresh(mem)
    return mem


def _campaign_to_response(db: Session, camp: Campaign, viewer_discord_id: Optional[str]) -> CampaignResponse:
    char_count = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.campaign_id == camp.id, CampaignCharacter.is_deleted == False)
        .count()
    )
    mem_count = db.query(CampaignMember).filter(CampaignMember.campaign_id == camp.id).count()
    role = _get_member_role(db, camp.id, viewer_discord_id)
    state = dict(camp.state_json or {})
    if camp.system_id == "shadowdark":
        state["torch_live"] = torch_status(state)
    return CampaignResponse(
        id=camp.id,
        name=camp.name,
        system_id=camp.system_id,
        description=camp.description,
        banner_url=camp.banner_url,
        discord_webhook_url=camp.discord_webhook_url,
        invite_code=camp.invite_code,
        state_json=state,
        created_by=camp.created_by,
        created_at=camp.created_at,
        updated_at=camp.updated_at,
        my_role=role,
        character_count=char_count,
        member_count=mem_count,
    )


def _sqlite_db_path_from_session(db: Session) -> str:
    bind = db.get_bind()
    url = str(bind.url)
    if url.startswith("sqlite:///"):
        candidate = url.replace("sqlite:///", "", 1)
        if candidate and candidate != ":memory:" and os.path.exists(candidate):
            try:
                c = sqlite3.connect(candidate)
                has_tbl = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='compendium_entries'").fetchone()
                c.close()
                if has_tbl:
                    return candidate
            except Exception:
                pass
    return str(DEFAULT_DB_PATH)


def bootstrap_legacy_draw_steel_campaign(db: Session) -> None:
    """Idempotently migrate existing Draw Steel Party/Heroes into a live Draw Steel Campaign."""
    existing = db.query(Campaign).filter(Campaign.id == "sovereign-vanguard-draw-steel").first()
    if existing:
        return

    legacy_party = db.query(Party).filter(Party.is_deleted == False).first()
    if not legacy_party:
        return

    # Create default owner record if absent
    owner = upsert_user(db, discord_id="owner-owen", username="owen", display_name="Owen")
    camp = Campaign(
        id="sovereign-vanguard-draw-steel",
        name=legacy_party.name or "The Sovereign Vanguard",
        system_id="draw-steel",
        description=legacy_party.description or "Draw Steel party synced from Forge Steel.",
        invite_code="DRAWSTL1",
        state_json={"hero_tokens": 2, "victories": 0, "legacy_party_id": legacy_party.id},
        created_by=owner.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(camp)
    db.add(CampaignMember(campaign_id=camp.id, discord_id=owner.discord_id, role="gm", joined_at=utcnow()))

    heroes = db.query(Hero).filter(Hero.party_id == legacy_party.id, Hero.is_deleted == False).all()
    for h in heroes:
        db.add(
            CampaignCharacter(
                id=f"ds-{h.id}",
                campaign_id=camp.id,
                system_id="draw-steel",
                name=h.name,
                player_name=getattr(h, "player_name", None) or getattr(h, "owner_name", None) or "Party",
                summary_json={
                    "ancestry": getattr(h, "ancestry", "") or "",
                    "class": getattr(h, "hero_class", "") or getattr(h, "character_class", "") or "",
                    "career": getattr(h, "career", "") or "",
                    "level": getattr(h, "level", 1) or 1,
                },
                sheet_json=getattr(h, "raw_forgesteel_json", None) or {
                    "name": h.name,
                    "ancestry": getattr(h, "ancestry", ""),
                    "class": getattr(h, "hero_class", "") or getattr(h, "character_class", ""),
                    "level": getattr(h, "level", 1) or 1,
                    "stats": getattr(h, "stats", None) or getattr(h, "stats_json", None) or {},
                    "abilities": getattr(h, "abilities", None) or getattr(h, "abilities_json", None) or [],
                },
                updated_by=owner.discord_id,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    db.commit()


# =============================================================================
# Auth Routes (Discord OAuth2 + Local Dev Login)
# =============================================================================

@router.get("/api/auth/me", tags=["Auth"])
def auth_me(request: Request, user: Optional[HubUser] = Depends(get_optional_user)):
    return {
        "authenticated": user is not None,
        "discord_oauth_configured": discord_oauth_configured(),
        "public_discord_only": is_public_edge_request(request),
        "user": UserResponse.model_validate(user).model_dump() if user else None,
    }


@router.get("/api/auth/discord/login", tags=["Auth"])
def discord_login(request: Request, next_url: str = "/"):
    if not discord_oauth_configured():
        raise HTTPException(
            status_code=503,
            detail="Discord OAuth2 credentials (DISCORD_CLIENT_ID / DISCORD_CLIENT_SECRET) are not set yet. Use Quick Friend Login on LAN/Tailscale.",
        )
    state = secrets.token_urlsafe(24)
    _OAUTH_STATES[state] = next_url
    redirect_uri = os.getenv("DISCORD_REDIRECT_URI") or str(request.url_for("discord_callback"))
    return RedirectResponse(url=build_discord_authorize_url(redirect_uri=redirect_uri, state=state))


@router.get("/api/auth/discord/callback", name="discord_callback", tags=["Auth"])
async def discord_callback(request: Request, code: str, state: str = "", db: Session = Depends(get_db)):
    next_url = _OAUTH_STATES.pop(state, "/")
    redirect_uri = os.getenv("DISCORD_REDIRECT_URI") or str(request.url_for("discord_callback"))
    profile = await exchange_discord_code(code=code, redirect_uri=redirect_uri)
    discord_id = str(profile["id"])
    if is_public_edge_request(request) and not await verify_bot_guild_membership(discord_id, db):
        raise HTTPException(
            status_code=403,
            detail="Access restricted to members of authorized Forge Platinum Discord servers.",
        )
    username = profile.get("username") or discord_id
    display_name = profile.get("global_name") or username
    avatar_hash = profile.get("avatar")
    avatar_url = f"https://cdn.discordapp.com/avatars/{discord_id}/{avatar_hash}.png?size=128" if avatar_hash else None
    user = upsert_user(db, discord_id=discord_id, username=username, display_name=display_name, avatar_url=avatar_url)
    if discord_id == "181215414229925888":
        for camp in db.query(Campaign).all():
            exists = db.query(CampaignMember).filter(
                CampaignMember.campaign_id == camp.id,
                CampaignMember.discord_id == user.discord_id,
            ).first()
            if not exists:
                db.add(CampaignMember(campaign_id=camp.id, discord_id=user.discord_id, role="gm"))
        db.commit()
    resp = RedirectResponse(url=next_url)
    set_session_cookie(resp, discord_id, request)
    return resp


@router.post("/api/auth/dev-login", response_model=UserResponse, tags=["Auth"])
def dev_login(payload: DevLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    """Quick local/Tailscale friend sign-in (disabled on public Cloudflare edge)."""
    if is_public_edge_request(request):
        raise HTTPException(status_code=403, detail="Quick Friend Sign-In is disabled on the public web. Use Sign in with Discord.")
    user = upsert_user(
        db,
        discord_id=payload.discord_id.strip(),
        username=payload.username.strip(),
        display_name=(payload.display_name or payload.username).strip(),
        avatar_url=payload.avatar_url,
    )
    set_session_cookie(response, user.discord_id, request)
    return user


@router.post("/api/auth/logout", tags=["Auth"])
def logout(response: Response):
    clear_session_cookie(response)
    return {"status": "logged_out"}


# =============================================================================
# Campaign & Multi-GM Routes
# =============================================================================

@router.get("/api/campaigns", response_model=List[CampaignResponse], tags=["Campaigns"])
def list_campaigns(
    system_id: Optional[str] = Query(None),
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    q = db.query(Campaign).filter(Campaign.is_deleted == False)
    if system_id:
        q = q.filter(Campaign.system_id == system_id)
    camps = q.order_by(Campaign.updated_at.desc()).all()
    viewer = user.discord_id if user else None
    return [_campaign_to_response(db, c, viewer) for c in camps]


@router.post("/api/campaigns", response_model=CampaignResponse, status_code=201, tags=["Campaigns"])
def create_campaign(
    payload: CampaignCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = Campaign(
        id=new_id("camp-"),
        name=payload.name,
        system_id=payload.system_id,
        description=payload.description,
        banner_url=payload.banner_url,
        discord_webhook_url=payload.discord_webhook_url,
        state_json=_default_state_for_system(payload.system_id),
        created_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(camp)
    db.flush()
    # Creator becomes GM for this specific campaign
    db.add(CampaignMember(campaign_id=camp.id, discord_id=user.discord_id, role="gm", joined_at=utcnow()))
    db.commit()
    db.refresh(camp)
    return _campaign_to_response(db, camp, user.discord_id)


@router.get("/api/campaigns/{campaign_id}", response_model=CampaignResponse, tags=["Campaigns"])
def get_campaign(
    campaign_id: str,
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    return _campaign_to_response(db, camp, user.discord_id if user else None)


@router.put("/api/campaigns/{campaign_id}", response_model=CampaignResponse, tags=["Campaigns"])
def update_campaign(
    campaign_id: str,
    payload: CampaignUpdate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    role = _get_member_role(db, campaign_id, user.discord_id)
    if role != "gm":
        raise HTTPException(status_code=403, detail="Only a GM of this campaign can edit campaign settings.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(camp, field, val)
    camp.updated_at = utcnow()
    db.commit()
    db.refresh(camp)
    return _campaign_to_response(db, camp, user.discord_id)


@router.post("/api/campaigns/join/{invite_code}", response_model=CampaignResponse, tags=["Campaigns"])
def join_campaign_by_code(
    invite_code: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = db.query(Campaign).filter(Campaign.invite_code == invite_code.upper(), Campaign.is_deleted == False).first()
    if not camp:
        raise HTTPException(status_code=404, detail="Invalid invite code.")
    _ensure_campaign_member(db, camp.id, user)
    return _campaign_to_response(db, camp, user.discord_id)


@router.get("/api/campaigns/{campaign_id}/members", response_model=List[CampaignMemberResponse], tags=["Campaigns"])
def list_campaign_members(campaign_id: str, db: Session = Depends(get_db)):
    _get_campaign_or_404(db, campaign_id)
    rows = (
        db.query(CampaignMember, HubUser)
        .join(HubUser, CampaignMember.discord_id == HubUser.discord_id)
        .filter(CampaignMember.campaign_id == campaign_id)
        .all()
    )
    return [
        CampaignMemberResponse(
            discord_id=u.discord_id,
            username=u.username,
            display_name=u.display_name,
            avatar_url=u.avatar_url,
            role=m.role,
        )
        for m, u in rows
    ]


@router.put("/api/campaigns/{campaign_id}/members/{target_discord_id}/role", tags=["Campaigns"])
def set_member_role(
    campaign_id: str,
    target_discord_id: str,
    role: str = Body(..., embed=True),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if role not in ("gm", "player"):
        raise HTTPException(status_code=400, detail="Role must be 'gm' or 'player'.")
    _get_campaign_or_404(db, campaign_id)
    caller_role = _get_member_role(db, campaign_id, user.discord_id)
    if caller_role != "gm":
        raise HTTPException(status_code=403, detail="Only a GM of this campaign can change member roles.")
    mem = (
        db.query(CampaignMember)
        .filter(CampaignMember.campaign_id == campaign_id, CampaignMember.discord_id == target_discord_id)
        .first()
    )
    if not mem:
        raise HTTPException(status_code=404, detail="Member not found in this campaign.")
    mem.role = role
    db.commit()
    return {"campaign_id": campaign_id, "discord_id": target_discord_id, "role": role}


# =============================================================================
# Open Collaborative Character Sheets (No per-user write lockouts!)
# =============================================================================

@router.get("/api/campaigns/{campaign_id}/characters", response_model=List[CharacterResponse], tags=["Characters"])
def list_characters(campaign_id: str, db: Session = Depends(get_db)):
    _get_campaign_or_404(db, campaign_id)
    return (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.campaign_id == campaign_id, CampaignCharacter.is_deleted == False)
        .order_by(CampaignCharacter.name.asc())
        .all()
    )


@router.post("/api/campaigns/{campaign_id}/characters", response_model=CharacterResponse, status_code=201, tags=["Characters"])
def create_character(
    campaign_id: str,
    payload: CharacterCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    _ensure_campaign_member(db, campaign_id, user)
    char = CampaignCharacter(
        id=new_id("char-"),
        campaign_id=camp.id,
        system_id=camp.system_id,
        name=payload.name,
        player_discord_id=payload.player_discord_id or user.discord_id,
        player_name=payload.player_name or user.display_name,
        portrait_url=payload.portrait_url,
        mini_model_path=payload.mini_model_path,
        summary_json=payload.summary_json,
        sheet_json=payload.sheet_json,
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(char)
    db.commit()
    db.refresh(char)
    _schedule_broadcast(campaign_id, {"type": "character_updated", "character_id": char.id, "updated_by": user.display_name})
    return char


@router.put("/api/campaigns/{campaign_id}/characters/{char_id}", response_model=CharacterResponse, tags=["Characters"])
def update_character(
    campaign_id: str,
    char_id: str,
    payload: CharacterUpdate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Open collaborative editing: any authenticated campaign member can edit any sheet, tracked via updated_by."""
    _get_campaign_or_404(db, campaign_id)
    _ensure_campaign_member(db, campaign_id, user)
    char = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.id == char_id, CampaignCharacter.campaign_id == campaign_id, CampaignCharacter.is_deleted == False)
        .first()
    )
    if not char:
        raise HTTPException(status_code=404, detail="Character not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(char, field, val)
    char.updated_by = user.discord_id
    char.updated_at = utcnow()
    db.commit()
    db.refresh(char)
    _schedule_broadcast(campaign_id, {"type": "character_updated", "character_id": char.id, "updated_by": user.display_name})
    return char


@router.delete("/api/campaigns/{campaign_id}/characters/{char_id}", status_code=204, tags=["Characters"])
def delete_character(
    campaign_id: str,
    char_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_campaign_or_404(db, campaign_id)
    _ensure_campaign_member(db, campaign_id, user)
    char = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.id == char_id, CampaignCharacter.campaign_id == campaign_id, CampaignCharacter.is_deleted == False)
        .first()
    )
    if not char:
        raise HTTPException(status_code=404, detail="Character not found.")
    char.is_deleted = True
    char.updated_by = user.discord_id
    char.updated_at = utcnow()
    db.commit()
    return None


@router.post("/api/campaigns/{campaign_id}/characters/import", response_model=CharacterResponse, status_code=201, tags=["Characters"])
def import_character(
    campaign_id: str,
    format: str = Body(..., description="ds-hero | oggdude-xml | json"),
    content: Any = Body(...),
    player_name: Optional[str] = Body(None),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    _ensure_campaign_member(db, campaign_id, user)
    if format == "ds-hero":
        raw = json.loads(content) if isinstance(content, str) else content
        parsed = parse_draw_steel_hero(raw)
    elif format == "oggdude-xml":
        if not isinstance(content, str):
            raise HTTPException(status_code=400, detail="oggdude-xml requires XML text string.")
        parsed = parse_oggdude_character_xml(content)
    else:
        raw = json.loads(content) if isinstance(content, str) else content
        parsed = {
            "name": raw.get("name") or "Imported Character",
            "summary_json": raw.get("summary_json") or {},
            "sheet_json": raw,
        }

    char = CampaignCharacter(
        id=new_id("char-"),
        campaign_id=camp.id,
        system_id=camp.system_id,
        name=parsed["name"],
        player_discord_id=user.discord_id,
        player_name=player_name or user.display_name,
        summary_json=parsed["summary_json"],
        sheet_json=parsed["sheet_json"],
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(char)
    db.commit()
    db.refresh(char)
    return char


# =============================================================================
# Campaign Lore Wiki (Per-Campaign GM-Only Isolation)
# =============================================================================

@router.get("/api/campaigns/{campaign_id}/lore", response_model=List[LoreResponse], tags=["Lore"])
def list_lore(
    campaign_id: str,
    category: Optional[str] = Query(None),
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _get_campaign_or_404(db, campaign_id)
    role = _get_member_role(db, campaign_id, user.discord_id if user else None)
    q = db.query(CampaignLore).filter(CampaignLore.campaign_id == campaign_id, CampaignLore.is_deleted == False)
    if role != "gm":
        q = q.filter(CampaignLore.gm_only == False)
    if category:
        q = q.filter(CampaignLore.category == category)
    return q.order_by(CampaignLore.updated_at.desc()).all()


@router.post("/api/campaigns/{campaign_id}/lore", response_model=LoreResponse, status_code=201, tags=["Lore"])
def create_lore(
    campaign_id: str,
    payload: LoreCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_campaign_or_404(db, campaign_id)
    mem = _ensure_campaign_member(db, campaign_id, user)
    if payload.gm_only and mem.role != "gm":
        raise HTTPException(status_code=403, detail="Only a GM of this campaign can create GM-only lore.")
    entry = CampaignLore(
        id=new_id("lore-"),
        campaign_id=campaign_id,
        category=payload.category,
        title=payload.title,
        markdown_body=payload.markdown_body,
        gm_only=payload.gm_only,
        tags_json=payload.tags_json,
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.put("/api/campaigns/{campaign_id}/lore/{lore_id}", response_model=LoreResponse, tags=["Lore"])
def update_lore(
    campaign_id: str,
    lore_id: str,
    payload: LoreUpdate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_campaign_or_404(db, campaign_id)
    mem = _ensure_campaign_member(db, campaign_id, user)
    entry = (
        db.query(CampaignLore)
        .filter(CampaignLore.id == lore_id, CampaignLore.campaign_id == campaign_id, CampaignLore.is_deleted == False)
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Lore entry not found.")
    if (entry.gm_only or payload.gm_only) and mem.role != "gm":
        raise HTTPException(status_code=403, detail="Only a GM of this campaign can edit GM-only lore.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(entry, field, val)
    entry.updated_by = user.discord_id
    entry.updated_at = utcnow()
    db.commit()
    db.refresh(entry)
    return entry



OBSIDIAN_CAMPAIGNS_DIR = Path(os.getenv("OBSIDIAN_CAMPAIGNS_DIR", "/home/owen/vaults/Owen_Knowledge_Graph/Wiki/Campaigns"))


@router.post("/api/campaigns/{campaign_id}/lore/sync-obsidian", tags=["Lore"])
def sync_lore_to_obsidian(
    campaign_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export campaign lore entries to Obsidian Markdown files under Wiki/Campaigns/<slug>/."""
    camp = _get_campaign_or_404(db, campaign_id)
    role = _get_member_role(db, campaign_id, user.discord_id)
    q = db.query(CampaignLore).filter(CampaignLore.campaign_id == campaign_id, CampaignLore.is_deleted == False)
    if role != "gm":
        q = q.filter(CampaignLore.gm_only == False)
    entries = q.order_by(CampaignLore.category.asc(), CampaignLore.title.asc()).all()

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", camp.name).strip("_") or camp.id
    out_dir = OBSIDIAN_CAMPAIGNS_DIR / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    written = []
    for e in entries:
        fname = re.sub(r"[^a-zA-Z0-9 _-]+", "", e.title).strip().replace(" ", "_") or e.id
        fpath = out_dir / f"{e.category}_{fname}.md"
        tags = ["ttrpg", camp.system_id, e.category] + (["gm-only"] if e.gm_only else [])
        md = (
            f"---\n"
            f"type: campaign_lore\n"
            f"campaign: \"{camp.name}\"\n"
            f"system_id: {camp.system_id}\n"
            f"category: {e.category}\n"
            f"gm_only: {str(bool(e.gm_only)).lower()}\n"
            f"tags: [{', '.join(tags)}]\n"
            f"---\n\n"
            f"# {e.title}\n\n"
            f"{e.markdown_body}\n"
        )
        fpath.write_text(md, encoding="utf-8")
        written.append(str(fpath))

    return {"campaign_id": camp.id, "directory": str(out_dir), "exported_count": len(written), "files": written}


# =============================================================================
# Native System Dice Roller, Destiny Pool & Shadowdark Torch Timer
# =============================================================================

@router.get("/api/campaigns/{campaign_id}/rolls", response_model=List[RollResponse], tags=["Dice"])
def list_rolls(
    campaign_id: str,
    limit: int = Query(30, ge=1, le=200),
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _get_campaign_or_404(db, campaign_id)
    role = _get_member_role(db, campaign_id, user.discord_id if user else None)
    q = db.query(RollLog).filter(RollLog.campaign_id == campaign_id)
    if role != "gm":
        q = q.filter(RollLog.gm_only == False)
    return q.order_by(RollLog.created_at.desc()).limit(limit).all()


@router.post("/api/campaigns/{campaign_id}/roll", response_model=RollResponse, status_code=201, tags=["Dice"])
async def execute_roll(
    campaign_id: str,
    payload: RollRequest,
    user: Optional[HubUser] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    if payload.gm_only:
        role = _get_member_role(db, campaign_id, user.discord_id if user else None)
        if role != "gm":
            raise HTTPException(status_code=403, detail="Only a GM of this campaign can make hidden GM rolls.")
    p = payload.params or {}
    if camp.system_id == "draw-steel":
        res = roll_draw_steel_power(
            modifier=int(p.get("modifier", 0) or 0),
            edges=int(p.get("edges", 0) or 0),
            banes=int(p.get("banes", 0) or 0),
        )
        expr = payload.expression or f"2d10{int(p.get('modifier', 0) or 0):+d}"
    elif camp.system_id == "sw-ffg":
        pool = p.get("pool") if isinstance(p.get("pool"), dict) else p
        res = roll_sw_ffg_pool(pool)
        expr = payload.expression or json.dumps(res["pool"])
    elif camp.system_id == "sw-d6":
        code = payload.expression or str(p.get("code") or "3D")
        diff = int(p["difficulty"]) if p.get("difficulty") not in (None, "") else None
        res = roll_sw_d6(
            code=code,
            difficulty=diff,
            multiple_actions=int(p.get("multiple_actions", 1) or 1),
            force_point=bool(p.get("force_point", False)),
            character_point=bool(p.get("character_point", False)),
        )
        expr = res["code"]
    elif camp.system_id == "dolmenwood":
        mode = str(p.get("mode", "d20"))
        tgt = int(p["target"]) if p.get("target") not in (None, "") else None
        res = roll_dolmenwood(mode=mode, modifier=int(p.get("modifier", 0) or 0), target=tgt)
        expr = payload.expression or f"{mode}({int(p.get('modifier', 0) or 0):+d})"
    elif camp.system_id == "avatar-legends":
        stat_name = str(p.get("stat_name") or "Passion")
        stat_val = int(p.get("stat_value", 0) or 0)
        fwd = int(p.get("forward", 0) or 0)
        res = roll_avatar_legends(stat_name=stat_name, stat_value=stat_val, forward=fwd)
        expr = payload.expression or f"2d6+{stat_name}({stat_val:+d})"
    elif camp.system_id == "shadowdark":
        expr = payload.expression or str(p.get("expression") or "1d20")
        res = roll_shadowdark(expression=expr, mode=str(p.get("mode", "normal")))
    else:
        expr = payload.expression or str(p.get("expression") or "1d20")
        res = roll_dnd_5e(expression=expr, mode=str(p.get("mode", "normal")))

    entry = RollLog(
        id=new_id("roll-"),
        campaign_id=camp.id,
        character_id=payload.character_id,
        discord_id=user.discord_id if user else None,
        username=user.display_name if user else "Party Member",
        system_id=camp.system_id,
        label=payload.label or f"{camp.system_id} roll",
        expression=expr,
        gm_only=bool(payload.gm_only),
        result_json=res,
        created_at=utcnow(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    out = RollResponse.model_validate(entry)
    if not entry.gm_only:
        await ws_manager.broadcast(camp.id, {"type": "roll", "roll": out.model_dump(mode="json")})

    # Optional Discord webhook mirroring (never mirror GM-secret rolls)
    if camp.discord_webhook_url and not entry.gm_only:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(
                    camp.discord_webhook_url,
                    json={"content": f"**[{camp.name}] {entry.username}** rolled **{entry.label}**: {res.get('summary', '')}"},
                )
        except Exception:
            pass
    return out


@router.post("/api/campaigns/{campaign_id}/sw-ffg/destiny/flip", tags=["Star Wars FFG"])
async def sw_ffg_flip_destiny(
    campaign_id: str,
    direction: str = Body(..., embed=True),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    if camp.system_id != "sw-ffg":
        raise HTTPException(status_code=400, detail="Destiny Pool is only available for FFG Star Wars campaigns.")
    try:
        camp.state_json = flip_destiny_pool(camp.state_json or {}, direction)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    flag_modified(camp, "state_json")
    camp.updated_at = utcnow()
    db.commit()
    await ws_manager.broadcast(camp.id, {"type": "destiny_updated", "destiny_pool": camp.state_json["destiny_pool"], "by": user.display_name})
    return {"campaign_id": camp.id, "destiny_pool": camp.state_json["destiny_pool"]}


@router.post("/api/campaigns/{campaign_id}/shadowdark/torch", tags=["Shadowdark"])
async def shadowdark_torch_action(
    campaign_id: str,
    action: str = Body(..., embed=True),
    holder: str = Body("", embed=True),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _get_campaign_or_404(db, campaign_id)
    if camp.system_id != "shadowdark":
        raise HTTPException(status_code=400, detail="Torch Timer is only available for Shadowdark campaigns.")
    try:
        camp.state_json = update_torch_state(camp.state_json or {}, action=action, holder=holder or user.display_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    flag_modified(camp, "state_json")
    camp.updated_at = utcnow()
    db.commit()
    live = torch_status(camp.state_json)
    await ws_manager.broadcast(camp.id, {"type": "torch_updated", "torch": live, "by": user.display_name})
    return {"campaign_id": camp.id, "torch": live}


# =============================================================================
# Compendium FTS5 Search (Strictly System-Scoped — Zero Cross-System Leakage)
# =============================================================================

@router.get("/api/compendium/stats", tags=["Compendium"])
def compendium_stats(db: Session = Depends(get_db)):
    db_path = _sqlite_db_path_from_session(db)
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT system_id, entry_type, COUNT(*) FROM compendium_entries GROUP BY system_id, entry_type ORDER BY system_id, COUNT(*) DESC"
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()
    by_system: Dict[str, Dict[str, int]] = {}
    totals: Dict[str, int] = {}
    for sys_id, etype, cnt in rows:
        by_system.setdefault(sys_id, {})[etype] = cnt
        totals[sys_id] = totals.get(sys_id, 0) + cnt
    return {"totals": totals, "grand_total": sum(totals.values()), "by_system": by_system}


@router.get("/api/compendium/search", tags=["Compendium"])
def compendium_search(
    system_id: str = Query(..., description="One of: draw-steel, sw-ffg, dnd-5e, shadowdark"),
    q: str = Query("", description="Full-text search query"),
    entry_type: Optional[str] = Query(None),
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    if system_id not in SYSTEM_IDS:
        raise HTTPException(status_code=400, detail=f"Unknown system_id '{system_id}'.")
    db_path = _sqlite_db_path_from_session(db)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        q_clean = q.strip()
        if q_clean:
            # Safe FTS5 prefix tokens
            tokens = [t.replace('"', "") for t in q_clean.split() if t.strip()]
            fts_query = " ".join(f'"{t}"*' for t in tokens)
            sql = """
                SELECT e.id, e.system_id, e.entry_type, e.name, e.sourcebook, e.summary
                FROM compendium_fts f
                JOIN compendium_entries e ON e.id = f.entry_id
                WHERE compendium_fts MATCH ? AND e.system_id = ?
            """
            params: List[Any] = [fts_query, system_id]
            if entry_type:
                sql += " AND e.entry_type = ?"
                params.append(entry_type)
            sql += " ORDER BY bm25(compendium_fts) LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
        else:
            sql = "SELECT id, system_id, entry_type, name, sourcebook, summary FROM compendium_entries WHERE system_id = ?"
            params = [system_id]
            if entry_type:
                sql += " AND entry_type = ?"
                params.append(entry_type)
            sql += " ORDER BY name ASC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
        return {"system_id": system_id, "query": q_clean, "count": len(rows), "results": [dict(r) for r in rows]}
    except sqlite3.OperationalError as e:
        return {"system_id": system_id, "query": q, "count": 0, "results": [], "note": str(e)}
    finally:
        conn.close()


@router.get("/api/compendium/entry/{entry_id:path}", tags=["Compendium"])
def compendium_entry(entry_id: str, db: Session = Depends(get_db)):
    db_path = _sqlite_db_path_from_session(db)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT id, system_id, entry_type, name, sourcebook, summary, body_json FROM compendium_entries WHERE id = ?",
            (entry_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Compendium entry not found.")
        out = dict(row)
        out["body"] = json.loads(out.pop("body_json"))
        return out
    finally:
        conn.close()


# =============================================================================
# Meshy 3D Miniatures Library Endpoint
# =============================================================================

@router.get("/api/minis", tags=["Meshy 3D Minis"])
def list_meshy_minis():
    if not MESHY_MINIS_DIR.exists():
        return {"directory": str(MESHY_MINIS_DIR), "count": 0, "files": []}
    allowed = {".glb", ".gltf", ".stl", ".3mf", ".obj", ".png", ".jpg", ".webp"}
    files = []
    for p in sorted(MESHY_MINIS_DIR.rglob("*")):
        if p.is_file() and p.suffix.lower() in allowed:
            rel = str(p.relative_to(MESHY_MINIS_DIR))
            files.append({
                "name": p.stem,
                "filename": p.name,
                "ext": p.suffix.lower(),
                "relative_path": rel,
                "size_bytes": p.stat().st_size,
                "url": f"/api/minis/file/{rel}",
            })
    return {"directory": str(MESHY_MINIS_DIR), "count": len(files), "files": files}


@router.get("/api/minis/file/{rel_path:path}", tags=["Meshy 3D Minis"])
def serve_meshy_mini(rel_path: str):
    target = (MESHY_MINIS_DIR / rel_path).resolve()
    if not str(target).startswith(str(MESHY_MINIS_DIR.resolve())) or not target.is_file():
        raise HTTPException(status_code=404, detail="Miniature asset not found.")
    return FileResponse(target)


# =============================================================================
# Live WebSocket Endpoint
# =============================================================================

@router.websocket("/ws/campaigns/{campaign_id}")
async def campaign_ws(websocket: WebSocket, campaign_id: str):
    await ws_manager.connect(campaign_id, websocket)
    try:
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(campaign_id, websocket)


router.include_router(lifecycle_router)

router.include_router(scheduling_router)
