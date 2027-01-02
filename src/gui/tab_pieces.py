"""What an easier settings tab is made of (4.0.1): a card that says how things
stand, and boxes of rows. The Config and Enhancements tabs are built from these.

A row is one setting or tool, read from left to right: its icon, its name, a
line about it (or the folder it is set to), and at the right end the controls
that change it. Nothing here says anything by itself: the tab sets every text.
"""
from __future__ import annotations

import math
from typing import Callable, Optional

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QTextLayout,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSizePolicy, QStyle, QStyleOptionButton, QStyleOptionComboBox, QStylePainter,
    QToolButton, QToolTip, QVBoxLayout, QWidget,
)

from src.gui.combo_box import NoScrollComboBox
from src.gui.theme import (
    dimmed_color, get_button_color, get_button_text_color, get_title_color,
)

# Every icon is drawn on a 24 by 24 grid, as the overlay drawer's are.
ICON_GRID = 24
ROW_ICON, ROW_HEIGHT = 18, 32
# The least a row's line may be squeezed to before the tab puts its two
# columns under each other instead.
ABOUT_WIDTH = 130
# The gap between the edge of a button and its text, a drop-down's too.
BUTTON_GAP = 10
# The widest a tooltip gets before its text goes on to another line.
TIP_WIDTH = 1000
# The card's dot, and what its color says: fine, something to do, something
# missing, or a job at work. Each has a darker twin for a light theme.
DOT_SIZE = 16
GOOD, WAITING, MISSING, BUSY, IDLE = "good", "waiting", "missing", "busy", "idle"
CARD_COLORS = {GOOD: ("#5CFF8A", "#2e8b50"), WAITING: ("#ffb74d", "#b86200"),
               MISSING: ("#ff6b6b", "#b3261e"), BUSY: ("#4FD7E8", "#1a73c7"),
               IDLE: ("#6f8aa3", "#5c6670")}
WARNING_COLOR = ("#ff9800", "#9c4a00")


# -- colors that can be seen on every theme ----------------------------------

def edge_color(palette: QPalette, strength: float = .25) -> str:
    """The color of a frame on this theme: *strength* of the way from the
    window's background to its text."""
    back, text = (palette.color(role) for role in (
        QPalette.ColorRole.Window, QPalette.ColorRole.WindowText))
    return QColor(*(round(b + (t - b) * strength) for b, t in zip(
        back.getRgb()[:3], text.getRgb()[:3]))).name()


def shade(pair: tuple, palette: QPalette) -> str:
    """The one of a (bright, dark) pair of colors that shows on this theme."""
    return pair[palette.color(QPalette.ColorRole.Window).lightness() > 128]


