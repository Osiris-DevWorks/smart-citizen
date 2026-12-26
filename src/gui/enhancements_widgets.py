"""The Enhancements tab's own widgets (4.0.1): its icons, the sections that fold
away, what their settings are laid out with, the bar's meter and the line that
shows what the game will.

What that line says comes from ``src/utils/enhancement_preview.py``.
"""
from __future__ import annotations

import html
import math
from typing import Callable, Iterable

from PyQt6.QtCore import QCoreApplication, QEvent, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPalette, qGray
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX, QApplication, QButtonGroup, QCheckBox, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLayout, QProgressBar, QPushButton, QSizePolicy, QStyle, QStyleOptionButton,
    QStyleOptionFocusRect, QStyleOptionGroupBox, QStylePainter, QWidget,
)

from src.gui.sco_overlay import SECTION_ICONS
from src.gui.tab_pieces import (
    BUTTON_GAP, CARD_COLORS, ROW_HEIGHT, ROW_ICON, WAITING, WARNING_COLOR, FoldBox, RowLabel,
    edge_color, shade,
)
from src.gui.theme import (
    get_progress_chunk_color, get_progress_groove_color, get_title_color, progress_bar_style,
)
from src.utils.enhancement_preview import FAVORITES, MARKUP, plain

# The game's own colors, whatever the app's theme: the preview shows the game.
GAME_BACK, GAME_EDGE, GAME_TEXT = "#1a2129", "#2c3947", "#dde4ec"
GAME_DIM, GAME_BLUE = "#8c99a6", "#6aa8e0"
# The blue on the page itself, bright and dark as ``shade`` has them.
LINE_BLUE = (GAME_BLUE, "#1a66b0")

# Between a tick box, its icon and its name, and how far behind the box the icon
# or the name starts. What belongs to a tick box is as far in as that.
GAP = 9
INSET = ROW_ICON + GAP


def lay_out_now() -> None:
    """Have what was just opened or changed laid out before this returns, not
    when the event loop gets to it, so that it can be scrolled to. Each round
    reaches the parts one level further out: a text, the box it is in, the
    section, the area that scrolls it."""
    for _ in range(5):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest.value)


def renew_sizes(page: QWidget) -> None:
    """Have every part of *page* work out its size again, the innermost first.
    Qt does so only for what shows: folded away, a part had the size of the
    font it had before its style, and after a language switch of its old texts."""
    parts = [page, *page.findChildren(QWidget)]
    for widget in parts:
        widget.ensurePolished()
    for widget in reversed(parts):
        if widget.layout() is not None:
            widget.layout().invalidate()
            widget.layout().activate()


# -- the icons, on tab_pieces' 24 by 24 grid -------------------------------------

def _lines(path: QPainterPath, *segments) -> QPainterPath:
    for x1, y1, x2, y2 in segments:
        path.moveTo(x1, y1)
        path.lineTo(x2, y2)
    return path


def _outline(*points) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.closeSubpath()
    return path


def _chip() -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(6.5, 6.5, 11, 11), 1.5, 1.5)
    path.addRect(QRectF(10, 10, 4, 4))
    for at in (9.5, 14.5):
        _lines(path, (at, 3, at, 6.5), (at, 17.5, at, 21), (3, at, 6.5, at), (17.5, at, 21, at))
    return path


def _helmet() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(4.5, 18.5)
    path.lineTo(4.5, 12)
    path.arcTo(QRectF(4.5, 4.5, 15, 15), 180, -180)
    for point in ((19.5, 18.5), (15, 18.5), (13.5, 16), (10.5, 16), (9, 18.5)):
        path.lineTo(*point)
    path.closeSubpath()
    path.addRoundedRect(QRectF(7.5, 9.5, 9, 4), 1.5, 1.5)
    return path


def _clipboard() -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(5, 4.5, 14, 17), 1.5, 1.5)
    path.addRoundedRect(QRectF(9, 2.5, 6, 4), 1, 1)
    return _lines(path, (8, 11, 16, 11), (8, 14.5, 16, 14.5), (8, 18, 13, 18))


def _crate() -> QPainterPath:
    path = _outline((12, 3), (20.5, 7.5), (20.5, 16.5), (12, 21), (3.5, 16.5), (3.5, 7.5))
    return _lines(path, (3.5, 7.5, 12, 12), (20.5, 7.5, 12, 12), (12, 12, 12, 21))


