"""Dolmenwood (Necrotic Gnome / OSE) native dice & coin-encumbrance engine."""

from __future__ import annotations

import random
from typing import Any, Dict, Optional


def default_dolmenwood_state() -> Dict[str, Any]:
    return {
        "season": "Autumn",
        "weather": "Misty Wood",
        "current_hex": "Prigwort (1106)",
        "day_count": 1,
        "forging_days_remaining": 6,
    }


def compute_encumbrance(total_coins: int) -> Dict[str, Any]:
    c = max(0, int(total_coins))
    if c <= 400:
        return {"coins": c, "speed_ft": 40, "tier": "Unencumbered", "next_threshold": 401, "free_to_next": 400 - c}
    if c <= 800:
        return {"coins": c, "speed_ft": 30, "tier": "Lightly Encumbered", "next_threshold": 801, "free_to_next": 800 - c}
    if c <= 1200:
        return {"coins": c, "speed_ft": 20, "tier": "Heavily Encumbered", "next_threshold": 1201, "free_to_next": 1200 - c}
    if c <= 1600:
        return {"coins": c, "speed_ft": 10, "tier": "Overloaded", "next_threshold": 1601, "free_to_next": 1600 - c}
    return {"coins": c, "speed_ft": 0, "tier": "Immobile", "next_threshold": 1600, "free_to_next": 0}


def roll_dolmenwood(
    mode: str = "d20",
    modifier: int = 0,
    target: Optional[int] = None,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    r = rng or random
    m = (mode or "d20").lower()
    if m == "skill_d6":
        die = r.randint(1, 6)
        tgt = target if target is not None else 2
        success = die <= tgt
        return {
            "system": "dolmenwood",
            "mode": "skill_d6",
            "rolls": [die],
            "total": die,
            "target": tgt,
            "success": success,
            "summary": f"Skill Check d6: {die} vs <= {tgt} -> {'SUCCESS' if success else 'FAIL'}",
        }
    if m == "morale_2d6":
        d1, d2 = r.randint(1, 6), r.randint(1, 6)
        tot = d1 + d2
        tgt = target if target is not None else 7
        success = tot <= tgt
        return {
            "system": "dolmenwood",
            "mode": "morale_2d6",
            "rolls": [d1, d2],
            "total": tot,
            "target": tgt,
            "success": success,
            "summary": f"Morale/Reaction 2d6 ({d1}+{d2}={tot}) vs <= {tgt} -> {'HOLDS' if success else 'FLEES/HOSTILE'}",
        }
    # Default d20 attack or save
    die = r.randint(1, 20)
    tot = die + int(modifier)
    tag = "NAT 20!" if die == 20 else ("NAT 1!" if die == 1 else "")
    outcome = ""
    if target is not None:
        outcome = " | HIT/SAVE" if tot >= target else " | MISS/FAIL"
    return {
        "system": "dolmenwood",
        "mode": "d20",
        "rolls": [die],
        "modifier": int(modifier),
        "total": tot,
        "target": target,
        "summary": f"d20 ({die}) {modifier:+d} = {tot} {tag}{outcome}".strip(),
    }
