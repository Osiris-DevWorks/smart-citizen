"""The Enhancements tab's one line previews (4.0.1): a tagged item, a hauling
mission's title and a starred ship as the game would show them with the settings
on screen, so that nothing has to be generated to see what a setting does.

Their text is in the game's markup, ``<EM3>`` underlined and ``<EM4>`` blue, with
one tag more: ``<DIM>`` around what is the game's own.

A leaf module: no Qt and no AppSettings, the tab hands it the settings.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from src.utils.tag_builder import (
    SIZE_ABBREV_BY_WORD, USAGE_INPUT_SEP, TagConfig, abbreviate_title, apply_mission_title,
    cap_usage_codes, join_tag, render_route, render_tag, route_enabled,
)

FAVORITES = "favorites"

# The Tag Builder's sample of each kind: the facts its tag is made of, and the
# name it goes on.
TAG_VALUES: dict[str, dict[str, str]] = {
    "components":   {"class": "Military", "size": "2", "grade": "A", "type": "Shield Generator"},
    "missiles":     {"ordinance": "Infrared", "size": "1"},
    "ship_weapons": {"damage": "Energy", "size": "2"},
    # Six craft-usage names, more than the default cap of 4, so the preview
    # shows the "+N" the Max craft-usage codes dropdown controls (#661).
    "commodities":  {"label": "Crafting",
                     "usage": USAGE_INPUT_SEP.join(["Armor", "Cooler", "Power Plant",
                                                    "Quantum Drive", "Radar", "Shield"]),
                     "collection": "Collection"},
    "armor":        {"weight": "Heavy"},
}
TAG_NAMES: dict[str, str] = {
    "components":   "FR-76",
    "missiles":     "Marksman I Missile",
    "ship_weapons": "MaxOx NN-14",
    "commodities":  "Agricium",
    "armor":        "ADP-mk4 Core",
}

# A hauling title as the game has it. It fills in the rank and the size, and
# the towns of the route: each as its name and as its full address.
_RANK, _SIZE = "~mission(ReputationRank)", "~mission(CargoGradeToken)"
_HAUL_TITLE = f"{_RANK} Rank - Direct {_SIZE} Cargo Haul"
_HAUL_RANK, _HAUL_SIZE, HAUL_REP, HAUL_TRACK = "Master", "Medium", 50, "Hauling"
HAUL_ENDS = (("Area18", "Area18, ArcCorp"), ("Lorville", "Lorville, Hurston"))

_SHIP = "Anvil F8C Lightning"

MARKUP = re.compile(r"(</?(?:EM3|EM4|DIM)>)")


def dim(text: str) -> str:
    return f"<DIM>{text}</DIM>"


def plain(text: str) -> str:
    """*text* without its markup."""
    return MARKUP.sub("", text)


def tag_of(kind: str, config: TagConfig) -> str:
    """The tag *config* gives the *kind*'s sample, "" for none."""
    values = dict(TAG_VALUES[kind])
    if "usage" in values:                       # capped as the generator caps it
        values["usage"] = USAGE_INPUT_SEP.join(cap_usage_codes(
            values["usage"].split(USAGE_INPUT_SEP), config.usage_max_codes))
    return render_tag(config, values)


def tagged_name(kind: str, config: TagConfig) -> str:
    """The *kind*'s sample with the tag *config* gives it."""
    tag = tag_of(kind, config)
    if tag and kind == "commodities":
        tag = f"<EM4>{tag}</EM4>"               # as the generator writes it
    return join_tag(dim(TAG_NAMES[kind]), tag, config.placement)


def starred_ship(prefix: str) -> str:
    """A favorite in the game's ship list."""
    return prefix + dim(_SHIP)


def stock_haul_title() -> str:
    """The sample haul's title without the Missions enhancement."""
    return dim(_filled_in(_HAUL_TITLE))


def haul_title(config: TagConfig, rep_tag: str = "") -> str:
    """The sample haul's title in the game's list, with the route and the words
    *config* gives it, and *rep_tag* as what its Rep Tag says, "" for none."""
    title = abbreviate_title(_HAUL_TITLE, config.abbreviated_phrases, config.rank_separator,
                             config.standardize_hauling_names)
    # In the game a short size comes from the words its token stands for.
    size = SIZE_ABBREV_BY_WORD[_HAUL_SIZE] if _HAUL_SIZE in config.shortened_sizes else _HAUL_SIZE
    title = _new_words_bright(_filled_in(_HAUL_TITLE), _filled_in(title, size))
    if route_enabled(config):
        start, end = (town[config.location_detail == "address"] for town in HAUL_ENDS)
        title = apply_mission_title(title, render_route(start, end, config.route_arrow), config)
    return f"{title} <EM4>[{rep_tag}]</EM4>" if rep_tag else title


def _filled_in(title: str, size: str = _HAUL_SIZE) -> str:
    return title.replace(_RANK, _HAUL_RANK).replace(_SIZE, size)


def _new_words_bright(stock: str, now: str) -> str:
    """*now* with the words it has from *stock* dimmed."""
    old, new = stock.split(), now.split()
    parts = []
    for same, _, _, start, end in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if start < end:
            words = " ".join(new[start:end])
            parts.append(dim(words) if same == "equal" else words)
    return " ".join(parts)