def _book() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(12, 6)
    path.cubicTo(9.5, 4, 6, 4, 3.5, 5)
    path.lineTo(3.5, 18.5)
    path.cubicTo(6, 17.5, 9.5, 17.5, 12, 19.5)
    path.cubicTo(14.5, 17.5, 18, 17.5, 20.5, 18.5)
    path.lineTo(20.5, 5)
    path.cubicTo(18, 4, 14.5, 4, 12, 6)
    path.lineTo(12, 19.5)
    return path


def _medical_cross() -> QPainterPath:
    return _outline((9, 3.5), (15, 3.5), (15, 9), (20.5, 9), (20.5, 15), (15, 15), (15, 20.5),
                    (9, 20.5), (9, 15), (3.5, 15), (3.5, 9), (9, 9))


def _star() -> QPainterPath:
    points = []
    for i in range(10):
        angle, reach = math.pi * (i / 5 - .5), 4 if i % 2 else 9.5
        points.append((12 + reach * math.cos(angle), 12.8 + reach * math.sin(angle)))
    return _outline(*points)


def _stats_on_top() -> QPainterPath:
    path = _lines(QPainterPath(), (4, 5, 20, 5), (4, 9.5, 20, 9.5), (4, 14.5, 11, 14.5),
                  (4, 19, 11, 19))
    return _lines(path, (17, 20, 17, 13.5), (14, 16.2, 17, 13.2), (20, 16.2, 17, 13.2))


# One for each category (AppSettings.ENHANCEMENT_LABELS), for Show stats above
# description, and the favorites'.
STATS = "stats"
ICONS: "dict[str, Callable[[], QPainterPath]]" = {
    "ships": SECTION_ICONS["ship"], "ship_items": _chip, "gear": _helmet, "missions": _clipboard,
    "commodities": _crate, "journal": _book, "medical_consumables": _medical_cross,
    STATS: _stats_on_top, FAVORITES: _star,
}


# -- joined buttons ----------------------------------------------------------------

class JoinedButtons(QWidget):
    """A row of buttons joined together with one of them picked, where a
    drop-down would hide the choices. ``picked`` says what the user picked. With
    *marks* there is room on each for a :class:`Dot`, for a change that waits."""

    picked = pyqtSignal(object)
    # Around a button's text, its edges too, and what a dot takes on both sides.
    ROOM_BESIDE, FOR_DOT = 22, 22

    def __init__(self, choices: "Iterable[tuple[object, str]]", current=None, marks: bool = False,
                 parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._group = QButtonGroup(self)
        self._buttons: "dict[object, QPushButton]" = {}
        self._dots: "dict[object, Dot]" = {}
        self._setting = False
        for data, text in choices:
            button = QPushButton()
            button.setCheckable(True)
            # Not clicked: a screen reader turns one on without a click.
            button.toggled.connect(lambda on, d=data: self._on_toggled(d, on))
            self._group.addButton(button)
            self._buttons[data] = button
            row.addWidget(button)
            if marks:
                dot = self._dots[data] = Dot()
                dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                on_it = QHBoxLayout(button)
                on_it.setContentsMargins(0, 0, 6, 0)
                on_it.addStretch()
                on_it.addWidget(dot)
            self.set_text(data, text)
        # They stand together at the left, whatever room there is.
        row.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if self._buttons:
            self.set_current(current if current in self._buttons else next(iter(self._buttons)))
        self.refresh_styles()

    def current(self):
        """The picked one, None with no buttons."""
        return next((data for data, button in self._buttons.items() if button.isChecked()), None)

    def set_current(self, data) -> None:
        """Show *data* as the picked one, without ``picked``."""
        self._setting = True
        self._buttons[data].setChecked(True)
        self._setting = False

    def _on_toggled(self, data, on: bool) -> None:
        self._color_dots()
        if on and not self._setting:
            self.picked.emit(data)

    def choices(self) -> list:
        return list(self._buttons)

    def text(self, data) -> str:
        return self._buttons[data].text()

    def set_text(self, data, text: str) -> None:
        button = self._buttons[data]
        button.setText(text)
        # As wide as it is while picked, when it is bold, or the whole row
        # would move with each pick.
        bold = QFont(button.font())
        bold.setBold(True)
        button.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(text) + self.ROOM_BESIDE
                               + (self.FOR_DOT if self._dots else 0))

    def is_waiting(self, data) -> bool:
        return self._dots[data].isVisibleTo(self)

    def set_waiting(self, data, waiting: bool) -> None:
        self._dots[data].setVisible(waiting)

    def _color_dots(self) -> None:
        # In the color of the text on the one that is picked: the waiting one
        # could not be seen on the accent.
        for data, dot in self._dots.items():
            dot.set_color(QApplication.palette().window().color().name()
                          if self._buttons[data].isChecked() else waiting_color())

    def refresh_styles(self) -> None:
        """The theme's colors, again after a theme swap."""
        palette = QApplication.palette()
        accent, edge = get_title_color(), edge_color(palette)
        back = palette.window().color().name()
        last = len(self._buttons) - 1
        for i, button in enumerate(self._buttons.values()):
            ends = "" if i == 0 else " border-left: none;"
            for side, at in (("left", 0), ("right", last)):
                if i == at:
                    ends += (f" border-top-{side}-radius: 4px;"
                             f" border-bottom-{side}-radius: 4px;")
            button.setStyleSheet(
                f"QPushButton {{ border: 1px solid {edge}; padding: 4px 9px;"
                f" background: transparent;{ends} }}"
                f" QPushButton:hover:!checked {{ background: {edge}; }}"
                f" QPushButton:checked {{ background: {accent}; color: {back};"
                f" font-weight: bold; }}"
                f" QPushButton:checked:disabled {{ background: {edge}; }}"
                f" QPushButton:focus {{ text-decoration: underline; }}")
        self._color_dots()


