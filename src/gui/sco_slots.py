"""What an item on the Craft tab is made of (5.0.0): its slots, each with the
quality bar of its material and what that quality does to the item.

* ``StepSlider``: the bar, with a mark under it at each quality the material
  comes at.
* ``StatLines``: stats one under another, the name at the left and the change at
  the right, green where it makes the item better and red where it makes it
  worse.
* ``SlotsPane``: the slots one under another, or beside each other where there is
  room, with their bars in line.

``src/gui/sco_order.py`` makes them and says what they show, and the tablet view
reads them as a whole (``sco_tablet.py``), since its page lays them out by itself.
"""

from __future__ import annotations

import logging
from typing import Iterable, Iterator, NamedTuple, Optional

from PyQt6.QtCore import QEvent, QLineF, QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import (
    QLabel, QLayout, QPushButton, QSlider, QStyle, QStyleOptionButton, QStyleOptionSlider,
    QStylePainter, QWidget,
)

from src.gui.sco_cards import tint
from src.gui.sco_scale import RULE_ALPHA, colors_of, is_light_theme, scale_of
from src.utils.sco_scale import scaled_px

logger = logging.getLogger(__name__)

# How tall a quality slider's marks are, and how wide the one it is on.
TICK_HEIGHT, MARK_LIT_WIDTH = 4, 3
# A change that makes the item better, and one that makes it worse. The second of
# each is for a light theme, where the bright ones can hardly be read.
BETTER = "#5CFF8A", "#004d1a"
WORSE = "#FF7A7A", "#8f0f0a"
# The gap between a stat's name and its change.
STAT_GAP = 8
# A slot's least and most width where several stand side by side, the gap between
# two, what is over and under each, and the gap between its name and its quality.
SLOT_LEAST, SLOT_MOST, SLOT_GAP, SLOT_EDGE, NAME_GAP = 250, 360, 24, 4, 8
# The least a slot's name gets beside its quality.
NAME_LEAST = 60
# How far the signs of the buttons go from their middle.
SIGN_REACH = 4


def change_color(colors, sign: int) -> str:
    """What a change is drawn in: *sign* is 1 for better, -1 for worse, 0 for none."""
    if not sign:
        return colors.secondary
    return (BETTER if sign > 0 else WORSE)[is_light_theme(colors)]


class StepSlider(QSlider):
    """A material's quality. It has a mark under the groove at each quality the
    material comes at, the one the slot has (``set_mark``) lit. Where it is pressed
    the knob goes, and from there it stays under the mouse until it is let go."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self._steps: tuple[int, ...] = ()
        self._mark = -1
        self._tick = TICK_HEIGHT
        self._grab = 0

    def set_steps(self, steps: Iterable[int]) -> None:
        self._steps = tuple(steps)
        self.setMinimumHeight(self.sizeHint().height() + (self._tick if self._steps else 0))
        self.update()

    def steps(self) -> tuple[int, ...]:
        return self._steps

    def set_mark(self, quality: int) -> None:
        if quality != self._mark:
            self._mark = quality
            self.update()

    def set_scale(self, scale: float) -> None:
        """Marks as tall as the page they are on is drawn (``sco_scale``)."""
        self._tick = scaled_px(TICK_HEIGHT, scale)
        self.set_steps(self._steps)

    # -- the knob ---------------------------------------------------------

    def _parts(self) -> tuple[QRect, QRect]:
        """Where the groove and the knob are."""
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        return tuple(self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, part, self
        ) for part in (QStyle.SubControl.SC_SliderGroove, QStyle.SubControl.SC_SliderHandle))

    def _quality_at(self, x: int) -> int:
        groove, knob = self._parts()
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), x - groove.x() - knob.width() // 2,
            max(1, groove.width() - knob.width()))

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        x, knob = event.position().toPoint().x(), self._parts()[1]
        middle = knob.x() + knob.width() // 2
        on_it = knob.x() - 1 <= x <= knob.right() + 1
        self._grab = x - middle if on_it else 0
        self.setSliderDown(True)
        if not on_it:
            self.setSliderPosition(self._quality_at(x))

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        if self.isSliderDown():
            self.setSliderPosition(self._quality_at(event.position().toPoint().x() - self._grab))

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.setSliderDown(False)

    def wheelEvent(self, event):  # noqa: N802 (Qt's name)
        """The wheel scrolls the page: on its way over a slider it would change a
        quality with nobody noticing."""
        event.ignore()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        """The drawer can close under a slider that is held (its hotkey). That lets
        go of it: the mouse button's own release never gets here."""
        super().hideEvent(event)
        if self.isSliderDown():
            self.setSliderDown(False)

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        if not self._steps:
            return
        try:
            groove, knob = self._parts()
            span = max(1, groove.width() - knob.width())
            colors, lit = colors_of(self), scaled_px(MARK_LIT_WIDTH, scale_of(self))
            painter, bottom = QPainter(self), self.height()
            for quality in self._steps:
                if not self.minimum() <= quality <= self.maximum():
                    continue
                x = groove.x() + knob.width() // 2 + QStyle.sliderPositionFromValue(
                    self.minimum(), self.maximum(), quality, span)
                if quality == self._mark:
                    painter.fillRect(x - lit // 2, bottom - self._tick - 1, lit, self._tick + 1,
                                     QColor(colors.accent))
                else:
                    painter.fillRect(x, bottom - self._tick, 1, self._tick, QColor(colors.text))
            painter.end()
        except Exception as exc:  # a Qt override: an exception here ends the app
            logger.warning(f"Could not draw the quality marks: {exc}")