def wrapped_tip(text: str) -> str:
    """*text* as a tooltip of long lines: ``TIP_WIDTH`` at most, and no more
    than three quarters of a small screen. Left to itself Qt makes it one line
    up to the width of the screen (the DataForge cache folder's was 2,525 px),
    and a longer one, or rich text, a narrow box of many short lines."""
    screen = QGuiApplication.primaryScreen()
    width = min(TIP_WIDTH, screen.availableGeometry().width() * 3 // 4) if screen else TIP_WIDTH
    lines = []
    for paragraph in text.split("\n"):
        units = paragraph.encode("utf-16-le")           # what Qt counts in
        layout = QTextLayout(paragraph, QToolTip.font())
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            start = 2 * line.textStart()
            lines.append(
                units[start:start + 2 * line.textLength()].decode("utf-16-le").rstrip(" "))
        layout.endLayout()
    return "\n".join(lines)


def style_field(field: QLineEdit) -> None:
    """An edge a text box can be seen by: without one it was the same color as
    the page, so it did not look like something to type in."""
    field.setStyleSheet(
        f"QLineEdit {{ border: 1px solid {edge_color(QApplication.palette())};"
        " border-radius: 3px; padding: 3px 6px; }"
        f" QLineEdit:focus {{ border-color: {get_title_color()}; }}")


# -- the icons ----------------------------------------------------------------

def _lines(*strokes, ellipses=(), boxes=()) -> QPainterPath:
    """Strokes of (x, y) points, ellipses (x, y, rx, ry) and rounded boxes
    (x, y, width, height, radius)."""
    path = QPainterPath()
    for points in strokes:
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
    for x, y, rx, ry in ellipses:
        path.addEllipse(QPointF(x, y), rx, ry)
    for x, y, width, height, radius in boxes:
        path.addRoundedRect(QRectF(x, y, width, height), radius, radius)
    return path


def _arc(path: QPainterPath, radius: float, start: float, sweep: float,
         middle: float = 12) -> QPainterPath:
    """*path* with part of a circle around the grid's middle added (degrees)."""
    box = QRectF(12 - radius, middle - radius, 2 * radius, 2 * radius)
    path.arcMoveTo(box, start)
    path.arcTo(box, start, sweep)
    return path


def _folder() -> QPainterPath:
    return _lines(((3, 18.5), (3, 5.5), (9, 5.5), (11.5, 8), (21, 8), (21, 18.5), (3, 18.5)))


def _layers() -> QPainterPath:
    return _lines(((12, 3.5), (21, 8.5), (12, 13.5), (3, 8.5), (12, 3.5)),
                  ((3, 12.5), (12, 17.5), (21, 12.5)), ((3, 16.5), (12, 21.5), (21, 16.5)))


def _globe() -> QPainterPath:
    return _lines(((3, 12), (21, 12)), ellipses=((12, 12, 9, 9), (12, 12, 4, 9)))


def _spark() -> QPainterPath:
    return _lines(((12, 3), (14, 10), (21, 12), (14, 14), (12, 21), (10, 14), (3, 12), (10, 10),
                   (12, 3)))


def _into_tray() -> QPainterPath:
    return _lines(((12, 3), (12, 14.5)), ((7.5, 10), (12, 14.5), (16.5, 10)),
                  ((4, 14), (4, 20.5), (20, 20.5), (20, 14)))


def _box() -> QPainterPath:
    return _lines(((10, 12.5), (14, 12.5)), ((4.5, 9), (4.5, 20), (19.5, 20), (19.5, 9)),
                  boxes=((3, 4, 18, 5, 1),))


def _clock_back() -> QPainterPath:
    path = _lines(((3.2, 5), (3.8, 10), (8.8, 9.4)), ((12, 7.5), (12, 12.4), (15.4, 14.4)))
    return _arc(path, 8.4, 160, -320, middle=12.4)


def _bin() -> QPainterPath:
    return _lines(((4, 6.5), (20, 6.5)), ((9, 6.5), (9.6, 3.5), (14.4, 3.5), (15, 6.5)),
                  ((6, 6.5), (7, 20.5), (17, 20.5), (18, 6.5)), ((10, 10.5), (10.3, 16.8)),
                  ((14, 10.5), (13.7, 16.8)))


def _eye() -> QPainterPath:
    path = QPainterPath(QPointF(2.5, 12))
    path.quadTo(QPointF(12, 1.5), QPointF(21.5, 12))
    path.quadTo(QPointF(12, 22.5), QPointF(2.5, 12))
    path.addEllipse(QPointF(12, 12), 3, 3)
    return path


def _found() -> QPainterPath:
    return _lines(((15.2, 15.2), (21, 21)), ((7, 10), (13, 10)), ((10, 7), (10, 13)),
                  ellipses=((10, 10, 7, 7),))


def _two_arrows() -> QPainterPath:
    path = _lines(((19.6, 3.4), (19.9, 8.6), (14.7, 8.6)), ((4.4, 20.6), (4.1, 15.4), (9.3, 15.4)))
    return _arc(_arc(path, 8.4, 24, 130), 8.4, 204, 130)


def _half_shaded() -> QPainterPath:
    return _lines(((12, 3), (12, 21)), ((12, 7), (15.6, 4)), ((12, 12), (19.8, 7.6)),
                  ((12, 17), (20.6, 12.2)), ellipses=((12, 12, 9, 9),))


def _letter() -> QPainterPath:
    return _lines(((4.5, 19.5), (12, 4), (19.5, 19.5)), ((7.6, 13.6), (16.4, 13.6)))


def _taskbar() -> QPainterPath:
    return _lines(((3, 16), (21, 16)), ((15, 18.2), (18, 18.2)), ((12, 6.5), (12, 13)),
                  ((9.2, 10.4), (12, 13), (14.8, 10.4)), boxes=((3, 3.5, 18, 17, 1.5),))


def _question() -> QPainterPath:
    path = _lines(ellipses=((12, 12, 9, 9),))
    path.moveTo(9.2, 9.6)
    path.cubicTo(9.2, 5.6, 14.8, 5.6, 14.8, 9.4)
    path.cubicTo(14.8, 11.8, 12, 11.6, 12, 14)
    path.moveTo(12, 16.9)
    path.lineTo(12, 17.1)
    return path


def _download() -> QPainterPath:
    return _lines(((12, 3), (12, 16)), ((7, 11), (12, 16), (17, 11)), ((4.5, 20.5), (19.5, 20.5)))


def _drum() -> QPainterPath:
    path = _lines(ellipses=((12, 5.5, 8, 2.8),))
    path.moveTo(4, 5.5)
    path.lineTo(4, 18.5)
    path.arcTo(QRectF(4, 15.7, 16, 5.6), 180, 180)
    path.lineTo(20, 5.5)
    path.moveTo(4, 12)
    path.arcTo(QRectF(4, 9.2, 16, 5.6), 180, 180)
    return path


def _screen() -> QPainterPath:
    """A screen with a panel down its right side: the overlay's drawer."""
    return _lines(((15, 4.5), (15, 16.5)), ((9, 20.5), (15, 20.5)), ((12, 16.5), (12, 20.5)),
                  boxes=((3, 4.5, 18, 12, 1.5),))


def _shield() -> QPainterPath:
    return _lines(((12, 3), (19.5, 6), (19.5, 11.5), (12, 21), (4.5, 11.5), (4.5, 6), (12, 3)),
                  ((8.5, 11.5), (11, 14), (15.5, 9)))


def _tag() -> QPainterPath:
    # The top edge at 4.5, so that some of its pixels are wholly inked at both
    # sizes: a row's icon is drawn at 18 px too, where 4 left none solid.
    return _lines(((3.5, 4.5), (11.5, 4.5), (20.5, 13), (13, 20.5), (4, 11.5), (3.5, 4.5)),
                  ellipses=((8, 8.5, 1.5, 1.5),))


def _sheet() -> QPainterPath:
    """A page of lines: a blueprint list."""
    return _lines(((8, 8.5), (16, 8.5)), ((8, 12), (16, 12)), ((8, 15.5), (13, 15.5)),
                  boxes=((4.5, 3, 15, 18, 1.5),))


def _speaker() -> QPainterPath:
    """A loudspeaker and two sound waves: a volume."""
    return _lines(((3.5, 9.5), (7.5, 9.5), (12.5, 5), (12.5, 19), (7.5, 14.5), (3.5, 14.5),
                   (3.5, 9.5)),
                  ((15.5, 9), (17, 12), (15.5, 15)), ((18, 6.5), (20.5, 12), (18, 17.5)))


def _star() -> QPainterPath:
    points = []
    for i in range(11):
        angle, reach = math.pi * (i / 5 - .5), 4 if i % 2 else 9.5
        points.append((12 + reach * math.cos(angle), 12.8 + reach * math.sin(angle)))
    return _lines(points)


ICONS: "dict[str, Callable[[], QPainterPath]]" = {
    "folder": _folder, "channel": _layers, "language": _globe, "shaders": _spark,
    "import": _into_tray, "backup": _box, "restore": _clock_back, "reset": _bin,
    "preview": _eye, "discovered": _found, "sync": _two_arrows, "theme": _half_shaded,
    "font": _letter, "tray": _taskbar, "tour": _question, "updates": _download, "cache": _drum,
    "screen": _screen, "shield": _shield, "tag": _tag, "sheet": _sheet,
    "volume": _speaker, "star": _star,
}


def path_pixmap(path: QPainterPath, color: str, size: int = ROW_ICON) -> QPixmap:
    """An icon drawn on the ``ICON_GRID``, in *color*, *size* px."""
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size * ratio / ICON_GRID, size * ratio / ICON_GRID)
    painter.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(path)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def icon_pixmap(name: str, color: str, size: int = ROW_ICON) -> QPixmap:
    """The icon *name* in *color*, *size* px."""
    return path_pixmap(ICONS[name](), color, size)


