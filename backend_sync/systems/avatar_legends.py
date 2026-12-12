"""Avatar Legends RPG (Magpie Games PbtA) native 2d6 + Balance & Conditions engine."""

from __future__ import annotations

import random
from typing import Any, Dict, Optional


AVATAR_CONDITIONS = ("Afraid", "Angry", "Foolish", "Guilty", "Insecure")


def default_avatar_legends_state() -> Dict[str, Any]:
    return {
        "era": "Hundred Years War",
        "scope": "Covert White Lotus Cell",
        "session_number": 5,
        "white_lotus_cover": "Compromised in Northern Water Tribe",
    }


def roll_avatar_legends(
    stat_name: str = "Passion",
    stat_value: int = 0,
    forward: int = 0,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    r = rng or random
    d1, d2 = r.randint(1, 6), r.randint(1, 6)
    mod = int(stat_value) + int(forward)
    total = d1 + d2 + mod
    if total >= 10:
        tier = "Strong Hit (10+)"
    elif total >= 7:
        tier = "Weak Hit (7–9)"
    else:
        tier = "Miss (6-)"
    return {
        "system": "avatar-legends",
        "stat_name": stat_name or "Stat",
        "stat_value": int(stat_value),
        "forward": int(forward),
        "rolls": [d1, d2],
        "total": total,
        "tier": tier,
        "summary": f"2d6 ({d1}+{d2}) + {stat_name} ({int(stat_value):+d})"
        + (f" {int(forward):+d} fwd" if forward else "")
        + f" = {total} -> {tier}",
    }
