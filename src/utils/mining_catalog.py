"""Where minerals are found and what they craft, for the SCO drawer searches.

Qt-free and settings-free. Two sources:

- The game's Mining Compendium journal (``Journal_General_Mining_Compendium_
  Content`` in the loaded strings): lines like
  ``Beryl - Aaron Halo, ARC-L3, Wala``, under ``** Tier **`` headings when
  present (community string packs add them; the stock text has none, so
  the tier is then empty). :func:`parse_mining_compendium` reads it into
  :class:`MineralInfo` records.
- ``crafting_index.json``, written next to the enhancement INIs by
  ``scripts/generate_enhancements_ini.py`` from the DataForge crafting
  blueprints (:data:`CRAFTING_INDEX_FILE`). :func:`load_crafting_index`
  reads it into a :class:`CraftingIndex`. Since 4.0.0 (version 2) it also
  holds every blueprint's crafting slots for the SCO Order tab
  (``src/utils/crafting_order.py``).

The compendium only names locations, so :func:`star_system` files each one
under Stanton, Pyro or Nyx from a short curated list
(:data:`STAR_SYSTEM_LOCATIONS`) plus the lagrange-point and suffix rules.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from src.utils.atomic_io import atomic_write_text, read_bytes_retrying
from src.utils.mining_signatures import ORE_SIGNATURES

COMPENDIUM_KEY = "Journal_General_Mining_Compendium_Content"
CRAFTING_INDEX_FILE = "crafting_index.json"
# Order tab material keys for a slot whose material is no commodity: an item
# (named in ``CraftingIndex.item_materials``) or one nothing names.
ORDER_ITEM_MATERIAL = "item:"
ORDER_UNKNOWN_MATERIAL = "unknown:"

STANTON, PYRO, NYX = "Stanton", "Pyro", "Nyx"
# Locations the compendium lists that no rule below places. Lower-cased.
STAR_SYSTEM_LOCATIONS: dict[str, frozenset[str]] = {
    STANTON: frozenset({
        "aaron halo", "aberdeen", "arial", "calliope", "cellin", "clio",
        "daymar", "euterpe", "hurston", "ita", "lyria", "magda",
        "magda sand caves", "microtech", "wala", "yela", "yela ring",
    }),
    PYRO: frozenset({
        "adir", "akiro cluster", "bloom", "fairo", "fuego", "ignis", "monox",
        "terminus", "vatra", "vuur",
    }),
    NYX: frozenset({"glaciem ring", "keeger belt"}),
}
SYSTEM_ORDER = (STANTON, PYRO, NYX)
# The compendium's own prose spells some ores differently from their
# DataForge loc keys (a CIG typo): lower-cased compendium name -> table key.
COMPENDIUM_ORE_ALIASES = {"savrilium": "savrillium"}
# Compendium minerals whose crafting material CIG names differently:
# lower-cased compendium name -> crafting index key (LIVE 4.9 data).
CRAFTING_MATERIAL_ALIASES = {
    "aluminium": "aluminum",
    "beradon": "beradom",
    "caranite": "carinite",
    "ice": "pressurized_ice",
}
# What mines a mineral, in the order the drawer's list is split by (#682): a
# ship, a ROC or GEO, or a hand tool.
SHIP, ROC, HAND = "ship", "roc", "hand"
# The compendium does not say which. The ores a ship mines are the ones the
# scanner knows by name (:func:`ore_key`), and these are the others, by the
# element files of the game's data (5.0): ``minableelement_groundvehicle_*``
# and ``minableelement_fps_*``. Caranite has one of each.
GEMS: dict[str, tuple[str, ...]] = {
    ROC: ("Beradon", "Caranite", "Feynmaline", "Glacosite"),
    HAND: ("Aphorite", "Caranite", "Dolivine", "Hadanite", "Janalite", "Sadaryx"),
}
# What a scan says for each of those groups (a ``SignatureMatch.kind``). All
# its rocks have one signature, whatever is in them, so a scan never tells one
# gem from another and only a whole group can be watched for.
GROUP_KINDS = {ROC: "roc", HAND: "fps"}
# Stanton's lagrange points: HUR-L1, ARC-L5, ...
_STANTON_LAGRANGE = re.compile(r"^(?:ARC|CRU|HUR|MIC)-L\d$", re.IGNORECASE)
_TIER_LINE = re.compile(r"^\*+\s*(.+?)\s*\*+$")


@dataclass(frozen=True)
class MineralInfo:
    name: str
    tier: str
    locations: tuple[str, ...]


def star_system(location: str) -> str:
    """The star system a compendium location belongs to, or ``""``."""
    low = location.strip().lower()
    if "(nyx)" in low:
        return NYX
    if "pyro" in low:
        return PYRO
    if "stanton" in low or _STANTON_LAGRANGE.match(location.strip()):
        return STANTON
    for system, names in STAR_SYSTEM_LOCATIONS.items():
        if low in names:
            return system
    return ""


def locations_by_system(locations) -> dict[str, list[str]]:
    """Group locations by star system in :data:`SYSTEM_ORDER`; unplaced ones
    (e.g. "All Moons/Planets/Caves") go under ``""`` last."""
    grouped: dict[str, list[str]] = {}
    for loc in sorted(locations, key=str.lower):
        grouped.setdefault(star_system(loc), []).append(loc)
    order = [s for s in SYSTEM_ORDER if s in grouped] + ([""] if "" in grouped else [])
    return {s: grouped[s] for s in order}


def parse_mining_compendium(content: str) -> dict[str, MineralInfo]:
    """Minerals listed in the compendium text, keyed by name.

    Takes the loc value as stored (``\\n`` escapes) or with real newlines.
    A mineral line is one word, `` - ``, then comma-separated locations;
    anything else (intro prose, notes) is skipped.
    """
    minerals: dict[str, MineralInfo] = {}
    tier = ""
    for raw in re.split(r"\\n|\n", content or ""):
        line = raw.strip()
        heading = _TIER_LINE.match(line)
        if heading:
            tier = heading.group(1)
            continue
        name, sep, rest = line.partition(" - ")
        name = name.strip()
        if not sep or not name or " " in name:
            continue
        locations = tuple(
            re.sub(r"^Found in\s+", "", part.strip(), flags=re.IGNORECASE)
            for part in rest.split(",") if part.strip()
        )
        if locations:
            minerals[name] = MineralInfo(name, tier, locations)
    return minerals


def read_compendium(base_ini: Path) -> dict[str, MineralInfo]:
    """The compendium minerals from a ``base.ini``; empty when it is missing.

    Keys are matched the way ``parse_ini_file`` reads them: any ``,P``-style
    suffix CIG puts after a key is dropped, and case doesn't matter.
    """
    wanted = COMPENDIUM_KEY.lower()
    try:
        with open(base_ini, encoding="utf-8-sig", errors="replace") as fh:
            for line in fh:
                key, sep, value = line.partition("=")
                if sep and key.split(",", 1)[0].strip().lower() == wanted:
                    return parse_mining_compendium(value.rstrip("\r\n"))
    except OSError:
        pass
    return {}


def ore_key(mineral: str) -> str | None:
    """The ``ORE_SIGNATURES`` key for a compendium mineral, or None when the
    scanner has no signature for it (so a scan can never decode to it)."""
    low = mineral.lower()
    key = COMPENDIUM_ORE_ALIASES.get(low, low)
    return key if key in ORE_SIGNATURES else None


def ore_signature(mineral: str) -> tuple[int, int] | None:
    """``(base RS, largest cluster)`` for a compendium mineral, if known."""
    key = ore_key(mineral)
    return ORE_SIGNATURES[key] if key else None


def _gem_key(mineral: str) -> str:
    """One key for a gem whichever way CIG spells it (Caranite, Carinite)."""
    low = mineral.lower()
    return CRAFTING_MATERIAL_ALIASES.get(low, low)


def mining_tools(mineral: str) -> tuple[str, ...]:
    """What mines a compendium mineral, empty for one a later patch added."""
    if ore_key(mineral):
        return (SHIP,)
    key = _gem_key(mineral)
    return tuple(tool for tool, gems in GEMS.items() if key in map(_gem_key, gems))


def minerals_by_tool(minerals: dict[str, MineralInfo]) -> dict[str, list[MineralInfo]]:
    """The minerals under what mines them, each group by name. One that two
    tools mine is in both. Any that no tool is known for come first, under
    ``""``, so that they are never taken for the last group's."""
    groups: dict[str, list[MineralInfo]] = {tool: [] for tool in ("", SHIP, ROC, HAND)}
    for name in sorted(minerals, key=str.lower):
        for tool in mining_tools(name) or ("",):
            groups[tool].append(minerals[name])
    return {tool: found for tool, found in groups.items() if found}


