"""Fantasy Flight Games Star Wars (EotE / AoR / F&D) native engine.

Implements official narrative dice faces, exact symbol cancellation,
Light/Dark Destiny Pool atomic flipping, and OggDude XML character import.
"""

from __future__ import annotations

import random
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

# Official FFG Star Wars Narrative Dice Faces
# Symbols: s=Success, f=Failure, a=Advantage, t=Threat, tr=Triumph, de=Despair, ls=Light, ds=Dark
DICE_FACES: Dict[str, List[Dict[str, int]]] = {
    "ability": [  # Green d8
        {},
        {"s": 1}, {"s": 1}, {"s": 2},
        {"a": 1}, {"a": 1}, {"s": 1, "a": 1}, {"a": 2},
    ],
    "proficiency": [  # Yellow d12
        {},
        {"s": 1}, {"s": 1}, {"s": 2}, {"s": 2},
        {"a": 1}, {"s": 1, "a": 1}, {"s": 1, "a": 1}, {"s": 1, "a": 1},
        {"a": 2}, {"a": 2}, {"tr": 1, "s": 1},  # Triumph also counts as 1 Success
    ],
    "boost": [  # Blue d6
        {}, {},
        {"s": 1}, {"s": 1, "a": 1}, {"a": 2}, {"a": 1},
    ],
    "difficulty": [  # Purple d8
        {},
        {"f": 1}, {"f": 2},
        {"t": 1}, {"t": 1}, {"t": 1}, {"t": 2}, {"f": 1, "t": 1},
    ],
    "challenge": [  # Red d12
        {},
        {"f": 1}, {"f": 1}, {"f": 2}, {"f": 2},
        {"t": 1}, {"t": 1}, {"f": 1, "t": 1}, {"f": 1, "t": 1},
        {"t": 2}, {"t": 2}, {"de": 1, "f": 1},  # Despair also counts as 1 Failure
    ],
    "setback": [  # Black d6
        {}, {},
        {"f": 1}, {"f": 1}, {"t": 1}, {"t": 1},
    ],
    "force": [  # White d12
        {"ds": 1}, {"ds": 1}, {"ds": 1}, {"ds": 1}, {"ds": 1}, {"ds": 1},
        {"ds": 2},
        {"ls": 1}, {"ls": 1},
        {"ls": 2}, {"ls": 2}, {"ls": 2},
    ],
}


def cancel_sw_ffg_symbols(raw: Dict[str, int]) -> Dict[str, Any]:
    """Apply official FFG symbol cancellation rules (Success vs Failure, Advantage vs Threat; Triumph/Despair remain)."""
    net_success = raw.get("s", 0) - raw.get("f", 0)
    net_advantage = raw.get("a", 0) - raw.get("t", 0)
    triumph = raw.get("tr", 0)
    despair = raw.get("de", 0)
    light = raw.get("ls", 0)
    dark = raw.get("ds", 0)

    return {
        "succeeded": net_success > 0,
        "net_success": max(0, net_success),
        "net_failure": max(0, -net_success),
        "net_advantage": max(0, net_advantage),
        "net_threat": max(0, -net_advantage),
        "triumph": triumph,
        "despair": despair,
        "light_side": light,
        "dark_side": dark,
    }


def roll_sw_ffg_pool(pool: Dict[str, int], rng: Optional[random.Random] = None) -> Dict[str, Any]:
    """Roll an FFG Star Wars narrative dice pool and return individual faces + cancelled totals."""
    r = rng or random.Random()
    totals = {"s": 0, "f": 0, "a": 0, "t": 0, "tr": 0, "de": 0, "ls": 0, "ds": 0}
    rolled_dice: List[Dict[str, Any]] = []

    for die_type, faces in DICE_FACES.items():
        count = max(0, min(20, int(pool.get(die_type, 0) or 0)))
        for _ in range(count):
            face = r.choice(faces)
            rolled_dice.append({"die": die_type, "face": face})
            for k, v in face.items():
                totals[k] += v

    net = cancel_sw_ffg_symbols(totals)
    parts: List[str] = []
    if net["net_success"]:
        parts.append(f"{net['net_success']} Success")
    elif net["net_failure"]:
        parts.append(f"{net['net_failure']} Failure")
    else:
        parts.append("Wash (0 Net Success)")
    if net["net_advantage"]:
        parts.append(f"{net['net_advantage']} Advantage")
    if net["net_threat"]:
        parts.append(f"{net['net_threat']} Threat")
    if net["triumph"]:
        parts.append(f"{net['triumph']} Triumph")
    if net["despair"]:
        parts.append(f"{net['despair']} Despair")
    if net["light_side"]:
        parts.append(f"{net['light_side']} Light")
    if net["dark_side"]:
        parts.append(f"{net['dark_side']} Dark")

    return {
        "system": "sw-ffg",
        "pool": {k: int(pool.get(k, 0) or 0) for k in DICE_FACES if int(pool.get(k, 0) or 0) > 0},
        "rolled_dice": rolled_dice,
        "raw_symbols": totals,
        "net": net,
        "summary": " | ".join(parts),
    }


