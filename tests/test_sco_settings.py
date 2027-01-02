"""The drawer's Settings tab (5.0.0): the overlay's settings in game."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QCheckBox, QComboBox, QSlider, QStyle, QStyleOptionSlider

from src.gui.overlay_tab import (
    CONTROLS_SWITCH, DRAWER_SECTION_PREFIX, SETTINGS_SWITCH, OverlayTab,
)
from src.gui.safe_citizen_tab import SafeCitizenTab
from src.gui.sco_cockpit import PAGES
from src.gui.sco_overlay import (
    COCKPIT_FOR, LAYOUTS_TAB, SECTION_ICONS, SETTINGS_TAB, BlueprintDrawer, ScoOverlay,
)
from src.gui.sco_settings import SettingsPage
from src.utils import i18n
from src.utils import safe_citizen as sc
from src.utils.sco_scan_area import DEFAULT_AREA, ScanArea
from src.utils.settings import AppSettings
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

SHIP = DRAWER_SECTION_PREFIX + "ship"


@pytest.fixture
def page(qapp, english_ui, tmp_profile):
    made = SettingsPage()
    yield made
    made.deleteLater()


@pytest.fixture
def heard(page):
    """What the page announces, in turn."""
    said = []
    page.changed.connect(lambda: said.append("changed"))
    page.safe_citizen_changed.connect(lambda: said.append("safe"))
    page.voice_test_requested.connect(lambda: said.append("test line"))
    page.opacity_moved.connect(said.append)
    return said


# -- its place in the drawer ------------------------------------------------------------------

def test_it_is_off_by_default_and_the_last_tab(qapp, tmp_profile):
    assert not AppSettings.get_sco_option(SETTINGS_SWITCH)
    drawer = BlueprintDrawer()
    assert SETTINGS_TAB not in drawer._handle.sections
    # Off, it costs nothing: its page would slow each change of the theme down.
    assert drawer.settings_page is None
    drawer.set_show_settings(True)
    assert drawer.settings_page.voice.focusPolicy() == Qt.FocusPolicy.NoFocus       # as #523
    assert drawer._handle.sections[-2:] == [LAYOUTS_TAB, SETTINGS_TAB]
    drawer.open_section(SETTINGS_TAB)
    assert drawer._sections.currentWidget() is drawer.settings_page
    drawer.set_show_settings(False)
    assert SETTINGS_TAB not in drawer._handle.sections and not drawer.is_open()


def test_it_never_leaves_the_drawer_nor_reaches_a_tablet(qapp, tmp_profile):
    """Anyone on the network can open the tablet's page."""
    drawer = BlueprintDrawer()
    drawer.set_show_settings(True)
    assert SETTINGS_TAB not in drawer._handle.draggable
    assert SETTINGS_TAB not in (*drawer.tablet_pages(), *drawer.cockpit_pages())


def test_with_every_other_tab_off_the_drawer_stays(qapp, tmp_profile):
    """Switched off in game, they can be switched on again there."""
    overlay = ScoOverlay()
    off = {DRAWER_SECTION_PREFIX + name: False for name in (*SECTION_ICONS, LAYOUTS_TAB)}
    overlay.start()
    try:
        overlay.set_options({**off, SETTINGS_SWITCH: True})
        assert overlay.drawer.isVisible() and overlay.drawer._handle.sections == [SETTINGS_TAB]
        overlay.set_options({**off, SETTINGS_SWITCH: False})
        assert not overlay.drawer.isVisible()
    finally:
        overlay.stop()


# -- a change there ---------------------------------------------------------------------------

def test_every_switch_it_has_saves_and_says_so(page, heard):
    # What would take the tab away is not on it.
    assert set(AppSettings.SCO_OPTION_SETTING) - set(page.switches) == {
        AppSettings.SCO_DRAWER, SETTINGS_SWITCH}
    for name, tick in page.switches.items():
        before = AppSettings.get_sco_option(name)
        tick.setChecked(not tick.isChecked())
        if name != CONTROLS_SWITCH and name.removeprefix(DRAWER_SECTION_PREFIX) not in PAGES:
            assert AppSettings.get_sco_option(name) is not before, name
    assert heard == ["changed"] * len(page.switches)


