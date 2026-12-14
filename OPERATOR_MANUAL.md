# Forge Steel (`forgesteel`) — Operator Manual

- **Status:** Canonical (`verified` against `/home/owen/apps/forgesteel` at `feat/wp32-manual-and-backup-cli`, 2026-12-14)
- **Owner:** Owen Martin (Executive Strategy) · **Specialist:** `forgesteel`
- **Workspace:** `/home/owen/apps/forgesteel`
- **Port / Runtime:** `http://127.0.0.1:8093` (systemd user unit `owen-forgesteel.service`)
- **Authority order:** `/home/owen/morris-hq/COMMAND_CHARTER.md` → `DECISIONS/D-006_surge_lessons_and_nous_provider.md` → `/home/owen/morris-hq/MANUALS/OPERATIONS_MANUAL.md` → this manual → per-repo `AGENTS.md`.
- **Rule:** This manual is the repo-specific adapter to the Uniform Operations Manual. It codifies what is already live and verified; it does not create new strategy. Strategy and contracts live in `/home/owen/morris-hq/CONTRACTS/` and `DECISIONS/`.
- **Epistemic tags used below:** `verified` = checked against live files/commands; `historical` = prior state, re-check before relying on it.

---

## 1. Service Inventory & Topology

| Surface | Value (`verified`) |
|---|---|
| FastAPI app | `backend_sync/server.py` (`Forge Platinum — Multi-System TTRPG Campaign Hub`, v1.0.0) |
| Listener | `0.0.0.0:8093` (`PORT` env, default `8093`; uvicorn launched from `python backend_sync/server.py`) |
| Systemd unit | `/home/owen/.config/systemd/user/owen-forgesteel.service` — `WorkingDirectory=/home/owen/apps/forgesteel`, `EnvironmentFile=-/home/owen/apps/forgesteel/.env`, `ExecStart=/home/owen/apps/forgesteel/.venv/bin/python backend_sync/server.py`, `Restart=always`, `RestartSec=3`, `Environment=PYTHONUNBUFFERED=1`, `Environment=PORT=8093` |
| Secondary unit | `forge-steel-discord.service` (Discord companion bot `backend_sync/discord_bot.py`; optional, runs from the Meshy worktree) |
| Primary DB | `/home/owen/apps/forgesteel/data/forgesteel.db` (`FORGESTEEL_DATABASE_URL` overrides; `backend_sync/database.py`) |
| DB mode | SQLite WAL (`journal_mode=WAL`, `busy_timeout=30000`, `synchronous=NORMAL`, `foreign_keys=ON`) |
| UI routes | `/` multi-system hub UI (`backend_sync/hub_ui.html`); `/forgesteel/` built React SPA from `dist/`; `/legacy-dashboard` legacy party view; `/docs` OpenAPI |
| Health | `GET /api/health` and `GET /health` → `{"status":"healthy","service":"forgesteel-central-db",...}` |
| Public edge | Cloudflare Tunnel host `games.ryuns.net` → `:8093`; LAN/Tailscale direct access also supported |
| Media dirs | `data/imports/` (uploaded sheets), `data/backups/` (SQLite/JSON backups), `MESHY_MINIS_DIR` (`/mnt/storage/3d-prints/meshy-miniatures`) |
| Secrets | `.env` (`0600`, git-ignored): `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`, `DISCORD_BOT_TOKEN`, `FORGESTEEL_SESSION_SECRET` (fallback: generated `data/.session_secret`, `0600`) |

### 1.1 Service control (owner-level; never baked into unattended scripts)

```bash
# Status / logs (user systemd, no sudo)
systemctl --user status owen-forgesteel.service
journalctl --user -u owen-forgesteel.service -n 100 --no-pager

# Health probe
curl -fsS http://127.0.0.1:8093/api/health

# Restart (owner action — Tier-2 red gate per Operations Manual §6)
systemctl --user restart owen-forgesteel.service
```

`verified`: on 2026-12-14 `ss -ltnp` shows `0.0.0.0:8093`, `/api/health` returned `{"status":"healthy",...}`.

---

## 2. Application Layers

