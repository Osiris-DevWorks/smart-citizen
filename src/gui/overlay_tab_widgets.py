"""The Overlay tab's own widgets (4.0.1): the picture of the game's screen, the
folding sections and the list of minerals to watch.

``ScreenPicture`` shows the game's screen in small with what the overlay puts
on it, as it is set now: the drawer at its edge, the scan label under the
number, and the box the scan decoder looks in. Its eight spots move the drawer.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

import segno
from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRegion
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QSizePolicy, QToolButton, QToolTip, QVBoxLayout, QWidget,
)

from src.gui.sco_detach import layouts_icon
from src.gui.sco_cockpit import PAGES
from src.gui.sco_overlay import (
    DEFAULT_OVERLAY_COLORS, DRAWER_PANEL_WIDTH, DRAWER_SIDE_LENGTH, DRAWER_TOP_BOTTOM_LENGTH,
    LABEL_SIZE_SCALE, LAYOUTS_TAB, LEFT, RIGHT, SALVAGE, SAMPLE_SIGNATURE,
    SECTION_ICONS, TOP, OverlayColors, SectionTabBar, drawer_edge, format_matches, panel_alpha,
)
from src.gui.sco_telemetry import MAKER_LOGO_HEIGHT, MAKER_LOGO_WIDTH, fit_logo
from src.gui.tab_pieces import RowButton
from src.gui.theme import get_title_color
from src.utils import sco_themes
from src.utils.i18n import tr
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


ROW_ICONS = {**SECTION_ICONS, "layouts": layouts_icon, "scan": scan_icon, "drawer": drawer_icon,
             "owned": owned_icon, "gear": gear_icon}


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
    p.setPen(QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.drawPath(ROW_ICONS[name]())
    p.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


class ScreenPicture(QWidget):
    """The game's screen in small (see the module's docstring). A click on a
    spot, or the arrow keys, says where the drawer should go with
    ``position_picked`` (an ``AppSettings.SCO_DRAWER_POSITIONS`` name)."""

    position_picked = pyqtSignal(str)

    # Where each spot sits across and down the picture.
    SPOTS = {"top_left": (0, 0), "top_center": (.5, 0), "top_right": (1, 0),
             "middle_left": (0, .5), "middle_right": (1, .5),
             "bottom_left": (0, 1), "bottom_center": (.5, 1), "bottom_right": (1, 1)}
    SPOT_INSET, SPOT_RADIUS, SPOT_REACH = 14, 7, 20
    # It stands for a 1080p screen, and the drawer is drawn at its real size
    # there. Only its tabs are a quarter larger, or their icons were specks.
    SCREEN_WIDTH, TABS_LARGER = 1920, 1.25
    SMALLEST, LARGEST = 380, 624

    def __init__(self, parent=None):
        super().__init__(parent)
        self._position = AppSettings.SCO_DRAWER_POSITION_DEFAULT
        self._opacity = AppSettings.SCO_PANEL_OPACITY_DEFAULT
        self._size = AppSettings.SCO_LABEL_SIZE_DEFAULT
        self._theme = sco_themes.THEME_DEFAULT
        self._area: ScanArea = DEFAULT_AREA
        self._tabs: tuple = ()
        self._open_tab = ""
        self._logos: dict = {}
        self._decoder = self._drawer = True
        self._on_hud = True
        self._picture, self._scaled = QPixmap(get_resource_path(GAME_SCREEN)), QPixmap()
        # The drawer's own tab bar, which only lends its painting.
        self._bar = SectionTabBar(self)
        self._bar.hide()
        self._bar.add_icon(LAYOUTS_TAB, layouts_icon())
        self._over: Optional[str] = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.set_width(self.LARGEST)

    def set_width(self, width: int) -> None:
        """As wide as asked within its limits, always the shape of a screen."""
        width = max(self.SMALLEST, min(width, self.LARGEST))
        self.setFixedSize(width, round(width * 9 / 16))

    def show_settings(self, *, position: str, opacity: int, size: str, area: ScanArea,
                      tabs: Iterable[str], decoder: bool, drawer: bool,
                      theme: str = sco_themes.THEME_DEFAULT, on_hud: bool = True) -> None:
        """Draw it as the overlay is set now. *tabs* are the drawer's tabs,
        *theme* the overlay theme picked (#715), *on_hud* whether the
        decoder's result shows under the number (In Tab, #746, it does not)."""
        self._position, self._opacity, self._size = position, opacity, size
        self._on_hud = on_hud
        self._theme = theme
        self._area, self._tabs = area, tuple(tabs)
        self._open_tab = self._tab_shown()
        self._decoder, self._drawer = decoder, drawer and bool(self._tabs)
        self.update()

    def _tab_shown(self) -> str:
        """The tab the drawer is drawn open on: one with the maker's logo in a
        maker's theme, else the first."""
        if OverlayColors.for_theme(self._theme).maker_id:
            for name in LOGO_TABS:
                if name in self._tabs:
                    return name
        return self._tabs[0] if self._tabs else ""

    def retranslate_ui(self) -> None:
        self.setAccessibleName(tr("overlay.picture_hint"))
        self.update()

    # -- the spots -----------------------------------------------------------

    def _spot(self, name: str) -> QPointF:
        across, down = self.SPOTS[name]
        inset = self.SPOT_INSET
        return QPointF(inset + across * (self.width() - 2 * inset),
                       inset + down * (self.height() - 2 * inset))

    def spot_at(self, at: QPointF) -> Optional[str]:
        """The spot under (or right beside) the pointer."""
        for name in self.SPOTS:
            away = self._spot(name) - at
            if max(abs(away.x()), abs(away.y())) <= self.SPOT_REACH:
                return name
        return None

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        name = self.spot_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and name is not None:
            self._pick(name)

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        name = self.spot_at(event.position())
        if name == self._over:
            return
        self._over = name
        self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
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
        if name != self._position and self.isEnabled():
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
        if self._drawer:
            self._draw_drawer(p, area)
            self._draw_spots(p)
        p.setClipping(False)
        edge = QColor(get_title_color()) if self.hasFocus() \
            else self.palette().color(QPalette.ColorRole.Mid)
        p.setPen(QPen(edge, 1.5 if self.hasFocus() else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(area, 6, 6)

    def _font(self, px: float, bold: bool = False) -> QFont:
        """*px* at the picture's largest, less when it is smaller."""
        font = QFont(self.font())
        font.setPixelSize(max(7, round(px * self.width() / self.LARGEST)))
        font.setBold(bold)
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
        """The box the decoder looks in, the game's number and the label."""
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
        p.setFont(self._font(9, bold=True))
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
        p.setFont(self._font(10.5, bold=True))
        tall = p.fontMetrics().height()
        number = QRectF(box.center().x() - 60, box.center().y() - tall - 3, 120, tall)
        p.drawText(number, Qt.AlignmentFlag.AlignCenter, f"{SAMPLE_SIGNATURE:,}")
        if not self._on_hud:
            return
        p.setFont(self._font(10.5 * LABEL_SIZE_SCALE[self._size], bold=True))
        text = format_matches(decode_signature(SAMPLE_SIGNATURE))
        metrics = p.fontMetrics()
        label = QRectF(0, number.bottom() + 2, metrics.horizontalAdvance(text) + 13,
                       metrics.height() + 4)
        label.moveLeft(box.center().x() - label.width() / 2)
        colors = OverlayColors.for_theme(self._theme)
        fill = QColor(colors.background)
        fill.setAlpha(215)
        p.setPen(QPen(QColor(colors.accent), 1.3))
        p.setBrush(fill)
        p.drawRoundedRect(label, 4, 4)
        p.setPen(QColor(colors.text))
        p.drawText(label, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_drawer(self, p: QPainter, area: QRectF) -> None:
        """The drawer at its spot, as small as a screenshot of it would be."""
        scale, ratio = self.width() / self.SCREEN_WIDTH, self.devicePixelRatioF()
        drawer = self._real_drawer(drawer_edge(self._position), area.height() / scale)
        drawer = drawer.scaled(drawer.size() * (scale * ratio),
                               Qt.AspectRatioMode.IgnoreAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        drawer.setDevicePixelRatio(ratio)
        size = drawer.deviceIndependentSize()
        across, down = self.SPOTS[self._position]
        p.drawPixmap(QPointF(area.left() + across * (area.width() - size.width()),
                             area.top() + down * (area.height() - size.height())), drawer)

    def _real_drawer(self, edge: str, screen_height: float) -> QPixmap:
        """The drawer at its real size, open on its tab. The tabs are
        painted by the drawer's own tab bar, so they look as they do in game."""
        colors, bar, larger = OverlayColors.for_theme(self._theme), self._bar, self.TABS_LARGER
        bar.colors, bar.alpha = colors, panel_alpha(self._opacity)
        bar.set_edge(edge)
        bar.set_sections(list(self._tabs))
        bar.set_current(self._open_tab)
        tabs = QPixmap(bar.size() * larger)
        tabs.fill(Qt.GlobalColor.transparent)
        tabs.setDevicePixelRatio(larger)
        bar.render(tabs, QPoint(), QRegion(), QWidget.RenderFlag(0))
        tabs.setDevicePixelRatio(1)
        panel = QRect(0, 0, DRAWER_PANEL_WIDTH, int(screen_height * (
            DRAWER_SIDE_LENGTH if edge in (LEFT, RIGHT) else DRAWER_TOP_BOTTOM_LENGTH)))
        at = QRect(QPoint(), tabs.size())
        at.moveCenter(panel.center())
        if edge == LEFT:
            at.moveLeft(panel.right() + 1)
        elif edge == RIGHT:
            at.moveRight(panel.left() - 1)
        elif edge == TOP:
            at.moveTop(panel.bottom() + 1)
        else:
            at.moveBottom(panel.top() - 1)
        whole = panel.united(at)
        drawer = QPixmap(whole.size())
        drawer.fill(Qt.GlobalColor.transparent)
        p = QPainter(drawer)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(-whole.topLeft())
        p.drawPixmap(at.topLeft(), tabs)
        fill = QColor(colors.background)
        fill.setAlpha(bar.alpha)
        p.fillRect(panel, fill)
        # The outline is bolder than the real one, or it fades away in small.
        p.setPen(QPen(QColor(colors.accent), 2))
        p.drawRect(panel.adjusted(1, 1, -1, -1))
        self._draw_section(p, colors, panel.height())
        p.end()
        return drawer

    def _draw_section(self, p: QPainter, colors: OverlayColors, height: int) -> None:
        """What the open tab shows: the scan decoder's switch, the search and
        the minerals with their boxes, as the Minerals tab has them. Another
        tab has its name there, and plain rows, with the maker's logo and
        name on Ship in a maker's theme."""
        minerals, right = self._open_tab == "minerals", DRAWER_PANEL_WIDTH - 10
        text, line, grey = QColor(colors.text), QColor(colors.secondary), QColor(colors.text)
        grey.setAlpha(130)
        font, middle = QFont(self.font()), Qt.AlignmentFlag.AlignVCenter
        font.setPixelSize(12)
        p.setFont(font)
        title = QRectF(10, 14, right - 10, 20)
        if minerals:
            clear = tr("overlay.watch_clear")
            button = QRectF(title)
            button.setLeft(right - p.fontMetrics().horizontalAdvance(clear) - 18)
            p.setPen(QPen(line, 1))
            p.drawRoundedRect(button, 3, 3)
            p.setPen(text)
            p.drawText(button, Qt.AlignmentFlag.AlignCenter, clear)
            p.fillRect(QRectF(10, 18, 12, 12), QColor(colors.accent))
            title.setCoords(28, title.top(), button.left() - 6, title.bottom())
        p.setPen(text)
        p.drawText(title, middle, tr(
            "overlay.scan_decoder" if minerals else f"sco.section_{self._open_tab}"))
        first_row = 70
        if self._open_tab in LOGO_TABS and colors.maker_id:
            first_row = self._draw_maker(p, colors, QRectF(10, 40, right - 10, 44)) + 8
        else:
            p.setPen(QPen(line, 1))
            p.drawRoundedRect(QRectF(10, 40, right - 10, 24), 3, 3)
        if minerals:
            p.setPen(grey)
            p.drawText(QRectF(17, 40, right - 24, 24), middle,
                       tr("sco.minerals_search_placeholder"))
        for i, kind in enumerate([*sorted(ORE_SIGNATURES), SALVAGE]):
            row = QRectF(33, first_row + i * 16, 260, 16)
            if row.bottom() > height - 8:
                break
            if not minerals:
                p.fillRect(QRectF(12, row.top() + 6, 90 + 23 * (i * 5 % 8), 5), grey)
                continue
            p.setPen(text)
            p.drawText(row, middle, watch_name(kind))
            p.drawRect(QRectF(right - 25, row.top() + 2, 12, 12))
            if kind != SALVAGE:                      # the one with nothing to unfold
                arrow = QPainterPath(QPointF(17, row.top() + 4))
                arrow.lineTo(21.5, row.top() + 8)
                arrow.lineTo(17, row.top() + 12)
                p.fillPath(arrow, grey)

    def _draw_maker(self, p: QPainter, colors: OverlayColors, box: QRectF) -> float:
        """The Ship tab's top line in a maker's theme: the logo, then the
        maker's name in its heading font. Gives where it ends."""
        logo = self._logos.get(colors.logo)
        if logo is None:
            logo = QPixmap(str(get_resource_path(colors.logo)))
            self._logos[colors.logo] = logo
        left = box.left()
        if not logo.isNull():
            # As the Info tab holds it, in a box as tall as this line.
            width, height = fit_logo(logo.width(), logo.height(),
                                     box.height() * MAKER_LOGO_WIDTH / MAKER_LOGO_HEIGHT,
                                     box.height())
            p.drawPixmap(QRectF(left, box.center().y() - height / 2, width, height), logo,
                         QRectF(logo.rect()))
            left += width + 10
        font = QFont(colors.heading_font)
        font.setPixelSize(15)
        font.setWeight(QFont.Weight(colors.heading_weight))
        font.setItalic(colors.heading_italic)
        p.setFont(font)
        p.setPen(QColor(colors.accent))
        p.drawText(QRectF(left, box.top(), box.right() - left, box.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, colors.maker_name)
        return box.bottom()

    def _draw_spots(self, p: QPainter) -> None:
        for name in self.SPOTS:
            if name == self._position:
                continue
            over = name == self._over
            p.setPen(QPen(QColor(DEFAULT_OVERLAY_COLORS.accent) if over
                          else QColor(255, 255, 255, 190), 1.5))
            p.setBrush(QColor(10, 16, 26, 190))
            p.drawEllipse(self._spot(name), self.SPOT_RADIUS + over, self.SPOT_RADIUS + over)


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


def watch_name(kind: str) -> str:
    """What a mineral to watch, or salvage, is called: as the scan label does."""
    return tr(f"sco.kind_{kind}") if kind == SALVAGE else kind.title()


class WatchedMineralsDialog(QDialog):
    """Pick the minerals that set off the alerts, salvage among them: every one
    the scanner can name, with a box to search them. A tick counts at once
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
        for kind in sorted(ORE_SIGNATURES) + [SALVAGE]:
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
            item.setText(watch_name(item.data(Qt.ItemDataRole.UserRole)))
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