def test_a_switch_has_one_name(page):
    """The Overlay tab's, in each language. The drawer's tab it turns on has it too."""
    tab = OverlayTab()
    for code in LAYOUT_LANGUAGES:
        i18n.set_language(code)
        page.retranslate_ui()
        tab.retranslate_ui()
        for name, tick in page.switches.items():
            assert tick.text() == tab._checks[name].text() != "", (code, name)
        for name in (*SECTION_ICONS, LAYOUTS_TAB, SETTINGS_TAB):
            on = tab._checks[DRAWER_SECTION_PREFIX + name].text()
            assert i18n.tr(f"sco.section_{name}") == on, (code, name)
        if code == "english":
            assert page.switches[SHIP].text() == "Ship Telemetry"
    tab.deleteLater()


def test_appearance_is_the_last_section(page):
    assert [group.title_key for group in page.groups] == [
        "overlay.shows_group", "overlay.alerts_group", "tabs.safe_citizen",
        "config.appearance_group"]


@pytest.mark.parametrize("name, choice, saved", [
    ("result_place", "both", AppSettings.get_sco_result_place),
    ("sound", "voice_uk_male", AppSettings.get_sco_alert_sound),
    ("theme", "drake", AppSettings.get_sco_theme),
    ("theme_not_in_ship", "odw", AppSettings.get_sco_theme_not_in_ship),
    ("drawer_position", "top_left", AppSettings.get_sco_drawer_position),
    ("label_size", "large", AppSettings.get_sco_label_size),
])
def test_every_list_saves_its_choice(page, heard, name, choice, saved):
    picker = page.pickers[name]
    picker.setCurrentIndex(picker.findData(choice))
    assert saved() == choice and heard == ["changed"]


@pytest.mark.parametrize("name, saved", [
    ("advanced_telemetry", AppSettings.get_sco_advanced_telemetry),
    ("theme_follow_ship", AppSettings.get_sco_theme_follow_ship),
    ("scale_with_window", AppSettings.get_sco_scale_with_window),
    ("landscape", AppSettings.get_sco_landscape),
])
def test_every_other_tick_saves(page, heard, name, saved):
    page.ticks[name].setChecked(True)
    assert saved() and heard == ["changed"]


def test_transparency_shows_as_it_moves_and_saves_when_let_go(page, heard):
    page.transparency.setSliderDown(True)
    page.transparency.set_opacity(45)
    assert heard == [45] and AppSettings.get_sco_panel_opacity() == 70
    page.refresh()                                                    # must not pull it back
    assert page.transparency.opacity() == 45 and page._percent.text() == "55%"
    page.transparency.setSliderDown(False)                            # sends sliderReleased
    assert AppSettings.get_sco_panel_opacity() == 45 and heard == [45, "changed"]


def test_no_setting_of_the_overlay_tab_is_forgotten(page):
    """A new one there goes on this tab too, or among those left off on purpose. Each one here
    shows there once it is changed."""
    AppSettings.set_sco_drawer_position("top_left")             # Landscape is for there
    tab = OverlayTab()
    lists = {"result_place": tab._result_place_combo, "sound": tab._sound_combo,
             "label_size": tab._size_combo, "theme": tab._theme_combo,
             "theme_not_in_ship": tab._not_in_ship_combo}
    ticks = {"advanced_telemetry": tab._advanced, "theme_follow_ship": tab._follow_ship,
             "scale_with_window": tab._scale_with_window, "landscape": tab._landscape}
    # The position is picked on the picture there, and the voice on the Safe Citizen tab.
    assert set(page.pickers) == {*lists, "drawer_position", "voice"} and set(page.ticks) == {*ticks}
    for name, there in lists.items():
        page.pickers[name].setCurrentIndex(page.pickers[name].count() - 1)
        tab.refresh_settings()
        assert there.currentData() == page.pickers[name].currentData(), name
    for name, there in (*ticks.items(), *((n, tab._checks[n]) for n in page.switches)):
        on = not there.isChecked()
        {**page.ticks, **page.switches}[name].setChecked(not on)
        {**page.ticks, **page.switches}[name].setChecked(on)
        tab.refresh_settings()
        assert there.isChecked() is on, name
    page.refresh()
    size, there = page.size_controls, tab.size_controls
    sliders = {size.height: there.height, size.width: there.width,
               page.transparency: tab._transparency_slider}
    for slider, there in sliders.items():
        slider.setValue(slider.maximum())
        tab.refresh_settings()
        assert there.value() == slider.maximum()
    left_off = {
        tab._read_telemetry,                                        # the game has to restart
        tab._game_controls, *tab.tablet_box.findChildren(QCheckBox),    # they give access
        tab._checks[AppSettings.SCO_DRAWER], tab._checks[SETTINGS_SWITCH],  # the tab would go
        tab._screen_combo,                          # a monitor the player may not reach
        tab._start_when,                            # nothing to change once it runs
        *tab._places.values(), tab._arrange_screen_combo, tab._arrange_mode_combo}  # Layouts has it
    here = {*lists.values(), *ticks.values(), *(tab._checks[name] for name in page.switches),
            *sliders.values()}
    controls = {made for kind in (QCheckBox, QComboBox, QSlider) for made in tab.findChildren(kind)}
    assert [made.toolTip() or type(made).__name__ for made in controls - here - left_off] == []