| Layer | Files | Responsibility |
|---|---|---|
| Entry / middleware / legacy | `backend_sync/server.py` | `FastAPI app`, CORS, public-edge Discord gate middleware, legacy `Party`/`Hero`/`Retainer`/`Assignment`/`/api/sync`/resource-pool routes, SPA mount, `/api/health` |
| Hub router | `backend_sync/hub_router.py` | Auth endpoints, campaigns, members, characters, character import, lore + Obsidian sync, dice rolls, compendium, minis, WebSocket `/ws/campaigns/{id}` |
| Lifecycle router | `backend_sync/lifecycle_router.py` | Session-0 charter, live encounters & combatants, clocks/fronts, loot/XP ledger, session recaps |
| Scheduling router | `backend_sync/scheduling_router.py` | Unfiltered system character pool (`/api/characters`, `/api/systems/{id}/characters`, upload-sheet), scheduling polls, availability, votes, `.ics` import, public `calendar.ics` |
| Bridge | `backend_sync/forgesteel_bridge.py` | Hydrating `/forgesteel/?hero_id=` bridge from Forge Steel SPA to hub characters |
| Auth | `backend_sync/auth_discord.py` | Discord OAuth2 exchange, HMAC session cookies, dev-login, Cloudflare edge detection, guild-membership verification |
| Systems | `backend_sync/systems/*.py` | Seven isolated native TTRPG dice/state engines (see §4) |
| Models | `backend_sync/hub_models.py`, `backend_sync/models.py` | ORM tables + Pydantic schemas for hub and legacy tables |
| Sync / pool | `backend_sync/sync_service.py`, `backend_sync/resource_pool.py` | Offline conflict resolution, atomic party resource pool |
| Backup CLI | `backend_sync/backup_verify.py` | Lossless JSON export/import/verify + SQLite snapshot (see §7) |
| Compendium / seed | `backend_sync/compendium_indexer.py`, `seed_all_campaigns.py` | Reference-data indexing and seeding |

---

## 3. API Surface Map (Quick Orientation)

- **Auth:** `GET /api/auth/me`, `GET /api/auth/discord/login`, `GET /api/auth/discord/callback`, `POST /api/auth/dev-login`, `POST /api/auth/logout`
- **Campaigns:** `GET|POST /api/campaigns`, `GET|PUT /api/campaigns/{id}`, `POST /api/campaigns/join/{invite_code}`, `GET /api/campaigns/{id}/members`, `PUT /api/campaigns/{id}/members/{discord_id}/role`, `PATCH /api/campaigns/{id}/charter`
- **Characters:** `GET|POST /api/campaigns/{id}/characters`, `PUT|DELETE /api/campaigns/{id}/characters/{char_id}`, `POST /api/campaigns/{id}/characters/import` (`ds-hero | oggdude-xml | json`); unfiltered pool `GET /api/characters`, `POST /api/systems/{system_id}/characters`, `POST /api/systems/{system_id}/upload-sheet`
- **Lore:** `GET|POST /api/campaigns/{id}/lore`, `PUT /api/campaigns/{id}/lore/{lore_id}`, `POST /api/campaigns/{id}/lore/sync-obsidian`
- **Dice:** `GET /api/campaigns/{id}/rolls`, `POST /api/campaigns/{id}/roll`, `POST /api/campaigns/{id}/sw-ffg/destiny/flip`, `POST /api/campaigns/{id}/shadowdark/torch`
- **Combat:** `GET|POST /api/campaigns/{id}/encounters`, `PATCH /api/campaigns/{id}/encounters/{eid}`, `POST .../add-party`, `POST|PATCH|DELETE .../combatants[/{cid}]`, `POST .../next-turn`
- **Clocks/Ledger/Recaps:** `GET|POST /api/campaigns/{id}/clocks`, `PATCH|DELETE .../clocks/{clk}`, `GET|POST /api/campaigns/{id}/ledger`, `DELETE .../ledger/{ldg}`, `GET|POST /api/campaigns/{id}/recaps`
- **Scheduling:** `GET|POST /api/campaigns/{id}/polls`, `PUT .../polls/{poll}/availability`, `POST .../polls/{poll}/import-ics|vote|confirm|post-discord-vote`, `GET /api/campaigns/{id}/calendar.ics` (public read-only feed)
- **Compendium / Minis:** `GET /api/compendium/stats|search|entry/{id}`, `GET /api/minis`, `GET /api/minis/file/{rel_path}`
- **Live updates:** `WS /ws/campaigns/{campaign_id}`
- **Legacy:** `/api/parties`, `/api/heroes`, `/api/retainers`, `/api/assignments`, roster composites, `/api/parties/{id}/roster`, `/api/parties/{id}/resources` (+ seed/adjust/transfer), `/api/sync`