# -- the parts of a row -------------------------------------------------------

class RowLabel(QLabel):
    """A row's name or the line about it. A click on it goes to the row's tick
    box, where the row has one, so the words work as the box does."""

    clicked = pyqtSignal()

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton \
                and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


def row_name() -> RowLabel:
    """A label for a row's name."""
    label = RowLabel()
    # Through the font, not a style sheet: its width is then known at once.
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def row_about() -> RowLabel:
    """A label for the line about a row: dimmed, and it wraps."""
    label = RowLabel()
    label.setProperty("role", "secondary")
    label.setStyleSheet("font-size: 12px;")
    label.setWordWrap(True)
    label.setMinimumWidth(ABOUT_WIDTH)
    return label


class RowTick(QCheckBox):
    """A tick box at the end of its row. Its name is still its text, for a
    screen reader, but the row's own label shows it: only the box is drawn."""

    def _option(self) -> QStyleOptionButton:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text, option.icon = "", QIcon()
        return option

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        style, option = self.style(), self._option()
        return QSize(style.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, option, self) + 2,
                     style.pixelMetric(QStyle.PixelMetric.PM_IndicatorHeight, option, self) + 4)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return self.sizeHint()

    def hitButton(self, pos) -> bool:  # noqa: N802 (Qt's name)
        # Qt's own asks where the text it thinks it drew is.
        return self.rect().contains(pos)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        option, painter = self._option(), QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_CheckBox, option)
        if option.state & QStyle.StateFlag.State_KeyboardFocusChange \
                and option.state & QStyle.StateFlag.State_HasFocus:
            return                              # the style's own edge shows the focus
        # The style's edge is a shade of the page behind it, so an empty box
        # could hardly be seen.
        box = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter.setPen(QColor(edge_color(QApplication.palette(), .6 if self.isEnabled() else .25)))
        painter.drawRect(box.adjusted(0, 0, -1, -1))