def minerals_at(location: str, minerals: dict[str, MineralInfo]) -> list[str]:
    """Names of the minerals the compendium lists at *location*."""
    low = location.lower()
    return sorted(m.name for m in minerals.values()
                  if any(loc.lower() == low for loc in m.locations))


@dataclass
class CraftingIndex:
    """Material <-> crafted item links from the DataForge blueprints.

    ``materials`` maps a material's internal name to its display names and
    the ``(category, item)`` pairs it goes into.

    ``blueprints``, ``stats`` and ``curves`` are the Order tab's (version 2,
    empty in an index an older generation wrote): each blueprint's slots
    with amounts, lowest qualities and quality ramps, the stat names, and
    the ramps they share by index. ``item_materials`` names the slot
    materials that are items, not commodities (:data:`ORDER_ITEM_MATERIAL`
    keys). See ``generate_enhancements_ini._build_crafting_order`` for the
    shape.
    """
    materials: dict[str, dict] = field(default_factory=dict)
    blueprints: list[dict] = field(default_factory=list)
    stats: dict[str, str] = field(default_factory=dict)
    curves: list[dict] = field(default_factory=list)
    item_materials: dict[str, str] = field(default_factory=dict)

    def material_name(self, key: str) -> str:
        """A material's display name (its first, shortest one), an item
        material's name, or its key. A material nothing names
        (:func:`is_unknown_material`) is left to the caller to word."""
        names = (self.materials.get(key) or {}).get("names") or []
        if names:
            return names[0]
        return self.item_materials.get(key) or key

    def material_names(self) -> dict[str, list[str]]:
        return {key: entry.get("names") or [key] for key, entry in self.materials.items()}

    def items_using(self, material_key: str) -> list[tuple[str, str]]:
        entry = self.materials.get(material_key) or {}
        return [tuple(pair) for pair in entry.get("items", [])]

    def materials_for(self, item: str) -> list[str]:
        """Display names of every material that goes into *item*."""
        return sorted(
            (entry.get("names") or [key])[0]
            for key, entry in self.materials.items()
            if any(name == item for _cat, name in entry.get("items", []))
        )

    def items(self) -> dict[str, str]:
        """Every crafted item, with its category."""
        return {name: cat for entry in self.materials.values()
                for cat, name in entry.get("items", [])}

    def material_key_for(self, mineral: str) -> str | None:
        """The crafting material for a compendium *mineral*, or None.

        A known spelling difference (:data:`CRAFTING_MATERIAL_ALIASES`) wins,
        then a material named exactly *mineral*, then one whose name starts
        with it ("Beryl (Raw)"), so "Copper" never lands on "Copper Ore"
        while a material called "Copper" exists.
        """
        low = mineral.lower()
        alias = CRAFTING_MATERIAL_ALIASES.get(low)
        if alias in self.materials:
            return alias
        names = {key: [n.lower() for n in entry.get("names") or []] + [key.lower()]
                 for key, entry in self.materials.items()}
        for key, lowered in names.items():
            if low in lowered:
                return key
        for key, lowered in names.items():
            if any(n.split(" ")[0] == low for n in lowered):
                return key
        return None


