"""Tag Builder tags on item names in the SCO drawer (4.0.0).

Blueprints, Crafting and Order show each item as the game shows it, its live
item name with its Tag Builder tag, while the Overlay tab's Show Tag Builder
tags switch is on (the default). Searches find the tag text too. The owned
set, saved orders and Copy keep the bare name. The names come from
``blueprint_meta.build_blueprint_metadata(tagged_names=...)``, the same live
values the Blueprint Tracker's #221 "Show tags" uses.
"""
from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt

from src.gui import sco_overlay as so
from src.gui.overlay_tab import OverlayTab
from src.gui.sco_overlay import DEFAULT_OVERLAY_COLORS, BlueprintDrawer, OverlayColors, ScoOverlay
from src.utils import crafting_order as co
from src.utils.blueprint_meta import BlueprintItem, build_blueprint_metadata
from src.utils.mining_catalog import CraftingIndex
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit]

TAGGED = {
    "Bracer": "[MIL-S2-A] Bracer",
    "Palisade": "[CIV-S2-C] Palisade",
    "Atlas": "[CIV-S1-C] Atlas",
}

BRACER = {
    "k": "bracer",
    "n": "Bracer",
    "c": "Ship Components",
    "s": [{"n": "Core", "mat": "quantainium", "u": "scu", "q": 0.1, "min": 0, "m": []}],
    "p": [],
}


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch, tmp_profile):
    monkeypatch.setattr(OverlayColors, "from_theme",
                        classmethod(lambda cls: DEFAULT_OVERLAY_COLORS))
    monkeypatch.setattr(so, "game_in_front", lambda: False)


def _entry(key, value, category="Ship Items"):
    return type("E", (), {"key": key, "original_value": value, "category": category})()


def _crafting() -> CraftingIndex:
    index = CraftingIndex({
        "quantainium": {"names": ["Quantainium"],
                        "items": [["Ship Components", "Bracer"],
                                  ["Ship Components", "Atlas"]]},
    })
    index.blueprints = [BRACER]
    return index


def _drawer() -> BlueprintDrawer:
    drawer = BlueprintDrawer()
    drawer.set_tagged_names(TAGGED)
    drawer.set_items({name: BlueprintItem(name) for name in ("Bracer", "Palisade", "Norfield")},
                     {"Bracer"})
    drawer.set_catalog({}, _crafting())
    return drawer


def _names(drawer):
    return [drawer._list.item(i).text() for i in range(drawer._list.count())]


def _tree_texts(tree):
    out = []
    for i in range(tree.topLevelItemCount()):
        node = tree.topLevelItem(i)
        out.append(node.text(0))
        out.extend(node.child(j).text(0) for j in range(node.childCount()))
    return out


# -- the names, from the loaded strings ----------------------------------------

def test_tagged_names_are_every_item_with_more_than_its_bare_name():
    entries = [
        _entry("item_NameShld_Bracer", "[MIL-S2-A] Bracer"),
        _entry("item_NameCool_Norfield", "Norfield"),
        _entry("item_Name_some_rifle", "[E-S1] Some Rifle", "Gear"),
    ]
    tagged: dict = {}
    build_blueprint_metadata(entries, default_values={
        "item_NameShld_Bracer": "Bracer", "item_NameCool_Norfield": "Norfield",
        "item_Name_some_rifle": "Some Rifle"}, tagged_names=tagged)
    assert tagged == {"Bracer": "[MIL-S2-A] Bracer", "Some Rifle": "[E-S1] Some Rifle"}


# -- Blueprints ----------------------------------------------------------------

def test_blueprints_show_the_tag_and_tick_the_bare_name(qapp):
    drawer = _drawer()
    assert _names(drawer) == ["[MIL-S2-A] Bracer", "Norfield", "[CIV-S2-C] Palisade"]
    toggled = []
    drawer.owned_toggled.connect(lambda name, on: toggled.append((name, on)))
    palisade = drawer._list.item(2)
    palisade.setCheckState(Qt.CheckState.Checked)
    assert toggled == [("Palisade", True)]
    assert drawer._owned == {"Bracer", "Palisade"}


def test_a_blueprint_search_finds_the_tag_text(qapp):
    drawer = _drawer()
    drawer._search.setText("s2")
    assert _names(drawer) == ["[MIL-S2-A] Bracer", "[CIV-S2-C] Palisade"]
    drawer._search.setText("norf")
    assert _names(drawer) == ["Norfield"]


