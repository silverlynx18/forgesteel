"""Guided Character Builder Catalog API for all 6 non-Draw-Steel systems.

Serves structured Species/Ancestries, Careers/Classes, Specializations/Subclasses,
Skills, Talent Trees, Spells, Weapons, Armor, and Gear directly from the 18,587-entry
compendium in SQLite (SW FFG, D&D 5e, Shadowdark) plus curated structured catalogs
for SW D6, Dolmenwood, and Avatar Legends.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Column, String, Text
from sqlalchemy.orm import Session

from database import Base, get_db


class CompendiumEntry(Base):
    __tablename__ = "compendium_entries"
    __table_args__ = {"extend_existing": True}

    id = Column(String, primary_key=True)
    system_id = Column(String, nullable=False)
    entry_type = Column(String, nullable=False)
    name = Column(String, nullable=False)
    sourcebook = Column(String, nullable=True)
    summary = Column(Text, nullable=True)
    body_json = Column(Text, nullable=True)
    search_text = Column(Text, nullable=True)

builder_router = APIRouter(tags=["Guided Character Builder"])

_TAG_RE = re.compile(r"<[^>]+>")
_OGG_TAG_RE = re.compile(r"\[/?(?:H\d|h\d|B|b|I|i|P|p|U|u|BR|br)\]")


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        val = "\n".join(str(x) for x in val)
    s = str(val)
    s = _OGG_TAG_RE.sub(" ", s)
    s = _TAG_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _as_list(v: Any) -> List[Any]:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def _parse_json(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}
    return {}


def _sw_ffg_catalog(db: Session) -> Dict[str, Any]:
    rows = (
        db.query(CompendiumEntry)
        .filter(
            CompendiumEntry.system_id == "sw-ffg",
            CompendiumEntry.entry_type.in_(["species", "career", "specialization", "skill", "obligation", "duty", "morality", "talent"]),
        )
        .order_by(CompendiumEntry.name.asc())
        .all()
    )

    talent_by_key: Dict[str, Dict[str, Any]] = {}
    species_list: List[Dict[str, Any]] = []
    career_list: List[Dict[str, Any]] = []
    spec_list: List[Dict[str, Any]] = []
    skill_list: List[Dict[str, Any]] = []
    obligations: List[Dict[str, Any]] = []

    for r in rows:
        b = _parse_json(r.body_json)
        key = str(b.get("Key") or r.id)
        desc = _clean_text(b.get("Description") or r.summary)

        if r.entry_type == "talent":
            talent_by_key[key] = {
                "key": key,
                "name": r.name,
                "description": desc,
                "activation": str(b.get("ActivationValue") or ""),
                "ranked": str(b.get("Ranked") or "").lower() == "true",
                "force": str(b.get("ForceTalent") or "").lower() == "true",
            }
        elif r.entry_type == "species":
            sc = b.get("StartingChars") or {}
            sa = b.get("StartingAttrs") or {}
            species_list.append({
                "key": key,
                "name": r.name,
                "description": desc,
                "stats": {
                    "brawn": int(sc.get("Brawn") or 2),
                    "agility": int(sc.get("Agility") or 2),
                    "intellect": int(sc.get("Intellect") or 2),
                    "cunning": int(sc.get("Cunning") or 2),
                    "willpower": int(sc.get("Willpower") or 2),
                    "presence": int(sc.get("Presence") or 2),
                },
                "wound_base": int(sa.get("WoundThreshold") or 10),
                "strain_base": int(sa.get("StrainThreshold") or 10),
                "starting_xp": int(sa.get("Experience") or 100),
            })
        elif r.entry_type == "career":
            cskills = _as_list((b.get("CareerSkills") or {}).get("Key"))
            specs = _as_list((b.get("Specializations") or {}).get("Key"))
            career_list.append({
                "key": key,
                "name": r.name,
                "description": desc,
                "career_skills": [str(k) for k in cskills],
                "specializations": [str(k) for k in specs],
            })
        elif r.entry_type == "specialization":
            cskills = _as_list((b.get("CareerSkills") or {}).get("Key"))
            trows_raw = _as_list((b.get("TalentRows") or {}).get("TalentRow"))
            tree_rows = []
            for idx, tr in enumerate(trows_raw):
                if not isinstance(tr, dict):
                    continue
                tkeys = [str(k) for k in _as_list((tr.get("Talents") or {}).get("Key"))]
                cost = int(tr.get("Cost") or ((idx + 1) * 5))
                tree_rows.append({"row": idx, "cost": cost, "talent_keys": tkeys})
            spec_list.append({
                "key": key,
                "name": r.name,
                "description": desc,
                "career_skills": [str(k) for k in cskills],
                "talent_rows": tree_rows,
            })
        elif r.entry_type == "skill":
            char_map = {
                "BR": "brawn", "AG": "agility", "INT": "intellect",
                "CUN": "cunning", "WIL": "willpower", "PR": "presence",
            }
            ck = str(b.get("CharKey") or "AG").upper()
            skill_list.append({
                "key": key,
                "name": r.name,
                "characteristic": char_map.get(ck, "agility"),
                "category": str(b.get("TypeValue") or "stGeneral").replace("st", ""),
                "description": desc[:260],
            })
        elif r.entry_type in ("obligation", "duty", "morality"):
            obligations.append({
                "key": key,
                "name": r.name,
                "kind": r.entry_type.title(),
                "description": desc[:260],
            })

    # Hydrate talent names/descriptions into specialization trees
    for sp in spec_list:
        for tr in sp["talent_rows"]:
            tr["talents"] = [
                talent_by_key.get(tk, {"key": tk, "name": tk, "description": ""})
                for tk in tr["talent_keys"]
            ]
        sp["talent_tree"] = [
            [
                {
                    "key": t.get("key", ""),
                    "name": t.get("name", ""),
                    "cost": tr.get("cost", 5),
                    "description": t.get("description", ""),
                    "activation": t.get("activation", ""),
                    "ranked": bool(t.get("ranked", False)),
                }
                for t in (tr.get("talents") or [])
            ]
            for tr in sp["talent_rows"]
        ]

    return {
        "system_id": "sw-ffg",
        "step_labels": {
            "primary": "Species",
            "secondary": "Career",
            "tertiary": "Specialization",
            "quaternary": "Obligation / Duty / Morality",
        },
        "primaries": species_list,
        "secondaries": career_list,
        "tertiaries": spec_list,
        "quaternaries": obligations,
        "skills": skill_list,
        "item_categories": [
            {"id": "weapon", "label": "Weapons"},
            {"id": "armor", "label": "Armor"},
            {"id": "gear", "label": "Gear"},
            {"id": "talent", "label": "All Talents"},
            {"id": "force_power", "label": "Force Powers"},
        ],
    }


def _dnd_5e_catalog(db: Session) -> Dict[str, Any]:
    rows = (
        db.query(CompendiumEntry)
        .filter(
            CompendiumEntry.system_id == "dnd-5e",
            CompendiumEntry.entry_type.in_(["races", "species", "classes", "subclasses", "backgrounds", "skills", "alignments"]),
        )
        .order_by(CompendiumEntry.name.asc())
        .all()
    )
    primaries, secondaries, tertiaries, quaternaries, skills = [], [], [], [], []
    seen_race, seen_class, seen_skill = set(), set(), set()

    for r in rows:
        b = _parse_json(r.body_json)
        key = str(b.get("index") or r.id)
        if r.entry_type in ("races", "species"):
            if r.name.lower() in seen_race:
                continue
            seen_race.add(r.name.lower())
            bonuses = {}
            for ab in _as_list(b.get("ability_bonuses")):
                if isinstance(ab, dict):
                    ak = str((ab.get("ability_score") or {}).get("index") or "").lower()
                    if ak:
                        bonuses[ak] = int(ab.get("bonus") or 0)
            traits = [t.get("name", "") for t in _as_list(b.get("traits")) if isinstance(t, dict) and t.get("name")]
            desc = _clean_text(b.get("alignment") or b.get("age") or b.get("size_description") or r.summary)
            primaries.append({
                "key": key,
                "name": r.name,
                "description": desc,
                "speed": int(b.get("speed") or 30),
                "size": str(b.get("size") or "Medium"),
                "ability_bonuses": bonuses,
                "traits": traits,
            })
        elif r.entry_type == "classes":
            if r.name.lower() in seen_class:
                continue
            seen_class.add(r.name.lower())
            saves = [s.get("name", "") for s in _as_list(b.get("saving_throws")) if isinstance(s, dict)]
            profs = [p.get("name", "") for p in _as_list(b.get("proficiencies")) if isinstance(p, dict)][:10]
            subs = [s.get("index", "") for s in _as_list(b.get("subclasses")) if isinstance(s, dict)]
            secondaries.append({
                "key": key,
                "name": r.name,
                "hit_die": int(b.get("hit_die") or 8),
                "saving_throws": saves,
                "proficiencies": profs,
                "specializations": subs,
                "description": f"Hit Die: d{b.get('hit_die') or 8}. Saving Throws: {', '.join(saves) or 'None'}. Proficiencies: {', '.join(profs[:6])}.",
            })
        elif r.entry_type == "subclasses":
            parent = str((b.get("class") or {}).get("index") or "")
            tertiaries.append({
                "key": key,
                "name": r.name,
                "parent_key": parent,
                "description": _clean_text(b.get("desc") or r.summary),
            })
        elif r.entry_type == "backgrounds":
            quaternaries.append({
                "key": key,
                "name": r.name,
                "kind": "Background",
                "description": _clean_text((b.get("feature") or {}).get("desc") or r.summary),
            })
        elif r.entry_type == "skills":
            if r.name.lower() in seen_skill:
                continue
            seen_skill.add(r.name.lower())
            ab = str((b.get("ability_score") or {}).get("index") or "dex").lower()
            skills.append({
                "key": key,
                "name": r.name,
                "characteristic": ab,
                "category": ab.upper(),
                "description": _clean_text(b.get("desc") or r.summary)[:220],
            })

    return {
        "system_id": "dnd-5e",
        "step_labels": {
            "primary": "Species / Race",
            "secondary": "Class",
            "tertiary": "Subclass",
            "quaternary": "Background",
        },
        "primaries": primaries,
        "secondaries": secondaries,
        "tertiaries": tertiaries,
        "quaternaries": quaternaries,
        "skills": skills,
        "item_categories": [
            {"id": "spells", "label": "Spells"},
            {"id": "equipment", "label": "Weapons & Gear"},
            {"id": "magic_items", "label": "Magic Items"},
            {"id": "feats", "label": "Feats"},
            {"id": "features", "label": "Class Features"},
        ],
    }


def _shadowdark_catalog(db: Session) -> Dict[str, Any]:
    rows = (
        db.query(CompendiumEntry)
        .filter(
            CompendiumEntry.system_id == "shadowdark",
            CompendiumEntry.entry_type.in_(["ancestries", "classes", "backgrounds", "patrons_and_deities"]),
        )
        .order_by(CompendiumEntry.name.asc())
        .all()
    )
    primaries, secondaries, tertiaries, quaternaries = [], [], [], []
    for r in rows:
        b = _parse_json(r.body_json)
        sys_obj = b.get("system") or {}
        if not isinstance(sys_obj, dict) or b.get("type") == "Folder" or str(b.get("_key", "")).startswith("!folders"):
            continue
        desc = _clean_text(sys_obj.get("description") or r.summary)
        entry = {"key": str(b.get("_id") or r.id), "name": r.name, "description": desc}
        if r.entry_type == "ancestries":
            primaries.append(entry)
        elif r.entry_type == "classes":
            hd = str(sys_obj.get("hitPoints") or "1d6")
            entry["hit_die"] = int(re.sub(r"[^0-9]", "", hd.split("d")[-1]) or 6)
            entry["description"] = f"Hit Die: {hd}. {desc}".strip()
            secondaries.append(entry)
        elif r.entry_type == "backgrounds":
            tertiaries.append(entry)
        elif r.entry_type == "patrons_and_deities":
            entry["kind"] = "Deity / Patron"
            quaternaries.append(entry)

    return {
        "system_id": "shadowdark",
        "step_labels": {
            "primary": "Ancestry",
            "secondary": "Class",
            "tertiary": "Background",
            "quaternary": "Deity / Patron",
        },
        "primaries": primaries,
        "secondaries": secondaries,
        "tertiaries": tertiaries,
        "quaternaries": quaternaries,
        "skills": [
            {"key": "str_check", "name": "Strength Check (Athletics / Force Doors)", "characteristic": "str", "category": "Attribute"},
            {"key": "dex_check", "name": "Dexterity Check (Stealth / Traps / Balance)", "characteristic": "dex", "category": "Attribute"},
            {"key": "con_check", "name": "Constitution Check (Endurance / Poison)", "characteristic": "con", "category": "Attribute"},
            {"key": "int_check", "name": "Intelligence Check (Arcana / Search / Lore)", "characteristic": "int", "category": "Attribute"},
            {"key": "wis_check", "name": "Wisdom Check (Perception / Tracking / Will)", "characteristic": "wis", "category": "Attribute"},
            {"key": "cha_check", "name": "Charisma Check (Persuasion / Deception / Carousing)", "characteristic": "cha", "category": "Attribute"},
        ],
        "item_categories": [
            {"id": "talents", "label": "Talents"},
            {"id": "spells", "label": "Spells"},
            {"id": "gear", "label": "Gear & Weapons"},
            {"id": "magic_items", "label": "Magic Items"},
        ],
    }


CURATED_CATALOGS: Dict[str, Dict[str, Any]] = {
    "sw-d6": {
        "system_id": "sw-d6",
        "step_labels": {
            "primary": "Species",
            "secondary": "Character Template",
            "tertiary": "Force Path",
            "quaternary": "Motivation / Edge",
        },
        "primaries": [
            {"key": "human", "name": "Human", "description": "Adaptable core-worlder or Rim spacer. Balanced 2D-4D attribute caps across all six D6 attributes; starts with 18D total attribute dice and 7D skill dice.", "stats": {"dex": "3D", "kno": "3D", "mec": "3D", "per": "3D", "str": "3D", "tec": "3D"}},
            {"key": "wookiee", "name": "Wookiee", "description": "Towering Kashyyyk warrior and starship mechanic. High Strength (up to 6D) and Technical aptitude; fierce loyalty via Life Debt.", "stats": {"dex": "2D+2", "kno": "2D", "mec": "3D", "per": "2D+1", "str": "4D+2", "tec": "3D+1"}},
            {"key": "twilek", "name": "Twi'lek", "description": "Graceful Ryloth native gifted in diplomacy, subterfuge, and smuggling. Communicates silently with lekku.", "stats": {"dex": "3D+1", "kno": "3D", "mec": "2D+2", "per": "3D+2", "str": "2D+1", "tec": "3D"}},
            {"key": "rodian", "name": "Rodian", "description": "Keen-eyed hunter and bounty tracker from Rodia. Natural stealth, blaster handling, and sharp Perception.", "stats": {"dex": "3D+2", "kno": "2D+1", "mec": "3D", "per": "3D+2", "str": "2D+2", "tec": "2D+2"}},
            {"key": "mon_cal", "name": "Mon Calamari", "description": "Brilliant starship engineer and Rebel fleet tactician from Dac. Amphibious and exceptional in Knowledge & Technical.", "stats": {"dex": "2D+2", "kno": "3D+2", "mec": "3D+1", "per": "3D", "str": "2D+1", "tec": "3D+2"}},
            {"key": "sullustan", "name": "Sullustan", "description": "Peerless astrogator and co-pilot with innate directional sense underground and in hyperspace.", "stats": {"dex": "3D", "kno": "3D", "mec": "4D", "per": "3D+1", "str": "2D+1", "tec": "2D+2"}},
            {"key": "bothan", "name": "Bothan", "description": "Master spynet broker and information specialist. High Perception and Knowledge.", "stats": {"dex": "3D", "kno": "3D+2", "mec": "2D+2", "per": "3D+2", "str": "2D+1", "tec": "2D+2"}},
        ],
        "secondaries": [
            {"key": "smuggler", "name": "Smuggler", "description": "Fast-talking freighter captain running spice, contraband, or Rebel supplies past Imperial blockades. Starting gear: Heavy Blaster Pistol (5D), Light Freighter share, 1,000 credits."},
            {"key": "rebel_pilot", "name": "Starfighter Pilot", "description": "Ace X-Wing or Y-Wing pilot trained in dogfighting, astrogation, and starship gunnery. Starting gear: Flight suit, Blaster Pistol (4D), Comlink."},
            {"key": "bounty_hunter", "name": "Bounty Hunter", "description": "Armored tracker hunting marks across the Outer Rim. Starting gear: Blaster Rifle (5D), Bounty Hunter Armor (+1D/+2), Stun Cuffs."},
            {"key": "failed_jedi", "name": "Quixotic Jedi / Force Adept", "description": "Survivor or student of the Force carrying a hidden lightsaber and 1D in Control, Sense, or Alter. Starts with 2 Force Points."},
            {"key": "scoundrel", "name": "Gambler / Brash Scoundrel", "description": "Sabacc shark and con artist who talks out of trouble when blasters fail."},
            {"key": "tech_specialist", "name": "Outlaw Tech", "description": "Miracle-worker who hotwires hyperdrives, slices Imperial security, and modifies blasters."},
            {"key": "diplomat", "name": "Rebel Diplomat / Noble", "description": "Persuasive envoy rallying systems to the Alliance."},
        ],
        "tertiaries": [
            {"key": "non_force", "name": "Non-Force Sensitive", "description": "Starts with 18D Attribute Dice, 7D Skill Dice, 1 Force Point, 5 Character Points."},
            {"key": "force_sensitive", "name": "Force Sensitive (Control / Sense / Alter)", "description": "Can allocate starting dice into Force skills (Control, Sense, Alter) and starts with 2 Force Points."},
        ],
        "quaternaries": [
            {"key": "debt", "name": "Debt to a Crime Lord", "kind": "Hook", "description": "You owe 50,000 credits to a Hutt or Black Sun Vigo."},
            {"key": "rebel_cell", "name": "Alliance Cell Operative", "kind": "Hook", "description": "Sworn to disrupt Imperial operations in the sector."},
            {"key": "hunted", "name": "Imperial Bounty", "kind": "Hook", "description": "ISB has an active warrant with your holo-image."},
        ],
        "skills": [
            {"key": "blaster", "name": "Blaster", "characteristic": "dex", "category": "DEX"},
            {"key": "dodge", "name": "Dodge", "characteristic": "dex", "category": "DEX"},
            {"key": "brawling_parry", "name": "Melee Combat / Lightsaber", "characteristic": "dex", "category": "DEX"},
            {"key": "streetwise", "name": "Streetwise", "characteristic": "kno", "category": "KNO"},
            {"key": "planetary_sys", "name": "Planetary Systems", "characteristic": "kno", "category": "KNO"},
            {"key": "space_transports", "name": "Space Transports", "characteristic": "mec", "category": "MEC"},
            {"key": "starfighter", "name": "Starfighter Piloting", "characteristic": "mec", "category": "MEC"},
            {"key": "astrogation", "name": "Astrogation", "characteristic": "mec", "category": "MEC"},
            {"key": "starship_gunnery", "name": "Starship Gunnery", "characteristic": "mec", "category": "MEC"},
            {"key": "bargain", "name": "Bargain / Con", "characteristic": "per", "category": "PER"},
            {"key": "persuasion", "name": "Persuasion", "characteristic": "per", "category": "PER"},
            {"key": "search", "name": "Search / Sneak", "characteristic": "per", "category": "PER"},
            {"key": "brawling", "name": "Brawling", "characteristic": "str", "category": "STR"},
            {"key": "stamina", "name": "Stamina / Lifting", "characteristic": "str", "category": "STR"},
            {"key": "computer_prog", "name": "Computer Programming / Repair", "characteristic": "tec", "category": "TEC"},
            {"key": "space_repair", "name": "Space Transports Repair", "characteristic": "tec", "category": "TEC"},
            {"key": "security", "name": "Security / Slicing", "characteristic": "tec", "category": "TEC"},
            {"key": "first_aid", "name": "First Aid", "characteristic": "tec", "category": "TEC"},
        ],
        "curated_items": {
            "weapon": [
                {"id": "d6-dl44", "name": "Heavy Blaster Pistol (DL-44)", "category": "Weapon", "summary": "Damage 5D | Range 3-7/25/50m | Ammo 25 | Cost 750 cr"},
                {"id": "d6-e11", "name": "Blaster Rifle (E-11)", "category": "Weapon", "summary": "Damage 5D | Range 3-30/100/300m | Ammo 100 | Cost 1,000 cr"},
                {"id": "d6-saber", "name": "Lightsaber", "category": "Weapon", "summary": "Damage 5D | Melee | Difficulty: Difficult (20) | Deflects blaster bolts"},
                {"id": "d6-vibro", "name": "Vibroblade", "category": "Weapon", "summary": "Damage STR+3D | Melee | Cost 250 cr"},
                {"id": "d6-bowcaster", "name": "Wookiee Bowcaster", "category": "Weapon", "summary": "Damage 4D+2 | Range 3-10/30/50m | Cost 1,500 cr"},
            ],
            "armor": [
                {"id": "d6-vest", "name": "Blast Vest", "category": "Armor", "summary": "+1D Physical, +1 Energy | No DEX penalty | Cost 300 cr"},
                {"id": "d6-bh", "name": "Bounty Hunter Armor", "category": "Armor", "summary": "+2D Physical, +1D Energy | -1D DEX | Cost 3,000 cr"},
                {"id": "d6-flight", "name": "Rebel Flight Suit", "category": "Armor", "summary": "+2 Physical/Energy, vacuum seal | Cost 1,000 cr"},
            ],
            "gear": [
                {"id": "d6-com", "name": "Encrypted Comlink", "category": "Gear", "summary": "50 km range, frequency-hopping | Cost 250 cr"},
                {"id": "d6-med", "name": "Medpac", "category": "Gear", "summary": "Allows First Aid check to heal Wounded/Incapacitated | Cost 100 cr"},
                {"id": "d6-datapad", "name": "Slicer Datapad", "category": "Gear", "summary": "+1D to Security / Computer Programming | Cost 1,200 cr"},
            ],
        },
        "item_categories": [
            {"id": "weapon", "label": "Weapons"},
            {"id": "armor", "label": "Armor"},
            {"id": "gear", "label": "Gear"},
        ],
    },
    "dolmenwood": {
        "system_id": "dolmenwood",
        "step_labels": {
            "primary": "Kindred",
            "secondary": "Class",
            "tertiary": "Alignment",
            "quaternary": "Background",
        },
        "primaries": [
            {"key": "human", "name": "Human", "description": "Mortal folk of the Duchy of Brackenwold. Decisive (+1 initiative ties), Spirited (+10% XP), Leadership (+1 Loyalty of retainers).", "speed": 40},
            {"key": "breggle", "name": "Breggle", "description": "Goat-headed folk of the High Wold. Fur (+1 AC unarmored), Horns (natural attack scaling with level), Gaze (charm humans at higher levels).", "speed": 40},
            {"key": "elf", "name": "Elf", "description": "Ageless fairy nobles from Fairy. Glamours (innate fairy magic), Immortality, Vulnerable to Cold Iron, +2 Save vs Magic.", "speed": 40},
            {"key": "grimalkin", "name": "Grimalkin", "description": "Mercurial fairy cat-folk. Shapechange between Estray, Chester (housecat), and Wilder (feral), Defensive Bonus (+2 AC vs large foes), Glamours.", "speed": 40},
            {"key": "mossling", "name": "Mossling", "description": "Gnarled, woody fungal-folk of the deep forest. Knacks (foraging/woodcraft/fermentation), Resilience (+2 vs poison/fungus/rot), Symbiotic Flesh.", "speed": 30},
            {"key": "woodgrue", "name": "Woodgrue", "description": "Bat-faced, mischievous fairy revelers. Mad Revelry (magical pipes/fiddles), Moon Sight (darkvision 60'), Vulnerable to Cold Iron.", "speed": 30},
        ],
        "secondaries": [
            {"key": "fighter", "name": "Fighter", "hit_die": 8, "description": "Master of arms and armor (d8 HP). Combat Talents at levels 2/6/10, any weapons & armor, +1 Attack per level progression."},
            {"key": "bard", "name": "Bard", "hit_die": 6, "description": "Storyteller and counter-charmer (d6 HP). Counter-Charm, Enchantment, Decipher Document, Legerdemain, Listen, Monster Lore."},
            {"key": "cleric", "name": "Cleric", "hit_die": 6, "description": "Ordained priest of the Pluritine Church (d6 HP). Holy Magic, Turn Undead, Detect Holy Magic, Order benefits."},
            {"key": "enchanter", "name": "Enchanter", "hit_die": 6, "description": "Wielder of Fairy Runes and Glamours (d6 HP). Detect Magic, Fairy Runes (Lesser/Greater/Mighty), Glamours."},
            {"key": "friar", "name": "Friar", "hit_die": 6, "description": "Wandering mendicant healer (d6 HP). Culinary/Herbalism, Armor of Faith, Holy Magic, Turn Undead."},
            {"key": "hunter", "name": "Hunter", "hit_die": 8, "description": "Wilderness tracker and monster-slayer (d8 HP). Animal Companion, Alertness, Stalking, Survival, Tracking, Trophy bonus."},
            {"key": "knight", "name": "Knight", "hit_die": 8, "description": "Sworn noble warrior of a Dolmenwood House (d8 HP). Code of Chivalry, Mounted Combat, Horsemanship, Strength of Will."},
            {"key": "magician", "name": "Magician", "hit_die": 4, "description": "Scholar of Arcane Magic (d4 HP). Arcane Spells, Detect Magic, Spellbook."},
            {"key": "thief", "name": "Thief", "hit_die": 4, "description": "Nimble scoundrel and dungeon scout (d4 HP). Backstab (+4 attack, 2x damage), Climb Wall, Decipher, Pick Lock, Search, Stealth."},
        ],
        "tertiaries": [
            {"key": "lawful", "name": "Lawful", "description": "Upholds civilization, oaths, and the Pluritine Church."},
            {"key": "neutral", "name": "Neutral", "description": "Walks the balance between mortal towns and the wild Wood."},
            {"key": "chaotic", "name": "Chaotic", "description": "Embraces whimsy, Fairy mischief, or dark Nag-Lord bargains."},
        ],
        "quaternaries": [
            {"key": "forager", "name": "Pipeleaf & Mushroom Forager", "kind": "Background", "description": "Knows edible fungi and safe trails in the Mulchgrove."},
            {"key": "tollkeeper", "name": "Bridge Tollkeeper", "kind": "Background", "description": "Familiar with merchants, rumors, and coin weights along the Lankshorn road."},
            {"key": "bellringer", "name": "Abbey Bell-Ringer", "kind": "Background", "description": "Trained in liturgical chants and Saint's Days."},
        ],
        "skills": [
            {"key": "listen", "name": "Listen (X-in-6)", "characteristic": "wis", "category": "Woodcraft"},
            {"key": "search", "name": "Search (X-in-6)", "characteristic": "int", "category": "Woodcraft"},
            {"key": "survival", "name": "Survival / Foraging (X-in-6)", "characteristic": "wis", "category": "Woodcraft"},
            {"key": "stealth", "name": "Stealth / Stalking (X-in-6)", "characteristic": "dex", "category": "Thievery"},
            {"key": "pick_lock", "name": "Pick Lock / Disarm (X-in-6)", "characteristic": "dex", "category": "Thievery"},
            {"key": "climb", "name": "Climb Wall (X-in-6)", "characteristic": "str", "category": "Athletics"},
        ],
        "curated_items": {
            "spells": [
                {"id": "dw-sleep", "name": "Sleep (Arcane 1)", "category": "Spell", "summary": "Puts 2d8 HD of creatures into enchanted slumber (no save)."},
                {"id": "dw-light", "name": "Light / Darkness (Arcane/Holy 1)", "category": "Spell", "summary": "30' radius light for 12 turns, or blinds a target."},
                {"id": "dw-glam-disguise", "name": "Beguilement (Glamour)", "category": "Glamour", "summary": "Fairy glamour that charms a mortal listener for 1d4 rounds."},
                {"id": "dw-rune-fog", "name": "Fog Cloud (Lesser Rune)", "category": "Rune", "summary": "Summons a dense wood-mist obscuring sight in a 30' radius."},
            ],
            "gear": [
                {"id": "dw-sword", "name": "Cold Iron Longsword", "category": "Weapon", "summary": "1d8 damage | +1 damage vs Fairy creatures | 120 gp"},
                {"id": "dw-bow", "name": "Longbow", "category": "Weapon", "summary": "1d6 damage | Range 70/140/210' | 40 gp"},
                {"id": "dw-chain", "name": "Chainmail Armor", "category": "Armor", "summary": "AC 14 | Medium weight | 40 gp"},
                {"id": "dw-lantern", "name": "Hooded Lantern & Oil", "category": "Gear", "summary": "30' light for 24 turns per flask | 10 gp"},
            ],
        },
        "item_categories": [
            {"id": "spells", "label": "Spells, Glamours & Runes"},
            {"id": "gear", "label": "Weapons, Armor & Gear"},
        ],
    },
    "avatar-legends": {
        "system_id": "avatar-legends",
        "step_labels": {
            "primary": "Playbook",
            "secondary": "Training",
            "tertiary": "Background",
            "quaternary": "Demeanor",
        },
        "primaries": [
            {"key": "bold", "name": "The Bold", "description": "Driven to prove yourself and earn respect. Balance Principles: Loyalty vs. Confidence. Starts with Drives to check off for growth.", "stats": {"creativity": 1, "focus": 0, "harmony": 1, "passion": -1}},
            {"key": "guardian", "name": "The Guardian", "description": "Stalwart protector sworn to defend a ward or your companions. Balance Principles: Self-Reliance vs. Trust.", "stats": {"creativity": -1, "focus": 1, "harmony": 1, "passion": 0}},
            {"key": "hammer", "name": "The Hammer", "description": "Direct, forceful fighter who confronts injustice head-on. Balance Principles: Force vs. Care.", "stats": {"creativity": 0, "focus": -1, "harmony": 0, "passion": 2}},
            {"key": "icon", "name": "The Icon", "description": "Heir to a revered tradition torn between duty and personal freedom. Balance Principles: Role vs. Freedom.", "stats": {"creativity": 0, "focus": 1, "harmony": 1, "passion": -1}},
            {"key": "idealist", "name": "The Idealist", "description": "Scarred by tragedy yet holding onto hope for a better world. Balance Principles: Forgiveness vs. Action.", "stats": {"creativity": 0, "focus": -1, "harmony": 2, "passion": 0}},
            {"key": "pillar", "name": "The Pillar", "description": "Experienced squad leader used to carrying a team. Balance Principles: Support vs. Leadership.", "stats": {"creativity": -1, "focus": 1, "harmony": 1, "passion": 0}},
            {"key": "prodigy", "name": "The Prodigy", "description": "Extraordinarily gifted bender or martial artist striving for perfection. Balance Principles: Excellence vs. Community.", "stats": {"creativity": 1, "focus": 1, "harmony": -1, "passion": 0}},
            {"key": "rogue", "name": "The Rogue", "description": "Rule-breaker and survivor learning to trust friends. Balance Principles: Friendship vs. Survival.", "stats": {"creativity": 1, "focus": 0, "harmony": -1, "passion": 1}},
            {"key": "successor", "name": "The Successor", "description": "Scion of a tainted lineage trying to redeem or escape its legacy. Balance Principles: Tradition vs. Progress.", "stats": {"creativity": 0, "focus": 1, "harmony": -1, "passion": 1}},
        ],
        "secondaries": [
            {"key": "waterbending", "name": "Waterbending", "description": "Flowing, adaptive bending drawing on push-and-pull; healing or ice sub-styles."},
            {"key": "earthbending", "name": "Earthbending", "description": "Rooted, resolute bending of stone and earth; metal or seismic sense sub-styles."},
            {"key": "firebending", "name": "Firebending", "description": "Dynamic, breath-driven flame and heat; lightning redirection sub-styles."},
            {"key": "airbending", "name": "Airbending", "description": "Evasive, circular wind currents and glider flight."},
            {"key": "weapons", "name": "Weapons Master", "description": "Swords, fans, boomerangs, spears, or chi-blocking precision."},
            {"key": "technology", "name": "Technology", "description": "Gliders, mecha-gadgets, explosives, and Republic City engineering."},
        ],
        "tertiaries": [
            {"key": "military", "name": "Military", "description": "Trained in disciplined formations, tactics, and chains of command."},
            {"key": "monastic", "name": "Monastic", "description": "Raised in a temple or spiritual order dedicated to harmony."},
            {"key": "outlaw", "name": "Outlaw", "description": "Survived on the fringes among smugglers, rebels, or street gangs."},
            {"key": "privileged", "name": "Privileged", "description": "Educated among nobles, merchants, or political elites."},
            {"key": "urban", "name": "Urban", "description": "Street-smart citizen of Ba Sing Se, Republic City, or Caldera."},
            {"key": "wilderness", "name": "Wilderness", "description": "Tracker and survivalist from the Foggy Swamp, Si Wong Desert, or Poles."},
        ],
        "quaternaries": [
            {"key": "earnest", "name": "Earnest & Determined", "kind": "Demeanor", "description": "Leads with heart and direct honesty."},
            {"key": "sarcastic", "name": "Wry & Sarcastic", "kind": "Demeanor", "description": "Deflects tension with dry humor."},
            {"key": "stoic", "name": "Calm & Stoic", "kind": "Demeanor", "description": "Keeps emotions guarded under pressure."},
        ],
        "skills": [
            {"key": "rely_on_skills", "name": "Rely on Your Skills & Training", "characteristic": "focus", "category": "Basic Move"},
            {"key": "push_luck", "name": "Push Your Luck", "characteristic": "passion", "category": "Basic Move"},
            {"key": "assess_situation", "name": "Assess a Situation", "characteristic": "creativity", "category": "Basic Move"},
            {"key": "trick", "name": "Trick an NPC", "characteristic": "creativity", "category": "Basic Move"},
            {"key": "plead", "name": "Plead with an NPC", "characteristic": "harmony", "category": "Basic Move"},
            {"key": "intimidate", "name": "Intimidate", "characteristic": "passion", "category": "Basic Move"},
            {"key": "comfort_support", "name": "Comfort or Support", "characteristic": "harmony", "category": "Basic Move"},
            {"key": "defend_maneuver", "name": "Combat: Defend & Maneuver", "characteristic": "focus", "category": "Exchange"},
            {"key": "advance_attack", "name": "Combat: Advance & Attack", "characteristic": "passion", "category": "Exchange"},
            {"key": "evade_observe", "name": "Combat: Evade & Observe", "characteristic": "creativity", "category": "Exchange"},
        ],
        "curated_items": {
            "techniques": [
                {"id": "al-pinpoint", "name": "Pinpoint Thrust (Advance & Attack)", "category": "Technique", "summary": "Inflict 2-fatigue and impair your foe's next stance."},
                {"id": "al-ice-gauntlet", "name": "Ice Gauntlet (Defend & Maneuver)", "category": "Technique", "summary": "Become Prepared and trap an opponent's weapon or limb in ice."},
                {"id": "al-fire-stream", "name": "Flame Whip (Advance & Attack)", "category": "Technique", "summary": "Strike at reach, inflicting 1-fatigue and Afraid or Troubled."},
                {"id": "al-air-cushion", "name": "Air Cushion (Defend & Maneuver)", "category": "Technique", "summary": "Negate falling or knockback and reposition an ally safely."},
                {"id": "al-seismic", "name": "Seismic Sense (Evade & Observe)", "category": "Technique", "summary": "Detect hidden foes and gain +1 forward on your next exchange."},
            ],
            "gear": [
                {"id": "al-glider", "name": "Airbender Glider Staff", "category": "Gear", "summary": "Flight staff and quarterstaff."},
                {"id": "al-waterskin", "name": "Bending Waterskin", "category": "Gear", "summary": "Ready source of water for dry environments."},
                {"id": "al-fans", "name": "Kyoshi War Fans", "category": "Gear", "summary": "Paired steel fans for deflection and close strikes."},
            ],
        },
        "item_categories": [
            {"id": "techniques", "label": "Combat Techniques"},
            {"id": "gear", "label": "Gear & Tools"},
        ],
    },
}


@builder_router.get("/api/builder/{system_id}/catalog")
def get_builder_catalog(system_id: str, db: Session = Depends(get_db)):
    if system_id == "sw-ffg":
        return _sw_ffg_catalog(db)
    if system_id == "dnd-5e":
        return _dnd_5e_catalog(db)
    if system_id == "shadowdark":
        return _shadowdark_catalog(db)
    if system_id in CURATED_CATALOGS:
        cat = dict(CURATED_CATALOGS[system_id])
        cat.pop("curated_items", None)
        return cat
    raise HTTPException(status_code=404, detail=f"No guided builder catalog for system '{system_id}'.")


@builder_router.get("/api/builder/{system_id}/items")
def search_builder_items(
    system_id: str,
    kind: str = Query(...),
    q: str = Query(""),
    limit: int = Query(40, ge=1, le=100),
    db: Session = Depends(get_db),
):
    ql = q.strip().lower()
    if system_id in CURATED_CATALOGS:
        pool = (CURATED_CATALOGS[system_id].get("curated_items") or {}).get(kind, [])
        if ql:
            pool = [x for x in pool if ql in x["name"].lower() or ql in x["summary"].lower()]
        return {"items": pool[:limit]}

    qry = db.query(CompendiumEntry).filter(
        CompendiumEntry.system_id == system_id,
        CompendiumEntry.entry_type == kind,
    )
    if ql:
        qry = qry.filter(CompendiumEntry.name.ilike(f"%{ql}%"))
    rows = qry.order_by(CompendiumEntry.name.asc()).limit(limit).all()

    items = []
    for r in rows:
        b = _parse_json(r.body_json)
        if b.get("type") == "Folder" or str(b.get("_key", "")).startswith("!folders"):
            continue
        meta: Dict[str, Any] = {}
        if system_id == "sw-ffg":
            if kind == "weapon":
                meta = {
                    "damage": b.get("Damage"),
                    "crit": b.get("Crit"),
                    "range": str(b.get("RangeValue") or "").replace("wr", ""),
                    "encumbrance": b.get("Encumbrance"),
                    "price": b.get("Price"),
                }
            elif kind == "armor":
                meta = {
                    "soak": int(b.get("Soak") or 0),
                    "defense": int(b.get("Defense") or 0),
                    "encumbrance": b.get("Encumbrance"),
                    "price": b.get("Price"),
                }
            elif kind == "gear":
                meta = {"encumbrance": b.get("Encumbrance"), "price": b.get("Price")}
            elif kind == "talent":
                meta = {"activation": b.get("ActivationValue"), "ranked": str(b.get("Ranked") or "").lower() == "true"}
            summary = _clean_text(b.get("Description") or r.summary)
        elif system_id == "dnd-5e":
            if kind == "spells":
                meta = {"level": b.get("level"), "school": (b.get("school") or {}).get("name"), "casting_time": b.get("casting_time"), "range": b.get("range")}
            elif kind == "equipment":
                meta = {"cost": (b.get("cost") or {}).get("quantity"), "weight": b.get("weight"), "damage": (b.get("damage") or {}).get("damage_dice"), "ac": (b.get("armor_class") or {}).get("base")}
            summary = _clean_text(b.get("desc") or r.summary)
        else:
            sys_obj = b.get("system") if isinstance(b.get("system"), dict) else {}
            summary = _clean_text(sys_obj.get("description") or r.summary)
            if sys_obj.get("tier") is not None:
                meta["tier"] = sys_obj.get("tier")
            if sys_obj.get("damage"):
                meta["damage"] = sys_obj.get("damage")
            if sys_obj.get("ac"):
                meta["ac"] = sys_obj.get("ac")

        items.append({
            "id": r.id,
            "name": r.name,
            "category": kind,
            "summary": summary[:320],
            "meta": {k: v for k, v in meta.items() if v is not None and v != ""},
        })
    return {"items": items}
