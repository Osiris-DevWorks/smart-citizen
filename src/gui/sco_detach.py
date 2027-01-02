"""Detached SCO drawer tabs (#631): a drawer section in a window of its own.

Hold a drawer tab and drag it off the drawer, and its section leaves the
drawer for a ``DetachedSectionWindow`` dropped where the pointer was let go
(``DropGhost`` shows where while it is dragged). The window follows its
screen: on the screen the overlay works on (the game's) it floats in the
drawer's see-through look, always on top, and lets clicks through to the
game while the player aims, as the drawer does; on any other screen it is an
ordinary window, solid, under other windows. Either way it is moved by its
title and resized from its corner. Dragging it back onto the drawer by its
title, or its X, puts the section back in the drawer.

``BlueprintDrawer`` owns the windows (``detach_section``, ``attach_section``,
``arrange``, ``set_detached_state``), saves where they are
(``AppSettings.set_sco_detached_tabs``) and keeps the named layouts this
module's ``LayoutsPage`` shows on the drawer's last tab (four squares). The
data and the arrangement maths are Qt-free, in ``src/utils/sco_layouts.py``.

Anti-cheat: as the drawer, a window here only asks Windows which window is in
front and whether the pointer shows (through the overlay's pass-through
tick), and for a click the class or title of the window it takes focus from
(``is_game_window``, #642), sets its own window's click-through style and
hands the focus back to the window it took it from (``give_focus_back``).
"""
from __future__ import annotations

import logging
from ctypes import wintypes
from dataclasses import replace
from typing import Optional

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap, QScreen,
)
from PyQt6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSizeGrip, QSizePolicy, QToolTip, QVBoxLayout, QWidget,
)

from src.gui.global_hotkey import foreground_window, give_focus_back
from src.gui.sco_order import CLEAR_CONFIRM_MS
from src.gui.sco_overlay import (
    _OVERLAY_FLAGS, DEFAULT_OVERLAY_COLORS, DRAWER_ALPHA, DRAWER_PANEL_WIDTH,
    HAND_BACK_CHECK_MS, HAND_BACK_WAIT_MS, WM_MOUSEACTIVATE, WM_MOUSELEAVE, WM_MOUSEMOVE,
    DrawerSearch, OverlayColors, PressPin, _mouse_button_held, _polyline, cards_shown,
    close_tooltips, drawer_panel_style, is_game_window, left_press_coming, page_colors,
    set_click_through,
)
from src.gui.sco_cards import (
    CARD_GAP, LINE, CardBox, CardPage, PanelFrame, RowDelegate, card_heading, foot, main_button,
    rgba,
)
from src.gui.sco_landscape import Lines, Room, Strip
from src.gui.sco_scale import PageFit, StripBox, font_css, set_colors_in
from src.utils import window_placement
from src.utils.i18n import tr
from src.utils.sco_layouts import (
    ARRANGE_COLUMN, ARRANGE_MODES, ARRANGE_TILE, LAYOUT_NAME_MAX, DetachedTabs, TabLayout,
    column_rects, find_layout, layout_name, tile_rects,
)
from src.utils.sco_scale import BASE_HEIGHT, BASE_WIDTH, scaled_css, scaled_px

logger = logging.getLogger(__name__)

# The screen choices (the Overlay tab's Arrange screen, a layout's screen):
# the game's screen, saved as "", then each connected screen by the name Qt
# gives it. A long name is cut in its middle on a button or in a list. Overlay
# screen (#680) offers the same, but saves which monitor it is (monitor_text).
GAME_SCREEN = ""
SCREEN_LABEL_LENGTH = 20
_DEVICE_PREFIX = "\\\\.\\"


def _screens() -> list:
    """The connected screens (the tests' seam)."""
    return QGuiApplication.screens()


def screen_keys() -> list:
    """Every screen the docked panel can be told to use, as saved: the game's
    screen first (``GAME_SCREEN``), then each connected screen by its name
    (each name once, and no screen without one)."""
    keys = [GAME_SCREEN]
    for screen in _screens():
        if screen.name() not in keys:
            keys.append(screen.name())
    return keys


def resolved_screen_key(key: str) -> str:
    """*key* while that screen is connected, else ``GAME_SCREEN``: a screen
    that has gone leaves the panel following the game."""
    return key if key in screen_keys() else GAME_SCREEN


def next_screen_key(key: str) -> str:
    """The choice after *key*, round again from the last to the first."""
    keys = screen_keys()
    return keys[(keys.index(resolved_screen_key(key)) + 1) % len(keys)]