Canonical interactive reference: `http://127.0.0.1:8093/docs`.

---

## 4. The Seven Isolated Native TTRPG Systems

All seven systems are registered in `hub_models.SYSTEM_IDS` (`SYSTEM_IDS` tuple) and validated by the `SystemId` literal (`unknown system_id` → HTTP 422). Each campaign row carries its own `system_id`; characters inherit it and are strictly campaign-scoped. Default campaign `state_json` comes from each system's own engine helper in `hub_router._default_state_for_system` — **no cross-system state bleed**.

| `system_id` | Display name | Native engine (`backend_sync/systems/`) | Default state markers (`verified`) |
|---|---|---|---|
| `draw-steel` | Draw Steel | `draw_steel.py`: `roll_draw_steel_power` (2d10 power roll, edges/banes, tiers 1–3, crit), `parse_draw_steel_hero` (`.ds-hero` normalization) | `hero_tokens`, `victories` |
| `sw-ffg` | Star Wars FFG | `sw_ffg.py`: `roll_sw_ffg_pool` (narrative dice), `flip_destiny_pool`, `parse_oggdude_character_xml` | `destiny_pool` |
| `sw-d6` | Star Wars D6 | `sw_d6.py`: `roll_sw_d6` (wild die, MAP, Force Point/Character Point), `parse_d6_code` | `imperial_heat` |
| `dnd-5e` | D&D 5e (2014 & 2024 SRD) | `dnd_5e.py`: `roll_dnd_5e` (dice expressions, advantage/disadvantage, critical/fumble) | `initiative_tracker`, `party_gold_gp` |
| `shadowdark` | Shadowdark | `shadowdark.py`: `roll_shadowdark`, `update_torch_state`, `torch_status` (live torch timer reflected in campaign response as `torch_live`) | `torch` |
| `dolmenwood` | Dolmenwood (OSE) | `dolmenwood.py`: `roll_dolmenwood` (d20, skill d6, morale 2d6), `compute_encumbrance` (coin thresholds 400/800/1200/1600) | `season`, `weather`, `current_hex`, `day_count`, `forging_days_remaining` |
| `avatar-legends` | Avatar Legends (PbtA) | `avatar_legends.py`: `roll_avatar_legends` (2d6, strong/weak hit/miss), `AVATAR_CONDITIONS` | `era`, `scope`, `session_number`, `white_lotus_cover` |

Operational rules:
- Treat systems as **isolated**: never copy `state_json` or sheet shapes across systems; each engine owns its own defaults and roll output.
- Unknown `system_id` is rejected at schema level (HTTP 422) — do not bypass by writing rows directly.
- Character creation is open within a campaign to all campaign members (trusted-group, West Marches style); `updated_by`/`updated_at` is audit metadata, not a write lock.

---

## 5. Discord Server-Member Auth Gate

### 5.1 Public-edge gate (HTTP middleware in `server.py`)

A request is treated as **public edge** when **any** of these is true (`auth_discord.is_public_edge_request`):
- `CF-Connecting-IP` header present, or
- `CF-Ray` header present, or
- `Host` (hostname part, port stripped, case-insensitive) equals `games.ryuns.net`.

For any public-edge request whose path starts with `/api/`, the middleware enforces:

