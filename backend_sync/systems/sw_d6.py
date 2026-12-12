"""Star Wars D6 (West End Games 2e Revised & Expanded) native dice & pool engine."""

from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Optional


D6_RE = re.compile(r"^\s*(\d+)\s*[dD](?:\s*\+\s*(\d+))?\s*$")


def default_sw_d6_state() -> Dict[str, Any]:
    return {
        "imperial_heat": 1,
        "imperial_heat_max": 10,
        "rebel_trust": 0,
        "rebel_trust_max": 10,
        "active_location": "Rengali Sector Naval Academy",
    }


def parse_d6_code(code: str) -> tuple[int, int]:
    """Parse WEG D6 notation like '4D+1', '3D', '5D+2' -> (dice_count, pips)."""
    m = D6_RE.match(code or "")
    if not m:
        return 3, 0
    return max(1, min(30, int(m.group(1)))), max(0, min(20, int(m.group(2) or 0)))


def roll_sw_d6(
    code: str = "3D",
    difficulty: Optional[int] = None,
    multiple_actions: int = 1,
    force_point: bool = False,
    character_point: bool = False,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    r = rng or random
    base_dice, pips = parse_d6_code(code)
    map_penalty = max(0, multiple_actions - 1)
    effective_dice = max(1, base_dice - map_penalty)
    if force_point:
        effective_dice *= 2
        pips *= 2

    # Roll (effective_dice - 1) standard dice + 1 Wild Die
    standard_rolls: List[int] = [r.randint(1, 6) for _ in range(max(0, effective_dice - 1))]
    wild_rolls: List[int] = [r.randint(1, 6)]
    complication = wild_rolls[0] == 1
    exploded = False
    while wild_rolls[-1] == 6 and len(wild_rolls) < 12:
        exploded = True
        wild_rolls.append(r.randint(1, 6))

    cp_rolls: List[int] = []
    if character_point:
        cp_rolls.append(r.randint(1, 6))
        while cp_rolls[-1] == 6 and len(cp_rolls) < 8:
            cp_rolls.append(r.randint(1, 6))

    total_raw = sum(standard_rolls) + sum(wild_rolls) + sum(cp_rolls) + pips
    highest_std = max(standard_rolls) if standard_rolls else 0
    total_if_subtract = total_raw - (1 + highest_std) if complication else total_raw

    outcome = "Rolled"
    if difficulty is not None:
        outcome = "Success" if total_raw >= difficulty else "Failure"

    summary_parts = [f"Total {total_raw}"]
    if exploded:
        summary_parts.append(f"Wild Die Exploded! ({'+'.join(map(str, wild_rolls))})")
    if complication:
        summary_parts.append(f"WILD DIE 1 (Complication or -{1 + highest_std} -> {total_if_subtract})")
    if force_point:
        summary_parts.append("FORCE POINT (2x)")
    if character_point:
        summary_parts.append(f"+CP ({'+'.join(map(str, cp_rolls))})")
    if difficulty is not None:
        summary_parts.append(f"vs Diff {difficulty}: {outcome}")

    return {
        "system": "sw-d6",
        "code": code.upper().strip() or "3D",
        "effective_dice": effective_dice,
        "pips": pips,
        "multiple_action_penalty": -map_penalty,
        "force_point": force_point,
        "character_point": character_point,
        "standard_rolls": standard_rolls,
        "wild_rolls": wild_rolls,
        "cp_rolls": cp_rolls,
        "exploded": exploded,
        "complication": complication,
        "total": total_raw,
        "total_if_subtract": total_if_subtract,
        "difficulty": difficulty,
        "outcome": outcome,
        "summary": " | ".join(summary_parts),
    }
