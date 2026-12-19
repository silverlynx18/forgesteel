"""FastAPI application for Forge Steel central hero and retainer database.

Exposes RESTful endpoints for:
- Heroes management with Draw Steel characteristics and stamina tracking
- Shared Retainer roster with attack rolls, abilities, and independent stat blocks
- Party roster composition and multi-hero retainer associations
- Bidirectional offline synchronization with conflict resolution
"""

from __future__ import annotations
from contextlib import asynccontextmanager
from typing import List, Optional
from datetime import datetime

from fastapi import FastAPI, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

import sys
import os
_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from database import get_db, init_db
from models import (
    Party,
    Hero,
    Retainer,
    HeroRetainerAssignment,
    PartyCreate,
    PartyUpdate,
    PartyResponse,
    PartyRosterResponse,
    HeroCreate,
    HeroUpdate,
    HeroResponse,
    RetainerCreate,
    RetainerUpdate,
    RetainerResponse,
    HeroRetainerAssignmentCreate,
    HeroRetainerAssignmentResponse,
    PartyResourceResponse,
    PartyResourceSeed,
    ResourceDelta,
    ResourceTransfer,
    SyncRequest,
    SyncResponse,
    utc_now,
)
from sync_service import SyncService
import resource_pool as resource_pool_service
from pathlib import Path
from fastapi.staticfiles import StaticFiles
import hub_models  # noqa: F401 - register ORM tables
from hub_router import router as hub_router, bootstrap_legacy_draw_steel_campaign
from database import SessionLocal


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    init_db()
    db = SessionLocal()
    try:
        bootstrap_legacy_draw_steel_campaign(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Forge Platinum — Multi-System TTRPG Campaign Hub",
    description="Central database extension for Forge Steel supporting shared party retainers, multi-hero association, and offline sync.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def enforce_public_discord_session(request: Request, call_next):
    """On public Cloudflare edge, require a valid Discord server-member session for /api/* routes."""
    from auth_discord import is_public_edge_request, verify_session
    from hub_models import HubUser

    path = request.url.path
    if is_public_edge_request(request) and path.startswith("/api/"):
        allowed_public = (
            path == "/api/health"
            or path == "/api/auth/me"
            or path == "/api/auth/discord/login"
            or path == "/api/auth/discord/callback"
            or path == "/api/auth/logout"
            or path.endswith("/calendar.ics")
        )
        if not allowed_public:
            discord_id = verify_session(request.cookies.get("fs_hub_session"))
            if not discord_id:
                return JSONResponse(status_code=401, content={"detail": "Sign in with Discord required."})
            db_dep = app.dependency_overrides.get(get_db, get_db)
            db_gen = db_dep()
            db = next(db_gen)
            try:
                member = db.query(HubUser).filter(HubUser.discord_id == discord_id).first()
                if not member:
                    return JSONResponse(status_code=403, content={"detail": "Discord server membership required."})
            finally:
                try:
                    next(db_gen)
                except StopIteration:
                    pass
    return await call_next(request)

# Enable CORS for browser local client integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


from fastapi.responses import HTMLResponse, RedirectResponse

@app.get("/api/health", tags=["Health"])
@app.get("/health", tags=["Health"])
def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "forgesteel-central-db",
        "timestamp": utc_now().isoformat(),
    }


@app.get("/", response_class=HTMLResponse, tags=["Web UI"])
def serve_native_forgesteel():
    dist_index = Path(__file__).resolve().parent.parent / "dist" / "index.html"
    if dist_index.exists():
        return HTMLResponse(content=dist_index.read_text(encoding="utf-8"))
    ui_path = Path(__file__).resolve().parent / "hub_ui.html"
    return HTMLResponse(content=ui_path.read_text(encoding="utf-8"))

@app.get("/legacy-hub", response_class=HTMLResponse, tags=["Web UI"])
def serve_legacy_hub():
    ui_path = Path(__file__).resolve().parent / "hub_ui.html"
    return HTMLResponse(content=ui_path.read_text(encoding="utf-8"))


@app.get("/manifest.webmanifest", include_in_schema=False)
def serve_pwa_manifest():
    mpath = Path(__file__).resolve().parent.parent / "dist" / "manifest.webmanifest"
    if mpath.exists():
        return JSONResponse(content=__import__("json").loads(mpath.read_text(encoding="utf-8")), media_type="application/manifest+json")
    raise HTTPException(status_code=404, detail="Manifest not found")

