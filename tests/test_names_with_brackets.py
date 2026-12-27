"""Blueprints with brackets in their own name, and names that look like a tag,
whatever style the Tag Builder has. With Round set, "(15 cap)" was taken for a
tag and cut off: 54 of game 5.0's 785 blueprints were listed under a cut name,
got no [Owned] tag, and lost their Owned mark when the style changed."""
from __future__ import annotations

import csv
from types import SimpleNamespace

import pytest

from src.gui.main_window import MainWindow, _ApplyMergeInputs, _merge_for_apply
from src.models.string_model import StringEntry
from src.utils.blueprint_export import (
    export_owned_blueprints_csv, match_import_names, parse_import_names,
)
from src.utils.blueprint_meta import build_blueprint_metadata, item_name_sets, misread_item_keys
from src.utils.owned_items import (
    apply_owned_to_value, enclosings_from_tag_configs, normalize_item_name,
)
from src.utils.settings import AppSettings
from src.utils.tag_builder import CATEGORIES, ENCLOSINGS, default_config

pytestmark = [pytest.mark.unit, pytest.mark.regression]

# Real items of game 5.0: loc key, name, the tag they get.
ITEMS = {
    "item_Name_magazine": ("A03 Sniper Rifle Magazine (15 cap)", ""),
    "item_Name_modified": ("Artimex Core (Modified)", "Medium"),
    "item_Name_core": ("Artimex Core", "Medium"),
    "item_Name_singe_1": ("Singe Cannon (S1)", "Energy-S1"),
    "item_Name_singe_2": ("Singe Cannon (S2)", "Energy-S2"),
    "item_Name_c788": ("C-788 Cannon", "Physical-S4"),
    "item_Name_klein": ("Klein-S1 Mining Laser", "Mining Laser-S1"),
    "item_Name_nozzle": ("Harkin", "Fuel Nozzle"),
    "item_Name_hofstede": ("S00 Hofstede", "Mining Laser-S0"),
    "item_NameAgni": ("Agni", "Industrial-S3-B"),
}
IN_A_MISSION = {"S00 Hofstede": "Hofstede"}     # BULLET_NAME_ALIASES
NAMES = {name for name, _tag in ITEMS.values()}
STYLES = [(key, after) for key, *_ in ENCLOSINGS for after in (False, True)]
styles = pytest.mark.parametrize("style, after", STYLES)
OPEN_CLOSE = {key: (o, c) for key, _label, o, c in ENCLOSINGS}


def _shown(name: str, tag: str, style: str, after: bool) -> str:
    o, c = OPEN_CLOSE["square" if style == "none" and tag == "Medium" else style]
    if not tag:
        return name
    return f"{name} {o}{tag}{c}" if after else f"{o}{tag}{c} {name}"


def _strings(style: str, after: bool) -> dict:
    """The loaded strings with that style: the items, and one mission with all of them."""
    items = {key: _shown(*item, style, after) for key, item in ITEMS.items()}
    return {**items, "Mission_Desc": "Do it.\\n\\n<EM4>POTENTIAL BLUEPRINTS</EM4>"
            + "".join(f"\\n- {_shown(IN_A_MISSION.get(name, name), tag, style, after)}"
                      for name, tag in ITEMS.values())}


STOCK = {**{key: name for key, (name, _tag) in ITEMS.items()}, "Mission_Desc": "Do it."}


def _configs(style: str) -> dict:
    configs = {category: default_config(category) for category in CATEGORIES}
    for category, config in configs.items():
        config.enclosing = "square" if category == "armor" and style == "none" else style
        if category == "armor":
            config.elements[0].enabled = True
    return configs


def _entries(strings: dict) -> list:
    return [StringEntry(key, "global", "Missions" if key == "Mission_Desc" else "Ship Items", text,
                        "", "Enhanced") for key, text in strings.items()]


class _Window:
    """What a load and a scan touch on the window here, with the real methods."""

    _rebuild_blueprint_metadata = MainWindow._rebuild_blueprint_metadata
    _repair_foreign_owned_names = MainWindow._repair_foreign_owned_names
    _other_language_item_keys = MainWindow._other_language_item_keys
    _other_item_names = MainWindow._other_item_names
    _language_tables_complete = MainWindow._language_tables_complete
    _can_tell_unknown_names = MainWindow._can_tell_unknown_names
    _rename_from_other_languages = MainWindow._rename_from_other_languages
    _owned_names_from_log = MainWindow._owned_names_from_log
    _mission_bp_descs: dict = {}
    _read_mission_bp_descs = _bp_header = lambda self: None

    def __init__(self):
        self.default_values, self._language_name_tables = STOCK, {}
        self._deferred_starter_report = []

    def load(self, style: str, after: bool) -> set:
        """Load the strings with *style* set, and give the blueprints on the list."""
        for category, config in _configs(style).items():
            config.placement = "append" if after else "prepend"
            AppSettings.set_tag_config(category, config)
        self.entries = _entries(_strings(style, after))
        self._rebuild_blueprint_metadata()
        return set(self._blueprint_meta) & (NAMES | {
            name for name in self._blueprint_meta if name not in build_blueprint_metadata([])})


@pytest.fixture
def window(tmp_profile):
    return _Window()


@styles
def test_every_blueprint_is_listed_under_its_name(window, style, after):
    assert window.load(style, after) == NAMES


