"""Shadowdark RPG native module: real-time 1-hour Torch Timer + d20 checks."""

from __future__ import annotations

import random
import time
from typing import Any, Dict, Optional

from .dnd_5e import roll_dnd_5e

TORCH_DURATION_SECONDS = 3600  # 1 real-time hour


def default_shadowdark_state() -> Dict[str, Any]:
    return {
        "torch": {
            "lit": False,
            "remaining_seconds": TORCH_DURATION_SECONDS,
            "started_at": None,
            "holder": "",
        }
    }


def torch_status(state: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    now_ts = now if now is not None else time.time()
    t = dict((state or {}).get("torch") or default_shadowdark_state()["torch"])
    rem = int(t.get("remaining_seconds", TORCH_DURATION_SECONDS))
    if t.get("lit") and t.get("started_at"):
        elapsed = max(0, int(now_ts - float(t["started_at"])))
        rem = max(0, rem - elapsed)
        if rem == 0:
            t["lit"] = False
            t["started_at"] = None
    return {
        "lit": bool(t.get("lit")),
        "remaining_seconds": rem,
        "holder": t.get("holder", ""),
        "formatted": f"{rem // 60:02d}:{rem % 60:02d}",
    }


def update_torch_state(state: Dict[str, Any], action: str, holder: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    now_ts = now if now is not None else time.time()
    cur = torch_status(state, now=now_ts)
    new_torch = {
        "lit": cur["lit"],
        "remaining_seconds": cur["remaining_seconds"],
        "started_at": now_ts if cur["lit"] else None,
        "holder": holder or cur["holder"],
    }
    if action == "light":
        if new_torch["remaining_seconds"] <= 0:
            new_torch["remaining_seconds"] = TORCH_DURATION_SECONDS
        new_torch["lit"] = True
        new_torch["started_at"] = now_ts
    elif action == "extinguish":
        new_torch["lit"] = False
        new_torch["started_at"] = None
    elif action == "reset":
        new_torch["lit"] = False
        new_torch["remaining_seconds"] = TORCH_DURATION_SECONDS
        new_torch["started_at"] = None
    else:
        raise ValueError(f"Unknown torch action: {action}")

    new_state = dict(state or {})
    new_state["torch"] = new_torch
    return new_state


def roll_shadowdark(expression: str = "1d20", mode: str = "normal", rng: Optional[random.Random] = None) -> Dict[str, Any]:
    res = roll_dnd_5e(expression=expression, mode=mode, rng=rng)
    res["system"] = "shadowdark"
    return res