1. **Allowlist** (no session required): `/api/health`, `/api/auth/me`, `/api/auth/discord/login`, `/api/auth/discord/callback`, `/api/auth/logout`, and any path ending in `/calendar.ics`.
2. **Session check:** `fs_hub_session` cookie must verify (HMAC-SHA256 over base64url payload `{"sub": discord_id, "exp": ...}`, 30-day TTL) → otherwise `401 {"detail": "Sign in with Discord required."}`.
3. **Server-member check:** a `HubUser` row must exist for that `discord_id` → otherwise `403 {"detail": "Discord server membership required."}`.
4. **Dev-login is blocked on the edge** (`POST /api/auth/dev-login` → `403`), and remains available only for direct LAN/Tailscale/off-edge use.

Non-`/api/` paths (e.g. `/`, `/forgesteel/`, static assets) are not intercepted by the API gate.

### 5.2 Session & OAuth mechanics (`auth_discord.py`, `hub_router.py`)

- **OAuth flow:** `/api/auth/discord/login` redirects to Discord authorize (`identify` scope, state token), callback exchanges the code via `DISCORD_CLIENT_ID`/`DISCORD_CLIENT_SECRET` and `DISCORD_REDIRECT_URI`, fetches `/users/@me`, upserts `HubUser`, and sets `fs_hub_session` (`HttpOnly`, `SameSite=lax`, `Secure` on HTTPS/X-Forwarded-Proto).
- **Session secret:** `FORGESTEEL_SESSION_SECRET` env; if unset, a stable 64-hex secret is persisted at `data/.session_secret` (`0600`).
- **Owner promotion:** magic owner Discord id `181215414229925888` is promoted to `gm` on existing campaigns by matching `CampaignMember.discord_id` (never `user_id` — that column does not exist).
- **Guild verification helper:** `verify_bot_guild_membership()` returns `True` immediately for any `discord_id` already present in `users`; otherwise it pages `GET /users/@me/guilds` and `GET /guilds/{gid}/members/{discord_id}` with `Authorization: Bot $DISCORD_BOT_TOKEN` against `https://discord.com/api/v10`. Missing token or non-200 → `False`.
- **Known limitation (`verified` WP-21):** the edge middleware gates on the existence of a `HubUser` row, not a live per-request Discord guild re-check. Revoked guild members with an existing account remain able to use an unexpired session until the cookie expires (30 days) or the row is removed.
- **No secrets in logs/reports/commits.** `.env` is git-ignored and `0600`; never paste tokens into QA reports, Kanban metadata, or chat.

### 5.3 Local/LAN operation

- Direct LAN/Tailscale requests (no Cloudflare headers, host ≠ `games.ryuns.net`) are **not** gated; `POST /api/auth/dev-login` creates a local test user for QA.
- For production-facing exposure always route through the Cloudflare tunnel (`games.ryuns.net`) so the edge gate applies.

---

## 6. Data & Storage Notes

- **Canonical DB:** `data/forgesteel.db` (WAL mode — `-wal`/`-shm` sidecars appear alongside it while running; never copy only the `.db` file while live, use the backup CLI or `sqlite3` backup API).
- **Tables backed up by `backup_verify.py` (19):** `users`, `parties`, `party_resources`, `heroes`, `retainers`, `hero_retainer_assignments`, `campaigns`, `campaign_members`, `characters`, `campaign_lore`, `roll_log`, `encounters`, `combatants`, `campaign_clocks`, `ledger_entries`, `session_recaps`, `schedule_polls`, `schedule_availability`, `schedule_votes`.
- **Excluded from JSON export:** `compendium_entries` (large read-only reference index), uploaded files under `data/imports/`, and minis under `MESHY_MINIS_DIR`. The `backup` subcommand's SQLite snapshot includes everything in the database.
- **Soft-deleted rows are preserved** in exports (lossless); never filter `is_deleted` during backup.
- **Schema version:** backup JSON carries `schema: "forgesteel-backup"`, `schema_version: 1`, plus `counts`. Changing table columns requires bumping `SCHEMA_VERSION` and updating `TABLE_MODELS`.
- **Permissions:** `data/.session_secret` and `.env` are `0600`; SQLite snapshots written by the CLI are `0600`.

---

## 7. Backup / Restore Workflow

Tool: `backend_sync/backup_verify.py` (stdlib + project SQLAlchemy models, no new dependencies). Run from repo root with the project venv Python.