def is_unknown_material(key: str) -> bool:
    """True for an Order slot material nothing in the cache names."""
    return key.startswith(ORDER_UNKNOWN_MATERIAL)


def load_crafting_index(path: Path) -> CraftingIndex:
    """Read ``crafting_index.json``; an empty index when missing or unreadable.

    Retries the moment a generation swaps the file in (atomic_io), which on
    Windows refuses a reader, so a drawer refresh then never reads empty.
    """
    try:
        data = json.loads(read_bytes_retrying(path).decode("utf-8"))
    except (OSError, ValueError):
        return CraftingIndex()
    if not isinstance(data, dict):
        return CraftingIndex()

    def part(name: str, kind: type):
        value = data.get(name)
        return value if isinstance(value, kind) else kind()

    return CraftingIndex(part("materials", dict), part("blueprints", list),
                         part("stats", dict), part("curves", list), part("mnames", dict))


def write_crafting_index(path: Path, materials: dict[str, dict],
                         order: dict | None = None) -> None:
    """Write the index the generator builds (see :class:`CraftingIndex`):
    the materials, plus the Order tab's ``blueprints``, ``stats``,
    ``curves`` and ``mnames`` (item materials) when *order* holds them.

    Replaced in one step like every file a generation writes (atomic_io,
    #476), so a run cut off here leaves the old index whole. Written without
    indents: the blueprints' slots make it a few hundred KB.
    """
    data: dict = {"version": 2, "materials": materials}
    for name in ("blueprints", "stats", "curves", "mnames"):
        data[name] = (order or {}).get(name) or ({} if name in ("stats", "mnames") else [])
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, separators=(",", ":")))