def test_safe_citizens_settings_save(page, heard):
    page.alerts[sc.FUEL].setChecked(False)
    page.voice.setCurrentIndex(page.voice.findData("us_male"))
    page.safe_citizen_on.setChecked(False)
    assert not AppSettings.get_safe_citizen_alert_on(sc.FUEL)
    assert AppSettings.get_safe_citizen_voice() == "us_male"
    assert not AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON)
    assert heard == ["safe"] * 3
    assert not page.voice.isEnabled() and not page.alerts[sc.HULL].isEnabled()


@pytest.mark.parametrize("here", [True, False], ids=["the drawer", "the Safe Citizen tab"])
def test_volume_plays_the_test_line_once_let_go(page, here):
    """After a click on its bar too, where Qt says nothing of a slider let go."""
    tab, said = SafeCitizenTab(), []
    place, number = (page, page._volume_percent) if here else (tab, tab.volume_value)
    slider = place.volume
    place.voice_test_requested.connect(lambda: said.append(slider.value()))
    slider.resize(100, 24)
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    bar, handle = (
        slider.style().subControlRect(QStyle.ComplexControl.CC_Slider, option, part, slider)
        for part in (QStyle.SubControl.SC_SliderGroove, QStyle.SubControl.SC_SliderHandle))
    at = QPoint(bar.left() + 10, bar.center().y())
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=at)
    assert slider.value() < 100 and said == []
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=at)
    assert said == [AppSettings.get_safe_citizen_volume()] == [slider.value()]
    slider.setValue(100)
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=handle.center())
    slider.setSliderPosition(33)                                      # a drag, between two steps
    assert slider.value() == AppSettings.get_safe_citizen_volume() == 35 and len(said) == 1
    assert number.text() == "35%"
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=at)
    assert len(said) == 2
    tab.deleteLater()


def test_volume_is_greyed_out_while_nothing_speaks(page, heard):
    page.volume.setValue(33)                                          # between two steps
    assert heard == ["safe"] and AppSettings.get_safe_citizen_volume() == 35
    page.voice.setCurrentIndex(page.voice.findData(sc.VOICE_NONE))
    assert not page.volume.isEnabled() and page.voice.isEnabled()
    page.voice.setCurrentIndex(0)
    assert page.volume.isEnabled()
    page.safe_citizen_on.setChecked(False)
    assert not page.volume.isEnabled()


def test_no_setting_of_the_safe_citizen_tab_is_forgotten(page):
    """A new one there goes on this tab too, or among those left off on purpose."""
    tab = SafeCitizenTab()
    here = {tab.voice, tab.volume, *(tab._ticks[f"alert_{alert}"] for alert in page.alerts)}
    left_off = {
        # How an escape goes, and how often and when an alert speaks: set up before a flight.
        *(tab._ticks[name] for name in ("watch", "tablet_steps", "screen_keys", "advisor")),
        tab.advisor_time, *tab._repeats.values(), *tab._levels.values(),
        *tab._stage_ticks.values()}
    controls = {made for kind in (QCheckBox, QComboBox, QSlider) for made in tab.findChildren(kind)}
    assert [type(made).__name__ for made in controls - here - left_off] == []
    assert here <= controls
    tab.deleteLater()


