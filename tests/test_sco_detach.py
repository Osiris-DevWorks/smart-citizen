"""Detached SCO drawer tabs and their saved layouts (#631,
``src/gui/sco_detach.py`` and the drawer's side in ``sco_overlay.py``),
offscreen with settings in ``tmp_profile``: dragging a tab off, putting it
back, the Layouts tab, arranging, saving and using layouts, what is saved
and when the windows show."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QGuiApplication, QMouseEvent

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui import sco_detach as sd  # noqa: E402
from src.gui.main_window import MainWindow  # noqa: E402
from src.gui.sco_cockpit import PAGES  # noqa: E402
from src.gui.sco_overlay import (  # noqa: E402
    DRAWER_ALPHA, LAYOUTS_TAB, SECTION_ICONS, BlueprintDrawer, ScoOverlay, _rgba,
)
from src.utils.i18n import tr  # noqa: E402
from src.utils.sco_layouts import DetachedTabs, parse_detached, parse_layouts  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402

pytestmark = [pytest.mark.unit]


# The tabs a new drawer has: the cockpit's pages come with Enable advanced game
# telemetry (4.1.0, test_sco_cockpit.py).
TABS = [name for name in SECTION_ICONS if name not in PAGES]


@pytest.fixture
def drawer(qapp, tmp_profile):
    widget = BlueprintDrawer()
    widget.show_docked()
    yield widget
    for window in list(widget._detached.values()):
        window.hide()
        window.deleteLater()
    widget.hide()
    widget.deleteLater()


def _area() -> QRect:
    return QGuiApplication.primaryScreen().availableGeometry()


def _far_from(drawer) -> QPoint:
    """A point on the screen well away from the drawer."""
    area = _area()
    centre = drawer.frameGeometry().center()
    x = area.left() + 60 if centre.x() > area.center().x() else area.right() - 400
    return QPoint(x, area.top() + 60)


def _saved():
    return parse_detached(AppSettings.get_sco_detached_tabs(), set(SECTION_ICONS))


def _mouse(kind, pos: QPoint, buttons, button=Qt.MouseButton.LeftButton, global_pos=None):
    local = QPointF(pos)
    return QMouseEvent(kind, local, QPointF(global_pos or pos), button, buttons,
                       Qt.KeyboardModifier.NoModifier)


def _tab_point(drawer, name) -> QPoint:
    """A point well inside tab *name*: the middle of the points that hit it."""
    bar = drawer._handle
    hits = [QPoint(x, y) for y in range(bar.height()) for x in range(bar.width())
            if bar.tab_at(QPointF(x, y)) == name]
    assert hits, name
    middle = QPoint(sum(p.x() for p in hits) // len(hits), sum(p.y() for p in hits) // len(hits))
    assert bar.tab_at(QPointF(middle)) == name
    return middle


def _drag_tab(drawer, name, to: QPoint) -> None:
    bar = drawer._handle
    start = _tab_point(drawer, name)
    held = Qt.MouseButton.LeftButton
    bar.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, start, held))
    step = start + QPoint(40, 40)
    bar.mouseMoveEvent(_mouse(QEvent.Type.MouseMove, step, held, Qt.MouseButton.NoButton,
                              global_pos=to))
    bar.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, step, Qt.MouseButton.NoButton,
                                 global_pos=to))


def test_the_layouts_switch_hides_its_tab(drawer):
    """The Overlay tab's Layouts switch (#646): off, the tab is gone and an
    open Layouts page closes; on, it is back after the sections."""
    drawer.open_section(LAYOUTS_TAB)
    drawer.set_show_layouts(False)
    assert LAYOUTS_TAB not in drawer._handle.sections and not drawer.is_open()
    drawer.set_sections(["minerals"])
    assert drawer._handle.sections == ["minerals"]
    drawer.set_show_layouts(True)
    assert drawer._handle.sections == ["minerals", LAYOUTS_TAB]


def test_layouts_is_the_last_tab(drawer):
    assert drawer._handle.sections == [*TABS, LAYOUTS_TAB]
    assert LAYOUTS_TAB not in SECTION_ICONS
    assert drawer._handle.draggable == set(SECTION_ICONS)
    drawer.open_section(LAYOUTS_TAB)
    assert drawer.is_open() and drawer._sections.currentWidget() is drawer._layouts_page
    drawer.set_sections(["minerals"])                   # the switches leave it open
    assert drawer.is_open() and drawer._handle.sections == ["minerals", LAYOUTS_TAB]


def test_dragging_a_tab_off_the_drawer_gives_it_a_window(drawer):
    to = _far_from(drawer)
    drawer.open_section("minerals")
    _drag_tab(drawer, "minerals", to)
    assert drawer.is_detached("minerals")
    assert "minerals" not in drawer._handle.sections
    assert not drawer.is_open()                         # it was open on it
    window = drawer._detached["minerals"]
    page = window.page
    assert page.window() is window
    assert window.geometry().topLeft() == to - sd.DROP_OFFSET
    assert not window.isVisible()                       # until the overlay shows it
    assert drawer._ghost is not None and not drawer._ghost.isVisible()
    state = _saved()
    assert list(state.tabs) == ["minerals"] and state.arrangement == "free"
    assert tr("sco.section_minerals") == window.windowTitle()


def test_a_tab_let_go_over_the_drawer_stays(drawer):
    _drag_tab(drawer, "crafting", drawer.frameGeometry().center())
    assert not drawer.is_detached("crafting")
    assert drawer._handle.sections == [*TABS, LAYOUTS_TAB]


def test_a_click_still_opens_and_layouts_cannot_be_dragged(drawer):
    bar = drawer._handle
    point = _tab_point(drawer, LAYOUTS_TAB)
    held = Qt.MouseButton.LeftButton
    bar.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, point, held))
    bar.mouseMoveEvent(_mouse(QEvent.Type.MouseMove, point + QPoint(50, 50), held,
                              Qt.MouseButton.NoButton, global_pos=_far_from(drawer)))
    bar.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, point + QPoint(50, 50),
                                 Qt.MouseButton.NoButton))
    assert drawer._current == LAYOUTS_TAB              # a click, not a drag
    assert drawer._ghost is None


def test_the_window_x_and_a_drop_on_the_drawer_put_it_back(drawer):
    assert drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["finder"]
    page = window.page
    window._close.click()
    assert not drawer.is_detached("finder")
    assert drawer._handle.sections == [*TABS, LAYOUTS_TAB]           # its old place
    drawer.open_section("finder")
    assert drawer._sections.currentWidget() is page
    assert _saved().tabs == {}

    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    drawer._detached["finder"].dropped.emit("finder", drawer.frameGeometry().center())
    assert not drawer.is_detached("finder")


def test_a_window_dropped_elsewhere_stays_and_is_saved_free(drawer):
    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    drawer._arrangement = "tile"
    window = drawer._detached["finder"]
    window.move(window.pos() + QPoint(20, 30))
    window.dropped.emit("finder", window.geometry().center())
    assert drawer.is_detached("finder")
    state = _saved()
    assert state.arrangement == "free"
    assert state.tabs["finder"][:2] == (window.x(), window.y())


def test_a_section_cannot_leave_twice_and_layouts_cannot_leave(drawer):
    rect = QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE)
    assert drawer.detach_section("minerals", rect)
    assert not drawer.detach_section("minerals", rect)
    assert not drawer.detach_section(LAYOUTS_TAB, rect)
    assert not drawer.detach_section("no_such_section", rect)


def test_the_windows_show_with_the_drawer_and_their_section(drawer):
    drawer.detach_section("minerals", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["minerals"]
    drawer.set_detached_visible(True)
    assert window.isVisible()
    drawer.set_sections([n for n in SECTION_ICONS if n != "minerals"])
    assert not window.isVisible()                       # its switch off
    drawer.set_sections(list(SECTION_ICONS))
    assert window.isVisible()
    drawer.set_detached_visible(False)
    assert not window.isVisible()


def test_the_overlay_shows_and_hides_them(qapp, tmp_profile):
    overlay = ScoOverlay()
    drawer = overlay.drawer
    drawer.detach_section("crafting", QRect(QPoint(50, 50), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["crafting"]
    overlay.start()
    assert window.isVisible()
    overlay.set_options({AppSettings.SCO_DRAWER: False})
    assert not window.isVisible()                       # the drawer switched off
    overlay.set_options({AppSettings.SCO_DRAWER: True})
    assert window.isVisible()
    overlay.stop()
    assert not window.isVisible()


def test_on_the_game_screen_it_floats_in_the_drawers_look(drawer):
    drawer.detach_section("minerals", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["minerals"]
    drawer.set_detached_visible(True)
    assert window.floating
    assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert _rgba(drawer._colors.background, DRAWER_ALPHA) in window._frame.styleSheet()
    drawer.set_pass_through(True)
    assert window.pass_through
    window.set_floating(False)                          # as on another monitor
    assert not window.pass_through
    assert not window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert window.isVisible()
    assert _rgba(drawer._colors.background, sd.SOLID_ALPHA) in window._frame.styleSheet()
    window.set_pass_through(True)                       # never off the game's screen
    assert not window.pass_through


def _off_the_game_screen(drawer, monkeypatch, name):
    """Section *name* detached and shown on a screen the game is not on."""
    monkeypatch.setattr(drawer, "_on_docked_screen", lambda _rect: False)
    drawer.detach_section(name, QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    drawer.set_detached_visible(True)
    window = drawer._detached[name]
    assert not window.floating
    return window


def _layout_full(drawer, name):
    """The tabs saved layout *name* has in full screen."""
    return next(x for x in drawer.layouts() if x.name == name).state.full


def test_full_screen_is_greyed_out_on_the_game_screen(drawer):
    drawer.detach_section("minerals", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["minerals"]
    drawer.set_detached_visible(True)
    assert window.floating
    assert not window.full_screen_allowed()
    # Still enabled, so its tooltip shows and a click never moves the window.
    assert window._full.isEnabled()
    assert window._full.toolTip() == tr("sco.detached_full_screen_game")
    window._full.click()
    assert not window.is_full_screen()
    window.set_full_screen(True)                        # asked anyway
    assert not window.is_full_screen()
    assert _saved().full == set()


def test_with_the_game_closed_full_screen_works_on_its_screen(drawer):
    drawer.detach_section("minerals", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["minerals"]
    drawer.set_detached_visible(True)
    drawer.set_game_running(False)                      # the primary screen, no game
    assert window.floating and window.full_screen_allowed()
    assert window._full.toolTip() == tr("sco.detached_full_screen")
    window._full.click()
    assert window.is_full_screen()
    assert _saved().full == {"minerals"}
    drawer.set_game_running(True)                       # the game starts under it
    assert not window.is_full_screen()
    assert not window.full_screen_allowed()
    # A window detached while the game is closed knows it too.
    drawer.set_game_running(False)
    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    assert drawer._detached["finder"].full_screen_allowed()


def test_the_overlay_tells_the_drawer_whether_the_game_runs(qapp, tmp_profile, monkeypatch):
    game = {"screen": None}
    monkeypatch.setattr("src.gui.sco_overlay.running_game_screen", lambda: game["screen"])
    overlay = ScoOverlay()
    overlay.drawer.detach_section("crafting", QRect(QPoint(50, 50), sd.DETACHED_DEFAULT_SIZE))
    window = overlay.drawer._detached["crafting"]
    overlay.start()
    try:
        assert overlay.screen() is QGuiApplication.primaryScreen()
        assert not window.game_running
        game["screen"] = QGuiApplication.primaryScreen()
        overlay._follow_game_screen()
        assert window.game_running
    finally:
        overlay.stop()


def test_full_screen_fills_its_screen_and_goes_back(drawer, monkeypatch):
    window = _off_the_game_screen(drawer, monkeypatch, "finder")
    before = window.geometry()
    assert window.full_screen_allowed()
    assert window._full.toolTip() == tr("sco.detached_full_screen")
    window._full.click()
    assert window.is_full_screen()
    assert window.windowState() & Qt.WindowState.WindowFullScreen
    assert window._full.toolTip() == tr("sco.detached_exit_full_screen")
    assert not window._grip.isVisibleTo(window)
    state = _saved()                                    # saved with its normal rect
    assert state.full == {"finder"} and QRect(*state.tabs["finder"]) == before
    assert state.arrangement == "free"
    window._full.click()
    assert not window.is_full_screen()
    assert window.geometry() == before
    assert window._grip.isVisibleTo(window)
    assert _saved().full == set()


def test_esc_leaves_full_screen_and_the_title_does_not_drag_it(drawer, monkeypatch):
    from PyQt6.QtGui import QKeyEvent
    window = _off_the_game_screen(drawer, monkeypatch, "finder")
    window.set_full_screen(True)
    at = window.geometry()
    press = _mouse(QEvent.Type.MouseButtonPress, QPoint(5, 5), Qt.MouseButton.LeftButton)
    assert window.eventFilter(window._title, press)
    assert window._drag_from is None
    assert window.geometry() == at
    window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                   Qt.KeyboardModifier.NoModifier))
    assert not window.is_full_screen()


def test_the_game_coming_onto_its_screen_ends_full_screen(drawer, monkeypatch):
    window = _off_the_game_screen(drawer, monkeypatch, "minerals")
    before = window.geometry()
    window.set_full_screen(True)
    window.set_floating(True)
    assert not window.is_full_screen()
    assert window.geometry() == before
    assert not window.full_screen_allowed()


def test_full_screen_comes_back_from_a_layout_and_arranging_ends_it(drawer, monkeypatch):
    window = _off_the_game_screen(drawer, monkeypatch, "commodity")
    window.set_full_screen(True)
    page = drawer._layouts_page
    page._name.setText("Trading")
    page._save.click()
    assert _layout_full(drawer, "Trading") == {"commodity"}
    window.set_full_screen(False)
    assert drawer.use_layout("Trading")
    assert drawer._detached["commodity"].is_full_screen()
    assert _saved().full == {"commodity"}
    page._tile.click()
    assert not drawer._detached["commodity"].is_full_screen()
    assert _saved().full == set()


def test_only_its_search_boxes_take_the_keyboard(drawer):
    from PyQt6.QtWidgets import QWidget

    from src.gui.sco_overlay import DrawerSearch
    drawer.detach_section("minerals", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["minerals"]
    takers = [w for w in window.findChildren(QWidget)
              if w.focusPolicy() != Qt.FocusPolicy.NoFocus and w.isVisibleTo(window)
              and not isinstance(w, (DrawerSearch, sd.QSizeGrip))]
    assert takers == []
    assert drawer._layouts_page._name.focusPolicy() != Qt.FocusPolicy.NoFocus
    assert all(w.focusPolicy() == Qt.FocusPolicy.NoFocus
               for w in (drawer._layouts_page._list, drawer._layouts_page._tile,
                         drawer._layouts_page._save))


def test_tile_and_single_column_arrange_the_windows(drawer):
    area = _area()
    for name in ("minerals", "crafting", "finder"):
        drawer.detach_section(name, QRect(QPoint(5, 5), sd.DETACHED_DEFAULT_SIZE))
    drawer._layouts_page._tile.click()
    state = _saved()
    assert state.arrangement == "tile" and state.screen == ""
    rects = [QRect(*state.tabs[n]) for n in ("minerals", "crafting", "finder")]
    assert all(area.contains(r) for r in rects)
    assert rects[0].top() == rects[1].top() and rects[2].top() > rects[0].top()
    drawer._layouts_page._column.click()
    state = _saved()
    assert state.arrangement == "column"
    lefts = {state.tabs[n][0] for n in state.tabs}
    assert len(lefts) == 1
    # The drawer docks middle right: the column goes down the left edge.
    assert lefts == {area.left() + sd.ARRANGE_GAP}


def test_arranging_leaves_no_room_for_a_tab_that_is_switched_off(drawer):
    """Its window does not show. It keeps its place, for when the tab is back."""
    for name, x in (("minerals", 20), ("finder", 60), ("commodity", 100)):
        drawer.detach_section(name, QRect(x, 20, 300, 300))
    drawer.set_sections(["minerals", "crafting", "commodity"])
    drawer.arrange("tile", "")
    two = sd.arranged_state(["minerals", "commodity"], "tile", "", None, "right").tabs
    state = drawer.detached_state()
    assert {name: state.tabs[name] for name in two} == two
    assert state.tabs["finder"] == (60, 20, 300, 300)
    assert parse_detached(AppSettings.get_sco_detached_tabs()).tabs == state.tabs
    drawer.set_sections(["crafting"])
    drawer.arrange("column", "")                    # none of them shows
    assert drawer.detached_state().tabs == state.tabs


def test_arranging_leaves_a_full_screen_window_that_is_switched_off(drawer):
    drawer.set_game_running(False)
    for name, x in (("minerals", 20), ("finder", 60)):
        drawer.detach_section(name, QRect(x, 20, 300, 300))
        drawer._detached[name].set_full_screen(True)
    drawer.set_sections(["minerals", "crafting"])
    drawer.arrange("tile", "")
    assert drawer.detached_state().full == {"finder"}


def test_arranging_before_the_overlay_was_built_does_the_same(qapp, monkeypatch, tmp_profile):
    AppSettings.set_sco_option("drawer_minerals", True)
    AppSettings.set_sco_option("drawer_finder", False)
    AppSettings.set_sco_option("drawer_commodity", True)
    saved = []
    window = MagicMock()
    window._sco_drawer.return_value = None
    places = (("minerals", 20), ("finder", 60), ("commodity", 100))
    window._saved_sco_detached_tabs.return_value = DetachedTabs(
        {name: (x, 20, 300, 300) for name, x in places})
    window._save_sco_detached_tabs.side_effect = saved.append
    MainWindow._arrange_sco_tabs(window, "tile", "")
    [state] = saved
    two = sd.arranged_state(["minerals", "commodity"], "tile", "", None, "right").tabs
    assert state.tabs == {**two, "finder": (60, 20, 300, 300)}


def test_arrange_buttons_need_a_detached_tab(drawer):
    assert not drawer._layouts_page._tile.isEnabled()
    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    assert drawer._layouts_page._tile.isEnabled()


def test_saving_and_using_layouts(drawer):
    page = drawer._layouts_page
    drawer.detach_section("minerals", QRect(QPoint(40, 40), sd.DETACHED_DEFAULT_SIZE))
    page._name.setText("Mining")
    page._save.click()
    assert [x.name for x in drawer.layouts()] == ["Mining"]
    assert page._list.count() == 1
    # Placed by hand: named by the screen its first window is on.
    screen = QGuiApplication.screenAt(QPoint(41, 41))
    assert page._list.item(0).text() == tr(
        "sco.layout_label", name="Mining", screen=sd.screen_label(screen.name()),
        arrangement=tr("sco.arrange_free"))
    drawer.attach_all()
    drawer.detach_section("commodity", QRect(QPoint(90, 90), sd.DETACHED_DEFAULT_SIZE))
    page._name.setText("Trading")
    page._save.click()
    # Saving again under a saved name asks first.
    page._name.setText("mining")
    page._save.click()
    assert page._save.text() == tr("sco.layout_replace")
    assert [x.name for x in drawer.layouts()] == ["Mining", "Trading"]
    page._save.click()
    assert [x.name for x in drawer.layouts()] == ["mining", "Trading"]
    assert list(drawer.layouts()[0].state.tabs) == ["commodity"]
    # A click on a layout uses it.
    drawer.use_layout("Trading")
    page._list.itemClicked.emit(page._list.item(1))
    assert drawer.detached_names() == ["commodity"]
    drawer.attach_all()
    assert drawer.detached_names() == []
    assert drawer.use_layout("TRADING")
    assert drawer.detached_names() == ["commodity"]
    assert QRect(*_saved().tabs["commodity"]).topLeft() == QPoint(90, 90)
    assert not drawer.use_layout("nope")


def test_a_layout_with_no_tabs_out_puts_every_tab_back(drawer):
    drawer.save_layout("Drawer only")
    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    drawer.use_layout("Drawer only")
    assert drawer.detached_names() == []
    label = sd.layout_label(drawer.layouts()[0])
    assert label == tr("sco.layout_label_none", name="Drawer only")


def test_a_rect_on_no_screen_is_brought_onto_one(drawer):
    drawer.detach_section("finder", QRect(QPoint(-50000, -50000), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["finder"]
    assert _area().contains(window.geometry().topLeft())


def test_a_saved_state_comes_back_on_a_new_drawer(qapp, tmp_profile):
    first = BlueprintDrawer()
    first.detach_section("minerals", QRect(QPoint(70, 80), sd.DETACHED_DEFAULT_SIZE))
    first._save_detached()
    second = BlueprintDrawer()
    second.set_detached_state(_saved())
    assert second.detached_names() == ["minerals"]
    assert second._detached["minerals"].geometry().topLeft() == QPoint(70, 80)
    for d in (first, second):
        for w in d._detached.values():
            w.deleteLater()
        d.deleteLater()


def test_a_window_is_placed_no_lower_than_its_texts_need(drawer):
    """Qt keeps it that tall anyway. Asked for less a second time, as by the same layout again, it
    drew nothing more in the window."""
    drawer.detach_section("crafting", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["crafting"]
    window.place(QRect(_far_from(drawer), sd.DETACHED_MIN_SIZE))
    least = window.layout().minimumHeightForWidth(sd.DETACHED_MIN_SIZE.width())
    assert window.height() == least > sd.DETACHED_MIN_SIZE.height()
    # Scaled with its window it is as small as it is put.
    drawer.set_scale_with_window(True)
    window.place(QRect(_far_from(drawer), sd.DETACHED_MIN_SIZE))
    assert window.size() == sd.DETACHED_MIN_SIZE


def test_a_resize_by_the_player_is_saved_but_not_the_drawers_own(drawer, qapp):
    from tests.event_loop import pump_until
    drawer.detach_section("finder", QRect(QPoint(60, 60), sd.DETACHED_DEFAULT_SIZE))
    drawer.arrange("tile", "")
    drawer.set_detached_visible(True)
    window = drawer._detached["finder"]
    window.place(window.geometry())                    # the drawer's own: not reported
    assert _saved().arrangement == "tile"
    window.resize(window.width() - 30, window.height() - 30)
    assert pump_until(lambda: _saved().arrangement == "free", seconds=3)
    assert _saved().tabs["finder"][2] == window.width()


def test_the_settings_follow_the_drawer_and_layouts_changed_is_sent(drawer):
    heard = []
    drawer.layouts_changed.connect(lambda: heard.append(1))
    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    drawer._save_detached()
    drawer.save_layout("A")
    assert len(heard) == 2
    assert [x.name for x in parse_layouts(AppSettings.get_sco_tab_layouts())] == ["A"]


def test_arranged_state_off_the_overlay(qapp):
    state = sd.arranged_state(["minerals", "finder"], "column", "", None, "left")
    area = _area()
    assert state.arrangement == "column" and list(state.tabs) == ["minerals", "finder"]
    # The drawer on the left: the column goes down the right edge.
    x, _, width, _ = state.tabs["minerals"]
    assert x + width == area.right() + 1 - sd.ARRANGE_GAP
    assert sd.arranged_state([], "tile", "", None, "right").tabs == {}
    assert sd.column_side("right", True) == "left"
    assert sd.column_side("right", False) == "right"


def test_retranslate_names_the_windows_and_the_layouts_tab(drawer):
    from src.utils import i18n
    drawer.detach_section("finder", QRect(_far_from(drawer), sd.DETACHED_DEFAULT_SIZE))
    i18n.set_language("german")
    try:
        drawer.retranslate_ui()
        window = drawer._detached["finder"]
        assert window.windowTitle() == tr("sco.section_finder")
        assert drawer._layouts_page._tile.text() == "Kacheln"
    finally:
        i18n.set_language("english")
        drawer.retranslate_ui()
