"""Native TTRPG system engines (isolated per system_id)."""

from .draw_steel import roll_draw_steel_power, parse_draw_steel_hero
from .sw_ffg import roll_sw_ffg_pool, flip_destiny_pool, default_sw_ffg_state, parse_oggdude_character_xml
from .sw_d6 import roll_sw_d6, default_sw_d6_state, parse_d6_code
from .dnd_5e import roll_dnd_5e, default_dnd5e_state
from .shadowdark import roll_shadowdark, default_shadowdark_state, update_torch_state, torch_status
from .dolmenwood import roll_dolmenwood, default_dolmenwood_state, compute_encumbrance
from .avatar_legends import roll_avatar_legends, default_avatar_legends_state, AVATAR_CONDITIONS

__all__ = [
    "roll_draw_steel_power",
    "parse_draw_steel_hero",
    "roll_sw_ffg_pool",
    "flip_destiny_pool",
    "default_sw_ffg_state",
    "parse_oggdude_character_xml",
    "roll_sw_d6",
    "default_sw_d6_state",
    "parse_d6_code",
    "roll_dnd_5e",
    "default_dnd5e_state",
    "roll_shadowdark",
    "default_shadowdark_state",
    "update_torch_state",
    "torch_status",
    "roll_dolmenwood",
    "default_dolmenwood_state",
    "compute_encumbrance",
    "roll_avatar_legends",
    "default_avatar_legends_state",
    "AVATAR_CONDITIONS",
]
