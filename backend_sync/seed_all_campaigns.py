"""Idempotent master seeder for all of Owen's real TTRPG campaigns across 7 native systems.

Sources unified:
- Obsidian Vault (Drawsteel.md, Shadowdark.md, Keep Notes/Star wars plot hook.md, Keep Notes/Avatar rpg.md, 2026-07-29 TTRPG Archive)
- Google Drive / Local Archive (026_Draw_Steel_Plan, 029_Player_Guide [Rengali Academy], 031_Dolmenwood_Hunter_Inventory)
- Gemini Notebooks (Forge Steel, Star Wars D6 Martial Arts Revised & Expanded, Dolmenwood, Avatar Legends RPG)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy.orm.attributes import flag_modified
from database import Base, SessionLocal, engine
from hub_models import (
    Campaign,
    CampaignCharacter,
    CampaignClock,
    CampaignLore,
    CampaignMember,
    Combatant,
    Encounter,
    HubUser,
    LedgerEntry,
    SessionRecap,
    new_id,
    utcnow,
)
from systems import (
    default_avatar_legends_state,
    default_dolmenwood_state,
    default_shadowdark_state,
    default_sw_d6_state,
    default_sw_ffg_state,
)


def ensure_user(db, discord_id: str, username: str, display_name: str) -> HubUser:
    u = db.query(HubUser).filter(HubUser.discord_id == discord_id).first()
    if not u:
        u = HubUser(discord_id=discord_id, username=username, display_name=display_name, created_at=utcnow(), last_login_at=utcnow())
        db.add(u)
        db.flush()
    return u


def ensure_member(db, campaign_id: str, discord_id: str, role: str = "player"):
    m = db.query(CampaignMember).filter(CampaignMember.campaign_id == campaign_id, CampaignMember.discord_id == discord_id).first()
    if not m:
        db.add(CampaignMember(id=new_id("mem-"), campaign_id=campaign_id, discord_id=discord_id, role=role, joined_at=utcnow()))


def ensure_campaign(db, invite_code: str, name: str, system_id: str, description: str, state_json: dict, gm_discord_id: str) -> Campaign:
    c = db.query(Campaign).filter(Campaign.invite_code == invite_code).first()
    if not c:
        c = Campaign(
            id=new_id("camp-"),
            name=name,
            system_id=system_id,
            description=description,
            invite_code=invite_code,
            state_json=state_json,
            created_by=gm_discord_id,
            created_at=utcnow(),
            updated_at=utcnow(),
            is_deleted=False,
        )
        db.add(c)
        db.flush()
    else:
        st = dict(c.state_json or {})
        if "charter" not in st and "charter" in state_json:
            st["charter"] = state_json["charter"]
            c.state_json = st
            flag_modified(c, "state_json")
    ensure_member(db, c.id, gm_discord_id, "gm")
    return c


def ensure_character(db, campaign_id: str, system_id: str, name: str, player_name: str, summary: dict, sheet: dict):
    ch = (
        db.query(CampaignCharacter)
        .filter(CampaignCharacter.campaign_id == campaign_id, CampaignCharacter.name == name, CampaignCharacter.is_deleted == False)
        .first()
    )
    if not ch:
        ch = CampaignCharacter(
            id=new_id("char-"),
            campaign_id=campaign_id,
            system_id=system_id,
            name=name,
            player_name=player_name,
            summary_json=summary,
            sheet_json=sheet,
            updated_by="owen-gm",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(ch)
        db.flush()
    else:
        merged_sum = dict(ch.summary_json or {})
        merged_sum.update(summary)
        ch.summary_json = merged_sum
        flag_modified(ch, "summary_json")
        if sheet:
            merged_sh = dict(ch.sheet_json or {})
            merged_sh.update(sheet)
            ch.sheet_json = merged_sh
            flag_modified(ch, "sheet_json")
    return ch


def ensure_lore(db, campaign_id: str, category: str, title: str, body: str, gm_only: bool = False, tags: list | None = None):
    row = (
        db.query(CampaignLore)
        .filter(CampaignLore.campaign_id == campaign_id, CampaignLore.title == title, CampaignLore.is_deleted == False)
        .first()
    )
    if not row:
        db.add(
            CampaignLore(
                id=new_id("lore-"),
                campaign_id=campaign_id,
                category=category,
                title=title,
                markdown_body=body,
                gm_only=gm_only,
                tags_json=tags or [],
                updated_by="owen-gm",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )


def ensure_clock(db, campaign_id: str, title: str, kind: str, filled: int, total: int, notes: str = "", gm_only: bool = False):
    row = db.query(CampaignClock).filter(CampaignClock.campaign_id == campaign_id, CampaignClock.title == title).first()
    if not row:
        db.add(
            CampaignClock(
                id=new_id("clk-"),
                campaign_id=campaign_id,
                title=title,
                kind=kind,
                segments_filled=filled,
                segments_total=total,
                status="active",
                gm_only=gm_only,
                notes=notes,
                updated_by="owen-gm",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )


def ensure_ledger(db, campaign_id: str, kind: str, title: str, qty: int, weight_coins: int, holder: str, notes: str = ""):
    row = (
        db.query(LedgerEntry)
        .filter(LedgerEntry.campaign_id == campaign_id, LedgerEntry.title == title, LedgerEntry.holder == holder)
        .first()
    )
    if not row:
        db.add(
            LedgerEntry(
                id=new_id("ldg-"),
                campaign_id=campaign_id,
                kind=kind,
                title=title,
                quantity=qty,
                weight_coins=weight_coins,
                holder=holder,
                notes=notes,
                gm_only=False,
                updated_by="owen-gm",
                created_at=utcnow(),
            )
        )


def ensure_recap(db, campaign_id: str, session_number: int, title: str, summary_md: str, gm_notes_md: str = "", highlights: str = ""):
    row = (
        db.query(SessionRecap)
        .filter(SessionRecap.campaign_id == campaign_id, SessionRecap.session_number == session_number)
        .first()
    )
    if not row:
        db.add(
            SessionRecap(
                id=new_id("rec-"),
                campaign_id=campaign_id,
                session_number=session_number,
                title=title,
                played_at="",
                summary_md=summary_md,
                gm_notes_md=gm_notes_md,
                highlights=highlights,
                updated_by="owen-gm",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )


def run():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # Ensure core friend group users
        owen = ensure_user(db, "owen-gm", "owen", "Owen")
        for did, uname, dname in [
            ("friend-will", "will", "Will"),
            ("friend-pono", "pono", "Pono"),
            ("friend-chris", "chris", "Chris"),
            ("friend-finn", "finn", "Finn"),
        ]:
            ensure_user(db, did, uname, dname)

        # ------------------------------------------------------------------
        # 1. Enrich Draw Steel — The Sovereign Vanguard (DRAWSTL1)
        # ------------------------------------------------------------------
        vanguard = db.query(Campaign).filter(Campaign.invite_code == "DRAWSTL1").first()
        if vanguard:
            st = dict(vanguard.state_json or {})
            st.setdefault(
                "charter",
                {
                    "pitch": "Heroic tactical fantasy in Orden — The Sovereign Vanguard with Basilisk retainers Bonecrusher & Sweetie.",
                    "house_rules": "Open party sheet visibility; Victories convert to XP on Respite; Retainers act alongside their mentors.",
                    "safety_tools": "Lines & Veils + X-Card (respectful table).",
                    "seat_policy": "Core crew: Owen, Will, Pono, Chris, Finn.",
                    "starting_level": "Level 1–2 (1st Echelon)",
                },
            )
            vanguard.state_json = st
            flag_modified(vanguard, "state_json")

            ensure_character(
                db,
                vanguard.id,
                "draw-steel",
                "cenifonia",
                "Party Member",
                {
                    "ancestry": "Revenant (Hakaan)",
                    "class": "Null (Metakinetic)",
                    "level": 1,
                    "stamina_current": 21,
                    "stamina_max": 21,
                    "recoveries_current": 8,
                    "recoveries_max": 8,
                    "heroic_resource_name": "Discipline",
                    "heroic_resource": 2,
                    "victories": 2,
                    "xp": 7,
                    "complication": "Frostheart (Cold Immunity, Fire Weakness)",
                },
                {
                    "culture": {"environment": "Wilderness", "organization": "Bureaucratic", "upbringing": "Noble"},
                    "career": "Warden (Betrayed, 120 Project Points)",
                    "languages": ["Anjali", "Axiomatic", "Caelian"],
                    "characteristics": {"Agility": 2, "Intuition": 2},
                    "potency": {"weak": 0, "average": 1, "strong": 2},
                    "abilities": [
                        "Null Field (Inertial Anchor / Synaptic Break)",
                        "Inertial Shield (Half damage; 1 Discipline reduces potency by 1)",
                        "Inertial Step (5+A / 7+A / 9+A)",
                        "Phase Inversion Strike (Teleport adjacent + Push 2/4/6)",
                        "Chronal Spike (3 Discipline, 7+A + shift half speed)",
                        "Phase Strike (5 Discipline, psychic + out of phase)",
                    ],
                },
            )
            ensure_character(
                db,
                vanguard.id,
                "draw-steel",
                "Hourghty",
                "Party Member",
                {
                    "ancestry": "Wode Elf",
                    "class": "Elementalist",
                    "level": 2,
                    "traits": "Wode Elf Glamor, Forest Walk, Quick and Brutal, Mage's Apprentice",
                },
                {
                    "languages": ["Caelian", "Yllyric"],
                    "signature_trait": "Wode Elf Glamor (edge on hide/sneak; bane to search)",
                    "notes": "Sweetie and Bonecrusher achieved a breakthrough on their project.",
                },
            )
            ensure_clock(db, vanguard.id, "Bonecrusher & Sweetie Project Breakthrough", "quest", 4, 6, "Basilisk retainers achieved a breakthrough on their downtime project.")

        # ------------------------------------------------------------------
        # 2. Draw Steel — The Condemned (CONDEMN1)
        # ------------------------------------------------------------------
        condemned = ensure_campaign(
            db,
            invite_code="CONDEMN1",
            name="Draw Steel — The Condemned",
            system_id="draw-steel",
            description="Episodic 4–6 session antihero suicide mission out of The Cauldron prison in Capital to thwart Ajax the Invincible's newest plan to conquer Orden.",
            state_json={
                "hero_tokens": 0,
                "victories": 0,
                "charter": {
                    "pitch": "Condemned death-row inmates in The Cauldron (Capital) fitted with arcane war-dog collars. Undertake a top-secret suicide mission to thwart Ajax the Invincible in exchange for expungement and freedom.",
                    "house_rules": "3rd-level antihero pregens; 4–6 sessions; hard cap of 5 players.",
                    "safety_tools": "Antihero tone agreed upfront; Lines & Veils.",
                    "seat_policy": "Hard max 5 players. Rotational bench priority: anyone who sits out The Condemned gets first seat priority in The Kingsmire (Boggit frog-people adventure).",
                    "schedule": "Sundays around 6pm (4–6 sessions)",
                    "starting_level": "Level 3 Pregen Dossiers",
                },
            },
            gm_discord_id=owen.discord_id,
        )
        ensure_lore(
            db,
            condemned.id,
            "location",
            "The Cauldron (Capital Maximum-Security Prison)",
            "Maximum-security prison in the city of **Capital** holding only the worst criminals in Orden. Inmates due to be hanged are pulled from their cells, fitted with arcane explosive war-dog collars, and offered a deal by a shadowy patron: delete your record and identity in exchange for surviving a suicide mission against **Ajax the Invincible**.",
            tags=["capital", "prison", "ajax"],
        )
        ensure_lore(
            db,
            condemned.id,
            "quest",
            "Next Episodic Arc: The Kingsmire (Boggits)",
            "After *The Condemned*, players take on the role of frog people known as **Boggits** defending their swamp homeland. Rumors of an ancient Dwarven ruin have drawn mercenaries from the neighboring duchy — and now the Duke himself is preparing to march in.",
            tags=["upcoming", "boggits", "kingsmire"],
        )
        ensure_clock(db, condemned.id, "Ajax's Newest Conquest Plan", "front", 2, 8, "GM Front tracking Ajax the Invincible's machinations in Orden.", gm_only=True)
        ensure_clock(db, condemned.id, "Arcane Collar Compliance", "clock", 0, 4, "Misbehave and find out what the war-dog collars do.")

        # ------------------------------------------------------------------
        # 3. Star Wars D6 — Rengali Academy Breakout (RENGALI1)
        # ------------------------------------------------------------------
        rengali_state = default_sw_d6_state()
        rengali_state["charter"] = {
            "pitch": "Imperial Naval Cadets at Rengali Sector Naval Academy discover the dark truth of the New Order, execute a sandbox breakout, stumble onto a Rebel Spymaster's hidden waypoint in the Gloom Crags, and build an underground Rebel cell.",
            "house_rules": "WEG Star Wars D6 2e Revised & Expanded: Wild Die (exploding 6s / complication on initial 1), Character Points (+1 Wild Die after roll), Force Points (2x all dice for 1 round), Multiple Action Penalty (-1D per extra action). 7D starting skill allocation across Escape Squad archetypes (Hotshot Pilot, Scoundrel/Wildcard, Slicer/Tech, Heavy/Grunt).",
            "safety_tools": "Lines & Veils; sandbox player agency on breakout vector.",
            "seat_policy": "Open collaborative friend group.",
            "starting_level": "Imperial Cadets (7D skill allocation)",
        }
        rengali = ensure_campaign(
            db,
            invite_code="RENGALI1",
            name="Star Wars D6 — Rengali Academy Breakout",
            system_id="sw-d6",
            description="Sandbox Imperial Naval Academy breakout on Rengali into an underground Rebel cell under a paranoid Area Coordinator.",
            state_json=rengali_state,
            gm_discord_id=owen.discord_id,
        )
        ensure_lore(
            db,
            rengali.id,
            "location",
            "Rengali Sector Naval Academy (Sandbox)",
            "Standardized factory-stamped Imperial architecture (predictable via *Knowledge: Imperial Bureaucracy*).\n\n- **The Databanks (Command Sector):** Slice duty rosters, falsify transfer orders, wipe holo-footage.\n- **Motor Pool & Hangars:** Speeder bikes, repulsorlift transports, training shuttles; sabotage pursuing craft.\n- **Detention Block (Security Sector):** Standardized layout; breaking out a fellow cadet can trigger the escape.\n\n**4 Escape Vectors:** Paperwork Ghost Route (*Con/Forgery*), Supply Ship Stowaways, Hangar Hijack during live-fire exercise, or Wilderness Run on stolen speeder bikes.",
            tags=["academy", "sandbox", "imperial"],
        )
        ensure_lore(
            db,
            rengali.id,
            "location",
            "Planet Rengali: Gloom Crags, Valerius Spaceport & Drop Camp Aurek-7",
            "- **The Gloom Crags (Hidden Waypoint):** Deep canyon system blocking Imperial patrol ships and confounding civilian comlinks. Houses the Rebel Area Coordinator's empty subterranean waypoint (old Clone Wars listening post).\n- **Valerius Spaceport:** Gritty trade hub patrolled by the Bureau of Ships and Services (**BoSS**), requiring sliced transponder codes for any stolen Imperial shuttle.\n- **Army Drop Camp Aurek-7:** Treacherous rocky wilderness live-fire training area.\n- **Reclamation Scrap Yard:** Ugnaught scrappers willing to trade a stolen Imperial vehicle for a battered civilian freighter.",
            tags=["rengali", "locations", "boss"],
        )
        ensure_lore(
            db,
            rengali.id,
            "npc",
            "Captain Kornov, Agent Oezix & Kelric",
            "- **Captain Kornov (Imperial Navy Antagonist):** Top-tier graduate and former TIE pilot leading the hunt. Deeply resents ISB Observation officers meddling in Navy affairs (exploitable rivalry!).\n- **Agent Oezix (ISB Surveillance Hunter):** Ruthless ISB operative recruiting eager, poorly trained informants straight from SAGroup — possibly the cadets' own roommates.\n- **Kelric (Herglic Smuggler):** Captains a battered freighter out of Valerius Spaceport and knows the blind spots in Rengali's sensor net.",
            tags=["npcs", "isb", "navy"],
        )
        ensure_lore(
            db,
            rengali.id,
            "npc",
            "GM SECRET: 'Fulcrum' / Rebel Area Coordinator",
            "Lives deep undercover as a model Imperial citizen in Valerius Spaceport. Assumes the escaping cadets may be an ISB strike team and communicates **strictly via blind drops or memory-wiped droids**. Carries a **'lullaby' suicide pill** to avoid Imperial interrogation.\n\n**3 Escalating Tests Before Yavin:**\n1. *Severing Ties:* Slice local comm relay to erase cadet identities & shuttle registry.\n2. *The Supply Run:* Ambush an Imperial supply convoy for gear.\n3. *The Extraction:* Rescue a captured Rebel operative from an Imperial garrison (possibly back inside Rengali Academy!).",
            gm_only=True,
            tags=["gm-only", "spymaster", "rebel-cell"],
        )
        ensure_lore(
            db,
            rengali.id,
            "handout",
            "Player Guide: D6 Rules & Escape Squad Archetypes",
            "**Core Roll:** Roll `XD+Y` (1 die is the **Wild Die**: 6 explodes; initial 1 = complication or subtract highest die).\n**Heroics:** Spend **Character Point** after rolling (+1 Wild Die) or **Force Point** before rolling (2x all dice for the round).\n**Multiple Action Penalty:** -1D per additional action in a round.\n\n**Archetypes (7D to distribute):**\n1. *Hotshot Pilot* (Mechanical/Perception)\n2. *Scoundrel / Wildcard* (Dexterity/Perception, possibly Force-sensitive)\n3. *Slicer / Tech* (Technical/Dexterity)\n4. *Heavy / Grunt* (Strength/Brawling)",
            tags=["player-guide", "rules"],
        )
        ensure_clock(db, rengali.id, "Imperial Heat (Academy Manhunt)", "clock", 1, 10, "Rises whenever the squad leaves evidence, triggers alarms, or blows something up.")
        ensure_clock(db, rengali.id, "Spymaster Trust (Road to Yavin)", "quest", 0, 6, "Complete escalating off-the-books Rebel ops to earn Alliance trust.")

        # ------------------------------------------------------------------
        # 4. Star Wars FFG — Outer Rim Anthology (OUTERRM1)
        # ------------------------------------------------------------------
        ffg_state = default_sw_ffg_state()
        ffg_state["charter"] = {
            "pitch": "Fantasy Flight Games Star Wars (EotE / AoR / F&D) hub with live Destiny Pool, narrative dice engine, OggDude XML import/export, and 3,650 indexed compendium entries.",
            "house_rules": "Shared Destiny Pool tracked live; OggDude character XML import supported.",
            "safety_tools": "Lines & Veils.",
            "starting_level": "Standard Creation XP",
        }
        sw_ffg = ensure_campaign(
            db,
            invite_code="OUTERRM1",
            name="Star Wars FFG — Outer Rim Anthology",
            system_id="sw-ffg",
            description="FFG Star Wars campaign & one-shot anthology seeded with Owen's 5 Star Wars plot hooks and 3,650 indexed OggDude/SW-Adversaries entries.",
            state_json=ffg_state,
            gm_discord_id=owen.discord_id,
        )
        ensure_lore(
            db,
            sw_ffg.id,
            "quest",
            "5 Star Wars Campaign Plot Hooks",
            "1. **Borderline Scoundrel Rebel Cell:** A newly formed Rebel cell picking up morally grey jobs on the fringe.\n2. **Puzzle Death Star Dungeon Crawl:** Navigating a shifting, trap-filled Imperial battle station sector.\n3. **Clone Squad Techno Union Raid:** Republic clone commandos breaking into a fortified Techno Union facility.\n4. **Imperial Academy Escape:** Cadets defecting to join the Rebellion.\n5. **High Republic Jedi Investigation:** A Jedi squad tracking a rumored Sith sighting in the frontier.",
            tags=["hooks", "star-wars"],
        )

        # ------------------------------------------------------------------
        # 5. Dolmenwood — Prigwort & The Wood (DOLMEN01)
        # ------------------------------------------------------------------
        dolmen_state = default_dolmenwood_state()
        dolmen_state["charter"] = {
            "pitch": "Old-school fairy-tale wilderness survival in Dolmenwood (Necrotic Gnome / OSE), staging out of Prigwort with strict coin-encumbrance tracking and bonded companions.",
            "house_rules": "Coin Encumbrance: <=400 coins = 40', 401–800 = 30', 801–1200 = 20'. Cold Iron bypasses fairy/elf immunities; Silver (10x cost, 2d6 days forging) harms lycanthropes/undead. Crossbow 'shoot & drop' -> Longbow skirmisher economy.",
            "safety_tools": "Lethal OSR expectations agreed upfront.",
            "starting_level": "Level 2",
        }
        dolmen = ensure_campaign(
            db,
            invite_code="DOLMEN01",
            name="Dolmenwood — Prigwort & The Wood",
            system_id="dolmenwood",
            description="Level 2 Hunter & Dolmen Pincher Gobe adventuring out of Prigwort with coin-encumbrance logistics and the mysterious Grinning Jenny fungus.",
            state_json=dolmen_state,
            gm_discord_id=owen.discord_id,
        )
        ensure_character(
            db,
            dolmen.id,
            "dolmenwood",
            "Hunter (Owen)",
            "Owen",
            {
                "class": "Hunter",
                "level": 2,
                "ac": "12 (13 w/ Shield)",
                "speed_ft": 30,
                "coins_carried": 560,
                "encumbrance": "Lightly Encumbered (30')",
                "passive_buff": "+1 Attack with all missile weapons",
            },
            {
                "tactics": "Round 1: Fire Crossbow -> Drop Crossbow -> Draw Longbow. If enemies close to melee, draw Silver Longsword + Shield (AC 13).",
                "special_item": "Grinning Jenny (rare magical Dolmenwood fungus — identify via Prigwort apothecary/cunning woman/fairy noble).",
            },
        )
        ensure_character(
            db,
            dolmen.id,
            "dolmenwood",
            "Gobe (Dolmen Pincher)",
            "Owen (Companion)",
            {
                "class": "Bonded Hound",
                "level": 2,
                "hp_current": 11,
                "hp_max": 11,
                "ac": "14 (12 + 2 Dog Armour)",
                "coins_carried": 200,
                "morale": "Auto-Pass (Fights to the death unless called off)",
            },
            {
                "mechanics": "Acts on Hunter's turn; understands basic commands without Charisma check; wears 200-coin Dog Armour (cannot carry extra gear/loot).",
            },
        )
        # Seed exact coin-encumbrance ledger items for Hunter, Gobe, and Replacement Mule
        for item_title, qty, wcoins, holder, note in [
            ("Leather Armour", 1, 200, "Hunter", "Worn"),
            ("Shield", 1, 100, "Hunter", "Slung on back / +1 AC"),
            ("Crossbow", 1, 50, "Hunter", "In hand (shoot & drop)"),
            ("Longbow", 1, 40, "Hunter", "Slung on back"),
            ("Silver Longsword", 1, 30, "Hunter", "Forging in Prigwort (2d6 days, 100 gp)"),
            ("Standard Arrows (10)", 1, 10, "Hunter", "In quiver"),
            ("Cold Iron Arrows (10)", 1, 10, "Hunter", "In quiver — anti-fey"),
            ("Standard Quarrels (10)", 1, 10, "Hunter", "In quiver"),
            ("Cold Iron Quarrels (10)", 1, 10, "Hunter", "In quiver — anti-fey"),
            ("Hound Feed (5 days)", 1, 100, "Hunter", "For Gobe"),
            ("Grinning Jenny (Magical Fungus)", 1, 0, "Hunter", "Rare deep-wood fungus — do not eat raw!"),
            ("Dog Armour (+2 AC)", 1, 200, "Gobe", "Worn by Gobe (AC 14 total)"),
            ("Flasks of Oil (10)", 10, 10, "Replacement Mule", "NO tinderbox or hooded lantern currently!"),
        ]:
            ensure_ledger(db, dolmen.id, "loot", item_title, qty, wcoins, holder, note)

        ensure_lore(
            db,
            dolmen.id,
            "location",
            "Prigwort Shop Reference & Special Metals",
            "**Armour:** Leather (20 gp, AC 12, 200c), Light Bark (30 gp, AC 13, Mossling), Chainmail (40 gp, AC 14, 400c), Plate (60 gp, AC 16, 500c), Shield (10 gp, +1 AC, 100c), Dog Armour (25 gp, +2 AC, 200c).\n**Special Metals:** Cold Iron = 2x cost (in stock in Prigwort for arrows/spears; bypasses fairy/elf resistance). Silver = 10x cost, 2d6 days forging (Silver Longsword 100 gp, 30c — mandatory for lycanthropes/undead).",
            tags=["prigwort", "shop", "equipment"],
        )
        ensure_lore(
            db,
            dolmen.id,
            "npc",
            "Grinning Jenny Contacts & Survival Crisis",
            "**Who can process the Grinning Jenny in Prigwort:**\n1. *Apothecaries & Herbalists* (identify/brew safely for gold)\n2. *Witches / Cunning Folk* (trade for charms or fairy-road lore)\n3. *Drunes* (dangerous cult sorcerers tied to ley lines)\n4. *Fairy Nobles* (trade in favors/secrets, never gold).\n\n**Logistical Crisis (Lost Old Mule):** Currently missing 10 days of mule feed, tinderbox, torches, rations, bedrolls, and tents — forage or return to Prigwort ASAP!",
            tags=["grinning-jenny", "survival", "prigwort"],
        )
        ensure_clock(db, dolmen.id, "Silver Longsword Forging (Prigwort Smith)", "clock", 2, 6, "2d6 days downtime commission (100 gp).")
        ensure_clock(db, dolmen.id, "Resupply Fire, Rations & Mule Feed", "quest", 0, 4, "Lost old mule & camp gear; have 10 oil flasks but no tinderbox or shelter.")

        # ------------------------------------------------------------------
        # 6. Avatar Legends RPG — Covert White Lotus (LOTUS001)
        # ------------------------------------------------------------------
        avatar_state = default_avatar_legends_state()
        avatar_state["charter"] = {
            "pitch": "Hundred Years War (post-Air Nomad genocide, pre-Southern Water Tribe raids). A covert White Lotus cell struggles to keep hope alive without the Avatar against a rising humanist anti-Avatar faction.",
            "house_rules": "Avatar Legends RPG (PbtA 2d6 + Stat: 10+ Strong Hit, 7–9 Weak Hit, 6- Miss). Track Fatigue (0–5), 5 Conditions, and Balance Track (-3 to +3). Strictly Hundred Years War era lore and earlier.",
            "safety_tools": "Lines & Veils.",
            "starting_level": "Core Playbooks (Session 5+)",
        }
        avatar = ensure_campaign(
            db,
            invite_code="LOTUS001",
            name="Avatar Legends — Covert White Lotus",
            system_id="avatar-legends",
            description="Hundred Years War covert White Lotus campaign (Owen GM): Northern Water Tribe banishment, Wan Shi Tong's Library, False Avatar Finn, and prison black-site break-ins.",
            state_json=avatar_state,
            gm_discord_id=owen.discord_id,
        )
        ensure_lore(
            db,
            avatar.id,
            "npc",
            "Key NPCs & Factions (Hundred Years War)",
            "- **Ex-Fire Sage Explorer:** Defected Fire Sage guiding the cell on ancient lore.\n- **Master Pakku & Kama (Northern Water Tribe):** Caught the party sneaking into the Spirit Sanctuary portal; Pakku kept their secret but banished them.\n- **Finn (False Avatar Icon):** Public figurehead / false Avatar complicating White Lotus plans.\n- **Normal-Bear Breeder:** Eccentric breeder selecting recessive traits to breed a completely normal bear.\n- **Cactus Juice Smugglers:** Black-market ring destabilizing Fire Nation supply lines.\n- **General Iroh:** Attempted recruitment in Session 5 (failed).",
            tags=["white-lotus", "npcs", "hundred-years-war"],
        )
        ensure_lore(
            db,
            avatar.id,
            "faction",
            "GM SECRET: The True Avatar's Fate",
            "**Strictly GM-Only Twist:** The real Avatar is **Water Tribe** and is currently **trapped in the Spirit World**, while their physical body remains behind in the material world. Meanwhile, the humanist anti-Avatar faction is exploiting the Avatar's absence to turn citizens against spiritual institutions.",
            gm_only=True,
            tags=["gm-only", "twist", "spirit-world"],
        )
        ensure_recap(
            db,
            avatar.id,
            4,
            "Sessions 1–4: Northern Water Tribe to Wan Shi Tong's Library",
            "Trained in the Northern Water Tribe and fought a wild cat-gator in the sewers. Snuck into the Spirit Sanctuary portal, where Master Pakku caught the cell — agreeing to keep their White Lotus secret in exchange for banishment. Traveled to the Earth Kingdom and sought answers at **Wan Shi Tong's Library**.",
            gm_notes_md="Foreshadow the Avatar's spirit being severed from their physical Water Tribe body.",
            highlights="Sewer cat-gator ambush; Pakku's secret mercy; Wan Shi Tong's Library.",
        )
        ensure_recap(
            db,
            avatar.id,
            5,
            "Session 5: Black-Site Prison Break-In & Failed Iroh Recruitment",
            "Attempted to recruit **Iroh** to the covert White Lotus cause (failed). Pivoted to infiltrating a heavily guarded prison / black site to free a broken White Lotus operative and escape before reinforcements locked down the facility.",
            gm_notes_md="Track fallout from Iroh knowing the cell exists; escalate humanist anti-Avatar faction pressure.",
            highlights="Failed Iroh pitch; black-site extraction of broken White Lotus ally.",
        )
        ensure_clock(db, avatar.id, "White Lotus Cell Cover Integrity", "clock", 3, 6, "Compromised in Northern Water Tribe; Iroh now aware of the cell.")
        ensure_clock(db, avatar.id, "Uncover the Spirit World Avatar", "front", 1, 8, "GM Front: clues leading to the Water Tribe Avatar trapped in the Spirit World.", gm_only=True)

        # ------------------------------------------------------------------
        # 7. Enrich Shadowdark — The Slimy Pit (SHADARK1)
        # ------------------------------------------------------------------
        shadark = db.query(Campaign).filter(Campaign.invite_code == "SHADARK1").first()
        if shadark:
            st = dict(shadark.state_json or {})
            st.setdefault(
                "charter",
                {
                    "pitch": "Torch-lit lethal dungeon crawl through The Slimy Pit with the Doomed Trio (Dwarf, Human, Halfling).",
                    "house_rules": "Real-time 1-hour Torch Timer (synced live across all browsers); always-on turn order.",
                    "safety_tools": "Lethal OSR funnel.",
                    "starting_level": "Level 0/1 Gauntlet",
                },
            )
            shadark.state_json = st
            flag_modified(shadark, "state_json")
            ensure_clock(db, shadark.id, "Escape The Slimy Pit", "quest", 1, 6, "Survive the dungeon before the torches burn out.")

        db.commit()

        # Print verification summary
        camps = db.query(Campaign).filter(Campaign.is_deleted == False).order_by(Campaign.system_id, Campaign.name).all()
        print(f"Seeded {len(camps)} active campaigns:")
        for c in camps:
            chars = db.query(CampaignCharacter).filter(CampaignCharacter.campaign_id == c.id, CampaignCharacter.is_deleted == False).count()
            lores = db.query(CampaignLore).filter(CampaignLore.campaign_id == c.id, CampaignLore.is_deleted == False).count()
            clks = db.query(CampaignClock).filter(CampaignClock.campaign_id == c.id).count()
            ldgs = db.query(LedgerEntry).filter(LedgerEntry.campaign_id == c.id).count()
            recs = db.query(SessionRecap).filter(SessionRecap.campaign_id == c.id).count()
            print(f"  - [{c.system_id:14s}] {c.name} ({c.invite_code}) | chars={chars} lore={lores} clocks={clks} ledger={ldgs} recaps={recs}")
    finally:
        db.close()


if __name__ == "__main__":
    run()
