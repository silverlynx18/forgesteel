"""ORM models and Pydantic schemas for the Multi-System TTRPG Hub (Full Campaign Lifecycle)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint

from database import Base

SYSTEM_IDS = (
    "draw-steel",
    "sw-ffg",
    "sw-d6",
    "dnd-5e",
    "shadowdark",
    "dolmenwood",
    "avatar-legends",
)
SystemId = Literal[
    "draw-steel",
    "sw-ffg",
    "sw-d6",
    "dnd-5e",
    "shadowdark",
    "dolmenwood",
    "avatar-legends",
]
MemberRole = Literal["gm", "player"]
LoreCategory = Literal["npc", "location", "faction", "quest", "session_recap", "handout", "house_rule"]
EncounterStatus = Literal["prep", "active", "completed"]
CombatantKind = Literal["pc", "ally", "monster", "hazard"]
ClockKind = Literal["clock", "quest", "front"]
ClockStatus = Literal["active", "completed", "failed"]
LedgerKind = Literal["loot", "currency", "xp", "renown"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id(prefix: str = "") -> str:
    raw = str(uuid.uuid4())
    return f"{prefix}{raw}" if prefix else raw


# =============================================================================
# SQLAlchemy ORM Tables
# =============================================================================

class HubUser(Base):
    __tablename__ = "users"

    discord_id = Column(String(64), primary_key=True)
    username = Column(String(128), nullable=False)
    display_name = Column(String(128), nullable=False)
    avatar_url = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_login_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(String(64), primary_key=True, default=lambda: new_id("camp-"))
    name = Column(String(200), nullable=False)
    system_id = Column(String(32), nullable=False, index=True)
    description = Column(Text, default="", nullable=False)
    banner_url = Column(String(512), nullable=True)
    discord_webhook_url = Column(String(512), nullable=True)
    invite_code = Column(String(32), unique=True, nullable=False, default=lambda: uuid.uuid4().hex[:8].upper())
    state_json = Column(JSON, default=dict, nullable=False)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)


class CampaignMember(Base):
    __tablename__ = "campaign_members"
    __table_args__ = (
        UniqueConstraint("campaign_id", "discord_id", name="uq_campaign_member"),
    )

    id = Column(String(64), primary_key=True, default=lambda: new_id("mem-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    discord_id = Column(String(64), ForeignKey("users.discord_id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(16), default="player", nullable=False)  # 'gm' or 'player'
    joined_at = Column(DateTime, default=utcnow, nullable=False)


class CampaignCharacter(Base):
    """Multi-system character sheet. Open collaborative editing for all campaign members."""
    __tablename__ = "characters"
    __table_args__ = (
        Index("ix_characters_campaign_system", "campaign_id", "system_id"),
    )

    id = Column(String(64), primary_key=True, default=lambda: new_id("char-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    system_id = Column(String(32), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    # Display attribution only — NEVER a write lock
    player_discord_id = Column(String(64), nullable=True)
    player_name = Column(String(128), nullable=True)
    portrait_url = Column(String(512), nullable=True)
    mini_model_path = Column(String(512), nullable=True)
    summary_json = Column(JSON, default=dict, nullable=False)
    sheet_json = Column(JSON, default=dict, nullable=False)
    updated_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)


class CampaignLore(Base):
    """Kanka/LegendKeeper-style typed campaign lore with per-campaign GM-only isolation."""
    __tablename__ = "campaign_lore"
    __table_args__ = (
        Index("ix_lore_campaign_cat", "campaign_id", "category"),
    )

    id = Column(String(64), primary_key=True, default=lambda: new_id("lore-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(32), default="npc", nullable=False)
    title = Column(String(255), nullable=False)
    markdown_body = Column(Text, default="", nullable=False)
    gm_only = Column(Boolean, default=False, nullable=False)
    tags_json = Column(JSON, default=list, nullable=False)
    updated_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)


class RollLog(Base):
    __tablename__ = "roll_log"

    id = Column(String(64), primary_key=True, default=lambda: new_id("roll-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    character_id = Column(String(64), nullable=True)
    discord_id = Column(String(64), nullable=True)
    username = Column(String(128), default="Party Member", nullable=False)
    system_id = Column(String(32), nullable=False)
    label = Column(String(200), default="", nullable=False)
    expression = Column(String(255), default="", nullable=False)
    gm_only = Column(Boolean, default=False, nullable=False)
    result_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Encounter(Base):
    """Live Combat & Encounter Tracker per campaign."""
    __tablename__ = "encounters"

    id = Column(String(64), primary_key=True, default=lambda: new_id("enc-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    status = Column(String(20), default="prep", nullable=False)  # prep | active | completed
    round_number = Column(Integer, default=1, nullable=False)
    turn_index = Column(Integer, default=0, nullable=False)
    notes = Column(Text, default="", nullable=False)
    gm_only = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Combatant(Base):
    """Individual combatant inside an Encounter (PC, Ally/Retainer, Compendium Monster, or Hazard)."""
    __tablename__ = "combatants"

    id = Column(String(64), primary_key=True, default=lambda: new_id("cbt-"))
    encounter_id = Column(String(64), ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    kind = Column(String(20), default="monster", nullable=False)  # pc | ally | monster | hazard
    character_id = Column(String(64), nullable=True)
    compendium_id = Column(String(128), nullable=True)
    initiative = Column(Integer, default=10, nullable=False)
    hp_current = Column(Integer, default=10, nullable=False)
    hp_max = Column(Integer, default=10, nullable=False)
    ac_or_defense = Column(String(64), default="", nullable=False)
    conditions_json = Column(JSON, default=list, nullable=False)
    notes = Column(Text, default="", nullable=False)
    gm_hidden = Column(Boolean, default=False, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)


class CampaignClock(Base):
    """Progress Clocks, Active Quests, and GM Fronts (e.g., Imperial Heat, Silver Longsword Forging, Ajax's Plan)."""
    __tablename__ = "campaign_clocks"

    id = Column(String(64), primary_key=True, default=lambda: new_id("clk-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    kind = Column(String(20), default="clock", nullable=False)  # clock | quest | front
    segments_filled = Column(Integer, default=0, nullable=False)
    segments_total = Column(Integer, default=6, nullable=False)
    status = Column(String(20), default="active", nullable=False)  # active | completed | failed
    gm_only = Column(Boolean, default=False, nullable=False)
    notes = Column(Text, default="", nullable=False)
    updated_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class LedgerEntry(Base):
    """Party Loot, Currency, Coin Encumbrance, XP, and Renown Ledger."""
    __tablename__ = "ledger_entries"

    id = Column(String(64), primary_key=True, default=lambda: new_id("ldg-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), default="loot", nullable=False)  # loot | currency | xp | renown
    title = Column(String(200), nullable=False)
    quantity = Column(Integer, default=1, nullable=False)
    weight_coins = Column(Integer, default=0, nullable=False)
    holder = Column(String(128), default="Party Pool", nullable=False)
    notes = Column(Text, default="", nullable=False)
    gm_only = Column(Boolean, default=False, nullable=False)
    updated_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class SessionRecap(Base):
    """Structured Session Log / Recap Timeline with separate GM prep/secret notes."""
    __tablename__ = "session_recaps"

    id = Column(String(64), primary_key=True, default=lambda: new_id("rec-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    session_number = Column(Integer, default=1, nullable=False)
    title = Column(String(255), nullable=False)
    played_at = Column(String(32), default="", nullable=False)
    summary_md = Column(Text, default="", nullable=False)
    gm_notes_md = Column(Text, default="", nullable=False)
    highlights = Column(Text, default="", nullable=False)
    updated_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


# =============================================================================
# Pydantic Schemas
# =============================================================================

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    discord_id: str
    username: str
    display_name: str
    avatar_url: Optional[str] = None


class DevLoginRequest(BaseModel):
    discord_id: str = Field(..., min_length=1, max_length=64)
    username: str = Field(..., min_length=1, max_length=128)
    display_name: Optional[str] = None
    avatar_url: Optional[str] = None


class CampaignCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    system_id: SystemId
    description: str = ""
    banner_url: Optional[str] = None
    discord_webhook_url: Optional[str] = None


class CampaignUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    banner_url: Optional[str] = None
    discord_webhook_url: Optional[str] = None
    state_json: Optional[Dict[str, Any]] = None


class CampaignMemberResponse(BaseModel):
    discord_id: str
    username: str
    display_name: str
    avatar_url: Optional[str] = None
    role: MemberRole


class CampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    system_id: SystemId
    description: str
    banner_url: Optional[str] = None
    discord_webhook_url: Optional[str] = None
    invite_code: str
    state_json: Dict[str, Any]
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    my_role: Optional[MemberRole] = None
    character_count: int = 0
    member_count: int = 0


class CharacterCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    player_discord_id: Optional[str] = None
    player_name: Optional[str] = None
    portrait_url: Optional[str] = None
    mini_model_path: Optional[str] = None
    summary_json: Dict[str, Any] = Field(default_factory=dict)
    sheet_json: Dict[str, Any] = Field(default_factory=dict)


class CharacterUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    player_discord_id: Optional[str] = None
    player_name: Optional[str] = None
    portrait_url: Optional[str] = None
    mini_model_path: Optional[str] = None
    summary_json: Optional[Dict[str, Any]] = None
    sheet_json: Optional[Dict[str, Any]] = None


class CharacterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    system_id: str
    name: str
    player_discord_id: Optional[str] = None
    player_name: Optional[str] = None
    portrait_url: Optional[str] = None
    mini_model_path: Optional[str] = None
    summary_json: Dict[str, Any]
    sheet_json: Dict[str, Any]
    updated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class LoreCreate(BaseModel):
    category: LoreCategory = "npc"
    title: str = Field(..., min_length=1, max_length=255)
    markdown_body: str = ""
    gm_only: bool = False
    tags_json: List[str] = Field(default_factory=list)


class LoreUpdate(BaseModel):
    category: Optional[LoreCategory] = None
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    markdown_body: Optional[str] = None
    gm_only: Optional[bool] = None
    tags_json: Optional[List[str]] = None


class LoreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    category: str
    title: str
    markdown_body: str
    gm_only: bool
    tags_json: List[str]
    updated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class RollRequest(BaseModel):
    label: str = ""
    character_id: Optional[str] = None
    expression: str = ""
    gm_only: bool = False
    params: Dict[str, Any] = Field(default_factory=dict)


class RollResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    character_id: Optional[str] = None
    discord_id: Optional[str] = None
    username: str
    system_id: str
    label: str
    expression: str
    gm_only: bool = False
    result_json: Dict[str, Any]
    created_at: datetime


class EncounterCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    status: EncounterStatus = "active"
    notes: str = ""
    gm_only: bool = False


class EncounterUpdate(BaseModel):
    name: Optional[str] = None
    status: Optional[EncounterStatus] = None
    round_number: Optional[int] = None
    turn_index: Optional[int] = None
    notes: Optional[str] = None
    gm_only: Optional[bool] = None


class CombatantCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    kind: CombatantKind = "monster"
    character_id: Optional[str] = None
    compendium_id: Optional[str] = None
    initiative: int = 10
    hp_current: int = 10
    hp_max: int = 10
    ac_or_defense: str = ""
    conditions_json: List[str] = Field(default_factory=list)
    notes: str = ""
    gm_hidden: bool = False


class CombatantUpdate(BaseModel):
    name: Optional[str] = None
    initiative: Optional[int] = None
    hp_current: Optional[int] = None
    hp_max: Optional[int] = None
    ac_or_defense: Optional[str] = None
    conditions_json: Optional[List[str]] = None
    notes: Optional[str] = None
    gm_hidden: Optional[bool] = None


class CombatantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    encounter_id: str
    campaign_id: str
    name: str
    kind: str
    character_id: Optional[str] = None
    compendium_id: Optional[str] = None
    initiative: int
    hp_current: int
    hp_max: int
    ac_or_defense: str
    conditions_json: List[str]
    notes: str
    gm_hidden: bool
    sort_order: int


class EncounterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    name: str
    status: str
    round_number: int
    turn_index: int
    notes: str
    gm_only: bool
    combatants: List[CombatantResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ClockCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    kind: ClockKind = "clock"
    segments_filled: int = 0
    segments_total: int = Field(6, ge=1, le=24)
    status: ClockStatus = "active"
    gm_only: bool = False
    notes: str = ""


class ClockUpdate(BaseModel):
    title: Optional[str] = None
    kind: Optional[ClockKind] = None
    segments_filled: Optional[int] = None
    segments_total: Optional[int] = Field(None, ge=1, le=24)
    status: Optional[ClockStatus] = None
    gm_only: Optional[bool] = None
    notes: Optional[str] = None


class ClockResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    title: str
    kind: str
    segments_filled: int
    segments_total: int
    status: str
    gm_only: bool
    notes: str
    updated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class LedgerCreate(BaseModel):
    kind: LedgerKind = "loot"
    title: str = Field(..., min_length=1, max_length=200)
    quantity: int = 1
    weight_coins: int = 0
    holder: str = "Party Pool"
    notes: str = ""
    gm_only: bool = False


class LedgerUpdate(BaseModel):
    kind: Optional[LedgerKind] = None
    title: Optional[str] = None
    quantity: Optional[int] = None
    weight_coins: Optional[int] = None
    holder: Optional[str] = None
    notes: Optional[str] = None
    gm_only: Optional[bool] = None


class LedgerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    kind: str
    title: str
    quantity: int
    weight_coins: int
    holder: str
    notes: str
    gm_only: bool
    updated_by: Optional[str] = None
    created_at: datetime


class RecapCreate(BaseModel):
    session_number: int = 1
    title: str = Field(..., min_length=1, max_length=255)
    played_at: str = ""
    summary_md: str = ""
    gm_notes_md: str = ""
    highlights: str = ""


class RecapUpdate(BaseModel):
    session_number: Optional[int] = None
    title: Optional[str] = None
    played_at: Optional[str] = None
    summary_md: Optional[str] = None
    gm_notes_md: Optional[str] = None
    highlights: Optional[str] = None


class RecapResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    campaign_id: str
    session_number: int
    title: str
    played_at: str
    summary_md: str
    gm_notes_md: str
    highlights: str
    updated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class SchedulePoll(Base):
    """When2Meet / LettuceMeet-style session scheduling poll with Google Calendar & Discord voting."""
    __tablename__ = "schedule_polls"

    id = Column(String(64), primary_key=True, default=lambda: new_id("poll-"))
    campaign_id = Column(String(64), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    timezone_name = Column(String(64), default="America/New_York", nullable=False)
    duration_minutes = Column(Integer, default=180, nullable=False)
    min_players = Column(Integer, default=3, nullable=False)
    slots_json = Column(JSON, default=list, nullable=False)
    vote_options_json = Column(JSON, default=list, nullable=False)
    status = Column(String(24), default="collecting", nullable=False)
    confirmed_slot = Column(String(64), nullable=True)
    discord_channel_id = Column(String(64), nullable=True)
    discord_message_id = Column(String(64), nullable=True)
    notes = Column(Text, default="", nullable=False)
    created_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ScheduleAvailability(Base):
    """Individual player's available slots for a SchedulePoll."""
    __tablename__ = "schedule_availability"
    __table_args__ = (
        UniqueConstraint("poll_id", "discord_id", name="uq_poll_user_avail"),
    )

    id = Column(String(64), primary_key=True, default=lambda: new_id("avl-"))
    poll_id = Column(String(64), ForeignKey("schedule_polls.id", ondelete="CASCADE"), nullable=False, index=True)
    discord_id = Column(String(64), nullable=False)
    display_name = Column(String(128), nullable=False)
    available_slots_json = Column(JSON, default=list, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ScheduleVote(Base):
    """Player vote on top candidate times (synced with Discord poll)."""
    __tablename__ = "schedule_votes"
    __table_args__ = (
        UniqueConstraint("poll_id", "discord_id", "slot", name="uq_poll_user_slot_vote"),
    )

    id = Column(String(64), primary_key=True, default=lambda: new_id("vot-"))
    poll_id = Column(String(64), ForeignKey("schedule_polls.id", ondelete="CASCADE"), nullable=False, index=True)
    discord_id = Column(String(64), nullable=False)
    display_name = Column(String(128), nullable=False)
    slot = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class SchedulePollCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    timezone_name: str = "America/New_York"
    duration_minutes: int = Field(180, ge=30, le=720)
    min_players: int = Field(3, ge=1, le=20)
    slots_json: List[str] = Field(default_factory=list)
    notes: str = ""
    discord_channel_id: Optional[str] = None


class AvailabilitySubmit(BaseModel):
    available_slots: List[str] = Field(default_factory=list)


class IcsImportRequest(BaseModel):
    ics_url: Optional[str] = None
    ics_text: Optional[str] = None


class VoteSubmit(BaseModel):
    slot: str = Field(..., min_length=1, max_length=64)


class ConfirmPollRequest(BaseModel):
    slot: str = Field(..., min_length=1, max_length=64)


class AppStateEntry(Base):
    """Key-value persistence for native Forge Steel SPA state (playbook, session, sourcebooks, options)."""
    __tablename__ = "app_state"

    key = Column(String(128), primary_key=True)
    value_json = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
