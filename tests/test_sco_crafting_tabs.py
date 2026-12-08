"""The SCO drawer's Crafting tab with its Search and Craft sub-tabs (4.0.0):
the crafting order (once an Order tab of its own) lives under Crafting,
shown while the Overlay tab's Craft switch is on, and the one search box
keeps each sub-tab's own text."""

from __future__ import annotations

import pytest

from src.gui.sco_overlay import (
    CRAFTING_CRAFT,
    CRAFTING_SEARCH,
    SECTION_ICONS,
    BlueprintDrawer,
    ScoOverlay,
)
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
    yield widget
    widget.deleteLater()


def test_order_is_no_drawer_tab_and_craft_starts_off(drawer):
    assert "order" not in SECTION_ICONS
    assert AppSettings.get_sco_option(AppSettings.SCO_CRAFT_ORDER) is False
    assert drawer._crafting_tab_row.isHidden()
    drawer.set_crafting_mode(CRAFTING_CRAFT)      # refused while the switch is off
    assert drawer.crafting_mode == CRAFTING_SEARCH


def test_the_order_lives_under_crafting(drawer):
    page = drawer._section_pages["crafting"]
    assert drawer._order in page.findChildren(type(drawer._order))
    assert drawer._order.search.isHidden()        # the page's own box feeds it


def test_craft_switch_shows_the_sub_tabs(drawer):
    drawer.set_craft_order(True)
    assert not drawer._crafting_tab_row.isHidden()
    assert drawer._crafting_tabs[CRAFTING_SEARCH].isChecked()
    assert drawer._crafting_tabs[CRAFTING_SEARCH].text() == tr("sco.crafting_tab_search")
    drawer._crafting_tabs[CRAFTING_CRAFT].click()
    assert drawer.crafting_mode == CRAFTING_CRAFT
    assert drawer._crafting_stack.currentWidget() is drawer._order
    assert drawer._crafting_tabs[CRAFTING_CRAFT].isChecked()
    assert not drawer._crafting_tabs[CRAFTING_SEARCH].isChecked()
    assert drawer._crafting_search.placeholderText() == tr("sco.order_search_placeholder")
    # Off again: back to Search, and the tabs go.
    drawer.set_craft_order(False)
    assert drawer.crafting_mode == CRAFTING_SEARCH
    assert drawer._crafting_tab_row.isHidden()
    assert drawer._crafting_search.placeholderText() == tr("sco.crafting_search_placeholder")


def test_each_sub_tab_keeps_its_own_text(drawer):
    drawer.set_craft_order(True)
    drawer._crafting_search.setText("beryl")
    assert drawer._crafting_tree.topLevelItemCount() == 1
    drawer.set_crafting_mode(CRAFTING_CRAFT)
    assert drawer._crafting_search.text() == ""
    drawer._crafting_search.setText("rifle")
    # The box searches the order's blueprints on Craft.
    assert drawer._order.search.text() == "rifle"
    assert not drawer._order._results.isHidden()
    drawer.set_crafting_mode(CRAFTING_SEARCH)
    assert drawer._crafting_search.text() == "beryl"
    assert drawer._crafting_tree.topLevelItemCount() == 1
    assert drawer._order.search.text() == "rifle"   # kept for Craft
    drawer.set_crafting_mode(CRAFTING_CRAFT)
    assert drawer._crafting_search.text() == "rifle"


def test_sub_tabs_wear_the_inverted_selected_style(drawer):
    style = drawer._panel.styleSheet()
    assert "QPushButton#scoSubTab:checked" in style
    assert f"background: {drawer._colors.accent}; color: {drawer._colors.background}" in style


def test_the_overlay_follows_the_craft_switch(qapp, tmp_profile):
    overlay = ScoOverlay()
    overlay.set_options({AppSettings.SCO_CRAFT_ORDER: True})
    assert not overlay.drawer._crafting_tab_row.isHidden()
    overlay.set_options({})
    assert overlay.drawer._crafting_tab_row.isHidden()


def test_a_detached_order_window_is_dropped(qapp, tmp_profile):
    from src.utils.sco_layouts import parse_detached
    state = parse_detached('{"tabs": {"order": [1, 2, 300, 400], "crafting": [5, 6, 300, 400]}}',
                           set(SECTION_ICONS))
    assert list(state.tabs) == ["crafting"]
