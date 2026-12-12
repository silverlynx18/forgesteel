"""ORM models and Pydantic schemas for the Multi-System TTRPG Hub."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint

from database import Base

SYSTEM_IDS = ("draw-steel", "sw-ffg", "dnd-5e", "shadowdark")
SystemId = Literal["draw-steel", "sw-ffg", "dnd-5e", "shadowdark"]
MemberRole = Literal["gm", "player"]
LoreCategory = Literal["npc", "location", "faction", "quest", "session_recap", "handout"]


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
    result_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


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
    # System-specific payload (e.g. FFG dice pool dict, Draw Steel edges/banes, 5e advantage)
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
    result_json: Dict[str, Any]
    created_at: datetime
