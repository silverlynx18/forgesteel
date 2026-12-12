---
type: onboarding
title: Forge Steel Hub — One-Page Player Onboarding
system: multi-system
campaigns: 7
version: v1.0-hub (b202427c)
hub_url: http://100.95.142.34:8093/ (Tailscale) + http://192.168.0.117:8093/ (LAN)
---

# Forge Steel Hub — One-Page Player Onboarding (v1.0-hub)

**You’re invited to Owen’s hybrid table.** This isn’t a VTT that replaces your books, dice, and minis — it just kills the admin so you can jump in faster. Bring your physical dice and reference books; tap `-1/+1` on the app or roll natively when you want.

> **Tag:** `v1.0-hub` @ `b202427c` · Hub `http://100.95.142.34:8093/` · Compiled Forge Steel `http://100.95.142.34:8093/forgesteel/` · 24/24 tests · 18.5k compendium

---

### 1. Pick Your System First (7, strictly isolated)
1. Open the Hub → **Lobby** → choose a system tile:
   `Draw Steel` · `Star Wars FFG` · `Star Wars D6` · `D&D 5e` · `Shadowdark` · `Dolmenwood` · `Avatar Legends`
2. You’ll see two columns: **Campaigns** (e.g., *The Sovereign Vanguard*) + **Unfiltered Character Pool (West Marches)** (e.g., *Bedivere, Brazel, Merry Nette, Ark Tiffit*). You can enter via either — no forced campaign tagging.
3. Click **“Play as [Character] →”** to open the live workspace. That’s how you join.

### 2. Your Character (3 ways, no lockouts)
- **Upload a sheet:** `Unfiltered Pool → Upload Sheet` → drop `.pdf` / `.ds-hero` / `.xml` / `.json` (auto-extracts stats + portrait if in PDF)
- **Quick Add:** `+ Quick Add Character` → pick ancestry/class, set stats
- **Guided Creator:** Click `+ Create Character` modal → native form for your chosen system (Forge Steel SPA also at `/forgesteel/` for Draw Steel crunch)
- **Who edits?** Everyone in the campaign can edit any sheet (trusted group). `updated_by` + `updated_at` is tracked. You’re not locked to “your” character — West Marches style.

### 3. At the Table (physical + digital together)
- Roll physical dice and just tap `-1/+1` on HP/Stamina/Recoveries, or use **Dice Tray** for your system’s native roller (Draw Steel Power Roll, FFG narrative dice + Destiny Pool, D6 4D, etc.)
- **Live Combat:** GM hits `+ Add Party` + 1-click Compendium Monster spawn (`gm_hidden` monsters stay hidden to players)
- **Clocks/Fronts & Ledger:** Track quest clocks + Dolmenwood coin-encumbrance auto-speed (≤400 40’ / 401–800 30’ / 801–1200 20’) right on the Hub

### 4. Lore, Recaps & Scheduling (no Discord needed yet)
- **Lore Wiki:** Shared + GM-only toggle → `Wiki/Campaigns/<slug>/` Obsidian sync (one click)
- **Session Recaps:** Player recap + `gm_notes` prep stays GM-only
- **Schedule:** Click your availability on the When2Meet heatmap, optionally `Import .ics` from Google Calendar (auto-skips busy slots), then GM does **Send Top Times →** (Discord Poll/webhook when wired, otherwise in-app Vote → Confirm → `Add to Google Calendar` + `calendar.ics` feed)

### 5. Minis & 3D Prints (Bambu H2C)
Every character card links its `/mnt/storage/3d-prints/meshy-miniatures/` mini (`.glb` turntable + 1-click `.stl`). We’ve reserved **24 slots friends-first** (your crew before background NPCs) — 28–32mm heroic, 50mm for Size-2 Basilisks (Bonecrusher/Sweetie). Portraits you upload flip `Text-to-3D` → `Image-to-3D` for way better likeness.

### 6. What’s *Not* in v1.0 (and when)
- **Discord bridge** is staged (`.env.example` + `forge-steel-discord.service`) but not live yet — you don’t need it to play. When we wire `DISCORD_BOT_TOKEN`, you’ll get OAuth login + passive `#character-sheets` auto-ingest + native Discord Polls. Play in Hub for now; Discord is secondary.
- **Compendium:** Draw Steel 6.8k + D&D 5e 4.3k + Shadowdark 3.8k + SW FFG 3.6k + SW D6/Avatar/Dolmenwood vault lore indexed (18.5k) — searchable per-system with zero leakage

---

**You’re set:** Pick system → Play as character → poke around Lore/Combat/Schedule tabs. Ask Owen (or Finn/Will, the other GMs) if you want edit rights or a new campaign seeded. Have fun — this is v1.0-hub, it’s stable, and your edits are live-synced.

*Tip: Keep your physical books/dice/minis handy. The Hub tracks; you play.*
