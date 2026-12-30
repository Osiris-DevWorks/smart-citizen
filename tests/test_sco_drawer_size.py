"""Overlay height and Overlay width (5.0.0): how large the docked drawer opens, set on the
Overlay tab or on the drawer's Settings tab, never by dragging the drawer."""
from __future__ import annotations

from dataclasses import replace
from itertools import combinations

import pytest
from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QAbstractScrollArea, QComboBox, QWidget

from src.gui.overlay_tab import OverlayTab
from src.gui.overlay_tab_widgets import ScreenPicture
from src.gui.sco_overlay import (
    CRAFTING_MODES, DRAWER_LEAST_HEIGHT, LAST_TABS, MINERALS, MINERALS_MODES, SAMPLE_SIGNATURE,
    SECTION_ICONS, BlueprintDrawer, DrawerSize, least_panel_width,
)
from src.gui.sco_preview import PictureDrawer
from src.gui.sco_settings import SettingsPage
from src.utils import i18n
from src.utils.blueprint_meta import BlueprintItem
from src.utils.mining_signatures import decode_signature
from src.utils.sco_scan_area import DEFAULT_AREA
from src.utils.settings import AppSettings
from tests.layout_languages import LAYOUT_LANGUAGES
from tests.test_sco_drawer_fits import made, settle, too_wide, windows_font  # noqa: F401 (fixtures)
from tests.test_sco_overlay import _shop_data
from tests.test_uex_commodities import _data

pytestmark = pytest.mark.unit

SIDE, CENTER = "middle_right", "top_center"
# At the center it comes in landscape, which test_sco_landscape.py is about.
UPRIGHT = DrawerSize(center_lies=False)
TABS = QSize(22, 171)


@pytest.fixture(autouse=True)
def _own_settings(tmp_profile, english_ui):
    return tmp_profile


@pytest.fixture
def drawer(qapp):
    widget = BlueprintDrawer()
    widget.show_docked()
    widget.open_section(MINERALS)
    yield widget
    widget.hide()
    widget.deleteLater()


@pytest.fixture
def tab(qapp):
    widget = OverlayTab()
    yield widget
    widget.deleteLater()


# -- the sums ---------------------------------------------------------------------------------

@pytest.mark.parametrize("size, spot, screen, tabs, panel", [
    # As it always opened: a 1440p screen, then a 4K one at 200%, without their taskbars.
    (DrawerSize(), SIDE, QSize(2560, 1392), TABS, QSize(340, 974)),
    (DrawerSize(), "middle_left", QSize(1920, 1032), TABS, QSize(340, 722)),
    (UPRIGHT, CENTER, QSize(1920, 1032), TABS.transposed(), QSize(340, 516)),
    # At 85% that 4K screen has room for all of the Minerals tab's list.
    (DrawerSize(440, side=85, center=50), SIDE, QSize(1920, 1032), TABS, QSize(440, 877)),
    (replace(UPRIGHT, width=440, side=85, center=50), "bottom_center", QSize(1920, 1000),
     TABS.transposed(), QSize(440, 500)),
    # Never shorter than its tabs, nor past the screen with them beside it.
    (DrawerSize(side=40), SIDE, QSize(1920, 1032), QSize(22, 581), QSize(340, 581)),
    (replace(UPRIGHT, center=100), CENTER, QSize(1920, 1032), TABS.transposed(),
     QSize(340, 1010)),
    (DrawerSize(680), "middle_left", QSize(600, 1000), TABS, QSize(578, 700)),
    # Nor too short for a page, where the screen has that much.
    (DrawerSize(280, side=35), SIDE, QSize(2560, 1392), TABS, QSize(280, 487)),
    (DrawerSize(280, side=25), SIDE, QSize(1920, 1032), TABS, QSize(280, DRAWER_LEAST_HEIGHT)),
    (replace(UPRIGHT, width=280, center=25), CENTER, QSize(1920, 1032), TABS.transposed(),
     QSize(280, DRAWER_LEAST_HEIGHT)),
    (DrawerSize(side=25), SIDE, QSize(1920, 300), TABS, QSize(340, 300)),
    (replace(UPRIGHT, center=25), CENTER, QSize(1920, 300), TABS.transposed(), QSize(340, 278)),
    (replace(UPRIGHT, width=680), CENTER, QSize(600, 1000), TABS.transposed(), QSize(600, 500)),
])
def test_how_large_the_panel_is(size, spot, screen, tabs, panel):
    assert size.panel(spot, screen, tabs) == panel


# -- the settings -----------------------------------------------------------------------------