def screen_for_key(key: str) -> Optional[QScreen]:
    """The connected screen saved as *key*. None for ``GAME_SCREEN`` and for a
    screen that is not connected."""
    if key == GAME_SCREEN:
        return None
    return next((screen for screen in _screens() if screen.name() == key), None)


def chosen_screen(key: str, game: Optional[QScreen]) -> Optional[QScreen]:
    """The screen the panel docks on and fills in full screen: the one saved
    as *key* while it is connected, else *game*, the screen Star Citizen is
    on (``running_game_screen``). None stands for the primary screen."""
    return screen_for_key(key) or game


def monitor_text(screen: QScreen) -> str:
    """*screen* as Overlay screen saves it: by what the monitor is, since the
    names of two monitors of one model change with which of them are on."""
    return window_placement.encode_record(window_placement.monitor_record(screen, _screens()))


def picked_screen(text: str, game: Optional[QScreen]) -> Optional[QScreen]:
    """The screen the drawer docks to: the one saved as *text* (``monitor_text``)
    while it is connected, else *game*. ``GAME_SCREEN`` or a text that says no
    monitor is *game* too, and None stands for the primary screen."""
    saved = window_placement.decode_record(text)
    if saved is None:
        return game
    screens = _screens()
    index = window_placement.find_monitor(saved, screens)
    return game if index is None else screens[index]


def with_twin(text: str) -> str:
    """*text* (``monitor_text``) as it is to be kept with the monitors here now
    (``window_placement.with_twin``)."""
    saved = window_placement.decode_record(text)
    noted = saved and window_placement.with_twin(saved, _screens())
    return text if noted is saved else window_placement.encode_record(noted)


def screen_name(key: str) -> str:
    """A screen's name as the player knows it: Windows' own device prefix
    (``\\\\.\\``) is left off the name of a monitor that has no other."""
    return key.removeprefix(_DEVICE_PREFIX)


def screen_label(key: str) -> str:
    """What the screen button reads for *key*: the game's screen, or the
    screen's name, a long one cut in its middle so that two monitors of one
    model (which differ at the end, "(1)" and "(2)") still read apart."""
    if key == GAME_SCREEN:
        return tr("sco.telemetry_screen_game")
    name = screen_name(key)
    if len(name) <= SCREEN_LABEL_LENGTH:
        return name
    head = SCREEN_LABEL_LENGTH // 2
    return f"{name[:head]}…{name[head + 1 - SCREEN_LABEL_LENGTH:]}"


# The drawer panel's object name: its style sheet (drawer_panel_style) is
# keyed on it, so a window's frame takes the same name to look the same.
PANEL_NAME = "scoDrawerPanel"
# A detached window's smallest size, and its size when first dropped.
DETACHED_MIN_SIZE = QSize(240, 160)
DETACHED_DEFAULT_SIZE = QSize(BASE_WIDTH, BASE_HEIGHT)
# Windows opened from the Overlay tab: how far each sits in from the corner and
# from the one before, and after how many it starts at the corner again.
NEW_WINDOW_STEP, NEW_WINDOW_STEPS = 36, 6
# Gap between arranged windows and from the work area's edges, and a
# Single column window's width.
ARRANGE_GAP = 8
COLUMN_WIDTH = DRAWER_PANEL_WIDTH + 40
# How near the drawer a tab or a window's title counts as over it, so a
# drop on the narrow closed drawer still lands.
OVER_DRAWER_MARGIN = 24
# A dropped window puts the pointer this far into its title.
DROP_OFFSET = QPoint(40, 12)
# The ghost that follows a dragged tab.
GHOST_SIZE = QSize(230, 90)
GHOST_ALPHA = 120
# A size the player set settles this long after the last resize step.
SETTLE_MS = 400
# A window off the game's screen is solid.
SOLID_ALPHA = 255
# The Full screen button's icon, and the room the style gives a button's.
FULL_SCREEN_ICON_SIZE = 10
BUTTON_ICON_BOX = 16
# The icon's alpha while the button is greyed out (on a running game's screen).
FULL_SCREEN_GREYED_ALPHA = 90

_WINDOW_FLAGS = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
_GHOST_FLAGS = _OVERLAY_FLAGS | Qt.WindowType.WindowTransparentForInput


def layouts_icon() -> QPainterPath:
    """Four squares: the layouts."""
    path = QPainterPath()
    for x, y in ((4, 4), (13, 4), (4, 13), (13, 13)):
        _polyline(path, (x, y), (x + 7, y), (x + 7, y + 7), (x, y + 7), close=True)
    return path