def test_showing_what_is_saved_announces_nothing(page, heard):
    """Or a change made on the Overlay tab would come back from here."""
    for name in ("alert_sound", SETTINGS_SWITCH, DRAWER_SECTION_PREFIX + "finder"):
        AppSettings.set_sco_option(name, True)
    AppSettings.set_sco_theme("rsi")
    AppSettings.set_sco_panel_opacity(35)
    AppSettings.set_safe_citizen_alert_on(sc.HULL, False)
    page.refresh()
    assert heard == [] and page.switches["alert_sound"].isChecked()
    assert page.pickers["theme"].currentData() == "rsi" and page.transparency.opacity() == 35


# -- how things stand -------------------------------------------------------------------------

def test_a_tab_that_needs_telemetry_can_be_turned_off_but_not_on(page):
    tick, note = page.switches[SHIP], page.notes[SHIP]
    assert not tick.isEnabled() and note.text() == "Requires game telemetry"
    assert not page.ticks["advanced_telemetry"].isEnabled()
    AppSettings.set_sco_option(SHIP, True)
    page.refresh()
    assert tick.isEnabled() and tick.isChecked()
    AppSettings.set_sco_read_telemetry(True)
    AppSettings.set_sco_option(SHIP, False)
    page.refresh()
    assert tick.isEnabled() and note.isHidden()
    assert page.notes[CONTROLS_SWITCH].text() == "Requires game controls"


def test_the_tablet_tabs_take_the_place_of_the_tabs_they_replace(page):
    def there(names):
        return {not page.switches[DRAWER_SECTION_PREFIX + name].parentWidget().isHidden()
                for name in names}

    AppSettings.set_sco_read_telemetry(True)
    page.refresh()
    assert there(COCKPIT_FOR) == {True} and there(PAGES) == {False}
    page.ticks["advanced_telemetry"].setChecked(True)
    assert there(COCKPIT_FOR) == {False} and there(PAGES) == {True}


def test_what_does_nothing_now_is_greyed_out(page):
    page.switches[AppSettings.SCO_SCAN_DECODER].setChecked(False)
    for widget in (page.set_area_btn, page.reset_area_btn, page.pickers["result_place"],
                   page.pickers["label_size"], page.switches["alert_glow"]):
        assert not widget.isEnabled()
    page.switches[AppSettings.SCO_SCAN_DECODER].setChecked(True)
    assert page.set_area_btn.isEnabled() and not page.reset_area_btn.isEnabled()
    AppSettings.set_sco_scan_area(ScanArea(.1, .1, .2, .1))
    page.refresh()
    assert page.reset_area_btn.isEnabled()
    page.switches[DRAWER_SECTION_PREFIX + "crafting"].setChecked(False)
    assert not page.switches[AppSettings.SCO_ITEM_TAGS].isEnabled()


# -- the main window between it and the other tabs --------------------------------------------

@pytest.fixture
def window(tmp_path, monkeypatch, english_ui):
    from tests.gui_window import build_main_window, retire_main_window
    made = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    made.overlay_tab._checks[SETTINGS_SWITCH].setChecked(True)
    made._ready_sco_overlay()
    made._apply_sco_options()
    yield made
    retire_main_window(made)


