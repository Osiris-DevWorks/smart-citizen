"""Can the ship's mining lasers break a rock? The maths behind the SCO
drawer's Minerals > Resolver sub-tab (4.2.0).

The parts come from the English ``base.ini``: CIG prints each mining laser's,
module's and gadget's numbers in its description (``Item Type: Mining
Laser`` with ``Mining Laser Power: 480 - 2400``, a module's ``Mining Laser
Power: 135%`` and ``Resistance: -15%``, a gadget's ``Resistance: -50%``), so
they follow each game patch with the next extraction, as the Minerals search
does. :func:`read_mining_parts` reads them; the vehicle lasers (the ROC's and
the hand-held ones, which print a Power Transfer instead) are left out, as are
the modules built into the ROC and the ATLS GEO.

The breakability formula is the community's, not CIG's (mort13's
BreakabilityChart, MIT, and GrimHEX give the same numbers):

- each laser's power is its maximum times each of its modules' power factor
  (``135%`` is 1.35, ``+15%`` is 1.15); active modules count only while on;
- the rock's effective resistance is its resistance times every laser's and
  module's resistance factor and the gadget's (``-25%`` is 0.75), at most 1;
- it breaks when the lasers' powers together reach
  ``mass * 0.2 / (1 - effective resistance)``.

:func:`break_plan` also says which heads to fire: the fewest, strongest first.
Instability changes how hard the charge window is to hold, not whether the
rock breaks, so it is shown and never scored.

Qt-free. Locked by ``tests/test_mining_break.py``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

LASER, MODULE, GADGET = "laser", "module", "gadget"

# The ships with mining heads, by the telemetry class name the game gives
# (ShipState.class_name). Each head: its size and the laser it comes with.
# A variant's class name starts with its hull's (ARGO_MOLE_Carbon_Edition).
STOCK_S1_ARBOR = "item_Mining_MiningLaser_Greycat_Default_S1"
STOCK_S2_ARBOR = "item_Mining_MiningLaser_Greycat_Default_S2"
STOCK_PITMAN = "item_Mining_MiningLaser_Drake_Default_S0"


@dataclass(frozen=True)
class MiningShip:
    class_name: str
    name: str
    heads: tuple            # ((size, stock laser key), ...)
    fixed: bool = False     # its lasers cannot be changed


MINING_SHIPS = (
    MiningShip("MISC_Prospector", "MISC Prospector", ((1, STOCK_S1_ARBOR),)),
    MiningShip("ARGO_MOLE", "Argo MOLE", ((2, STOCK_S2_ARBOR),) * 3),
    MiningShip("DRAK_Golem", "Drake Golem", ((1, STOCK_PITMAN),), fixed=True),
    MiningShip("GAMA_Hyun", "Gatac Hyun", ((1, STOCK_S1_ARBOR),)),
)
SHIPS_BY_CLASS = {ship.class_name: ship for ship in MINING_SHIPS}
# A variant with no mining laser: the hauler has a tractor beam in its place.
NO_LASER = ("drak_golem_ox",)
# In the key of a module that is built into a vehicle, the ROC's or the ATLS GEO's.
VEHICLE_MODULE = "_VehicleMod_"
DEFAULT_SHIP = MINING_SHIPS[0].class_name

# The power needed for a rock is its mass times this, over what resistance lets through.
MASS_POWER = 0.2


@dataclass(frozen=True)
class MiningPart:
    """A mining laser, module or gadget, from its base.ini description."""
    key: str                        # its name's loc key, e.g. item_Mining_Gadget_Gadget4
    name: str
    kind: str                       # LASER, MODULE or GADGET
    size: int = 0                   # a laser's
    power: float = 0.0              # a laser's maximum mining power
    min_power: float = 0.0
    slots: int = 0                  # a laser's module slots
    power_factor: float = 1.0       # a module's
    resistance_factor: float = 1.0  # a laser's, module's or gadget's
    active: bool = False            # an active module (counts only while on)
    english: str = ""               # its English name (Battlestations' loadouts match on it)


@dataclass
class MiningParts:
    lasers: dict = field(default_factory=dict)    # key -> MiningPart
    modules: dict = field(default_factory=dict)
    gadgets: dict = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.lasers)

    def get(self, key: str) -> Optional[MiningPart]:
        return self.lasers.get(key) or self.modules.get(key) or self.gadgets.get(key)

    def lasers_for(self, size: int) -> list:
        """The lasers a head of *size* takes, by name."""
        return sorted((p for p in self.lasers.values() if p.size == size),
                      key=lambda p: p.name.casefold())

    def module_list(self) -> list:
        return sorted(self.modules.values(), key=lambda p: p.name.casefold())

    def gadget_list(self) -> list:
        return sorted(self.gadgets.values(), key=lambda p: p.name.casefold())


_NUMBER = r"([+-]?\d+(?:\.\d+)?)"
_LINE_VALUE = re.compile(
    rf"^\s*([A-Za-z ]+?)\s*:\s*{_NUMBER}\s*(%)?\s*(?:-\s*{_NUMBER})?\s*(%)?\s*$")


def _factor(text: str, percent_of: bool) -> float:
    """A description's percentage as a factor. *percent_of* reads an unsigned
    value as a share (``135%`` is 1.35), else as a change (``10%`` is 1.1);
    a signed value is always a change (``+15%`` is 1.15, ``-25%`` 0.75)."""
    value = float(text)
    if percent_of and text[0] not in "+-":
        return value / 100
    return 1 + value / 100


def parse_part(key: str, name: str, description: str) -> Optional[MiningPart]:
    """The part a ``*_Desc`` value describes, or None when it is no ship
    mining laser, module or gadget with numbers SCO can use."""
    if "Item Type: Mining Laser" in description:
        kind = LASER
    elif "Item Type: Mining Module" in description:
        kind = MODULE
    elif "Item Type: Mining Gadget" in description:
        kind = GADGET
    else:
        return None
    values: dict = {}
    for line in description.replace("\\n", "\n").split("\n"):
        match = _LINE_VALUE.match(line)
        if match:
            label, first, pct, second, _ = match.groups()
            values.setdefault(label.strip().lower(), (first, pct, second))
    power = values.get("mining laser power")
    resistance = values.get("resistance")
    resistance_factor = _factor(resistance[0], False) if resistance else 1.0
    if kind == LASER:
        size = values.get("size")
        if power is None or power[1] or size is None:
            return None             # a vehicle or hand-held laser
        low, high = float(power[0]), float(power[2] or power[0])
        slots = values.get("module slots")
        return MiningPart(key, name, LASER, size=int(float(size[0])), power=high,
                          min_power=low if power[2] else high,
                          slots=int(float(slots[0])) if slots else 0,
                          resistance_factor=resistance_factor)
    power_factor = _factor(power[0], True) if power and power[1] else 1.0
    return MiningPart(key, name, kind, power_factor=power_factor,
                      resistance_factor=resistance_factor,
                      active=kind == MODULE and "Mining Module (Active)" in description)


def _ini_values(path: Optional[Path]) -> dict:
    """Every ``key=value`` of a base.ini, keys as the game has them less any
    ``,P`` suffix; empty when it is missing."""
    values: dict = {}
    if path is None:
        return values
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            for line in fh:
                key, sep, value = line.partition("=")
                if sep:
                    values[key.split(",", 1)[0].strip()] = value.rstrip("\r\n")
    except OSError:
        pass
    return values


def read_mining_parts(base_ini: Path, names_ini: Optional[Path] = None) -> MiningParts:
    """The mining lasers, modules and gadgets described in the English
    *base_ini*, named from *names_ini* (the selected language's) where it
    has the name. Empty when the file is missing."""
    english = _ini_values(base_ini)
    names = _ini_values(names_ini) if names_ini and names_ini != base_ini else {}
    parts = MiningParts()
    by_kind = {LASER: parts.lasers, MODULE: parts.modules, GADGET: parts.gadgets}
    for desc_key, description in english.items():
        if not desc_key.endswith("_Desc") or "Item Type: Mining" not in description:
            continue
        key = desc_key[:-len("_Desc")]
        if VEHICLE_MODULE in key:
            continue
        # Most parts are named by the key without _Desc; the newer modules
        # by that key with _Name on the end.
        name = next((table[k] for table in (names, english) for k in (key, key + "_Name")
                     if table.get(k, "").strip()), "").strip()
        if not name:
            continue
        part = parse_part(key, name, description)
        if part is not None:
            english_name = next((english[k] for k in (key, key + "_Name")
                                 if english.get(k, "").strip()), "").strip()
            by_kind[part.kind][key] = replace(part, english=english_name)
    return parts


def ship_for(class_name: str) -> Optional[MiningShip]:
    """The mining ship a telemetry class name is, a variant included."""
    low = (class_name or "").lower()
    if low.startswith(NO_LASER):
        return None
    for ship in MINING_SHIPS:
        base = ship.class_name.lower()
        if low == base or low.startswith(base + "_"):
            return ship
    return None


def stock_loadout(ship: MiningShip) -> list:
    """The ship's heads as it comes: ``[{"laser": key, "modules": []}, ...]``."""
    return [{"laser": laser, "modules": []} for _size, laser in ship.heads]


def lasers_of(ship: MiningShip, head: int, parts: MiningParts) -> list:
    """The lasers the ship's *head* takes, by name: only its own where they
    are fixed."""
    size, stock = ship.heads[head]
    return [laser for laser in parts.lasers_for(size) if laser.key == stock or not ship.fixed]


def fit_loadout(ship: MiningShip, saved, parts: MiningParts) -> list:
    """*saved* fitted to *ship* and the parts there are: one head per ship
    head, a laser that head takes (else the stock one), and no more modules
    than the laser has slots, each a module there is."""
    saved = saved if isinstance(saved, list) else []
    heads = []
    for index, (_size, stock) in enumerate(ship.heads):
        head = saved[index] if index < len(saved) and isinstance(saved[index], dict) else {}
        laser = parts.lasers.get(head.get("laser", ""))
        if laser not in lasers_of(ship, index, parts):
            laser = parts.lasers.get(stock)
        modules = [m if m in parts.modules else "" for m in head.get("modules", [])
                   if isinstance(m, str)] if laser else []
        slots = laser.slots if laser else 0
        modules = (modules + [""] * slots)[:slots]
        fitted = {"laser": laser.key if laser else stock, "modules": modules}
        crafted = head.get("crafted")
        if (laser is not None and laser.key == head.get("laser")
                and isinstance(crafted, (int, float)) and crafted > 0):
            fitted["crafted"] = float(crafted)
        heads.append(fitted)
    return heads


@dataclass(frozen=True)
class Head:
    """One head as fitted: its power and resistance factor."""
    power: float
    resistance_factor: float


def head_stats(head: dict, parts: MiningParts, active_on: bool) -> Head:
    """A head's power and resistance factor: its laser's times each module's
    (an active module's only while *active_on*), the power times the head's
    ``"crafted"`` bonus when it has one. An unknown laser has none."""
    laser = parts.lasers.get(head.get("laser", ""))
    if laser is None:
        return Head(0.0, 1.0)
    power, resistance = laser.power * head.get("crafted", 1.0), laser.resistance_factor
    for key in head.get("modules", []):
        module = parts.modules.get(key)
        if module is None or (module.active and not active_on):
            continue
        power *= module.power_factor
        resistance *= module.resistance_factor
    return Head(power, resistance)


def power_needed(mass: float, resistance_pct: float, factor: float) -> float:
    """The power that breaks a rock of *mass* and *resistance_pct* with the
    lasers' and gadget's resistance *factor*; ``math.inf`` when none can."""
    effective = min(max(resistance_pct / 100 * factor, 0.0), 1.0)
    if effective >= 1.0:
        return math.inf
    return mass * MASS_POWER / (1 - effective)


@dataclass(frozen=True)
class BreakPlan:
    breaks: bool
    needed: float           # the power needed with the heads fired
    have: float             # their power together
    heads: tuple            # the indexes of the heads to fire ((), can't break)


def break_plan(mass: float, resistance_pct: float, heads: list,
               gadget_factor: float = 1.0) -> BreakPlan:
    """Whether the *heads* (``Head``) break the rock, and which to fire: the
    fewest that do, strongest first. With none enough, every head's power
    against what they would need together."""
    order = sorted(range(len(heads)), key=lambda i: -heads[i].power)
    for count in range(1, len(order) + 1):
        chosen = order[:count]
        factor = gadget_factor * math.prod(heads[i].resistance_factor for i in chosen)
        needed = power_needed(mass, resistance_pct, factor)
        have = sum(heads[i].power for i in chosen)
        if have >= needed:
            return BreakPlan(True, needed, have, tuple(sorted(chosen)))
    factor = gadget_factor * math.prod(h.resistance_factor for h in heads)
    return BreakPlan(False, power_needed(mass, resistance_pct, factor),
                     sum(h.power for h in heads), ())