def row_button() -> QPushButton:
    """A button at the end of a row."""
    button = QPushButton()
    button.setStyleSheet(f"padding: 3px {BUTTON_GAP}px;")
    return button


class RowButton(QPushButton):
    """A button at the end of a row, *least* px wide or more."""

    def __init__(self, least: int = 0, parent=None):
        super().__init__(parent)
        self._least = least
        self.setStyleSheet(f"padding: 3px {BUTTON_GAP}px;")

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        # Not a minimum width: a narrow window could then squeeze a button
        # down to it, and cut a text that needs more.
        return super().sizeHint().expandedTo(QSize(self._least, 0))


class RowPicker(NoScrollComboBox):
    """A drop-down at the end of a row, with the gap a button has around its
    text. The style's own is half of that, so the text sat against the edge
    under buttons whose text does not."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # As wide as its longest choice at any time, not as it first showed:
        # the choices come later, and a language switch renames them.
        self.setSizeAdjustPolicy(self.SizeAdjustPolicy.AdjustToContents)

    def _option(self) -> QStyleOptionComboBox:
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        return option

    def _shift(self) -> int:
        """How much further in the text goes than the style puts it."""
        field = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, self._option(),
            QStyle.SubControl.SC_ComboBoxEditField, self)
        return max(BUTTON_GAP - field.left(), 0)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return super().sizeHint() + QSize(self._shift(), 0)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        # Qt works its own out once, before the choices are there, so a narrow
        # window could squeeze it until its text was cut.
        return self.sizeHint()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        option, painter = self._option(), QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        option.rect = option.rect.adjusted(self._shift(), 0, 0, 0)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)


class RowBox(QGroupBox):
    """A titled box of rows."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(12, 5, 12, 5)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(1)
        self._grid.setColumnStretch(2, 1)
        self._icons: "list[tuple[QLabel, str]]" = []
        self._fields: "list[QLineEdit]" = []

    def add_row(self, icon: str, name: Optional[QLabel], middle: Optional[QWidget],
                *controls: QWidget) -> None:
        """One row. Without a name the line about it starts in its place, for a
        button that says its own name. *middle* is that line, or a folder box."""
        row = self._grid.rowCount()
        picture = QLabel()
        picture.setFixedSize(ROW_ICON + 2, ROW_ICON + 2)
        self._icons.append((picture, icon))
        self._grid.addWidget(picture, row, 0)
        if name is not None:
            self._grid.addWidget(name, row, 1)
        # In one cell, so that each line has all the room its own row's
        # controls leave, whatever the other rows end in.
        line = QHBoxLayout()
        line.setSpacing(6)
        if middle is None:
            line.addStretch(1)
        else:
            line.addWidget(middle, 1)
        for control in controls:
            line.addWidget(control)
            if isinstance(control, RowTick):
                for label in (name, middle):
                    if isinstance(label, RowLabel):
                        label.clicked.connect(control.click)
        if isinstance(middle, QLineEdit):
            self._fields.append(middle)
        self._grid.addLayout(line, row, 2 if name is not None else 1,
                             1, 1 if name is not None else 2)
        self._grid.setRowMinimumHeight(row, ROW_HEIGHT)

    def add_line(self, label: QLabel) -> None:
        """A line of its own under the last row, set in under its controls."""
        self._grid.addWidget(label, self._grid.rowCount(), 1, 1, 2)

    def refresh_styles(self) -> None:
        """The theme's colors, again after a theme swap."""
        for picture, icon in self._icons:
            picture.setPixmap(icon_pixmap(icon, get_title_color()))
        for field in self._fields:
            style_field(field)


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
                           f" border: 1px solid {edge_color(QApplication.palette())}; }}")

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


