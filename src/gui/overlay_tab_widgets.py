"""The Overlay tab's own widgets (4.0.1): the picture of the game's screen, the
folding sections and the list of minerals to watch.

``ScreenPicture`` shows the game's screen in small with what the overlay puts
on it, as it is set now: the drawer at its edge, a scan's result under the
number or on the Minerals tab, and the box the scan decoder looks in. Its eight
spots move the drawer, and a click anywhere else opens it larger (``BigPicture``).
The drawer on it is painted by a real one (``sco_preview``), but for the tab it opens
on as it comes, which is drawn here: nobody waits for that one at a start.
"""
from __future__ import annotations

import math
from dataclasses import replace
from typing import Iterable, Optional

import segno
from PyQt6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRegion,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QToolButton, QToolTip, QVBoxLayout,
    QWidget,
)

from src.gui.sco_detach import across_from_drawer, layouts_icon
from src.gui.sco_cockpit import PAGES
from src.gui.sco_icons import draw_icon
from src.gui.sco_overlay import (
    ALERT_COLOR, ALERT_TEXT_SCALE, BOTTOM, DEFAULT_OVERLAY_COLORS, LABEL_SIZE_SCALE, LAST_TABS,
    GROUP_STEP, LAYOUTS_TAB, LEFT, MINERALS, MINERALS_MODES, PANEL_EDGE, RIGHT, SALVAGE,
    SAMPLE_SIGNATURE, SECTION_ICONS, SETTINGS_TAB, TOP, DrawerSize, LastScan, OverlayColors,
    SectionTabBar, cards_shown, drawer_edge, drawer_panel_style, format_matches, kind_name,
    panel_alpha,
)
from src.gui.sco_cards import (
    CARD_ALPHA, CARD_EDGE, CARD_GAP, CARD_RADIUS, CARD_SIDE, LINE, MAIN_HEIGHT, ROW, draw_tick,
    faded, tint,
)
from src.gui.sco_preview import PictureDrawer
from src.gui.sco_scale import draw_arrow, sub_tab_row
from src.gui.tab_pieces import RowButton
from src.gui.theme import get_title_color
from src.utils import sco_themes
from src.utils.i18n import tr
from src.utils.mining_catalog import GEMS, GROUP_KINDS, SHIP
from src.utils.mining_signatures import ORE_SIGNATURES, decode_signature
from src.utils.resource_path import get_resource_path
from src.utils.sco_scan_area import DEFAULT_AREA, ScanArea
from src.utils.settings import AppSettings

# What the picture shows the overlay on: a real game screen, 16 by 9 as the
# picture is (a contributor's own screenshot, with their name taken off it).
GAME_SCREEN = "assets/overlay-game-screen.jpg"
# An icon the drawer does not have is drawn on the same 24 by 24 grid.
ICON_GRID = 24
# The drawer's tabs that carry a maker's logo (#715), the first of them to show it.
LOGO_TABS = ("ship", *PAGES)
# The least a button on the tab is wide, so that the short ones are one size.
BUTTON_WIDTH = 80
# A checkbox's indicator plus its gap: a switch's hint lines up with the
# checkbox text above it, not its box.
CHECK_TEXT_INDENT = 22


def scan_icon() -> QPainterPath:
    """A crosshair: the scan decoder."""
    path = QPainterPath()
    path.addEllipse(QPointF(12, 12), 6, 6)
    for x1, y1, x2, y2 in ((12, 2.5, 12, 8), (12, 16, 12, 21.5),
                           (2.5, 12, 8, 12), (16, 12, 21.5, 12)):
        path.moveTo(x1, y1)
        path.lineTo(x2, y2)
    return path


def drawer_icon() -> QPainterPath:
    """A screen with a panel at its edge: the drawer."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(2.5, 4.5, 19, 15), 1.5, 1.5)
    path.moveTo(14.5, 4.5)
    path.lineTo(14.5, 19.5)
    return path


def owned_icon() -> QPainterPath:
    """A page with a tick: a blueprint marked owned."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(5, 3.5, 14, 17), 1.5, 1.5)
    path.moveTo(8.5, 12.5)
    path.lineTo(11, 15)
    path.lineTo(15.5, 9.5)
    return path


def gear_icon() -> QPainterPath:
    """A cogwheel: choose readings."""
    path = QPainterPath()
    teeth = 8
    for i in range(teeth * 4):
        angle = 2 * math.pi * (i - .5) / (teeth * 4)
        reach = 9.5 if i % 4 < 2 else 7
        at = QPointF(12 + reach * math.cos(angle), 12 + reach * math.sin(angle))
        path.lineTo(at) if i else path.moveTo(at)
    path.closeSubpath()
    path.addEllipse(QPointF(12, 12), 3, 3)
    return path


def clear_icon() -> QPainterPath:
    """An X, at the end of a box that it empties."""
    path = QPainterPath()
    for start, end in (((6, 6), (18, 18)), ((18, 6), (6, 18))):
        path.moveTo(*start)
        path.lineTo(*end)
    return path


ROW_ICONS = {**SECTION_ICONS, LAYOUTS_TAB: layouts_icon, SETTINGS_TAB: gear_icon,
             "scan": scan_icon, "drawer": drawer_icon,
             "owned": owned_icon, "gear": gear_icon, "clear": clear_icon}


def edge_color(palette: QPalette) -> str:
    """The color of a frame that can be seen on every theme: a quarter of the
    way from the window's background to its text."""
    back, text = (palette.color(role) for role in (
        QPalette.ColorRole.Window, QPalette.ColorRole.WindowText))
    return QColor(*(round(b + (t - b) * .25) for b, t in zip(
        back.getRgb()[:3], text.getRgb()[:3]))).name()