class QualityLabel(QLabel):
    """The quality a slider is at. It has the room of the longest text it can
    show, or what is beside it would move while the slider is dragged."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # What each quality with a text of its own is called.
        self.texts: dict[int, str] = {}
        # The room of the longest, and the font it was measured in: Qt asks often.
        self._room, self._measured_in = 0, None
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def set_texts(self, texts: dict[int, str]) -> None:
        self.texts, self._measured_in = dict(texts), None
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        hint = super().sizeHint()
        if self._measured_in != self.font():
            metrics = self.fontMetrics()
            self._room = max((metrics.horizontalAdvance(text) for text in self.texts.values()),
                             default=0)
            self._measured_in = self.font()
        return QSize(max(hint.width(), self._room), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return self.sizeHint()


class Stat(NamedTuple):
    """A line of ``StatLines``: what changes, by how much, and whether that is
    better (1), worse (-1) or no change (0)."""

    name: str
    change: str
    sign: int


class StatLines(QWidget):
    """Stats one under another. It draws them itself, so that a slider dragged over
    them has nothing to lay out again, and the changes have the room of the longest
    there can be (*room*), so that no name goes on a second line in the middle of a
    drag. *strong* has the changes in bold."""

    _NAME = int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap)

    def __init__(self, parent=None, strong: bool = False):
        super().__init__(parent)
        self._strong = strong
        self._room: tuple[str, ...] = ()
        self.stats: list[Stat] = []

    def show_stats(self, stats: Iterable[Stat], room: Iterable[str] = ()) -> None:
        stats, room = list(stats), tuple(room)
        if (stats, room) == (self.stats, self._room):
            return
        before = self._shape()
        self.stats, self._room = stats, room
        # What a screen reader says: there is no label here for it to read.
        self.setAccessibleName(", ".join(f"{stat.name} {stat.change}" for stat in stats))
        if self._shape() != before:
            self.updateGeometry()
        self.update()

    def _shape(self) -> tuple:
        """What its height goes by: the names, and what the changes need beside them."""
        longest = max(map(len, self._room), default=0)
        return ([stat.name for stat in self.stats], self._room,
                [stat.change for stat in self.stats if len(stat.change) > longest])

    def _change_font(self) -> QFont:
        font = QFont(self.font())
        font.setBold(self._strong or font.bold())
        return font

    def _lines(self, width: int) -> Iterator[tuple[Stat, QRect]]:
        """Each stat with where its name goes, *width* wide with the change."""
        self.ensurePolished()
        metrics, strong = self.fontMetrics(), QFontMetrics(self._change_font())
        texts = [*self._room, *(stat.change for stat in self.stats)]
        side = max((strong.horizontalAdvance(text) for text in texts), default=0)
        room = max(1, width - side - scaled_px(STAT_GAP, scale_of(self)))
        y = 0
        for stat in self.stats:
            name = metrics.boundingRect(QRect(0, y, room, 1 << 20), self._NAME, stat.name)
            line = QRect(0, y, room, max(name.height(), metrics.height()))
            yield stat, line
            y = line.bottom() + 1

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt's name)
        return sum(line.height() for _stat, line in self._lines(width))

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        width = scaled_px(SLOT_LEAST, scale_of(self))
        return QSize(width, self.heightForWidth(width))

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter, colors = QPainter(self), colors_of(self)
        for stat, line in self._lines(self.width()):
            on = self.isEnabled()
            painter.setFont(self.font())
            painter.setPen(QColor(colors.text if on else colors.secondary))
            painter.drawText(line, self._NAME, stat.name)
            painter.setFont(self._change_font())
            painter.setPen(QColor(change_color(colors, stat.sign if on else 0)))
            painter.drawText(QRect(0, line.y(), self.width(), line.height()),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop),
                             stat.change)
        painter.end()


class Slot(NamedTuple):
    """A slot's widgets: its name with the quality at the end of the line, and a
    pick's *tick* after that, then the bar, the stats, and a *note* under them."""

    name: QWidget
    quality: QualityLabel
    bar: StepSlider
    stats: StatLines
    tick: Optional[QWidget] = None
    note: Optional[QWidget] = None


