"""What an easier settings tab is made of (4.0.1): its buttons and drop-downs,
which all have the same gap around their texts."""
from __future__ import annotations

from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QPushButton, QStyle, QStyleOptionComboBox, QStylePainter

from src.gui.combo_box import NoScrollComboBox

# The gap between the edge of a button and its text, a drop-down's too.
BUTTON_GAP = 10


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
