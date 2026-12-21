"""The Blueprint Tracker tab's category filters in the SCO drawer's
Blueprints list (#653): Mission, Type, Class, Size and Grade behind a
Filters button, working with the search box and Owned only, and the shared
filter helpers in ``blueprint_meta``."""

from __future__ import annotations

import pytest

from src.gui.sco_overlay import BlueprintDrawer
from src.utils.blueprint_meta import (
    FACET_ATTRS,
    BlueprintItem,
    filter_choices,
    passes_filters,
)
from src.utils.i18n import tr
from src.utils.mining_catalog import CraftingIndex

pytestmark = [pytest.mark.unit]

META = {
    "Bracer": BlueprintItem("Bracer", frozenset({"Bounty"}), "Shield", "Military", "1", "A"),
    "FR-66": BlueprintItem("FR-66", frozenset({"Bounty", "Salvage"}), "Shield", "Civilian",
                           "2", "B"),
    "Glacier": BlueprintItem("Glacier", frozenset({"Salvage"}), "Cooler", "Military", "1", "C"),
    "P8-AR": BlueprintItem("P8-AR", frozenset({"Bounty"}), "FPS Weapon"),
    "Odd": BlueprintItem("Odd", frozenset(), "Other", None, "10"),
}


@pytest.fixture
def drawer(qapp, tmp_profile):
    widget = BlueprintDrawer()
    widget.set_catalog({}, CraftingIndex())
    widget.set_items(META, {"Glacier"})
    yield widget
    widget.deleteLater()


def _shown(drawer):
    return [drawer._list.item(i).data(256) for i in range(drawer._list.count())]


def _pick(drawer, name, value):
    combo = drawer._filter_combos[name]
    combo.setCurrentIndex(combo.findData(value))


def test_filter_choices_sorted_other_last_size_numeric():
    missions, facets = filter_choices(META)
    assert missions == ["Bounty", "Salvage"]
    assert facets["type"] == ["Cooler", "FPS Weapon", "Shield", "Other"]
    assert facets["size"] == ["1", "2", "10"]
    assert facets["cls"] == ["Civilian", "Military"]
    assert set(facets) == set(FACET_ATTRS)


def test_passes_filters_hides_items_without_the_value():
    item = META["P8-AR"]
    assert passes_filters(item, None, {"type": None, "size": None})
    assert not passes_filters(item, None, {"size": "1"})
    assert not passes_filters(item, "Salvage", {})
    assert passes_filters(item, "Bounty", {"type": "FPS Weapon"})
    assert not passes_filters(None, "Bounty", {})
    assert passes_filters(None, None, {"type": None})


def test_filters_closed_at_first_all_any(drawer):
    assert not drawer._filters_btn.isChecked()
    assert drawer._filters_box.isHidden()
    assert not drawer._filters_btn.isHidden()
    assert drawer._filters_btn.text().startswith(tr("sco.drawer_filters"))
    assert drawer.filter_picks() == {}
    assert _shown(drawer) == sorted(META, key=str.lower)
    for combo in drawer._filter_combos.values():
        assert combo.itemText(0) == tr("enhancements.blueprints_facet_any")


def test_button_opens_and_closes_the_dropdowns(drawer):
    drawer._filters_btn.click()
    assert not drawer._filters_box.isHidden()
    drawer._filters_btn.click()
    assert drawer._filters_box.isHidden()


def test_facets_narrow_the_list_and_count_on_the_button(drawer):
    drawer._filters_btn.click()
    _pick(drawer, "type", "Shield")
    assert _shown(drawer) == ["Bracer", "FR-66"]
    _pick(drawer, "size", "1")
    assert _shown(drawer) == ["Bracer"]
    assert drawer._filters_btn.property("active") is True
    drawer._filters_btn.click()  # Closed, the count stays on the button.
    assert drawer._filters_btn.text().startswith(tr("sco.drawer_filters_count", count=2))
    _pick(drawer, "type", None)
    _pick(drawer, "size", None)
    assert drawer._filters_btn.property("active") is False
    assert len(_shown(drawer)) == len(META)


def test_mission_filter(drawer):
    _pick(drawer, "mission", "Salvage")
    assert _shown(drawer) == ["FR-66", "Glacier"]


def test_filters_work_with_search_and_owned_only(drawer):
    _pick(drawer, "cls", "Military")
    assert _shown(drawer) == ["Bracer", "Glacier"]
    drawer._owned_only.setChecked(True)
    assert _shown(drawer) == ["Glacier"]
    drawer._owned_only.setChecked(False)
    drawer._search.setText("brac")
    assert _shown(drawer) == ["Bracer"]
    # The summary still counts every blueprint.
    assert drawer._summary.text() == tr("sco.drawer_summary", owned=1, total=len(META))


def test_a_reload_keeps_a_pick_still_there(drawer):
    _pick(drawer, "type", "Cooler")
    drawer.set_items(META, set())
    assert drawer.filter_picks() == {"type": "Cooler"}
    drawer.set_items({"Bracer": META["Bracer"]}, set())
    assert drawer.filter_picks() == {}
    assert _shown(drawer) == ["Bracer"]


def test_no_filters_button_without_blueprints(qapp, tmp_profile):
    widget = BlueprintDrawer()
    widget._filters_btn.setChecked(True)
    widget.set_items({}, set())
    assert widget._filters_btn.isHidden() and widget._filters_box.isHidden()
    widget.deleteLater()


def test_a_new_drawer_starts_at_any(qapp, tmp_profile):
    first = BlueprintDrawer()
    first.set_items(META, set())
    _pick(first, "grade", "A")
    second = BlueprintDrawer()
    second.set_items(META, set())
    assert second.filter_picks() == {}
    first.deleteLater()
    second.deleteLater()