class Total(NamedTuple):
    """What slots add up to, a heading over its stats, in a slot's place."""

    heading: QWidget
    stats: StatLines


def _seen(widget: Optional[QWidget]) -> bool:
    return widget is not None and not widget.isHidden()


def _height(widget: QWidget, width: int) -> int:
    hint = (widget.heightForWidth(width) if widget.hasHeightForWidth()
            else widget.sizeHint().height())
    return max(hint, widget.minimumHeight())


class SlotsLayout(QLayout):
    """An item's slots, one under another, or as many beside each other as there is
    room for. The bars of a row are in line, also where a name takes two lines. A
    line (``add_line``) goes across all of them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list = []
        self.parts: list = []               # a Slot, a Total or a line's widget
        # Where the thin lines go between two rows: from where, how far down, how wide.
        self.rules: list[tuple[int, int, int]] = []
        # How high it is at each width asked for, until something in it changes: Qt asks
        # every card on the page each time one of them does.
        self._heights: dict[int, int] = {}

    def add_slot(self, slot: Slot) -> None:
        self._add(slot, *(widget for widget in slot if widget is not None))

    def add_total(self, total: Total) -> None:
        self._add(total, *total)

    def add_line(self, widget: QWidget) -> None:
        self._add(widget, widget)

    def _add(self, part, *widgets: QWidget) -> None:
        self.parts.append(part)
        for widget in widgets:
            self.addWidget(widget)

    # -- what QLayout asks for --------------------------------------------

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

    def heightForWidth(self, width):  # noqa: N802 (Qt's name)
        if width not in self._heights:
            self._heights[width] = self._place(QRect(0, 0, width, 0), move=False)
        return self._heights[width]

    def invalidate(self):
        self._heights.clear()
        super().invalidate()

    def setGeometry(self, rect):  # noqa: N802 (Qt's name)
        super().setGeometry(rect)
        self._place(rect, move=True)

    def minimumSize(self):  # noqa: N802 (Qt's name)
        """As wide as the longest quality beside the least of a name. How high it is
        goes by the width it gets."""
        margins, scale = self.contentsMargins(), self._scale()
        ends = [self._end(part, scale) for part in self.parts if isinstance(part, Slot)]
        return QSize(margins.left() + margins.right() + scaled_px(NAME_LEAST, scale)
                     + max(ends, default=0), 1)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        margins = self.contentsMargins()
        width = max(self.minimumSize().width(), scaled_px(SLOT_LEAST, self._scale())
                    + margins.left() + margins.right())
        return QSize(width, self.heightForWidth(width))

    # -- the rows ----------------------------------------------------------

    def _scale(self) -> float:
        return scale_of(self.parentWidget())

    def _shown(self) -> list:
        return [part for part in self.parts
                if _seen(part[0] if isinstance(part, (Slot, Total)) else part)]

    @staticmethod
    def _end(slot: Slot, scale: float) -> int:
        """How wide what is after a slot's name is, with the gaps before it."""
        gap = scaled_px(NAME_GAP, scale)
        return sum(widget.sizeHint().width() + gap
                   for widget in (slot.quality, slot.tick) if _seen(widget))

    def _rows(self, room: int, scale: float) -> Iterator[tuple[list, int]]:
        """What is in each row, *room* wide, and how wide each of it is."""
        least, most, gap = (scaled_px(size, scale) for size in (SLOT_LEAST, SLOT_MOST, SLOT_GAP))
        fit = max(1, (room + gap) // (least + gap))
        beside: list = []
        for part in (*self._shown(), None):
            if isinstance(part, (Slot, Total)):
                beside.append(part)
                continue
            if beside:
                across = min(fit, len(beside))
                wide = room if fit == 1 else min(most, (room - gap * (across - 1)) // across)
                for start in range(0, len(beside), across):
                    yield beside[start:start + across], wide
                beside = []
            if part is not None:
                yield [part], room

    def _place(self, rect: QRect, move: bool) -> int:
        """Lay it all out from *rect*'s top left, as wide as it is, and return the
        height that takes."""
        margins, scale = self.contentsMargins(), self._scale()
        inside = rect.marginsRemoved(margins)
        edge, gap = scaled_px(SLOT_EDGE, scale), scaled_px(SLOT_GAP, scale)
        y, rules, after_slots = inside.y(), [], False
        for row, wide in self._rows(inside.width(), scale):
            slots = isinstance(row[0], (Slot, Total))
            if slots and after_slots:
                rules.extend((inside.x() + n * (wide + gap), y, wide) for n in range(len(row)))
            after_slots = slots
            top = max((self._top_height(part, wide, scale) for part in row
                       if isinstance(part, Slot)), default=0)
            y += edge
            y += max(self._place_part(part, QRect(inside.x() + n * (wide + gap), y, wide, 0),
                                      top, scale, move) for n, part in enumerate(row))
            y += edge
        if move:
            self.rules = rules
        return y - rect.y() + margins.bottom()

    def _top_height(self, slot: Slot, width: int, scale: float) -> int:
        """The line with a slot's name, as high as the most of what is on it."""
        name = _height(slot.name, max(1, width - self._end(slot, scale)))
        return max([name] + [widget.sizeHint().height()
                             for widget in (slot.quality, slot.tick) if _seen(widget)])

    def _place_part(self, part, at: QRect, top: int, scale: float, move: bool) -> int:
        """Lay out one part in the width of *at*, and return its height. *top* is how
        high the row's names are: each ends there, right over its bar."""
        y, under = at.y(), [part]
        if isinstance(part, Total):
            under = list(part)
        elif isinstance(part, Slot):
            right, gap = at.right() + 1, scaled_px(NAME_GAP, scale)
            for widget in (part.tick, part.quality):
                if _seen(widget):
                    size = widget.sizeHint()
                    if move:
                        widget.setGeometry(right - size.width(), y + top - size.height(),
                                           size.width(), size.height())
                    right -= size.width() + gap
            if move:
                width = max(1, right - at.x())
                height = _height(part.name, width)
                part.name.setGeometry(at.x(), y + top - height, width, height)
            y += top
            under = [part.bar, part.stats, part.note]
        for widget in under:
            if _seen(widget):
                height = _height(widget, at.width())
                if move:
                    widget.setGeometry(at.x(), y, at.width(), height)
                y += height
        return y - at.y()


class SlotsPane(QWidget):
    """An item's slots (``slots`` takes them), with a thin line between two rows."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.slots = SlotsLayout(self)
        self._drawn: list = []

    def set_scale(self, _scale: float) -> None:
        """The page is drawn at another size (``sco_scale``)."""
        self.slots.invalidate()

    def event(self, event) -> bool:
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and self.slots.rules != self._drawn:
            self.update()
        return done

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        self._drawn = self.slots.rules
        painter, color = QPainter(self), tint(colors_of(self).secondary, RULE_ALPHA)
        for x, y, width in self._drawn:
            painter.fillRect(x, y, width, max(1, round(scale_of(self))), color)
        painter.end()


class CountLabel(QLabel):
    """How many, between two ``SignButton``s: in the middle beside their signs, by what
    is drawn of it and not by its line."""

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter, drawn = QPainter(self), QFontMetricsF(self.font()).tightBoundingRect(self.text())
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(QRectF(self.rect()).center() - drawn.center(), self.text())
        painter.end()


class SignButton(QPushButton):
    """A button with a sign: "−", "+" or "✕". It is drawn round the middle of the
    button, where a text stands on its line, 1 to 2 px too low."""

    _STROKES = {
        "−": [(-1, 0, 1, 0)],
        "+": [(-1, 0, 1, 0), (0, -1, 0, 1)],
        "✕": [(-.9, -.9, .9, .9), (.9, -.9, -.9, .9)],
    }

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter, scale = QStylePainter(self), scale_of(self)
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().color(self.foregroundRole()), 1.2 * scale,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.translate(QRectF(self.rect()).center())
        reach = SIGN_REACH * scale
        painter.drawLines([QLineF(QPointF(x1, y1) * reach, QPointF(x2, y2) * reach)
                           for x1, y1, x2, y2 in self._STROKES[self.text()]])
        painter.end()
