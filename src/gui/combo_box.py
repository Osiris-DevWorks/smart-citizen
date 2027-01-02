"""Combo box behaviour shared by every drop-down of the app and the overlay.

``DropDown`` is what all of them are: its choice stays marked in the open list,
which the theme's style opens under the box (``SH_ComboBox_Popup``).
``NoScrollComboBox`` (Enhancements, Blueprint Tracker, Overlay and Config tabs)
lets the mouse wheel scroll the page instead of changing an unfocused combo's
selection, and ``reposition_combo_popup_below_if_it_fits`` keeps the option
list below the box where it fits.
"""
from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QComboBox, QStyle, QStyledItemDelegate, QStyleOptionComboBox

# The rows an open list shows before it scrolls.
MOST_ROWS = 12
# How the choice is marked while the mouse is on another row: how solid its fill
# is, and how wide the bar at its start.
PICKED_ALPHA, PICKED_BAR = 70, 3
# How high a row is, in lines of its text.
ROW_LINES = 1.5


class _PickedRowDelegate(QStyledItemDelegate):
    """The rows of an open list. Qt lights the one the mouse is on, by which the
    list no longer said which one is chosen."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802 (Qt's name)
        super().initStyleOption(option, index)
        picture = option.ViewItemFeature.HasDecoration
        if not option.features & picture:
            # The room of a picture as wide as the bar keeps the text clear of it.
            option.features |= picture
            option.decorationSize = QSize(PICKED_BAR, 1)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        size = super().sizeHint(option, index)
        return size.expandedTo(QSize(0, round(ROW_LINES * option.fontMetrics.height())))

    def paint(self, painter, option, index):  # noqa: N802 (Qt's name)
        combo = self.parent()
        picked = index.row() == combo.currentIndex()
        mark = combo.mark_color()
        if picked and not option.state & QStyle.StateFlag.State_Selected:
            fill = QColor(mark)
            fill.setAlpha(PICKED_ALPHA)
            painter.fillRect(option.rect, fill)
        super().paint(painter, option, index)
        if picked:
            painter.fillRect(QRect(option.rect.topLeft(),
                                   QSize(PICKED_BAR, option.rect.height())), mark)


class DropDown(QComboBox):
    """A combo box whose open list keeps its choice marked."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMaxVisibleItems(MOST_ROWS)
        self.setItemDelegate(_PickedRowDelegate(self))
        # Qt leaves it out for a style that lays the list over the box.
        self.view().setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def mark_color(self) -> QColor:
        """What its choice is marked with."""
        return self.palette().color(QPalette.ColorRole.Highlight)

    def showPopup(self):  # noqa: N802 (Qt override)
        """As wide as the box, or as its longest choice where that is more, and
        on the screen with all of it."""
        super().showPopup()
        view = self.view()
        popup, bar = view.window(), view.verticalScrollBar()
        width = max(self.width(), view.sizeHintForColumn(self.modelColumn())
                    + popup.width() - view.viewport().width()
                    + (0 if bar.isVisible() or self.count() <= self.maxVisibleItems()
                       else bar.sizeHint().width()))
        left, area = self.mapToGlobal(QPoint()).x(), self.screen().availableGeometry()
        width = min(width, area.width())
        popup.setGeometry(max(area.left(), min(left, area.right() + 1 - width)),
                          popup.y(), width, popup.height())


class WheelOnlyWithFocus:
    """For a box on a page that scrolls: the wheel over it scrolls the page, and
    changes its value only once it has the focus. Give it StrongFocus, so the
    wheel itself does not focus it."""

    def wheelEvent(self, event):  # noqa: N802 (Qt override)
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class NoScrollComboBox(WheelOnlyWithFocus, DropDown):
    """A combo box that ignores the mouse wheel unless it has focus (#197).

    The tabs that use it live in scroll areas with many dropdowns; by default
    a wheel scroll over an unfocused combo changes its selection instead of
    scrolling the page. StrongFocus stops the wheel from focusing the combo, and
    WheelOnlyWithFocus passes the scroll through to the page when the combo isn't
    focused.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class NarrowComboBox(DropDown):
    """A drop-down that can get as narrow as its longest choice. Qt's own stops
    a few pixels before that, which would have the overlay's Commodity tab put
    its three on two lines in languages where they fit on one."""

    # What the style keeps free on each side of the text, in the room it has for it.
    TEXT_MARGIN = 1

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        option.rect = QRect(QPoint(), super().minimumSizeHint())
        room = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option,
            QStyle.SubControl.SC_ComboBoxEditField, self).width() - 2 * self.TEXT_MARGIN
        longest = max((self.fontMetrics().horizontalAdvance(self.itemText(i))
                       for i in range(self.count())), default=0)
        return option.rect.size() + QSize(longest - room, 0)