def full_screen_icon(leaving: bool = False) -> QPainterPath:
    """Four corners pointing out (fill the screen), or in (*leaving*: back to
    a normal window), on a 12 by 12 grid."""
    path = QPainterPath()
    for cx, cy, dx, dy in ((1, 1, 1, 1), (11, 1, -1, 1), (1, 11, 1, -1), (11, 11, -1, -1)):
        arm = 3.5
        if leaving:
            # The corner sits inside, its arms reaching back to the edge.
            cx, cy, dx, dy, arm = cx + 3.5 * dx, cy + 3.5 * dy, -dx, -dy, 3
        _polyline(path, (cx, cy + arm * dy), (cx, cy), (cx + arm * dx, cy))
    return path


def _path_icon(path: QPainterPath, color: QColor, size: int = FULL_SCREEN_ICON_SIZE) -> QIcon:
    """*path* (on a 12 by 12 grid) drawn in *color* as a *size* px icon."""
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * ratio / 12, size * ratio / 12)
    p.setPen(QPen(color, 1.5))
    p.drawPath(path)
    p.end()
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


def arrange_rects(area: QRect, mode: str, count: int, side: str) -> list[QRect]:
    """*count* window rects on *area* (a screen's work area): ``ARRANGE_TILE``
    an even grid, ``ARRANGE_COLUMN`` stacked down its *side* ("left" or
    "right")."""
    box = (area.x(), area.y(), area.width(), area.height())
    if mode == ARRANGE_COLUMN:
        rects = column_rects(box, count, COLUMN_WIDTH, ARRANGE_GAP, side)
    else:
        rects = tile_rects(box, count, ARRANGE_GAP)
    return [QRect(*rect) for rect in rects]


def column_side(drawer_edge: str, same_screen: bool) -> str:
    """Where Single column stacks the windows: across from the drawer when it
    docks on that screen's right, else down the right edge."""
    return "left" if same_screen and drawer_edge == "right" else "right"


def arranged_state(names: list[str], mode: str, screen_key: str, game: Optional[QScreen],
                   drawer_edge: str, before: Optional[DetachedTabs] = None,
                   drawer_screen: Optional[QScreen] = None) -> DetachedTabs:
    """The detached state with the windows *names* arranged as *mode* on the
    screen saved as *screen_key* (``GAME_SCREEN``: *game*, the screen the
    overlay works on, None for the primary screen), clear of the drawer, which
    docks to *drawer_edge* of *drawer_screen* (None: *game*). Any other window
    is where it was *before*. Empty with no screen."""
    game = game or QGuiApplication.primaryScreen()
    screen = chosen_screen(screen_key, game)
    if screen is None or not names:
        return DetachedTabs(arrangement=mode, screen=screen_key)
    side = column_side(drawer_edge, screen is (drawer_screen or game))
    rects = arrange_rects(screen.availableGeometry(), mode, len(names), side)
    before = before or DetachedTabs()
    tabs = {**before.tabs, **{name: (r.x(), r.y(), r.width(), r.height())
                              for name, r in zip(names, rects)}}
    return DetachedTabs(tabs, mode, screen_key, before.full - set(names))


def new_window_rect(already: int, screen: Optional[QScreen], drawer_edge: str) -> QRect:
    """Where a tab given its own window from the Overlay tab opens on *screen*
    (None: the primary screen): near the top across from the drawer, clear of
    the middle of the screen, a step on from each of the *already* there."""
    screen = screen or QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(QPoint(0, 0), DETACHED_DEFAULT_SIZE)
    return across_from_drawer(screen.availableGeometry(), drawer_edge, already)


def across_from_drawer(area: QRect, drawer_edge: str, already: int = 0) -> QRect:
    """``new_window_rect`` on a screen with this work *area*."""
    size = DETACHED_DEFAULT_SIZE
    in_by = NEW_WINDOW_STEP * (1 + already % NEW_WINDOW_STEPS)
    x = (area.right() + 1 - size.width() - in_by if drawer_edge == "left"
         else area.x() + in_by)
    return QRect(QPoint(x, area.y() + in_by), size)