@styles
def test_a_scan_of_what_the_game_shows_owns_them(window, style, after):
    window.load(style, after)
    shown = {_shown(*item, style, after) for item in ITEMS.values()}
    assert window._owned_names_from_log(shown) == NAMES


@pytest.mark.parametrize("now", [key for key, *_ in ENCLOSINGS])
@pytest.mark.parametrize("then", [key for key, *_ in ENCLOSINGS])
def test_a_log_from_another_style(window, then, now):
    """Its names are placed as they are, before the style set now is guessed at."""
    window.load(now, False)
    for after in (False, True):
        shown = {_shown(*item, then, after) for item in ITEMS.values()}
        assert window._owned_names_from_log(shown) == NAMES, after


@styles
def test_another_style_keeps_them_owned(window, style, after):
    window.load("square", False)
    AppSettings.set_owned_items(NAMES)
    window.load(style, after)
    assert AppSettings.get_owned_items() == NAMES
    window.load("square", False)
    assert AppSettings.get_owned_items() == NAMES


@styles
def test_the_owned_tag_goes_on_the_ones_owned_alone(window, style, after):
    """In the table and in the file Apply writes."""
    window.load(style, after)
    strings, owned = _strings(style, after), {"Artimex Core", "Singe Cannon (S2)", "C-788 Cannon"}
    enclosings = enclosings_from_tag_configs(_configs(style))
    in_table = apply_owned_to_value(strings["Mission_Desc"], owned, enclosings=enclosings,
                                    written=window._item_names_written)
    applied = _merge_for_apply(
        {"global": dict(STOCK), "enhancements": dict(strings)}, ["global", "enhancements"],
        _ApplyMergeInputs(user_overrides={}, include_new=True, owned=owned, enclosings=enclosings,
                          bp_header=None, sc_language_id="english"))["Mission_Desc"]
    for text in (in_table, applied):
        tagged = {line for line in text.split("\\n") if line.endswith("<EM4>[Owned]</EM4>")}
        assert tagged == {f"- {_shown(name, tag, style, after)} <EM4>[Owned]</EM4>"
                          for name, tag in ITEMS.values() if name in owned}


@styles
def test_an_exported_list_comes_back(window, tmp_path, style, after):
    window.load(style, after)
    path = tmp_path / "owned.csv"
    path.write_text(export_owned_blueprints_csv(NAMES, window._blueprint_meta), encoding="utf-8")
    enclosings = enclosings_from_tag_configs(_configs(style))
    names = parse_import_names(path, enclosings=enclosings, written=window._item_names_written)
    assert match_import_names(names, set(window._blueprint_meta), enclosings=enclosings,
                              written=window._item_names_written) == (NAMES, set())
    with path.open(encoding="utf-8", newline="") as f:
        assert len(list(csv.reader(f))) == len(NAMES) + 1


class TestTheGuessWhereNoNameIsKnown:
    """A translated file has none of the English names its missions list."""

    ROUND = (("(", ")"), ("[", "]"))

    @pytest.mark.parametrize("text, name", [
        ("A03 Sniper Rifle Magazine (15 cap)", "A03 Sniper Rifle Magazine (15 cap)"),
        ("Singe Cannon (S1)", "Singe Cannon (S1)"),
        ("(Energy-S1) Singe Cannon (S1)", "Singe Cannon (S1)"),
        ("Singe Cannon (S1) (Energy-S1)", "Singe Cannon (S1)"),
        ("[Medium] Artimex Core (Modified)", "Artimex Core (Modified)"),    # not generated yet
        ("(Medium) Artimex Core (Modified)", "Artimex Core (Modified)"),
        ("Agni (Industrial-S3-B)", "Agni"),
        ("Agni (QT-S3-B)", "Agni"),                     # a player's own word in the mapping
        ("Artimex Core (Medium)", "Artimex Core"),
        ("(whatever) Agni", "Agni"),
    ])
    def test_one_tag_is_taken_off_and_no_more(self, text, name):
        assert normalize_item_name(text, self.ROUND) == name


@pytest.mark.parametrize("gone, there", [
    ("C8R Pisces Flight Blade", "Pisces Flight Blade"), ("Mining Laser Harkin", "Harkin")])
def test_a_name_that_starts_like_a_tag_is_no_shorter_one(gone, there):
    """One the game no longer has, next to a real item its words end with."""
    assert normalize_item_name(gone, written={there: there}) == gone


class TestNamesSavedCutOff:
    """What an earlier version saved for a player with that style."""

    def test_they_get_their_whole_name_back(self, window):
        AppSettings.set_owned_items({"A03 Sniper Rifle Magazine", "Agni"})
        window.load("round", False)
        assert AppSettings.get_owned_items() == {"A03 Sniper Rifle Magazine (15 cap)", "Agni"}

    def test_not_one_that_could_be_several(self, window):
        """"Artimex Core" is an item of its own, and there are two Singe Cannons."""
        AppSettings.set_owned_items({"Artimex Core", "Singe Cannon"})
        window.load("round", False)
        assert AppSettings.get_owned_items() == {"Artimex Core", "Singe Cannon"}

    def test_only_what_is_on_the_list(self):
        by_key = item_name_sets([SimpleNamespace(key=key, original_value=name)
                                 for key, (name, _tag) in ITEMS.items()])[2]
        assert misread_item_keys(by_key, {"Agni"}) == {}
        cut = misread_item_keys(by_key, NAMES)
        assert cut["A03 Sniper Rifle Magazine"] == ("item_name_magazine",)
