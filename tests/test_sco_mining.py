"""The SCO drawer's Minerals > Resolver sub-tab (5.0.0, ``src/gui/sco_mining.py``),
offscreen with settings in ``tmp_profile``: the verdict, the heads to fire,
the loadout picker, the ship from the telemetry and the saved state."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui.sco_mining import BreakSection, parse_number  # noqa: E402
from src.utils import mining_break as mb  # noqa: E402
from src.utils.i18n import tr  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.test_mining_break import BASE_INI  # noqa: E402

pytestmark = [pytest.mark.unit]

RIEGER = "item_Mining_Modules_Passive_Rieger_MK3"
SABIR = "item_Mining_Gadget_Gadget4"


@pytest.fixture
def parts(tmp_path):
    path = tmp_path / "base.ini"
    path.write_text(BASE_INI, encoding="utf-8")
    return mb.read_mining_parts(path)


@pytest.fixture
def section(qapp, tmp_profile, english_ui, parts):
    widget = BreakSection()
    widget.set_parts(parts)
    widget.resize(360, 600)
    widget.show()
    yield widget
    widget.deleteLater()


def _type_rock(section, mass, resistance):
    section._fields["mass"].setText(str(mass))
    section._fields["resistance"].setText(str(resistance))


def test_parse_number_takes_separators_and_a_percent():
    assert parse_number("12,345") == 12345
    assert parse_number("23%") == 23
    assert parse_number(" 1 200.5 ") == 1200.5
    assert parse_number("") is None and parse_number("-") is None


def test_no_rock_asks_for_one_and_no_parts_says_what_to_do(qapp, tmp_profile, english_ui):
    widget = BreakSection()
    assert widget._verdict.text() == tr("sco.break_no_parts")
    widget.deleteLater()


def test_the_prospector_breaks_a_small_rock_and_not_a_big_one(section):
    assert section.ship().class_name == mb.DEFAULT_SHIP
    assert section._verdict.text() == tr("sco.break_type_rock")
    assert section._bar.isHidden()
    # Arbor MH1: 1890 power, +25% resistance.
    _type_rock(section, 5000, 20)        # 1000 / 0.75 = 1333 needed
    assert section._verdict.text() == tr("sco.break_breaks")
    assert not section._bar.isHidden()
    assert section._heads[0][0].needed
    _type_rock(section, 20000, 20)       # 5333 needed
    assert section._verdict.text() == tr("sco.break_cannot")
    assert not section._heads[0][0].needed
    assert section._hint.text() == tr("sco.break_cannot_hint")


def test_a_gadget_lowers_the_power_needed(section):
    _type_rock(section, 7000, 40)        # 1400 / 0.5 = 2800 needed
    assert section.plan().breaks is False
    section._gadget.setCurrentIndex(section._gadget.findData(SABIR))
    assert section.plan().breaks is True  # 1400 / 0.75 = 1867, 1890 there
    assert AppSettings.get_sco_mining()["gadget"] == SABIR


def test_the_mole_fires_only_the_heads_it_needs(section):
    section._ship_pick.setCurrentIndex(section._ship_pick.findData("ARGO_MOLE"))
    assert section.ship().class_name == "ARGO_MOLE"
    assert len(section._heads) == 3
    # One MH2 head: 2400 against 3000 x 0.2 / (1 - 0.25) = 800.
    _type_rock(section, 3000, 20)
    plan = section.plan()
    assert plan.breaks and len(plan.heads) == 1
    assert section._verdict.text() == tr("sco.break_breaks_heads", n=1, total=3)
    assert [icon.needed for icon, _ in section._heads].count(True) == 1
    # Too big for all three: 7200 against 40,000 x 0.2 = 8000+.
    _type_rock(section, 40000, 0)
    assert section._verdict.text() == tr("sco.break_cannot")
    assert not any(icon.needed for icon, _ in section._heads)


def test_a_too_resistant_rock_says_so(section):
    _type_rock(section, 1000, 90)        # 0.9 x 1.25 >= 1
    assert section._hint.text() == tr("sco.break_too_resistant")


def test_picked_modules_count_and_are_kept_per_ship(section):
    _type_rock(section, 9000, 0)         # 1800 needed, 1890 there
    assert section.plan().breaks
    _type_rock(section, 11000, 0)        # 2200 needed
    assert not section.plan().breaks
    laser_box, module_boxes = section._pick_widgets[0]
    assert len(module_boxes) == 1        # the MH1's one slot
    module_boxes[0].setCurrentIndex(module_boxes[0].findData(RIEGER))
    assert section.plan().breaks         # 1890 x 1.25 = 2362
    assert section.is_own_loadout()
    saved = AppSettings.get_sco_mining()["loadouts"][mb.DEFAULT_SHIP]
    assert saved[0]["modules"] == [RIEGER]
    # Another section reads it back.
    again = BreakSection()
    again.set_parts(section._parts)
    assert again.loadout() == saved
    again.deleteLater()
    section._stock_btn.click()
    assert not section.is_own_loadout()
    assert section.loadout() == mb.fit_loadout(section.ship(), None, section._parts)


def test_a_new_laser_fits_its_module_slots(section):
    section._ship_pick.setCurrentIndex(section._ship_pick.findData("MISC_Prospector"))
    laser_box, _ = section._pick_widgets[0]
    laser_box.setCurrentIndex(laser_box.findData(mb.STOCK_PITMAN))
    _, module_boxes = section._pick_widgets[0]
    assert len(module_boxes) == 2


def test_only_the_golems_laser_cannot_be_picked(section):
    for ship, lasers in (("GAMA_Hyun", 2), ("DRAK_Golem", 1), ("MISC_Prospector", 2)):
        section._ship_pick.setCurrentIndex(section._ship_pick.findData(ship))
        assert section.ship().class_name == ship
        (laser_box, module_boxes), = section._pick_widgets
        assert laser_box.count() == lasers and laser_box.isEnabled() == (lasers > 1)
        assert module_boxes and all(box.isEnabled() for box in module_boxes)


def test_active_modules_count_only_while_ticked(section):
    _, module_boxes = section._pick_widgets[0]
    module_boxes[0].setCurrentIndex(module_boxes[0].findData("item_Mining_Consumable_Brandt"))
    _type_rock(section, 12000, 0)        # 2400 needed; 1890 x 1.35 = 2551
    assert section.plan().breaks
    section._active_on.setChecked(False)
    assert not section.plan().breaks
    assert AppSettings.get_sco_mining()["active_on"] is False


def test_the_ship_from_the_telemetry_wins_while_flying_it(section):
    section.set_vehicle("ARGO_MOLE_Carbon_Edition")
    assert section.ship().class_name == "ARGO_MOLE"
    assert not section._ship_pick.isEnabled()
    assert tr("sco.break_from_telemetry") in section._loadout_label.text()
    section.set_vehicle("AEGS_Gladius")
    assert section.ship().class_name == mb.DEFAULT_SHIP
    assert section._ship_pick.isEnabled()


def test_the_rock_is_kept_and_nothing_but_the_boxes_takes_the_keyboard(section):
    _type_rock(section, 4321, 12)
    assert AppSettings.get_sco_mining()["rock"]["mass"] == "4321"
    from PyQt6.QtWidgets import QWidget

    from src.gui.sco_overlay import DrawerSearch
    takers = [w for w in section.findChildren(QWidget)
              if w.focusPolicy() != Qt.FocusPolicy.NoFocus and not isinstance(w, DrawerSearch)]
    assert takers == []


def test_the_drawer_has_scan_and_break_under_minerals(qapp, tmp_profile, english_ui, parts):
    from src.gui.sco_overlay import (
        MINERALS_BREAK, MINERALS_SCAN, BlueprintDrawer, OverlayColors,
    )
    drawer = BlueprintDrawer(OverlayColors.from_theme())
    try:
        assert drawer.minerals_mode == MINERALS_SCAN
        drawer.set_minerals_mode(MINERALS_BREAK)
        assert drawer._minerals_stack.currentWidget() is drawer.break_section
        assert drawer._minerals_tabs[MINERALS_BREAK].isChecked()
        assert drawer._minerals_tabs[MINERALS_BREAK].text() == tr("sco.minerals_tab_break")
        drawer.set_mining_parts(parts)
        assert drawer.break_section._parts is parts
    finally:
        drawer.deleteLater()


# -- the loadout saved in Battlestations (5.0.0) -------------------------------

HELIX = mb.STOCK_PITMAN           # another size 1 laser


def test_a_battlestations_loadout_beats_stock_and_own_picks_beat_it(section, parts):
    assert section.loadout()[0]["laser"] == mb.STOCK_S1_ARBOR
    section.set_battlestations_loadout("MISC_Prospector", [{"laser": HELIX, "modules": []}])
    assert section.loadout()[0]["laser"] == HELIX
    assert tr("sco.break_battlestations_loadout") in section._loadout_label.text()
    assert section._stock_btn.text() == tr("sco.break_use_battlestations")
    section._set_loadout([{"laser": mb.STOCK_S1_ARBOR, "modules": []}])
    assert section.loadout()[0]["laser"] == mb.STOCK_S1_ARBOR        # own picks first
    section._use_stock()                                             # back to Battlestations'
    assert section.loadout()[0]["laser"] == HELIX
    section.clear_battlestations()
    assert section.loadout()[0]["laser"] == mb.STOCK_S1_ARBOR
    assert section._stock_btn.text() == tr("sco.break_use_stock")


def test_it_says_which_hull_it_shows_the_variant_included(section):
    shown = []
    section.ship_shown.connect(shown.append)
    section.set_vehicle("ARGO_MOLE_Carbon_Edition")
    assert shown == ["ARGO_MOLE_Carbon_Edition"]
    assert section.shown_hull() == "ARGO_MOLE_Carbon_Edition"
    section.set_battlestations_loadout("ARGO_MOLE_Carbon_Edition", None)    # no error
    section.set_battlestations_loadout("RSI_Aurora", [{"laser": "x"}])      # no mining ship
    assert section.loadout()[0]["laser"] == mb.STOCK_S2_ARBOR