# -- what is changed, and tick boxes with a long text -----------------------------------

def waiting_color() -> str:
    """Of the dot beside what has changed, and of the bar's while it waits."""
    return shade(CARD_COLORS[WAITING], QApplication.palette())


class Dot(QLabel):
    """A dot beside something with a change that waits for the next generation.
    It keeps its room while there is none, so that nothing moves."""

    SIZE = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        policy = self.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.setSizePolicy(policy)
        self.refresh_styles()
        self.hide()

    def refresh_styles(self) -> None:
        """The theme's color, again after a theme swap."""
        self.set_color(waiting_color())

    def set_color(self, color: str) -> None:
        self.setStyleSheet(f"border-radius: {self.SIZE // 2}px; background: {color};")


class WrappingCheckBox(QCheckBox):
    """A tick box, with its icon if it has one, whose text goes on to the next
    line where the width runs out. *inset* sets it in under the one it belongs
    to. One that *marks* shows a :class:`Dot` behind it while its change waits."""

    # How narrow it can get, how high a line of it is at least, and the room
    # behind the text for the dot.
    NARROWEST, LOWEST, FOR_DOT = 190, 24, 18
    # Room left of the box: Windows 11's style draws its edge and its shadow
    # a pixel or two past the box, which the widget's left edge cut off.
    BOX_LEFT = 2
    _FLAGS = int(Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextShowMnemonic
                 | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    def __init__(self, text: str = "", marks: bool = True, inset: int = 0, parent=None):
        super().__init__(text, parent)
        self._waiting, self._for_dot = False, self.FOR_DOT if marks else 2
        self._inset = inset
        # A tick box's own does not let it get narrower than its text, nor
        # higher than a line.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def is_waiting(self) -> bool:
        return self._waiting

    def set_waiting(self, waiting: bool) -> None:
        if waiting != self._waiting:
            self._waiting = waiting
            self.update()

    def _parts(self, width: int) -> "tuple[QRect, QRect]":
        """Where the box and the text go, *width* wide."""
        box = QSize(*(self.style().pixelMetric(metric, None, self) for metric in (
            QStyle.PixelMetric.PM_IndicatorWidth, QStyle.PixelMetric.PM_IndicatorHeight)))
        left = self._inset + (INSET if self.icon().isNull() else 2 * INSET)
        metrics = self.fontMetrics()
        line = max(box.height(), metrics.height(), self.LOWEST)
        text = metrics.boundingRect(
            QRect(left, 0, max(width - left - self._for_dot, 1), 10000), self._FLAGS, self.text())
        text.moveTop((line - metrics.height()) // 2)
        return QRect(self._inset + self.BOX_LEFT, (line - box.height()) // 2,
                     box.width(), box.height()), text

    def sizeHint(self):  # noqa: N802 (Qt's name)
        _box, text = self._parts(QWIDGETSIZE_MAX)
        # One more, as a text measured and drawn can differ by a part of a pixel.
        return QSize(text.right() + 2 + self._for_dot, self.LOWEST)

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        hint = self.sizeHint()
        return QSize(min(hint.width(), self.NARROWEST), hint.height())

    def hasHeightForWidth(self):  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width):  # noqa: N802 (Qt's name)
        return max(self.LOWEST, *(part.bottom() + 4 for part in self._parts(width)))

    def hitButton(self, pos):  # noqa: N802 (Qt's name)
        # The box, its icon and its words, not the empty room beside them.
        box, text = self._drawn()
        return box.united(text).adjusted(-4, -3, 4, 3).contains(pos)

    def _drawn(self) -> "tuple[QRect, QRect]":
        """Where the box and the text are: in the middle of the height there is."""
        down = max(self.height() - self.heightForWidth(self.width()), 0) // 2
        box, text = self._parts(self.width())
        return box.translated(0, down), text.translated(0, down)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.rect, text = self._drawn()
        painter.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorCheckBox, option)
        focused = self.hasFocus() and option.state & QStyle.StateFlag.State_KeyboardFocusChange
        if not focused:
            # The style's edge is a shade of the page behind it, so an empty box
            # could hardly be seen.
            painter.setPen(QColor(
                edge_color(QApplication.palette(), .6 if self.isEnabled() else .25)))
            painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
        if not self.icon().isNull():
            middle = option.rect.center().y() - ROW_ICON // 2 + 1
            self.icon().paint(
                painter, QRect(self._inset + INSET, middle, ROW_ICON, ROW_ICON))
        painter.drawItemText(text.adjusted(0, 0, 2, 0), self._FLAGS, self.palette(),
                             self.isEnabled(), self.text(), QPalette.ColorRole.WindowText)
        if focused:
            frame = QStyleOptionFocusRect()
            frame.initFrom(self)
            frame.rect = text.adjusted(-2, 0, 3, 0)
            painter.drawPrimitive(QStyle.PrimitiveElement.PE_FrameFocusRect, frame)
        if self._waiting:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(waiting_color()))
            middle = text.top() + self.fontMetrics().height() / 2 + .5
            painter.drawEllipse(QPointF(text.right() + 10, middle), Dot.SIZE / 2, Dot.SIZE / 2)
        painter.end()


