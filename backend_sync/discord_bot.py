"""Symbiotic Discord Companion Bot for the Forge Steel Multi-System TTRPG Hub.

Capabilities:
1. Auto-ingests character sheet attachments (.pdf, .ds-hero, .xml, .json) posted in
   watched Discord channels directly into the Hub's Unfiltered System Character Pool.
2. `!sync-sheets <system_id> [limit]` command backfills historical sheets from a channel
   (e.g. `!sync-sheets draw-steel 200` in #character-sheets).
3. Works alongside `scheduling_router.py` (which uses DISCORD_BOT_TOKEN to post native
   Discord Polls once everyone's availability is submitted).

Setup on Node B:
1. Create a bot at https://discord.com/developers/applications -> Enable MESSAGE CONTENT intent.
2. Add DISCORD_BOT_TOKEN=<token> and HUB_API_BASE=http://127.0.0.1:8093 to /home/owen/apps/forgesteel/.env
3. Install discord.py in .venv (`pip install discord.py`) and run:
   /home/owen/apps/forgesteel/.venv/bin/python /home/owen/apps/forgesteel/backend_sync/discord_bot.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

import httpx

ALLOWED_EXTS = (".pdf", ".ds-hero", ".xml", ".json")
HUB_API_BASE = os.getenv("HUB_API_BASE", "http://127.0.0.1:8093").rstrip("/")
DEFAULT_SYSTEM = os.getenv("DISCORD_DEFAULT_SYSTEM", "draw-steel")
WATCH_CHANNEL_IDS = {
    c.strip() for c in os.getenv("DISCORD_SHEET_CHANNEL_IDS", "").split(",") if c.strip()
}


async def upload_attachment_to_hub(
    filename: str,
    raw_bytes: bytes,
    system_id: str,
    player_name: str,
    discord_id: str,
) -> dict:
    async with httpx.AsyncClient(timeout=30.0) as client:
        # Authenticate as the uploader via dev-login on localhost
        await client.post(
            f"{HUB_API_BASE}/api/auth/dev-login",
            json={"discord_id": f"discord-{discord_id}", "username": player_name.lower(), "display_name": player_name},
        )
        r = await client.post(
            f"{HUB_API_BASE}/api/systems/{system_id}/upload-sheet",
            params={"player_name": player_name},
            files={"file": (filename, raw_bytes)},
        )
        r.raise_for_status()
        return r.json()


def run_bot() -> None:
    token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        print("DISCORD_BOT_TOKEN is not set. Add it to /home/owen/apps/forgesteel/.env and re-run.")
        return
    try:
        import discord
    except ImportError:
        print("Install discord.py first: /home/owen/apps/forgesteel/.venv/bin/pip install discord.py")
        return

    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        print(f"Forge Steel Companion Bot connected as {client.user} (Hub: {HUB_API_BASE})")

    @client.event
    async def on_member_join(member):
        if member.bot:
            return
        from backend_sync.database import SessionLocal
        from backend_sync.auth_discord import upsert_user
        db = SessionLocal()
        try:
            avatar_url = str(member.display_avatar.url) if member.display_avatar else None
            upsert_user(
                db,
                discord_id=str(member.id),
                username=member.name,
                display_name=member.display_name,
                avatar_url=avatar_url,
            )
        finally:
            db.close()

    @client.event
    async def on_message(message):
        if message.author.bot:
            return

        # Command: !sync-sheets <system_id> [limit]
        if message.content.startswith("!sync-sheets"):
            parts = message.content.strip().split()
            sys_id = parts[1] if len(parts) > 1 else DEFAULT_SYSTEM
            limit = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 200
            imported = []
            async for hist in message.channel.history(limit=limit):
                for att in hist.attachments:
                    if att.filename.lower().endswith(ALLOWED_EXTS):
                        data = await att.read()
                        res = await upload_attachment_to_hub(
                            att.filename, data, sys_id, hist.author.display_name, str(hist.author.id)
                        )
                        imported.append(f"{res['name']} ({hist.author.display_name})")
            await message.reply(f"Synced **{len(imported)}** sheets into `{sys_id}` Character Pool:\n" + "\n".join(f"- {x}" for x in imported[:25]))
            return

        # Auto-watch configured sheet channels
        if WATCH_CHANNEL_IDS and str(message.channel.id) in WATCH_CHANNEL_IDS and message.attachments:
            for att in message.attachments:
                if att.filename.lower().endswith(ALLOWED_EXTS):
                    data = await att.read()
                    res = await upload_attachment_to_hub(
                        att.filename, data, DEFAULT_SYSTEM, message.author.display_name, str(message.author.id)
                    )
                    await message.add_reaction("✅")

    client.run(token)


if __name__ == "__main__":
    run_bot()