### 7.1 CLI reference (`verified`)

```bash
cd /home/owen/apps/forgesteel
PY=.venv/bin/python
CLI=backend_sync/backup_verify.py

# List campaigns in a DB
$PY $CLI list
$PY $CLI list --db /path/to/other.db

# Export everything (all 19 tables) to canonical JSON
$PY $CLI export --out data/backups/forgesteel-$(date -u +%Y%m%d-%H%M%S).json

# Export one campaign (+ its members/users/lore/encounters/... and linked legacy party)
$PY $CLI export --campaign <campaign_id> --out /tmp/campaign.json

# Import a backup JSON into a fresh or existing DB (creates tables if absent)
$PY $CLI import --db /tmp/restored.db --in /path/to/backup.json
$PY $CLI import --db /tmp/restored.db --in /path/to/backup.json --on-conflict skip|replace

# Prove losslessness: export live -> import into fresh temp DB -> re-export -> exact compare
$PY $CLI verify
$PY $CLI verify --db /path/to/db.db --campaign <campaign_id>

# Check a backup file still matches the live DB exactly (exit 1 on any diff)
$PY $CLI verify --in /path/to/backup.json
$PY $CLI verify --db /path/to/db.db --in /path/to/backup.json --campaign <campaign_id>

# Full backup: JSON export + consistent online SQLite snapshot (WAL-safe, 0600) + self-verify
$PY $CLI backup --out-dir data/backups --prefix forgesteel-20261214
$PY $CLI backup --out-dir data/backups --campaign <campaign_id> --prefix wp32-test
```

`--db` may be placed before or after the subcommand; default is `/home/owen/apps/forgesteel/data/forgesteel.db`. Exit codes: `0` = pass, `1` = verification mismatch (diff lines printed), `2` = usage/data error (unknown schema, conflict in default mode, missing file).

### 7.2 What "lossless" guarantees (`verified` by `test_wp32_backup_roundtrip.py`, 12 tests)

- **Field-level identity:** every ORM column of the 19 tables, including nested JSON (`state_json`, `summary_json`, `sheet_json`, `tags_json`, `result_json`, `conditions_json`, `abilities`, `slots_json`, `vote_options_json`, `available_slots_json`), lists, dicts, booleans, `null`, integers, floats, unicode (`Æthelflæd 日本語`, `Ünïcødé — 星`), and full-microsecond ISO-8601 datetimes.
- **Row identity:** primary keys preserved; row order canonicalized by PK; JSON keys sorted for comparison, so identical data compares byte-identical.
- **Scope identity:** a `--campaign` export contains only that campaign's rows plus its referenced `users` and `legacy_party_id` legacy rows (party/resources/heroes/retainers/assignments).
- **Round-trip proof:** `verify` imports into a temporary SQLite DB, re-exports, and compares canonical tables; any missing/unexpected/changed row is reported per table.
- **Conflict modes on import:** default `error` raises on any existing PK; `skip` is idempotent (inserts only new rows); `replace` deletes + reinserts matching PKs.
- **Historical referential orphans are preserved, not hidden:** the live DB carries legacy rows with dangling FK references (e.g. scheduling/test rows whose `campaign_members.discord_id` or `schedule_polls.campaign_id` has no parent row; `verified` 2026-12-14: 165 rows fail `PRAGMA foreign_key_check`). `import` restores the exact rows faithfully with FK enforcement off for the restore connection; the application's normal connections still run `foreign_keys=ON`. Do not "clean up" orphans during restore without owner approval.

### 7.3 Standard runbook

**Routine backup (no service stop required):**
```bash
cd /home/owen/apps/forgesteel
.venv/bin/python backend_sync/backup_verify.py backup --out-dir data/backups
# verify the JSON side against the live DB independently
.venv/bin/python backend_sync/backup_verify.py verify --in data/backups/<stem>.json
curl -fsS http://127.0.0.1:8093/api/health
```

