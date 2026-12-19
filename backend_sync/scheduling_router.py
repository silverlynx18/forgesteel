"""Symbiotic Session Scheduler (When2Meet/LettuceMeet + Google Calendar .ics + Discord Polls) & Unfiltered System Character Pool."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from auth_discord import get_current_user, get_optional_user
from database import get_db
from hub_models import (
    AvailabilitySubmit,
    Campaign,
    CampaignCharacter,
    CampaignMember,
    CharacterCreate,
    CharacterResponse,
    ConfirmPollRequest,
    HubUser,
    IcsImportRequest,
    SYSTEM_IDS,
    ScheduleAvailability,
    SchedulePoll,
    SchedulePollCreate,
    ScheduleVote,
    VoteSubmit,
    new_id,
    utcnow,
)
from systems import parse_draw_steel_hero, parse_oggdude_character_xml

scheduling_router = APIRouter()

IMPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "imports")
os.makedirs(IMPORTS_DIR, exist_ok=True)


def _camp_or_404(db: Session, campaign_id: str) -> Campaign:
    c = db.query(Campaign).filter(Campaign.id == campaign_id, Campaign.is_deleted == False).first()
    if not c:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
    return c


def _gm_ids_for_campaign(db: Session, campaign_id: str) -> set[str]:
    rows = db.query(CampaignMember).filter(CampaignMember.campaign_id == campaign_id, CampaignMember.role == "gm").all()
    return {r.discord_id for r in rows}


def _parse_slot_dt(slot: str) -> Optional[datetime]:
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(slot.strip()[:19], fmt)
        except ValueError:
            continue
    return None


def _google_calendar_add_url(
    title: str,
    slot: str,
    duration_minutes: int,
    details: str = "",
    attendee_emails: Optional[List[str]] = None,
) -> str:
    dt = _parse_slot_dt(slot)
    if not dt:
        return "https://calendar.google.com/calendar/r/eventedit"
    end_dt = dt + timedelta(minutes=duration_minutes)
    dates = f"{dt.strftime('%Y%m%dT%H%M%S')}/{end_dt.strftime('%Y%m%dT%H%M%S')}"
    url = (
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
        f"&text={quote(title)}&dates={dates}&details={quote(details)}"
    )
    for em in (attendee_emails or []):
        em_clean = (em or "").strip()
        if em_clean and "@" in em_clean:
            url += f"&add={quote(em_clean)}"
    return url


def _member_display_names(db: Session, discord_ids: List[str]) -> Dict[str, str]:
    if not discord_ids:
        return {}
    users = db.query(HubUser).filter(HubUser.discord_id.in_(discord_ids)).all()
    return {u.discord_id: u.display_name for u in users}


def _resolve_targeted_invitees(db: Session, camp: Campaign, poll: SchedulePoll, winning_slot: str) -> Dict[str, Any]:
    """Return ONLY campaign members who voted (or marked available) for the finalized slot."""
    members = db.query(CampaignMember).filter(CampaignMember.campaign_id == camp.id).all()
    member_map = {m.discord_id: m for m in members}
    name_map = _member_display_names(db, list(member_map.keys()))
    member_emails: Dict[str, str] = dict((camp.state_json or {}).get("member_emails") or {})

    slot_votes = (
        db.query(ScheduleVote)
        .filter(ScheduleVote.poll_id == poll.id, ScheduleVote.slot == winning_slot)
        .all()
    )
    voted_ids = {v.discord_id for v in slot_votes}
    vote_names = {v.discord_id: v.display_name for v in slot_votes if v.display_name}

    if not voted_ids:
        avails = db.query(ScheduleAvailability).filter(ScheduleAvailability.poll_id == poll.id).all()
        for a in avails:
            if winning_slot in (a.available_slots_json or []):
                voted_ids.add(a.discord_id)
                if a.display_name:
                    vote_names[a.discord_id] = a.display_name

    # Strict intersection: MUST be BOTH in the campaign AND voted/available for the finalized slot
    eligible_ids = [did for did in voted_ids if did in member_map]
    recipients = []
    for did in sorted(eligible_ids):
        recipients.append({
            "discord_id": did,
            "display_name": name_map.get(did) or vote_names.get(did) or did,
            "email": member_emails.get(did, ""),
            "dm_sent": False,
        })
    return {
        "recipients": recipients,
        "excluded_non_members": sorted(did for did in voted_ids if did not in member_map),
        "excluded_non_voters": sorted(did for did in member_map if did not in voted_ids),
    }


async def _send_discord_dm(bot_token: str, discord_user_id: str, content: str) -> bool:
    """Send a targeted Discord DM to a single numeric Discord user ID."""
    if not bot_token or not discord_user_id or not str(discord_user_id).isdigit():
        return False
    headers = {"Authorization": f"Bot {bot_token}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            ch_res = await client.post(
                "https://discord.com/api/v10/users/@me/channels",
                headers=headers,
                json={"recipient_id": str(discord_user_id)},
            )
            if ch_res.status_code not in (200, 201):
                return False
            ch_id = ch_res.json().get("id")
            if not ch_id:
                return False
            msg_res = await client.post(
                f"https://discord.com/api/v10/channels/{ch_id}/messages",
                headers=headers,
                json={"content": content},
            )
            return msg_res.status_code in (200, 201)
    except Exception:
        return False


def _parse_ics_busy_ranges(ics_text: str) -> List[tuple[datetime, datetime]]:
    """Lightweight RFC 5545 VEVENT busy-range parser (zero external deps)."""
    ranges: List[tuple[datetime, datetime]] = []
    # Unfold folded ICS lines
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text or "")
    events = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.S)
    for ev in events:
        m_start = re.search(r"DTSTART(?:;[^:]*)?:(\d{8}(?:T\d{6}Z?)?)", ev)
        m_end = re.search(r"DTEND(?:;[^:]*)?:(\d{8}(?:T\d{6}Z?)?)", ev)
        if not m_start:
            continue
        s_raw = m_start.group(1)
        e_raw = m_end.group(1) if m_end else s_raw
        try:
            if "T" in s_raw:
                s_dt = datetime.strptime(s_raw.rstrip("Z"), "%Y%m%dT%H%M%S")
            else:
                s_dt = datetime.strptime(s_raw, "%Y%m%d")
            if "T" in e_raw:
                e_dt = datetime.strptime(e_raw.rstrip("Z"), "%Y%m%dT%H%M%S")
            else:
                e_dt = datetime.strptime(e_raw, "%Y%m%d") + timedelta(days=1)
            ranges.append((s_dt, e_dt))
        except ValueError:
            continue
    return ranges


def _compute_poll_heatmap(db: Session, poll: SchedulePoll) -> Dict[str, Any]:
    avails = db.query(ScheduleAvailability).filter(ScheduleAvailability.poll_id == poll.id).all()
    votes = db.query(ScheduleVote).filter(ScheduleVote.poll_id == poll.id).all()
    gm_ids = _gm_ids_for_campaign(db, poll.campaign_id)

    slot_map: Dict[str, Dict[str, Any]] = {}
    for s in (poll.slots_json or []):
        slot_map[s] = {"slot": s, "count": 0, "gm_available": False, "players": [], "votes": 0, "voters": []}

    for a in avails:
        for s in (a.available_slots_json or []):
            if s not in slot_map:
                slot_map[s] = {"slot": s, "count": 0, "gm_available": False, "players": [], "votes": 0, "voters": []}
            slot_map[s]["count"] += 1
            slot_map[s]["players"].append(a.display_name)
            if a.discord_id in gm_ids:
                slot_map[s]["gm_available"] = True

    for v in votes:
        if v.slot in slot_map:
            slot_map[v.slot]["votes"] += 1
            slot_map[v.slot]["voters"].append(v.display_name)

    ranked = sorted(
        slot_map.values(),
        key=lambda x: (1 if x["gm_available"] else 0, x["count"], x["votes"]),
        reverse=True,
    )
    top_slots = [r for r in ranked if r["count"] > 0][:5] or ranked[:5]
    return {
        "poll": {
            "id": poll.id,
            "campaign_id": poll.campaign_id,
            "title": poll.title,
            "timezone_name": poll.timezone_name,
            "duration_minutes": poll.duration_minutes,
            "min_players": poll.min_players,
            "slots_json": poll.slots_json or [],
            "vote_options_json": poll.vote_options_json or [],
            "status": poll.status,
            "confirmed_slot": poll.confirmed_slot,
            "discord_channel_id": poll.discord_channel_id,
            "notes": poll.notes,
            "google_calendar_url": _google_calendar_add_url(
                poll.title, poll.confirmed_slot, poll.duration_minutes, poll.notes
            ) if poll.confirmed_slot else None,
        },
        "respondents": [
            {"discord_id": a.discord_id, "display_name": a.display_name, "available_slots": a.available_slots_json or []}
            for a in avails
        ],
        "heatmap": list(slot_map.values()),
        "top_slots": top_slots,
    }


# =============================================================================
# Unfiltered System Character Pool (West Marches / System-First View)
# =============================================================================

def _ensure_system_pool_campaign(db: Session, system_id: str, creator_id: Optional[str]) -> Campaign:
    """Returns or creates the default West Marches / Unfiltered Pool campaign for a system."""
    invite = f"POOL-{system_id.upper().replace('-', '')[:8]}"
    camp = db.query(Campaign).filter(Campaign.invite_code == invite, Campaign.is_deleted == False).first()
    if camp:
        return camp
    # Also match any active system pool campaign (even if its invite_code differs)
    active_sys = db.query(Campaign).filter(Campaign.system_id == system_id, Campaign.is_deleted == False).all()
    for c in active_sys:
        if (c.state_json or {}).get("is_system_pool") or "Unfiltered Character Pool" in (c.name or ""):
            return c
    # Avoid UNIQUE invite_code collision with soft-deleted legacy pool rows
    if db.query(Campaign).filter(Campaign.invite_code == invite).first():
        invite = f"{invite[:10]}-{new_id('')[:4].upper()}"
    camp = Campaign(
        id=new_id("camp-"),
        name=f"{system_id.replace('-', ' ').title()} — Unfiltered Character Pool (West Marches)",
        system_id=system_id,
        description="Shared unfiltered character pool for West Marches / multi-campaign play.",
        invite_code=invite,
        state_json={"is_system_pool": True},
        created_by=creator_id or "owen-gm",
        created_at=utcnow(),
        updated_at=utcnow(),
        is_deleted=False,
    )
    db.add(camp)
    db.flush()
    for gm_id in ("owen-gm", "friend-finn", "friend-will"):
        if db.query(HubUser).filter(HubUser.discord_id == gm_id).first():
            exists = db.query(CampaignMember).filter(CampaignMember.campaign_id == camp.id, CampaignMember.discord_id == gm_id).first()
            if not exists:
                db.add(CampaignMember(id=new_id("mem-"), campaign_id=camp.id, discord_id=gm_id, role="gm", joined_at=utcnow()))
    db.commit()
    db.refresh(camp)
    return camp


@scheduling_router.get("/api/characters", tags=["Character Pool"])
def list_all_characters(
    system_id: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Unfiltered character pool across all campaigns (optionally scoped by system_id or search query)."""
    qry = db.query(CampaignCharacter).filter(CampaignCharacter.is_deleted == False)
    if system_id:
        qry = qry.filter(CampaignCharacter.system_id == system_id)
    rows = qry.order_by(CampaignCharacter.updated_at.desc(), CampaignCharacter.name.asc()).all()
    camps = {c.id: c.name for c in db.query(Campaign).filter(Campaign.is_deleted == False).all()}
    ql = (q or "").strip().lower()
    out = []
    for ch in rows:
        if ql and ql not in (ch.name or "").lower() and ql not in (ch.player_name or "").lower():
            continue
        item = CharacterResponse.model_validate(ch).model_dump(mode="json")
        item["campaign_name"] = camps.get(ch.campaign_id, "Unassigned Pool")
        out.append(item)
    return out