def test_a_side_and_the_center_keep_a_height_each():
    assert DrawerSize.saved() == DrawerSize(340, side=70, center=50)
    AppSettings.set_sco_drawer_height("bottom_left", 90)
    AppSettings.set_sco_drawer_height("bottom_center", 60)
    AppSettings.set_sco_drawer_width(500)
    assert DrawerSize.saved() == DrawerSize(500, side=90, center=60)
    defaults = AppSettings.profile_default_values()
    assert [defaults[key] for key in (
        AppSettings.SCO_DRAWER_WIDTH, AppSettings.SCO_DRAWER_HEIGHT,
        AppSettings.SCO_DRAWER_HEIGHT_CENTER)] == [340, 70, 50]


@pytest.mark.parametrize("stored, height, width", [
    ("83", 85, 280), (10, 25, 280), (451, 100, 460), (9999, 100, 680), ("junk", 50, 340),
    (float("nan"), 50, 340), (float("inf"), 50, 340),
])
def test_a_stored_size_reads_as_one_the_sliders_have(stored, height, width):
    AppSettings.settings().setValue(AppSettings.SCO_DRAWER_HEIGHT_CENTER, stored)
    AppSettings.settings().setValue(AppSettings.SCO_DRAWER_WIDTH, stored)
    assert AppSettings.get_sco_drawer_height(CENTER) == height
    assert AppSettings.get_sco_drawer_width() == width


def test_the_slider_stops_at_each_languages_least_width():
    """One between two steps would leave the slider beside its first stop."""
    least = set(AppSettings.SCO_DRAWER_LEAST_WIDTHS.values())
    stops = range(AppSettings.SCO_DRAWER_WIDTH_MIN, AppSettings.SCO_DRAWER_WIDTH_DEFAULT,
                  AppSettings.SCO_DRAWER_WIDTH_STEP)
    assert min(least) == stops[0] and least <= set(stops)


# -- the drawer -------------------------------------------------------------------------------

