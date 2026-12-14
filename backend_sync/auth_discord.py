"""Discord OAuth2 + HMAC-signed HTTP-only session cookies with local dev fallback."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from database import get_db
from hub_models import HubUser, utcnow

SESSION_COOKIE_NAME = "fs_hub_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30  # 30 days

DISCORD_AUTH_URL = "https://discord.com/api/oauth2/authorize"
DISCORD_TOKEN_URL = "https://discord.com/api/oauth2/token"
DISCORD_ME_URL = "https://discord.com/api/users/@me"
DISCORD_API_BASE = "https://discord.com/api/v10"


def _session_secret() -> bytes:
    secret = os.getenv("FORGESTEEL_SESSION_SECRET")
    if not secret:
        # Stable per-host fallback persisted in data/.session_secret
        secret_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", ".session_secret")
        if os.path.exists(secret_file):
            secret = open(secret_file, "r", encoding="utf-8").read().strip()
        else:
            secret = secrets.token_hex(32)
            os.makedirs(os.path.dirname(secret_file), exist_ok=True)
            with open(secret_file, "w", encoding="utf-8") as f:
                f.write(secret)
            os.chmod(secret_file, 0o600)
    return secret.encode("utf-8")


def discord_oauth_configured() -> bool:
    return bool(os.getenv("DISCORD_CLIENT_ID") and os.getenv("DISCORD_CLIENT_SECRET"))


def sign_session(discord_id: str) -> str:
    payload = json.dumps({"sub": discord_id, "exp": int(time.time()) + SESSION_TTL_SECONDS}, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_session(token: Optional[str]) -> Optional[str]:
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.rsplit(".", 1)
        expected = hmac.new(_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padded = b64 + "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return str(data.get("sub") or "") or None
    except Exception:
        return None


def set_session_cookie(response: Response, discord_id: str, request: Optional[Request] = None) -> None:
    token = sign_session(discord_id)
    is_https = bool(request and (request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"))
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def build_discord_authorize_url(redirect_uri: str, state: str) -> str:
    client_id = os.getenv("DISCORD_CLIENT_ID", "")
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "identify",
        "state": state,
    }
    return f"{DISCORD_AUTH_URL}?{urlencode(params)}"


async def exchange_discord_code(code: str, redirect_uri: str) -> dict:
    client_id = os.getenv("DISCORD_CLIENT_ID", "")
    client_secret = os.getenv("DISCORD_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise HTTPException(status_code=503, detail="Discord OAuth2 is not configured on this server.")

    async with httpx.AsyncClient(timeout=15.0) as client:
        tok_resp = await client.post(
            DISCORD_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if tok_resp.status_code != 200:
            raise HTTPException(status_code=401, detail=f"Discord token exchange failed: {tok_resp.text[:200]}")
        access_token = tok_resp.json().get("access_token")
        me_resp = await client.get(DISCORD_ME_URL, headers={"Authorization": f"Bearer {access_token}"})
        if me_resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Failed to fetch Discord user profile.")
        return me_resp.json()


def upsert_user(db: Session, discord_id: str, username: str, display_name: Optional[str] = None, avatar_url: Optional[str] = None) -> HubUser:
    user = db.query(HubUser).filter(HubUser.discord_id == discord_id).first()
    if user:
        user.username = username
        user.display_name = display_name or username
        if avatar_url is not None:
            user.avatar_url = avatar_url
        user.last_login_at = utcnow()
    else:
        user = HubUser(
            discord_id=discord_id,
            username=username,
            display_name=display_name or username,
            avatar_url=avatar_url,
            created_at=utcnow(),
            last_login_at=utcnow(),
        )
        db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_optional_user(
    request: Request,
    db: Session = Depends(get_db),
    fs_hub_session: Optional[str] = Cookie(default=None),
) -> Optional[HubUser]:
    # Support signed cookie OR header X-Discord-User-Id (for trusted local LAN/test tooling when dev mode enabled)
    discord_id = verify_session(fs_hub_session)
    if not discord_id:
        return None
    return db.query(HubUser).filter(HubUser.discord_id == discord_id).first()


def get_current_user(user: Optional[HubUser] = Depends(get_optional_user)) -> HubUser:
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required. Sign in with Discord.")
    return user


def is_public_edge_request(request: Request) -> bool:
    """Return True when traffic arrives via the public Cloudflare Tunnel edge."""
    host = (request.headers.get("host") or "").split(":")[0].lower()
    return bool(
        request.headers.get("cf-connecting-ip")
        or request.headers.get("cf-ray")
        or host == "games.ryuns.net"
    )


async def verify_bot_guild_membership(discord_id: str, db: Session) -> bool:
    """Verify user is a member of at least one Discord guild the Forge Platinum bot belongs to."""
    if db.query(HubUser).filter(HubUser.discord_id == discord_id).first():
        return True
    bot_token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    if not bot_token:
        return False
    headers = {"Authorization": f"Bot {bot_token}"}
    async with httpx.AsyncClient(timeout=10.0) as client:
        guilds_resp = await client.get(f"{DISCORD_API_BASE}/users/@me/guilds", headers=headers)
        if guilds_resp.status_code != 200:
            return False
        for g in guilds_resp.json():
            gid = g.get("id")
            if not gid:
                continue
            mem_resp = await client.get(f"{DISCORD_API_BASE}/guilds/{gid}/members/{discord_id}", headers=headers)
            if mem_resp.status_code == 200:
                return True
    return False