def default_sw_ffg_state() -> Dict[str, Any]:
    return {"destiny_pool": {"light": 2, "dark": 1}}


def flip_destiny_pool(state: Dict[str, Any], direction: str) -> Dict[str, Any]:
    """Flip one Destiny Point between Light and Dark sides atomically."""
    dp = dict((state or {}).get("destiny_pool") or {"light": 2, "dark": 1})
    light = int(dp.get("light", 0))
    dark = int(dp.get("dark", 0))
    if direction == "light_to_dark":
        if light <= 0:
            raise ValueError("No Light Side Destiny Points available to flip.")
        light -= 1
        dark += 1
    elif direction == "dark_to_light":
        if dark <= 0:
            raise ValueError("No Dark Side Destiny Points available to flip.")
        dark -= 1
        light += 1
    elif direction == "add_light":
        light += 1
    elif direction == "add_dark":
        dark += 1
    elif direction == "reset":
        light, dark = 2, 1
    else:
        raise ValueError(f"Unsupported destiny action: {direction}")

    new_state = dict(state or {})
    new_state["destiny_pool"] = {"light": light, "dark": dark}
    return new_state


def parse_oggdude_character_xml(xml_text: str) -> Dict[str, Any]:
    """Import an OggDude Star Wars Character Generator XML export."""
    root = ET.fromstring(xml_text)

    def _txt(path: str, default: str = "") -> str:
        el = root.find(path)
        return (el.text or "").strip() if el is not None else default

    name = _txt("Description/CharName") or _txt("Name") or "Unnamed Spacer"
    species = _txt("Species/SpeciesKey") or _txt("Species")
    career = _txt("Career/CareerKey") or _txt("Career")

    characteristics: Dict[str, int] = {}
    for ch in root.findall(".//Characteristics/CharCharacteristic"):
        cname = (ch.findtext("Name") or ch.findtext("Key") or "").strip()
        if not cname:
            continue
        rank = 0
        for tag in ("Purchased", "Species", "Career", "Specializations", "Gear"):
            v = ch.findtext(f"Rank/{tag}")
            if v and v.lstrip("-").isdigit():
                rank += int(v)
        characteristics[cname] = rank

    skills: List[Dict[str, Any]] = []
    for sk in root.findall(".//Skills/CharSkill"):
        key = (sk.findtext("Key") or "").strip()
        if not key:
            continue
        rank = 0
        for tag in ("Purchased", "Species", "Career", "Specializations", "Gear"):
            v = sk.findtext(f"Rank/{tag}")
            if v and v.lstrip("-").isdigit():
                rank += int(v)
        if rank > 0 or (sk.findtext("isCareer") or "").lower() == "true":
            skills.append({"key": key, "rank": rank, "career": (sk.findtext("isCareer") or "").lower() == "true"})

    return {
        "name": name,
        "summary_json": {"species": species, "career": career, "characteristics": characteristics},
        "sheet_json": {
            "species": species,
            "career": career,
            "characteristics": characteristics or {"Brawn": 2, "Agility": 2, "Intellect": 2, "Cunning": 2, "Willpower": 2, "Presence": 2},
            "skills": skills,
            "wounds": {"current": 0, "threshold": 12},
            "strain": {"current": 0, "threshold": 12},
            "soak": characteristics.get("Brawn", 2),
            "credits": int(_txt("Credits", "0") or 0) if _txt("Credits", "0").isdigit() else 0,
            "obligation": [],
            "duty": [],
            "morality": 50,
            "talents": [],
            "gear": [],
        },
    }
