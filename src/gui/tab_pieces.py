"""What an easier settings tab is made of (4.0.1): its drop-downs, its text boxes,
its card's buttons, and tooltips of long lines, with colors that can be seen on
every theme. Nothing here says anything by itself: the tab sets every text.
"""
from __future__ import annotations

from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QGuiApplication, QPalette, QTextLayout
from PyQt6.QtWidgets import (
    QApplication, QLineEdit, QPushButton, QStyle, QStyleOptionComboBox, QStylePainter, QToolTip,
)

from src.gui.combo_box import NoScrollComboBox
from src.gui.theme import (
    dimmed_color, get_button_color, get_button_text_color, get_title_color,
)

# The gap between the edge of a button and its text, a drop-down's too.
BUTTON_GAP = 10
# The widest a tooltip gets before its text goes on to another line.
TIP_WIDTH = 1000
# Something to do, with a darker twin for a light theme.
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


def style_card_button(button: QPushButton, lit: bool) -> None:
    """A card's button: filled while it is what to press next, plain otherwise.
    A style sheet's color outlives setEnabled(False), so a lit one dims itself
    (#483)."""
    if not lit:
        button.setStyleSheet("font-weight: bold; font-size: 13px; padding: 8px 18px;")
        return
    fill, text = get_button_color("open"), get_button_text_color()
    button.setStyleSheet(
        f"QPushButton {{ background-color: {fill}; color: {text}; font-weight: bold;"
        " font-size: 13px; padding: 8px 18px; }"
        f" QPushButton:disabled {{ background-color: {dimmed_color(fill)};"
        f" color: {dimmed_color(text)}; }}")