def test_an_open_drawer_takes_a_new_size_and_keeps_to_its_edge(drawer):
    screen = drawer.docked_screen().availableGeometry()
    for size in (replace(UPRIGHT, width=440, side=100),
                 replace(UPRIGHT, width=360, side=60, center=80)):
        for position in ("middle_right", "bottom_left", "top_center"):
            drawer.set_open_size(size)
            drawer.set_position(position)
            at = drawer.geometry()
            assert drawer._panel.width() == size.width and screen.contains(at)
            share = size.center if position == CENTER else size.side
            assert drawer._panel.height() == max(
                screen.height() * share // 100, DRAWER_LEAST_HEIGHT)
            # Nothing of it can be dragged to another size.
            assert drawer.minimumSize() == drawer.maximumSize() == at.size()


def test_a_closed_drawer_is_only_its_tabs(drawer):
    drawer.close_drawer()
    before = drawer.geometry()
    drawer.set_open_size(DrawerSize(440, side=100))
    assert drawer.geometry() == before == QRect(before.topLeft(), drawer._handle.size())
    drawer.open_section(MINERALS)
    assert drawer.width() == before.width() + 440


# -- the Overlay tab --------------------------------------------------------------------------

def test_the_overlay_tab_shows_a_drag_as_it_goes_and_saves_it_let_go(tab):
    live, saved = [], []
    tab.drawer_size_changed.connect(live.append)
    tab.options_changed.connect(lambda: saved.append(DrawerSize.saved()))
    controls = tab.size_controls
    for slider, to in ((controls.height, 83), (controls.width, 447)):
        slider.setSliderDown(True)
        slider.setValue(to)                                     # between two steps
        assert not saved or saved[-1] == DrawerSize(side=85)
        slider.setSliderDown(False)
    assert live == [DrawerSize(side=85), DrawerSize(440, side=85)]
    assert saved == [DrawerSize(side=85), DrawerSize(440, side=85)]
    assert (controls.height_value.text(), controls.width_value.text()) == ("85%", "440 px")
    # A key moves it with no drag, so nothing is let go.
    controls.width.triggerAction(controls.width.SliderAction.SliderSingleStepAdd)
    assert saved[-1] == DrawerSize(460, side=85)


def test_the_height_is_the_one_for_where_it_docks(tab):
    AppSettings.set_sco_landscape(CENTER, False)
    tab.size_controls.height.setValue(90)
    tab._on_position_picked(CENTER)
    assert tab.size_controls.height.value() == 50 and tab.size_controls.height_value.text() == "50%"
    tab.size_controls.height.setValue(65)
    tab._on_position_picked(SIDE)
    assert tab.size_controls.height.value() == 90
    assert DrawerSize.saved() == replace(UPRIGHT, side=90, center=65)


@pytest.mark.parametrize("make, announced", [(OverlayTab, "options_changed"),
                                             (SettingsPage, "changed")])
def test_reset_puts_back_what_shows(qapp, make, announced):
    """Both at once, and lit only while there is something to reset. The height for the other
    places it can dock to is not in view, so it stays."""
    AppSettings.set_sco_landscape(CENTER, False)
    place, said = make(), []
    getattr(place, announced).connect(lambda: said.append(DrawerSize.saved()))
    controls = place.size_controls
    assert not controls.reset.isEnabled() and controls.reset.text() == "Reset"
    AppSettings.set_sco_drawer_height(CENTER, 80)
    for slider, value in ((controls.height, 90), (controls.width, 500)):
        slider.setValue(value)
        assert controls.reset.isEnabled()
        controls.reset.click()
        assert said[-1] == replace(UPRIGHT, center=80) and not controls.reset.isEnabled()
        assert (controls.height.value(), controls.width.value()) == (70, 340)
        assert (controls.height_value.text(), controls.width_value.text()) == ("70%", "340 px")
    AppSettings.set_sco_drawer_position(CENTER)
    controls.show_saved()
    controls.reset.click()
    assert said[-1] == UPRIGHT and controls.height.value() == 50
    place.deleteLater()


@pytest.mark.parametrize("by_key", [False, True])
def test_reset_never_leaves_the_keyboard_to_the_hotkey_box(tab, by_key):
    """It greys itself out, and Qt then hands the focus on to what comes next: the box that takes
    the next key pressed as the drawer's hotkey."""
    controls = tab.size_controls
    tab.show()
    tab.activateWindow()
    assert QTest.qWaitForWindowActive(tab)
    controls.width.setValue(500)
    if by_key:
        controls.reset.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(controls.reset, Qt.Key.Key_Space)
        assert controls.height.hasFocus()                       # and Tab goes on from there
    else:
        QTest.mouseClick(controls.reset, Qt.MouseButton.LeftButton)
        assert not controls.height.hasFocus()                   # or the wheel would move it
    assert not controls.reset.isEnabled() and not tab._hotkey_edit.hasFocus()
    tab.hide()


def test_the_picture_has_the_drawer_that_large(qapp):
    """The one drawn by hand and the one a real drawer paints."""
    size = replace(UPRIGHT, width=500, side=90, center=60)
    picture, real = ScreenPicture(), PictureDrawer()
    for position, edge, high in ((SIDE, "right", 972), (CENTER, "top", 648)):
        for picture.real in (None, real):
            picture.show_settings(
                position=position, opacity=70, size="medium", area=DEFAULT_AREA, tabs=(MINERALS,),
                decoder=True, drawer=True, drawer_size=size)
            drawn = picture._real_drawer(edge, 1080).deviceIndependentSize().toSize()
            tabs = round(22 * ScreenPicture.TABS_LARGER)
            whole = QSize(500 + tabs, high) if edge == "right" else QSize(500, high + tabs)
            assert abs(drawn.width() - whole.width()) <= 1 and abs(
                drawn.height() - whole.height()) <= 1
    real.deleteLater()


# -- the drawer's Settings tab ----------------------------------------------------------------

def test_the_drawers_own_sliders_save_once_they_are_let_go(qapp):
    """At once, a drawer at the left edge would take the slider away from the pointer."""
    AppSettings.set_sco_landscape(CENTER, False)
    page, said = SettingsPage(), []
    page.changed.connect(lambda: said.append(DrawerSize.saved()))
    page.size_controls.width.setSliderDown(True)
    page.size_controls.width.setValue(500)
    page.refresh()                                              # must not pull it back
    assert said == [] and page.size_controls.width.value() == 500
    assert page.size_controls.width_value.text() == "500 px"
    page.size_controls.width.setSliderDown(False)
    size = replace(UPRIGHT, width=500)
    assert said == [size]
    AppSettings.set_sco_drawer_position(CENTER)
    page.refresh()
    assert page.size_controls.height.value() == 50 and said == [size]
    page.size_controls.height.setValue(75)
    assert said[1:] == [replace(size, center=75)]
    page.deleteLater()


# -- how small it gets ------------------------------------------------------------------------

def fill(drawer) -> None:
    """Something on every page that is shorter with nothing on it."""
    missions = frozenset({"Retrieve the Stolen Research Data from the Outpost", "Haul cargo"})
    drawer.set_items({name: BlueprintItem(name, missions, "Quantum Drive", "Industrial", "S3", "B")
                      for name in ("Agni", "Norfield")}, {"Agni"})
    drawer._filters_btn.setChecked(True)
    drawer.set_shop_data(_shop_data())
    drawer._section_pages["commodity"].set_data(_data())
    drawer.last_scan.show_scan(SAMPLE_SIGNATURE, decode_signature(SAMPLE_SIGNATURE), False)
    drawer.last_scan.show()


def out_of_place(page) -> list[str]:
    """The parts of *page* that stick out of what holds them, or lie over a neighbor. A list
    scrolls, so what it holds may."""
    found = []
    for holder in (page, *page.findChildren(QWidget)):
        if (not holder.isVisible() or isinstance(holder, (QAbstractScrollArea, QComboBox))
                or isinstance(holder.parentWidget(), QAbstractScrollArea)):
            continue
        room = holder.rect().adjusted(0, 0, 1, 1)
        parts = [part for part in holder.children()
                 if isinstance(part, QWidget) and part.isVisible() and not part.size().isEmpty()]
        found += [f"{type(part).__name__} sticks out" for part in parts
                  if not room.contains(part.geometry())]
        for part, other in combinations(parts, 2):
            both = part.geometry().intersected(other.geometry())
            if min(both.width(), both.height()) > 2:
                found.append(f"{type(part).__name__} lies over {type(other).__name__}")
    return found


@pytest.mark.parametrize("look", ["aegis", "consolidated"])     # with the widest letters
@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_nothing_is_cut_off_as_small_as_it_gets(made, language, look):  # noqa: F811
    drawer = made(language, look)
    drawer.set_open_size(DrawerSize(least_panel_width(), side=25))
    for group in drawer.settings_page.groups:
        group.set_open(True)
    names = (*SECTION_ICONS, *LAST_TABS)
    assert {name: wide for name in names if (wide := too_wide(drawer, name))} == {}
    fill(drawer)
    wrong = {}
    for name in names:
        # All the tabs in a stack are taller than that.
        drawer.set_sections([name] if name in SECTION_ICONS else [])
        if drawer._current != name:
            drawer.open_section(name)
        assert drawer.height() == DRAWER_LEAST_HEIGHT
        for mode in {MINERALS: MINERALS_MODES, "crafting": CRAFTING_MODES}.get(name, (None,)):
            if mode:
                getattr(drawer, f"set_{name}_mode")(mode)
            settle()
            wrong[name, mode] = out_of_place(drawer._section_pages[name])
    assert {where: what for where, what in wrong.items() if what} == {}


def test_a_language_that_needs_more_room_forgets_nothing(tab):
    page = SettingsPage()
    tab.size_controls.width.setValue(280)
    page.refresh()
    assert tab.size_controls.width.value() == page.size_controls.width.value() == 280
    i18n.set_language("spanish")
    for place in (tab, page):
        place.retranslate_ui()
    assert DrawerSize.saved().width == tab.size_controls.width.minimum() == 340
    assert {place.size_controls.width_value.text() for place in (tab, page)} == {"340 px"}
    tab.size_controls.height.setValue(80)                             # saves the height alone
    i18n.set_language("english")
    tab.retranslate_ui()
    assert DrawerSize.saved() == DrawerSize(280, side=80)
    assert tab.size_controls.width_value.text() == "280 px"
    page.deleteLater()


def test_both_places_and_the_drawer_follow_each_other(tmp_path, monkeypatch):
    from tests.gui_window import build_main_window, retire_main_window
    window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        AppSettings.set_sco_option("drawer_settings", True)
        window._ready_sco_overlay()
        window._apply_sco_options()
        tab, drawer = window.overlay_tab, window._sco_overlay.drawer
        page = drawer.settings_page
        tab.size_controls.width.setSliderDown(True)
        tab.size_controls.width.setValue(440)
        assert drawer._open_size == DrawerSize(440) and DrawerSize.saved() == DrawerSize()
        assert page.size_controls.width.value() == 440              # goes with it
        assert page.size_controls.width_value.text() == "440 px"
        tab.size_controls.width.setSliderDown(False)
        assert page.size_controls.width.value() == DrawerSize.saved().width == 440
        page.size_controls.height.setValue(95)
        assert tab.size_controls.height.value() == 95
        assert tab.size_controls.height_value.text() == "95%"
        assert drawer._open_size == DrawerSize(440, side=95)
        tab.size_controls.reset.click()
        assert drawer._open_size == DrawerSize() and page.size_controls.width.value() == 340
        page.size_controls.height.setValue(95)
        tab.size_controls.width.setValue(280)
        i18n.set_language("spanish")
        window.retranslate_ui()
        assert drawer._open_size == DrawerSize(340, side=95)
    finally:
        retire_main_window(window)