# -- lines, boxes and sections ---------------------------------------------------------------

class Words(RowLabel):
    """A dimmed line about something, on as many lines as it takes where there
    is no room for one. *at_most* keeps a long one from asking for that room."""

    def __init__(self, at_most: int = QWIDGETSIZE_MAX, parent=None):
        super().__init__(parent)
        self._at_most = at_most
        self.setProperty("role", "secondary")
        self.setWordWrap(True)

    def changeEvent(self, event):  # noqa: N802 (Qt's name)
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.refresh_styles()

    def refresh_styles(self) -> None:
        """Dimmed while it is disabled, again after a theme swap: the app's
        color for such a line is the same either way."""
        color = QApplication.palette().color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText).name()
        self.setStyleSheet("" if self.isEnabled() else f"color: {color};")

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        # One more, as a text measured and drawn can differ by a part of a pixel.
        width = min(self.fontMetrics().horizontalAdvance(self.text()) + 1, self._at_most)
        return QSize(width, self.heightForWidth(width))


class Caution(Words):
    """A line that warns of what the settings beside it do, in the color of a
    warning."""

    def __init__(self, at_most: int = QWIDGETSIZE_MAX, parent=None):
        super().__init__(at_most, parent)
        self.refresh_styles()

    def warn(self, text: str) -> None:
        self.setText(f"⚠  {text}")

    def refresh_styles(self) -> None:
        super().refresh_styles()
        if self.isEnabled():
            self.setStyleSheet(f"color: {shade(WARNING_COLOR, QApplication.palette())};")


