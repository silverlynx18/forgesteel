"""Native TTRPG system engines (isolated per system_id)."""

from .draw_steel import roll_draw_steel_power, parse_draw_steel_hero
from .sw_ffg import roll_sw_ffg_pool, flip_destiny_pool, default_sw_ffg_state, parse_oggdude_character_xml
from .dnd_5e import roll_dnd_5e, default_dnd5e_state
from .shadowdark import roll_shadowdark, default_shadowdark_state, update_torch_state, torch_status

__all__ = [
    "roll_draw_steel_power",
    "parse_draw_steel_hero",
    "roll_sw_ffg_pool",
    "flip_destiny_pool",
    "default_sw_ffg_state",
    "parse_oggdude_character_xml",
    "roll_dnd_5e",
    "default_dnd5e_state",
    "roll_shadowdark",
    "default_shadowdark_state",
    "update_torch_state",
    "torch_status",
]
