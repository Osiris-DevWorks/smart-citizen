"""What an easier settings tab is made of (4.0.1): a card that says how things
stand, sections that fold away, drop-downs, text boxes, and tooltips of long
lines, with colors that can be seen on every theme. Nothing here says anything
by itself: the tab sets every text.
"""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QGuiApplication, QPainter, QPainterPath, QPalette, QPen, QPixmap, QTextLayout,
)
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QStyle,
    QStyleOptionComboBox, QStylePainter, QToolButton, QToolTip, QVBoxLayout, QWidget,
)

from src.gui.combo_box import NoScrollComboBox
from src.gui.theme import (
    dimmed_color, get_button_color, get_button_text_color, get_title_color,
)

# Every icon is drawn on a 24 by 24 grid, as the overlay drawer's are.
ICON_GRID = 24
ROW_ICON, ROW_HEIGHT = 18, 32
# The gap between the edge of a button and its text, a drop-down's too.
BUTTON_GAP = 10
# The widest a tooltip gets before its text goes on to another line.
TIP_WIDTH = 1000
# The card's dot, and what its color says: fine, something to do, a job at
# work, or nothing made yet. Each has a darker twin for a light theme.
DOT_SIZE = 16
GOOD, WAITING, BUSY, IDLE = "good", "waiting", "busy", "idle"
CARD_COLORS = {GOOD: ("#5CFF8A", "#2e8b50"), WAITING: ("#ffb74d", "#b86200"),
               BUSY: ("#4FD7E8", "#1a73c7"), IDLE: ("#6f8aa3", "#5c6670")}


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
    up to the width of the screen, and a longer one, or rich text, a narrow box
    of many short lines."""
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


# -- the parts of a tab --------------------------------------------------------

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


class RowLabel(QLabel):
    """A row's name or the line about it. A click on it goes to the row's tick
    box, where the row has one, so the words work as the box does."""

    clicked = pyqtSignal()

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton \
                and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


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
        """One of ``GOOD``, ``WAITING``, ``BUSY`` and ``IDLE``."""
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
