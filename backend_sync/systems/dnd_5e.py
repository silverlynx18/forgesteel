"""D&D 5e (2014 & 2024 SRD) native roller & state helpers."""

from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Optional

DICE_TERM_RE = re.compile(r"([+-]?)\s*(\d*)d(\d+)|([+-]?\s*\d+)")


def default_dnd5e_state() -> Dict[str, Any]:
    return {"initiative_tracker": [], "party_gold_gp": 0}


def roll_dnd_5e(
    expression: str = "1d20",
    mode: str = "normal",  # 'normal' | 'advantage' | 'disadvantage'
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    """Roll standard 5e dice expressions (e.g. 1d20+5, 2d6+3, 8d6) with advantage/disadvantage on d20."""
    r = rng or random.Random()
    expr = (expression or "1d20").strip().lower().replace(" ", "")

    # Handle single d20 with advantage / disadvantage cleanly
    m_d20 = re.fullmatch(r"1?d20([+-]\d+)?", expr)
    if m_d20 and mode in ("advantage", "disadvantage"):
        mod = int(m_d20.group(1) or 0)
        a, b = r.randint(1, 20), r.randint(1, 20)
        kept = max(a, b) if mode == "advantage" else min(a, b)
        total = kept + mod
        return {
            "system": "dnd-5e",
            "expression": expr,
            "mode": mode,
            "rolls": [a, b],
            "kept": kept,
            "modifier": mod,
            "total": total,
            "critical": kept == 20,
            "fumble": kept == 1,
            "summary": f"{total} ({mode[:3].upper()}: [{a}, {b}] -> {kept}{mod:+d})",
        }

    total = 0
    breakdown: List[Dict[str, Any]] = []
    for m in DICE_TERM_RE.finditer(expr):
        if m.group(3):  # dice term
            sign = -1 if m.group(1) == "-" else 1
            count = max(1, min(100, int(m.group(2) or 1)))
            sides = max(2, min(1000, int(m.group(3))))
            rolls = [r.randint(1, sides) for _ in range(count)]
            subtotal = sign * sum(rolls)
            total += subtotal
            breakdown.append({"term": f"{'-' if sign < 0 else ''}{count}d{sides}", "rolls": rolls, "subtotal": subtotal})
        elif m.group(4):
            val = int(m.group(4).replace(" ", ""))
            total += val
            breakdown.append({"term": f"{val:+d}", "subtotal": val})

    return {
        "system": "dnd-5e",
        "expression": expr,
        "mode": mode,
        "breakdown": breakdown,
        "total": total,
        "summary": f"{total} ({expr})",
    }