def test_switched_off_the_names_are_bare_and_tags_are_not_searched(qapp):
    drawer = _drawer()
    drawer.set_show_tags(False)
    assert _names(drawer) == ["Bracer", "Norfield", "Palisade"]
    drawer._search.setText("s2")
    assert _names(drawer) == []
    drawer.set_show_tags(True)
    assert _names(drawer) == ["[MIL-S2-A] Bracer", "[CIV-S2-C] Palisade"]


def test_a_name_matches_in_any_case(qapp):
    drawer = BlueprintDrawer()
    drawer.set_tagged_names({"Bracer": "[MIL-S2-A] Bracer"})
    assert drawer.shown_name("bracer") == "[MIL-S2-A] Bracer"
    assert drawer.shown_name("Unknown") == "Unknown"


# -- Crafting ------------------------------------------------------------------

def test_crafting_shows_the_tag_both_ways(qapp):
    drawer = _drawer()
    drawer.set_crafting_mode("search")           # Blueprints is the first sub-tab
    drawer._crafting_search.setText("quantainium")
    assert _tree_texts(drawer._crafting_tree) == [
        "Used in (by Quantainium):",
        "[MIL-S2-A] Bracer (Ship Components)",
        "[CIV-S1-C] Atlas (Ship Components)",
    ]
    drawer._crafting_search.setText("mil-s2")
    texts = _tree_texts(drawer._crafting_tree)
    assert texts[0] == "[MIL-S2-A] Bracer needs:"
    assert drawer._crafting_tree.topLevelItem(0).toolTip(0).startswith("[MIL-S2-A] Bracer\n")


# -- Order ---------------------------------------------------------------------

def test_order_results_and_cards_show_the_tag(qapp):
    drawer = _drawer()
    order = drawer._order
    order.search.setText("mil")
    assert [order._results.item(i).text() for i in range(order._results.count())] == [
        "[MIL-S2-A] Bracer"]
    order.add(BRACER)
    assert order._cards[0]._name.text() == "[MIL-S2-A] Bracer"
    drawer.set_show_tags(False)
    assert order._cards[0]._name.text() == "Bracer"


def test_saved_order_and_copy_keep_the_bare_name(qapp):
    drawer = _drawer()
    drawer._order.add(BRACER)
    assert [row["key"] for row in AppSettings.get_sco_order()] == ["bracer"]
    text = co.order_text([], drawer._order.lines(), {"bracer": BRACER}, {})
    assert "- 1 x Bracer" in text
    assert "[MIL" not in text


def test_search_blueprints_ranks_by_the_bare_name():
    other = dict(BRACER, k="armor", n="Armor Plate", c="Armor")
    shown = {"Bracer": "[ARM-S2-A] Bracer"}.get
    found = co.search_blueprints([BRACER, other], "arm", display=lambda n: shown(n) or n)
    assert [bp["k"] for bp in found] == ["armor", "bracer"]
    assert co.search_blueprints([BRACER], "arm") == []


# -- the switch ----------------------------------------------------------------

def test_the_switch_is_on_by_default_and_reaches_the_drawer(qapp):
    assert AppSettings.get_sco_option(AppSettings.SCO_ITEM_TAGS) is True
    assert not AppSettings.SCO_ITEM_TAGS.startswith(AppSettings.SCO_DRAWER_SECTION_PREFIX)
    overlay = ScoOverlay()
    overlay.drawer.set_tagged_names(TAGGED)
    overlay.drawer.set_items({"Bracer": BlueprintItem("Bracer")}, set())
    overlay.set_options({AppSettings.SCO_ITEM_TAGS: False})
    assert _names(overlay.drawer) == ["Bracer"]
    overlay.set_options({})
    assert _names(overlay.drawer) == ["[MIL-S2-A] Bracer"]


def test_the_overlay_tab_switch_saves_and_greys_out_with_the_drawer(qapp):
    tab = OverlayTab()
    check = tab._checks[AppSettings.SCO_ITEM_TAGS]
    assert check.isChecked()
    check.setChecked(False)
    assert AppSettings.get_sco_option(AppSettings.SCO_ITEM_TAGS) is False
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert not check.isEnabled()
    tab._checks[AppSettings.SCO_DRAWER].setChecked(True)
    assert check.isEnabled()
    # The tags are on Crafting's item names, so it greys out with Crafting too.
    crafting = tab._checks[AppSettings.SCO_DRAWER_SECTION_PREFIX + "crafting"]
    crafting.setChecked(False)
    assert not check.isEnabled()
    crafting.setChecked(True)
    assert check.isEnabled()
