"""A click that takes focus from Star Citizen stays where it was pressed
(#642, ``PressPin`` in ``src/gui/sco_overlay.py``).

In game the click activates the overlay's window, the game loses focus and
puts the pointer in the middle of the screen 5 to 11 ms later with the
button still down (measured, 16 presses in 16), and Qt hands that jump to
the pressed widget. A press on a drawer tab became a drag that dropped the
tab in the middle of the screen, and a detached window's X let go off
itself did nothing. Offscreen, Windows' messages are handed to
``nativeEvent`` as Qt hands them, and the mouse to each window as Windows
hands it over, so Qt picks the widget and keeps it for the press. Each fix
test has a control that shows the old behaviour."""

from __future__ import annotations

import ctypes
from ctypes import addressof, wintypes

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QGuiApplication, QMouseEvent
from PyQt6.QtWidgets import QApplication, QComboBox, QPushButton, QWidget

from src.gui import sco_detach as sd
from src.gui import sco_overlay
from src.gui.sco_overlay import BlueprintDrawer, PressPin, is_game_window, left_press_coming
from tests.event_loop import pump_until

pytestmark = [pytest.mark.unit]

GAME = 0x15057C                 # Star Citizen's window, as the fakes name it
OTHER = 0x2A0B6                 # another program's
HTCLIENT = 1
LEFT_CLICK = (sco_overlay.WM_LBUTTONDOWN << 16) | HTCLIENT
RIGHT_CLICK = (0x0204 << 16) | HTCLIENT                     # WM_RBUTTONDOWN
HELD = Qt.MouseButton.LeftButton
NONE = Qt.MouseButton.NoButton


@pytest.fixture
def front(monkeypatch):
    """The window in front, for both modules, and which window is the game."""
    state = {"window": GAME}
    for module in (sco_overlay, sd):
        monkeypatch.setattr(module, "foreground_window", lambda: state["window"])
        monkeypatch.setattr(module, "is_game_window", lambda hwnd: hwnd == GAME)
    return state


@pytest.fixture
def drawer(qapp, tmp_profile, front):
    widget = BlueprintDrawer()
    widget.show_docked()
    yield widget
    for window in list(widget._detached.values()):
        window.hide()
        window.deleteLater()
    widget.hide()
    widget.deleteLater()


def _native(window, message, lparam=0):
    """Hand *window* a Windows message the way Qt does: the event type and a
    pointer to a built ``MSG``."""
    msg = wintypes.MSG()
    msg.message = message
    msg.lParam = lparam
    return window.nativeEvent(b"windows_generic_MSG", sip.voidptr(addressof(msg)))


def _click_comes(window, front, taken_from):
    """Windows about to hand *window* a left click that takes focus from
    *taken_from*, as logged in game: the pointer moves over it while that
    window is in front, and by WM_MOUSEACTIVATE nothing is in front."""
    front["window"] = taken_from
    _native(window, sco_overlay.WM_MOUSEMOVE)
    front["window"] = 0
    _native(window, sco_overlay.WM_MOUSEACTIVATE, LEFT_CLICK)


def _mouse(window, kind, at: QPoint, buttons):
    """A mouse event at *at* on the desktop, handed to *window*'s native
    window as Windows hands it over, so Qt picks the widget (and keeps the
    pressed one for the moves and the release)."""
    button = NONE if kind == QEvent.Type.MouseMove else HELD
    local = QPointF(at - window.mapToGlobal(QPoint(0, 0)))
    QCoreApplication.sendEvent(window.windowHandle(), QMouseEvent(
        kind, local, QPointF(at), button, buttons, Qt.KeyboardModifier.NoModifier))


def _press_jump_release(window, at: QPoint, jump_to: QPoint) -> None:
    """A press at *at*, then the game's jump to *jump_to* with the button
    still down, and the release there."""
    _mouse(window, QEvent.Type.MouseButtonPress, at, HELD)
    _mouse(window, QEvent.Type.MouseMove, jump_to, HELD)
    _mouse(window, QEvent.Type.MouseButtonRelease, jump_to, NONE)


def _middle() -> QPoint:
    """Where the game puts the pointer: the middle of its screen."""
    return QGuiApplication.primaryScreen().geometry().center()


def _centre_of(widget) -> QPoint:
    return widget.mapToGlobal(widget.rect().center())


