"""Per-blueprint-item metadata for the Blueprints shuttle filters (#157 follow-up).

The Blueprints ownership section lets users filter the blueprint catalogue by
the mission it drops from and by ship-component attributes (type / class /
size / grade). Those attributes are not reliably on a mission's blueprint
bullets: the ``[CLASS-Sx-grade]`` tag only appears inline when the "annotate
components in mission descriptions" toggle is on. The robust source is each
component's own ``item_Name*`` entry, which stays tagged whenever the
components enhancement is generated and whose loc key encodes the component
type (QDRV / SHLD / COOL / RADR / ...). We join the blueprint bullet display
names to those component entries by normalized name (an exact match after the
leading tag is stripped).

Mission names come from pairing each blueprint-bearing ``..._Desc_NNN`` entry
with its sibling ``..._Title_NNN`` entry.

Qt-free so it unit-tests with plain entry stand-ins (anything exposing
``key`` / ``original_value`` / ``category``). The Tag Builder's enclosing
style is per-category, user-configurable, live QSettings state, so it's
never read here directly (#352) -- callers resolve it themselves (see
``owned_items.enclosings_from_tag_configs``) and pass a plain ``enclosings``
tuple into :func:`build_blueprint_metadata`.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Optional, Sequence

from src.models.string_model import (
    CATEGORY_MISSIONS,
    _ARMOR_GEAR_WORDS,
    _FPS_WEAPON_WORDS,
    _SHIP_WEAPON_SIZE_RE,
)

# Extra armour-piece key tokens beyond string_model's set (which is tuned for
# the strings-table category, not blueprint classification). Armour blueprints
# are keyed by piece (backpack / undersuit / ...) with no "armor" token, so
# without these they fell into the "Other" type bucket (#195). "_core" (with
# the leading underscore) covers the torso-platform piece of newer
# manufacturer-prefixed FPS armor sets (e.g.
# item_Name_qrt_specialist_heavy_core_01_01_01 -> "Antium Core",
# item_Name_kap_combat_light_core_01_01_01 -> "Geist Armor Core") whose keys
# carry no "armor" token either — CIG's older sets do (cds_armor_heavy_core_*),
# so this was inconsistent rather than universally missing. Every armor key
# this targets carries the underscore form (..._core_01_...), so "_core"
# matches everything the bare word would while ruling out "score"-shaped
# collisions (bare "core" is a substring of "score") and any future CamelCase
# component name ("SomethingCore") whose prefix code isn't in the component
# map yet — same underscore-guard shape already used for "_legs"/"_arms".
# Ship components sharing the "core" word (LuxCore, CoolCore, ThermalCore)
# were never actually at risk either way: they carry a component-type-code
# prefix (POWR_/COOL_) resolved earlier by component_type_from_key, which
# always wins first.
#
# "gys_jacket" / "gys_pants" cover the Carnifex set's torso/leg pieces
# (item_Name_gys_jacket_01_01_01 -> "Carnifex Armor Core",
# item_Name_gys_pants_01_01_01 -> "Carnifex Armor Legs") — yet another
# manufacturer-specific naming scheme with no "armor" token. Scoped to the
# "gys_" prefix rather than bare "jacket"/"pants": those bare words match
# hundreds of unrelated civilian wardrobe items (987/ALB/CTL/DMC fashion
# lines) elsewhere in item_Name space, none of which are ever real blueprint
# rewards today — but there's no need to gamble on that staying true.
_ARMOR_EXTRA_WORDS = (
    "backpack", "undersuit", "flightsuit", "torso", "_legs", "_arms", "_core",
    "gys_jacket", "gys_pants",
)
from src.utils.i18n import tr
from src.utils.owned_items import (
    BULLET_NAME_ALIASES,
    NONE_STYLE_ENCLOSING,
    extract_bp_item_names,
    find_none_style_tag_word,
    has_bp_section,
    normalize_item_name,
    strip_via_stock_diff,
    written_text,
)
from src.utils.tag_builder import (
    DEFAULT_COMPONENT_CLASS_MAPPING, DEFAULT_COMPONENT_TYPE_MAPPING, TagConfig, read_tag,
)

logger = logging.getLogger(__name__)

# The Class facet should read as a full word ("Military") regardless of the
# Tag Builder style the tag was actually rendered in (Short "M" / Medium
# "MIL" / Long "Military" — user-configurable per #157's parse_component_tag
# limitation notwithstanding). Built from the same table the Tag Builder's
# default component class mapping uses, so it stays in sync automatically.
_CLASS_ABBREV_TO_FULL: dict[str, str] = {}
for _full, (_short, _med, _long) in DEFAULT_COMPONENT_CLASS_MAPPING.items():
    _CLASS_ABBREV_TO_FULL[_short.upper()] = _long
    _CLASS_ABBREV_TO_FULL[_med.upper()] = _long
    _CLASS_ABBREV_TO_FULL[_long.upper()] = _long
del _full, _short, _med, _long
# What a tag's type can read as, a word at a time: no class.
_TYPE_WORDS = frozenset(
    word for labels in DEFAULT_COMPONENT_TYPE_MAPPING.values()
    for label in labels for word in label.upper().split())


def expand_class_full_word(cls: Optional[str]) -> Optional[str]:
    """Map a class token (any Tag Builder length) to its full word.

    Falls through unchanged for anything not in the default component class
    table (e.g. a user's custom class_mapping label) — best-effort, not a
    hard requirement, matching parse_component_tag's own best-effort framing.
    """
    if not cls:
        return cls
    return _CLASS_ABBREV_TO_FULL.get(cls.upper(), cls)


def strip_size_prefix(size: Optional[str]) -> Optional[str]:
    """Drop the leading "S" from a size token ("S3" -> "3") for display.

    size_from_key / parse_component_tag keep the "S" prefix for their own
    contract (it round-trips into loc-key lookups elsewhere); this is purely
    the Size facet's own preference to show a bare number.
    """
    if not size:
        return size
    return size[1:] if size[:1].upper() == "S" else size

# Loc-key prefix for item names; ship-weapon detection slices it off to
# inspect the manufacturer token that follows.
_ITEM_NAME_PREFIX = "item_Name"

# Coarse type buckets for non-component blueprint items.
_TYPE_FPS_WEAPON = "FPS Weapon"
_TYPE_SHIP_WEAPON = "Ship Weapon"
_TYPE_ARMOR = "Armor"
_TYPE_AMMO = "Ammo"
_TYPE_OTHER = "Other"

# Ammo/magazine loc keys always end in "_mag" (optionally "_empty"/"_filled",
# e.g. the salvage canister pair item_Name..._salvage_mag_empty /
# ..._salvage_mag_filled) (#249). Anchored to the end of the key rather than a
# bare "_mag" substring match: several weapon keys carry "_rifle_"/"_pistol_"/
# etc tokens that would otherwise win the FPS Weapon bucket first (e.g.
# item_Namebehr_rifle_ballistic_01_mag -> "P4-AR Magazine"), and an end anchor
# also rules out unrelated items that merely contain "mag" mid-key (e.g.
# item_NameFlair_Poster_SM_Mag_Cover, a physical magazine poster, not ammo).
_AMMO_KEY_SUFFIXES = ("_mag", "_mag_empty", "_mag_filled")

# Friendly labels for the component type codes that appear right after
# ``item_Name`` / ``item_Name_`` in a component loc key. Codes not in this map
# (a few manufacturer-prefixed names like AEGS_Eclipse_BombRack) resolve to no
# type, so the Type facet stays a clean list of real component kinds.
_TYPE_LABELS = {
    "SHLD": "Shield",
    "POWR": "Power Plant",
    "COOL": "Cooler",
    "QDRV": "Quantum Drive",
    "QRDV": "Quantum Drive",   # CIG key typo seen in live data
    "JUMP": "Jump Drive",
    "RADR": "Radar",
    "MISL": "Missile",
    "GMISL": "Guided Missile",
    "BOMB": "Bomb",
}

# Blueprints that exist in-game but were never advertised via a mission's
# POTENTIAL BLUEPRINTS text (#267) -- CIG announced these purely on their own
# website/socials for a limited-time event, so there's no loc-string source to
# scan them out of. Keyed by the bare item name a "Received Blueprint: ..."
# log line or a bullet would carry (no component tag). Extend this tuple for
# any future item reported missing the same way.
_MANUAL_MISSION_LABEL = "Limited time event reward"
MANUAL_BLUEPRINT_ITEMS: tuple[tuple[str, str], ...] = (
    # XenoThreat "Purgatory Camo" armor sets
    ("Chiron Arms Purgatory Camo", _TYPE_ARMOR),
    ("Chiron Backpack Purgatory Camo", _TYPE_ARMOR),
    ("Chiron Core Purgatory Camo", _TYPE_ARMOR),
    ("Chiron Helmet Purgatory Camo", _TYPE_ARMOR),
    ("Chiron Legs Purgatory Camo", _TYPE_ARMOR),
    ("Testudo Arms Purgatory Camo", _TYPE_ARMOR),
    ("Testudo Backpack Purgatory Camo", _TYPE_ARMOR),
    ("Testudo Core Purgatory Camo", _TYPE_ARMOR),
    ("Testudo Helmet Purgatory Camo", _TYPE_ARMOR),
    ("Testudo Legs Purgatory Camo", _TYPE_ARMOR),
    ("Monde Arms Purgatory Camo", _TYPE_ARMOR),
    ("Monde Core Purgatory Camo", _TYPE_ARMOR),
    ("Monde Helmet Purgatory Camo", _TYPE_ARMOR),
    ("Monde Legs Purgatory Camo", _TYPE_ARMOR),
    ("Warden Backpack Purgatory Camo", _TYPE_ARMOR),
    # XenoThreat "Purgatory Camo" FPS weapons
    ('Demeco "Purgatory Camo" LMG', _TYPE_FPS_WEAPON),
    ('S71 "Purgatory Camo" Rifle', _TYPE_FPS_WEAPON),
    ('BR-2 "Purgatory Camo" Shotgun', _TYPE_FPS_WEAPON),
    # XenoThreat ship components
    ("QuadraCell", _TYPE_LABELS["POWR"]),
    ("QuadraCell MT", _TYPE_LABELS["POWR"]),
    ("FR-66", _TYPE_LABELS["SHLD"]),
    ("FR-76", _TYPE_LABELS["SHLD"]),
    ("NDB-26 Repeater", _TYPE_SHIP_WEAPON),
    ("NDB-28 Repeater", _TYPE_SHIP_WEAPON),
    ("NDB-30 Repeater", _TYPE_SHIP_WEAPON),
)

# Starter blueprints every player owns from their first fabricator (#416).
# The game grants them with no "Received Blueprint" notification and no
# mission offers them, so neither the log scan nor the POTENTIAL BLUEPRINTS
# catalogue could ever see them: they showed in neither list. Unlike
# MANUAL_BLUEPRINT_ITEMS, everyone owns these, so MainWindow also adds each to
# the Owned set once, on the first log scan after it is declared here
# (MainWindow._seed_default_owned_blueprints records them by loc key).
#
# Keyed by loc key rather than display name, so the name follows the loaded
# strings: the game's own current wording (the magazines are "P4-AR Magazine
# (40 cap)" and "S-38 Magazine (20 cap)", and CIG renames things) and the
# selected language. The English name is only the fallback for a key the
# loaded strings lack. The type comes from the key (blueprint_type_from_key),
# so it isn't declared here. Extend this tuple for any other starter item:
# players who already scanned get it on their next scan.
DEFAULT_OWNED_MISSION_LABEL = "Default blueprint (every player has it)"
DEFAULT_OWNED_BLUEPRINTS: tuple[tuple[str, str], ...] = (
    ("item_Namebehr_rifle_ballistic_01", "P4-AR Rifle"),
    ("item_Namebehr_rifle_ballistic_01_mag", "P4-AR Magazine (40 cap)"),
    ("item_Namebehr_pistol_ballistic_01", "S-38 Pistol"),
    ("item_Namebehr_pistol_ballistic_01_mag", "S-38 Magazine (20 cap)"),
    ("item_Name_cds_light_armor_01_arms", "Field Recon Suit Arms"),
    ("item_Name_cds_light_armor_01_core", "Field Recon Suit Core"),
    ("item_Name_cds_light_helmet_01", "Field Recon Suit Helmet"),
    ("item_Name_cds_light_armor_01_legs", "Field Recon Suit Legs"),
)


def has_mission_list(meta: dict) -> bool:
    """Whether some loaded mission lists its blueprints, so whether *meta*
    (``build_blueprint_metadata``) is the list a generation makes. The ones
    declared above are in it from the first load on, long before that."""
    declared = {_MANUAL_MISSION_LABEL, DEFAULT_OWNED_MISSION_LABEL}
    return any(not item.missions or item.missions - declared for item in meta.values())


def owned_progress(owned, listed) -> "tuple[int, int]":
    """How many of the *listed* blueprints (``build_blueprint_metadata``'s
    names) are in *owned*, and how many are listed. The one count behind
    "Owned 368 of 785" on the Blueprint Tracker's card and in the overlay:
    each had a sum of its own, and the card's counted what is in Owned and on
    no list too, so the two said different numbers (#766)."""
    listed = set(listed)
    return len(listed.intersection(owned)), len(listed)


def unlisted_owned(owned, listed, known) -> "tuple[set[str], set[str]]":
    """What is in *owned* and not among the *listed* blueprints, so
    ``owned_progress`` leaves it out, as ``(no_mission, unknown)``:

    * *no_mission*: real items (in *known*, ``known_item_names``) that no
      mission gives in the loaded strings. A patch takes some out of every
      mission's rewards, and the player keeps theirs.
    * *unknown*: names that no item has. Star Citizen logs a blueprint by the
      name it showed, so an old log can hold another language's or another
      text file's, or the name an item had before the game changed it, and
      neither #372's recovery nor #569's rename could tell which item it is.

    With nothing in *known* no name can be told from an unknown one, so none
    is called that.
    """
    extra = set(owned).difference(listed)
    unknown = extra.difference(known) if known else set()
    return extra - unknown, unknown


def mission_display_name(mission: str) -> str:
    """*mission* as the UI shows it. DEFAULT_OWNED_MISSION_LABEL stays English
    in the metadata (it is the filter's value) and shows in the selected
    language; every other mission name already comes from the loaded strings."""
    if mission == DEFAULT_OWNED_MISSION_LABEL:
        return tr("enhancements.blueprints_default_owned_mission")
    return mission


# Lower-cased loc key -> the key as declared above, so a lookup survives CIG
# changing a key's capitalisation.
_DEFAULT_OWNED_KEYS = {key.lower(): key for key, _ in DEFAULT_OWNED_BLUEPRINTS}


def _resolve_default_owned(loaded, enclosings, default_values) -> "list[tuple[str, str]]":
    """``(loc key, display name)`` for every DEFAULT_OWNED_BLUEPRINTS item.

    *loaded* maps a declared key to the ``(entry key, value)`` the loaded
    strings carry for it. The name is normalized exactly the way
    build_blueprint_metadata's Pass 1 normalizes item names (the stock value
    strips any Tag Builder tag), so it is the same identity the Owned set and
    the Blueprint Tracker use. A key with no loaded value falls back to its
    English name. Two keys that come out as one name keep the first.
    """
    out: "list[tuple[str, str]]" = []
    seen: "set[str]" = set()
    for key, english in DEFAULT_OWNED_BLUEPRINTS:
        nm = ""
        if key in loaded:
            entry_key, value = loaded[key]
            nm = normalize_item_name(value, enclosings, default_values.get(entry_key) or None)
        if not nm:
            nm = normalize_item_name(english, enclosings)
        if nm and nm not in seen:
            seen.add(nm)
            out.append((key, nm))
    return out


def default_owned_blueprints(
    entries,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    default_values: "dict[str, str] | None" = None,
) -> "list[tuple[str, str]]":
    """``(loc key, display name)`` for every starter blueprint (#416), named
    from *entries* (see DEFAULT_OWNED_BLUEPRINTS). ``enclosings`` and
    ``default_values`` are the same values build_blueprint_metadata takes,
    and must match them, or a name here could differ from the Blueprint
    Tracker's key for the same item.
    """
    enclosings = tuple(enclosings) if enclosings is not None else _DEFAULT_ENCLOSINGS
    default_values = default_values or {}
    loaded: dict = {}
    for e in entries:
        key = getattr(e, "key", "") or ""
        ours = _DEFAULT_OWNED_KEYS.get(key.lower())
        if ours is not None and ours not in loaded:
            loaded[ours] = (key, getattr(e, "original_value", "") or "")
    return _resolve_default_owned(loaded, enclosings, default_values)


def _key_slug(key: str) -> str:
    """Title-case each underscore-separated segment of a loc key (after
    dropping a trailing "_Name" segment, if present) and join with spaces
    -- e.g. ``Nozzle_FuelGiver_GRIN_NozzleVeryFast_Name`` -> ``Nozzle
    Fuelgiver Grin Nozzleveryfast``.

    Reproduces a real CIG bug: some mission POTENTIAL BLUEPRINTS bullets
    list this exact de-slugified KEY instead of the item's actual
    localized name (confirmed via a live mission body reporting "Nozzle
    Fuelgiver Grin Nozzleveryfast" as a blueprint reward -- the real item
    is "Lindstrom", key ``Nozzle_FuelGiver_GRIN_NozzleVeryFast_Name``).
    Deterministic and reversible, so rather than hardcoding aliases per
    affected item, every bullet name that doesn't match a real item
    directly is checked against this transform of every known Name key.
    """
    segments = key.split("_")
    if segments and segments[-1].lower() == "name":
        segments = segments[:-1]
    return " ".join(seg.capitalize() for seg in segments)


# Bullet-name aliases now live in owned_items.BULLET_NAME_ALIASES so the
# owned-tag matching folds through the same table (#346); this module
# keeps using it for the resolution chain in build_blueprint_metadata.
_BULLET_NAME_ALIASES = BULLET_NAME_ALIASES
# And the other way round: an item's name -> the shorter ones.
_SHORTER_NAMES: "dict[str, list[str]]" = {}
for _short, _name in BULLET_NAME_ALIASES.items():
    _SHORTER_NAMES.setdefault(_name, []).append(_short)

# Prefixes CIG strips off a blueprint XML's filename before the descriptive
# part. Shared with generate_enhancements_ini.py's _name_from_blueprint_filename
# (imported from here, same deferred-import pattern as tag_builder/win_paths)
# so the two don't hand-maintain separate copies of the same transform.
RAW_BLUEPRINT_FILENAME_PREFIXES = ("bp_craft_", "bp_rewards_", "bp_")


def strip_raw_blueprint_filename_prefix(stem: str) -> "tuple[str, bool]":
    """Strip a known bp_* filename prefix (case-insensitively) from *stem*.

    Returns ``(remainder, True)`` if a prefix matched, or ``(stem, False)``
    unchanged if it didn't -- deliberately leaves "no prefix matched" for the
    caller to interpret, since the two current callers disagree on what that
    means: :func:`_raw_blueprint_filename_slug` below takes it as "this bullet
    isn't shaped like a raw blueprint filename at all," while
    generate_enhancements_ini.py's ``_name_from_blueprint_filename`` still
    transforms the untouched stem (its caller already knows it's a genuine
    blueprint XML path, so there's no "is this one at all" question to ask).
    """
    lowered = stem.lower()
    for prefix in RAW_BLUEPRINT_FILENAME_PREFIXES:
        if lowered.startswith(prefix):
            return stem[len(prefix):], True
    return stem, False


def _raw_blueprint_filename_slug(raw_nm: str) -> "str | None":
    """Recover a real display name from a raw blueprint-XML-filename-shaped
    bullet, or None if *raw_nm* doesn't look like one.

    Some mission text ships the raw blueprint filename stem verbatim instead
    of a resolved display name -- confirmed via a live "URGENT REFUEL
    REQUEST" mission body listing "bp_craft_nozzle_fuelgiver_grin_
    nozzleverysecure" for what should be "Harkin". This is a different root
    cause than _key_slug's garbled-KEY bug above: the bullet here is the
    blueprint's own filename, not a de-slugified loc key, so it needs its
    own prefix-strip + title-case transform before _BULLET_NAME_ALIASES can
    recognize it -- once transformed it lands on the exact same alias-table
    entries the key-slug bug already uses (both bugs happen to produce the
    same title-cased string for the fuel-nozzle family), so no new aliases
    are needed, just the extra normalization step to reach them.
    """
    stem, matched = strip_raw_blueprint_filename_prefix(raw_nm)
    if not matched:
        return None
    return stem.replace("_", " ").replace("-", " ").title()


# Extra Name-key conventions for #266's bare-type components, which don't
# follow the item_Name<code> / vehicle_Name prefix every other component
# uses. Fuel nozzles ship under two different manufacturer-specific
# prefixes (MISC's item_fuelnozzle_* vs Greycat/Shubin's
# Nozzle_FuelGiver_*); mining lasers share one prefix across all
# manufacturers but carry no "_Name" marker at all -- the bare key IS the
# name entry. Without these, Pass 1 never recognised these keys as Name
# entries at all, so the _key_slug fallback and the explicit aliases above
# had nothing to resolve against, and the Blueprint Tracker's tagged_name
# fell back to the untagged bare name even though the String Editor showed
# the real tag correctly.
# Extend this alongside _BARE_TYPE_NAMES in generate_enhancements_ini.py
# whenever a new bare-type category ships (fuel tank, mining module, ...).
_EXTRA_NAME_KEY_PREFIXES = (
    "item_fuelnozzle_",
    "nozzle_fuelgiver_",
    "item_mining_mininglaser_",
)

# An item's short label (#570): the name the game shows in tight spaces, under
# the item's key plus "_short" (now and then "_short_0"), some with CIG's ",P"
# parallel-form suffix, such as an armour set's name on its own
# (item_Name_srvl_armor_heavy_armor_02_short = "Dust Devil"). No one owns a
# short label, so it is not in known_item_names. Matched at the end of the key
# only, because "short" also sits inside real items' keys
# (item_Namecrlf_medgun_01_short_grey01, item_NameRSI_DefaultRadar_ShortRange).
_SHORT_LABEL_KEY_RE = re.compile(r"_short(?:_\d+)?(?:,p)?$", re.IGNORECASE)

# Default (open, close) pair(s) to parse when a caller doesn't pass its own —
# today's original hardcoded Square-only behavior, preserved exactly so every
# existing caller that doesn't know about #352 is unaffected.
_DEFAULT_ENCLOSINGS: tuple[tuple[str, str], ...] = (("[", "]"),)
_SIZE_TOKEN_RE = re.compile(r"^S?(\d+)$", re.IGNORECASE)
# Size straight from the loc key (stable regardless of tag config):
# item_NamePOWR_ACOM_S01_StarHeart -> S1.
_KEY_SIZE_RE = re.compile(r"_S0*(\d+)(?:_|$)", re.IGNORECASE)

# A component name entry key: item_Name<code>... or item_Name_<code>...
_NAME_CODE_RE = re.compile(r"^item_name_?([a-z]+)", re.IGNORECASE)

# Mission title / desc key pairing: <base>_Title[_NNN] <-> <base>_Desc[_NNN].
_TITLE_KEY_RE = re.compile(r"^(?P<base>.*)_Title(?:_(?P<num>\d+))?$", re.IGNORECASE)
_DESC_KEY_RE = re.compile(r"^(?P<base>.*)_Desc(?:_(?P<num>\d+))?$", re.IGNORECASE)

# Trailing reward tags on a title, e.g. "<EM4>[BP]</EM4> <EM4>[150 REP]</EM4>".
_TITLE_TAG_RE = re.compile(r"(?:\s*<EM\d>\[[^\]]*\]</EM\d>)+\s*$")
# The game's own code in a title, which it fills in when it offers the mission:
# "Defend ~mission(Location) From Mercs". A haul's route at the end of a title
# is nothing but code ("- ~mission(Location|Address) > ~mission(Destination|
# Address)"), and a few titles are one code alone, whose text each contractor
# brings ("~mission(Contractor|BlackBoxRecoverTitleEasy)").
_MISSION_CODE = r"~mission\([^)]*\)"
_MISSION_CODE_RE = re.compile(_MISSION_CODE)
_MISSION_ROUTE_RE = re.compile(
    rf"\s*[-\u2013|]\s*(?:to\s+)?{_MISSION_CODE}(?:\s*[,>]\s*{_MISSION_CODE})*\s*$")
_CONTRACTOR_TITLE_RE = re.compile(r"~mission\(Contractor\|(\w*Title\w*)\)")

# The generator's record of which descriptions belong to each blueprint
# mission: title key -> the keys of every description written under it.
# Written next to mission_rewards_enhancements.ini, read by the [BP Complete]
# title tag.
#
# Why a file. [Owned] needs none: the item name and its tag are in the same
# description string. [BP Complete] goes on the title, a different key that
# names no blueprints, so the app must know which descriptions belong to the
# title. Only DataForge's contract data says that. The key pairing above
# guesses from names and misses 66 of LIVE's 342 blueprint descriptions
# (Covalex_HaulCargo_AToB_title has five, none named like it).
#
# Why the generator writes it, and the app never does. Which descriptions a
# mission has changes only with the game data, so a normal generation records
# it once. Whether a mission is complete changes with the Owned set (a click,
# a log scan, the overlay), so the app works that out from the loaded strings
# on every load and Owned change. Nothing on that path may start a generation
# or read DataForge to fill in a missing or old record: a generation takes
# minutes, and the record is right again after the user's next one.
#
# It holds description keys, not item names. The names come from the loaded
# text, so an old record can leave a tag off but never put a wrong one on.
MISSION_BLUEPRINT_DESCS_FILE = "mission_blueprint_descs.json"


@dataclass(frozen=True)
class BlueprintItem:
    """One ownable blueprint item with the metadata the shuttle filters on."""
    name: str
    missions: frozenset = frozenset()
    type: Optional[str] = None
    cls: Optional[str] = None
    size: Optional[str] = None
    grade: Optional[str] = None
    # The item's own item_Name value, tag and all (e.g. "Norfield [MIL-S1-A]"
    # or "10-Series Greatsword Cannon [Physical-S2]") — whatever the Tag
    # Builder actually rendered, leading or trailing per the category's
    # placement setting. Falls back to the bare `name` when the item never
    # resolved to a loc key (landed in "Other"). `name` stays the stable,
    # tag-free identity used for matching/filtering/Owned-tracking; this is
    # purely for the optional "show tags" display toggle.
    tagged_name: str = ""


# The component facets the Blueprint Tracker tab and the overlay's Blueprints
# list filter on, in their dropdowns' order (#653).
FACET_ATTRS = ("type", "cls", "size", "grade")
# Each facet's label in the UI strings, and the mission filter's.
FACET_LABEL_KEYS = {
    "type": "enhancements.blueprints_facet_type",
    "cls": "enhancements.blueprints_facet_class",
    "size": "enhancements.blueprints_facet_size",
    "grade": "enhancements.blueprints_facet_grade",
}
MISSION_LABEL_KEY = "enhancements.blueprints_mission_label"


def facet_sort_key(attr: str, value: str):
    """Sort facet values naturally, keeping "Other" pinned last.

    The size facet holds bare numbers ("0", "1", ..., "10") and needs a
    numeric sort -- a plain string sort would put "10" before "2". "Other"
    only ever appears as a Type value, so the other facets are unaffected.
    """
    if attr == "size":
        try:
            return (False, int(value))
        except (TypeError, ValueError):
            return (False, value)
    return (value == "Other", value)


def filter_choices(meta: dict) -> "tuple[list[str], dict[str, list[str]]]":
    """The values the filter dropdowns offer for *meta* (``{name:
    BlueprintItem}``): every mission name, and each facet's values, sorted."""
    missions = sorted({m for item in meta.values() for m in item.missions or ()},
                      key=str.lower)
    facets = {
        attr: sorted({v for item in meta.values() if (v := getattr(item, attr)) is not None},
                     key=lambda v, a=attr: facet_sort_key(a, v))
        for attr in FACET_ATTRS
    }
    return missions, facets


def passes_filters(item: "Optional[BlueprintItem]", mission: Optional[str],
                   facets: dict) -> bool:
    """True if *item* passes the *mission* filter and the *facets* picks
    (``{attr: value}``); None means Any. An item with no value for a facet
    (or no metadata at all) is hidden only once that facet is set."""
    if mission is not None and (item is None or mission not in item.missions):
        return False
    for attr, value in facets.items():
        if value is not None and (item is None or getattr(item, attr) != value):
            return False
    return True


@lru_cache(maxsize=16)
def _build_tag_patterns(enclosings: tuple[tuple[str, str], ...]):
    """Compiled (leading_re, trailing_re) for the given (open, close) pairs,
    each with one capture group per alternative (the delimiter chars differ
    per alternative, so a single shared group isn't possible). Returns
    (None, None) when no pair has both a non-empty open and close.
    ``enclosings`` must be a tuple of 2-tuples (hashable, for this cache).
    """
    alts = "|".join(
        re.escape(o) + r"([^" + re.escape(c) + r"]+)" + re.escape(c)
        for o, c in enclosings if o and c
    )
    if not alts:
        return None, None
    return (
        re.compile(r"^\s*(?:" + alts + r")"),
        re.compile(r"(?:" + alts + r")\s*$"),
    )


def parse_component_tag(
    value: str,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    stock: "str | None" = None,
    config: "TagConfig | None" = None,
):
    """Best-effort ``(class, size, grade)`` from a component tag.

    ``config``, the Tag Builder's components tag when given, reads a tag as it
    was written (``tag_builder.read_tag``), whatever its order, lengths and
    separator. The rest of this is for a tag it did not write: one that was
    generated with another style.

    Robust to the Tag Builder's configurable separator / element order / which
    elements are shown, so it handles the default ``[MIL-S3-B]`` and a
    reconfigured ``[CMP.S1.B.PW]`` alike. Also robust to the category's
    placement setting: the tag is matched leading (``[MIL-S3-B] Norfield``,
    prepend) or trailing (``Norfield [MIL-S3-B]``, append) — a category
    configured to append lost Class/Grade extraction entirely until this
    matched normalize_item_name's leading/trailing symmetry. The tokens
    inside the tag are split on any non-alphanumeric separator and
    classified: an ``S?<digits>`` token is the size, a lone A-F letter is the
    grade, and the first multi-letter token that is no type's (``PW``) is the
    class. Missing pieces are ``None``.

    ``stock``, when given, is the item's known pre-Tag-Builder value for the
    same loc key (#352) -- see ``owned_items.normalize_item_name``'s
    docstring for the full rationale. Takes priority over bracket matching:
    diffing against a known value via ``owned_items.strip_via_stock_diff`` is
    authoritative for every enclosing style, not a guess.

    ``enclosings`` is the set of (open, close) delimiter pairs to try, e.g.
    ``(("[", "]"), ("(", ")"))``. Defaults to Square only (``[ ]``) when
    omitted, matching this function's original hardcoded behavior exactly.
    This module stays Qt-free/settings-free (see the module docstring): a
    caller that needs the real, currently-configured enclosing resolves it
    via ``owned_items.enclosings_from_tag_configs`` and passes it down.

    Limitation without ``config``: a single-letter (Short-style) class code can't
    be told apart from a grade letter, so class may be missed under a Short class
    style — size still comes from the loc key and grade still resolves.

    Limitation: the class token itself is unvalidated against any known class
    list, so a stock component name that happens to end in a bracket that
    isn't actually a tag (e.g. a name literally ending in "[Prototype]")
    would parse a bogus class facet now that trailing brackets are matched
    too, not just leading ones. The call-site gate (only components actually
    routed through the Tag Builder reach this function) makes it unlikely in
    practice; the leading-only version of this regex had the same weakness.

    A "None (space only)" enclosing tag has no delimiter char to match by, so
    when ``stock`` isn't available (or doesn't match), it falls back to
    ``owned_items.find_none_style_tag_word``'s conservative heuristic -- see
    that function's docstring for the matching rule and its known
    limitations.
    """
    inner = None
    if stock:
        diff = strip_via_stock_diff(value or "", stock)
        # "" is a confirmed match (value == stock, i.e. definitely not
        # tagged) -- must NOT fall through to bracket/heuristic guessing
        # below, which could fabricate a false facet from a stock name that
        # coincidentally looks tag-shaped. Only None (no match at all) falls
        # through.
        if diff is not None:
            inner = diff
    resolved = tuple(enclosings) if enclosings is not None else _DEFAULT_ENCLOSINGS
    if inner is None:
        leading_re, trailing_re = _build_tag_patterns(resolved)
        if leading_re is not None:
            m = leading_re.match(value or "") or trailing_re.search(value or "")
            if m:
                # One capture group per enclosing alternative (they use
                # different delimiter chars) — whichever one matched is the
                # only non-None group.
                inner = next((g for g in m.groups() if g is not None), None)
    # Gated exactly as normalize_item_name gates its own use of this
    # heuristic. Ungated it fabricates facets from ordinary names that merely
    # look tag-shaped: "250-E Laser Pointer" reads as size S250 grade E,
    # "C-788 Cannon" as S788/C. A populated `stock` short-circuits it, so
    # English installs are largely covered by accident, but `default_values`
    # is English by design -- on a non-English install the diff never matches
    # and every translated name reaches this. Facets only, so it cannot
    # produce a false [Owned], but it silently poisons the Class/Size/Grade
    # filters. Same defect the sibling had; it just did not reach here.
    if inner is None and NONE_STYLE_ENCLOSING in resolved:
        found = find_none_style_tag_word(value or "")
        if found is not None:
            inner = found[0]
    if inner is None:
        return (None, None, None)
    # The stock value's diff still has the brackets.
    made_of = read_tag(config, inner.strip("[](){}<>")) if config else None
    if made_of:
        size = made_of.get("size")
        return (made_of.get("class"), size and f"S{size}", made_of.get("grade"))
    cls = size = grade = None
    for tok in re.split(r"[^A-Za-z0-9]+", inner):
        if not tok:
            continue
        sm = _SIZE_TOKEN_RE.match(tok)
        if sm and size is None:
            size = "S" + str(int(sm.group(1)))  # strip zero-padding (S02 -> S2)
        elif len(tok) == 1 and tok.upper() in "ABCDEF" and grade is None:
            grade = tok.upper()
        elif len(tok) >= 2 and cls is None and not sm and tok.upper() not in _TYPE_WORDS:
            cls = tok.upper()
    return (cls, size, grade)


def size_from_key(key: str):
    """Component size straight from the loc key (``..._S01_...`` -> ``S1``), or
    None. More reliable than the tag, which the user can reformat."""
    m = _KEY_SIZE_RE.search(key or "")
    return "S" + str(int(m.group(1))) if m else None


def component_type_from_key(key: str):
    """Friendly component type for a component name key, or ``None``."""
    m = _NAME_CODE_RE.match(key or "")
    if not m:
        return None
    return _TYPE_LABELS.get(m.group(1).upper())


def blueprint_type_from_key(key: str):
    """Coarse type bucket for a blueprint item from its matched name key.

    A recognized ship-component code wins (Shield / Quantum Drive / ...), then
    FPS weapon and armor by key tokens. Returns ``None`` for anything else, so
    the caller can fold it into the "Other" bucket. ``None`` key (the bullet
    name matched no loaded name entry) is also ``None`` -> "Other".
    """
    if not key:
        return None
    t = component_type_from_key(key)
    if t:
        return t
    kl = key.lower()
    if kl.endswith(_AMMO_KEY_SUFFIXES):
        return _TYPE_AMMO
    if any(w in kl for w in _FPS_WEAPON_WORDS):
        return _TYPE_FPS_WEAPON
    if any(w in kl for w in _ARMOR_GEAR_WORDS) or any(w in kl for w in _ARMOR_EXTRA_WORDS):
        return _TYPE_ARMOR
    # Ship-mounted mining lasers share CIG's generic "Mining_Head" entity-model
    # key shape across every real variant (item_NameMining_Head_S00_Arbor_SCItem,
    # ..._Helix_SCItem, ..._Hofstede_SCItem, ..._Klein_SCItem): "Mining" starts
    # with an uppercase letter like a manufacturer code, and "_S00" is the
    # head's own size-0 designator -- both signals the ship-weapon heuristic
    # below looks for, so every one of them satisfies it by coincidence and
    # misclassifies as "Ship Weapon". None of these are combat ship weapons;
    # carve the family out before that check so they land in "Other", same as
    # any mining laser CIG ships under a different key shape.
    if "mining_head" in kl:
        return None
    # Ship weapons (#212): an uppercase-manufacturer ship item (item_Name<UPPER>…)
    # carrying a weapon size designator (_S2 / _XL / _L-2) but no recognized
    # subsystem code — the same signal string_model uses to route ship weapons
    # into "Ship Items". Without this they fell into the "Other" bucket and had
    # no entry in the Blueprints tracker's Type filter.
    if kl.startswith(_ITEM_NAME_PREFIX.lower()):
        after = key[len(_ITEM_NAME_PREFIX):]
        if after[:1].isupper() and _SHIP_WEAPON_SIZE_RE.search(key):
            return _TYPE_SHIP_WEAPON
    return None


def clean_mission_title(value: str) -> str:
    """Recover the human mission name from a title entry value.

    Takes the first line and strips trailing ``[BP]`` / ``[REP]`` reward tags,
    then the game's own code (``_MISSION_CODE``): a route at the end goes, a
    code elsewhere reads "…", and a title that is one contractor's code alone
    is named by the words in it ("Black Box Recover Easy"), the only name the
    files have for it.
    """
    if not value:
        return ""
    head = _TITLE_TAG_RE.sub("", value.split("\\n", 1)[0]).strip()
    whole = _CONTRACTOR_TITLE_RE.fullmatch(head)
    if whole:
        words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", whole.group(1).replace("Title", " "))
        return " ".join(words.split())
    return _MISSION_CODE_RE.sub("\u2026", _MISSION_ROUTE_RE.sub("", head)).strip()


def _title_pair_key(base: str, num) -> tuple:
    return (base.lower(), num or "")


def known_item_names(
    entries,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    default_values: "dict[str, str] | None" = None,
) -> "set[str]":
    """Every real item/vehicle display name found in *entries*, normalized.

    Deliberately broader than ``set(build_blueprint_metadata(entries))``:
    that dict is scoped to names currently offered as a reward by some loaded
    mission's POTENTIAL BLUEPRINTS list (plus the fixed ``MANUAL_BLUEPRINT_
    ITEMS`` and ``DEFAULT_OWNED_BLUEPRINTS``), which excludes any real item
    CIG has rotated out of every mission's reward pool this patch -- an
    expected, recurring state for a long-owned item, not an edge case.
    Recovery (#372) must anchor against this wider set instead:
    ``resolve_against_catalogue`` cannot tell "a foreign tool's decoration
    on a known item" apart from "a different, real,
    currently-unlisted item that happens to share a shorter real item's
    name as a suffix" unless the catalogue it searches actually contains
    every real name, not just the ones currently eligible for the tracker.
    Using the narrower dict here reintroduced #372's own symptom under a new
    trigger: an owned item absent from this patch's mission rewards would
    read as "unmatched", and could then be silently folded into an unrelated,
    shorter, currently-listed item's name and dropped as a "duplicate" --
    permanently losing a real ownership record with nothing to show for it.

    ``enclosings`` and ``default_values`` are the same values
    ``build_blueprint_metadata`` normalizes with (#352), and must be passed
    for the same reason: without them the catalogue would key under
    Square-only rules while the rest of the app keys under the user's
    configured style, so on a non-Square install real items would read as
    unmatched -- precisely what recovery must not mistake for a
    foreign-editor name.

    Items' short labels are left out (#570, ``_SHORT_LABEL_KEY_RE``). They
    name no item anyone owns, and with them in, the repair turned an old
    logged name that ends in a set's name into that label: older Spanish logs
    say "Piernas de la armadura Dust Devil" where today's file says
    "Dust Devil (Piernas)", and the repair saved it as "Dust Devil", which
    matches no blueprint. A text that is also some item's own name stays in.
    """
    return item_name_sets(entries, enclosings, default_values)[0]


def short_label_names(
    entries,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    default_values: "dict[str, str] | None" = None,
) -> "set[str]":
    """Every item short label in *entries* that is not also an item's own
    name, normalized as ``known_item_names`` normalizes its names (#570).

    These are what the #372 repair could save in the owned set before #570
    left the labels out of its catalogue. ``MainWindow._repair_foreign_owned_
    names`` drops them on load (``owned_items.drop_short_labels``). A label
    that is also some item's own name is left out here, so an owned item of
    that name is never dropped.
    """
    return item_name_sets(entries, enclosings, default_values)[1]


def _item_names(pairs, enclosings, default_values):
    """``(key, is_short_label, name)`` for every item or vehicle name in
    *pairs* (loc key, value), normalized as the Owned set and the Blueprint
    Tracker normalize them, with each key's ``default_values`` value as its
    stock value. A name that normalizes to nothing is left out.

    A second key of an item can have a stock value that tells no tag: the game
    has "6SA" and "6SA 'Arbiter'", and both are written as the second. Such a
    one comes last, read as the item that is written the same: with no brackets
    set, "Shield/Civilian/Size 1/Grade B 6SA 'Arbiter'" was an item of its own."""
    untold = []
    written: "dict[str, str]" = {}
    for key, val in pairs:
        kl = key.lower()
        if (kl.startswith("item_name") or kl.startswith("vehicle_name")
                or kl.startswith(_EXTRA_NAME_KEY_PREFIXES)):
            stock = default_values.get(key)
            if not stock or strip_via_stock_diff(written_text(val), stock) is None:
                untold.append((key, val))
                continue
            nm = normalize_item_name(val, enclosings, stock)
            if nm:
                written[written_text(val)] = nm
                yield key, bool(_SHORT_LABEL_KEY_RE.search(key)), nm
    for key, val in untold:
        nm = normalize_item_name(val, enclosings, written=written)
        if nm:
            yield key, bool(_SHORT_LABEL_KEY_RE.search(key)), nm


def item_names_written(
    strings: "dict[str, str]",
    default_values: "dict[str, str]",
    enclosings: "Sequence[tuple[str, str]] | None" = None,
) -> "dict[str, str]":
    """How each item's name is written in *strings* (loc key to text), tag
    included, and the bare name, each with the name, as
    ``build_blueprint_metadata`` gives a load's (``written_names``): for Apply,
    whose strings can be newer than the last load's. An item a mission calls by
    a shorter name (BULLET_NAME_ALIASES) is in it as the mission writes it too:
    "S0 Helix" is "Mining Laser-S0 Helix" there."""
    texts: "dict[str, str]" = {}
    names: "dict[str, str]" = {}
    for key, _label, nm in _item_names(strings.items(), enclosings, default_values):
        text = written_text(strings[key])
        texts[text] = max(texts.get(text, ""), nm, key=len)
        names[nm] = nm
        for short in _SHORTER_NAMES.get(nm, ()):
            texts[text.replace(nm, short)] = nm
    return {**texts, **names}


def item_name_sets(
    entries,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    default_values: "dict[str, str] | None" = None,
) -> "tuple[set[str], set[str], dict[str, str]]":
    """``(known_item_names, short_label_names, names_by_key)`` from one pass
    over *entries*, for the caller that needs them all
    (``MainWindow._rebuild_blueprint_metadata`` on every load), since each
    walks every entry and normalizes every name.

    ``names_by_key`` maps each item's loc key, lower-cased, to its name in
    the loaded strings, short labels left out (#569): what
    ``owned_items.rename_across_languages`` renames an owned name to when
    the Blueprint Tracker does not list its item (#638)."""
    real: "set[str]" = set()
    labels: "set[str]" = set()
    by_key: "dict[str, str]" = {}
    pairs = (
        (getattr(e, "key", "") or "", getattr(e, "original_value", "") or "")
        for e in entries
    )
    for key, label, nm in _item_names(pairs, enclosings, default_values or {}):
        if label:
            labels.add(nm)
        else:
            real.add(nm)
            by_key[key.lower()] = nm
    return real, labels - real, by_key


# Items whose English name the game has changed, by the name they had: the loc
# key stayed. A log keeps the name a blueprint had when it was received, so the
# old one stayed in Owned, on no list, while the item under its new name showed
# as not owned. Add one here when a patch renames an item missions give.
RENAMED_ITEMS: "dict[str, str]" = {
    "BlackFire Racing Flight Suit": "item_Name_mrai_flightsuit_01_07_12",
    "BlackFire Racing Helmet": "item_Name_mrai_flightsuit_helmet_01_07_12",
    "BlueFlame Racing Flight Suit": "item_Name_mrai_flightsuit_01_07_18",
    "BlueFlame Racing Helmet": "item_Name_mrai_flightsuit_helmet_01_07_18",
    "WhiteHot Racing Flight Suit": "item_Name_mrai_flightsuit_01_07_02",
    "WhiteHot Racing Helmet": "item_Name_mrai_flightsuit_helmet_01_07_02",
}


def former_item_keys() -> "dict[str, tuple[str, ...]]":
    """``RENAMED_ITEMS`` as ``item_keys_by_name`` gives a language's names, so
    ``owned_items.rename_across_languages`` traces an old name as it traces
    another language's."""
    return {name: (key.lower(),) for name, key in RENAMED_ITEMS.items()}


_OWN_BRACKETS_RE = re.compile(r"(?P<cut>.+?) ?\([^()]*\)")


def misread_item_keys(names_by_key: "dict[str, str]", listed) -> "dict[str, tuple[str, ...]]":
    """The *listed* blueprints with brackets at the end of their name, by the
    name without them, as ``item_keys_by_name`` gives a language's: with Round
    set in the Tag Builder, "A03 Sniper Rifle Magazine (15 cap)" was read and
    saved in Owned without its "(15 cap)". A name several items leave that way
    is left as it is by ``owned_items.rename_across_languages``."""
    keys: "dict[str, set[str]]" = {}
    for key, nm in names_by_key.items():
        own = _OWN_BRACKETS_RE.fullmatch(nm) if nm in listed else None
        if own:
            keys.setdefault(own["cut"], set()).add(key)
    return {nm: tuple(sorted(ks)) for nm, ks in keys.items()}


def custom_item_keys(
    entries,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
) -> "dict[str, tuple[str, ...]]":
    """The names the player gave items in the String Editor, as
    ``item_keys_by_name`` gives a language's: the game logs a blueprint by the
    name it shows, the player's own once that is applied."""
    keys: "dict[str, set[str]]" = {}
    pairs = ((e.key, e.custom_value) for e in entries if e.custom_value)
    for key, label, nm in _item_names(pairs, enclosings, {}):
        if not label:
            keys.setdefault(nm, set()).add(key.lower())
    return {nm: tuple(sorted(ks)) for nm, ks in keys.items()}


def item_keys_by_name(values: "dict[str, str]") -> "dict[str, tuple[str, ...]]":
    """Every item or vehicle name in a parsed base.ini (*values*, loc key to
    value) mapped to its loc keys, lower-cased and sorted, short labels left
    out (#569).

    Built from another language's cached base.ini, so an owned name saved
    while that language was loaded can be traced to its item. Each value is
    its own stock value, which normalizes it the way a load of that language
    normalized it (``default_values`` is the loaded language's base.ini).
    The keys are tuples, not sets: a window keeps one table per cached file
    for the session, and a tuple takes about 40% less memory.
    """
    keys: "dict[str, set[str]]" = {}
    for key, label, nm in _item_names(values.items(), None, values):
        if not label:
            keys.setdefault(nm, set()).add(key.lower())
    return {nm: tuple(sorted(ks)) for nm, ks in keys.items()}


def _same_file(a, b) -> bool:
    """True when *a* and *b* name one file, however each is spelled (case,
    separators, the long-path prefix, a junction on the way). False when
    either cannot be read, a URL among them."""
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def other_language_files(files, loaded, active_channel) -> list:
    """One cached base.ini for each language but the loaded one (#569):
    the active channel's copy when it has one, otherwise the first in
    *files*' order.

    *files* is ``AppSettings.get_cached_base_ini_paths``' ``(channel,
    language, path)`` list and *loaded* the file the ``global`` source
    loads. Every copy of the loaded file's language is left out, since its
    names are the loaded names, and one copy of each other language is
    enough to trace a name to its loc key, so a window keeps one table per
    language rather than one per channel and language. A name only one
    channel's build of a language uses (an item renamed between builds) is
    not traced through another channel's copy. When *loaded* is none of
    *files* (a URL or a file of the user's own), every language counts.
    """
    loaded_language = None
    if loaded:
        loaded_language = next(
            (language for _channel, language, path in files if _same_file(path, loaded)), None,
        )
    chosen: dict = {}
    for channel, language, path in files:
        if language == loaded_language:
            continue
        if language not in chosen or channel == active_channel:
            chosen[language] = path
    return list(chosen.values())


def read_item_keys_by_name(paths, cached=None) -> dict:
    """``{path: ((size, mtime_ns), item_keys_by_name(its values))}`` for
    each base.ini in *paths* (#569, ``other_language_files``' choice).

    *cached* is an earlier call's result: a file whose size and modified
    time are unchanged is not read again, so a window reads each file once
    a session. A file that cannot be read (its stat fails, or it holds
    something and no line could be read from it) gets ``(None, {})``: no
    names and no stamp, so the next call reads it again, and the window can
    tell its tables are not complete (``MainWindow._language_tables_complete``),
    which holds back the #570 label drop. An empty file counts as read, with
    no names: there is nothing in it to wait for, and one a cut-off download
    left would otherwise hold the drop back for as long as it is there.
    Reads files, so ``MainWindow`` never runs it on the GUI thread
    (``workers.read_language_name_tables``).
    """
    from src.parser.ini_parser import parse_ini_file

    cached = cached or {}
    tables: dict = {}
    for path in paths:
        key = str(path)
        try:
            st = os.stat(path)
        except OSError as e:
            logger.warning(f"Owned names: could not read {path}: {e} (#569)")
            tables[key] = (None, {})
            continue
        stamp = (st.st_size, st.st_mtime_ns)
        hit = cached.get(key)
        if hit is not None and hit[0] == stamp:
            tables[key] = hit
            continue
        values = parse_ini_file(path)
        if not values and st.st_size:
            logger.warning(f"Owned names: nothing could be read from {path} (#569)")
            tables[key] = (None, {})
            continue
        tables[key] = (stamp, item_keys_by_name(values))
        logger.info(f"Owned names: read {len(tables[key][1])} item names from {path} (#569)")
    return tables


def write_mission_blueprint_descs(path, titles: "dict[str, list[str]]") -> None:
    """Write the generator's ``{title key: [desc keys]}`` record
    (:data:`MISSION_BLUEPRINT_DESCS_FILE`). Replaced in one step like every
    file a generation writes (atomic_io, #476), with its keys sorted so two
    runs over the same data write the same bytes (#522)."""
    from src.utils.atomic_io import atomic_write_text

    atomic_write_text(
        path,
        json.dumps({"version": 1, "titles": titles},
                   ensure_ascii=False, indent=1, sort_keys=True),
    )


def read_mission_blueprint_descs(path) -> "dict[str, tuple[str, ...]]":
    """Read :data:`MISSION_BLUEPRINT_DESCS_FILE`: ``{title key: (desc keys,
    ...)}``. Empty when the file is missing or unreadable, as it is until
    the first generation that writes it, which leaves every mission without
    the [BP Complete] tag. Retries the moment a generation swaps the file in
    (``read_bytes_retrying``), which Windows refuses a reader."""
    from src.utils.atomic_io import read_bytes_retrying

    try:
        data = json.loads(read_bytes_retrying(path).decode("utf-8"))
    except (OSError, ValueError):
        return {}
    titles = data.get("titles") if isinstance(data, dict) else None
    if not isinstance(titles, dict):
        return {}
    return {
        title: tuple(d for d in descs if isinstance(d, str))
        for title, descs in titles.items()
        if isinstance(title, str) and isinstance(descs, list)
    }


@dataclass(frozen=True)
class _LoadedString:
    """The three fields build_blueprint_metadata reads from an entry."""
    key: str
    original_value: str
    category: str


def complete_titles_in_strings(
    strings: "dict[str, str]",
    title_descs: "dict[str, tuple[str, ...]]",
    owned,
    *,
    enclosings=None,
    default_values: "dict[str, str] | None" = None,
    bp_header: "str | None" = None,
) -> frozenset:
    """[BP Complete] titles worked out from *strings* (``{key: value}``), the
    strings Apply is about to write, not the last load's.

    Simple mode applies straight after a generation and reloads only
    afterwards, so the table's names (``MainWindow._bp_names_by_desc``) can be
    from before the run that wrote the record: a first generation tagged
    nothing in the file it applied. This scans *strings* the way the table's
    load does (``build_blueprint_metadata``, about 0.15 s on LIVE), with the
    record's descriptions counted as missions, as the loader counts every key
    of the mission INI. *title_descs* is the record
    (``read_mission_blueprint_descs``)."""
    from src.models.string_model import StringEntry
    from src.utils.owned_items import complete_mission_titles

    if not owned or not title_descs:
        return frozenset()
    descs = {d for ds in title_descs.values() for d in ds}
    entries = [
        _LoadedString(k, v, CATEGORY_MISSIONS if k in descs else StringEntry.extract_category(k))
        for k, v in strings.items()
    ]
    names_by_desc: dict = {}
    build_blueprint_metadata(entries, enclosings=enclosings, default_values=default_values,
                             bp_header=bp_header, names_by_desc=names_by_desc)
    return complete_mission_titles(title_descs, names_by_desc, owned)


def build_blueprint_metadata(
    entries,
    enclosings: "Sequence[tuple[str, str]] | None" = None,
    default_values: "dict[str, str] | None" = None,
    bp_header: "str | None" = None,
    names_by_desc: "dict | None" = None,
    tagged_names: "dict | None" = None,
    title_descs: "dict[str, tuple[str, ...]] | None" = None,
    written_names: "dict | None" = None,
    component_tag: "TagConfig | None" = None,
) -> dict:
    """Scan loaded strings once and return ``{name: BlueprintItem}``.

    *entries* is any iterable of objects exposing ``key`` / ``original_value``
    / ``category``. The result is keyed by the same normalized item names the
    owned set and ``StringTableModel`` use, so it drops straight into the
    Blueprints shuttle.

    ``default_values``, when given, is ``{key: stock_value}`` -- each key's
    pristine, pre-Tag-Builder English value (e.g. ``main_window.py``'s
    ``self.default_values``, straight from the cached stock ``base.ini``)
    (#352). Pass 1 uses it, per entry, to recover that entry's own tag
    authoritatively via diffing (``owned_items.strip_via_stock_diff``)
    instead of guessing from the tagged value's shape -- this works for
    every enclosing style, including "None (space only)", which has no
    delimiter char to guess by. Falls back to the ``enclosings``-driven
    bracket stripping and then a conservative heuristic when a given key
    has no stock value (new/discovered items) or the value doesn't match
    (non-English installs, since ``default_values`` is always English).

    ``enclosings`` is the set of (open, close) Tag Builder delimiter pairs to
    recognize when stripping/parsing a tag — defaults to Square only when
    omitted. Resolved once here and threaded uniformly into every pass; an
    entry's ``category`` (Pass 1's ``cat``) is a coarse string-model bucket
    like ``"Ship Items"``, not one of the Tag Builder's own categories
    (components/missiles/ship_weapons), so there's no reliable way to narrow
    to a single enclosing per entry — callers instead pass the deduplicated
    set of everything currently configured (see
    ``owned_items.enclosings_from_tag_configs``).

    ``bp_header``, when given, is the user's actual configured "blueprints"
    mission header (#353) -- e.g. ``AppSettings.get_mission_headers()
    ["blueprints"]``. Without it, a renamed header is never recognized as a
    blueprint-bearing section at all, so the Pass 1 gate below silently
    skips every mission, not just mis-tags one. See
    ``owned_items.has_bp_section``'s docstring.

    ``names_by_desc``, when given, is filled with ``{desc key:
    frozenset(item names)}`` for every blueprint-bearing mission
    description, each bullet resolved to the name the Blueprint Tracker and
    the Owned set use (Pass 2 below). The [BP Complete] title tag reads it
    (``owned_items.complete_mission_titles``), so it calls a mission
    complete by exactly the names the user marks owned.

    ``tagged_names``, when given, is filled with ``{name: live value}`` for
    every loaded item name whose value carries more than the bare name (its
    Tag Builder tag): the same ``tagged_name`` a ``BlueprintItem`` gets, for
    every item, so the SCO drawer can show any item it lists as the game
    shows it, blueprint or not.

    ``component_tag`` is the Tag Builder's components tag as it is set now,
    which each component's class, size and grade are read by
    (:func:`parse_component_tag`'s ``config``).

    ``written_names``, when given, is filled with how each loaded item's name
    is written, tag included, and the bare name, each with the name:
    ``owned_items.normalize_item_name``'s ``written``. The bullets below are
    read with it, since the generator writes them as it writes the items.

    ``title_descs``, when given, is the generator's record of which
    descriptions belong to each mission title (``read_mission_blueprint_
    descs``). The key pairing alone names no mission for a description whose
    title is keyed unlike it, which left 132 of game 5.0's 785 blueprints
    with no mission at all. Without a record (no generation yet) the pairing
    is all there is.
    """
    enclosings = tuple(enclosings) if enclosings is not None else _DEFAULT_ENCLOSINGS
    default_values = default_values or {}

    # Pass 1: name->key map (for type), component tag attrs, mission titles,
    # and the blueprint-bearing desc values.
    name_to_key: dict = {}      # normalized display name -> its loc key
    name_to_value: dict = {}    # normalized display name -> its raw item_Name value (tag intact)
    attrs: dict = {}            # normalized name -> (cls, size, grade)
    titles: dict = {}           # (base_lower, num) -> cleaned mission name
    title_descs = title_descs or {}
    recorded: dict = {}         # desc key -> the names the record gives its missions
    bp_descs: list = []         # (desc key, pair_key | None, value)
    keyslug_to_name: dict = {}  # _key_slug(key) -> normalized display name
    entries = list(entries)
    # An item's name as it is written -> the name.
    written = item_names_written(
        {getattr(e, "key", "") or "": getattr(e, "original_value", "") or "" for e in entries},
        default_values, enclosings)
    default_loaded: dict = {}   # #416: declared starter key -> (entry key, value)

    for e in entries:
        key = getattr(e, "key", "") or ""
        val = getattr(e, "original_value", "") or ""
        cat = getattr(e, "category", "") or ""
        kl = key.lower()

        ours = _DEFAULT_OWNED_KEYS.get(kl)
        if ours is not None and ours not in default_loaded:
            default_loaded[ours] = (key, val)

        if (kl.startswith("item_name") or kl.startswith("vehicle_name")
                or kl.startswith(_EXTRA_NAME_KEY_PREFIXES)):
            stock = default_values.get(key) or None
            nm = normalize_item_name(val, enclosings, stock, written)
            if nm:
                keyslug_to_name[_key_slug(key)] = nm
                # Prefer the longest value when multiple distinct keys
                # normalize to the same display name — e.g. two ship weapons
                # with different manufacturer codes/sizes that happen to
                # share an identical stock display name, one of them an
                # untagged/unenhanced duplicate CIG ships alongside the real,
                # tagged entity. A bare first-wins pick could lock in the
                # untagged one, leaving the Blueprint Tracker showing no tag
                # and no Class/Size/Grade facets for an item that IS tagged
                # elsewhere. Recompute attrs alongside the winning value so
                # the two never fall out of sync with each other.
                existing_val = name_to_value.get(nm)
                if existing_val is None or len(val.strip()) > len(existing_val):
                    name_to_key[nm] = key
                    name_to_value[nm] = val.strip()
                    # Class/size/grade only for recognized component types
                    # (Shield, Quantum Drive, ...); ship weapons etc. carry a
                    # different tag shape (e.g. [E-S2], no grade) that would
                    # pollute the facets.
                    if cat == "Ship Items" and component_type_from_key(key):
                        cls, tag_size, grade = parse_component_tag(
                            val, enclosings, stock, component_tag)
                        cls = expand_class_full_word(cls)
                        size = strip_size_prefix(size_from_key(key) or tag_size)
                        if cls or size or grade:
                            attrs[nm] = (cls, size, grade)
                        elif nm in attrs:
                            del attrs[nm]

        tm = _TITLE_KEY_RE.match(key)
        if tm:
            titles[_title_pair_key(tm.group("base"), tm.group("num"))] = \
                clean_mission_title(val)
        for desc_key in title_descs.get(key, ()):
            recorded.setdefault(desc_key, set()).add(clean_mission_title(val))

        # #354: gated to Missions entries only. A POTENTIAL BLUEPRINTS
        # section only ever legitimately exists in a mission's Desc text --
        # without this gate, has_bp_section runs on every entry's value
        # unconditionally, so if a user's independently-configurable
        # "Blueprint Data" mission-commodity header (settings.py's
        # MISSION_HEADER_BLUEPRINT_DATA) happens to collide with the
        # "blueprints" header text, a commodity's crafting-material-usage
        # summary ("- Power Plants: 10 items", "- Quantum Drives: 3 items
        # (S1-S3)", one per raw material) gets scanned as if it were a real
        # mission's blueprint reward list -- fabricating fake, unownable
        # "items" that show up identically in both Available and Owned
        # (reported as the tracker "stacking" components).
        if cat == CATEGORY_MISSIONS and has_bp_section(val, bp_header):
            dm = _DESC_KEY_RE.match(key)
            pair = _title_pair_key(dm.group("base"), dm.group("num")) if dm else None
            bp_descs.append((key, pair, val))

    if written_names is not None:
        written_names.update(written)

    # Pass 2: gather each blueprint item's missions, then attach type + attrs.
    # A bullet name that doesn't match any real item directly is checked
    # against the known one-off aliases, then against the key-slug fallback
    # (see _BULLET_NAME_ALIASES / _key_slug), then against the raw-filename
    # fallback (see _raw_blueprint_filename_slug) before falling back to
    # itself, so a mismatched bullet still joins the real, tagged item
    # instead of creating a separate untagged "Other" entry.
    missions_by_name: dict = {}
    for desc_key, pair, val in bp_descs:
        missions = {titles.get(pair) if pair else None, *recorded.get(desc_key, ())} - {None, ""}
        desc_names: set = set()
        for raw_nm in extract_bp_item_names(val, enclosings, bp_header, written):
            if raw_nm in name_to_value:
                nm = raw_nm
            elif raw_nm in _BULLET_NAME_ALIASES:
                nm = _BULLET_NAME_ALIASES[raw_nm]
            elif raw_nm in keyslug_to_name:
                nm = keyslug_to_name[raw_nm]
            else:
                slug = _raw_blueprint_filename_slug(raw_nm)
                nm = _BULLET_NAME_ALIASES.get(slug, raw_nm) if slug else raw_nm
            desc_names.add(nm)
            missions_by_name.setdefault(nm, set()).update(missions)
        if names_by_desc is not None:
            names_by_desc[desc_key] = frozenset(desc_names)

    if tagged_names is not None:
        tagged_names.update((nm, val) for nm, val in name_to_value.items() if val and val != nm)

    result: dict = {}
    for nm, missions in missions_by_name.items():
        type_ = blueprint_type_from_key(name_to_key.get(nm)) or _TYPE_OTHER
        cls, size, grade = attrs.get(nm, (None, None, None))
        result[nm] = BlueprintItem(
            name=nm,
            missions=frozenset(missions),
            type=type_,
            cls=cls,
            size=size,
            grade=grade,
            tagged_name=name_to_value.get(nm) or nm,
        )

    # Pass 3: fold in manually-declared items no mission ever advertised
    # (#267). Prefer real data from Pass 1 if this install's loaded strings
    # happen to carry a matching item_Name/vehicle_Name entry (picks up the
    # real tag/class/size/grade); otherwise fall back to a bare entry so the
    # item still shows up rather than being silently dropped. Never
    # overwrites an item a mission already supplied.
    for raw_name, manual_type in MANUAL_BLUEPRINT_ITEMS:
        nm = normalize_item_name(raw_name, enclosings, written=written)
        if not nm or nm in result:
            continue
        key = name_to_key.get(nm)
        cls, size, grade = attrs.get(nm, (None, None, None))
        result[nm] = BlueprintItem(
            name=nm,
            missions=frozenset({_MANUAL_MISSION_LABEL}),
            type=(blueprint_type_from_key(key) or manual_type),
            cls=cls,
            size=size,
            grade=grade,
            tagged_name=name_to_value.get(nm) or nm,
        )

    # Pass 4: the starter blueprints every player owns (#416). Named by loc
    # key from the strings Pass 1 saw, with real facets when loaded, like
    # Pass 3. An item a mission (or Pass 3) already supplied keeps its own
    # entry and just gains the label, so its tooltip still says everyone
    # has it.
    for key, nm in _resolve_default_owned(default_loaded, enclosings, default_values):
        existing = result.get(nm)
        if existing is not None:
            result[nm] = replace(
                existing, missions=existing.missions | {DEFAULT_OWNED_MISSION_LABEL},
            )
            continue
        cls, size, grade = attrs.get(nm, (None, None, None))
        result[nm] = BlueprintItem(
            name=nm,
            missions=frozenset({DEFAULT_OWNED_MISSION_LABEL}),
            type=blueprint_type_from_key(key) or _TYPE_OTHER,
            cls=cls,
            size=size,
            grade=grade,
            tagged_name=name_to_value.get(nm) or nm,
        )
    return result
