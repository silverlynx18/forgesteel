"""Draw Steel native rules module: 2d10 Power Rolls & .ds-hero parser."""

from __future__ import annotations

import random
from typing import Any, Dict, Optional


def roll_draw_steel_power(
    modifier: int = 0,
    edges: int = 0,
    banes: int = 0,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    """Execute a Draw Steel 2d10 Power Roll with edges, banes, tier calculation, and crits."""
    r = rng or random.Random()
    d1, d2 = r.randint(1, 10), r.randint(1, 10)
    natural = d1 + d2

    net_edge = max(-2, min(2, int(edges) - int(banes)))
    edge_bonus = 2 if net_edge == 1 else (-2 if net_edge == -1 else 0)
    total = natural + int(modifier) + edge_bonus

    if total <= 11:
        tier = 1
    elif total <= 16:
        tier = 2
    else:
        tier = 3

    # Double edge bumps tier +1 (max 3); double bane drops tier -1 (min 1)
    if net_edge == 2:
        tier = min(3, tier + 1)
    elif net_edge == -2:
        tier = max(1, tier - 1)

    critical = natural >= 19
    return {
        "system": "draw-steel",
        "dice": [d1, d2],
        "natural": natural,
        "modifier": int(modifier),
        "net_edge": net_edge,
        "edge_bonus": edge_bonus,
        "total": total,
        "tier": tier,
        "critical": critical,
        "summary": f"Tier {tier}{' (CRIT!)' if critical else ''} — {total} ({d1}+{d2}{modifier:+d}{f', net edge {net_edge:+d}' if net_edge else ''})",
    }


def parse_draw_steel_hero(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize an exported Forge Steel .ds-hero JSON blob into summary_json + sheet_json."""
    name = raw.get("name") or "Unnamed Hero"
    ancestry = (raw.get("ancestry") or {}).get("name", "") if isinstance(raw.get("ancestry"), dict) else str(raw.get("ancestry") or "")
    cls = (raw.get("class") or {}).get("name", "") if isinstance(raw.get("class"), dict) else str(raw.get("class") or "")
    level = (raw.get("class") or {}).get("level", 1) if isinstance(raw.get("class"), dict) else int(raw.get("level", 1) or 1)
    career = (raw.get("career") or {}).get("name", "") if isinstance(raw.get("career"), dict) else str(raw.get("career") or "")
    return {
        "name": name,
        "summary_json": {
            "ancestry": ancestry,
            "class": cls,
            "career": career,
            "level": level,
        },
        "sheet_json": raw,
    }