def _tab_point(drawer, name) -> QPoint:
    """A point well inside tab *name*, on the desktop."""
    bar = drawer._handle
    hits = [QPoint(x, y) for y in range(bar.height()) for x in range(bar.width())
            if bar.tab_at(QPointF(x, y)) == name]
    assert hits, name
    middle = QPoint(sum(p.x() for p in hits) // len(hits), sum(p.y() for p in hits) // len(hits))
    assert bar.tab_at(QPointF(middle)) == name
    return bar.mapToGlobal(middle)


def _detached(drawer, name="finder") -> sd.DetachedSectionWindow:
    """Section *name* in a window of its own, shown, away from the middle."""
    assert drawer.detach_section(name, QRect(QPoint(20, 20), sd.DETACHED_DEFAULT_SIZE))
    drawer.set_detached_visible(True)
    window = drawer._detached[name]
    assert window.isVisible() and not window.geometry().contains(_middle())
    return window


def _dropped_at(drawer) -> list:
    places = []
    drawer._handle.drag_dropped.connect(lambda _name, at: places.append(at))
    return places


# -- the drawer's tabs (the reported bug) -----------------------------------

def test_a_tab_click_from_the_game_opens_the_tab(drawer, front, slot_errors):
    """Hold F in game and click a closed tab: the game puts the pointer in the
    middle before the button comes up, and the tab opens instead of leaving
    the drawer there."""
    places = _dropped_at(drawer)
    _click_comes(drawer, front, GAME)
    assert drawer._press_pin.armed
    _press_jump_release(drawer, _tab_point(drawer, "minerals"), _middle())
    assert drawer.is_open() and drawer._current == "minerals"
    assert not drawer.is_detached("minerals") and places == [] and drawer._ghost is None
    assert not drawer._press_pin.armed
    assert slot_errors == []


def test_without_the_pin_the_games_jump_drags_the_tab_off(drawer, front):
    """The control, the bug as it was: the same press and jump with nothing
    pinning it drags the tab off and drops it in the middle. A click from
    another program is not pinned, so off the game a tab still leaves the
    drawer in one drag."""
    places = _dropped_at(drawer)
    _click_comes(drawer, front, OTHER)
    assert not drawer._press_pin.armed
    _press_jump_release(drawer, _tab_point(drawer, "minerals"), _middle())
    assert drawer.is_detached("minerals") and places == [_middle()]


def test_a_second_press_with_the_drawer_in_front_still_drags(drawer, front):
    """In game the first click opens the tab. With the drawer then in front
    (no WM_MOUSEACTIVATE, and no jump in game), pressing the tab again and
    dragging pulls it off: the pin let go after the first release."""
    _click_comes(drawer, front, GAME)
    _press_jump_release(drawer, _tab_point(drawer, "crafting"), _middle())
    assert drawer._current == "crafting" and not drawer._press_pin.armed
    QCoreApplication.processEvents()
    places = _dropped_at(drawer)
    _press_jump_release(drawer, _tab_point(drawer, "crafting"), _middle())
    assert drawer.is_detached("crafting") and places == [_middle()]


def test_a_check_box_click_from_the_game_ticks_it(drawer, front, slot_errors):
    """Any control in the open drawer, not only the tabs: a check box let go
    off itself did not change, and now the click lands where it was."""
    drawer.open_section("minerals")
    QCoreApplication.processEvents()
    box = drawer._decoder_check
    at = box.mapToGlobal(QPoint(8, box.height() // 2))          # on its tick box
    assert box.isChecked()
    _click_comes(drawer, front, OTHER)                          # the control first
    _press_jump_release(drawer, at, _middle())
    assert box.isChecked()
    _click_comes(drawer, front, GAME)
    _press_jump_release(drawer, at, _middle())
    assert not box.isChecked() and slot_errors == []


# -- detached windows ----------------------------------------------------------

def test_a_detached_windows_x_works_on_a_click_from_the_game(drawer, front, slot_errors):
    """The X put the section back only on a second click in game, since the
    first was let go in the middle of the screen (measured: 3 in 3)."""
    window = _detached(drawer)
    _click_comes(window, front, GAME)
    assert window._press_pin.armed
    _press_jump_release(window, _centre_of(window._close), _middle())
    assert not drawer.is_detached("finder") and slot_errors == []


def test_without_the_pin_the_x_let_go_off_itself_does_nothing(drawer, front):
    """The control: what testers saw in game."""
    window = _detached(drawer)
    _click_comes(window, front, OTHER)
    _press_jump_release(window, _centre_of(window._close), _middle())
    assert drawer.is_detached("finder")


def test_a_title_click_from_the_game_leaves_the_window_where_it_was(drawer, front):
    """The title moves the window: a click from the game leaves it in place
    and lets go where it was pressed, so it is never dropped on the drawer
    in the middle of the screen."""
    window = _detached(drawer)
    before = window.geometry()
    dropped = []
    window.dropped.connect(lambda _name, at: dropped.append(at))
    at = _centre_of(window._title)
    _click_comes(window, front, GAME)
    _press_jump_release(window, at, _middle())
    assert window.geometry() == before and dropped == [at]


def test_without_the_pin_the_jump_moves_the_window(drawer, front):
    """The control: the title follows the game's jump."""
    window = _detached(drawer)
    before = window.geometry()
    _click_comes(window, front, OTHER)
    _press_jump_release(window, _centre_of(window._title), _middle())
    assert window.geometry().topLeft() != before.topLeft()


# -- what arms the pin -----------------------------------------------------------

def test_only_a_left_click_taking_focus_from_the_game_is_pinned(drawer, front):
    """A right click, a click from another program and every other message
    leave the pin alone, and the window a click takes focus from is named
    to the hand-back as before (#585)."""
    named = []
    drawer.taking_focus.connect(named.append)
    pin = drawer._press_pin
    front["window"] = GAME
    _native(drawer, sco_overlay.WM_MOUSEACTIVATE, RIGHT_CLICK)
    assert not pin.armed
    front["window"] = OTHER
    _native(drawer, sco_overlay.WM_MOUSEACTIVATE, LEFT_CLICK)
    assert not pin.armed
    front["window"] = GAME
    for message in (sco_overlay.WM_MOUSEMOVE, sco_overlay.WM_LBUTTONDOWN, 0x0006):
        assert _native(drawer, message, LEFT_CLICK) == (False, 0)
    assert not pin.armed
    assert _native(drawer, sco_overlay.WM_MOUSEACTIVATE, LEFT_CLICK) == (False, 0)
    assert pin.armed                                    # the game in front at the click
    pin.disarm()
    _click_comes(drawer, front, GAME)                   # in game: nothing in front by then
    assert pin.armed
    assert named == [GAME, OTHER, GAME, GAME]


def test_a_detached_window_pins_a_click_from_the_game_on_any_screen(drawer, front):
    """Its hand-back still notes the window only while it floats on the
    game's screen, while a click from the game is pinned on any screen."""
    window = _detached(drawer)
    pin = window._press_pin
    _click_comes(window, front, OTHER)
    assert not pin.armed and window._hand_back_to == OTHER
    window._hand_back_to = 0
    window.floating = False                              # on another monitor
    _click_comes(window, front, GAME)
    assert pin.armed and window._hand_back_to == 0
    _native(window, sco_overlay.WM_MOUSEACTIVATE, RIGHT_CLICK)
    assert window._hand_back_to == 0


@pytest.fixture
def main_window(qapp):
    """Smart Citizen's own window, behind the game."""
    window = QWidget()
    window.show()
    yield int(window.winId())
    window.hide()
    window.deleteLater()


def _click_names(window, front, over, at_the_click) -> None:
    """A left click on *window* with *over* in front as the pointer moves
    over it, and *at_the_click* in front as Windows asks."""
    front["window"] = over
    _native(window, sco_overlay.WM_MOUSEMOVE)
    front["window"] = at_the_click
    _native(window, sco_overlay.WM_MOUSEACTIVATE, LEFT_CLICK)


def test_a_click_from_the_game_never_names_the_apps_own_window(drawer, front, main_window):
    """Windows can name Smart Citizen's main window as the one in front while
    it asks about a click made in game (#847, measured): the game, noted under
    the pointer, is the window left, and the press is pinned."""
    named = []
    drawer.taking_focus.connect(named.append)
    _click_names(drawer, front, over=GAME, at_the_click=main_window)
    assert named == [GAME] and drawer._press_pin.armed
    window = _detached(drawer)
    _click_names(window, front, over=GAME, at_the_click=main_window)
    assert (window.taken_from, window._hand_back_to) == (GAME, GAME)
    assert window._press_pin.armed


def test_a_click_with_the_app_really_in_front_names_it(drawer, front, main_window):
    """Smart Citizen in front under the pointer too: closing goes back to it."""
    named = []
    drawer.taking_focus.connect(named.append)
    _click_names(drawer, front, over=main_window, at_the_click=main_window)
    assert named == [main_window] and not drawer._press_pin.armed


def test_the_apps_own_window_with_nothing_noted_names_none(drawer, front, main_window):
    """A panel that opened under a pointer that has not moved: the window
    the overlay already keeps stays."""
    named = []
    drawer.taking_focus.connect(named.append)
    front["window"] = main_window
    _native(drawer, sco_overlay.WM_MOUSEACTIVATE, LEFT_CLICK)
    assert named == [0]


def test_hiding_a_window_lets_its_pin_go(drawer, front):
    _click_comes(drawer, front, GAME)
    window = _detached(drawer)
    _click_comes(window, front, GAME)
    assert drawer._press_pin.armed and window._press_pin.armed
    window.hide()
    drawer.hide()
    assert not drawer._press_pin.armed and not window._press_pin.armed


def test_left_press_coming_reads_the_click_from_the_high_word():
    msg = wintypes.MSG()
    for lparam, left in ((LEFT_CLICK, True), (RIGHT_CLICK, False), (0, False),
                         ((sco_overlay.WM_LBUTTONDOWN << 16) | 0xFFFE, True)):    # HTERROR
        msg.lParam = lparam
        assert left_press_coming(msg) is left, hex(lparam)


class _WindowUser32:
    """Each window's class and title, and what was asked."""

    def __init__(self, cls="CryENGINE", title="Star Citizen"):
        self.cls, self.title = cls, title
        self.calls = []

    def GetClassNameW(self, hwnd, buf, size):  # noqa: N802 (Windows' name)
        self.calls.append(("GetClassNameW", hwnd))
        assert size == len(buf)                          # never past the buffer
        buf.value = self.cls
        return len(self.cls)

    def GetWindowTextW(self, hwnd, buf, size):  # noqa: N802 (Windows' name)
        self.calls.append(("GetWindowTextW", hwnd))
        assert size == len(buf)
        buf.value = self.title
        return len(self.title)


def test_the_game_window_is_known_by_its_class_or_title():
    """Only Windows is asked, about that window, never the game's process
    (EAC)."""
    user32 = _WindowUser32()
    assert is_game_window(GAME, user32) is True
    assert user32.calls == [("GetClassNameW", GAME)]
    user32 = _WindowUser32(cls="SomethingElse")
    assert is_game_window(GAME, user32) is True
    assert user32.calls == [("GetClassNameW", GAME), ("GetWindowTextW", GAME)]
    assert is_game_window(OTHER, _WindowUser32("Chrome_WidgetWin_1", "A video")) is False
    user32 = _WindowUser32()
    assert is_game_window(0, user32) is False and user32.calls == []


# -- the pin itself ------------------------------------------------------------

class _Recorder(QWidget):
    """A window that writes down each mouse event it gets, and where."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.got = []
        self.release_states = []

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        self.got.append(("press", event.position().toPoint()))

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        self.got.append(("move", event.position().toPoint()))

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        self.got.append(("release", event.position().toPoint()))
        self.release_states.append((event.globalPosition().toPoint(), event.modifiers(),
                                    event.buttons()))


@pytest.fixture
def recorder(qapp):
    widget = _Recorder()
    widget.resize(200, 100)
    yield widget
    widget.deleteLater()


def _send(widget, kind, at: QPoint, buttons, button=HELD):
    """A mouse event handed straight to *widget*, through the app's filters
    (and on to its parents while each ignores it, as Qt does)."""
    if kind == QEvent.Type.MouseMove:
        button = NONE
    QCoreApplication.sendEvent(widget, QMouseEvent(
        kind, QPointF(at), QPointF(widget.mapToGlobal(at)), button, buttons,
        Qt.KeyboardModifier.NoModifier))


def test_a_pinned_press_gets_no_move_and_lets_go_where_it_was_pressed(recorder):
    pin = PressPin(recorder)
    pin.arm()
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    _send(recorder, QEvent.Type.MouseMove, QPoint(500, 400), HELD)
    _send(recorder, QEvent.Type.MouseButtonRelease, QPoint(500, 400), NONE)
    assert recorder.got == [("press", QPoint(10, 10)), ("release", QPoint(10, 10))]
    assert not pin.armed
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)   # the next press
    _send(recorder, QEvent.Type.MouseMove, QPoint(500, 400), HELD)
    _send(recorder, QEvent.Type.MouseButtonRelease, QPoint(500, 400), NONE)
    assert recorder.got[2:] == [("press", QPoint(10, 10)), ("move", QPoint(500, 400)),
                                ("release", QPoint(500, 400))]


def test_a_pin_no_press_reaches_lets_go(recorder, monkeypatch):
    monkeypatch.setattr(sco_overlay, "PIN_PRESS_WAIT_MS", 20)
    pin = PressPin(recorder)
    pin.arm()
    assert pump_until(lambda: not pin.armed, 2.0)
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    _send(recorder, QEvent.Type.MouseMove, QPoint(500, 400), HELD)
    assert recorder.got[-1] == ("move", QPoint(500, 400))


def test_a_press_that_came_holds_the_pin_past_the_wait(recorder, monkeypatch):
    monkeypatch.setattr(sco_overlay, "PIN_PRESS_WAIT_MS", 20)
    pin = PressPin(recorder)
    pin.arm()
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    assert not pump_until(lambda: not pin.armed, 0.2)
    _send(recorder, QEvent.Type.MouseMove, QPoint(500, 400), HELD)
    _send(recorder, QEvent.Type.MouseButtonRelease, QPoint(500, 400), NONE)
    assert recorder.got == [("press", QPoint(10, 10)), ("release", QPoint(10, 10))]


def test_a_move_with_the_button_up_lets_go(recorder):
    """The release went somewhere the pin cannot see: the next move with no
    button held ends it, and that move gets through."""
    pin = PressPin(recorder)
    pin.arm()
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    _send(recorder, QEvent.Type.MouseMove, QPoint(30, 30), NONE)
    assert not pin.armed and recorder.got[-1] == ("move", QPoint(30, 30))


def test_a_right_press_and_other_windows_are_left_alone(recorder, qapp):
    pin = PressPin(recorder)
    pin.arm()
    right = Qt.MouseButton.RightButton
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), right, right)
    _send(recorder, QEvent.Type.MouseMove, QPoint(500, 400), right)
    _send(recorder, QEvent.Type.MouseButtonRelease, QPoint(500, 400), NONE, right)
    other = _Recorder()
    try:
        _send(other, QEvent.Type.MouseButtonPress, QPoint(5, 5), HELD)
        _send(other, QEvent.Type.MouseMove, QPoint(400, 300), HELD)
        _send(other, QEvent.Type.MouseButtonRelease, QPoint(400, 300), NONE)
        assert [kind for kind, _at in recorder.got] == ["press", "move", "release"]
        assert other.got == [("press", QPoint(5, 5)), ("move", QPoint(400, 300)),
                             ("release", QPoint(400, 300))]
        assert pin.armed                                   # still waiting for its left press
    finally:
        pin.disarm()
        other.deleteLater()


def test_a_pressed_widget_that_is_gone_lets_the_release_through(recorder):
    """The pressed widget was deleted during the press: the release is not
    sent to it, and the window gets it where it was let go."""
    child = QPushButton(recorder)
    child.setGeometry(0, 0, 50, 30)
    pin = PressPin(recorder)
    pin.arm()
    _send(child, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    sip.delete(child)
    _send(recorder, QEvent.Type.MouseButtonRelease, QPoint(150, 80), NONE)
    assert recorder.got[-1] == ("release", QPoint(150, 80)) and not pin.armed


def test_a_pinned_release_keeps_its_modifiers_and_the_press_place(recorder):
    pin = PressPin(recorder)
    pin.arm()
    _send(recorder, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    QCoreApplication.sendEvent(recorder, QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(90, 90),
        QPointF(recorder.mapToGlobal(QPoint(90, 90))), HELD, NONE,
        Qt.KeyboardModifier.ShiftModifier))
    assert recorder.release_states == [
        (recorder.mapToGlobal(QPoint(10, 10)), Qt.KeyboardModifier.ShiftModifier, NONE)]


def test_a_press_that_opens_a_list_lets_the_pin_go(qapp, slot_errors):
    """The review's case: a drop-down opens its list on the press, and the
    list takes the moves and the release. The pin lets go once the list
    shows, so the next press (here a drag on a widget under it, with no
    move in between) gets its moves and its own release, where it used to
    get neither and the drop-down got a stray release."""
    window = QWidget()
    window.resize(300, 200)
    combo = QComboBox(window)
    combo.addItems(["one", "two", "three"])
    combo.setGeometry(10, 10, 120, 24)
    below = _Recorder(window)
    below.setGeometry(10, 100, 200, 60)
    window.show()
    QCoreApplication.processEvents()
    pin = PressPin(window)
    try:
        pin.arm()
        _mouse(window, QEvent.Type.MouseButtonPress, _centre_of(combo), HELD)
        assert QApplication.activePopupWidget() is not None    # the list opened
        _mouse(window, QEvent.Type.MouseMove, _middle(), HELD)  # the game's jump
        assert not pin.armed
        _mouse(window, QEvent.Type.MouseButtonRelease, _middle(), NONE)
        combo.hidePopup()
        QCoreApplication.processEvents()
        assert QApplication.activePopupWidget() is None
        start, end = below.mapToGlobal(QPoint(20, 20)), below.mapToGlobal(QPoint(150, 40))
        _mouse(window, QEvent.Type.MouseButtonPress, start, HELD)
        _mouse(window, QEvent.Type.MouseMove, end, HELD)
        _mouse(window, QEvent.Type.MouseButtonRelease, end, NONE)
        assert below.got == [("press", QPoint(20, 20)), ("move", QPoint(150, 40)),
                             ("release", QPoint(150, 40))]
        assert slot_errors == []
    finally:
        pin.disarm()
        combo.hidePopup()
        window.hide()
        window.deleteLater()


@pytest.mark.parametrize("again", ["the parent elsewhere", "the pressed widget",
                                   "another window"])
def test_a_new_press_lets_the_pin_go(recorder, again):
    """A release the pin never saw (it went to a popup, or a window opened
    over the press): a new press means the pinned one is over, so that press
    keeps its moves and its own release. The pressed widget pressed again
    counts, since Qt never hands a press back to the widget it came from."""
    child = _Recorder(recorder)
    child.setGeometry(0, 0, 50, 30)
    other = _Recorder()
    other.setGeometry(QRect(recorder.pos(), recorder.size()))   # its press lands on the same spot
    target, at = {"the parent elsewhere": (recorder, QPoint(120, 60)),
                  "the pressed widget": (child, QPoint(10, 10)),
                  "another window": (other, QPoint(10, 10))}[again]
    pin = PressPin(recorder)
    try:
        pin.arm()
        _send(child, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
        target.got.clear()
        _send(target, QEvent.Type.MouseButtonPress, at, HELD)
        assert not pin.armed
        _send(target, QEvent.Type.MouseMove, at + QPoint(30, 20), HELD)
        _send(target, QEvent.Type.MouseButtonRelease, at + QPoint(30, 20), NONE)
        assert target.got == [("press", at), ("move", at + QPoint(30, 20)),
                              ("release", at + QPoint(30, 20))]
    finally:
        pin.disarm()
        other.deleteLater()


def test_a_press_passed_on_to_a_parent_is_the_same_press(recorder):
    """A widget that ignores a press has Qt hand it on to its parent, as a
    copy at the same place on the desktop. That copy is not a new press: the
    press stays pinned, and its release reaches the parent at the press's
    place too."""
    child = QWidget(recorder)                     # ignores presses and releases
    child.setGeometry(5, 5, 50, 30)
    pin = PressPin(recorder)
    pin.arm()
    _send(child, QEvent.Type.MouseButtonPress, QPoint(10, 10), HELD)
    assert pin.armed and recorder.got == [("press", QPoint(15, 15))]
    _send(child, QEvent.Type.MouseMove, QPoint(400, 300), HELD)
    _send(child, QEvent.Type.MouseButtonRelease, QPoint(400, 300), NONE)
    assert recorder.got == [("press", QPoint(15, 15)), ("release", QPoint(15, 15))]
    assert not pin.armed


def test_the_struct_the_pin_reads_is_windows_own():
    """``left_press_coming`` reads ``MSG.lParam`` as Windows lays it out on
    64-bit Windows (after the window, the message and wParam)."""
    assert ctypes.sizeof(wintypes.MSG) == 48 and wintypes.MSG.lParam.offset == 24
