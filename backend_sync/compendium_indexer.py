"""Multi-system TTRPG compendium indexer into SQLite FTS5.

Supports four isolated native systems:
  - draw-steel : extracted from /home/owen/apps/forgesteel/src/data/
  - sw-ffg     : OggDude XML dataset + SW-Adversaries CSV/JSON
  - dnd-5e     : 5e-database SRD 2014 & 2024 JSON
  - shadowdark : foundryvtt-shadowdark SRD packs JSON
"""

from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "data" / "forgesteel.db"
COMPENDIUM_ROOT = Path(os.getenv("TTRPG_COMPENDIUM_ROOT", "/mnt/storage/homelab/ttrpg-compendium"))

HTML_TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def _clean_text(text: Any) -> str:
    if text is None:
        return ""
    if isinstance(text, (list, dict)):
        text = json.dumps(text, ensure_ascii=False)
    s = HTML_TAG_RE.sub(" ", str(text))
    return WS_RE.sub(" ", s).strip()


def ensure_compendium_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        PRAGMA journal_mode=WAL;
        PRAGMA busy_timeout=30000;
        CREATE TABLE IF NOT EXISTS compendium_entries (
            id TEXT PRIMARY KEY,
            system_id TEXT NOT NULL,
            entry_type TEXT NOT NULL,
            name TEXT NOT NULL,
            sourcebook TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            body_json TEXT NOT NULL,
            search_text TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_compendium_system_type
            ON compendium_entries(system_id, entry_type);
        CREATE VIRTUAL TABLE IF NOT EXISTS compendium_fts USING fts5(
            entry_id UNINDEXED,
            system_id UNINDEXED,
            entry_type,
            name,
            sourcebook,
            search_text,
            tokenize='unicode61'
        );
        """
    )


def _xml_text(elem: ET.Element, tag: str) -> str:
    node = elem.find(tag)
    if node is None:
        return ""
    return _clean_text("".join(node.itertext()))


def _xml_to_dict(elem: ET.Element, depth: int = 0) -> Any:
    if depth > 4:
        return _clean_text("".join(elem.itertext()))
    children = list(elem)
    if not children:
        return _clean_text(elem.text or "")
    out: Dict[str, Any] = {}
    for ch in children:
        val = _xml_to_dict(ch, depth + 1)
        if ch.tag in out:
            if not isinstance(out[ch.tag], list):
                out[ch.tag] = [out[ch.tag]]
            out[ch.tag].append(val)
        else:
            out[ch.tag] = val
    return out


def iter_draw_steel_entries() -> Iterable[Tuple[str, str, str, str, str, str, str, str]]:
    """Extract Draw Steel rules/entities directly from Forge Steel src/data/*.ts."""
    src_data = REPO_ROOT / "src" / "data"
    if not src_data.exists():
        return

    name_re = re.compile(r"\bname:\s*['\"]([^'\"]{2,100})['\"]")
    desc_re = re.compile(r"\bdescription:\s*['\"]([^'\"]{4,400})['\"]")
    id_re = re.compile(r"\bid:\s*['\"]([^'\"]{2,100})['\"]")

    seen: set[str] = set()
    for ts_file in sorted(src_data.rglob("*.ts")):
        rel = ts_file.relative_to(src_data)
        parts = rel.parts
        entry_type = parts[0] if len(parts) > 1 else ts_file.stem.replace("-data", "")
        text = ts_file.read_text(encoding="utf-8", errors="ignore")

        # Split by object blocks with id + name
        blocks = re.split(r"(?=\bid:\s*['\"])", text)
        file_hits = 0
        for blk in blocks:
            m_name = name_re.search(blk[:600])
            if not m_name:
                continue
            name = _clean_text(m_name.group(1))
            if not name or name.lower() in {"default", "none", "standard"}:
                continue
            m_id = id_re.search(blk[:200])
            raw_id = m_id.group(1) if m_id else f"{ts_file.stem}-{name}"
            eid = f"draw-steel:{entry_type}:{raw_id}"
            if eid in seen:
                continue
            seen.add(eid)
            m_desc = desc_re.search(blk[:1500])
            desc = _clean_text(m_desc.group(1)) if m_desc else ""
            body = {
                "id": raw_id,
                "name": name,
                "entry_type": entry_type,
                "source_file": str(rel),
                "description": desc,
            }
            summary = desc[:240] if desc else f"Draw Steel {entry_type} ({ts_file.stem})"
            search_text = f"{name} {entry_type} {ts_file.stem} {desc}"
            file_hits += 1
            yield (eid, "draw-steel", entry_type, name, "Draw Steel Core (Forge Steel v10.210)", summary, json.dumps(body), search_text)

        if file_hits == 0:
            name = ts_file.stem.replace("-", " ").title()
            eid = f"draw-steel:{entry_type}:{ts_file.stem}"
            if eid not in seen:
                seen.add(eid)
                body = {"name": name, "entry_type": entry_type, "source_file": str(rel)}
                yield (eid, "draw-steel", entry_type, name, "Draw Steel Core", f"Draw Steel {entry_type}", json.dumps(body), f"{name} {entry_type}")


def iter_dnd5e_entries() -> Iterable[Tuple[str, str, str, str, str, str, str, str]]:
    """Index 5e-database 2014 & 2024 SRD English JSON."""
    base = COMPENDIUM_ROOT / "dnd-5e" / "5e-database" / "src"
    if not base.exists():
        return

    for edition in ("2014", "2024"):
        en_dir = base / edition / "en"
        if not en_dir.exists():
            continue
        sourcebook = f"D&D 5e SRD ({edition})"
        for jf in sorted(en_dir.glob("*.json")):
            entry_type = jf.stem.replace("5e-SRD-", "").lower().replace("-", "_")
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, list):
                continue
            for item in data:
                if not isinstance(item, dict):
                    continue
                name = _clean_text(item.get("name") or item.get("index"))
                idx = _clean_text(item.get("index") or name)
                if not name:
                    continue
                eid = f"dnd-5e:{edition}:{entry_type}:{idx}"
                desc = item.get("desc") or item.get("description") or ""
                if isinstance(desc, list):
                    desc = " ".join(str(x) for x in desc)
                desc_clean = _clean_text(desc)
                extra_bits: List[str] = []
                for k in ("level", "school", "type", "size", "challenge_rating", "armor_class", "hit_points", "casting_time", "range"):
                    if k in item and item[k] not in (None, "", []):
                        v = item[k]
                        if isinstance(v, dict):
                            v = v.get("name") or v.get("value") or str(v)
                        extra_bits.append(f"{k}:{v}")
                summary = (" | ".join(extra_bits[:5]) + (" — " if extra_bits and desc_clean else "") + desc_clean)[:260]
                search_text = f"{name} {entry_type} {edition} {' '.join(extra_bits)} {desc_clean[:1200]}"
                yield (eid, "dnd-5e", entry_type, name, sourcebook, summary, json.dumps(item, ensure_ascii=False), search_text)


def iter_sw_ffg_entries() -> Iterable[Tuple[str, str, str, str, str, str, str, str]]:
    """Index FFG Star Wars OggDude XML + SW-Adversaries CSV/JSON."""
    seen: set[str] = set()
    ogg = COMPENDIUM_ROOT / "sw-ffg" / "oggdude-dataset" / "DataCustom"
    if ogg.exists():
        # Directory-based XML collections (1 entity per file)
        dir_map = [
            ("Species", "species"),
            ("Careers", "career"),
            ("Specializations", "specialization"),
            ("Force Powers", "force_power"),
            ("Vehicles", "vehicle"),
            ("SigAbilities", "signature_ability"),
        ]
        for sub, etype in dir_map:
            d = ogg / sub
            if not d.exists():
                continue
            for xf in sorted(d.glob("*.xml")):
                try:
                    root = ET.parse(xf).getroot()
                except Exception:
                    continue
                key = _xml_text(root, "Key") or xf.stem
                name = _xml_text(root, "Name") or xf.stem
                desc = _xml_text(root, "Description")
                sources = _xml_text(root, "Sources") or "FFG Star Wars (OggDude)"
                eid = f"sw-ffg:{etype}:{key}"
                if eid in seen:
                    continue
                seen.add(eid)
                body = _xml_to_dict(root)
                summary = desc[:260] if desc else f"FFG Star Wars {etype}: {name}"
                search_text = f"{name} {etype} {sources} {desc[:1200]}"
                yield (eid, "sw-ffg", etype, name, sources[:120], summary, json.dumps(body, ensure_ascii=False), search_text)

        # Flat multi-item XML files
        file_map = [
            ("Weapons.xml", "weapon"),
            ("Armor.xml", "armor"),
            ("Gear.xml", "gear"),
            ("Talents.xml", "talent"),
            ("ItemAttachments.xml", "attachment"),
            ("Obligations.xml", "obligation"),
            ("Duty.xml", "duty"),
            ("Moralities.xml", "morality"),
            ("Skills.xml", "skill"),
        ]
        for fname, etype in file_map:
            xf = ogg / fname
            if not xf.exists():
                continue
            try:
                root = ET.parse(xf).getroot()
            except Exception:
                continue
            for child in list(root):
                key = _xml_text(child, "Key") or _xml_text(child, "Name")
                name = _xml_text(child, "Name") or key
                if not name:
                    continue
                eid = f"sw-ffg:{etype}:{key}"
                if eid in seen:
                    continue
                seen.add(eid)
                desc = _xml_text(child, "Description")
                sources = _xml_text(child, "Sources") or "FFG Star Wars (OggDude)"
                body = _xml_to_dict(child)
                summary = desc[:260] if desc else f"FFG Star Wars {etype}: {name}"
                search_text = f"{name} {etype} {sources} {desc[:1000]}"
                yield (eid, "sw-ffg", etype, name, sources[:120], summary, json.dumps(body, ensure_ascii=False), search_text)

    # SW-Adversaries CSV
    adv_dir = COMPENDIUM_ROOT / "sw-ffg" / "sw-adversaries" / "csv" / "input"
    if adv_dir.exists():
        for cf in sorted(adv_dir.glob("*.csv")):
            with cf.open("r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    name = _clean_text(row.get("Name") or row.get("name"))
                    if not name:
                        continue
                    eid = f"sw-ffg:adversary:{cf.stem}:{i}:{name.lower().replace(' ', '_')}"
                    if eid in seen:
                        continue
                    seen.add(eid)
                    atype = _clean_text(row.get("Type") or row.get("type") or "Adversary")
                    soak = _clean_text(row.get("Soak") or "")
                    wounds = _clean_text(row.get("Wounds") or "")
                    summary = f"{atype} | Soak {soak} | Wounds {wounds} | {cf.stem.title()}"
                    search_text = f"{name} adversary {atype} {cf.stem} " + " ".join(_clean_text(v) for v in row.values() if v)
                    yield (eid, "sw-ffg", "adversary", name, f"SW-Adversaries ({cf.stem})", summary[:260], json.dumps(row, ensure_ascii=False), search_text[:1500])


def iter_shadowdark_entries() -> Iterable[Tuple[str, str, str, str, str, str, str, str]]:
    """Index foundryvtt-shadowdark SRD packs JSON."""
    packs = COMPENDIUM_ROOT / "shadowdark" / "foundryvtt-shadowdark" / "data" / "packs"
    if not packs.exists():
        return

    seen: set[str] = set()
    for pack_dir in sorted(packs.iterdir()):
        if not pack_dir.is_dir():
            continue
        etype = pack_dir.name.replace(".db", "").replace("-", "_")
        for jf in sorted(pack_dir.glob("*.json")):
            try:
                item = json.loads(jf.read_text(encoding="utf-8"))
            except Exception:
                continue
            name = _clean_text(item.get("name") or jf.stem)
            if not name:
                continue
            raw_id = _clean_text(item.get("_id") or jf.stem)
            eid = f"shadowdark:{etype}:{raw_id}"
            if eid in seen:
                continue
            seen.add(eid)
            sys_block = item.get("system") or {}
            desc = _clean_text(sys_block.get("description") or item.get("text") or "")
            summary = desc[:260] if desc else f"Shadowdark {etype}: {name}"
            search_text = f"{name} {etype} {desc[:1200]}"
            yield (eid, "shadowdark", etype, name, "Shadowdark SRD", summary, json.dumps(item, ensure_ascii=False), search_text)


def rebuild_compendium_index(db_path: Path = DEFAULT_DB) -> Dict[str, int]:
    """Rebuild all 4 system compendiums into SQLite FTS5 and return counts per system."""
    conn = sqlite3.connect(str(db_path))
    ensure_compendium_schema(conn)
    conn.execute("DELETE FROM compendium_entries")
    conn.execute("DELETE FROM compendium_fts")

    counts: Dict[str, int] = {}
    batch_entries: List[Tuple[str, str, str, str, str, str, str, str]] = []
    batch_fts: List[Tuple[str, str, str, str, str, str]] = []

    def _flush() -> None:
        if not batch_entries:
            return
        conn.executemany(
            """
            INSERT OR REPLACE INTO compendium_entries
            (id, system_id, entry_type, name, sourcebook, summary, body_json, search_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            batch_entries,
        )
        conn.executemany(
            """
            INSERT INTO compendium_fts
            (entry_id, system_id, entry_type, name, sourcebook, search_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            batch_fts,
        )
        batch_entries.clear()
        batch_fts.clear()

    for loader in (iter_draw_steel_entries, iter_sw_ffg_entries, iter_dnd5e_entries, iter_shadowdark_entries):
        for row in loader():
            eid, sys_id, etype, name, src, summary, body_json, search_text = row
            counts[sys_id] = counts.get(sys_id, 0) + 1
            batch_entries.append(row)
            batch_fts.append((eid, sys_id, etype, name, src, search_text))
            if len(batch_entries) >= 500:
                _flush()
    _flush()
    conn.commit()
    conn.close()
    return counts


if __name__ == "__main__":
    totals = rebuild_compendium_index()
    print(json.dumps({"status": "indexed", "db": str(DEFAULT_DB), "counts": totals, "total": sum(totals.values())}, indent=2))