@app.get("/forgesteel", include_in_schema=False)
@app.get("/forgesteel/", include_in_schema=False)
def redirect_old_forgesteel_root():
    return RedirectResponse(url="/", status_code=302)

@app.get("/legacy-dashboard", response_class=HTMLResponse, tags=["Web UI"])
def serve_forgesteel_dashboard(db: Session = Depends(get_db)):
    party = db.query(Party).filter(Party.name == "The Sovereign Vanguard").first()
    heroes = db.query(Hero).filter(Hero.is_deleted == False).all()
    retainers = db.query(Retainer).filter(Retainer.is_deleted == False).all()
    assignments = db.query(HeroRetainerAssignment).all()

    # Map hero assignments
    hero_ret_map = {}
    for a in assignments:
        hero_ret_map.setdefault(a.hero_id, []).append(a.retainer_id)

    heroes_html = ""
    for h in heroes:
        assigned_ret_ids = hero_ret_map.get(h.id, [])
        assigned_rets = [r.name for r in retainers if r.id in assigned_ret_ids]
        assigned_str = ", ".join(assigned_rets) if assigned_rets else "None"

        st = h.stats or {}
        heroes_html += f'''
        <div style="background: #141b2d; border: 1px solid #23314d; border-radius: 12px; padding: 20px; box-shadow: 0 4px 12px rgba(0,0,0,0.25);">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px;">
                <div>
                    <h3 style="font-size: 18px; font-weight: 700; color: #fff;">{h.name}</h3>
                    <div style="font-size: 12px; color: #94a3b8;">Level {h.level} {h.ancestry} {h.hero_class} &bull; Player: <strong>@{h.user_id}</strong></div>
                </div>
                <span style="background: rgba(59,130,246,0.15); border: 1px solid #3b82f6; color: #93c5fd; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">{h.victories} Victories</span>
            </div>

            <div style="display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; margin: 14px 0; text-align: center;">
                <div style="background: rgba(255,255,255,0.04); padding: 6px; border-radius: 6px;"><div style="font-size:10px; color:#94a3b8;">MGT</div><div style="font-weight:700; color:#fff;">+{st.get('might', 0)}</div></div>
                <div style="background: rgba(255,255,255,0.04); padding: 6px; border-radius: 6px;"><div style="font-size:10px; color:#94a3b8;">AGI</div><div style="font-weight:700; color:#fff;">+{st.get('agility', 0)}</div></div>
                <div style="background: rgba(255,255,255,0.04); padding: 6px; border-radius: 6px;"><div style="font-size:10px; color:#94a3b8;">REA</div><div style="font-weight:700; color:#fff;">+{st.get('reason', 0)}</div></div>
                <div style="background: rgba(255,255,255,0.04); padding: 6px; border-radius: 6px;"><div style="font-size:10px; color:#94a3b8;">INT</div><div style="font-weight:700; color:#fff;">+{st.get('intuition', 0)}</div></div>
                <div style="background: rgba(255,255,255,0.04); padding: 6px; border-radius: 6px;"><div style="font-size:10px; color:#94a3b8;">PRE</div><div style="font-weight:700; color:#fff;">+{st.get('presence', 0)}</div></div>
            </div>

            <div style="display: flex; gap: 10px; font-size: 12px; margin-bottom: 12px;">
                <span style="color: #34d399; font-weight: 600;"><i class="fa-solid fa-heart"></i> Stamina: {h.stamina_current} / {h.stamina_max}</span>
                <span style="color: #38bdf8; font-weight: 600;"><i class="fa-solid fa-shield-halved"></i> Recoveries: {h.recoveries_current} / {h.recoveries_max}</span>
                <span style="color: #fbbf24;"><i class="fa-solid fa-person-running"></i> Speed: {h.speed}</span>
            </div>

            <div style="background: rgba(0,0,0,0.25); padding: 8px 12px; border-radius: 6px; font-size: 11px;">
                <span style="color: #94a3b8;">Accompanying Retainers:</span> <strong style="color: #c4b5fd;">{assigned_str}</strong>
            </div>
        </div>
        '''

    retainers_html = ""
    for r in retainers:
        st = r.stats or {}
        abils = r.abilities or []
        abil_items = "".join([f'<div style="font-size:11px; margin-top:4px;"><strong style="color:#fbbf24;">{a.get("name")}:</strong> <span style="color:#94a3b8;">{a.get("effect")}</span></div>' for a in abils])

        retainers_html += f'''
        <div style="background: #141b2d; border: 1px solid #23314d; border-radius: 12px; padding: 20px; box-shadow: 0 4px 12px rgba(0,0,0,0.25);">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px;">
                <div>
                    <h3 style="font-size: 17px; font-weight: 700; color: #fff;">{r.name}</h3>
                    <div style="font-size: 12px; color: #94a3b8;">Level {r.level} {r.retainer_type} &bull; Shared Party Retainer</div>
                </div>
                <span style="background: rgba(139,92,246,0.15); border: 1px solid #8b5cf6; color: #c4b5fd; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">Independent Stat Block</span>
            </div>

            <div style="display: flex; gap: 12px; font-size: 12px; margin: 10px 0;">
                <span style="color: #34d399; font-weight: 600;"><i class="fa-solid fa-heart"></i> Stamina: {r.stamina_current} / {r.stamina_max}</span>
                <span style="color: #38bdf8; font-weight: 600;"><i class="fa-solid fa-shield-halved"></i> Recoveries: {r.recoveries_current} / {r.recoveries_max}</span>
            </div>

            <div style="background: rgba(0,0,0,0.3); border-radius: 8px; padding: 10px; margin-top: 10px;">
                <div style="font-size: 10px; text-transform: uppercase; color: #94a3b8; margin-bottom: 4px;">Signature Retainer Abilities:</div>
                {abil_items}
            </div>
        </div>
        '''

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Forge Steel — Draw Steel Campaign Sync & Retainers</title>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }}
        body {{ background: #0a0f1d; color: #f8fafc; min-height: 100vh; padding: 24px; }}
        .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #23314d; padding-bottom: 18px; margin-bottom: 24px; flex-wrap: wrap; gap: 16px; }}
        .logo-wrap {{ display: flex; align-items: center; gap: 14px; }}
        .logo-icon {{ width: 44px; height: 44px; background: linear-gradient(135deg, #6366f1, #a855f7); border-radius: 10px; display: flex; align-items: center; justify-content: center; font-size: 22px; color: #fff; }}
        .badge-live {{ display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); border-radius: 20px; font-size: 12px; font-weight: 600; color: #34d399; }}
        .section-title {{ font-size: 16px; font-weight: 700; color: #fff; margin-bottom: 14px; display: flex; align-items: center; gap: 8px; }}
        .section-title i {{ color: #818cf8; }}
        .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 20px; margin-bottom: 28px; }}
    </style>
</head>
<body>
    <header class="header">
        <div class="logo-wrap">
            <div class="logo-icon"><i class="fa-solid fa-dice-d20"></i></div>
            <div>
                <h1 style="font-size: 22px; font-weight: 700;">Forge Steel &bull; Draw Steel Campaign Sync</h1>
                <p style="font-size: 13px; color: #94a3b8;">Party Roster &bull; Shared Independent Retainers &bull; Offline Bidirectional Sync Engine</p>
            </div>
        </div>
        <div style="display: flex; gap: 12px; align-items: center;">
            <span class="badge-live">Node B Sync Live (:8093)</span>
            <a href="/docs" target="_blank" style="color: #38bdf8; font-size: 13px; text-decoration: none;"><i class="fa-solid fa-code"></i> FastAPI /docs</a>
        </div>
    </header>

    <div style="background: #111728; border: 1px solid #23314d; border-radius: 12px; padding: 18px; margin-bottom: 24px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
        <div>
            <span style="font-size: 11px; font-weight: 700; color: #818cf8; text-transform: uppercase;">Active Campaign Party:</span>
            <h2 style="font-size: 20px; font-weight: 800; color: #fff; margin-top: 2px;">{party.name if party else 'The Sovereign Vanguard'}</h2>
            <p style="font-size: 12px; color: #94a3b8; margin-top: 4px;">{party.description if party else 'Campaign Roster'}</p>
        </div>
        <div style="text-align: right; font-size: 12px; color: #94a3b8;">
            <span style="color: #34d399; font-weight: 700;"><i class="fa-solid fa-arrows-rotate"></i> Bidirectional Sync Active</span><br>
            Multi-hero shared retainers enabled
        </div>
    </div>

    <div class="section-title"><i class="fa-solid fa-shield"></i> Campaign Heroes (Owen Martin & Finn Mefford)</div>
    <div class="grid">
        {heroes_html}
    </div>

    <div class="section-title"><i class="fa-solid fa-hand-holding-hand"></i> Shared Party Retainers (Independent Stat Blocks & Abilities)</div>
    <div class="grid">
        {retainers_html}
    </div>
</body>
</html>'''



# ============================================================================
# Parties & Shared Rosters
# ============================================================================


@app.post("/api/parties", response_model=PartyResponse, status_code=status.HTTP_201_CREATED, tags=["Parties"])
def create_party(party_in: PartyCreate, db: Session = Depends(get_db)):
    """Create an adventuring party."""
    party = Party(
        name=party_in.name,
        description=party_in.description,
        user_id=party_in.user_id,
    )
    if party_in.id:
        party.id = party_in.id
    db.add(party)
    db.commit()
    db.refresh(party)
    return party


@app.get("/api/parties", response_model=List[PartyResponse], tags=["Parties"])
def list_parties(
    user_id: Optional[str] = None,
    include_deleted: bool = False,
    db: Session = Depends(get_db),
):
    """List parties."""
    query = db.query(Party)
    if not include_deleted:
        query = query.filter(Party.is_deleted == False)
    if user_id:
        query = query.filter(Party.user_id == user_id)
    return query.all()


@app.get("/api/parties/{party_id}", response_model=PartyResponse, tags=["Parties"])
def get_party(party_id: str, db: Session = Depends(get_db)):
    """Get party by ID."""
    party = db.query(Party).filter(Party.id == party_id).first()
    if not party or party.is_deleted:
        raise HTTPException(status_code=404, detail="Party not found")
    return party


@app.put("/api/parties/{party_id}", response_model=PartyResponse, tags=["Parties"])
def update_party(party_id: str, party_in: PartyUpdate, db: Session = Depends(get_db)):
    """Update party details."""
    party = db.query(Party).filter(Party.id == party_id).first()
    if not party:
        raise HTTPException(status_code=404, detail="Party not found")

    if party_in.name is not None:
        party.name = party_in.name
    if party_in.description is not None:
        party.description = party_in.description
    if party_in.user_id is not None:
        party.user_id = party_in.user_id
    if party_in.is_deleted is not None:
        party.is_deleted = party_in.is_deleted

    party.updated_at = utc_now()
    party.version += 1
    db.commit()
    db.refresh(party)
    return party


@app.delete("/api/parties/{party_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Parties"])
def delete_party(party_id: str, db: Session = Depends(get_db)):
    """Soft delete party."""
    party = db.query(Party).filter(Party.id == party_id).first()
    if not party:
        raise HTTPException(status_code=404, detail="Party not found")
    party.is_deleted = True
    party.updated_at = utc_now()
    party.version += 1
    db.commit()
    return None


@app.get("/api/parties/{party_id}/roster", response_model=PartyRosterResponse, tags=["Parties"])
def get_party_roster(party_id: str, db: Session = Depends(get_db)):
    """Retrieve full party roster: party info, heroes, shared retainers, and assignments."""
    party = db.query(Party).filter(Party.id == party_id, Party.is_deleted == False).first()
    if not party:
        raise HTTPException(status_code=404, detail="Party not found")

    heroes = db.query(Hero).filter(Hero.party_id == party_id, Hero.is_deleted == False).all()
    retainers = db.query(Retainer).filter(Retainer.party_id == party_id, Retainer.is_deleted == False).all()

    hero_ids = [h.id for h in heroes]
    assignments = (
        db.query(HeroRetainerAssignment)
        .filter(HeroRetainerAssignment.hero_id.in_(hero_ids), HeroRetainerAssignment.is_deleted == False)
        .all()
        if hero_ids
        else []
    )

    return PartyRosterResponse(
        party=PartyResponse.model_validate(party),
        heroes=[HeroResponse.model_validate(h) for h in heroes],
        shared_retainers=[RetainerResponse.model_validate(r) for r in retainers],
        assignments=[HeroRetainerAssignmentResponse.model_validate(a) for a in assignments],
    )


# ============================================================================
# Heroes
# ============================================================================


@app.post("/api/heroes", response_model=HeroResponse, status_code=status.HTTP_201_CREATED, tags=["Heroes"])
def create_hero(hero_in: HeroCreate, db: Session = Depends(get_db)):
    """Create a new hero."""
    hero = Hero(
        party_id=hero_in.party_id,
        name=hero_in.name,
        ancestry=hero_in.ancestry,
        hero_class=hero_in.hero_class,
        level=hero_in.level,
        stats=hero_in.stats.model_dump(),
        stamina_max=hero_in.stamina_max,
        stamina_current=hero_in.stamina_current,
        stamina_temp=hero_in.stamina_temp,
        recoveries_max=hero_in.recoveries_max,
        recoveries_current=hero_in.recoveries_current,
        speed=hero_in.speed,
        stability=hero_in.stability,
        victories=hero_in.victories,
        user_id=hero_in.user_id,
    )
    if hero_in.id:
        hero.id = hero_in.id
    db.add(hero)
    db.commit()
    db.refresh(hero)
    return hero


@app.get("/api/heroes", response_model=List[HeroResponse], tags=["Heroes"])
def list_heroes(
    party_id: Optional[str] = None,
    user_id: Optional[str] = None,
    include_deleted: bool = False,
    db: Session = Depends(get_db),
):
    """List heroes with optional filters."""
    query = db.query(Hero)
    if not include_deleted:
        query = query.filter(Hero.is_deleted == False)
    if party_id:
        query = query.filter(Hero.party_id == party_id)
    if user_id:
        query = query.filter(Hero.user_id == user_id)
    return query.all()


@app.get("/api/heroes/{hero_id}", response_model=HeroResponse, tags=["Heroes"])
def get_hero(hero_id: str, db: Session = Depends(get_db)):
    """Get hero details."""
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero or hero.is_deleted:
        raise HTTPException(status_code=404, detail="Hero not found")
    return hero


@app.put("/api/heroes/{hero_id}", response_model=HeroResponse, tags=["Heroes"])
def update_hero(hero_id: str, hero_in: HeroUpdate, db: Session = Depends(get_db)):
    """Update hero attributes."""
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        raise HTTPException(status_code=404, detail="Hero not found")

    if hero_in.name is not None:
        hero.name = hero_in.name
    if hero_in.party_id is not None:
        hero.party_id = hero_in.party_id
    if hero_in.ancestry is not None:
        hero.ancestry = hero_in.ancestry
    if hero_in.hero_class is not None:
        hero.hero_class = hero_in.hero_class
    if hero_in.level is not None:
        hero.level = hero_in.level
    if hero_in.stats is not None:
        hero.stats = hero_in.stats.model_dump()
    if hero_in.stamina_max is not None:
        hero.stamina_max = hero_in.stamina_max
    if hero_in.stamina_current is not None:
        hero.stamina_current = hero_in.stamina_current
    if hero_in.stamina_temp is not None:
        hero.stamina_temp = hero_in.stamina_temp
    if hero_in.recoveries_max is not None:
        hero.recoveries_max = hero_in.recoveries_max
    if hero_in.recoveries_current is not None:
        hero.recoveries_current = hero_in.recoveries_current
    if hero_in.speed is not None:
        hero.speed = hero_in.speed
    if hero_in.stability is not None:
        hero.stability = hero_in.stability
    if hero_in.victories is not None:
        hero.victories = hero_in.victories
    if hero_in.user_id is not None:
        hero.user_id = hero_in.user_id
    if hero_in.is_deleted is not None:
        hero.is_deleted = hero_in.is_deleted

    hero.updated_at = utc_now()
    hero.version += 1
    db.commit()
    db.refresh(hero)
    return hero


@app.delete("/api/heroes/{hero_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Heroes"])
def delete_hero(hero_id: str, db: Session = Depends(get_db)):
    """Soft delete hero."""
    hero = db.query(Hero).filter(Hero.id == hero_id).first()
    if not hero:
        raise HTTPException(status_code=404, detail="Hero not found")
    hero.is_deleted = True
    hero.updated_at = utc_now()
    hero.version += 1
    db.commit()
    return None


@app.get("/api/heroes/{hero_id}/retainers", response_model=List[RetainerResponse], tags=["Heroes"])
def get_hero_retainers(hero_id: str, db: Session = Depends(get_db)):
    """List retainers assigned to accompany this hero."""
    hero = db.query(Hero).filter(Hero.id == hero_id, Hero.is_deleted == False).first()
    if not hero:
        raise HTTPException(status_code=404, detail="Hero not found")

    assignments = (
        db.query(HeroRetainerAssignment)
        .filter(
            HeroRetainerAssignment.hero_id == hero_id,
            HeroRetainerAssignment.active == True,
            HeroRetainerAssignment.is_deleted == False,
        )
        .all()
    )
    retainer_ids = [a.retainer_id for a in assignments]
    if not retainer_ids:
        return []

    retainers = db.query(Retainer).filter(Retainer.id.in_(retainer_ids), Retainer.is_deleted == False).all()
    return retainers


# ============================================================================
# Retainers (Shared Party Roster)
# ============================================================================


@app.post("/api/retainers", response_model=RetainerResponse, status_code=status.HTTP_201_CREATED, tags=["Retainers"])
def create_retainer(retainer_in: RetainerCreate, db: Session = Depends(get_db)):
    """Create a retainer in the shared party roster."""
    retainer = Retainer(
        party_id=retainer_in.party_id,
        name=retainer_in.name,
        retainer_type=retainer_in.retainer_type,
        level=retainer_in.level,
        stats=retainer_in.stats.model_dump(),
        stamina_max=retainer_in.stamina_max,
        stamina_current=retainer_in.stamina_current,
        stamina_temp=retainer_in.stamina_temp,
        recoveries_max=retainer_in.recoveries_max,
        recoveries_current=retainer_in.recoveries_current,
        abilities=[a.model_dump() for a in retainer_in.abilities],
        user_id=retainer_in.user_id,
    )
    if retainer_in.id:
        retainer.id = retainer_in.id
    db.add(retainer)
    db.commit()
    db.refresh(retainer)
    return retainer


@app.get("/api/retainers", response_model=List[RetainerResponse], tags=["Retainers"])
def list_retainers(
    party_id: Optional[str] = None,
    user_id: Optional[str] = None,
    include_deleted: bool = False,
    db: Session = Depends(get_db),
):
    """List retainers with optional filters."""
    query = db.query(Retainer)
    if not include_deleted:
        query = query.filter(Retainer.is_deleted == False)
    if party_id:
        query = query.filter(Retainer.party_id == party_id)
    if user_id:
        query = query.filter(Retainer.user_id == user_id)
    return query.all()


@app.get("/api/retainers/{retainer_id}", response_model=RetainerResponse, tags=["Retainers"])
def get_retainer(retainer_id: str, db: Session = Depends(get_db)):
    """Get retainer details including full stat block and abilities."""
    retainer = db.query(Retainer).filter(Retainer.id == retainer_id).first()
    if not retainer or retainer.is_deleted:
        raise HTTPException(status_code=404, detail="Retainer not found")
    return retainer


@app.put("/api/retainers/{retainer_id}", response_model=RetainerResponse, tags=["Retainers"])
def update_retainer(retainer_id: str, retainer_in: RetainerUpdate, db: Session = Depends(get_db)):
    """Update retainer stats, stamina, recoveries, or abilities."""
    retainer = db.query(Retainer).filter(Retainer.id == retainer_id).first()
    if not retainer:
        raise HTTPException(status_code=404, detail="Retainer not found")

    if retainer_in.name is not None:
        retainer.name = retainer_in.name
    if retainer_in.party_id is not None:
        retainer.party_id = retainer_in.party_id
    if retainer_in.retainer_type is not None:
        retainer.retainer_type = retainer_in.retainer_type
    if retainer_in.level is not None:
        retainer.level = retainer_in.level
    if retainer_in.stats is not None:
        retainer.stats = retainer_in.stats.model_dump()
    if retainer_in.stamina_max is not None:
        retainer.stamina_max = retainer_in.stamina_max
    if retainer_in.stamina_current is not None:
        retainer.stamina_current = retainer_in.stamina_current
    if retainer_in.stamina_temp is not None:
        retainer.stamina_temp = retainer_in.stamina_temp
    if retainer_in.recoveries_max is not None:
        retainer.recoveries_max = retainer_in.recoveries_max
    if retainer_in.recoveries_current is not None:
        retainer.recoveries_current = retainer_in.recoveries_current
    if retainer_in.abilities is not None:
        retainer.abilities = [a.model_dump() for a in retainer_in.abilities]
    if retainer_in.user_id is not None:
        retainer.user_id = retainer_in.user_id
    if retainer_in.is_deleted is not None:
        retainer.is_deleted = retainer_in.is_deleted

    retainer.updated_at = utc_now()
    retainer.version += 1
    db.commit()
    db.refresh(retainer)
    return retainer


@app.delete("/api/retainers/{retainer_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Retainers"])
def delete_retainer(retainer_id: str, db: Session = Depends(get_db)):
    """Soft delete retainer."""
    retainer = db.query(Retainer).filter(Retainer.id == retainer_id).first()
    if not retainer:
        raise HTTPException(status_code=404, detail="Retainer not found")
    retainer.is_deleted = True
    retainer.updated_at = utc_now()
    retainer.version += 1
    db.commit()
    return None


@app.get("/api/retainers/{retainer_id}/heroes", response_model=List[HeroResponse], tags=["Retainers"])
def get_retainer_heroes(retainer_id: str, db: Session = Depends(get_db)):
    """List all heroes accompanied by this shared retainer (multi-hero association)."""
    retainer = db.query(Retainer).filter(Retainer.id == retainer_id, Retainer.is_deleted == False).first()
    if not retainer:
        raise HTTPException(status_code=404, detail="Retainer not found")

    assignments = (
        db.query(HeroRetainerAssignment)
        .filter(
            HeroRetainerAssignment.retainer_id == retainer_id,
            HeroRetainerAssignment.active == True,
            HeroRetainerAssignment.is_deleted == False,
        )
        .all()
    )
    hero_ids = [a.hero_id for a in assignments]
    if not hero_ids:
        return []

    heroes = db.query(Hero).filter(Hero.id.in_(hero_ids), Hero.is_deleted == False).all()
    return heroes


# ============================================================================
# Assignments (Multi-Hero Retainer Linkage)
# ============================================================================


@app.post(
    "/api/assignments",
    response_model=HeroRetainerAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Assignments"],
)
def assign_retainer_to_hero(assignment_in: HeroRetainerAssignmentCreate, db: Session = Depends(get_db)):
    """Assign a retainer to accompany a hero for a session or campaign."""
    hero = db.query(Hero).filter(Hero.id == assignment_in.hero_id, Hero.is_deleted == False).first()
    if not hero:
        raise HTTPException(status_code=404, detail="Hero not found")

    retainer = db.query(Retainer).filter(Retainer.id == assignment_in.retainer_id, Retainer.is_deleted == False).first()
    if not retainer:
        raise HTTPException(status_code=404, detail="Retainer not found")

    # Check for existing assignment
    assignment = (
        db.query(HeroRetainerAssignment)
        .filter(
            HeroRetainerAssignment.hero_id == assignment_in.hero_id,
            HeroRetainerAssignment.retainer_id == assignment_in.retainer_id,
            HeroRetainerAssignment.session_id == assignment_in.session_id,
            HeroRetainerAssignment.is_deleted == False,
        )
        .first()
    )

    if assignment:
        assignment.active = assignment_in.active
        assignment.role_description = assignment_in.role_description
        assignment.updated_at = utc_now()
        assignment.version += 1
    else:
        assignment = HeroRetainerAssignment(
            hero_id=assignment_in.hero_id,
            retainer_id=assignment_in.retainer_id,
            session_id=assignment_in.session_id,
            role_description=assignment_in.role_description,
            active=assignment_in.active,
        )
        if assignment_in.id:
            assignment.id = assignment_in.id
        db.add(assignment)

    db.commit()
    db.refresh(assignment)
    return assignment


@app.get("/api/assignments", response_model=List[HeroRetainerAssignmentResponse], tags=["Assignments"])
def list_assignments(
    hero_id: Optional[str] = None,
    retainer_id: Optional[str] = None,
    session_id: Optional[str] = None,
    active: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    """List hero-retainer assignments."""
    query = db.query(HeroRetainerAssignment).filter(HeroRetainerAssignment.is_deleted == False)
    if hero_id:
        query = query.filter(HeroRetainerAssignment.hero_id == hero_id)
    if retainer_id:
        query = query.filter(HeroRetainerAssignment.retainer_id == retainer_id)
    if session_id:
        query = query.filter(HeroRetainerAssignment.session_id == session_id)
    if active is not None:
        query = query.filter(HeroRetainerAssignment.active == active)
    return query.all()


@app.delete("/api/assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Assignments"])
def unassign_retainer(assignment_id: str, db: Session = Depends(get_db)):
    """Deactivate or remove a retainer assignment."""
    assignment = db.query(HeroRetainerAssignment).filter(HeroRetainerAssignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    assignment.active = False
    assignment.is_deleted = True
    assignment.updated_at = utc_now()
    assignment.version += 1
    db.commit()
    return None


# ============================================================================
# Bidirectional Sync
# ============================================================================


@app.post("/api/sync", response_model=SyncResponse, tags=["Synchronization"])
def sync_data(request: SyncRequest, db: Session = Depends(get_db)):
    """Bidirectional sync between client cache (IndexedDB / LocalStorage) and central database.
    
    Accepts client-side offline modifications, reconciles conflicts via Last-Write-Wins,
    and returns all central server updates since client's last_synced_at.
    """
    service = SyncService(db)
    return service.sync(request)


# ============================================================================
# Shared Party Resource Pool (stamina / gold / supplies)
# ============================================================================


def _pool_error(exc: resource_pool_service.ResourcePoolError) -> HTTPException:
    """Translate a resource pool failure into an HTTP response."""
    detail = getattr(exc, "detail", None) or str(exc)
    return HTTPException(status_code=exc.status_code, detail=detail)


@app.get(
    "/api/parties/{party_id}/resources",
    response_model=PartyResourceResponse,
    tags=["Resources"],
)
def get_party_resources(party_id: str, db: Session = Depends(get_db)):
    """Read the party's shared pool, creating an empty one on first access."""
    try:
        return resource_pool_service.get_pool(db, party_id)
    except resource_pool_service.ResourcePoolError as exc:
        raise _pool_error(exc) from exc


@app.post(
    "/api/parties/{party_id}/resources",
    response_model=PartyResourceResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Resources"],
)
def seed_party_resources(
    party_id: str,
    seed: PartyResourceSeed,
    db: Session = Depends(get_db),
):
    """Set the party's starting balances (idempotent overwrite)."""
    try:
        return resource_pool_service.seed_pool(
            db,
            party_id,
            stamina=seed.stamina,
            stamina_max=seed.stamina_max,
            gold=seed.gold,
            supplies=seed.supplies,
        )
    except resource_pool_service.ResourcePoolError as exc:
        raise _pool_error(exc) from exc


@app.post(
    "/api/parties/{party_id}/resources/adjust",
    response_model=PartyResourceResponse,
    tags=["Resources"],
)
def adjust_party_resources(
    party_id: str,
    delta: ResourceDelta,
    db: Session = Depends(get_db),
):
    """Atomically apply a signed delta (negative spends, positive grants).

    Returns 409 and changes nothing if the pool cannot afford the whole delta,
    so ten simultaneous spenders can never overspend the pool.
    """
    try:
        return resource_pool_service.adjust_pool(
            db,
            party_id,
            stamina=delta.stamina,
            gold=delta.gold,
            supplies=delta.supplies,
        )
    except resource_pool_service.ResourcePoolError as exc:
        raise _pool_error(exc) from exc


@app.post(
    "/api/parties/{party_id}/resources/transfer",
    response_model=PartyResourceResponse,
    status_code=status.HTTP_200_OK,
    tags=["Resources"],
)
def transfer_party_resources(
    party_id: str,
    transfer_in: ResourceTransfer,
    db: Session = Depends(get_db),
):
    """Atomically move resources from this party to another party."""
    try:
        source, _destination = resource_pool_service.transfer(
            db,
            party_id,
            transfer_in.to_party_id,
            stamina=transfer_in.stamina,
            gold=transfer_in.gold,
            supplies=transfer_in.supplies,
        )
        return source
    except resource_pool_service.ResourcePoolError as exc:
        raise _pool_error(exc) from exc




# Mount Forge Steel SPA Bridge (hero hydration + save-back for ?hero_id)
from forgesteel_bridge import router as forgesteel_bridge_router
app.include_router(forgesteel_bridge_router)

# Mount Multi-System TTRPG Hub API Router (WP01-WP05)
app.include_router(hub_router)

# Mount Guided Character Builder Catalog API
from builder_router import builder_router
app.include_router(builder_router)

# Mount built native Forge Steel React SPA assets at /assets (and /forgesteel/assets for legacy links)
_DIST_DIR = Path(__file__).resolve().parent.parent / "dist"
if _DIST_DIR.exists():
    _DIST_ASSETS = _DIST_DIR / "assets"
    if _DIST_ASSETS.exists():
        app.mount("/assets", StaticFiles(directory=str(_DIST_ASSETS)), name="forgesteel-assets")
    app.mount("/forgesteel", StaticFiles(directory=str(_DIST_DIR), html=True), name="forgesteel-spa")


# Mount WP-83 Integrity Studio & WP-104 Party Roster Studio onto main :8093 server
from integrity_studio import app as _integrity_app
from roster_studio import app as _roster_app
app.include_router(_integrity_app.router)
app.include_router(_roster_app.router)

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8093))
    uvicorn.run(app, host="0.0.0.0", port=port)