**Restore drill (never restore over the live DB while the service is writing):**
```bash
# 1. Restore into a scratch DB and prove round-trip
.venv/bin/python backend_sync/backup_verify.py import --db /tmp/fs-restore-test.db --in data/backups/<stem>.json
.venv/bin/python backend_sync/backup_verify.py verify --db /tmp/fs-restore-test.db
# 2. Confirm what you expect is there
.venv/bin/python backend_sync/backup_verify.py list --db /tmp/fs-restore-test.db
```

**Actual restore (Tier-2 red gate — requires Owen approval):**
1. Quiesce writes: `systemctl --user stop owen-forgesteel.service` (owner action).
2. Preserve the current DB first: `cp data/forgesteel.db data/backups/forgesteel-pre-restore-<ts>.db` (also copy `-wal`/`-shm` if present, or use `backup_verify.py backup` before stopping).
3. Restore: either copy the verified `.sqlite` snapshot over `data/forgesteel.db` (**remove stale `-wal`/`-shm` next to it**), or `backup_verify.py import --db data/forgesteel.db --in <backup>.json --on-conflict replace` for a targeted/JSON restore.
4. Start the service (`systemctl --user start owen-forgesteel.service`), then run `backup_verify.py verify --in <backup>.json` and `curl -fsS http://127.0.0.1:8093/api/health`; inspect the UI (`http://127.0.0.1:8093/`) in a browser before declaring done (Closed-Loop Visual Verification).

**Failure escalation:** a failed verify after restore = Strike 1. Do not overwrite the pre-restore copy; keep both DBs and report the exact diff lines to Owen via `QA_AUDITS/` and `BLOCKED_ON_OWEN.md`.

---

## 8. Verification Gates & Receipts

Every Forge Steel work package must return:
- **Single-command test runner:** `.venv/bin/python -m pytest -q` from repo root (`pytest.ini`: `pythonpath = backend_sync`, `testpaths = backend_sync/tests`; `conftest.py` prunes foreign site-packages from `sys.path`). Reported output must show `100%` pass with real counts.
- **Backup CLI proof:** `backup_verify.py verify` (or `verify --in <file>`) exit `0` with `PASS:` output captured verbatim.
- **Live service proof:** `curl -fsS http://127.0.0.1:8093/api/health` and, for UI changes, a rendered-frame check.
- **Git receipts:** clean commit on a `feat/...` branch, `git diff --stat`, branch/HEAD SHA; never `main`, never push remotes.
- **QA report:** `/home/owen/morris-hq/QA_AUDITS/2026-12-14_<slug>.md` plus `<report>.md.sha256` generated **after** final write (`cd QA_AUDITS && sha256sum -c <file>.sha256`).
- **Resume-on-Touch:** after completion run `python3 /home/owen/morris-hq/ops/update_project_state.py --slug forgesteel --note "<verified summary>"`.

Safety boundaries carried from D-006 / Operations Manual:
- Never commit to `main`/`master`; never push remotes without owner gate.
- Do not delete `backend_src/` or `lambdas/` (untracked legacy artifacts, preserved by decision).
- No secrets/tokens in reports, commits, metadata, or chat; no `sudo`; no service restarts outside a granted contract.
- Never silently delete or overwrite dirty/unique data; preserve pre-restore snapshots.

---

## 9. Quick Reference

```bash
# Health
curl -fsS http://127.0.0.1:8093/api/health

# Full test suite
cd /home/owen/apps/forgesteel && .venv/bin/python -m pytest -q

# Backup + verify (read-only against live DB)
.venv/bin/python backend_sync/backup_verify.py backup --out-dir data/backups
.venv/bin/python backend_sync/backup_verify.py verify

# Campaign listing / scoped export
.venv/bin/python backend_sync/backup_verify.py list
.venv/bin/python backend_sync/backup_verify.py export --campaign <id> --out /tmp/campaign.json

# Service logs / status
systemctl --user status owen-forgesteel.service
journalctl --user -u owen-forgesteel.service -n 100 --no-pager

# DB file permissions
stat -c '%a %n' data/forgesteel.db data/.session_secret .env
```

---

*End of Forge Steel Operator Manual. Repo-specific changes to safety boundaries, ports, auth policy, or backup scope require Owen approval and a decision record.*
