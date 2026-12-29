"""What the Overlay tab looks like and its newer parts (4.0.1).

The card that says whether the overlay is on, the rows of its features, the
target minerals, the picture of the game's screen, the folded sections, and how
the page fits its window. The tab's own switches and settings
are in ``test_overlay_tab.py``. ``MainWindow``'s side of own windows, the sample
and the watch list is here too, on a stand-in window.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, qInstallMessageHandler
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QRegion
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QComboBox, QLabel, QPushButton, QScrollArea, QStyle,
    QStyleOptionViewItem, QWidget,
)

from src.gui.main_window import MainWindow
from src.gui.overlay_tab import (
    BESIDE_GAP, HOTKEY_EDIT_WIDTH, LAYOUTS_SWITCH, PAGE_SWITCHES, STATUS_EVERY_MS, WATCHED_NAMES,
    OverlayStatus, OverlayTab,
)
from src.gui.overlay_tab_widgets import (
    BUTTON_WIDTH, GAME_SCREEN, ROW_ICONS, FoldBox, ScreenPicture, WatchedMineralsDialog,
    edge_color, icon_pixmap,
)
from src.gui.sco_cockpit import PAGES
from src.gui.sco_detach import monitor_text
from src.gui.sco_overlay import (
    COCKPIT_FOR, DEFAULT_OVERLAY_COLORS, DRAWER_PANEL_WIDTH, LAST_TABS, LAYOUTS_TAB, SALVAGE,
    SECTION_ICONS,
    BlueprintDrawer, DrawerSize, OverlayColors, drawer_edge, panel_alpha,
)
from src.gui.tab_pieces import RowButton, RowPicker
from src.utils import i18n
from src.utils.mining_signatures import ORE_SIGNATURES
from src.utils.resource_path import get_resource_path
from src.utils.sco_layouts import DetachedTabs, dump_detached, parse_detached
from src.utils.sco_scan_area import DEFAULT_AREA, DIGIT_SIZES, ScanArea
from src.utils.settings import AppSettings
from src.utils.i18n import tr
from tests.event_loop import pump_until_still
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

PREFIX = AppSettings.SCO_DRAWER_SECTION_PREFIX
# At the top and bottom center the drawer comes in landscape.
UPRIGHT = DrawerSize(center_lies=False)


@pytest.fixture(autouse=True)
def _settings_in_tmp(tmp_profile, english_ui):
    return tmp_profile


@pytest.fixture
def tab(qapp):
    made = OverlayTab()
    yield made
    made.hide()
    made.deleteLater()


# -- the card -----------------------------------------------------------------------

OFF, RUNNING = "Overlay is off", "Overlay is running"
WAITING = "Overlay is on, waiting for Star Citizen"


@pytest.mark.parametrize("on, status, title", [
    (False, OverlayStatus(), OFF),
    (False, OverlayStatus(None, True), OFF),
    (False, OverlayStatus("A", True), OFF),
    (False, OverlayStatus("A", False), OFF),
    (True, OverlayStatus(), WAITING),
    (True, OverlayStatus("A", True), RUNNING),
    (True, OverlayStatus("", True), RUNNING),
])
def test_the_card_says_how_things_stand(tab, on, status, title):
    """Its title, and a warning under it only while something is wrong."""
    tab.set_running(on)
    tab.set_status(status)
    warning = tr("overlay.status_not_borderless")
    assert "set to Borderless" in warning
    said = [label.text() for label in tab._card.findChildren(QLabel)
            if label.text() and not label.isHidden()]
    assert said == [title, *([warning] if status.borderless is False else []), "Auto start"]


def test_the_card_names_the_screen_when_there_are_several(tab, monkeypatch):
    monkeypatch.setattr(QApplication, "screens", staticmethod(lambda: [1, 2]))
    tab.set_running(True)
    tab.set_status(OverlayStatus("\\\\.\\DISPLAY2", True))
    assert tab._status_title.text() == "Overlay is running on DISPLAY2"


def test_a_decoder_that_stopped_is_a_warning(tab):
    stopped = OverlayStatus("A", True, True)
    tab.set_status(stopped)
    assert tab._status_warning.isHidden()                             # the overlay is off anyway
    tab.set_running(True)
    assert tab._status_warning.text() == tr("sco.decoder_stopped")
    tab._checks["scan_decoder"].setChecked(False)
    assert tab._status_warning.isHidden()


def test_it_asks_how_things_stand_only_while_it_shows(tab):
    asked = []
    tab.status_wanted.connect(lambda: asked.append(True))
    assert not tab._status_timer.isActive()
    tab.show()
    assert len(asked) == 1 and tab._status_timer.isActive()           # at once, then every so often
    assert tab._status_timer.interval() == STATUS_EVERY_MS
    tab._status_timer.timeout.emit()
    assert len(asked) == 2
    tab.hide()
    assert not tab._status_timer.isActive()


def test_what_starts_it(tab):
    combo = tab._start_when
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Off", "With Smart Citizen", "With Star Citizen"]
    assert combo.currentData() == "manual"
    heard, others = [], []
    tab.start_mode_changed.connect(lambda: heard.append(AppSettings.get_sco_start_mode()))
    tab.options_changed.connect(lambda: others.append(True))
    combo.setCurrentIndex(2)
    assert heard == ["game"] and others == []                         # saved first, no option
    assert OverlayTab()._start_when.currentData() == "game"


# -- what shows in game ---------------------------------------------------------------

def test_a_row_for_everything_that_shows(tab):
    # The cockpit's pages have theirs under Enable tablet tabs on overlay.
    rows = ["scan_decoder", "drawer", *(PREFIX + name for name in (*SECTION_ICONS, *LAST_TABS)
                                        if name not in PAGES), "live_blueprint_watch"]
    assert list(tab._abouts) == rows
    for name in rows:
        check, about = tab._checks[name], tab._abouts[name]
        assert check.text() == tr(f"overlay.{name}") and check.font().bold()
        assert not check.icon().isNull()
        assert about.text() == tr(f"overlay.{name}_about") and len(about.text()) < 80
        assert check.toolTip() == about.toolTip() == tr(f"overlay.{name}_hint")
    tab.resize(1900, 800)
    tab.show()
    tops = [tab._checks[name].mapTo(tab, tab._checks[name].rect().topLeft()) for name in rows]
    assert [p.y() for p in tops] == sorted(p.y() for p in tops)
    lefts = {name: p.x() for name, p in zip(rows, tops)}
    inset = {lefts[name] - lefts["drawer"] for name in rows if name.startswith(PREFIX)}
    assert len(inset) == 1 and inset.pop() > 10                       # the tabs under the drawer


def test_show_tag_builder_tags_sits_under_crafting(tab):
    """It tags Crafting's item names, so it is in Overlay features right under
    Crafting's row, one step further in than the tabs, and no longer in
    Preview (the user, 2026-12-22). Its own text and tooltip, no line."""
    tags = tab._checks[AppSettings.SCO_ITEM_TAGS]
    crafting, finder = tab._checks[PREFIX + "crafting"], tab._checks[PREFIX + "finder"]
    assert tab._shows_box.isAncestorOf(tags) and not tab._looks_box.isAncestorOf(tags)
    assert tags.text() == tr("overlay.item_tags")
    assert tags.toolTip() == tr("overlay.item_tags_hint")
    assert AppSettings.SCO_ITEM_TAGS not in tab._abouts
    tab.resize(1900, 800)
    tab.show()
    assert _at_rest(tab)

    def top_left(widget):
        return widget.mapTo(tab, QPoint(0, 0))

    assert top_left(crafting).y() < top_left(tags).y() < top_left(finder).y()
    assert top_left(tags).x() > top_left(crafting).x() == top_left(finder).x()


def _lit(check):
    """Whether the row's icon is drawn in the theme's accent."""
    from src.gui.theme import get_title_color
    image = check.icon().pixmap(18, 18).toImage()
    drawn = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    strongest, accent = max(drawn, key=QColor.alpha), QColor(get_title_color())
    return max(abs(a - b) for a, b in zip(strongest.getRgb()[:3], accent.getRgb()[:3])) < 12


def test_a_row_lights_up_while_it_is_on(tab):
    finder = tab._checks[PREFIX + "finder"]
    assert _lit(tab._checks[PREFIX + "minerals"]) and not _lit(finder)
    finder.setChecked(True)
    assert _lit(finder)
    tab.set_option("drawer", False)                                   # also from the drawer itself
    assert not _lit(finder) and not tab._abouts[PREFIX + "finder"].isEnabled()
    assert tab._abouts["scan_decoder"].isEnabled()


def test_set_scan_area_asks_for_the_box(tab):
    asked = []
    tab.scan_area_requested.connect(lambda: asked.append(True))
    assert tab._set_area_btn.text() == "Set scan area…"
    tab._set_area_btn.click()
    assert asked == [True]


@pytest.mark.parametrize("area", [
    ScanArea(.1, .6, .2, .1), replace(DEFAULT_AREA, digits=DIGIT_SIZES[1])])
def test_reset_scan_area_is_lit_only_while_there_is_something_to_reset(tab, area):
    """The user's button: one press, with no question. Greyed out it says that
    the box is where it usually is."""
    asked, button = [], tab._reset_area_btn
    tab.scan_area_reset_requested.connect(lambda: asked.append(True))
    assert button.text() == "Reset scan area" and not button.isEnabled()
    button.click()
    assert asked == []
    AppSettings.set_sco_scan_area(area)
    tab.refresh_picture()                                             # as MainWindow does
    assert button.isEnabled()
    button.click()
    assert asked == [True]
    tab._checks["scan_decoder"].setChecked(False)
    assert not button.isEnabled()                                     # with the decoder
    tab._checks["scan_decoder"].setChecked(True)
    assert button.isEnabled()
    AppSettings.set_sco_scan_area(DEFAULT_AREA)
    tab.refresh_picture()
    assert not button.isEnabled()


def _at_rest(tab) -> bool:
    """Let the page come to rest: Qt sizes a drop-down again 20 ms after it changed, and
    a busy PC takes its time for the rest. Returns whether it did."""
    area = tab.findChild(QScrollArea)
    parts = tab.findChildren(QPushButton) + tab.findChildren(QComboBox)
    return pump_until_still(lambda: (area.horizontalScrollBar().maximum(), area.widget().size(),
                                     [part.geometry() for part in parts]))


def _ends_of_the_rows(tab) -> list:
    """Where each control at the right end of a row starts and stops, the
    second scan area button first, once the page has come to rest."""
    def now():
        ends = [(w.mapTo(tab, QPoint()).x(), w.width())
                for w in (tab._reset_area_btn, *tab._places.values()) if w.isVisible()]
        return [(x, x + wide) for x, wide in ends]

    assert pump_until_still(now)
    return now()


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_the_ends_of_the_rows_line_up(tab, language):
    """The lists under Reset scan area are as wide as it is (the user: "Line
    them up"), whichever of them needs the most, and at any width."""
    tab._read_telemetry.setChecked(True)
    i18n.set_language(language)
    tab.retranslate_ui()
    tab.show()
    for width in (2600, 1300):
        tab.resize(width, 900)
        ends = _ends_of_the_rows(tab)
        assert len(ends) == 9 and len(set(ends)) == 1, (width, ends)
    # And when a list needs more than the buttons do, and again when not.
    wide = ends[0][1] - ends[0][0]
    for text, wider in (("x" * 40, True), ("x", False)):
        for combo in tab._places.values():
            combo.setItemText(1, text)
        ends = _ends_of_the_rows(tab)
        assert len(set(ends)) == 1 and (ends[0][1] - ends[0][0] > wide) is wider, ends


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_show_result_is_under_the_decoder_and_lines_up(tab, language):
    """#746: its list ends where the others do. It is as wide as they are, or wider for a
    longer choice of its own, which makes none of the others wider."""
    i18n.set_language(language)
    tab.retranslate_ui()
    name, picks, places = tab._result_place_label, tab._result_place_combo, tab._places
    assert name.toolTip() == picks.toolTip() != "" and picks.count() == 3
    for width in (1900, 1300):
        tab.resize(width, 900)
        tab.show()
        assert _at_rest(tab)
        spans = [QRect(w.mapTo(tab, QPoint()), w.size()) for w in (
            tab._reset_area_btn, picks, places[PREFIX + "minerals"])]
        tops = [span.center().y() for span in spans]
        beside = name.mapTo(tab, name.rect().center()).y()
        assert tops == sorted(tops) and abs(beside - tops[1]) <= 1
        assert len({span.right() for span in spans}) == 1
        assert spans[0].width() == spans[2].width() <= spans[1].width()
        assert spans[1].width() == max(spans[0].width(), picks.sizeHint().width())


def test_a_long_choice_of_show_result_makes_no_other_list_wider(tab):
    others, picks = (tab._reset_area_btn, *tab._places.values()), tab._result_place_combo
    before = [other.minimumWidth() for other in others]
    picks.setItemText(1, "A much longer name for the Minerals tab")
    tab._line_up()
    assert [other.minimumWidth() for other in others] == before
    assert picks.minimumWidth() == picks.sizeHint().width() > max(before)


def test_the_two_scan_area_buttons_are_one_size(tab, monkeypatch):
    """Side by side on the decoder's row, in a language with longer words too."""
    def spans():
        tab.resize(1900, 800)
        tab.show()
        for _ in range(5):                                            # it settles a pass later
            QApplication.processEvents()
        pair = tab._set_area_btn, tab._reset_area_btn
        for button in pair:
            assert button.width() >= button.sizeHint().width(), button.text()
        assert pair[0].size() == pair[1].size()
        left, right = (QRect(b.mapTo(tab, QPoint()), b.size()) for b in pair)
        assert left.top() == right.top() and 0 < right.left() - left.right() < 12
        row = tab._checks["scan_decoder"]
        assert left.top() < row.mapTo(tab, row.rect().center()).y() < left.bottom()
        return left.width()

    english = spans()
    monkeypatch.setattr("src.gui.overlay_tab.tr", lambda key, **words: (
        "Bereich zurücksetzen und neu" if key == "overlay.reset_scan_area" else tr(key, **words)))
    tab.retranslate_ui()
    assert spans() > english


def test_each_rows_line_has_the_room_its_own_row_leaves(tab):
    """Two buttons on one row took that room from every row, and from the
    picture with them."""
    tab.resize(1900, 800)
    tab.show()
    QApplication.processEvents()
    minerals = PREFIX + "minerals"
    ends = {"scan_decoder": tab._set_area_btn, minerals: tab._places[minerals],
            "drawer": None, PREFIX + LAYOUTS_TAB: None}
    widths = {name: tab._abouts[name].width() for name in ends}
    assert widths["drawer"] == widths[PREFIX + LAYOUTS_TAB] > widths[minerals]
    assert widths[minerals] > widths["scan_decoder"]
    for name, end in ends.items():
        about = tab._abouts[name]
        stops = (end.mapTo(tab, QPoint()).x() if end is not None
                 else tab._shows_box.mapTo(tab, tab._shows_box.rect().topRight()).x())
        assert 0 < stops - about.mapTo(tab, about.rect().topRight()).x() < 30, name
    # In a small window its line is the one that gives way.
    assert tab._abouts["scan_decoder"].minimumWidth() < tab._abouts["drawer"].minimumWidth()


def test_a_tab_in_the_drawer_or_in_its_own_window(tab):
    """What was only a drag off the drawer is a choice on the tab's row."""
    asked = []
    tab.own_window_requested.connect(lambda *a: asked.append(a))
    assert set(tab._places) == {PREFIX + name for name in SECTION_ICONS}      # not Layouts
    combo = tab._places[PREFIX + "minerals"]
    assert [combo.itemText(i) for i in (0, 1)] == ["Docked", "Undocked"]
    assert combo.currentIndex() == 0 and combo.isEnabled()
    assert not tab._places[PREFIX + "finder"].isEnabled()             # switched off
    combo.setCurrentIndex(1)
    combo.setCurrentIndex(0)
    assert asked == [("minerals", True), ("minerals", False)]
    # Dragged off in game instead: shown here, and asked for nothing.
    AppSettings.set_sco_detached_tabs(dump_detached(DetachedTabs({"minerals": (1, 2, 300, 400)})))
    tab.refresh_layouts()
    assert combo.currentIndex() == 1 and len(asked) == 2
    assert "minerals" not in tab._picture._tabs and "crafting" in tab._picture._tabs


def test_ship_and_player_say_they_need_telemetry(tab):
    ship, player, info, controls, earnings = (
        PREFIX + name for name in ("ship", "player", "info", "controls", "earnings"))
    # Info has its clock and timer. Controls has more to need (test_game_controls.py).
    assert set(tab._telemetry_links) == {ship, player, controls, earnings}
    # Their names say it too, so that people know before they tick one.
    assert [tab._checks[switch].text() for switch in (ship, player, info)] == [
        "Ship Telemetry", "Player Telemetry", "Info"]
    tab.resize(1600, 900)
    tab.show()
    for switch in (ship, player):
        assert tab._telemetry_links[switch].isVisible()
        assert not (tab._places[switch].isVisible() or tab._gears[switch].isVisible())
    assert tab._places[info].isVisible() and tab._gears[info].isVisible()
    assert not tab._telemetry_box.is_open()
    tab._telemetry_links[ship].click()
    assert tab._telemetry_box.is_open() and tab._read_telemetry.isVisible()
    tab._read_telemetry.setChecked(True)
    for switch in (ship, player):
        assert not tab._telemetry_links[switch].isVisible()
        assert tab._places[switch].isVisible() and tab._places[switch].isEnabled()
        assert tab._gears[switch].isEnabled()


# -- Enable tablet tabs on overlay (4.1.0) ---------------------------------------------------

@pytest.fixture
def reading(tab):
    """The tab with the feed on and its section open."""
    tab.resize(1600, 900)
    tab.show()
    tab._telemetry_box.set_open(True)
    tab._read_telemetry.setChecked(True)
    return tab


def test_advanced_telemetry_is_off_until_ticked_and_needs_the_feed(tab):
    assert not tab._advanced.isChecked() and not AppSettings.get_sco_advanced_telemetry()
    assert tab._advanced.text() == "Enable tablet tabs on overlay"
    tab._telemetry_box.set_open(True)
    tab.show()
    assert not tab._advanced.isEnabled() and not tab._advanced_tabs.isVisible()
    tab._read_telemetry.setChecked(True)
    assert tab._advanced.isEnabled() and not tab._advanced_tabs.isVisible()
    asked = []
    tab.options_changed.connect(lambda: asked.append(AppSettings.get_sco_advanced_telemetry()))
    tab._advanced.setChecked(True)
    assert asked == [True] and tab._advanced_tabs.isVisible()
    # Kept for when the feed is on again.
    tab._read_telemetry.setChecked(False)
    assert tab._advanced.isChecked() and not tab._advanced.isEnabled()
    assert not tab._advanced_tabs.isVisible() and not set(PAGES) & set(tab._picture._tabs)
    again = OverlayTab()
    assert again._advanced.isChecked()
    again.deleteLater()


def test_the_tablet_tabs_line_up_side_by_side(tab):
    """Two and two."""
    tab._read_telemetry.setChecked(True)
    tab._advanced.setChecked(True)
    tab._telemetry_box.set_open(True)
    tab.show()
    for width in (1300, 1900, 2600):
        tab.resize(width, 900)
        assert _at_rest(tab)
        columns: dict = {}
        for name in PAGES:
            at = tab._checks[PREFIX + name].mapTo(tab, QPoint(0, 0))
            columns.setdefault(at.x(), []).append(at.y())
        left, right = (columns[x] for x in sorted(columns))
        assert len(left) == 2 and right == left, width


def test_the_game_controls_come_before_the_tablet_tabs(reading):
    """In the tab key's order too, and with nothing between that switch and its tabs."""
    tab = reading
    tab._telemetry_box.set_open(True)
    tab._advanced.setChecked(True)
    tab.show()
    QApplication.processEvents()
    parts = [tab._read_telemetry, tab._read_telemetry_hint, tab._game_controls,
             tab._game_controls_hint, tab._advanced, tab._advanced_hint, tab._advanced_tabs]
    tops = [part.mapTo(tab._telemetry_box, QPoint()).y() for part in parts]
    assert tops == sorted(set(tops))
    after, seen = tab._read_telemetry.nextInFocusChain(), []
    while after is not tab._read_telemetry:
        seen.append(after)
        after = after.nextInFocusChain()
    assert (seen.index(tab._game_controls) < seen.index(tab._advanced)
            < seen.index(tab._checks[PAGE_SWITCHES[0]]))


def test_each_of_its_tabs_has_a_switch_and_a_place(reading):
    """By the name the tab has, all on until one is turned off."""
    tab = reading
    tab._advanced.setChecked(True)
    for name in PAGES:
        check = tab._checks[PREFIX + name]
        assert check.text() == tr(f"sco.section_{name}") and check.isVisible()
        assert check.isChecked() and check.isEnabled() and not check.icon().isNull()
        assert check.toolTip() == tr(f"overlay.drawer_{name}_hint")
        assert tab._places[PREFIX + name].isVisible() and tab._places[PREFIX + name].isEnabled()
    assert set(PAGES) <= set(tab._picture._tabs)
    assert not set(COCKPIT_FOR) & set(tab._picture._tabs)
    asked = []
    tab.own_window_requested.connect(lambda *a: asked.append(a))
    tab._places[PREFIX + "mining"].setCurrentIndex(1)
    assert asked == [("mining", True)]
    tab._checks[PREFIX + "salvage"].setChecked(False)
    assert not AppSettings.get_sco_option(PREFIX + "salvage")
    assert not tab._places[PREFIX + "salvage"].isEnabled()
    assert "salvage" not in tab._picture._tabs
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert not any(tab._checks[PREFIX + name].isEnabled() for name in PAGES)


def test_the_tabs_it_takes_the_place_of_say_so(reading):
    tab = reading
    tab._game_controls.setChecked(True)
    tab._checks[PREFIX + "player"].setChecked(False)
    ticks = {name: tab._checks[PREFIX + name].isChecked() for name in COCKPIT_FOR}
    tab._advanced.setChecked(True)
    for name in COCKPIT_FOR:
        link = tab._telemetry_links[PREFIX + name]
        assert link.isVisible() and link.text() == "Replaced by the new tabs"
        assert not tab._checks[PREFIX + name].isEnabled()
        assert not tab._abouts[PREFIX + name].isEnabled()
        assert not tab._places[PREFIX + name].isVisible()
    # What a gear hides is hidden on the pages too, so those stay, also for a tab
    # that was off.
    gears = [tab._gears[PREFIX + name] for name in ("ship", "player")]
    assert all(gear.isVisible() and gear.isEnabled() for gear in gears)
    assert not ticks["player"]
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert not any(gear.isEnabled() for gear in gears)
    tab._checks[AppSettings.SCO_DRAWER].setChecked(True)
    tab._telemetry_box.set_open(False)
    tab.activateWindow()
    tab._telemetry_links[PREFIX + "controls"].click()
    assert tab._telemetry_box.is_open() and tab._advanced.isVisible()
    assert tab.window().focusWidget() is tab._advanced
    tab._advanced.setChecked(False)
    assert ticks == {name: tab._checks[PREFIX + name].isChecked() for name in COCKPIT_FOR}
    assert [gear.isEnabled() for gear in gears] == [True, False]
    assert all(tab._checks[PREFIX + name].isEnabled() for name in COCKPIT_FOR)
    assert not any(tab._telemetry_links[PREFIX + name].isVisible() for name in COCKPIT_FOR)


def test_in_a_narrow_window_its_tabs_give_way_before_the_boxes(reading):
    """Two halves beside each other, then one under the other, and only then the
    Tablet view under Game telemetry, where the halves have room again."""
    tab, side, under = reading, QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.TopToBottom
    tab._advanced.setChecked(True)
    tab.tablet_box.set_open(True)
    looks = [(side, side), (side, under), (under, side), (under, under)]
    seen = []
    for width in range(1900, 340, -60):
        tab.resize(width, 900)
        QTest.qWait(5)
        look = tab._folds.direction(), tab._page_halves.direction()
        if look not in seen:
            seen.append(look)
    assert len(seen) > 2 and seen == [look for look in looks if look in seen]
    tab.resize(1900, 900)
    QTest.qWait(5)
    assert (tab._folds.direction(), tab._page_halves.direction()) == (side, side)


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_the_page_comes_to_rest_at_any_width(reading, language, monkeypatch):
    """Where the halves only just fit beside each other they went under and back
    without end, since they took more room beside each other than under."""
    tab = reading
    i18n.set_language(language)
    tab.retranslate_ui()
    tab._advanced.setChecked(True)
    tab._game_controls.setChecked(True)
    for box in (tab.tablet_box, tab._layouts_box):
        box.set_open(True)
    arranged, real = [0], OverlayTab._arrange
    monkeypatch.setattr(OverlayTab, "_arrange", lambda self: (
        arranged.__setitem__(0, arranged[0] + 1), real(self)))
    tab.resize(500, 900)
    QTest.qWait(50)                             # done with all of the above
    for width in range(500, 2050, 7):
        tab.resize(width, 900)
        arranged[0] = 0
        for _ in range(12):
            QApplication.processEvents()
        assert arranged[0] <= 6, width


def test_a_backup_carries_it_with_its_tabs(tmp_profile):
    """Unlike the feed and the game controls, which are this PC's own."""
    AppSettings.set_sco_advanced_telemetry(True)
    AppSettings.set_sco_option(PREFIX + "salvage", False)
    AppSettings.set_sco_follow_me(False)
    values = AppSettings.export_all_values()
    assert values[AppSettings.SCO_ADVANCED_TELEMETRY] is True
    assert values["sco/drawer_salvage"] is values[AppSettings.SCO_FOLLOW_ME] is False


# -- when a watched mineral is scanned ----------------------------------------------------

def test_it_names_what_is_watched(tab):
    assert tab._watching.text() == "None selected"
    tab.set_watched({"stileron", SALVAGE, "quantainium"})
    assert tab._watching.text() == "Quantainium, Salvage, Stileron"
    many = sorted(ORE_SIGNATURES)[:WATCHED_NAMES + 3]
    tab.set_watched(many)
    named = ", ".join(sorted(name.title() for name in many)[:WATCHED_NAMES])
    assert tab._watching.text() == f"{named} and 3 more"


def test_choosing_the_minerals(tab):
    AppSettings.set_sco_watched_minerals({"gold"})
    tab.set_watched({"gold"})
    heard = []
    tab.watched_changed.connect(heard.append)
    tab._watch_btn.click()
    dialog = tab._watched_dialog
    assert dialog.isVisible() and dialog.watched() == {"gold"}
    item = next(i for i in dialog._items() if i.text() == "Salvage")
    item.setCheckState(Qt.CheckState.Checked)
    assert heard == [{"gold", SALVAGE}] == [AppSettings.get_sco_watched_minerals()]
    assert tab._watching.text() == "Gold, Salvage"
    tab.set_watched({"fps", "gold"})                                  # a group by its heading
    assert tab._watching.text() == "Gold, Hand Mineable"
    tab.set_watched({"beryl"})                                        # ticked in the drawer
    assert dialog.watched() == {"beryl"} and len(heard) == 1
    tab._watch_btn.click()
    assert tab._watched_dialog is dialog
    dialog.close()


def test_the_list_of_minerals(qapp):
    """Every mineral the scanner can name, ROC/GEO and hand ones each as a group
    (#682), and salvage."""
    dialog = WatchedMineralsDialog({"gold", "a mineral that went"})
    assert len(dialog._items()) == len(ORE_SIGNATURES) + 3
    assert [item.text() for item in dialog._items()][-4:] == [
        "Tungsten", "ROC/GEO Mineable", "Hand Mineable", "Salvage"]
    dialog.set_watched({"fps", "gold"})
    assert dialog.watched() == {"fps", "gold"}
    dialog.set_watched({"gold"})
    assert dialog.watched() == {"gold"}
    heard = []
    dialog.changed.connect(heard.append)
    dialog._search.setText("QUANT")
    assert [i.text() for i in dialog._items() if not i.isHidden()] == ["Quantainium"]
    dialog._search.clear()
    dialog.show()
    item = next(i for i in dialog._items() if i.text() == "Gold")
    dialog._list.scrollToItem(item)
    row = dialog._list.visualItemRect(item)
    QTest.mouseClick(dialog._list.viewport(), Qt.MouseButton.LeftButton,
                     pos=QRect(row).center())                         # the words, not the box
    assert dialog.watched() == set() and heard == [set()]
    QTest.mouseClick(dialog._list.viewport(), Qt.MouseButton.LeftButton, pos=row.center())
    assert dialog.watched() == {"gold"} and len(heard) == 2
    option = QStyleOptionViewItem()
    option.initFrom(dialog._list)
    option.rect, option.features = row, QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    box = dialog._list.style().subElementRect(
        QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, dialog._list)
    QTest.mouseClick(dialog._list.viewport(), Qt.MouseButton.LeftButton, pos=box.center())
    assert dialog.watched() == set() and len(heard) == 3              # the box itself: once
    item.setCheckState(Qt.CheckState.Checked)
    dialog._clear.click()
    assert dialog.watched() == set() and heard[-1] == set() and len(heard) == 5
    dialog.close()


# -- the picture -----------------------------------------------------------------------

@pytest.fixture
def picture(qapp):
    made = ScreenPicture()
    made.show_settings(position="middle_right", opacity=70, size="medium", area=DEFAULT_AREA,
                       tabs=("minerals", "layouts"), decoder=True, drawer=True)
    return made


def test_the_picture_shows_the_overlay_as_it_is_set(tab):
    AppSettings.set_sco_scan_area(ScanArea(.1, .6, .2, .1))
    tab.refresh_picture()
    tab._size_combo.setCurrentIndex(3)
    tab._transparency_slider.set_opacity(40)
    tab._checks[PREFIX + "finder"].setChecked(True)
    shown = tab._picture
    assert (shown._area.x, shown._size, shown._opacity) == (.1, "extra_large", 40)
    assert shown._tabs == ("minerals", "crafting", "finder", LAYOUTS_TAB)
    assert shown._decoder and shown._drawer
    tab._checks[LAYOUTS_SWITCH].setChecked(False)
    tab._checks["scan_decoder"].setChecked(False)
    assert LAYOUTS_TAB not in shown._tabs and not shown._decoder
    for name in SECTION_ICONS:
        tab._checks[PREFIX + name].setChecked(False)
    assert not shown._drawer                                          # no tab, so no drawer


def _pixels(picture):
    image = picture.grab().toImage()
    return image, lambda x, y: image.pixelColor(round(x), round(y))


def test_the_picture_is_a_real_game_screen(picture):
    """The user's own screenshot in place of a painted scene: shipped with the
    other assets, as large as a 1080p screen, for the picture opened larger, and
    no larger a file than it needs."""
    path = Path(get_resource_path(GAME_SCREEN))
    assert path.parent.name == "assets" and path.stat().st_size < 300_000
    real = QImage(str(path))
    assert (real.width(), real.height()) == (
        ScreenPicture.SCREEN_WIDTH, ScreenPicture.SCREEN_HEIGHT) == (1920, 1080)
    picture.show_settings(position="middle_right", opacity=70, size="medium", area=DEFAULT_AREA,
                          tabs=(), decoder=False, drawer=False)
    _image, pixel = _pixels(picture)
    k = real.width() / picture.width()
    for x, y in ((90, 300), (300, 60), (420, 190), (560, 280), (150, 120)):
        shown, meant = pixel(x, y), real.pixelColor(round(x * k), round(y * k))
        # Scaled down, so about the same: a painted scene is nowhere near.
        assert max(abs(a - b) for a, b in zip(shown.getRgb(), meant.getRgb())) < 60, (x, y)


def test_the_picture_is_scaled_once_a_size(picture):
    first = picture._game()
    assert first.size() == picture.size() * picture.devicePixelRatioF()
    assert picture._game().cacheKey() == first.cacheKey()
    picture.set_width(ScreenPicture.SMALLEST)
    assert picture._game().width() == ScreenPicture.SMALLEST * picture.devicePixelRatioF()


def test_a_missing_picture_is_only_dark(qapp, monkeypatch):
    monkeypatch.setattr("src.gui.overlay_tab_widgets.get_resource_path", lambda _p: "gone.jpg")
    said = []
    before = qInstallMessageHandler(lambda _kind, _where, message: said.append(message))
    try:
        made = ScreenPicture()
        made.show_settings(position="middle_right", opacity=70, size="medium", area=DEFAULT_AREA,
                           tabs=("minerals",), decoder=True, drawer=True)
        _image, pixel = _pixels(made)
    finally:
        qInstallMessageHandler(before)
    assert pixel(150, 300) == QColor("#05080f")
    assert pixel(made.width() - 60, made.height() / 2) != QColor("#05080f")      # the drawer
    # Nothing on every paint. Qt also notes once that it has no fonts here.
    assert not [message for message in said if "pixmap" in message.lower()]


@pytest.mark.parametrize("area", [
    DEFAULT_AREA, ScanArea(0, 0, .24, .17), ScanArea(.95, .9, .05, .05)])
def test_the_scan_area_is_named_on_the_picture(picture, area):
    """Also where there is no room above it, or to its right."""
    picture.show_settings(position="middle_right", opacity=70, size="medium", area=area,
                          tabs=(), decoder=True, drawer=False)
    image, _pixel = _pixels(picture)
    accent = QColor(DEFAULT_OVERLAY_COLORS.accent)
    # The tag is the only filled patch of that color: its rows have long runs.
    longest = 0
    for y in range(image.height()):
        run = 0
        for x in range(image.width()):
            run = run + 1 if image.pixelColor(x, y) == accent else 0
            longest = max(longest, run)
    assert longest > 25


@pytest.mark.parametrize("position", AppSettings.SCO_DRAWER_POSITIONS)
def test_the_picture_draws_the_drawer_at_its_spot(picture, position):
    picture.show_settings(position=position, opacity=100, size="medium", area=DEFAULT_AREA,
                          tabs=("minerals",), decoder=False, drawer=True)
    _image, pixel = _pixels(picture)
    across, down = ScreenPicture.SPOTS[position]
    w, h = picture.width(), picture.height()
    # Just in from the edge it docks to, clear of its sub-tabs and search box.
    x = 4 if across == 0 else w - 5 if across == 1 else w / 2
    y = h * (.5 if down == .5 else .2 if down == 0 else .92) if across != .5 else (
        4 if down == 0 else h - 5)
    window = picture.palette().color(picture.backgroundRole())
    assert pixel(x, y) == window
    opposite = (w - 5 if across == 0 else 4, h / 2)
    assert pixel(*opposite) != window


@pytest.mark.parametrize("position", ["middle_right", "top_left", "top_center", "bottom_center"])
def test_the_pictures_tabs_are_the_real_drawers(picture, monkeypatch, position):
    """The user's word for the first ones was "out of perspective": they were a
    drawing of their own. Now they are what the open drawer in game paints, in
    the same place, only a little larger in the picture."""
    tabs = ("minerals", "finder", LAYOUTS_TAB)
    picture.show_settings(position=position, opacity=40, size="medium", area=DEFAULT_AREA,
                          tabs=tabs, decoder=True, drawer=True, drawer_size=UPRIGHT)
    real = BlueprintDrawer(OverlayColors.from_theme())
    real.set_open_size(UPRIGHT)
    real.set_sections(tabs[:2])
    real.set_panel_alpha(panel_alpha(40))
    real.set_position(position)
    real.open_section("minerals")
    real.layout().activate()
    bar = QImage(real._handle.size(), QImage.Format.Format_ARGB32_Premultiplied)
    bar.fill(Qt.GlobalColor.transparent)
    real._handle.render(bar, QPoint(), QRegion(), QWidget.RenderFlag(0))
    monkeypatch.setattr(ScreenPicture, "TABS_LARGER", 1)
    drawn = picture._real_drawer(
        drawer_edge(position), QApplication.primaryScreen().availableGeometry().height()).toImage()
    assert drawn.size() == real.size()
    assert drawn.copy(real._handle.geometry()).convertToFormat(bar.format()) == bar
    real.deleteLater()


def test_the_drawer_on_the_picture_is_as_wide_as_in_game(picture):
    """As on a 1080p screen: the panel 340 of its 1920 across, the tabs next to
    it a quarter larger than their 22, so their icons can be told apart."""
    def first_change(y):
        """Where the drawer begins on this row, from the left."""
        images = []
        for drawer in (False, True):
            picture.show_settings(position="middle_right", opacity=100, size="medium",
                                  area=DEFAULT_AREA, tabs=("minerals", "finder"),
                                  decoder=False, drawer=drawer)
            images.append(_pixels(picture)[1])
        # Past the spots on the left.
        return next(x for x in range(60, picture.width()) if images[0](x, y) != images[1](x, y))

    for width in (ScreenPicture.LARGEST, ScreenPicture.SMALLEST):
        picture.set_width(width)
        panel, tab = 340 / 1920 * width, 27.5 / 1920 * width
        assert first_change(picture.height() * .25) == pytest.approx(width - panel, abs=2)
        assert first_change(picture.height() * .5) == pytest.approx(width - panel - tab, abs=2)


def test_every_tab_fits_on_the_picture(picture):
    """All eight are longer than an upright panel is wide, along the top and bottom."""
    for position in ("top_center", "bottom_center"):
        picture.show_settings(position=position, opacity=70, size="medium", area=DEFAULT_AREA,
                              tabs=(*SECTION_ICONS, LAYOUTS_TAB), decoder=True, drawer=True,
                              drawer_size=UPRIGHT)
        drawn = picture._real_drawer(drawer_edge(position), 1080).toImage()
        tabs = round(picture._bar.width() * ScreenPicture.TABS_LARGER)
        assert drawn.width() == tabs > DRAWER_PANEL_WIDTH
        for x in (1, drawn.width() - 2):
            assert any(drawn.pixelColor(x, y).alpha() for y in range(drawn.height())), position


def test_the_picture_opens_on_the_first_tab_there_is(picture, monkeypatch):
    said = []
    monkeypatch.setattr("src.gui.overlay_tab_widgets.tr", lambda key: said.append(key) or tr(key))
    for name in (*SECTION_ICONS, LAYOUTS_TAB):
        picture.show_settings(position="middle_right", opacity=70, size="medium",
                              area=DEFAULT_AREA, tabs=(name, "info"), decoder=True, drawer=True)
        said.clear()
        picture._real_drawer("right", 1080)
        assert picture._bar.current == name
        # Minerals is drawn here, another one waits for a real drawer to paint it.
        assert ("overlay.scan_decoder" in said) == (name == "minerals") != picture.wants_real()


def test_the_tab_bar_it_borrows_never_shows(picture):
    picture.show()
    assert not picture._bar.isVisible()
    picture.hide()


def test_the_picture_keeps_a_screens_shape_within_its_sizes(picture):
    for asked, width in ((10, ScreenPicture.SMALLEST), (500, 500), (4000, ScreenPicture.LARGEST)):
        picture.set_width(asked)
        assert (picture.width(), picture.height()) == (width, round(width * 9 / 16))


def test_the_arrow_keys_move_the_drawer(picture):
    heard = []
    picture.position_picked.connect(heard.append)
    for key in (Qt.Key.Key_Up, Qt.Key.Key_Left, Qt.Key.Key_Left, Qt.Key.Key_Down, Qt.Key.Key_Right,
                Qt.Key.Key_Left, Qt.Key.Key_Left, Qt.Key.Key_Down):
        QTest.keyClick(picture, key)
    # From the left edge, right is the right edge: the middle has no spot.
    assert heard == ["top_right", "top_center", "top_left", "middle_left", "middle_right",
                     "middle_left", "bottom_left"]


def test_a_spot_lights_up_under_the_pointer(picture, monkeypatch):
    said = []
    monkeypatch.setattr("src.gui.overlay_tab_widgets.QToolTip.showText",
                        lambda _at, text, _w: said.append(text))

    def over(at):
        none = Qt.MouseButton.NoButton
        QApplication.sendEvent(picture, QMouseEvent(
            QEvent.Type.MouseMove, at, at, none, none, Qt.KeyboardModifier.NoModifier))

    over(picture._spot("top_left") + QPointF(12, 9))                  # beside it counts
    assert picture._over == "top_left" and said == ["Top left"]
    over(QPointF(picture.rect().center()))
    assert picture._over is None
    # A click does something all over it.
    assert picture.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_every_icon_draws(qapp):
    for name in (*ROW_ICONS,):
        image = icon_pixmap(name, QColor("white"), 18).toImage()
        assert any(image.pixelColor(x, y).alpha() for x in range(36) for y in range(36)), name


# -- Preview Overlay ------------------------------------------------------------------

def test_the_preview_button_says_what_it_does_next(tab):
    asked = []
    tab.sample_requested.connect(lambda: asked.append(True))
    assert tab._sample_btn.text() == "Preview Overlay"
    tab._sample_btn.click()
    tab.set_sample_left(10)
    assert asked == [True] and tab._sample_btn.text() == "Hide Preview (10sec)"
    tab.retranslate_ui()
    assert tab._sample_btn.text() == "Hide Preview (10sec)"
    tab.set_sample_left(0)
    assert tab._sample_btn.text() == "Preview Overlay"
    tab._checks["drawer"].setChecked(False)
    assert tab._sample_btn.isEnabled()
    tab._checks["scan_decoder"].setChecked(False)                     # nothing left to show
    assert not tab._sample_btn.isEnabled()


def test_the_preview_button_counts_down_without_moving(tab):
    """The user's ask: how long the preview still shows, on its own button.
    Nothing moves meanwhile, also where the tab has no room to spare."""
    for width in (1900, 300):
        tab.resize(width, 800)
        tab.show()
        for _ in range(5):
            QApplication.processEvents()
        usual = tab._sample_btn.geometry(), tab._looks_box.geometry()
        for left in (*range(10, 0, -1), 0):
            tab.set_sample_left(left)
            QApplication.processEvents()
            assert tab._sample_btn.text() == (
                f"Hide Preview ({left}sec)" if left else "Preview Overlay")
            assert (tab._sample_btn.geometry(), tab._looks_box.geometry()) == usual
            assert tab._sample_btn.width() >= tab._sample_btn.sizeHint().width()


# -- the folded sections ----------------------------------------------------------------

def test_a_fold_opens_from_anywhere_on_its_line(qapp):
    fold = FoldBox()
    inside = QLabel("inside")
    fold.rows.addWidget(inside)
    fold.setTitle("Title")
    fold.set_summary("how things stand")
    fold.resize(600, 60)
    fold.show()
    assert not fold.is_open() and not inside.isVisible() and fold._says.isVisible()
    title_at = fold._head.geometry()
    QTest.mouseClick(fold, Qt.MouseButton.LeftButton, pos=fold._says.geometry().center())
    assert fold.is_open() and inside.isVisible() and not fold._says.isVisible()
    assert fold._head.geometry().x() == title_at.x()                  # the title stays put
    fold._head.click()
    assert not fold.is_open() and fold.summary() == "how things stand"
    fold.hide()


def test_telemetry_says_how_it_stands_while_folded(tab):
    box = tab._telemetry_box
    assert box.title() == "Game telemetry" and box.summary().startswith("Off. Enable")
    tab._read_telemetry.setChecked(True)
    tab.set_telemetry_status("off")                                   # the overlay is not running
    assert box.summary() == "On. Updates while the overlay is running."
    tab.set_telemetry_status("waiting")
    assert box.summary() == tr("sco.telemetry_status_waiting")
    assert not box.is_open()
    tab.set_telemetry_status("passphrase")                            # the player has to act
    assert box.is_open()
    box.set_open(False)
    tab.set_telemetry_status("passphrase")
    assert not box.is_open()                                          # asked once


def test_the_layouts_are_counted_while_folded(tab):
    box = tab._layouts_box
    assert box.summary() == "None saved"
    AppSettings.set_sco_tab_layouts('[{"name": "Mining", "state": {}}]')
    tab.refresh_layouts()
    assert box.summary() == "1 saved" and tab._layout_list.count() == 1


# -- what the overlay reads, in full (#587) ----------------------------------------------

def test_the_full_list_of_what_is_read_is_one_click_away(tab):
    """The tab used to open with it. Now its last line says it in short, and
    the rest opens under it."""
    short, full = tab._safety, tab._safety_full
    assert "only reads your screen, Game.log and official telemetry" in short.text()
    assert "More info" in short.text() and full.isHidden()
    short.linkActivated.emit("#")
    assert not full.isHidden()
    for read in ("your screen", "Game.log", "window mode", "telemetry data when enabled",
                 "which screen the game is on", "which window is in front",
                 "if the mouse pointer is showing", "Ctrl, Alt, Shift and Win",
                 "never touches the game process"):
        assert read in full.text(), read
    short.linkActivated.emit("#")
    assert full.isHidden()


# -- the buttons and drop-downs ---------------------------------------------------------------

@pytest.fixture
def everything(tab):
    """The tab with all of it open, and its two windows: every button and
    drop-down that has a text. The links that say what a tab needs are words,
    not buttons."""
    tab.resize(1900, 1500)
    tab._read_telemetry.setChecked(True)
    tab._game_controls.setChecked(True)       # else Controls' row has a link for a drop-down
    for box in (tab._telemetry_box, tab._layouts_box):
        box.set_open(True)
    tab._passphrase_row.show()
    tab.open_watched()
    tab.open_readings()
    tab.show()
    assert _at_rest(tab)
    found = [w for kind in (QPushButton, QComboBox) for w in tab.findChildren(kind)
             if w.isVisible()]
    assert len(found) == 16 + 20 and not set(found) & set(tab._telemetry_links.values())
    return found


def _drawn(widget) -> QImage:
    """The widget as it shows on the page."""
    image = QImage(widget.size(), QImage.Format.Format_RGB32)
    image.fill(QApplication.palette().window().color())
    painter = QPainter(image)
    widget.render(painter, QPoint(0, 0), flags=QWidget.RenderFlag.DrawChildren)
    painter.end()
    return image


def _text_starts_at(widget) -> int:
    """The first column of the widget its text changes."""
    with_text = _drawn(widget)
    if isinstance(widget, QComboBox):
        widget.setItemText(widget.currentIndex(), "")
    else:
        widget.setText("")
    without = _drawn(widget)
    return next(x for x in range(with_text.width())
                if any(with_text.pixel(x, y) != without.pixel(x, y)
                       for y in range(with_text.height())))


def test_no_text_sits_against_the_edge_of_its_button(everything):
    """As on the Config tab, where the user saw it first: "some have a gap and
    some are right next to the edge". The drop-downs had 5 px before their
    text and Save current layout 7, the others 13 or more."""
    gaps = {}
    for widget in everything:
        name = widget.currentText() if isinstance(widget, QComboBox) else widget.text()
        gaps[name] = type(widget) is RowPicker, _text_starts_at(widget)
    for name, (drop_down, gap) in gaps.items():
        assert gap >= 10 and (gap <= 12 or not drop_down), (name, gap)
    for longest in ("Reset scan area", "Save current layout…"):
        assert gaps[longest][1] <= 12, gaps


def test_the_short_buttons_are_one_size(tab, everything):
    buttons = [w for w in everything if isinstance(w, QPushButton)]
    plain = [b for b in buttons if type(b) is RowButton]
    assert {b.text() for b in buttons} - {b.text() for b in plain} == {
        "Start Overlay", "Set scan area…", "Reset scan area", "Preview Overlay"}
    needs = {b: QPushButton.sizeHint(b).width() for b in plain}
    assert {b.text(): b.width() for b in plain} == {
        b.text(): max(BUTTON_WIDTH, needed) for b, needed in needs.items()}
    assert min(needs.values()) < BUTTON_WIDTH < needs[tab._layout_save]
    tall = {tab._start_btn, tab._sample_btn}
    assert len({b.height() for b in buttons if b not in tall}) == 1


def _room_for_text(combo) -> int:
    """How many px wide a text a drop-down shows whole: Qt draws it one px in
    from either end of this."""
    field = combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, combo._option(),
        QStyle.SubControl.SC_ComboBoxEditField, combo)
    return field.width() - combo._shift() - 2


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_nothing_is_cut_in_any_language(tab, language):
    """Every choice of a drop-down and every button shows its whole text, from
    a wide window down to the narrowest the page fits in."""
    tab._read_telemetry.setChecked(True)
    tab._advanced.setChecked(True)
    tab._game_controls.setChecked(True)
    for box in (tab._telemetry_box, tab.tablet_box, tab._layouts_box):
        box.set_open(True)
    i18n.set_language(language)
    tab.retranslate_ui()
    tab.show()
    area = tab.findChild(QScrollArea)
    combos = tab.findChildren(QComboBox)
    buttons = [b for b in tab.findChildren(QPushButton) if b.text()]
    assert len(combos) == 22 and len(buttons) > 15
    for width in (2600, 1900, 300, 0):
        if width == 0:                        # what it needs, as it stacks at 300
            width = area.widget().minimumSizeHint().width() + 20
        tab.resize(width, 900)
        assert _at_rest(tab)
        for combo in combos:
            wide = combo.fontMetrics().horizontalAdvance
            for i in range(combo.count()):
                assert _room_for_text(combo) >= wide(combo.itemText(i)), combo.itemText(i)
        for button in buttons:
            if button.isVisible():
                wide = button.fontMetrics().horizontalAdvance(button.text())
                assert button.width() > wide, button.text()
        assert width == 300 or area.horizontalScrollBar().maximum() == 0, width


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_the_previews_settings_line_up(tab, language):
    """Scan text size, Overlay theme, Not in a ship, Overlay screen and Drawer
    hotkey under the picture: their names start at one place, their controls at another,
    all as wide as the widest of them and no wider, and Transparency, Follow
    my ship and the overlay's size beside them at a third. Each started right after
    its own name, so no two lined up (the user's screenshot, 2026-12-22)."""
    i18n.set_language(language)
    tab.retranslate_ui()
    tab.resize(2600, 900)
    tab.show()
    assert _at_rest(tab)

    def left(widget):
        return widget.mapTo(tab, QPoint(0, 0)).x()

    names = [tab._size_label, tab._theme_label, tab._not_in_ship_label, tab._screen_label,
             tab._hotkey_label]
    combos = [tab._size_combo, tab._theme_combo, tab._not_in_ship_combo, tab._screen_combo]
    controls = [*combos, tab._hotkey_edit]
    beside = [tab._transparency_label, tab._follow_ship, tab._height_label, tab._width_label]
    assert len({left(name) for name in names}) == 1
    assert len({left(control) for control in controls}) == 1
    widest = max(HOTKEY_EDIT_WIDTH, *(combo.sizeHint().width() for combo in combos))
    assert {control.width() for control in controls} == {widest}
    assert len({left(widget) for widget in beside}) == 1
    assert left(controls[0]) >= left(names[0]) + max(n.sizeHint().width() for n in names)
    assert left(beside[0]) >= left(controls[0]) + widest + BESIDE_GAP

    def middle(widget):
        return widget.mapTo(tab, QPoint(0, widget.height() // 2)).y()

    # Five rows with no gap (the user's screenshot, 2026-12-29): the sliders are beside the
    # last two, and Preview Overlay is over the picture, at its right end.
    sizes = tab.size_controls
    assert abs(middle(sizes.height) - middle(tab._screen_combo)) <= 4
    assert abs(middle(sizes.width) - middle(tab._hotkey_edit)) <= 4
    steps = [middle(low) - middle(high) for high, low in zip(controls, controls[1:])]
    assert max(steps) - min(steps) <= 2
    sample = tab._sample_btn
    assert abs(middle(sample) - middle(tab._picture_hint)) <= 2
    assert sample.mapTo(tab, QPoint(0, sample.height())).y() < tab._picture.mapTo(tab, QPoint()).y()
    assert left(sample) + sample.width() == left(sizes.reset) + sizes.reset.width()


# -- the screen the drawer docks to (#680) ---------------------------------------------------

@pytest.fixture
def connected(monkeypatch):
    """The connected screens, which the test plugs in and out: one Windows has
    no name for, and one of two alike."""
    screens = [_screen("\\\\.\\DISPLAY1", ""), _screen("LG (1)", "7")]
    monkeypatch.setattr("src.gui.sco_detach._screens", lambda: list(screens))
    return screens


def _screen(name, serial, area=QRect(0, 0, 1600, 900)):
    return SimpleNamespace(
        name=lambda: name, manufacturer=lambda: "", model=lambda: name.partition(" (")[0],
        serialNumber=lambda: serial, geometry=lambda: area, availableGeometry=lambda: area)


def _pick(combo, row) -> None:
    """Pick a row in the open list, the one that shows already too."""
    combo.showPopup()
    view = combo.view()
    view.setCurrentIndex(view.model().index(row, 0))
    QTest.keyClick(view, Qt.Key.Key_Return)


def _choices(combo) -> list[tuple[str, str]]:
    return [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]


def test_the_overlay_screen_is_picked_from_the_connected_ones(qapp, connected):
    """The game's first, as it starts, then each by its name. A pick is saved
    and told, and Arrange's own list keeps its own."""
    tab = OverlayTab()
    told = []
    tab.options_changed.connect(lambda: told.append(AppSettings.get_sco_drawer_screen()))
    first, second = map(monitor_text, connected)
    assert _choices(tab._screen_combo) == [
        ("Game's screen", ""), ("DISPLAY1", first), ("LG (1)", second)]
    assert tab._screen_combo.currentData() == ""
    tab._screen_combo.setCurrentIndex(2)
    assert told == [second]
    assert AppSettings.get_sco_arrange_screen() == tab._arrange_screen_combo.currentData() == ""
    assert OverlayTab()._screen_combo.currentText() == "LG (1)"         # the next start
    connected[1] = _screen("LG", "7")                                   # with its twin off
    assert OverlayTab()._screen_combo.currentText() == "LG"
    tab._screen_combo.setCurrentIndex(0)
    assert told == [second, ""]


def test_a_picked_screen_that_is_gone_stays_picked(qapp, connected):
    """Unplugged, the list says where the drawer is now, the game's screen, and
    nothing is saved over the pick, so it is back with the monitor."""
    picked = monitor_text(connected[1])
    AppSettings.set_sco_drawer_screen(picked)
    tab = OverlayTab()
    told = []
    tab.options_changed.connect(lambda: told.append(1))
    screen = QApplication.primaryScreen()
    gone = connected.pop()
    qapp.screenRemoved.emit(screen)
    assert tab._screen_combo.currentData() == "" and tab._screen_combo.count() == 2
    assert AppSettings.get_sco_drawer_screen() == picked
    connected.append(gone)
    qapp.screenAdded.emit(screen)
    assert tab._screen_combo.currentData() == picked
    assert told == []


def test_a_picked_screen_that_is_gone_can_be_let_go(qapp, connected):
    """The list reads Game's screen by then, so that is no change in it. Picked
    in the list it counts all the same, and once."""
    AppSettings.set_sco_drawer_screen(monitor_text(connected.pop()))
    tab = OverlayTab()
    told = []
    tab.options_changed.connect(lambda: told.append(AppSettings.get_sco_drawer_screen()))
    tab.show()
    try:
        _pick(tab._screen_combo, 0)
        assert told == [""]
        _pick(tab._screen_combo, 0)                         # nothing left to let go
        assert told == [""]
        _pick(tab._screen_combo, 1)
        assert told == ["", monitor_text(connected[0])]
    finally:
        tab.hide()


def test_the_arrange_screen_that_is_gone_can_be_let_go_too(qapp, connected):
    AppSettings.set_sco_arrange_screen(connected.pop().name())
    tab = OverlayTab()
    combo = tab._arrange_screen_combo
    assert combo.currentData() == "" != AppSettings.get_sco_arrange_screen()
    tab.show()
    try:
        _pick(combo, 0)
        assert AppSettings.get_sco_arrange_screen() == ""
        _pick(combo, 1)
        assert AppSettings.get_sco_arrange_screen() == connected[0].name()
    finally:
        tab.hide()


def test_the_overlay_screen_goes_with_the_drawer(tab):
    """It says what it does, and is greyed out without the drawer."""
    for widget in (tab._screen_label, tab._screen_combo):
        assert widget.toolTip() == tr("overlay.drawer_screen_hint") != ""
        assert widget.isEnabled()
    assert tab._screen_label.text() == "Overlay screen"
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert not tab._screen_label.isEnabled() and not tab._screen_combo.isEnabled()


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_help_names_the_overlay_screen_as_the_tab_does(language):
    i18n.set_language(language)
    root = Path(__file__).resolve().parent.parent
    path = root / ("docs" if language == "english" else f"languages/{language}") / "HELP.md"
    [bullet] = [line for line in path.read_text(encoding="utf-8").splitlines()
                if line.startswith("- **") and f"**{tr('overlay.transparency')}**" in line]
    for key in ("overlay.drawer_screen", "sco.telemetry_screen_game"):
        assert f"**{tr(key)}**" in bullet


def test_a_drop_down_on_its_own_is_never_squeezed_under_its_text(qapp):
    """Qt works the least width out once, here before there is a choice."""
    picker = RowPicker()
    picker.minimumSizeHint()
    picker.addItem("x" * 40)
    assert pump_until_still(picker.minimumSizeHint)
    picker.resize(picker.minimumSizeHint())
    assert _room_for_text(picker) >= picker.fontMetrics().horizontalAdvance("x" * 40)


# -- the page in its window -------------------------------------------------------------------

def test_the_columns_stack_where_both_do_not_fit(tab):
    """From wide to narrow: the picture shrinks first, then the columns go
    under each other, and the sound's controls drop to a line of their own.
    Nothing ever runs off to the side."""
    side, stacked = QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.TopToBottom
    area = tab.findChild(QScrollArea)
    # The tests' font is so wide that the rows under the picture would keep it
    # from ever getting smaller: Transparency's, Landscape's, the one that scales
    # undocked tabs, and Overlay height's and width's, which end in Reset. So would
    # Preview Overlay beside what the picture says.
    tab._transparency_slider.setFixedWidth(10)
    tab._scale_with_window.setFixedWidth(10)
    tab._landscape.setFixedWidth(10)
    tab._sample_btn.setFixedWidth(10)
    for part in (tab._height_label, tab._width_label, tab.size_controls.reset):
        part.setFixedWidth(10)
    tab.show()

    def at(width):
        tab.resize(width, 800)
        for _ in range(5):                                            # it settles a pass later
            QApplication.processEvents()
        return (tab._columns.direction(), tab._picture.width(), tab._alert_lines.direction(),
                area.horizontalScrollBar().maximum())

    at(300)
    least = area.widget().minimumSizeHint().width() + 20              # and the scroll bar
    seen = [at(width) for width in (*range(3000, least, -40), least)]
    assert {s[3] for s in seen} == {0}
    beside = [s for s in seen if s[0] == side]
    under = seen[len(beside):]
    assert beside and under and {s[0] for s in under} == {stacked}    # it changes once
    pictures = [s[1] for s in beside]
    assert pictures[0] == ScreenPicture.LARGEST and pictures == sorted(pictures, reverse=True)
    assert ScreenPicture.SMALLEST <= pictures[-1] < ScreenPicture.LARGEST
    assert under[0][1] == ScreenPicture.LARGEST
    assert seen[0][2] == side
    assert at(3000) == seen[0]                                        # and back again
    # The sound's controls: wide enough not to fit beside the other alerts.
    tab._sound_preview.setMinimumWidth(least - 600)
    tab._arrange()
    assert at(least)[2:] == (stacked, 0)
    assert at(3000)[2] == side


def test_the_page_fits_the_first_time_it_shows(qapp):
    """A start in a narrow window: the page was as wide as its parts had
    needed before they first showed, and kept a scroll bar under it until the
    window was resized. Each width gets a tab of its own."""
    seen = set()
    for width in range(1000, 2500, 125):
        tab = OverlayTab()
        tab._read_telemetry.setChecked(width % 250 == 0)
        tab.resize(width, 900)
        tab.show()
        assert _at_rest(tab)
        area = tab.findChild(QScrollArea)

        def shape():
            return (tab._columns.direction(), tab._picture.width(), tab._alert_lines.direction(),
                    area.horizontalScrollBar().maximum())

        first = shape()
        assert first[3] == 0, width
        tab.resize(width + 300, 900)
        QTest.qWait(1)
        tab.resize(width, 900)
        assert _at_rest(tab) and shape() == first, width
        seen.add(first[0])
        tab.hide()
        tab.deleteLater()
    assert len(seen) == 2                     # stacked and side by side were both tried


@pytest.mark.parametrize("at_once", [True, False])
def test_a_longer_text_moves_what_no_longer_fits(tab, at_once):
    """Without a resize. It goes by what its parts need now: sizes from before
    the change once left the page too wide for a window that just opened."""
    tab.show()
    tab.resize(3000, 900)
    assert _at_rest(tab)
    for text, direction in (("x" * 400, QBoxLayout.Direction.TopToBottom),
                            ("Test", QBoxLayout.Direction.LeftToRight)):
        assert tab._alert_lines.direction() != direction
        tab._sound_preview.setText(text)
        if at_once:
            tab._arrange()
        else:
            assert _at_rest(tab)
        assert tab._alert_lines.direction() == direction


@pytest.mark.parametrize("width", [3000, 1400])
def test_the_alerts_sit_together(tab, width):
    """On one line or two, side by side from the left, none of them stretched
    over the room that is left."""
    tab.resize(width, 800)
    tab.show()
    for _ in range(5):
        QApplication.processEvents()
    alerts = [tab._checks[name] for name in tab._checks if name.startswith("alert_")]
    row = [*alerts, tab._sound_combo, tab._sound_preview]
    for widget in row:
        assert widget.width() <= widget.sizeHint().width() + 2
    lines = {}
    for widget in row:
        at = widget.mapTo(tab, widget.rect().topLeft())
        middle = at.y() + widget.height() // 2
        line = next((y for y in lines if abs(y - middle) < 8), middle)
        lines.setdefault(line, []).append((at.x(), at.x() + widget.width()))
    assert len(lines) == (1 if tab._alert_lines.direction() == QBoxLayout.Direction.LeftToRight
                          else 2)
    for spans in lines.values():
        gaps = [left - right for (_, right), (left, _) in zip(spans, spans[1:])]
        assert all(0 <= gap < 40 for gap in gaps), gaps


def test_the_page_fits_a_1080p_screen(tab):
    """The tab as it was took 1193 px and showed two thirds of itself. The
    window leaves a tab about 794 px on a 1080p screen."""
    # Twice as long in the tests' font as in Windows', where it is no wider
    # than the picture's row of settings needs anyway.
    tab._scale_with_window.setFixedWidth(260)
    tab.resize(1900, 794)
    tab.show()
    QApplication.processEvents()
    assert tab._page.parentWidget().minimumSizeHint().height() <= 794


@pytest.mark.parametrize("theme", ["light", "dark", "scle", "odw"])
def test_a_theme_swap_recolors_it(tab, theme, monkeypatch):
    from src.gui import overlay_tab
    from src.gui import theme as themes
    palette = themes._palette_for(theme)
    monkeypatch.setattr(overlay_tab, "get_title_color", lambda: "#123456")
    tab.setPalette(palette)
    tab.refresh_styles()
    light = theme == "light"
    assert tab._telemetry_links[PREFIX + "ship"].styleSheet().count(
        "#9c4a00" if light else "#ff9800") == 1
    assert edge_color(palette) in tab._card.styleSheet()
    assert edge_color(palette) in tab._hotkey_edit.styleSheet()
    assert "#123456" in tab._safety.text()


# -- MainWindow's side ---------------------------------------------------------------------------

@pytest.fixture
def window():
    me = MagicMock()
    for name in ("_set_sco_own_window", "_sco_drawer", "_toggle_sco_sample",
                 "_on_sco_watched_picked", "_on_sco_watched_ticked"):
        setattr(me, name, getattr(MainWindow, name).__get__(me))
    me._saved_sco_detached_tabs = MainWindow._saved_sco_detached_tabs
    me._save_sco_detached_tabs = MainWindow._save_sco_detached_tabs
    return me


def test_own_window_before_the_first_start_is_only_saved(qapp, window, monkeypatch):
    """The overlay is built on its first start, and reads the saved state then."""
    area = QRect(100, 0, 1600, 900)
    screen = SimpleNamespace(availableGeometry=lambda: area)
    monkeypatch.setattr("src.gui.game_screen.game_screen", lambda: screen)
    window._sco_overlay = None
    window._set_sco_own_window("minerals", True)
    window._set_sco_own_window("finder", True)
    tabs = parse_detached(AppSettings.get_sco_detached_tabs()).tabs
    assert set(tabs) == {"minerals", "finder"}
    for x, y, w, h in tabs.values():                                  # across from the drawer
        assert area.contains(QRect(x, y, w, h)) and x < area.center().x()
    assert tabs["minerals"][:2] != tabs["finder"][:2]                 # not on top of each other
    before = tabs["minerals"]
    window._set_sco_own_window("minerals", True)                      # already out: where it is
    assert parse_detached(AppSettings.get_sco_detached_tabs()).tabs["minerals"] == before
    AppSettings.set_sco_drawer_position("middle_left")
    window._set_sco_own_window("minerals", False)
    window._set_sco_own_window("commodity", True)
    tabs = parse_detached(AppSettings.get_sco_detached_tabs()).tabs
    assert set(tabs) == {"finder", "commodity"}
    assert tabs["commodity"][0] > area.center().x()
    assert window.overlay_tab.refresh_layouts.call_count == 5


def test_own_window_before_the_first_start_is_on_the_overlays_screen(qapp, window, monkeypatch):
    """#680: across from the drawer, so on the screen the drawer will dock to."""
    game, other = (_screen("game", "1", QRect(0, 0, 1600, 900)),
                   _screen("other", "2", QRect(1600, 0, 1600, 900)))
    monkeypatch.setattr("src.gui.game_screen.game_screen", lambda: game)
    monkeypatch.setattr("src.gui.sco_detach._screens", lambda: [game, other])
    window._sco_overlay = None
    AppSettings.set_sco_drawer_screen(monitor_text(other))
    window._set_sco_own_window("minerals", True)
    AppSettings.set_sco_drawer_screen(monitor_text(_screen("unplugged", "3")))
    window._set_sco_own_window("finder", True)
    tabs = parse_detached(AppSettings.get_sco_detached_tabs()).tabs
    assert other.availableGeometry().contains(QRect(*tabs["minerals"]))
    assert game.availableGeometry().contains(QRect(*tabs["finder"]))


def test_own_window_goes_through_a_built_drawer(window):
    window._set_sco_own_window("minerals", True)
    window._sco_overlay.drawer.set_own_window.assert_called_once_with("minerals", True)
    assert AppSettings.get_sco_detached_tabs() == ""
    window.overlay_tab.refresh_layouts.assert_called_once_with()


def test_the_drawer_gives_a_tab_its_window_and_takes_it_back(qapp):
    drawer = BlueprintDrawer()
    heard = []
    drawer.layouts_changed.connect(lambda: heard.append(AppSettings.get_sco_detached_tabs()))
    drawer.set_own_window("minerals", True)
    assert drawer.is_detached("minerals") and '"minerals"' in heard[-1]
    drawer.set_own_window("minerals", True)                           # nothing to do, nothing saved
    assert len(heard) == 1
    drawer.set_own_window("minerals", False)
    assert not drawer.is_detached("minerals") and '"minerals"' not in heard[-1]
    drawer.deleteLater()


def test_the_sample_comes_and_goes_with_the_button(window):
    overlay = window._sco_overlay
    overlay.showing_sample.return_value = False
    window._toggle_sco_sample()
    window._ready_sco_overlay.assert_called_once_with()               # fed, as for a start
    window._apply_sco_options.assert_called_once_with()               # and set as the tab is
    overlay.show_sample.assert_called_once_with()
    overlay.start.assert_not_called()
    overlay.showing_sample.return_value = True
    window._toggle_sco_sample()
    overlay.hide_sample.assert_called_once_with()
    assert overlay.show_sample.call_count == 1


def test_the_watch_list_stays_the_same_in_both_places(window):
    window._on_sco_watched_picked({"gold"})                           # on the tab, saved there
    window._sco_overlay.set_watched_minerals.assert_called_once_with({"gold"})
    window._on_sco_watched_ticked({"beryl"})                          # in the drawer
    assert AppSettings.get_sco_watched_minerals() == {"beryl"}
    window.overlay_tab.set_watched.assert_called_once_with({"beryl"})
    window._sco_overlay = None
    window._on_sco_watched_picked({"gold"})                           # none yet to tell
