# ForgeSteel — Draw Steel 10-Player Party & Shared Retainer Guide

This repository hosts Owen's sovereign **Party Edition** fork of [Forge Steel](https://github.com/silverlynx18/forgesteel) for the MCDM *Draw Steel* tabletop RPG, backed by a central FastAPI + SQLAlchemy WAL synchronization and resource-pool server (`owen-forgesteel.service` on Node B port `8093`).

---

## 1. Live Endpoints

| Surface | URL | Notes |
| :--- | :--- | :--- |
| **Tailscale (Players & Director)** | `http://100.95.142.34:8093` | Accessible from any device on the Tailnet |
| **Interactive API & Schema Console** | `http://100.95.142.34:8093/docs` | Swagger UI to inspect/test Parties, Retainers, Heroes & Resource Pools |
| **Home LAN Direct** | `http://192.168.0.117:8093` | Local Wi-Fi / LAN access on Node B (`mini`) |
| **Git Mirror (Sovereign)** | `/home/owen/vaults/forgesteel.git` (`https://graph.ryuns.net`) | Canonical bare Git repository |

Service management on Node B:
```bash
systemctl --user status owen-forgesteel.service
systemctl --user restart owen-forgesteel.service
/home/owen/apps/forgesteel/.venv/bin/pytest -q /home/owen/apps/forgesteel/backend_sync/tests
```

---

## 2. Why This Fork Exists (What Changed vs. Upstream Forge Steel)

Upstream Forge Steel stores character data purely in local browser storage and ties companions to a single hero sheet. Our hosted fork adds three core multiplayer capabilities:

1. **Shared Party Retainer Roster (`Party.retainers` + `HeroRetainerAssignment`):**
   - Retainers are full companions with independent Draw Steel characteristics (`might`, `agility`, `reason`, `intuition`, `presence`), `stamina_max` / `stamina_current` / `stamina_temp`, `recoveries_max` / `recoveries_current`, and Tier 1 / Tier 2 / Tier 3 ability outcomes.
   - Instead of duplicating sheets under `hero.retainers`, retainers belong to the **Party** and link many-to-many with Heroes across sessions (`POST /api/assignments`). Any hero can mentor or travel with a party retainer without losing live combat stamina state.
2. **10-Player Concurrent Party Resource Pool (`backend_sync/resource_pool.py`):**
   - Up to 10 players and the Director can simultaneously spend, gain, or transfer shared party **Stamina** (clamped to `[0, stamina_max]`), **Gold**, and **Supplies** without race conditions or lost updates.
   - Protected by **three concurrency layers**:
     1. Per-party in-process `RLock` (`party_guard`), acquired in deterministic sorted `party_id` order so cross-party transfers never deadlock.
     2. Single-statement guarded atomic SQL (`UPDATE party_resources SET gold = gold + :delta WHERE party_id = :pid AND gold + :delta >= 0`), rejecting overdrafts with `HTTP 409 Conflict` (`InsufficientResources`) without partial writes.
     3. SQLite `WAL` journal mode + `30s` `busy_timeout` + exponential retry backoff (`MAX_LOCK_RETRIES = 8`).
3. **Offline-First Bidirectional Sync (`POST /api/sync`):**
   - Clients can edit sheets offline (IndexedDB / `localforage`) and push changesets with `last_synced_at`.
   - Reconciles concurrent edits deterministically via UTC Last-Write-Wins (`CLIENT_APPLIED` vs. `SERVER_PRESERVED` conflict receipts) and propagates deletions safely via `is_deleted` tombstones.

---

## 3. Core Party & Resource Pool API Quickstart

### Seed or Inspect a Party Resource Pool
```bash
# Seed initial party pool
curl -X POST http://100.95.142.34:8093/api/parties/<PARTY_ID>/resources/seed \
  -H "Content-Type: application/json" \
  -d '{"stamina": 60, "stamina_max": 100, "gold": 250, "supplies": 15}'

# Read live balances
curl http://100.95.142.34:8093/api/parties/<PARTY_ID>/resources
```

### Spend, Gain, or Transfer Resources Atomically
```bash
# Spend 40 gold and 3 supplies (returns HTTP 409 if pool cannot afford it)
curl -X POST http://100.95.142.34:8093/api/parties/<PARTY_ID>/resources/spend \
  -H "Content-Type: application/json" \
  -d '{"stamina": 0, "gold": 40, "supplies": 3}'

# Gain 25 stamina (clamped automatically at stamina_max) and 100 gold
curl -X POST http://100.95.142.34:8093/api/parties/<PARTY_ID>/resources/gain \
  -H "Content-Type: application/json" \
  -d '{"stamina": 25, "gold": 100, "supplies": 0}'

# Atomic transfer between two adventuring parties (deadlock-free)
curl -X POST http://100.95.142.34:8093/api/parties/<SOURCE_PARTY_ID>/resources/transfer \
  -H "Content-Type: application/json" \
  -d '{"to_party_id": "<DEST_PARTY_ID>", "stamina": 0, "gold": 50, "supplies": 5}'
```
