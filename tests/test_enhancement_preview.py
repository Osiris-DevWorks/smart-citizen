"""What the Enhancements tab's one line previews say (4.0.1, ``enhancement_preview``).

They are made by the functions the generator uses (``tag_builder``). What they
add themselves is held to ``scripts/generate_enhancements_ini.py``, which the
module cannot import. These tests also hold them to their promises: what can be
seen of a setting shows, and what is dimmed is the game's own text and nothing
else.
"""
from __future__ import annotations

import copy
import dataclasses
import importlib.util
import re
import sys
from pathlib import Path

import pytest

from src.parser.ini_parser import parse_ini_file
from src.utils.enhancement_preview import (
    HAUL_ENDS, MARKUP, TAG_NAMES, TAG_VALUES, haul_title, plain, starred_ship, stock_haul_title,
    tag_of, tagged_name,
)
from src.utils.tag_builder import SHORTEN_PHRASE_OPTIONS, default_config, render_tag

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def gen():
    """scripts/generate_enhancements_ini.py, as the app loads it."""
    script = REPO / "scripts" / "generate_enhancements_ini.py"
    spec = importlib.util.spec_from_file_location("generate_enhancements_ini_preview_test", script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def titles(**changes):
    """The Mission Titles as they are out of the box, with *changes*."""
    return dataclasses.replace(default_config("mission_titles"), **changes)


def bright(text: str) -> str:
    """What of *text* is not dimmed."""
    out, dimmed = [], False
    for part in MARKUP.split(text):
        if part in ("<DIM>", "</DIM>"):
            dimmed = part == "<DIM>"
        elif not MARKUP.fullmatch(part) and not dimmed:
            out.append(part)
    return "".join(out).strip()


# -- a hauling mission's title -----------------------------------------------------------

class TestAHaulsTitle:
    def test_as_it_is_out_of_the_box(self):
        """The text the tab showed before 4.0.1, with the Rep label as it is set."""
        assert plain(haul_title(titles(), "50 Rep")) == (
            "Master Rank - Direct Medium Cargo Haul - Area18, ArcCorp > Lorville, Hurston"
            " [50 Rep]")

    @pytest.mark.parametrize("field, value, shown", [
        ("placement", "prepend",
         "Area18, ArcCorp > Lorville, Hurston - Master Rank - Direct Medium Cargo Haul"),
        ("placement", "replace", "Area18, ArcCorp > Lorville, Hurston"),
        ("route_arrow", "to",
         "Master Rank - Direct Medium Cargo Haul - Area18, ArcCorp to Lorville, Hurston"),
        ("title_separator", "pipe",
         "Master Rank - Direct Medium Cargo Haul | Area18, ArcCorp > Lorville, Hurston"),
        ("rank_separator", "colon",
         "Master Rank: Direct Medium Cargo Haul - Area18, ArcCorp > Lorville, Hurston"),
        ("location_detail", "name",
         "Master Rank - Direct Medium Cargo Haul - Area18 > Lorville"),
        ("shortened_sizes", frozenset(["Medium"]),
         "Master Rank - Direct M Cargo Haul - Area18, ArcCorp > Lorville, Hurston"),
        ("abbreviated_phrases", frozenset(["cargo"]),
         "Master Rank - Direct Medium Haul - Area18, ArcCorp > Lorville, Hurston"),
        ("abbreviated_phrases", frozenset(["haul"]),
         "Master Rank - Direct Medium Cargo - Area18, ArcCorp > Lorville, Hurston"),
        ("abbreviated_phrases", frozenset(["rank"]),
         "Master - Direct Medium Cargo Haul - Area18, ArcCorp > Lorville, Hurston"),
        ("abbreviated_phrases", frozenset(["underline_direct"]),
         "Master Rank - DIRECT Medium Cargo Haul - Area18, ArcCorp > Lorville, Hurston")])
    def test_each_setting(self, field, value, shown):
        assert plain(haul_title(titles(**{field: value}))) == shown

    @pytest.mark.parametrize("changes", [
        {"standardize_hauling_names": True},
        {"abbreviated_phrases": frozenset(key for key, *_ in SHORTEN_PHRASE_OPTIONS)}])
    def test_two_that_need_another_title(self, changes):
        """This one has the standard name and no stock phrase. Both say on
        their own line what they do to the ones that have."""
        assert haul_title(titles(**changes)) == haul_title(titles())

    def test_direct_is_underlined_and_the_tag_is_blue(self):
        title = haul_title(titles(abbreviated_phrases=frozenset(["underline_direct"])), "50 Rep")
        assert "<EM3>DIRECT</EM3>" in title and title.endswith(" <EM4>[50 Rep]</EM4>")

    def test_without_a_route_only_the_title_is_left(self):
        config = titles()
        config.elements[0].enabled = False
        assert plain(haul_title(config, "50 Rep")) == (
            "Master Rank - Direct Medium Cargo Haul [50 Rep]")

    def test_every_stop_is_on_its_own_planet(self):
        """By the game's own names. Area18 stood on Crusader until 4.0.1."""
        places = parse_ini_file(REPO / "tests" / "fixtures" / "kraken_global_latest.ini")
        planets = {name: places.get(key.split("_")[0]) for key, name in places.items()
                   if key.startswith("Stanton") and "_" in key}
        assert HAUL_ENDS == tuple(
            (town, f"{town}, {planets[town]}") for town, _address in HAUL_ENDS)

    def test_the_games_own_words_are_dimmed(self):
        assert bright(stock_haul_title()) == ""
        assert plain(stock_haul_title()) == "Master Rank - Direct Medium Cargo Haul"
        assert bright(haul_title(titles())) == "- Area18, ArcCorp > Lorville, Hurston"
        short = haul_title(titles(shortened_sizes=frozenset(["Medium"])))
        assert bright(short).startswith("M")                     # for Medium, which it shortens


# -- a tag -------------------------------------------------------------------------------

class TestATaggedName:
    @pytest.mark.parametrize("kind", TAG_VALUES)
    def test_every_part_of_it(self, kind):
        config = default_config(kind)
        assert {element.kind for element in config.elements} == set(TAG_VALUES[kind])
        for element in config.elements:
            changed = copy.deepcopy(config)
            toggled = next(e for e in changed.elements if e.kind == element.kind)
            toggled.enabled = not toggled.enabled
            assert tagged_name(kind, changed) != tagged_name(kind, config), element.kind
            assert tag_of(kind, changed) in plain(tagged_name(kind, changed))

    def test_craft_usage_codes_are_capped_as_the_generator_caps_them(self):
        # The Max craft-usage codes dropdown (#661): the sample lists six.
        config = default_config("commodities")
        next(e for e in config.elements if e.kind == "usage").enabled = True
        assert tag_of("commodities", config).endswith("|+2]")
        config.usage_max_codes = 0
        assert tag_of("commodities", config) == render_tag(config, TAG_VALUES["commodities"])

    def test_where_it_goes(self):
        config = default_config("components")
        assert tagged_name("components", config) == "[MIL-S2-A] <DIM>FR-76</DIM>"
        config.placement = "append"
        assert tagged_name("components", config) == "<DIM>FR-76</DIM> [MIL-S2-A]"

    @pytest.mark.parametrize("kind", TAG_VALUES)
    def test_none_is_the_name_alone(self, kind):
        config = default_config(kind)
        for element in config.elements:
            element.enabled = False
        assert tag_of(kind, config) == ""
        assert tagged_name(kind, config) == f"<DIM>{TAG_NAMES[kind]}</DIM>"

    def test_a_commoditys_is_the_generators(self, gen):
        """Plain text, as the game's objective tracker needs it."""
        config = default_config("commodities")
        for element in config.elements:
            element.enabled = True
        tag = gen._commodity_tag(
            config, crafting=True, collection=True,
            usage_keys=TAG_VALUES["commodities"]["usage"].split(gen.USAGE_INPUT_SEP))
        assert tag.startswith("[CF")
        shown = re.sub("</?DIM>", "", tagged_name("commodities", config))
        assert shown == gen._place_commodity_tag(TAG_NAMES["commodities"], tag, config)


def test_a_starred_ship():
    assert starred_ship("!") == "!<DIM>Anvil F8C Lightning</DIM>"