# -- the card -----------------------------------------------------------------

class StatusCard(QFrame):
    """The card on top of a tab: a dot whose color says how things stand, the
    words beside it (``words``), and the buttons for it (``buttons``)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statusCard")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 9, 18, 9)
        row.setSpacing(14)
        self._dot = QLabel()
        self._dot.setFixedSize(DOT_SIZE, DOT_SIZE)
        row.addWidget(self._dot)
        self.words = QVBoxLayout()
        self.words.setSpacing(2)
        row.addLayout(self.words, 1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        row.addLayout(self.buttons)
        self._look = GOOD

    def look(self) -> str:
        return self._look

    def set_look(self, look: str) -> None:
        """One of ``GOOD``, ``WAITING``, ``MISSING``, ``BUSY`` and ``IDLE``."""
        self._look = look
        self.refresh_styles()

    def refresh_styles(self) -> None:
        """The theme's colors, again after a theme swap."""
        # The app's palette: the card's own gives its tint as the window color
        # once it has one, and so read a dark theme as a light one.
        palette = QApplication.palette()
        color = QColor(shade(CARD_COLORS[self._look], palette))
        edge = (edge_color(palette) if self._look in (BUSY, IDLE)
                else color.darker(150).name())
        self._dot.setStyleSheet(
            f"border-radius: {DOT_SIZE // 2}px; background: {color.name()};")
        self.setStyleSheet(
            f"QFrame#statusCard {{ border: 1px solid {edge}; border-radius: 6px; background:"
            f" rgba({color.red()}, {color.green()}, {color.blue()}, 26); }}")


def style_card_button(button: QPushButton, lit: bool) -> None:
    """A card's button: filled while it is what to press next, plain otherwise.
    A style sheet's color outlives setEnabled(False), so a lit one dims itself
    (#483). For the button alone, or its tooltip would be in bold too."""
    if not lit:
        button.setStyleSheet(
            "QPushButton { font-weight: bold; font-size: 13px; padding: 8px 18px; }")
        return
    fill, text = get_button_color("open"), get_button_text_color()
    button.setStyleSheet(
        f"QPushButton {{ background-color: {fill}; color: {text}; font-weight: bold;"
        " font-size: 13px; padding: 8px 18px; }"
        f" QPushButton:disabled {{ background-color: {dimmed_color(fill)};"
        f" color: {dimmed_color(text)}; }}")