@scheduling_router.post("/api/systems/{system_id}/characters", response_model=CharacterResponse, status_code=201, tags=["Character Pool"])
def create_pool_character(
    system_id: str,
    payload: CharacterCreate,
    campaign_id: Optional[str] = Query(None),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if system_id not in SYSTEM_IDS:
        raise HTTPException(status_code=400, detail=f"Unsupported system_id '{system_id}'.")
    if campaign_id:
        camp = _camp_or_404(db, campaign_id)
    else:
        camp = _ensure_system_pool_campaign(db, system_id, user.discord_id)
    ch = CampaignCharacter(
        id=new_id("char-"),
        campaign_id=camp.id,
        system_id=system_id,
        name=payload.name,
        player_discord_id=payload.player_discord_id or user.discord_id,
        player_name=payload.player_name or user.display_name,
        portrait_url=payload.portrait_url,
        mini_model_path=payload.mini_model_path,
        summary_json=payload.summary_json or {},
        sheet_json=payload.sheet_json or {},
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return ch


@scheduling_router.post("/api/systems/{system_id}/upload-sheet", status_code=201, tags=["Character Pool"])
async def upload_character_sheet_file(
    system_id: str,
    file: UploadFile = File(...),
    player_name: Optional[str] = Query(None),
    campaign_id: Optional[str] = Query(None),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a .pdf, .ds-hero, .xml, or .json character sheet straight into the unfiltered pool (or campaign)."""
    if system_id not in SYSTEM_IDS:
        raise HTTPException(status_code=400, detail=f"Unsupported system_id '{system_id}'.")
    camp = _camp_or_404(db, campaign_id) if campaign_id else _ensure_system_pool_campaign(db, system_id, user.discord_id)

    raw_bytes = await file.read()
    fname = os.path.basename(file.filename or "sheet.bin")
    safe_name = re.sub(r"[^a-zA-Z0-9._ -]+", "_", fname)
    dest_path = os.path.join(IMPORTS_DIR, f"{new_id()}_{safe_name}")
    with open(dest_path, "wb") as f:
        f.write(raw_bytes)

    char_name = os.path.splitext(fname)[0].strip() or "Imported Character"
    summary: Dict[str, Any] = {"source_file": fname}
    sheet: Dict[str, Any] = {"imported_file_path": dest_path, "original_filename": fname}

    low = fname.lower()
    if low.endswith(".ds-hero") or low.endswith(".json"):
        try:
            import json
            parsed_raw = json.loads(raw_bytes.decode("utf-8", errors="ignore"))
            if system_id == "draw-steel" and isinstance(parsed_raw, dict):
                p = parse_draw_steel_hero(parsed_raw)
                char_name = p.get("name") or char_name
                summary.update(p.get("summary") or {})
                if any(k in parsed_raw for k in ("settingIDs", "ancestry", "class", "state")):
                    sheet = dict(parsed_raw)
                    sheet["_imported_file_path"] = dest_path
                    sheet["_original_filename"] = fname
                else:
                    sheet["raw_json"] = parsed_raw
            else:
                sheet["raw_json"] = parsed_raw
        except Exception:
            pass
    elif low.endswith(".xml"):
        try:
            p = parse_oggdude_character_xml(raw_bytes.decode("utf-8", errors="ignore"))
            char_name = p.get("name") or char_name
            summary.update(p.get("summary") or {})
            sheet["parsed_xml"] = p
        except Exception:
            pass
    elif low.endswith(".pdf"):
        summary["format"] = "PDF Character Sheet"
        summary["file_size_mb"] = round(len(raw_bytes) / (1024 * 1024), 2)

    ch = CampaignCharacter(
        id=new_id("char-"),
        campaign_id=camp.id,
        system_id=system_id,
        name=char_name,
        player_discord_id=user.discord_id,
        player_name=player_name or user.display_name,
        summary_json=summary,
        sheet_json=sheet,
        updated_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return CharacterResponse.model_validate(ch)


# =============================================================================
# Symbiotic Session Scheduling (When2Meet + Google Calendar .ics + Discord Vote)
# =============================================================================

@scheduling_router.get("/api/campaigns/{campaign_id}/polls", tags=["Scheduling"])
def list_polls(campaign_id: str, db: Session = Depends(get_db)):
    _camp_or_404(db, campaign_id)
    polls = db.query(SchedulePoll).filter(SchedulePoll.campaign_id == campaign_id).order_by(SchedulePoll.created_at.desc()).all()
    return [_compute_poll_heatmap(db, p) for p in polls]


@scheduling_router.post("/api/campaigns/{campaign_id}/polls", status_code=201, tags=["Scheduling"])
def create_poll(
    campaign_id: str,
    payload: SchedulePollCreate,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    slots = payload.slots_json
    if not slots:
        # Default next 5 days at 18:00, 19:00, 20:00
        base = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(days=1)
        slots = [
            (base + timedelta(days=d)).replace(hour=h).strftime("%Y-%m-%dT%H:%M")
            for d in range(5)
            for h in (18, 19, 20)
        ]
    poll = SchedulePoll(
        id=new_id("poll-"),
        campaign_id=campaign_id,
        title=payload.title,
        timezone_name=payload.timezone_name,
        duration_minutes=payload.duration_minutes,
        min_players=payload.min_players,
        slots_json=slots,
        vote_options_json=[],
        status="collecting",
        discord_channel_id=payload.discord_channel_id,
        notes=payload.notes,
        created_by=user.discord_id,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(poll)
    db.commit()
    db.refresh(poll)
    return _compute_poll_heatmap(db, poll)


@scheduling_router.put("/api/campaigns/{campaign_id}/polls/{poll_id}/availability", tags=["Scheduling"])
def submit_availability(
    campaign_id: str,
    poll_id: str,
    payload: AvailabilitySubmit,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    poll = db.query(SchedulePoll).filter(SchedulePoll.id == poll_id, SchedulePoll.campaign_id == campaign_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Schedule poll not found.")
    row = (
        db.query(ScheduleAvailability)
        .filter(ScheduleAvailability.poll_id == poll.id, ScheduleAvailability.discord_id == user.discord_id)
        .first()
    )
    valid = [s for s in payload.available_slots if s in (poll.slots_json or [])]
    if not row:
        row = ScheduleAvailability(
            id=new_id("avl-"),
            poll_id=poll.id,
            discord_id=user.discord_id,
            display_name=user.display_name,
            available_slots_json=valid,
            updated_at=utcnow(),
        )
        db.add(row)
    else:
        row.display_name = user.display_name
        row.available_slots_json = valid
        flag_modified(row, "available_slots_json")
        row.updated_at = utcnow()
    db.commit()
    return _compute_poll_heatmap(db, poll)


@scheduling_router.post("/api/campaigns/{campaign_id}/polls/{poll_id}/import-ics", tags=["Scheduling"])
async def import_google_calendar_ics(
    campaign_id: str,
    payload: IcsImportRequest,
    poll_id: str,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fetch user's Google Calendar private .ics URL (or pasted .ics text) and auto-fill non-conflicting slots."""
    _camp_or_404(db, campaign_id)
    poll = db.query(SchedulePoll).filter(SchedulePoll.id == poll_id, SchedulePoll.campaign_id == campaign_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Schedule poll not found.")

    ics_raw = payload.ics_text or ""
    if payload.ics_url and not ics_raw:
        if not payload.ics_url.startswith(("https://", "http://")):
            raise HTTPException(status_code=400, detail="ics_url must start with https:// or http://")
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(payload.ics_url)
            if resp.status_code >= 400:
                raise HTTPException(status_code=400, detail=f"Failed to fetch .ics feed (HTTP {resp.status_code}).")
            ics_raw = resp.text

    busy = _parse_ics_busy_ranges(ics_raw)
    free_slots: List[str] = []
    busy_slots: List[str] = []
    dur = timedelta(minutes=poll.duration_minutes)

    for s in (poll.slots_json or []):
        dt = _parse_slot_dt(s)
        if not dt:
            continue
        end_dt = dt + dur
        conflict = any(dt < b_end and end_dt > b_start for (b_start, b_end) in busy)
        if conflict:
            busy_slots.append(s)
        else:
            free_slots.append(s)

    row = (
        db.query(ScheduleAvailability)
        .filter(ScheduleAvailability.poll_id == poll.id, ScheduleAvailability.discord_id == user.discord_id)
        .first()
    )
    if not row:
        row = ScheduleAvailability(
            id=new_id("avl-"),
            poll_id=poll.id,
            discord_id=user.discord_id,
            display_name=user.display_name,
            available_slots_json=free_slots,
            updated_at=utcnow(),
        )
        db.add(row)
    else:
        row.available_slots_json = free_slots
        flag_modified(row, "available_slots_json")
        row.updated_at = utcnow()
    db.commit()
    res = _compute_poll_heatmap(db, poll)
    res["ics_import"] = {"busy_events_parsed": len(busy), "free_slots_filled": len(free_slots), "busy_slots_skipped": len(busy_slots)}
    return res


@scheduling_router.post("/api/campaigns/{campaign_id}/polls/{poll_id}/post-discord-vote", tags=["Scheduling"])
async def post_top_times_to_discord(
    campaign_id: str,
    poll_id: str,
    body: Dict[str, Any] = Body(default={}),
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Promote top overlapping slots to voting phase and post a Discord Poll (via Bot Token) or rich Webhook embed."""
    camp = _camp_or_404(db, campaign_id)
    poll = db.query(SchedulePoll).filter(SchedulePoll.id == poll_id, SchedulePoll.campaign_id == campaign_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Schedule poll not found.")

    hm = _compute_poll_heatmap(db, poll)
    top = hm["top_slots"][:4]
    poll.vote_options_json = [t["slot"] for t in top]
    poll.status = "voting"
    flag_modified(poll, "vote_options_json")
    poll.updated_at = utcnow()
    db.commit()

    emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]
    lines = [
        f"**📅 {camp.name} — Vote on Next Session Time ({poll.title})**",
        f"Duration: {poll.duration_minutes} min | Timezone: `{poll.timezone_name}`",
        "",
    ]
    for idx, t in enumerate(top):
        gm_tag = " ✅ GM free" if t["gm_available"] else " ⚠️ GM unavailable"
        who = ", ".join(t["players"]) if t["players"] else "No responses yet"
        lines.append(f"{emojis[idx]} **`{t['slot']}`** — {t['count']} available ({who}){gm_tag}")
    lines.append("\nReact or vote in the Hub to lock the winning time!")
    content = "\n".join(lines)

    discord_delivery = "hub_only"
    bot_token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    channel_id = body.get("discord_channel_id") or poll.discord_channel_id or os.getenv("DISCORD_DEFAULT_CHANNEL_ID", "").strip()
    webhook_url = body.get("discord_webhook_url") or camp.discord_webhook_url

    if bot_token and channel_id and top:
        # Native Discord Poll API!
        poll_payload = {
            "content": f"📅 **{camp.name}** — Availability is in! Vote on the best time:",
            "poll": {
                "question": {"text": f"{poll.title} ({poll.duration_minutes}m)"},
                "answers": [
                    {"poll_media": {"text": f"{t['slot']} ({t['count']} free)"[:55]}}
                    for t in top
                ],
                "duration": 48,
                "allow_multiselect": True,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    f"https://discord.com/api/v10/channels/{channel_id}/messages",
                    headers={"Authorization": f"Bot {bot_token}"},
                    json=poll_payload,
                )
                if r.status_code < 300:
                    poll.discord_message_id = r.json().get("id")
                    db.commit()
                    discord_delivery = "native_discord_poll"
        except Exception:
            discord_delivery = "discord_bot_error"
    elif webhook_url:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(webhook_url, json={"content": content})
                if r.status_code < 300:
                    discord_delivery = "discord_webhook"
        except Exception:
            discord_delivery = "discord_webhook_error"

    out = _compute_poll_heatmap(db, poll)
    out["discord_delivery"] = discord_delivery
    out["discord_preview"] = content
    return out


@scheduling_router.post("/api/campaigns/{campaign_id}/polls/{poll_id}/vote", tags=["Scheduling"])
def cast_vote(
    campaign_id: str,
    poll_id: str,
    payload: VoteSubmit,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _camp_or_404(db, campaign_id)
    poll = db.query(SchedulePoll).filter(SchedulePoll.id == poll_id, SchedulePoll.campaign_id == campaign_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Schedule poll not found.")
    existing = (
        db.query(ScheduleVote)
        .filter(ScheduleVote.poll_id == poll.id, ScheduleVote.discord_id == user.discord_id, ScheduleVote.slot == payload.slot)
        .first()
    )
    if existing:
        db.delete(existing)
    else:
        db.add(
            ScheduleVote(
                id=new_id("vot-"),
                poll_id=poll.id,
                discord_id=user.discord_id,
                display_name=user.display_name,
                slot=payload.slot,
                created_at=utcnow(),
            )
        )
    db.commit()
    return _compute_poll_heatmap(db, poll)


@scheduling_router.post("/api/campaigns/{campaign_id}/polls/{poll_id}/confirm", tags=["Scheduling"])
async def confirm_poll_slot(
    campaign_id: str,
    poll_id: str,
    payload: ConfirmPollRequest,
    user: HubUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camp = _camp_or_404(db, campaign_id)
    poll = db.query(SchedulePoll).filter(SchedulePoll.id == poll_id, SchedulePoll.campaign_id == campaign_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Schedule poll not found.")

    poll.confirmed_slot = payload.slot
    poll.status = "confirmed"
    poll.updated_at = utcnow()

    st = dict(camp.state_json or {})
    charter = dict(st.get("charter") or {})
    charter["next_session"] = f"{payload.slot} ({poll.timezone_name}) — {poll.title}"
    st["charter"] = charter
    camp.state_json = st
    flag_modified(camp, "state_json")
    db.commit()

    targeting = _resolve_targeted_invitees(db, camp, poll, payload.slot)
    recipients = targeting["recipients"]
    attendee_emails = [r["email"] for r in recipients if r.get("email")]
    gcal_url = _google_calendar_add_url(
        f"{camp.name}: {poll.title}",
        payload.slot,
        poll.duration_minutes,
        poll.notes,
        attendee_emails=attendee_emails,
    )

    # Targeted Discord DMs ONLY to campaign members who voted for the finalized slot
    bot_token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    if bot_token and recipients:
        dm_text = (
            f"✅ **{camp.name} — Session Finalized!**\n"
            f"🕒 `{payload.slot}` ({poll.timezone_name}, {poll.duration_minutes} min)\n"
            f"📆 [Add to your Google Calendar]({gcal_url})"
        )
        for rec in recipients:
            rec["dm_sent"] = await _send_discord_dm(bot_token, rec["discord_id"], dm_text)

    st = dict(camp.state_json or {})
    confirmed_invites = dict(st.get("confirmed_invites") or {})
    confirmed_invites[poll.id] = {
        "slot": payload.slot,
        "recipients": recipients,
        "google_calendar_url": gcal_url,
    }
    st["confirmed_invites"] = confirmed_invites
    camp.state_json = st
    flag_modified(camp, "state_json")
    db.commit()

    out = _compute_poll_heatmap(db, poll)
    out["google_calendar_url"] = gcal_url
    out["targeted_recipients"] = recipients
    out["excluded_non_voters_count"] = len(targeting["excluded_non_voters"])
    out["excluded_non_members_count"] = len(targeting["excluded_non_members"])
    out["invite_ics_url"] = f"/api/campaigns/{campaign_id}/polls/{poll.id}/invite.ics"
    return out


@scheduling_router.get("/api/campaigns/{campaign_id}/member-emails", tags=["Scheduling"])
def get_member_calendar_emails(campaign_id: str, db: Session = Depends(get_db)):
    camp = _camp_or_404(db, campaign_id)
    members = db.query(CampaignMember).filter(CampaignMember.campaign_id == campaign_id).all()
    name_map = _member_display_names(db, [m.discord_id for m in members])
    emails = dict((camp.state_json or {}).get("member_emails") or {})
    return [
        {
            "discord_id": m.discord_id,
            "display_name": name_map.get(m.discord_id, m.discord_id),
            "role": m.role,
            "email": emails.get(m.discord_id, ""),
        }
        for m in members
    ]


@scheduling_router.put("/api/campaigns/{campaign_id}/members/{discord_id}/calendar-email", tags=["Scheduling"])
def set_member_calendar_email(
    campaign_id: str,
    discord_id: str,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
):
    camp = _camp_or_404(db, campaign_id)
    member = (
        db.query(CampaignMember)
        .filter(CampaignMember.campaign_id == campaign_id, CampaignMember.discord_id == discord_id)
        .first()
    )
    if not member:
        raise HTTPException(status_code=404, detail="Campaign member not found.")
    email = str(payload.get("email") or "").strip()
    st = dict(camp.state_json or {})
    emails = dict(st.get("member_emails") or {})
    emails[discord_id] = email
    st["member_emails"] = emails
    camp.state_json = st
    flag_modified(camp, "state_json")
    db.commit()
    name_map = _member_display_names(db, [discord_id])
    return {"discord_id": discord_id, "display_name": name_map.get(discord_id, discord_id), "email": email}


@scheduling_router.get("/api/campaigns/{campaign_id}/polls/{poll_id}/invite.ics", tags=["Scheduling"])
def targeted_poll_invite_ics(campaign_id: str, poll_id: str, db: Session = Depends(get_db)):
    """Download a targeted RFC 5545 .ics invite with ATTENDEE lines ONLY for voted campaign members."""
    camp = _camp_or_404(db, campaign_id)
    poll = db.query(SchedulePoll).filter(SchedulePoll.id == poll_id, SchedulePoll.campaign_id == campaign_id).first()
    if not poll or not poll.confirmed_slot:
        raise HTTPException(status_code=404, detail="Confirmed poll not found.")
    dt = _parse_slot_dt(poll.confirmed_slot)
    if not dt:
        raise HTTPException(status_code=400, detail="Invalid confirmed slot timestamp.")
    end_dt = dt + timedelta(minutes=poll.duration_minutes)
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    targeting = _resolve_targeted_invitees(db, camp, poll, poll.confirmed_slot)

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ForgeSteel Multi-System TTRPG Hub//EN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{poll.id}@forgesteel.local",
        f"DTSTAMP:{now_stamp}",
        f"DTSTART:{dt.strftime('%Y%m%dT%H%M%S')}",
        f"DTEND:{end_dt.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:{camp.name}: {poll.title}",
        f"DESCRIPTION:{(poll.notes or 'Confirmed TTRPG session').replace(chr(10), ' ')}",
    ]
    for rec in targeting["recipients"]:
        if rec.get("email"):
            lines.append(f"ATTENDEE;CN={rec['display_name']};RSVP=TRUE:mailto:{rec['email']}")
    lines.extend(["END:VEVENT", "END:VCALENDAR"])
    return Response(
        content="\r\n".join(lines) + "\r\n",
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="{poll.id}-invite.ics"'},
    )


@scheduling_router.get("/api/campaigns/{campaign_id}/calendar.ics", tags=["Scheduling"])
def campaign_ics_feed(campaign_id: str, db: Session = Depends(get_db)):
    """Live RFC 5545 iCalendar feed of confirmed sessions — subscribe once in Google Calendar."""
    camp = _camp_or_404(db, campaign_id)
    confirmed = (
        db.query(SchedulePoll)
        .filter(SchedulePoll.campaign_id == campaign_id, SchedulePoll.status == "confirmed", SchedulePoll.confirmed_slot.isnot(None))
        .all()
    )
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ForgeSteel Multi-System TTRPG Hub//EN",
        f"X-WR-CALNAME:{camp.name}",
    ]
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for p in confirmed:
        dt = _parse_slot_dt(p.confirmed_slot or "")
        if not dt:
            continue
        end_dt = dt + timedelta(minutes=p.duration_minutes)
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{p.id}@forgesteel.local",
            f"DTSTAMP:{now_stamp}",
            f"DTSTART:{dt.strftime('%Y%m%dT%H%M%S')}",
            f"DTEND:{end_dt.strftime('%Y%m%dT%H%M%S')}",
            f"SUMMARY:{camp.name}: {p.title}",
            f"DESCRIPTION:{(p.notes or 'Confirmed TTRPG session').replace(chr(10), ' ')}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return Response(content="\r\n".join(lines) + "\r\n", media_type="text/calendar")