def on_light(palette: QPalette) -> bool:
    """Whether the theme's background is light, so a bright color needs its
    darker twin to be seen on it."""
    return palette.color(QPalette.ColorRole.Window).lightness() > 128


def icon_pixmap(name: str, color: QColor, size: int) -> QPixmap:
    """The ``ROW_ICONS`` icon *name* in *color*, *size* px."""
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * ratio / ICON_GRID, size * ratio / ICON_GRID)
    draw_icon(p, ROW_ICONS[name](), QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                         Qt.PenJoinStyle.RoundJoin))
    p.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


class ScreenPicture(QWidget):
    """The game's screen in small (see the module's docstring). A click on a
    spot, or the arrow keys, says where the drawer should go with
    ``position_picked`` (an ``AppSettings.SCO_DRAWER_POSITIONS`` name). A click
    anywhere else, or Enter, is ``clicked``."""

    position_picked = pyqtSignal(str)
    clicked = pyqtSignal()

    # Where each spot sits across and down the picture.
    SPOTS = {"top_left": (0, 0), "top_center": (.5, 0), "top_right": (1, 0),
             "middle_left": (0, .5), "middle_right": (1, .5),
             "bottom_left": (0, 1), "bottom_center": (.5, 1), "bottom_right": (1, 1)}
    SPOT_INSET, SPOT_RADIUS, SPOT_REACH = 14, 7, 20
    # It stands for a 1080p screen, and the drawer is drawn at its real size
    # there. Only its tabs are a quarter larger on the page, or their icons
    # were specks.
    SCREEN_WIDTH, SCREEN_HEIGHT, TABS_LARGER = 1920, 1080, 1.25
    # How wide it can be on the page.
    SMALLEST, LARGEST = 380, 624

    def __init__(self, parent=None, largest: int = LARGEST):
        super().__init__(parent)
        self._largest = largest
        self._position = AppSettings.SCO_DRAWER_POSITION_DEFAULT
        self._opacity = AppSettings.SCO_PANEL_OPACITY_DEFAULT
        self._size, self._drawer_size = AppSettings.SCO_LABEL_SIZE_DEFAULT, DrawerSize()
        self._theme, self._telemetry = sco_themes.THEME_DEFAULT, True
        self._area: ScanArea = DEFAULT_AREA
        self._tabs: tuple = ()
        self._open_tab = ""
        # A real drawer (the Overlay tab's, once it has one), and what it painted.
        self.real: Optional[PictureDrawer] = None
        self._panel = self._window = QPixmap()
        self._decoder = self._drawer = self._on_hud = True
        self._in_tab = self._logo_first = False
        self._picture, self._scaled = QPixmap(get_resource_path(GAME_SCREEN)), QPixmap()
        # The drawer's own tab bar, which only lends its painting.
        self._bar = SectionTabBar(self)
        self._bar.hide()
        for name in LAST_TABS:
            self._bar.add_icon(name, ROW_ICONS[name]())
        # So does what shows a scan's result on the Minerals tab, in a frame with
        # the drawer's look.
        self._frame = QFrame(self)
        self._frame.hide()
        self._frame_colors: Optional[OverlayColors] = None
        self._result = LastScan(self._frame)
        # And the Minerals tab's Scan and Resolver sub-tabs, Scan picked.
        self._sub_tabs, buttons = sub_tab_row(self._frame, MINERALS_MODES, lambda _mode: None)
        buttons[MINERALS_MODES[0]].setChecked(True)
        self._watched = self._alerts = frozenset()
        self._over: Optional[str] = None
        self._pressed = False
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.set_width(self.LARGEST)

    def set_width(self, width: int) -> None:
        """As wide as asked within its limits, always the shape of a screen."""
        width = max(self.SMALLEST, min(width, self._largest))
        self.setFixedSize(width, round(width * 9 / 16))

    def show_settings(self, *, position: str, opacity: int, size: str, area: ScanArea,
                      tabs: Iterable[str], decoder: bool, drawer: bool,
                      theme: str = sco_themes.THEME_DEFAULT, on_hud: bool = True,
                      in_tab: bool = False, watched: Iterable[str] = (),
                      alerts: Iterable[str] = (), telemetry: bool = True,
                      controls: bool = False, drawer_size: DrawerSize = DrawerSize()) -> None:
        """Draw it as the overlay is set now. *tabs* are the drawer's tabs,
        *theme* the overlay theme picked (#715), and a scan's result shows
        *on_hud*, *in_tab* (the Minerals tab) or both (#746). The minerals
        *watched* are ticked on that tab, where the *alerts* (``ALERTS``) have
        a say in the look of a result that is one. The tabs that need the game's
        *telemetry*, or its *controls*, say so while those are off."""
        # Of the result there and a maker's logo, the one picked last shows. No tab
        # has that logo without the game's telemetry.
        if in_tab and (on_hud, in_tab) != (self._on_hud, self._in_tab):
            self._logo_first = False
        elif theme != self._theme:
            self._logo_first = True
        self._position, self._opacity, self._size = position, opacity, size
        self._drawer_size = drawer_size
        self._theme, self._telemetry = theme, telemetry
        self._area, self._tabs = area, tuple(tabs)
        self._decoder, self._drawer = decoder, drawer and bool(self._tabs)
        self._on_hud, self._in_tab = on_hud, in_tab
        self._open_tab = self._tab_shown()
        self._watched, self._alerts = frozenset(watched), frozenset(alerts)
        matches = decode_signature(SAMPLE_SIGNATURE)
        self._result.set_alerts(alerts)
        self._result.show_scan(SAMPLE_SIGNATURE, matches,
                               any(match.kind in self._watched for match in matches))
        self._panel = self._window = QPixmap()
        if self.real is not None:
            undocked = in_tab and MINERALS not in self._tabs
            self.real.set_up(
                tabs=self._tabs, position=position, size=drawer_size,
                colors=self._colors(),
                decoder=decoder, in_tab=in_tab, undocked=undocked, watched=self._watched,
                alerts=self._alerts, telemetry=telemetry, controls=controls)
            if self._drawer and self._open_tab:
                self._panel = self.real.panel(self._open_tab, self._sharp())
            if undocked:
                self._window = self.real.window_of(MINERALS, self._sharp())
        self.update()

    def show_opacity(self, opacity: int) -> bool:
        """Transparency alone moved. Gives whether a real drawer has other cards now."""
        self._opacity = opacity
        self.update()
        return self.real is not None and self.real.colors != self._colors()

    def _colors(self) -> OverlayColors:
        """The overlay's, with as much of the cards as Transparency leaves."""
        return replace(OverlayColors.for_theme(self._theme),
                       cards=cards_shown(panel_alpha(self._opacity)))

    def wants_real(self) -> bool:
        """Whether it shows something that only a real drawer can paint."""
        return self.real is None and (
            self._drawer and (self._open_tab not in ("", MINERALS)
                              or self._drawer_size.lies(self._position))
            or self._in_tab and MINERALS not in self._tabs)

    def _tab_shown(self) -> str:
        """The tab the drawer is drawn open on: Minerals with a scan's result on
        it, one with the maker's logo in a maker's theme, else the first. "" is
        closed, as it is after that result's tab was taken out of it."""
        logo = self._telemetry and OverlayColors.for_theme(self._theme).maker_id
        wanted = [*LOGO_TABS] if logo else []
        if self._in_tab:
            wanted.insert(len(wanted) if self._logo_first else 0, MINERALS)
        else:
            wanted += self._tabs
        return next((name for name in wanted if name in self._tabs), "")

    def retranslate_ui(self) -> None:
        self.setAccessibleName(tr("overlay.picture_hint"))
        self._result.redraw()
        self.update()

    # -- the spots -----------------------------------------------------------

    def _spot(self, name: str) -> QPointF:
        across, down = self.SPOTS[name]
        inset = self.SPOT_INSET
        return QPointF(inset + across * (self.width() - 2 * inset),
                       inset + down * (self.height() - 2 * inset))

    def spot_at(self, at: QPointF) -> Optional[str]:
        """The spot under (or right beside) the pointer, while they show."""
        for name in self.SPOTS if self._drawer else ():
            away = self._spot(name) - at
            if max(abs(away.x()), abs(away.y())) <= self.SPOT_REACH:
                return name
        return None

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        name = self.spot_at(event.position())
        self._pressed = event.button() == Qt.MouseButton.LeftButton and name is None
        if event.button() == Qt.MouseButton.LeftButton and name is not None:
            self._pick(name)

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        pressed, self._pressed = self._pressed, False
        if pressed and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        name = self.spot_at(event.position())
        if name == self._over:
            return
        self._over = name
        if name:
            QToolTip.showText(event.globalPosition().toPoint(),
                              tr(f"overlay.position_{name}"), self)
        self.update()

    def leaveEvent(self, event):  # noqa: N802 (Qt's name)
        self._over = None
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                 Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        if event.key() not in steps:
            super().keyPressEvent(event)
            return
        across, down = self.SPOTS[self._position]
        dx, dy = steps[event.key()]
        # One spot that way, stepping over the middle of the screen, which has
        # none.
        for far in (.5, 1):
            to = (across + dx * far, down + dy * far)
            name = next((n for n, spot in self.SPOTS.items() if spot == to), None)
            if name is not None:
                self._pick(name)
                return

    def _pick(self, name: str) -> None:
        if name != self._position and self._drawer:
            self._position = name
            self.update()
            self.position_picked.emit(name)

    # -- drawing -------------------------------------------------------------

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(.5, .5, self.width() - 1, self.height() - 1)
        shape = QPainterPath()
        shape.addRoundedRect(area, 6, 6)
        p.setClipPath(shape)
        p.fillRect(area, QColor("#05080f"))          # should the picture be missing
        p.drawPixmap(0, 0, self._game())
        if self._decoder:
            self._draw_scan(p, area)
        if not self._window.isNull():
            self._draw_window(p, area)
        if self._drawer:
            self._draw_drawer(p, area)
            self._draw_spots(p)
        p.setClipping(False)
        edge = QColor(get_title_color()) if self.hasFocus() \
            else self.palette().color(QPalette.ColorRole.Mid)
        p.setPen(QPen(edge, 1.5 if self.hasFocus() else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(area, 6, 6)

    def _font(self, px: float, real: float) -> QFont:
        """Bold, *px* at the largest it is on the page and less when it is
        smaller, up to where *real* px on the game's screen are more."""
        font = QFont(self.font())
        font.setPixelSize(max(7, round(px * min(self.width() / self.LARGEST, 1)),
                              round(real * self.width() / self.SCREEN_WIDTH)))
        font.setBold(True)
        return font

    def _game(self) -> QPixmap:
        """The game's screen at the size it is drawn, scaled once a size."""
        ratio = self.devicePixelRatioF()
        size = QSize(round(self.width() * ratio), round(self.height() * ratio))
        if self._scaled.size() != size and not self._picture.isNull():
            self._scaled = self._picture.scaled(
                size, Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            self._scaled.setDevicePixelRatio(ratio)
        return self._scaled

    def _draw_scan(self, p: QPainter, area: QRectF) -> None:
        """The box the decoder looks in, the game's number and, in game, its result."""
        a = self._area
        box = QRectF(area.width() * a.x, area.height() * a.y,
                     area.width() * a.width, area.height() * a.height)
        # The box's own color, not the theme's: the game behind it is dark.
        accent = QColor(DEFAULT_OVERLAY_COLORS.accent)
        p.setPen(QPen(accent, 1.6, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box)
        # Named with a tag, as the box itself is when it is set: bare words get
        # lost on a game screen. Above it, or below where there is no room.
        p.setFont(self._font(9, 12))
        name = tr("sco.scan_area_name")
        tag = QRectF(0, 0, p.fontMetrics().horizontalAdvance(name) + 9,
                     p.fontMetrics().height() + 2)
        tag.moveLeft(min(box.left() - 1, area.right() - tag.width() - 2))
        tag.moveTop(box.top() - tag.height() - 2 if box.top() > tag.height() + 4
                    else box.bottom() + 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(tag, 2, 2)
        p.setPen(QColor(DEFAULT_OVERLAY_COLORS.background))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, name)
        p.setPen(QColor(200, 240, 250))
        p.setFont(self._font(10.5, 10.5))
        tall = p.fontMetrics().height()
        number = QRectF(box.center().x() - 60, box.center().y() - tall - 3, 120, tall)
        p.drawText(number, Qt.AlignmentFlag.AlignCenter, f"{SAMPLE_SIGNATURE:,}")
        if not self._on_hud:
            return
        # A target has the alerts that last (``ScanLabelWindow``).
        alerts = self._alerts if self._result.watched else frozenset()
        size = LABEL_SIZE_SCALE[self._size] * (ALERT_TEXT_SCALE if "bigger" in alerts else 1)
        p.setFont(self._font(10.5 * size, 12 * size))
        text = format_matches(decode_signature(SAMPLE_SIGNATURE))
        metrics, (wide, high) = p.fontMetrics(), (13, 4) if self._is_on_page() else (18, 6)
        label = QRectF(0, number.bottom() + 2, metrics.horizontalAdvance(text) + wide,
                       metrics.height() + high)
        label.moveLeft(box.center().x() - label.width() / 2)
        colors = OverlayColors.for_theme(self._theme)
        fill = QColor(colors.background)
        fill.setAlpha(215)
        p.setPen(QPen(QColor(colors.accent), 2 if "glow" in alerts else 1.3))
        p.setBrush(fill)
        p.drawRoundedRect(label, 4, 4)
        p.setPen(QColor(ALERT_COLOR if "color" in alerts else colors.text))
        p.drawText(label, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_drawer(self, p: QPainter, area: QRectF) -> None:
        """The drawer at its spot, as small as a screenshot of it would be."""
        drawer = self._small(self._real_drawer(
            self._drawer_size.edge(self._position),
            area.height() * self.SCREEN_WIDTH / self.width()))
        size = drawer.deviceIndependentSize()
        across, down = self.SPOTS[self._position]
        p.drawPixmap(QPointF(area.left() + across * (area.width() - size.width()),
                             area.top() + down * (area.height() - size.height())), drawer)

    def _draw_window(self, p: QPainter, area: QRectF) -> None:
        """The Minerals tab with a scan's result on it, in a window of its own
        where the Overlay tab's Undocked opens one."""
        at = across_from_drawer(QRect(0, 0, self.SCREEN_WIDTH, self.SCREEN_HEIGHT),
                                drawer_edge(self._position)).topLeft()
        window, corner = self._small(self._window), QPointF(at) * self.width() / self.SCREEN_WIDTH
        self._draw_ground(p, QRectF(area.topLeft() + corner, window.deviceIndependentSize()))
        p.drawPixmap(area.topLeft() + corner, window)

    def _small(self, real: QPixmap) -> QPixmap:
        """*real*, of a thing on the game's screen, as it is on the picture."""
        ratio = self.devicePixelRatioF()
        small = real.scaled(real.size() * (self.width() / self.SCREEN_WIDTH * ratio
                                           / real.devicePixelRatio()),
                            Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
        small.setDevicePixelRatio(ratio)
        return small

    def _sharp(self) -> int:
        """How many pixels to draw for each one of the game's screen, so that
        they are enough for this picture on this display."""
        return max(1, math.ceil(self.width() * self.devicePixelRatioF() / self.SCREEN_WIDTH))

    def _blank(self, size: QSize) -> QPixmap:
        """What to draw a thing on that is *size* on the game's screen, for
        ``_small``."""
        sharp = self._sharp()
        real = QPixmap(size * sharp)
        real.setDevicePixelRatio(sharp)
        real.fill(Qt.GlobalColor.transparent)
        return real

    def _real_font(self, px: int) -> QFont:
        """*px* on the game's screen, for what ``_small`` then makes small."""
        font = QFont(self.font())
        font.setPixelSize(px)
        return font

    def _real_drawer(self, edge: str, screen_height: float) -> QPixmap:
        """The drawer at its real size, open on its tab or closed. The tabs are
        painted by the drawer's own tab bar, so they look as they do in game."""
        colors, bar = self._colors(), self._bar
        larger = self.TABS_LARGER if self._is_on_page() else 1
        bar.colors, bar.alpha = colors, panel_alpha(self._opacity)
        bar.set_edge(edge)
        bar.set_sections(list(self._tabs))
        bar.set_current(self._open_tab or None)
        tabs = self._blank(bar.size() * larger)
        sharp = tabs.devicePixelRatio()
        tabs.setDevicePixelRatio(sharp * larger)
        bar.render(tabs, QPoint(), QRegion(), QWidget.RenderFlag(0))
        tabs.setDevicePixelRatio(sharp)
        if not self._open_tab:
            return tabs
        panel = QRect(QPoint(), self._drawer_size.panel(
            self._position, QSize(self.SCREEN_WIDTH, round(screen_height)), bar.size()))
        if not self._panel.isNull():
            panel.setSize(self._panel.deviceIndependentSize().toSize())
        at = QRect(QPoint(), tabs.deviceIndependentSize().toSize())
        at.moveCenter(panel.center())
        if edge in (TOP, BOTTOM) and self._position.endswith("_left"):
            at.moveLeft(panel.left())           # in landscape both start at the corner
        elif edge in (TOP, BOTTOM) and self._position.endswith("_right"):
            at.moveRight(panel.right())
        if edge == LEFT:
            at.moveLeft(panel.right() + 1)
        elif edge == RIGHT:
            at.moveRight(panel.left() - 1)
        elif edge == TOP:
            at.moveTop(panel.bottom() + 1)
        else:
            at.moveBottom(panel.top() - 1)
        whole = panel.united(at)
        drawer = self._blank(whole.size())
        p = QPainter(drawer)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(-whole.topLeft())
        p.drawPixmap(at.topLeft(), tabs)
        self._draw_panel(p, colors, panel)
        if (self._panel.isNull() and self._open_tab == MINERALS
                and not self._drawer_size.lies(self._position)):
            self._draw_minerals(p, colors, panel.size())
        p.end()
        return drawer

    def _is_on_page(self) -> bool:
        """Whether it is the small one on the page, where some things are drawn
        bolder than they are, or they would fade away."""
        return self.width() <= self.LARGEST

    def _draw_ground(self, p: QPainter, at: QRectF) -> None:
        """What a panel lies on, as see-through as it is set."""
        fill = QColor(OverlayColors.for_theme(self._theme).background)
        fill.setAlpha(panel_alpha(self._opacity))
        p.fillRect(at, fill)

    def _draw_panel(self, p: QPainter, colors: OverlayColors, panel: QRect) -> None:
        self._draw_ground(p, QRectF(panel))
        if not self._panel.isNull():
            p.drawPixmap(panel.topLeft(), self._panel)
        pen = QPen(QColor(colors.accent), 2 if self._is_on_page() else 1)
        inset = pen.widthF() / 2
        p.setPen(pen)
        p.drawRect(QRectF(panel).adjusted(inset, inset, -inset, -inset))

    @staticmethod
    def _draw_outline(p: QPainter, colors: OverlayColors, box: QRectF) -> None:
        """A button's edge, or a text box's."""
        p.setPen(QPen(QColor(colors.secondary), 1))
        p.drawRoundedRect(box.adjusted(.5, .5, -.5, -.5), 3, 3)

    def _draw_minerals(self, p: QPainter, colors: OverlayColors, room: QSize) -> None:
        """The Minerals tab, which the drawer opens on as it comes, in a panel as large
        as *room*: its Scan and Resolver sub-tabs, the search, the scan decoder's
        switch, a scan's result where that shows there, the minerals with their boxes
        and Clear all, all where that tab has them."""
        edge = PANEL_EDGE + 1                               # and its outline
        left, right = edge, room.width() - edge
        y = edge + self._draw_sub_tabs(p, colors, QPoint(left, edge), right - left) + CARD_GAP
        middle = Qt.AlignmentFlag.AlignVCenter
        text, grey = QColor(colors.text), QColor(colors.secondary)
        p.setFont(self._real_font(12))
        self._draw_outline(p, colors, QRectF(left, y, right - left, 24))
        p.setPen(grey)
        p.drawText(QRectF(left + 8, y, right - left - 16, 24), middle,
                   tr("sco.minerals_search_placeholder"))
        y += 24 + CARD_GAP
        decoder = QRectF(left, y, right - left, LINE + 2 * CARD_EDGE)
        self._draw_card(p, colors, decoder)
        p.setPen(text)
        p.drawText(decoder.adjusted(CARD_SIDE, 0, 0, 0), middle, tr("overlay.scan_decoder"))
        self._draw_box(p, colors, right - CARD_SIDE, decoder.center().y(), self._decoder)
        y += round(decoder.height()) + CARD_GAP
        if self._in_tab:
            y += self._draw_result(p, colors, QPoint(left, y), right - left) + CARD_GAP
        clear = QRectF(left, room.height() - edge - MAIN_HEIGHT, right - left, MAIN_HEIGHT)
        line = QColor(colors.accent if self._watched else colors.secondary)
        p.setPen(QPen(line, 1))
        p.setBrush(tint(colors.accent, 38) if self._watched else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(clear.adjusted(.5, .5, -.5, -.5), 4, 4)
        p.setBrush(Qt.BrushStyle.NoBrush)
        bold = self._real_font(12)
        bold.setBold(True)
        p.setFont(bold)
        p.drawText(clear, Qt.AlignmentFlag.AlignCenter, tr("overlay.watch_clear"))
        self._draw_mineral_list(
            p, colors, QRectF(left, y, right - left, clear.top() - CARD_GAP - y))

    def _draw_mineral_list(self, p: QPainter, colors: OverlayColors, card: QRectF) -> None:
        self._draw_card(p, colors, card)
        view = card.adjusted(6, 4, -6, -4)                  # as the list's style sheet has it
        # Each row's name, what its box is for (if it has one) and whether it is
        # one of the headings, which Salvage looks like.
        rows = [(tr(f"sco.minerals_{SHIP}"), "", True)]
        rows += [(kind_name(ore), ore, False) for ore in sorted(ORE_SIGNATURES)]
        for tool, gems in GEMS.items():
            kind = GROUP_KINDS[tool]
            rows += [(kind_name(kind), kind, True), *((gem, "", False) for gem in gems)]
        rows.append((kind_name(SALVAGE), SALVAGE, True))
        whole = int(view.height() // ROW)
        if whole < len(rows):
            view.setRight(view.right() - 10)                # a scroll bar beside them
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tint(colors.accent, 110))
            p.drawRoundedRect(QRectF(view.right() + 4, view.top(), 6,
                                     view.height() * whole / len(rows)), 3, 3)
            p.setBrush(Qt.BrushStyle.NoBrush)
        p.save()
        p.setClipRect(view)
        bold = self._real_font(12)
        bold.setBold(True)
        for i, (name, kind, heading) in enumerate(rows):
            # A step further in than its heading.
            step = GROUP_STEP * (1 if heading else 2)
            row = QRectF(view.left(), view.top() + i * ROW, view.width(), ROW)
            if row.top() > view.bottom():
                break
            p.setFont(bold if heading else self._real_font(12))
            p.setPen(QColor(colors.accent if heading else colors.text))
            p.drawText(row.adjusted(step + 3, 0, 0, -1), Qt.AlignmentFlag.AlignVCenter, name)
            if kind:
                self._draw_box(p, colors, row.right() - 2, row.center().y(), kind in self._watched)
            if kind != SALVAGE:                      # the one with nothing to unfold
                draw_arrow(p, row.left() + step - GROUP_STEP / 2, row.center().y(), 1, heading,
                           colors.secondary)
        p.restore()

    def _draw_sub_tabs(self, p: QPainter, colors: OverlayColors, at: QPoint, width: int) -> int:
        """The Minerals tab's sub-tabs, painted by a row like the drawer's.
        Gives its height."""
        self._style_frame(colors)
        for mode, button in zip(MINERALS_MODES, self._sub_tabs.findChildren(QPushButton)):
            button.setText(tr(f"sco.minerals_tab_{mode}"))
        shown = self._sub_tabs
        shown.resize(width, shown.sizeHint().height())
        painted = self._blank(shown.size())
        shown.render(painted, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        p.drawPixmap(at, painted)
        return shown.height()

    @staticmethod
    def _draw_card(p: QPainter, colors: OverlayColors, box: QRectF) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tint(colors.secondary, faded(colors, CARD_ALPHA)))
        p.drawRoundedRect(box, CARD_RADIUS, CARD_RADIUS)
        p.setBrush(Qt.BrushStyle.NoBrush)

    @staticmethod
    def _draw_box(p: QPainter, colors: OverlayColors, right: float, middle: float,
                  ticked: bool) -> None:
        """A tick box."""
        draw_tick(p, right, middle, 1, colors,
                  Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)

    def _style_frame(self, colors: OverlayColors) -> None:
        if colors != self._frame_colors:
            self._frame_colors = colors
            self._frame.setStyleSheet(drawer_panel_style(colors))
            self._result.set_colors(colors)

    def _draw_result(self, p: QPainter, colors: OverlayColors, at: QPoint, width: int) -> int:
        """A scan's result, painted by what shows it on the Minerals tab. Gives
        its height."""
        shown = self._result
        self._style_frame(colors)
        shown.resize(width, shown.heightForWidth(width))
        painted = self._blank(shown.size())
        shown.render(painted, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        p.drawPixmap(at, painted)
        return shown.height()

    def _draw_spots(self, p: QPainter) -> None:
        for name in self.SPOTS:
            if name == self._position:
                continue
            over = name == self._over
            p.setPen(QPen(QColor(DEFAULT_OVERLAY_COLORS.accent) if over
                          else QColor(255, 255, 255, 190), 1.5))
            p.setBrush(QColor(10, 16, 26, 190))
            p.drawEllipse(self._spot(name), self.SPOT_RADIUS + over, self.SPOT_RADIUS + over)


class BigPicture(QDialog):
    """The Preview picture as large as the screen has room for: up to that of a
    1080p screen, where all of it has its real size. It is a popup, with nothing
    but the picture: a click beside the spots, one anywhere off it, or Esc closes
    it."""

    # The least of the screen that shows on each side of it, to click on.
    ROOM_AROUND = 24

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.picture = ScreenPicture(self, largest=ScreenPicture.SCREEN_WIDTH)
        self.picture.clicked.connect(self._on_clicked)
        rows.addWidget(self.picture)
        self._open_for = QElapsedTimer()
        self.retranslate_ui()

    def _on_clicked(self) -> None:
        """The second click of two that opened it lands here, and does nothing."""
        if self._open_for.elapsed() >= QApplication.doubleClickInterval():
            self.close()

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        """One off it, which Qt hands to an open popup: the picture has the rest. It
        only closes this. Without the attribute, which Qt takes back at every press,
        what is there would be clicked too."""
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        self._on_clicked()

    def open_on(self, screen) -> None:
        """Show it in the middle of *screen*."""
        around = self.ROOM_AROUND
        room = screen.availableGeometry().adjusted(around, around, -around, -around)
        self.picture.set_width(min(room.width(), room.height() * 16 // 9))
        self.adjustSize()
        self.move(room.center() - self.rect().center())
        self.picture.setFocus()
        self._open_for.start()
        self.show()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("overlay.looks_group"))
        self.picture.retranslate_ui()


class FoldBox(QFrame):
    """A section that opens and closes with a click on its line, which says
    how things stand while it is closed. ``rows`` is what is inside."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("foldBox")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 3, 10, 3)
        outer.setSpacing(0)
        line = QHBoxLayout()
        self._head = QToolButton()
        self._head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._head.setArrowType(Qt.ArrowType.RightArrow)
        self._head.setCheckable(True)
        self._head.setStyleSheet("QToolButton { border: none; font-weight: bold; padding: 3px; }")
        self._head.setCursor(Qt.CursorShape.PointingHandCursor)
        self._head.toggled.connect(self._on_toggled)
        line.addWidget(self._head)
        self._says = QLabel()
        self._says.setProperty("role", "secondary")
        # It keeps its room while hidden, so the title stays where it is.
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setRetainSizeWhenHidden(True)
        self._says.setSizePolicy(policy)
        line.addWidget(self._says, 1)
        outer.addLayout(line)
        self._inside = QWidget()
        self.rows = QVBoxLayout(self._inside)
        self.rows.setContentsMargins(18, 4, 4, 8)
        self._inside.hide()
        outer.addWidget(self._inside)
        self.refresh_styles()

    def refresh_styles(self) -> None:
        """The frame in the theme's colors, again after a theme swap."""
        self.setStyleSheet("QFrame#foldBox { border-radius: 4px;"
                           f" border: 1px solid {edge_color(self.palette())}; }}")

    def title(self) -> str:
        return self._head.text()

    def setTitle(self, title: str) -> None:  # noqa: N802 (a QGroupBox's name)
        self._head.setText(title)

    def summary(self) -> str:
        return self._says.text()

    def set_summary(self, text: str) -> None:
        self._says.setText(text)

    def is_open(self) -> bool:
        return self._head.isChecked()

    def set_open(self, on: bool) -> None:
        self._head.setChecked(on)

    def _on_toggled(self, on: bool) -> None:
        self._head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self._inside.setVisible(on)
        self._says.setVisible(not on)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        # The whole line works, not only the words on it.
        if event.button() == Qt.MouseButton.LeftButton \
                and event.position().y() <= self._head.geometry().bottom():
            self._head.toggle()
        else:
            super().mousePressEvent(event)


class WatchedMineralsDialog(QDialog):
    """Pick the minerals that set off the alerts, ROC/GEO and hand ones each as
    a group, and salvage among them: all that the scanner can name, in the order
    of the drawer's list, with a box to search them. A tick counts at once
    (``changed``, the whole set)."""

    changed = pyqtSignal(object)

    def __init__(self, watched: Iterable[str], parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 460)
        layout = QVBoxLayout(self)
        self._hint = QLabel()
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)
        self._search = QLineEdit()
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter)
        layout.addWidget(self._search)
        self._list = QListWidget()
        for kind in (*sorted(ORE_SIGNATURES), *GROUP_KINDS.values(), SALVAGE):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, kind)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            self._list.addItem(item)
        self._list.itemChanged.connect(lambda _item: self.changed.emit(self.watched()))
        # A click anywhere on a row ticks it, not only on its little box.
        self._list.itemPressed.connect(self._on_pressed)
        self._list.itemClicked.connect(self._on_clicked)
        self._was = None
        layout.addWidget(self._list, 1)
        row = QHBoxLayout()
        self._clear = RowButton(BUTTON_WIDTH)
        self._clear.clicked.connect(lambda: self.set_watched(()) or self.changed.emit(set()))
        row.addWidget(self._clear)
        row.addStretch()
        self._close = RowButton(BUTTON_WIDTH)
        self._close.setDefault(True)
        self._close.clicked.connect(self.close)
        row.addWidget(self._close)
        layout.addLayout(row)
        self.retranslate_ui()
        self.set_watched(watched)

    def _items(self) -> list:
        return [self._list.item(i) for i in range(self._list.count())]

    def watched(self) -> set:
        return {item.data(Qt.ItemDataRole.UserRole) for item in self._items()
                if item.checkState() == Qt.CheckState.Checked}

    def set_watched(self, watched: Iterable[str]) -> None:
        """Show *watched* without announcing it (ticked in the drawer)."""
        watched = set(watched)
        self._list.blockSignals(True)
        for item in self._items():
            on = item.data(Qt.ItemDataRole.UserRole) in watched
            item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._list.blockSignals(False)
        self._list.viewport().update()

    def _on_pressed(self, item: QListWidgetItem) -> None:
        self._was = (item, item.checkState())

    def _on_clicked(self, item: QListWidgetItem) -> None:
        # A click on the box itself has ticked it already.
        if self._was == (item, item.checkState()):
            on = item.checkState() == Qt.CheckState.Checked
            item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)
        self._was = None

    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for item in self._items():
            item.setHidden(needle not in item.text().casefold())

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("overlay.watch_title"))
        self._hint.setText(tr("overlay.watch_hint"))
        self._search.setPlaceholderText(tr("overlay.watch_search"))
        self._clear.setText(tr("overlay.watch_clear"))
        self._close.setText(tr("overlay.choose_readings_close"))
        self._list.blockSignals(True)
        for item in self._items():
            item.setText(kind_name(item.data(Qt.ItemDataRole.UserRole)))
        self._list.blockSignals(False)


def qr_pixmap(text: str, size: int) -> QPixmap:
    """*text* as a QR code *size* px square, dark on white with its quiet
    zone, which every phone camera reads whatever the theme (#654)."""
    code = segno.make(text, error="m")
    rows = [list(row) for row in code.matrix]
    border = 2
    cells = len(rows) + 2 * border
    image = QPixmap(size, size)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("black"))
    cell = size / cells
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                painter.drawRect(QRectF((x + border) * cell, (y + border) * cell,
                                        cell + 0.5, cell + 0.5))
    painter.end()
    return image


class TabletViewBox(FoldBox):
    """The Overlay tab's Tablet view (#654), folded: its switch (off by
    default, this PC's own), what it does, Enable game controls on the tablet
    view (4.1.0, off by default too) and, while it serves the page, the address
    as a QR code and as text, Copy address and how many devices are watching."""

    toggled = pyqtSignal(bool)
    # Enable game controls on the tablet view, saved before it is announced.
    controls_toggled = pyqtSignal(bool)
    QR_SIZE = 132

    def __init__(self, parent=None):
        super().__init__(parent)
        self._address = ""
        self._watching = 0
        self._error = ""
        self.switch = QCheckBox()
        self.switch.setChecked(AppSettings.get_sco_tablet_view())
        self.switch.toggled.connect(self._on_toggled_switch)
        self.rows.addWidget(self.switch)
        self.about = QLabel()
        self.about.setProperty("role", "secondary")
        self.about.setStyleSheet(f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        self.about.setWordWrap(True)
        self.rows.addWidget(self.about)
        # Whether Enable game controls is on, which this one counts on
        # (set_controls_allowed).
        self._controls_allowed = False
        self.controls_switch = QCheckBox()
        self.controls_switch.setChecked(AppSettings.get_sco_tablet_controls())
        self.controls_switch.toggled.connect(self._on_controls_toggled)
        self.rows.addWidget(self.controls_switch)
        self.controls_hint = QLabel()
        self.controls_hint.setProperty("role", "secondary")
        self.controls_hint.setStyleSheet(
            f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        self.controls_hint.setWordWrap(True)
        self.rows.addWidget(self.controls_hint)
        self.served = QWidget()
        line = QHBoxLayout(self.served)
        line.setContentsMargins(0, 6, 0, 0)
        line.setSpacing(14)
        self.qr = QLabel()
        self.qr.setFixedSize(self.QR_SIZE, self.QR_SIZE)
        line.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(6)
        self.address = QLabel()
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        font = self.address.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.3)
        self.address.setFont(font)
        texts.addWidget(self.address)
        self.copy = RowButton(0)
        self.copy.clicked.connect(self._copy_address)
        texts.addWidget(self.copy, 0, Qt.AlignmentFlag.AlignLeft)
        self.watching = QLabel()
        texts.addWidget(self.watching)
        texts.addStretch()
        line.addLayout(texts, 1)
        self.rows.addWidget(self.served)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.rows.addWidget(self.state)
        self.retranslate_ui()

    def _on_toggled_switch(self, on: bool) -> None:
        AppSettings.set_sco_tablet_view(on)
        self._show()
        self.toggled.emit(on)

    def _on_controls_toggled(self, on: bool) -> None:
        AppSettings.set_sco_tablet_controls(on)
        self.controls_toggled.emit(on)

    def set_controls_allowed(self, on: bool) -> None:
        """Whether there are game controls to put on a tablet at all: grey
        out their switch (kept, not changed) while there are none."""
        self._controls_allowed = on
        self._show()

    def set_serving(self, address: str = "", watching: int = 0, error: str = "") -> None:
        """What the tablet view is doing: serving at *address* (with
        *watching* devices), not serving (""), or *error* when it could not
        start."""
        if address != self._address:
            self.qr.setPixmap(qr_pixmap(address, self.QR_SIZE) if address else QPixmap())
        self._address, self._watching, self._error = address, watching, error
        self._show()

    def _copy_address(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None and self._address:
            clipboard.setText(self._address)

    def _show(self) -> None:
        on = self.switch.isChecked()
        self.controls_switch.setEnabled(on and self._controls_allowed)
        serving = on and bool(self._address)
        self.served.setVisible(serving)
        self.address.setText(self._address)
        self.watching.setText(tr("overlay.tablet_watching", count=self._watching))
        if not on:
            state, summary = "", tr("overlay.tablet_summary_off")
        elif self._error:
            state = summary = tr("overlay.tablet_failed", error=self._error)
        elif serving:
            state, summary = "", self._address
        else:
            state = summary = tr("overlay.tablet_waiting")
        self.state.setText(state)
        self.state.setVisible(bool(state))
        self.set_summary(summary)

    def retranslate_ui(self) -> None:
        self.setTitle(tr("overlay.tablet_group"))
        self.switch.setText(tr("overlay.tablet_view"))
        self.switch.setToolTip(tr("overlay.tablet_view_hint"))
        self.about.setText(tr("overlay.tablet_about"))
        self.controls_switch.setText(tr("overlay.tablet_controls"))
        self.controls_hint.setText(tr("overlay.tablet_controls_hint"))
        self.copy.setText(tr("overlay.tablet_copy"))
        self.qr.setToolTip(tr("overlay.tablet_qr_hint"))
        self._show()
