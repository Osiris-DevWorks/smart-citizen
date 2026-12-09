"""The SCO drawer's Crafting tab with its Blueprints, Search and Craft
sub-tabs (4.0.0): Blueprints and the crafting order (once drawer tabs of
their own) live under Crafting, all shown by Crafting's one Overlay tab
switch, and the one search box keeps each sub-tab's own text."""

from __future__ import annotations

import pytest

from src.gui.sco_overlay import (
    CRAFTING_BLUEPRINTS,
    CRAFTING_CRAFT,
    CRAFTING_MODES,
    CRAFTING_SEARCH,
    SECTION_ICONS,
    BlueprintDrawer,
    ScoOverlay,
)
from src.utils.blueprint_meta import BlueprintItem
from src.utils.i18n import tr
from src.utils.mining_catalog import CraftingIndex
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit]

RIFLE = {
    "k": "rifle",
    "n": "Test Rifle",
    "c": "Rifles",
    "s": [{"n": "Frame", "mat": "beryl", "u": "scu", "q": 0.06, "min": 0, "m": []}],
    "p": [],
}


def _index() -> CraftingIndex:
    index = CraftingIndex({
        "beryl": {"names": ["Beryl"], "items": [["Rifles", "Test Rifle"]]},
    })
    index.blueprints = [RIFLE]
    return index


@pytest.fixture
def drawer(qapp, tmp_profile):
    widget = BlueprintDrawer()
    widget.set_catalog({}, _index())
    widget.set_items({"Test Rifle": BlueprintItem("Test Rifle"),
                      "Agni": BlueprintItem("Agni")}, {"Agni"})
    yield widget
    widget.deleteLater()


def _list(drawer):
    return [drawer._list.item(i).text() for i in range(drawer._list.count())]


def test_blueprints_and_order_are_no_drawer_tabs(drawer):
    assert "blueprints" not in SECTION_ICONS and "order" not in SECTION_ICONS
    assert CRAFTING_MODES == (CRAFTING_BLUEPRINTS, CRAFTING_SEARCH, CRAFTING_CRAFT)
    page = drawer._section_pages["crafting"]
    for widget in (drawer._list, drawer._crafting_tree, drawer._order):
        assert page.isAncestorOf(widget)
    # The one box feeds the sub-tabs' own boxes, which stay hidden.
    assert drawer._search.isHidden() and drawer._order.search.isHidden()


def test_crafting_opens_on_blueprints(drawer):
    assert drawer.crafting_mode == CRAFTING_BLUEPRINTS
    assert drawer._crafting_tabs[CRAFTING_BLUEPRINTS].isChecked()
    assert not drawer._crafting_tab_row.isHidden()


def test_all_three_sub_tabs(drawer):
    for mode in CRAFTING_MODES:
        assert not drawer._crafting_tabs[mode].isHidden()
        assert drawer._crafting_tabs[mode].text() == tr(f"sco.crafting_tab_{mode}")
    assert [drawer._crafting_tabs[m].property("edge") for m in CRAFTING_MODES] == [
        "first", "mid", "last"]
    drawer._crafting_tabs[CRAFTING_CRAFT].click()
    assert drawer.crafting_mode == CRAFTING_CRAFT
    assert drawer._crafting_stack.currentWidget() is drawer._order
    assert drawer._crafting_search.placeholderText() == tr("sco.order_search_placeholder")
    drawer._crafting_tabs[CRAFTING_SEARCH].click()
    assert drawer._crafting_search.placeholderText() == tr("sco.crafting_search_placeholder")
    drawer._crafting_tabs[CRAFTING_BLUEPRINTS].click()
    assert drawer._crafting_search.placeholderText() == tr("sco.drawer_search_placeholder")
    assert drawer._crafting_tabs[CRAFTING_BLUEPRINTS].isChecked()
    assert not drawer._crafting_tabs[CRAFTING_CRAFT].isChecked()


def test_each_sub_tab_keeps_its_own_text(drawer):
    drawer._crafting_search.setText("agn")        # Blueprints
    assert _list(drawer) == ["Agni"]
    drawer.set_crafting_mode(CRAFTING_SEARCH)
    assert drawer._crafting_search.text() == ""
    drawer._crafting_search.setText("beryl")
    assert drawer._crafting_tree.topLevelItemCount() == 1
    drawer.set_crafting_mode(CRAFTING_CRAFT)
    drawer._crafting_search.setText("rifle")
    assert drawer._order.search.text() == "rifle"
    assert not drawer._order._results.isHidden()
    drawer.set_crafting_mode(CRAFTING_BLUEPRINTS)
    assert drawer._crafting_search.text() == "agn" and _list(drawer) == ["Agni"]
    drawer.set_crafting_mode(CRAFTING_SEARCH)
    assert drawer._crafting_search.text() == "beryl"
    assert drawer._crafting_tree.topLevelItemCount() == 1


def test_blueprints_owned_ticks_still_go_out(drawer):
    toggled = []
    drawer.owned_toggled.connect(lambda name, on: toggled.append((name, on)))
    drawer._crafting_search.setText("rifle")
    drawer._list.item(0).setCheckState(drawer._list.item(0).checkState().Checked)
    assert toggled == [("Test Rifle", True)]


def test_sub_tabs_wear_the_inverted_selected_style(drawer):
    style = drawer._panel.styleSheet()
    assert "QPushButton#scoSubTab:checked" in style
    assert f"background: {drawer._colors.accent}; color: {drawer._colors.background}" in style


def test_one_crafting_switch_shows_all_three(qapp, tmp_profile):
    # Crafting has no sub-tab switches: its one switch shows the tab with
    # Blueprints, Search and Craft, and the old Blueprints and Order
    # switches are gone.
    assert AppSettings.get_sco_option(AppSettings.SCO_DRAWER_SECTION_PREFIX + "crafting")
    for gone in ("blueprints", "order"):
        assert AppSettings.SCO_DRAWER_SECTION_PREFIX + gone not in AppSettings.SCO_OPTION_SETTING
    overlay = ScoOverlay()
    overlay.set_options({})
    assert "crafting" in overlay.drawer._handle.sections
    for mode in CRAFTING_MODES:
        assert not overlay.drawer._crafting_tabs[mode].isHidden()
    overlay.set_options({AppSettings.SCO_DRAWER_SECTION_PREFIX + "crafting": False})
    assert "crafting" not in overlay.drawer._handle.sections


def test_detached_blueprints_and_order_windows_are_dropped(qapp, tmp_profile):
    from src.utils.sco_layouts import parse_detached
    state = parse_detached(
        '{"tabs": {"blueprints": [1, 2, 300, 400], "order": [1, 2, 300, 400],'
        ' "crafting": [5, 6, 300, 400]}}', set(SECTION_ICONS))
    assert list(state.tabs) == ["crafting"]