def kept_on_screen(rect: QRect, fallback: Optional[QScreen]) -> QRect:
    """*rect*, or, when its middle is on no connected screen (a monitor that
    has gone since it was saved), the same size moved into *fallback*'s work
    area (None: the primary screen), shrunk to fit it."""
    if QGuiApplication.screenAt(rect.center()) is not None:
        return QRect(rect)
    screen = fallback or QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(rect)
    area = screen.availableGeometry()
    width = min(rect.width(), area.width() - 2 * ARRANGE_GAP)
    height = min(rect.height(), area.height() - 2 * ARRANGE_GAP)
    return QRect(area.x() + ARRANGE_GAP, area.y() + ARRANGE_GAP, max(width, 1), max(height, 1))


def layout_label(layout: TabLayout) -> str:
    """How a layout is listed: its name, the screen and how its windows
    were placed, or that it puts every tab back in the drawer."""
    state = layout.state
    if not state.tabs:
        return tr("sco.layout_label_none", name=layout.name)
    if state.arrangement in ARRANGE_MODES:
        key = state.screen
    else:
        first = QRect(*next(iter(state.tabs.values())))
        screen = QGuiApplication.screenAt(first.center())
        key = screen.name() if screen is not None else GAME_SCREEN
    return tr("sco.layout_label", name=layout.name, screen=screen_label(key),
              arrangement=tr(f"sco.arrange_{state.arrangement}"))