class WideButton(QPushButton):
    """A button *least* wide, or as wide as its text takes: a longer language
    would otherwise be cut off in a narrow window."""

    def __init__(self, least: int, parent=None):
        super().__init__(parent)
        self._least = least
        self.setStyleSheet(f"QPushButton {{ padding: 3px {BUTTON_GAP}px; }}")

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        hint = super().sizeHint()
        return QSize(max(hint.width(), self._least), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return self.sizeHint()


class Rows(QWidget):
    """Lines one under the other: a name in the first column, and in the second,
    which has the rest of the width, what belongs to it."""

    def __init__(self, pitch: int = ROW_HEIGHT, parent=None):
        super().__init__(parent)
        self._pitch, self._count = pitch, 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(GAP)
        self._grid.setVerticalSpacing(0)
        self._grid.setColumnStretch(1, 1)

    def set_name_width(self, least: int) -> None:
        self._grid.setColumnMinimumWidth(0, least)

    def add(self, name: QWidget, rest: "QWidget | None" = None, keep_small: bool = False) -> None:
        """The next line. Without a *rest* the name has all of it. *keep_small*
        leaves the rest as wide as it likes to be."""
        row = self._count
        self._count += 1
        self._grid.setRowMinimumHeight(row, self._pitch)
        # What height there is beyond the lines goes under the last one.
        self._grid.setRowStretch(row, 0)
        self._grid.setRowStretch(self._count, 1)
        self._grid.addWidget(name, row, 0, 1, 2 if rest is None else 1)
        if rest is not None and keep_small:
            line = QHBoxLayout()
            line.addWidget(rest, 0, Qt.AlignmentFlag.AlignVCenter)
            line.addStretch(1)
            self._grid.addLayout(line, row, 1)
        elif rest is not None:
            self._grid.addWidget(rest, row, 1)


class Beside(QLayout):
    """Two widgets beside each other while both have the width they like, or
    else the second under the first. Both get half of it as far as that suits
    them, or with a *share* the first gets that much of what is left over.
    *slack* is how much less than it likes each can do with, the first one
    first, before the second goes under it."""

    def __init__(self, first: QWidget, second: QWidget, gap: int = 18, line_gap: int = 12,
                 share: "float | None" = None, slack: "tuple[int, int]" = (0, 0)):
        super().__init__()
        self._items: list = []
        self._gap, self._line_gap, self._share, self._slack = gap, line_gap, share, slack
        self.setContentsMargins(0, 0, 0, 0)
        for widget in (first, second):
            self.addWidget(widget)

    def addItem(self, item):  # noqa: N802 (Qt's name)
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):  # noqa: N802 (Qt's name)
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):  # noqa: N802 (Qt's name)
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802 (Qt's name)
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self):  # noqa: N802 (Qt's name)
        return True

    def minimumSize(self):  # noqa: N802 (Qt's name)
        sizes = [item.minimumSize() for item in self._items]
        return QSize(max(size.width() for size in sizes), max(size.height() for size in sizes))

    def sizeHint(self):  # noqa: N802 (Qt's name)
        width = sum(self._liked()) + self._gap
        return QSize(width, self.heightForWidth(width))

    def _liked(self) -> list:
        return [max(item.sizeHint().width(), item.minimumSize().width()) for item in self._items]

    def widths(self, width: int) -> "tuple[int, int] | None":
        """What each gets of *width*, or None where the second goes under."""
        (first, second), room = self._liked(), width - self._gap
        left_over = room - first - second
        if left_over < 0:
            got = max(first - self._slack[0], room - second)
            least = [item.minimumSize().width() for item in self._items]
            if room - got < max(second - self._slack[1], least[1]) or got < least[0]:
                return None
        elif self._share is None:
            got = min(max(room // 2, first), room - second)
        else:
            got = first + round(left_over * self._share)
        return got, room - got

    def heightForWidth(self, width):  # noqa: N802 (Qt's name)
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect):  # noqa: N802 (Qt's name)
        super().setGeometry(rect)
        self._place(rect, move=True)

    def _place(self, rect: QRect, move: bool) -> int:
        """Lay both out from *rect*'s top, as wide as it is, and return the
        height that takes. Beside each other they are equally high."""
        beside = self.widths(rect.width())
        widths = beside or (rect.width(), rect.width())
        heights = [item.heightForWidth(width) if item.hasHeightForWidth()
                   else item.sizeHint().height() for item, width in zip(self._items, widths)]
        high, x, y = max(heights), rect.x(), rect.y()
        for item, width, height in zip(self._items, widths, heights):
            if move:
                item.setGeometry(
                    QRect(x, y, width, max(high, rect.height()) if beside else height))
            if beside:
                x += width + self._gap
            else:
                y += height + self._line_gap
        return high if beside else y - self._line_gap - rect.y()


class TitledBox(QGroupBox):
    """A titled box with a :class:`Dot` behind its title while a change in it
    waits."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dot = Dot(self)

    def is_waiting(self) -> bool:
        return self._dot.isVisibleTo(self)

    def set_waiting(self, waiting: bool) -> None:
        self._place_dot()
        self._dot.setVisible(waiting)

    def setTitle(self, title: str) -> None:  # noqa: N802 (Qt's name)
        super().setTitle(title)
        self._place_dot()

    def _place_dot(self) -> None:
        option = QStyleOptionGroupBox()
        self.initStyleOption(option)
        label = self.style().subControlRect(
            QStyle.ComplexControl.CC_GroupBox, option, QStyle.SubControl.SC_GroupBoxLabel, self)
        self._dot.move(label.right() + 6, label.center().y() - Dot.SIZE // 2 + 1)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._place_dot()


class Section(FoldBox):
    """A section that folds away, with a :class:`Dot` on its line while a change
    in it waits. Closed, its line shows what is set in the game's markup, cut
    short where there is no room for all of it. ``opened`` is sent each time it
    opens."""

    opened = pyqtSignal()

    def __init__(self, parent=None):
        self._markup = ""
        super().__init__(parent)
        # The dot with some room behind it, which what the line says moves
        # along for: it has no use for an empty place.
        self._mark = QWidget()
        place = QHBoxLayout(self._mark)
        place.setContentsMargins(0, 0, 6, 0)
        dot = Dot()
        place.addWidget(dot)
        dot.show()
        self._mark.hide()
        self.layout().itemAt(0).layout().insertWidget(1, self._mark)
        self._says.setTextFormat(Qt.TextFormat.RichText)
        # Or a click on it is the text's, and does not open the section.
        self._says.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._says.installEventFilter(self)

    def is_waiting(self) -> bool:
        return self._mark.isVisibleTo(self)

    def set_waiting(self, waiting: bool) -> None:
        self._mark.setVisible(waiting)

    def summary(self) -> str:
        return self._markup

    def set_summary(self, text: str) -> None:
        self._markup = text
        self._fit()

    def _fit(self) -> None:
        palette, shown = QApplication.palette(), self._markup
        if self._says.isVisible():                # or it has no width of its own yet
            shown = shortened(shown, self._says.fontMetrics(), self._says.width())
        self._says.setText(as_html(shown, edge_color(palette, .62), shade(LINE_BLUE, palette)))
        self._says.setToolTip("" if shown == self._markup else plain(self._markup))

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._fit()
        return super().eventFilter(watched, event)

    def refresh_styles(self) -> None:
        """The theme's colors, again after a theme swap."""
        super().refresh_styles()
        self._fit()

    def _on_toggled(self, on: bool) -> None:
        if on:
            renew_sizes(self._inside)
        super()._on_toggled(on)
        if on:
            self.opened.emit()


# -- one line ------------------------------------------------------------------------------

class ShortenedLabel(QLabel):
    """One line that ends in … where it has no room for all of it, and then
    has the whole of it as its tooltip."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._whole = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def text(self) -> str:
        return self._whole

    def setText(self, text: str) -> None:  # noqa: N802 (Qt's name)
        self._whole = text
        self._fit()

    def _fit(self) -> None:
        shown = self.fontMetrics().elidedText(
            self._whole, Qt.TextElideMode.ElideRight, self.width())
        super().setText(shown)
        self.setToolTip("" if shown == self._whole else self._whole)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        # Its style sheet, so its font, counts from now on.
        super().showEvent(event)
        self._fit()


# -- the bar's meter ---------------------------------------------------------------------

# The gray that black and white can be read on equally well.
MID_GRAY = 117


class Meter(QProgressBar):
    """How far a job has come, moving while there is nothing counted yet, as
    the progress pop-up's bar does (#507)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(18)
        self.setTextVisible(False)                  # paintEvent writes it
        self.show_progress(0, 0)

    def show_progress(self, done: int, total: int) -> None:
        self._counted = total > 0 and done > 0
        self.setRange(0, total if self._counted else 0)
        self.setStyleSheet(progress_bar_style() if self._counted else "")
        if self._counted:
            self.setValue(min(done, total))

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        """The percentage in black or white, whichever can be read, on the
        filled part and on the rest: one color for both was lost on one."""
        super().paintEvent(event)
        if not self._counted:
            return
        painter = QPainter(self)
        filled = self.width() * self.value() // self.maximum()
        for left, width, back in ((0, filled, get_progress_chunk_color()),
                                  (filled, self.width() - filled, get_progress_groove_color())):
            painter.setClipRect(QRect(left, 0, width, self.height()))
            painter.setPen(QColor("black" if qGray(QColor(back).rgb()) > MID_GRAY else "white"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        painter.end()


# -- what the game shows --------------------------------------------------------------------

def as_html(markup: str, dim: str = GAME_DIM, blue: str = GAME_BLUE) -> str:
    """The game's markup as Qt draws it. Anything else in pointed brackets is
    text: a tag can be set to stand in them."""
    tags = {"<EM3>": "<u>", "</EM3>": "</u>", "</EM4>": "</span>", "</DIM>": "</span>",
            "<EM4>": f"<span style='color: {blue}'>", "<DIM>": f"<span style='color: {dim}'>"}
    return "".join(tags.get(part) or html.escape(part).replace("  ", "&nbsp; ")
                   for part in MARKUP.split(markup))


def shortened(markup: str, metrics: QFontMetrics, width: int) -> str:
    """As much of *markup* as *width* has room for, ending in … where that is
    not all of it."""
    if metrics.horizontalAdvance(plain(markup)) <= width:
        return markup
    room, kept, open_tags = width - metrics.horizontalAdvance("…"), [], []
    for part in MARKUP.split(markup):
        if MARKUP.fullmatch(part):
            opened = part.replace("/", "")
            if part == opened:
                open_tags.append(part)
            elif opened in open_tags:           # a tag's own text can close what is not open
                open_tags.remove(opened)
            kept.append(part)
            continue
        fits = len(part)
        while fits and metrics.horizontalAdvance(part[:fits]) > room:
            fits -= 1
        room -= metrics.horizontalAdvance(part[:fits])
        kept.append(part[:fits])
        if fits < len(part):
            break
    ends = (tag.replace("<", "</", 1) for tag in reversed(open_tags))
    return "".join((*kept[:-1], kept[-1].rstrip(), "…", *ends))


class GameLine(QLabel):
    """A name as the game shows it, light on dark whatever the app's theme."""

    # Its padding and its edges, and what a text measured and drawn can differ by.
    ROOM_AROUND = 24
    # What is in no tag of the markup, in <DIM> and in <EM4>.
    COLORS = GAME_TEXT, GAME_DIM, GAME_BLUE

    def __init__(self, parent=None):
        super().__init__(parent)
        self._markup = ""
        # A little bigger than the rest, whatever size is set on the Config tab.
        font = self.font()
        font.setPointSizeF(font.pointSizeF() + .75)
        self.setFont(font)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        self.setIndent(0)                     # or one of its own, as it has an edge
        # By its name, or its tooltip would look like the game too.
        self.setObjectName("gameLine")
        self.setStyleSheet(
            f"QLabel#gameLine {{ color: {self.COLORS[0]}; background: {GAME_BACK};"
            f" border: 1px solid {GAME_EDGE}; border-radius: 4px; padding: 3px 10px; }}")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

    def markup(self) -> str:
        return self._markup

    def show_line(self, markup: str) -> None:
        self._markup = markup
        self.setText(as_html(markup, *self.COLORS[1:]))
        self.setAccessibleName(plain(markup))

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        width = self.fontMetrics().horizontalAdvance(plain(self._markup)) + self.ROOM_AROUND
        return QSize(width, self.heightForWidth(width))


class CrateLine(GameLine):
    """A crate's label in the colors of the tractor beam, on one line whatever
    the room, as it is in the game (#661)."""

    # The quality, the metal and its tag, from a screenshot. The tag's red is a
    # little brighter than there, or it would be hard to read here.
    COLORS = "#38d4fc", "#ccf7f5", "#e0282d"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWordWrap(False)
        font = self.font()
        font.setBold(True)
        self.setFont(font)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QLabel.sizeHint(self)