def test_it_and_the_other_tabs_follow_each_other(window):
    overlay, tab, safe = window._sco_overlay, window.overlay_tab, window.safe_citizen_tab
    page, finder = overlay.drawer.settings_page, DRAWER_SECTION_PREFIX + "finder"
    page.switches[finder].setChecked(True)
    page.pickers["theme"].setCurrentIndex(page.pickers["theme"].findData("rsi"))
    page.pickers["label_size"].setCurrentIndex(0)
    page.ticks["scale_with_window"].setChecked(True)
    page.transparency.set_opacity(50)
    assert "finder" in overlay.drawer._handle.sections and overlay.theme_shown() == "rsi"
    assert overlay.drawer.scale_with_window
    assert tab._checks[finder].isChecked() and tab._theme_combo.currentData() == "rsi"
    assert tab._size_combo.currentData() == "small" and tab._scale_with_window.isChecked()
    assert tab._transparency_slider.opacity() == 50
    page.alerts[sc.HULL].setChecked(False)
    page.voice.setCurrentIndex(page.voice.findData("us_female"))
    assert not safe._ticks["alert_hull"].isChecked() and safe.voice.currentData() == "us_female"
    assert window._safe_citizen.player.voice == "us_female"
    page.volume.setValue(40)
    assert safe.volume.value() == 40 and safe.volume_value.text() == "40%"
    # And the other way.
    tab._checks[finder].setChecked(False)
    assert not page.switches[finder].isChecked()
    safe._ticks["alert_hull"].setChecked(True)
    assert page.alerts[sc.HULL].isChecked()
    safe.volume.setValue(70)
    assert page.volume.value() == 70 and page._volume_percent.text() == "70%"


def test_safe_citizens_section_goes_with_its_feature(window, monkeypatch):
    page, said = window._sco_overlay.drawer.settings_page, []
    page.alerts[sc.HULL].setChecked(False)
    window.config_tab.features_box.ticks[AppSettings.FEATURE_SAFE_CITIZEN].setChecked(False)
    assert page.safe_citizen_group.isHidden()
    window.config_tab.features_box.ticks[AppSettings.FEATURE_SAFE_CITIZEN].setChecked(True)
    assert not page.safe_citizen_group.isHidden() and not page.alerts[sc.HULL].isChecked()
    # And what letting go of Volume asks for.
    monkeypatch.setattr(window._safe_citizen.player, "say",
                        lambda line, *_, **__: said.append(line))
    page.volume.let_go.emit()
    assert len(said) == 1 and said[0].endswith(".test")


def test_the_drawer_follows_transparency_while_it_is_dragged(window):
    drawer = window._sco_overlay.drawer
    before, slider = drawer._alpha, drawer.settings_page.transparency
    slider.setSliderDown(True)
    slider.set_opacity(20)
    assert drawer._alpha < before and AppSettings.get_sco_panel_opacity() == 70
    # The Overlay tab's goes with it, and this one with that.
    tab = window.overlay_tab
    assert tab._transparency_slider.value() == 80 and tab._transparency_value.text() == "80%"
    slider.setSliderDown(False)
    tab._transparency_slider.setSliderDown(True)
    tab._transparency_slider.set_opacity(65)
    assert slider.value() == 35 and drawer.settings_page._percent.text() == "35%"
    drawer.settings_page.size_controls.width.setSliderDown(True)
    drawer.settings_page.size_controls.width.setValue(480)
    assert tab.size_controls.width.value() == 480


def test_the_scan_areas_two_buttons(window):
    page, asked = window._sco_overlay.drawer.settings_page, []
    window._make_scan_area_picker = lambda: asked.append("the box")      # and none opens
    page.set_area_btn.click()
    assert asked == ["the box"]
    window._save_sco_scan_area(ScanArea(.1, .1, .2, .1))
    assert page.reset_area_btn.isEnabled()
    page.reset_area_btn.click()
    assert AppSettings.get_sco_scan_area() == DEFAULT_AREA and not page.reset_area_btn.isEnabled()
    # Who gets the focus back: whatever the drawer took it from, a game or not.
    assert window._sco_overlay.window_behind_drawer() == 0
    window._sco_overlay._focus_before_drawer = 4242
    assert window._sco_overlay.window_behind_drawer() == 4242


def test_the_overlay_tab_only_shows_what_changed_there(window):
    """refresh_settings saves nothing and announces nothing, or each change would go round."""
    tab, said = window.overlay_tab, []
    tab.options_changed.connect(lambda: said.append("options"))
    tab.panel_opacity_changed.connect(said.append)
    AppSettings.set_sco_alert_sound("asterisk")
    AppSettings.set_sco_panel_opacity(35)
    AppSettings.set_sco_theme_follow_ship(True)
    tab.refresh_settings()
    assert said == [] and tab._sound_combo.currentData() == "asterisk"
    assert tab._transparency_value.text() == "65%" and tab._not_in_ship_combo.isEnabled()