class DropGhost(QWidget):
    """The dashed box that follows a tab dragged off the drawer: where its
    window will be dropped. It takes no clicks and never the focus."""

    def __init__(self, colors: OverlayColors = DEFAULT_OVERLAY_COLORS):
        super().__init__(None, _GHOST_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFixedSize(GHOST_SIZE)
        self.colors = colors
        self.title = ""

    def follow(self, title: str, pointer: QPoint) -> None:
        self.title = title
        self.move(pointer - DROP_OFFSET)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = self.rect().adjusted(1, 1, -1, -1)
        background = QColor(self.colors.background)
        background.setAlpha(GHOST_ALPHA)
        p.fillRect(box, background)
        pen = QPen(QColor(self.colors.accent), 1.5, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawRect(box)
        text = box.adjusted(10, 8, -10, -8)
        p.drawText(text, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.title)
        p.setPen(QColor(self.colors.secondary))
        p.drawText(text, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom
                   | Qt.TextFlag.TextWordWrap, tr("sco.drop_to_detach"))
        p.end()


class DetachedSectionWindow(QWidget):
    """One drawer section in a window of its own.

    ``put_back`` asks the drawer to take the section back (the X, or a close
    Windows sent an ordinary window), ``dropped`` says where the pointer let
    go of the title after a move, and ``placed`` that the player resized it
    or it filled its screen or left it. ``set_floating`` gives it the look of
    the screen it is on. Off the game's screen its Full screen button (or
    ``set_full_screen``) fills the screen it is on; on the game's screen the
    button is greyed out while the game runs, so a tab never covers the game.
    With the game closed (the primary screen counts as its screen then) it
    works there too.
    """

    put_back = pyqtSignal(str)
    dropped = pyqtSignal(str, QPoint)
    placed = pyqtSignal(str)

    def __init__(self, name: str, page: QWidget, colors: OverlayColors = DEFAULT_OVERLAY_COLORS,
                 alpha: int = DRAWER_ALPHA):
        super().__init__(None, _OVERLAY_FLAGS)
        for attribute in (Qt.WidgetAttribute.WA_TranslucentBackground,
                          Qt.WidgetAttribute.WA_ShowWithoutActivating,
                          Qt.WidgetAttribute.WA_AlwaysShowToolTips):
            self.setAttribute(attribute)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.name = name
        self.page = page
        self.floating = True
        self.pass_through = False
        self._colors = colors
        # Its fill on the game's screen, the drawer's (the Transparency, #634).
        self._alpha = alpha
        # Where the pointer holds the title while it moves the window.
        self._drag_from: Optional[QPoint] = None
        # The rect the drawer last placed it at: a resize that ends there is
        # the drawer's own, not the player's.
        self._placed_rect = QRect()
        # Its rect before it filled its screen, None while it does not.
        self._windowed: Optional[QRect] = None
        # Whether Star Citizen runs: while it does not, the game's screen
        # (the primary one then) has no game to cover, so Full screen works there.
        self.game_running = True
        # The window the focus came from, given back when the pointer leaves
        # (on the game's screen only, see leaveEvent).
        self._front_under_pointer = 0
        self._hand_back_to = 0
        # The window the last click here took the focus from, on any screen
        # (ScoOverlay gives it back after a press on the Controls tab).
        self.taken_from = 0
        self._hand_back_waited = 0
        self._hand_back_timer = QTimer(self)
        self._hand_back_timer.setSingleShot(True)
        self._hand_back_timer.setInterval(HAND_BACK_CHECK_MS)
        self._hand_back_timer.timeout.connect(self._hand_back_when_released)
        # Holds a click that takes focus from the game where it was pressed
        # (#642), so its X still clicks and its title stays put.
        self._press_pin = PressPin(self)
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(SETTLE_MS)
        self._settle_timer.timeout.connect(self._settled)

        self._frame = PanelFrame(self)
        self._hold_to_texts(True)
        # Scale tabs with window size when undocked, off until set_scaling.
        self._fit = PageFit(self, self._frame, page, self._restyle)
        inner = QVBoxLayout(self._frame)
        inner.setContentsMargins(8, 4, 8, 2)
        inner.setSpacing(2)
        self._title_bar = QWidget(self._frame)
        self._title_bar.setCursor(Qt.CursorShape.SizeAllCursor)
        self._title = QLabel(self._title_bar)
        self._full = QPushButton(self._title_bar)
        self._full.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._full.setCursor(Qt.CursorShape.PointingHandCursor)
        self._full.clicked.connect(self._on_full_clicked)
        self._close = QPushButton("✕", self._title_bar)
        self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.clicked.connect(lambda: self.put_back.emit(self.name))
        row = QHBoxLayout(self._title_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self._title)
        row.addStretch()
        row.addWidget(self._full)
        row.addWidget(self._close)
        self._title_bar.installEventFilter(self)
        self._title.installEventFilter(self)
        inner.addWidget(self._title_bar)
        inner.addWidget(page, 1)
        page.show()
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch()
        self._grip = QSizeGrip(self._frame)
        grip_row.addWidget(self._grip)
        inner.addLayout(grip_row)
        self.setMinimumSize(DETACHED_MIN_SIZE)
        self.apply_colors(colors)
        self.retranslate_ui()

    # -- look --------------------------------------------------------------

    def apply_colors(self, colors: OverlayColors) -> None:
        self._colors = colors
        self._restyle(self._fit.scale)
        self._fit.later()                       # a maker's font takes other room

    def _restyle(self, scale: float) -> None:
        """The frame's look with everything in it drawn *scale* times as large
        as in the drawer (``PageFit``)."""
        colors = self._colors = replace(
            self._colors, cards=cards_shown(self._alpha if self.floating else SOLID_ALPHA))
        set_colors_in(self._frame, colors)
        self._frame.setStyleSheet(font_css(scale) + scaled_css(drawer_panel_style(colors), scale))
        self._fill_frame()
        self._title.setStyleSheet(scaled_css(
            f"color: {colors.accent}; {colors.heading_css()}", scale))
        self._word_full_screen()

    @property
    def scaling(self) -> bool:
        """Whether the tab grows with this window."""
        return self._fit.on

    def set_scaling(self, on: bool) -> None:
        """Scale tabs with window size when undocked: the tab grows with its
        window, and is laid out for its shape (*on*), or stays as it is in the
        drawer."""
        if on != self._fit.on:
            if on:
                self._hold_to_texts(False)
            self._fit.set_on(on)
            if not on:
                self._hold_to_texts(True)

    def _hold_to_texts(self, on: bool) -> None:
        """The frame in a layout of the window's (*on*), which keeps the window
        as large as the texts in it need. A tab drawn larger could then not be
        dragged smaller again, so while tabs scale the frame is in none and
        ``resizeEvent`` keeps it as large as the window."""
        held = self.layout()
        if on and held is None:
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            outer.addWidget(self._frame)
        elif held is not None and not on:
            sip.delete(held)
            self._frame.setGeometry(self.rect())

    @property
    def scale(self) -> float:
        """How large the tab is drawn, against the drawer."""
        return self._fit.scale

    def set_alpha(self, alpha: int) -> None:
        """The fill on the game's screen (the drawer's Transparency, #634).
        Off it the window stays solid."""
        self._alpha = alpha
        self._fill_frame()

    def _fill_frame(self) -> None:
        self._frame.set_fill(self._colors.background,
                             self._alpha if self.floating else SOLID_ALPHA)

    def retranslate_ui(self) -> None:
        title = tr(f"sco.section_{self.name}")
        self._title.setText(title)
        self.setWindowTitle(title)
        self._close.setToolTip(tr("sco.detached_put_back"))
        self._word_full_screen()

    def _word_full_screen(self) -> None:
        """The Full screen button for what a click does next, greyed out
        while the window floats on the screen of a running game."""
        full = self.is_full_screen()
        color = QColor(self._colors.text)
        if not self.full_screen_allowed():
            color.setAlpha(FULL_SCREEN_GREYED_ALPHA)
        icon = _path_icon(full_screen_icon(leaving=full), color,
                          scaled_px(FULL_SCREEN_ICON_SIZE, self.scale))
        self._full.setIcon(icon)
        box = scaled_px(BUTTON_ICON_BOX, self.scale)
        self._full.setIconSize(QSize(box, box))
        # Greyed out by its icon only: a disabled button shows no tooltip and
        # lets a click fall through to the title, which moves the window, so
        # a click here says why instead (_on_full_clicked).
        if full:
            hint = "sco.detached_exit_full_screen"
        elif not self.full_screen_allowed():
            hint = "sco.detached_full_screen_game"
        else:
            hint = "sco.detached_full_screen"
        self._full.setToolTip(tr(hint))

    def full_screen_allowed(self) -> bool:
        return self.is_full_screen() or not (self.floating and self.game_running)

    def set_game_running(self, running: bool) -> None:
        """The game started (it may now be under this window: leave full
        screen on its screen) or closed (Full screen works everywhere)."""
        if running == self.game_running:
            return
        self.game_running = running
        if running and self.floating:
            self.set_full_screen(False, report=False)
        self._word_full_screen()

    def _on_full_clicked(self) -> None:
        if self.full_screen_allowed():
            self.set_full_screen(not self.is_full_screen())
            return
        button = self._full
        QToolTip.showText(button.mapToGlobal(QPoint(0, button.height())),
                          tr("sco.detached_full_screen_game"), button)

    def set_floating(self, floating: bool) -> None:
        """On the game's screen (True): see-through, always on top, out of the
        taskbar. Elsewhere: an ordinary window, solid. Changing the window's
        flags hides it, so it is shown again where it was."""
        if floating == self.floating:
            return
        if floating and self.game_running:
            # The game's screen is never covered: the game moved onto the
            # screen this window fills.
            self.set_full_screen(False, report=False)
        self.floating = floating
        shown, rect = self.isVisible(), self.geometry()
        if not floating:
            self.set_pass_through(False)
        self.setWindowFlags(_OVERLAY_FLAGS if floating else _WINDOW_FLAGS)
        self.setGeometry(rect)
        self.apply_colors(self._colors)
        page_colors(self.page)
        if shown:
            self.show()

    def set_pass_through(self, on: bool) -> None:
        """Let clicks through to the game (*on*) while it floats on the
        game's screen, as the drawer does (``BlueprintDrawer.set_pass_through``)."""
        on = on and self.floating
        if on == self.pass_through:
            return
        if on:
            close_tooltips()
        self.pass_through = on
        if QGuiApplication.platformName() == "windows":
            set_click_through(int(self.winId()), on)

    # -- placing -----------------------------------------------------------

    def is_full_screen(self) -> bool:
        return self._windowed is not None

    def normal_rect(self) -> QRect:
        """Its rect outside full screen: the one saved."""
        return QRect(self._windowed) if self._windowed is not None else self.geometry()

    def set_full_screen(self, on: bool, report: bool = True) -> None:
        """Fill the screen it is on, taskbar included (*on*), or go back to
        the rect it had. Never while it floats on a running game's screen. The
        player's change (*report*) goes out through ``placed`` so the drawer
        saves it; the drawer's own does not."""
        on = on and not (self.floating and self.game_running)
        if on == self.is_full_screen():
            return
        full = Qt.WindowState.WindowFullScreen
        # First, so that a tab that scales is fitted to the room it has then.
        self._grip.setVisible(not on)
        if on:
            self._windowed = self.geometry()
            self.setWindowState(self.windowState() | full)
        else:
            rect, self._windowed = self._windowed, None
            self.setWindowState(self.windowState() & ~full)
            self.setGeometry(rect)
        self._placed_rect = self.geometry()
        self._word_full_screen()
        logger.info("SCO: detached %s %s full screen", self.name, "fills" if on else "left")
        if report:
            self.placed.emit(self.name)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        # Esc leaves full screen, as in most programs.
        if event.key() == Qt.Key.Key_Escape and self.is_full_screen():
            self.set_full_screen(False)
            return
        super().keyPressEvent(event)

    def place(self, rect: QRect) -> None:
        """Move and size it as the drawer says (a drop, an arrangement, a
        layout), which the player did not do, so it is not reported. A
        window that fills its screen leaves full screen first."""
        self.set_full_screen(False, report=False)
        rect = QRect(rect)
        rect.setSize(rect.size().expandedTo(self.minimumSize()))
        self._placed_rect = rect
        self.setGeometry(rect)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._frame.setGeometry(self.rect())
        self._fit.fit()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._frame.setGeometry(self.rect())
        self._fit.fit()
        if (self.isVisible() and not self.is_full_screen()
                and self.geometry() != self._placed_rect):
            self._settle_timer.start()

    def _settled(self) -> None:
        if self.geometry() != self._placed_rect:
            self._placed_rect = self.geometry()
            self.placed.emit(self.name)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        kind = event.type()
        if (kind == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton
                and self.is_full_screen()):
            return True  # a window that fills its screen stays put
        if kind == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            return True
        if kind == event.Type.MouseMove and self._drag_from is not None:
            self.move(event.globalPosition().toPoint() - self._drag_from)
            return True
        if (kind == event.Type.MouseButtonRelease and self._drag_from is not None
                and event.button() == Qt.MouseButton.LeftButton):
            self._drag_from = None
            self._placed_rect = self.geometry()
            self.dropped.emit(self.name, event.globalPosition().toPoint())
            return True
        return super().eventFilter(watched, event)

    def closeEvent(self, event):  # noqa: N802 (Qt's name)
        # Windows closing an ordinary window (Alt+F4, the taskbar's Close)
        # puts the section back, as the X does; the drawer hides and deletes
        # the window itself, never through close().
        if event.spontaneous():
            event.ignore()
            self.put_back.emit(self.name)
            return
        super().closeEvent(event)

    # -- focus -------------------------------------------------------------

    def nativeEvent(self, event_type, message):  # noqa: N802 (Qt's name)
        """Note the window a click takes the focus from, as the drawer does
        (``BlueprintDrawer.nativeEvent``, including why super() is never
        called), so it can be given back when the pointer leaves. A left
        click that takes focus from Star Citizen is pinned where it is
        pressed (``PressPin``, #642), on any screen."""
        if bytes(event_type) == b"windows_generic_MSG" and message:
            msg = wintypes.MSG.from_address(int(message))
            kind = msg.message
            if kind == WM_MOUSEMOVE:
                front = foreground_window()
                if front and front != int(self.winId()):
                    self._front_under_pointer = front
            elif kind == WM_MOUSELEAVE:
                self._front_under_pointer = 0
            elif kind == WM_MOUSEACTIVATE:
                front = foreground_window()
                left = (front if front and front != int(self.winId())
                        else self._front_under_pointer)
                if left:
                    self.taken_from = left
                    if self.floating:
                        self._hand_back_to = left
                if left_press_coming(msg) and is_game_window(left):
                    self._press_pin.arm()
        return False, 0

    def leaveEvent(self, event):  # noqa: N802 (Qt's name)
        """Floating over the game, the window gives the focus back to the
        window it took it from (the game) when the pointer leaves it, once no
        mouse button is held, so the game takes its keys and mouse again.
        Not while a search box here holds the keyboard: the player is typing."""
        super().leaveEvent(event)
        focus = QApplication.focusWidget()
        typing = isinstance(focus, QLineEdit) and self.isAncestorOf(focus)
        if self.floating and self._hand_back_to and self.isActiveWindow() and not typing:
            self._hand_back_waited = 0
            self._hand_back_when_released()

    def _hand_back_when_released(self) -> None:
        if _mouse_button_held() and self._hand_back_waited < HAND_BACK_WAIT_MS:
            self._hand_back_waited += HAND_BACK_CHECK_MS
            self._hand_back_timer.start()
            return
        window, self._hand_back_to = self._hand_back_to, 0
        if window and self.isActiveWindow() and not give_focus_back(window):
            logger.info("SCO: Windows did not hand focus back to window %s", window)

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        self._front_under_pointer = 0
        self._hand_back_timer.stop()
        self._press_pin.disarm()
        super().hideEvent(event)

    def take_page(self) -> QWidget:
        """Hand the section's page back to the drawer."""
        page, self.page = self.page, None
        if page is not None:
            self._fit.release()
            self._frame.layout().removeWidget(page)
            page.setParent(None)
        return page


class LayoutsPage(CardPage):
    """The drawer's Layouts tab (four squares): the saved layouts, one click
    to use one; Tile and Single column for the detached windows; and a name
    box with Save layout. A name already saved asks for a second click
    within ``CLEAR_CONFIRM_MS``, as the Order tab's Save does."""

    use_requested = pyqtSignal(str)
    arrange_requested = pyqtSignal(str)
    save_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layouts: list[TabLayout] = []
        self._armed = ""
        self._list = QListWidget(self)
        self._list.itemClicked.connect(
            lambda item: self.use_requested.emit(item.data(Qt.ItemDataRole.UserRole)))
        self._empty = QLabel(self)
        self._empty.setWordWrap(True)
        self._empty.setProperty("role", "secondary")
        self._arrange_title = card_heading(self)
        self._tile = QPushButton(self)
        self._tile.clicked.connect(lambda: self.arrange_requested.emit(ARRANGE_TILE))
        self._column = QPushButton(self)
        self._column.clicked.connect(lambda: self.arrange_requested.emit(ARRANGE_COLUMN))
        self._name = DrawerSearch(self)
        self._name.setMaxLength(LAYOUT_NAME_MAX)
        self._name.textChanged.connect(self._disarm)
        self._save = main_button(self)
        self._save.clicked.connect(self._on_save)
        self._hint = QLabel(self)
        self._hint.setWordWrap(True)
        self._hint.setProperty("role", "secondary")
        self._disarm_timer = QTimer(self)
        self._disarm_timer.setSingleShot(True)
        self._disarm_timer.setInterval(CLEAR_CONFIRM_MS)
        self._disarm_timer.timeout.connect(self._disarm)

        layout = StripBox(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_GAP)
        layout.addWidget(self._empty)
        # As high as its layouts need, or as there is room for.
        self._list.setItemDelegate(RowDelegate(self._list, LINE))
        self._list.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)
        self._list.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        layout.addWidget(self._list, 1)
        arrange = CardBox(headed=True, spacing=4, over=6, under=8)
        arrange.addWidget(self._arrange_title)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        buttons.addWidget(self._tile)
        buttons.addWidget(self._column)
        arrange.addLayout(buttons)
        layout.addLayout(arrange)
        layout.addStretch()
        layout.addWidget(self._hint)
        layout.addWidget(self._name)
        layout.addLayout(foot(self._save))
        for widget in (self._list, self._tile, self._column):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.retranslate_ui()

    def strip(self) -> Strip:
        """The tab in the drawer's landscape."""
        return Strip(self, Lines(
            self, [[self._arrange_title, self._tile, self._column]], mains=[self._list],
            tucked=[[Room(self._name, 170, 170), self._save]], over=[self._empty],
            under=[self._hint]))

    def retranslate_ui(self) -> None:
        self._arrange_title.setText(tr("sco.layouts_arrange"))
        self._tile.setText(tr("sco.arrange_tile"))
        self._column.setText(tr("sco.arrange_column"))
        self._name.setPlaceholderText(tr("sco.layout_name_placeholder"))
        self._empty.setText(tr("sco.layouts_none"))
        self._hint.setText(tr("sco.layouts_hint"))
        self._sync_save_text()
        self.set_layouts(self._layouts, self._tile.isEnabled())

    def set_layouts(self, layouts: list[TabLayout], any_detached: bool) -> None:
        """List *layouts*; Tile and Single column only while a tab is out."""
        self._layouts = list(layouts)
        self._list.clear()
        for layout in self._layouts:
            item = QListWidgetItem(layout_label(layout))
            item.setData(Qt.ItemDataRole.UserRole, layout.name)
            self._list.addItem(item)
        self._empty.setVisible(not self._layouts)
        self._tile.setEnabled(any_detached)
        self._column.setEnabled(any_detached)

    def _on_save(self) -> None:
        name = layout_name(self._name.text())
        if not name:
            return
        if find_layout(self._layouts, name) is not None and self._armed != name.casefold():
            self._armed = name.casefold()
            self._sync_save_text()
            self._disarm_timer.start()
            return
        self._disarm()
        self._name.clear()
        self.save_requested.emit(name)

    def _disarm(self, *_) -> None:
        if self._armed:
            self._armed = ""
            self._disarm_timer.stop()
            self._sync_save_text()

    def _sync_save_text(self) -> None:
        self._save.setText(tr("sco.layout_replace" if self._armed else "sco.layout_save"))


def window_background(colors: OverlayColors, floating: bool, alpha: int = DRAWER_ALPHA) -> str:
    """The colour a detached window is filled with (tests read it): *alpha*,
    the drawer's Transparency, on the game's screen, solid elsewhere."""
    return rgba(colors.background, alpha if floating else SOLID_ALPHA)
