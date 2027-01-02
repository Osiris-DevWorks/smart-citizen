"""The look every tab of the overlay's drawer shares: cards.

A tab is made of cards: a faint box round each group of what belongs together, its
heading in the theme's accent and thin lines between its rows. A tick box is at the
end of its line, buttons of which one is picked are joined, and the tab's main button
and its gear are at the bottom.

* ``CardBox`` is a group's card. It is a layout and no widget: what is in it stays the
  page's own, which is what the landscape plans (``sco_landscape.py``) and the tablet
  view (``sco_tablet.py``) go by. The page under it draws it (``CardPage``).
* A list or a tree is a card by itself (``cards_style``), or bare inside another one.
* ``EndTick`` is a tick box, ``EndTickDelegate`` does the same for a list's rows.
* A search's row that says more than one thing has a place for each (``set_parts``).

The colors are the theme's, which a drawer or a tab's window sets for all that is in
it (``sco_scale.set_colors_in``), as it does with how large that is drawn.
"""

from __future__ import annotations

import math
from typing import Iterator, NamedTuple, Optional, Union

from PyQt6.QtCore import QEvent, QModelIndex, QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPalette, QPen,
)
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLayout, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTreeWidgetItem, QWidget,
)

from src.gui.combo_box import DropDown, NarrowComboBox
from src.gui.sco_icons import icon_path
from src.gui.sco_scale import (
    RULE_ALPHA, DrawerTree, StripBox, colors_of, draw_arrow, keep_sizes, scale_of,
)
from src.utils.sco_scale import scaled_px

# How solid a card is, of the theme's secondary color.
CARD_ALPHA = 28
# And a main one, of the accent, from its top left to its bottom right.
MAIN_ALPHAS = 60, 12
CARD_RADIUS, CARD_GAP = 5, 8
# Beside what is in a card, and over and under it. In landscape, which has little
# height, all of them are less.
CARD_SIDE, CARD_EDGE = 10, 4
LOW_CARD_EDGES = 8, 3, 8, 3
# A row of a list, and one in landscape. A line of a card with a control in it.
ROW, LOW_ROW, LINE = 17, 16, 24
# A tick box, what is between it and its name, and the room it has in a list.
TICK, TICK_GAP, TICK_ROOM = 12, 10, 30
ICON, ICON_STEP = 14, 21
# The room of the arrow before a heading that opens and closes its card, and where it
# points in it.
HEAD_ARROW, HEAD_ARROW_AT = 13, 4
# Room a wrapping row keeps for the item view's own text margins and icon gap.
WRAP_TEXT_MARGIN = 8
# A row in parts (``RowParts``): what is before and after them, over and under them (less
# in landscape), and between two. How wide each one is where all go on one line, and how
# far a category goes from its name. How tall the small ones are against the others.
PARTS_LEFT, PARTS_RIGHT, PARTS_EDGE, LOW_PARTS_EDGE, PARTS_GAP = 3, 6, 2, 1, 10
NAME_WIDE, UNDER_WIDE, FIGURE_WIDE, BESIDE_WIDE = 205, 130, 90, 58
CATEGORY_MOST = 360
SMALL_PART = 11 / 12
# What a heading of a search has over what its text takes.
STANDING_MORE = 3
# Where a row's text goes on in another line: a line feed starts a new paragraph.
LINE_BREAK = "\u2028"
# The tab's main button, and its gear, as wide as it is high there, as ever and in
# landscape. The gear's picture in it.
MAIN_HEIGHT = 30
GEAR, LOW_GEAR, GEAR_ICON = MAIN_HEIGHT, 24, 15

# The style sheet's names: the main button, the gear, a card's heading, and a list
# that lies in a card.
MAIN_NAME, GEAR_NAME, HEAD_NAME, BARE = "scoMain", "scoGear", "scoCardHeading", "bare"
# On a widget that a tablet does not get (``sco_tablet.py``), and on a part of a tab
# that has a place of its own there: with what looks through its list (AT_BAR), beside
# what the tab is for (AT_SIDE) or with that (AT_MAIN), at its end (AT_FOOT), a card on one
# line (AT_SLIM) and one as wide as the page (AT_WIDE).
PC_ONLY, TABLET_PLACE = "scoPcOnly", "scoTabletPlace"
AT_BAR, AT_SIDE, AT_MAIN = "bar", "side", "main"
AT_FOOT, AT_SLIM, AT_WIDE = "foot", "slim", "wide"
# On a line of a card that goes with the one above it: no thin line parts them.
GOES_ON = "scoGoesOn"

_TIGHT, _RULED = "scoTight", "scoRuled"


def tint(color: str, alpha: int) -> QColor:
    tinted = QColor(color)
    tinted.setAlpha(alpha)
    return tinted


def faded(colors, alpha: int) -> int:
    """*alpha* of what a card is filled with, as much of it as Transparency leaves
    (``OverlayColors.cards``)."""
    return round(alpha * getattr(colors, "cards", 1.0))


def rgba(color: str, alpha: int) -> str:
    """*color* at *alpha* (0-255), for a style sheet."""
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def cards_style(colors) -> str:
    """What the cards add to the drawer's style sheet (``drawer_panel_style``)."""
    heading = getattr(colors, "heading_css", lambda: "font-weight: bold;")()
    main = f"""color: {colors.accent}; background: {rgba(colors.accent, 38)};
            border: 1px solid {colors.accent}; border-radius: 4px;"""
    return f"""
        QListWidget, QTreeWidget {{
            background: {rgba(colors.secondary, faded(colors, CARD_ALPHA))};
            border: none; border-radius: {CARD_RADIUS}px; padding: 4px 6px;
        }}
        QListWidget[{BARE}="true"], QTreeWidget[{BARE}="true"] {{
            background: transparent; border-radius: 0px; padding: 0px;
        }}
        QFrame#scoOrderCard {{
            background: {rgba(colors.secondary, faded(colors, CARD_ALPHA))};
            border: none; border-radius: {CARD_RADIUS}px;
        }}
        QLabel#{HEAD_NAME} {{ color: {colors.accent}; {heading} }}
        QAbstractButton#{HEAD_NAME} {{ {heading} }}
        QHeaderView {{ background: transparent; border: none; }}
        QHeaderView::section {{
            color: {colors.secondary}; background: transparent; border: none;
            border-bottom: 1px solid {rgba(colors.secondary, RULE_ALPHA)}; padding: 1px 4px 3px 4px;
        }}
        QComboBox {{
            color: {colors.text}; background: {rgba(colors.background, 120)};
            border: 1px solid {colors.secondary}; border-radius: 4px; padding: 1px 4px 1px 5px;
        }}
        QComboBox:disabled {{
            color: {rgba(colors.secondary, 150)}; border-color: {rgba(colors.secondary, 110)};
        }}
        QComboBox QAbstractItemView {{
            color: {colors.text}; background: {colors.background}; outline: none;
            border: 1px solid {colors.secondary};
            selection-color: {colors.background}; selection-background-color: {colors.accent};
        }}
        QComboBox::drop-down {{ border: none; width: 13px; }}
        QComboBox::down-arrow {{ image: none; border: none; width: 0px; height: 0px; }}
        QSlider::groove:horizontal {{
            height: 6px; border-radius: 3px; background: {rgba(colors.secondary, 60)};
        }}
        QSlider::sub-page:horizontal {{ background: {colors.accent}; border-radius: 3px; }}
        QSlider::handle:horizontal {{
            width: 11px; margin: -3px 0px; border-radius: 5px; background: {colors.accent};
        }}
        QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {{
            background: {colors.secondary};
        }}
        QPushButton#{MAIN_NAME}, QPushButton#{GEAR_NAME} {{ {main} font-weight: bold; }}
        QPushButton#{MAIN_NAME} {{ padding: 5px 8px; }}
        QPushButton#{MAIN_NAME}[low="true"] {{ padding: 2px 8px; }}
        QPushButton#{GEAR_NAME} {{ padding: 0px; }}
        QPushButton#{MAIN_NAME}:hover, QPushButton#{GEAR_NAME}:hover {{
            background: {rgba(colors.accent, 80)};
        }}
        QPushButton#{GEAR_NAME}:checked {{ background: {colors.accent}; }}
        QPushButton#{MAIN_NAME}:disabled {{
            color: {colors.secondary}; background: transparent; border-color: {colors.secondary};
        }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0px 0px 0px 4px; }}
        QScrollBar::handle:vertical {{
            background: {rgba(colors.accent, 110)}; border-radius: 3px; min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{ background: {rgba(colors.accent, 200)}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


# -- a card ----------------------------------------------------------------------


def place_on_tablet(place: str, *parts: Union[QWidget, QLayout]) -> None:
    for part in parts:
        part.setProperty(TABLET_PLACE, place)


def set_ruled(layout: QLayout, on: bool = True) -> None:
    """A grid in a card with a thin line between two of its rows, or without."""
    layout.setProperty(_RULED, on)


def is_ruled(layout: QLayout) -> bool:
    return bool(layout.property(_RULED))


class CardBox(StripBox):
    """A group's card, one part under another, with *over* and *under* them its edge.
    *headed*: the first one is its heading, *ruled* has a thin line between any two of
    the others, and a *main* one stands out: the figure its tab is about. A *bare* one
    is the lines alone, for a part of a card that is a widget of its own."""

    def __init__(self, headed: bool = False, ruled: bool = False, spacing: int = 0,
                 over: int = CARD_EDGE, under: int = CARD_EDGE, main: bool = False,
                 bare: bool = False):
        super().__init__()
        self.headed, self.ruled, self.main, self.bare = headed, ruled, main, bare
        self._edges = (0, 0, 0, 0) if bare else (CARD_SIDE, over, CARD_SIDE, under)
        # Its place, and whether the page's own layout, or the plan it has, gave it that.
        # Qt forgets it each time something in here asks for another size.
        self._place = QRect()
        self.placed = True
        self.setContentsMargins(*self._edges)
        self.setSpacing(spacing)

    def lay_low(self, on: bool) -> None:
        """Closer round what is in it, in landscape, where it shows only once the plan
        of its page puts it somewhere."""
        self.setContentsMargins(*(LOW_CARD_EDGES if on and not self.bare else self._edges))
        self.placed = not on

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 (Qt's name)
        self._place, self.placed = QRect(rect), True
        super().setGeometry(rect)

    def _shown(self) -> list:
        items = [self.itemAt(i) for i in range(self.count())]
        return [item for item in items if item is not None and not item.isEmpty()
                and item.spacerItem() is None]

    def where(self) -> Optional[QRect]:
        """Its place, None while there is nothing of it to see."""
        return QRect(self._place) if self.placed and not self.isEmpty() else None

    def rules(self) -> Iterator[tuple[int, int, int]]:
        """Where the lines are: from where, how far down, and how wide."""
        inside, items = self._place.marginsRemoved(self.contentsMargins()), self._shown()
        if self.ruled:
            for above, under in list(zip(items, items[1:]))[int(self.headed):]:
                over, spot = above.geometry(), under.geometry()
                if under.widget() is not None and under.widget().property(GOES_ON):
                    continue
                y = (over.bottom() + 1 + spot.top()) // 2
                if self.plan is None:
                    yield inside.x(), y, inside.width()
                elif over.x() == spot.x():      # its plan has more than one column
                    yield spot.x(), y, spot.width()
        for item in items:
            grid = item.layout()
            if isinstance(grid, QGridLayout) and is_ruled(grid) \
                    and getattr(grid, "plan", None) is None:
                rows = _rows_shown(grid)
                for above, under in zip(rows, rows[1:]):
                    yield inside.x(), (above.bottom() + 1 + under.top()) // 2, inside.width()

    def draw(self, painter: QPainter, colors, scale: float) -> None:
        rect = self.where()
        if rect is None:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        if self.bare:
            painter.setBrush(Qt.BrushStyle.NoBrush)
        elif self.main:
            fill = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomRight()))
            for end, alpha in enumerate(MAIN_ALPHAS):
                fill.setColorAt(end, tint(colors.accent, faded(colors, alpha)))
            painter.setBrush(fill)
        else:
            painter.setBrush(tint(colors.secondary, faded(colors, CARD_ALPHA)))
        painter.drawRoundedRect(QRectF(rect), CARD_RADIUS * scale, CARD_RADIUS * scale)
        for x, y, width in self.rules():
            painter.fillRect(x, y, width, max(1, round(scale)),
                             tint(colors.secondary, RULE_ALPHA))


def _rows_shown(grid: QGridLayout) -> list[QRect]:
    """Where the grid's rows are. By what is in them: with a text that wraps, a grid's
    ``cellRect`` is not where it put them."""
    rows: dict[int, QRect] = {}
    for i in range(grid.count()):
        item = grid.itemAt(i)
        if item is not None and not item.isEmpty():
            row = grid.getItemPosition(i)[0]
            rows[row] = rows.get(row, QRect()).united(item.geometry())
    return [rows[row] for row in sorted(rows)]


def cards_in(layout: Optional[QLayout]) -> Iterator[CardBox]:
    """The cards of a page, from its own *layout* down."""
    if isinstance(layout, CardBox):
        yield layout
    for i in range(layout.count() if layout is not None else 0):
        item = layout.itemAt(i)
        yield from cards_in(item.layout() if item is not None else None)


class CardPage(QWidget):
    """A page, or a part of one, whose layout has cards in it. The cards are no widgets,
    so where one has been after its rows went is for the page to draw again."""

    _drawn: Optional[list] = None

    def _cards(self) -> list:
        """What of the cards there is to see, and where."""
        return [(card.where(), list(card.rules())) for card in cards_in(self.layout())]

    def event(self, event) -> bool:
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and self._cards() != self._drawn:
            self.update()
        return done

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors, scale = colors_of(self), scale_of(self)
        self._drawn = self._cards()
        for card in cards_in(self.layout()):
            card.draw(painter, colors, scale)


class Card(CardPage):
    """A widget that is one card: a group that shows and hides, or moves, as a whole.
    ``box`` is what it is filled through."""

    def __init__(self, parent: Optional[QWidget] = None, **look):
        super().__init__(parent)
        self.box = CardBox(**look)
        self.setLayout(self.box)


def card_heading(parent: Optional[QWidget] = None) -> QLabel:
    label = QLabel(parent)
    label.setObjectName(HEAD_NAME)
    label.setWordWrap(True)
    return label


class FoldHeading(QAbstractButton):
    """The heading of a card that opens and closes, an arrow before it. It goes on in a
    second line where it has to. All of its line opens the card."""

    NARROWEST = 120
    _FLAGS = int(Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap)

    def __init__(self, open_now: bool, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.is_open = open_now
        self.setObjectName(HEAD_NAME)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_open(self, open_now: bool) -> None:
        self.is_open = open_now
        self.update()

    def setText(self, text: str) -> None:  # noqa: N802 (Qt's name)
        super().setText(text)
        self.updateGeometry()

    def _before(self) -> int:
        return round(HEAD_ARROW * scale_of(self))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt's name)
        self.ensurePolished()
        room = QRect(0, 0, max(width - self._before(), 1), 1 << 20)
        return self.fontMetrics().boundingRect(room, self._FLAGS, self.text()).height()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        self.ensurePolished()
        width = self._before() + self.fontMetrics().horizontalAdvance(self.text()) + 1
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        hint = self.sizeHint()
        return QSize(min(hint.width(), round(self.NARROWEST * scale_of(self))), hint.height())

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter, colors, scale = QPainter(self), colors_of(self), scale_of(self)
        draw_arrow(painter, HEAD_ARROW_AT * scale, self.fontMetrics().height() / 2, scale,
                   self.is_open, colors.secondary)
        painter.setPen(QColor(colors.accent))
        painter.drawText(self.rect().adjusted(self._before(), 0, 0, 0), self._FLAGS, self.text())
        painter.end()


def main_button(parent: Optional[QWidget] = None) -> QPushButton:
    """The tab's main button, across its bottom."""
    button = QPushButton(parent)
    button.setObjectName(MAIN_NAME)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
    keep_sizes(button, min_height=MAIN_HEIGHT)
    return button


class GearButton(QPushButton):
    """A tab's gear, at the right end of its last line: what it opens shows while it is
    lit."""

    tablet_icon = "readings"

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName(GEAR_NAME)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        # As high as the button beside it.
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.lay_low(False)

    def lay_low(self, on: bool) -> None:
        side = LOW_GEAR if on else GEAR
        keep_sizes(self, width=side, min_height=side)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return self.minimumSize()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        painter, colors = QPainter(self), colors_of(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = GEAR_ICON * scale_of(self)
        painter.translate((self.width() - size) / 2, (self.height() - size) / 2)
        painter.scale(size / 24, size / 24)
        painter.strokePath(icon_path("readings"), QPen(
            QColor(colors.background if self.isChecked() else colors.accent), 1.8))
        painter.end()


def foot(*parts: QWidget) -> QHBoxLayout:
    """A tab's last line, the first part as wide as there is room for."""
    line = QHBoxLayout()
    line.setSpacing(6)
    for number, part in enumerate(parts):
        line.addWidget(part, int(number == 0))
    return line


def lay_low(page: QWidget, on: bool) -> None:
    """A page in landscape, or no longer: its cards closer round what is in them, its
    lists' rows closer together, and its main button and its gear no higher than what
    they are on a line with."""
    for part in (page, *page.findChildren(CardPage)):
        for card in cards_in(part.layout()):
            card.lay_low(on)
    for gear in page.findChildren(GearButton):
        gear.lay_low(on)
    page.setProperty(_TIGHT, on)
    for view in page.findChildren(QAbstractItemView):
        view.scheduleDelayedItemsLayout()
    for button in page.findChildren(QPushButton, MAIN_NAME):
        button.setProperty("low", on)
        keep_sizes(button, min_height=0 if on else MAIN_HEIGHT)
        button.style().unpolish(button)
        button.style().polish(button)


class PanelFrame(QFrame):
    """What the drawer and a tab in a window of its own have everything in: the theme's
    color under it, as see-through as Transparency says. It paints that itself. In the
    style sheet each step of the slider styled every part in it again, which held up the
    drawer for seconds."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("scoDrawerPanel")
        self._fill = QColor(Qt.GlobalColor.transparent)

    def set_fill(self, color: str, alpha: int) -> None:
        fill = tint(color, alpha)
        if fill != self._fill:
            self._fill = fill
            self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.fillRect(self.contentsRect(), self._fill)       # inside its outline
        painter.end()
        super().paintEvent(event)


# -- tick boxes --------------------------------------------------------------------


def draw_tick(painter: QPainter, right: float, middle: float, scale: float, colors,
              state: Qt.CheckState, enabled: bool = True) -> None:
    """A tick box that ends at *right*, with a check mark in it, or a dash where only
    some of what it stands for is on."""
    size, on = TICK * scale, state != Qt.CheckState.Unchecked
    box = QRectF(right - size, middle - size / 2, size, size)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if not enabled:
        painter.setOpacity(0.5)
    painter.setPen(QColor(colors.accent if on else colors.secondary))
    painter.setBrush(QColor(colors.accent) if on else Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 2 * scale, 2 * scale)
    if on:
        painter.setPen(QPen(QColor(colors.background), 1.8 * scale))
        mark = (((3, 6), (5.2, 8.4), (9, 3.4)) if state == Qt.CheckState.Checked
                else ((3, 6), (9, 6)))
        painter.drawPolyline([box.topLeft() + QPointF(x, y) * scale for x, y in mark])
    painter.restore()


class EndTick(QCheckBox):
    """A tick box with its name first, which goes on in a second line where it has to,
    and the tick at the end of the line. All of the line ticks it. *inset* moves the
    name in, and ``set_icon`` puts a picture before it."""

    ROOM = 8                    # over and under the name
    NARROWEST = 120
    _FLAGS = int(Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap)

    def __init__(self, parent: Optional[QWidget] = None, inset: int = 0):
        super().__init__(parent)
        self._inset, self._icon = inset, None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        # A tick box's own never gets higher than a line.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_icon(self, icon: Optional[QPainterPath]) -> None:
        self._icon = icon
        self.updateGeometry()

    def _before(self) -> int:
        """How far in the name starts."""
        return round((self._inset + (ICON_STEP if self._icon is not None else 0)) * scale_of(self))

    def _after(self) -> int:
        return math.ceil((TICK_GAP + TICK) * scale_of(self))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt's name)
        self.ensurePolished()
        room = max(width - self._before() - self._after(), 1)
        name = self.fontMetrics().boundingRect(QRect(0, 0, room, 1 << 20), self._FLAGS, self.text())
        scale = scale_of(self)
        return max(name.height(), round(TICK * scale)) + round(self.ROOM * scale)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        self.ensurePolished()
        width = (self._before() + self.fontMetrics().horizontalAdvance(self.text()) + 1
                 + self._after())
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        hint = self.sizeHint()
        return QSize(min(hint.width(), round(self.NARROWEST * scale_of(self))), hint.height())

    def _name_height(self) -> int:
        """How far down the name and the tick have to themselves."""
        return self.height()

    def hitButton(self, pos) -> bool:  # noqa: N802 (Qt's name)
        return self.rect().contains(pos)        # all of the line, not the name alone

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale, colors, lit = scale_of(self), colors_of(self), self.isEnabled()
        tall, before = self._name_height(), self._before()
        middle = tall / 2
        if self._icon is not None:
            painter.save()
            painter.translate(self._inset * scale, middle - ICON * scale / 2)
            painter.scale(ICON * scale / 24, ICON * scale / 24)
            painter.strokePath(self._icon, QPen(
                QColor(colors.accent if lit else colors.secondary), 1.7))
            painter.restore()
        painter.setPen(QColor(colors.text if lit else colors.secondary))
        painter.drawText(QRect(before, 0, self.width() - before - self._after(), tall),
                         self._FLAGS, self.text())
        draw_tick(painter, self.width(), middle, scale, colors, self.checkState(), lit)


def is_tight(view: Optional[QWidget]) -> bool:
    """Whether the rows of a list are closer together: those of a page in landscape. By
    the page, since a list that runs on in columns gets another one as it is laid out."""
    while view is not None and not view.property(_TIGHT):
        view = view.parentWidget()
    return view is not None


def row_height(view: QWidget) -> int:
    """The least a row of a list is tall."""
    return scaled_px(LOW_ROW if is_tight(view) else ROW, scale_of(view))


class RowDelegate(QStyledItemDelegate):
    """A list's rows, as high as the cards have them, or *tall* where that is more."""

    def __init__(self, parent: Optional[QWidget] = None, tall: int = 0):
        super().__init__(parent)
        self._tall = tall

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        hint, view = super().sizeHint(option, index), self.parent()
        least = 0 if is_tight(view) else scaled_px(self._tall, scale_of(view))
        return QSize(hint.width(), max(hint.height(), least, row_height(view)))


class EndTickDelegate(RowDelegate):
    """The rows of a list with tick boxes, each at the end of its row. A click there
    ticks it, and one on its name does not."""

    def _has(self, index: QModelIndex):
        return index.data(Qt.ItemDataRole.CheckStateRole)

    def _room(self) -> int:
        return scaled_px(TICK_ROOM, scale_of(self.parent()))

    def initStyleOption(self, option, index) -> None:  # noqa: N802 (Qt's name)
        super().initStyleOption(option, index)
        if self._has(index) is None:
            return
        option.features &= ~QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        if option.text:
            option.text = self._fitted(option.text, option.fontMetrics,
                                       self._name_room(option, option.rect.width()))

    def _name_room(self, option, wide: int) -> int:
        """What a row this *wide* has for its name, before the tick."""
        edge = 2 * (option.widget.style().pixelMetric(
            QStyle.PixelMetric.PM_FocusFrameHMargin, option, option.widget) + 1
            if option.widget is not None else 3)
        return max(wide - self._room() - edge, 1)

    def _fitted(self, name: str, metrics: QFontMetrics, room: int) -> str:
        """*name* as it goes in the *room* it has."""
        return metrics.elidedText(name, Qt.TextElideMode.ElideRight, room)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        hint = super().sizeHint(option, index)
        if self._has(index) is None:
            return hint
        return QSize(max(hint.width() if index.data() else 0, 0) + self._room(), hint.height())

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        state = self._has(index)
        if state is None:
            return
        view, rect = self.parent(), option.rect
        scale = scale_of(view)
        draw_tick(painter, rect.right() + 1 - 2 * scale, rect.y() + self._beside(rect) / 2, scale,
                  colors_of(view), Qt.CheckState(state),
                  bool(index.flags() & Qt.ItemFlag.ItemIsEnabled) and view.isEnabled())

    def _beside(self, rect: QRect) -> int:
        """How much of a row, from its top, its tick is in the middle of."""
        return rect.height()

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802 (Qt's name)
        state, flags = self._has(index), model.flags(index)
        if (state is None or not flags & Qt.ItemFlag.ItemIsUserCheckable
                or not flags & Qt.ItemFlag.ItemIsEnabled):
            return False
        presses = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
        if event.type() not in (*presses, QEvent.Type.MouseButtonRelease):
            return False
        from_right = option.rect.right() - event.position().x()
        if event.button() != Qt.MouseButton.LeftButton or not 0 <= from_right <= self._room():
            return False
        if event.type() in presses:
            return True
        on = Qt.CheckState(state) != Qt.CheckState.Checked
        return model.setData(index, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked,
                             Qt.ItemDataRole.CheckStateRole)


def in_lines(text: str, metrics: QFontMetrics, room: int) -> str:
    """*text* in lines no wider than *room*, for a row's own text. A line ends at a space,
    so that a tag such as [Energy-S1] stays whole, and inside a word only where that is too
    long for a line."""
    lines = [""]
    for word in text.split(" "):
        longer = f"{lines[-1]} {word}" if lines[-1] else word
        if metrics.horizontalAdvance(longer) <= room:
            lines[-1] = longer
            continue
        if lines[-1]:
            lines.append("")
        while len(word) > 1 and metrics.horizontalAdvance(word) > room:
            fits = next((n for n in range(len(word) - 1, 1, -1)
                         if metrics.horizontalAdvance(word[:n]) <= room), 1)
            lines[-1:] = [word[:fits], ""]
            word = word[fits:]
        lines[-1] = word
    return LINE_BREAK.join(lines)


class WrappingTickDelegate(EndTickDelegate):
    """The same in a ``ListColumns``, whose names run long: one too long for its row goes
    on in another line, so no row is wider than the list."""

    # How tall a row of one line is, how wide any is, and what it has for its name: the
    # same for each, and slow to ask for hundreds of them.
    _usual: Optional[tuple[int, int, int]] = None

    def _fitted(self, name: str, metrics: QFontMetrics, room: int) -> str:
        return in_lines(name, metrics, room)

    def _wide(self) -> int:
        """How wide a row is drawn."""
        return self.parent().viewport().width()

    def _height(self, option, index, wide: int = 1 << 20) -> int:
        """How tall a row is this *wide*, or with all of its name on one line."""
        row = QStyleOptionViewItem(option)
        row.rect = QRect(0, 0, wide, 1)
        return super().sizeHint(row, index).height()

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        if not option.rect.isValid():                   # a row by itself
            return QSize(self._wide(), self._height(option, index))
        if self._usual is None or index.row() == 0:     # the first one a layout asks for
            # Not by Qt's rect, which is beside a scroll bar whether one shows or not.
            wide = self._wide()
            self._usual = self._height(option, index), wide, self._name_room(option, wide)
        tall, wide, room = self._usual
        if option.fontMetrics.horizontalAdvance(index.data() or "") > room:
            tall = self._height(option, index, wide)
        return QSize(wide, tall)


class WrappingRowDelegate(RowDelegate):
    """Rows of a ``SearchTree`` as tall as their wrapped text. A tree with word wrap paints the
    text wrapped but sizes each row for one line, cutting the rest off, so
    this works the height out for the width the row has: the view's, less
    the row's indent and the item's text margins."""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        hint = super().sizeHint(option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        width = self.parent().look().room(index) - WRAP_TEXT_MARGIN
        if width <= 0:
            return hint
        line = opt.fontMetrics.height()
        text = opt.fontMetrics.boundingRect(
            QRect(0, 0, width, 1 << 20), int(Qt.TextFlag.TextWordWrap), opt.text)
        return QSize(hint.width(), max(hint.height(), hint.height() - line + text.height()))


class RowParts(NamedTuple):
    """What a search's row says, each part in a place of its own: a shop's place, the
    shop *under* it, its price (*figure*) and how far it is, or an item and its category,
    *beside* it."""

    name: str
    under: str = ""
    figure: str = ""
    beside: str = ""


# On a row: its parts, and what it is for those under it: what the search found, which
# stands out while it is open, or a group of its rows.
_PARTS, _STANDING = Qt.ItemDataRole.UserRole + 110, Qt.ItemDataRole.UserRole + 111
LEAD, GROUP = "lead", "group"


def set_parts(row: QTreeWidgetItem, *parts: str) -> None:
    """Draw *row* as its ``RowParts``. Its text stays as it is, for a screen reader."""
    row.setData(0, _PARTS, RowParts(*parts))


def set_standing(row: QTreeWidgetItem, standing: str) -> None:
    row.setData(0, _STANDING, standing)


def parts_of(row: QTreeWidgetItem) -> tuple[Optional[RowParts], str]:
    """A row's parts, if it has any, and its standing."""
    return row.data(0, _PARTS), row.data(0, _STANDING) or ""


class _Placed(NamedTuple):
    """A part of a row, where it goes in it and whether it is a small one."""

    text: str
    at: QRect
    small: bool
    right: bool = False


class _Look:
    """What all the rows of a search's list have in common: how large and how close together
    they are drawn, their colors and fonts, and the room they have. Asked for once a layout
    and once a picture, since a search can find thousands of rows."""

    def __init__(self, view: QAbstractItemView):
        self.scale, self.colors = scale_of(view), colors_of(view)
        self.edge = self.px(LOW_PARTS_EDGE if is_tight(view) else PARTS_EDGE)
        self.least = row_height(view)
        self.width, self.step = view.viewport().width(), view.indentation()
        self.font, self.small, self.bold = (QFont(view.font()) for _ in range(3))
        if self.small.pixelSize() > 0:
            self.small.setPixelSize(max(round(self.small.pixelSize() * SMALL_PART), 1))
        else:
            self.small.setPointSizeF(self.small.pointSizeF() * SMALL_PART)
        self.bold.setBold(True)
        self.metrics, self.small_metrics, self.bold_metrics = (
            QFontMetrics(font) for font in (self.font, self.small, self.bold))
        # How tall a row of one line is, by its standing and whether it is bold.
        self.one_line: dict[tuple[Optional[str], bool], int] = {}

    def px(self, size: float) -> int:
        return scaled_px(size, self.scale)

    def room(self, index: QModelIndex) -> int:
        """How wide the row at *index* is, after its indent."""
        depth, parent = 1, index.parent()
        while parent.isValid():
            depth, parent = depth + 1, parent.parent()
        return self.width - self.step * depth


class PartsRowDelegate(WrappingRowDelegate):
    """The rows of a ``SearchTree``: its headings (``set_standing``) and those in parts
    (``set_parts``), with a thin line between two. A narrow row takes two lines, or more
    for a long name, and one with room for all its parts takes one."""

    def _is_open(self, index: QModelIndex) -> bool:
        return index.data(_STANDING) == LEAD and self.parent().isExpanded(index)

    def initStyleOption(self, option, index) -> None:  # noqa: N802 (Qt's name)
        super().initStyleOption(option, index)
        look = self.parent().look()
        if self._is_open(index):
            color = look.colors.accent
            option.font, option.fontMetrics = look.bold, look.bold_metrics
        elif index.data(_STANDING) == GROUP:
            color = look.colors.secondary
        else:
            return
        for role in (QPalette.ColorRole.Text, QPalette.ColorRole.HighlightedText):
            option.palette.setColor(role, QColor(color))

    @staticmethod
    def _one_line(look: _Look, parts: RowParts, room: int) -> Optional[list[_Placed]]:
        """All the parts beside each other, each in its column. None where the row is too
        narrow for that, or a part for its column."""
        columns = [(parts.name, NAME_WIDE, False, False), (parts.under, UNDER_WIDE, True, False),
                   (parts.figure, FIGURE_WIDE, False, True)]
        if parts.beside:
            columns.append((parts.beside, BESIDE_WIDE, True, True))
        placed, x = [], look.px(PARTS_LEFT)
        low = look.metrics.ascent() - look.small_metrics.ascent()
        for text, wide, small, right in columns:
            wide, metrics = look.px(wide), look.small_metrics if small else look.metrics
            if metrics.horizontalAdvance(text) > wide:
                return None
            if text:
                at = QRect(x, low if small else 0, wide, metrics.height())
                placed.append(_Placed(text, at, small, right))
            x += wide + look.px(PARTS_GAP)
        return placed if x - look.px(PARTS_GAP - PARTS_RIGHT) <= room else None

    def placed(self, parts: RowParts, room: int) -> list[_Placed]:
        """Where each part goes in a row *room* wide, from its top left."""
        look = self.parent().look()
        font, small = look.metrics, look.small_metrics
        if parts.figure:
            line = self._one_line(look, parts, room)
            if line is not None:
                return line
        else:
            room = min(room, look.px(CATEGORY_MOST))
        left, end = look.px(PARTS_LEFT), room - look.px(PARTS_RIGHT)
        side = max(font.horizontalAdvance(parts.figure), small.horizontalAdvance(parts.beside))
        wide = max(end - left - (side + look.px(PARTS_GAP) if side else 0), 1)
        placed, y = [], 0
        for text, metrics in ((parts.name, font), (parts.under, small)):
            if text:
                tall = metrics.height()
                if metrics.horizontalAdvance(text) > wide:
                    tall = metrics.boundingRect(QRect(0, 0, wide, 1 << 20),
                                                int(Qt.TextFlag.TextWordWrap), text).height()
                placed.append(_Placed(text, QRect(left, y, wide, tall), metrics is small))
                y += tall
        under = font.height() if parts.figure else font.ascent() - small.ascent()
        for text, metrics, top in ((parts.figure, font, 0), (parts.beside, small, under)):
            if text:
                placed.append(_Placed(text, QRect(end - side, top, side, metrics.height()),
                                      metrics is small, True))
        return placed

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        parts, look = index.data(_PARTS), self.parent().look()
        if parts is not None:
            tall = max(one.at.bottom() + 1 for one in self.placed(parts, look.room(index)))
            return QSize(0, max(tall + 2 * look.edge + look.px(1), look.least))
        standing, bold = index.data(_STANDING), self._is_open(index)
        metrics, text = look.bold_metrics if bold else look.metrics, index.data() or ""
        # Letters that come from another font can make a line taller.
        fits = text.isascii() and (
            metrics.horizontalAdvance(text) <= look.room(index) - WRAP_TEXT_MARGIN)
        tall = look.one_line.get((standing, bold)) if fits else None
        if tall is None:
            tall = super().sizeHint(option, index).height()
            tall += look.px(STANDING_MORE) if standing else 0
            if fits:
                look.one_line[standing, bold] = tall
        return QSize(0, tall)

    def paint(self, painter, option, index) -> None:
        parts = index.data(_PARTS)
        if parts is None:
            super().paint(painter, option, index)
            return
        view, row = self.parent(), QStyleOptionViewItem(option)
        self.initStyleOption(row, index)
        row.text = ""                       # what is behind the text, while it is picked
        view.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, row, painter, view)
        look = view.look()
        placed, line = self.placed(parts, option.rect.width()), look.px(1)
        painter.save()
        painter.translate(option.rect.topLeft())
        if index.row():
            left = look.px(PARTS_LEFT)
            painter.fillRect(QRect(left, 0, max(one.at.right() for one in placed) + 1 - left,
                                   line), tint(look.colors.secondary, RULE_ALPHA))
        painter.translate(0, look.edge + line)
        for one in placed:
            painter.setFont(look.small if one.small else look.font)
            painter.setPen(QColor(look.colors.secondary if one.small else look.colors.text))
            side = Qt.AlignmentFlag.AlignRight if one.right else Qt.AlignmentFlag.AlignLeft
            painter.drawText(one.at, int(side | Qt.AlignmentFlag.AlignTop)
                             | (0 if one.right else int(Qt.TextFlag.TextWordWrap)), one.text)
        painter.restore()


class _CardRowDelegate(PartsRowDelegate):
    """The rows of a ``CardTree``: the first one of each card has the card's edge and
    the gap to the card before it over itself."""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), hint.height() + self.parent().over(index))

    def _row(self, option, index) -> QStyleOptionViewItem:
        row = QStyleOptionViewItem(option)
        row.rect.setTop(row.rect.top() + self.parent().over(index))
        return row

    def paint(self, painter, option, index) -> None:
        super().paint(painter, self._row(option, index), index)


class SearchTree(DrawerTree):
    """A search's list, whose rows can be in parts (``set_parts``). What runs long wraps
    inside its width rather than being cut off."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._look: Optional[_Look] = None
        self.setHeaderHidden(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setItemDelegate(PartsRowDelegate(self))
        # The name of one that is open is bold, which can take a line more.
        for changed in (self.itemExpanded, self.itemCollapsed):
            changed.connect(self.scheduleDelayedItemsLayout)

    def look(self) -> _Look:
        """What its rows have in common, until the next layout or picture."""
        if self._look is None:
            self._look = _Look(self)
        return self._look

    def updateGeometries(self) -> None:  # noqa: N802 (Qt's name)
        """Where a layout asks each row how tall it is."""
        self._look = None
        super().updateGeometries()

    def sizeHintForRow(self, row: int) -> int:  # noqa: N802 (Qt's name)
        self._look = None
        return super().sizeHintForRow(row)

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        self._look = None
        super().paintEvent(event)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        """Qt keeps each row as tall as it was, so a text that takes more lines in a
        new width was cut off."""
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.scheduleDelayedItemsLayout()


class CardTree(SearchTree):
    """One with a card for each of its first rows and all that is under it."""

    tablet_look = "cards"
    # Over the first row of a card and under its last one, as ever and in landscape.
    EDGES = 4, 2

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setProperty(BARE, True)
        self.setItemDelegate(_CardRowDelegate(self))

    def _edge(self) -> int:
        return scaled_px(self.EDGES[is_tight(self)], scale_of(self))

    def over(self, index: QModelIndex) -> int:
        """What the row at *index* has over itself."""
        if index.parent().isValid():
            return 0
        return self._edge() * (2 if index.row() else 1) + (
            scaled_px(CARD_GAP, scale_of(self)) if index.row() else 0)

    def drawBranches(self, painter, rect, index):  # noqa: N802 (Qt's name)
        super().drawBranches(painter, rect.adjusted(0, self.over(index), 0, 0), index)

    def updateGeometries(self) -> None:  # noqa: N802 (Qt's name)
        """With room for the last card's lower edge."""
        super().updateGeometries()
        bar = self.verticalScrollBar()
        if bar.maximum():
            bar.setMaximum(bar.maximum() + self._edge())

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        colors = colors_of(self)
        painter.setBrush(tint(colors.secondary, faded(colors, CARD_ALPHA)))
        edge, radius = self._edge(), CARD_RADIUS * scale_of(self)
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            if item is None or item.isHidden():
                continue
            index, last = self.indexFromItem(item), item
            while last.isExpanded() and last.childCount():
                last = last.child(last.childCount() - 1)
            top = self.visualItemRect(item).top() + self.over(index) - edge
            bottom = self.visualItemRect(last).bottom() + 1 + edge
            if bottom > 0 and top < self.viewport().height():
                painter.drawRoundedRect(
                    QRectF(0, top, self.viewport().width(), bottom - top), radius, radius)
        painter.end()
        super().paintEvent(event)


class GroupRowDelegate(RowDelegate):
    """The rows of a tree whose first ones are headings for those under them."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802 (Qt's name)
        super().initStyleOption(option, index)
        if not index.parent().isValid() and index.model().hasChildren(index):
            option.font.setBold(True)
            for role in (QPalette.ColorRole.Text, QPalette.ColorRole.HighlightedText):
                option.palette.setColor(role, QColor(colors_of(self.parent()).accent))


class CellTickDelegate(WrappingTickDelegate):
    """The same in a list that runs on in columns (``ListColumns``): each row takes its
    whole cell, with a gap to the next, or a tick would read as the next name's."""

    GAP = 18

    def _gap(self) -> int:
        return scaled_px(self.GAP, scale_of(self.parent()))

    def _wide(self) -> int:
        return self.parent().cell - self._gap()

    def _beside(self, rect: QRect) -> int:
        """Its first line, so that the ticks beside each other line up."""
        return min(rect.height(), self._usual[0]) if self._usual else rect.height()

    def _cell(self, option) -> QStyleOptionViewItem:
        cell = QStyleOptionViewItem(option)
        cell.rect.setRight(cell.rect.right() - self._gap())
        return cell

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(self.parent().cell, super().sizeHint(option, index).height())

    def paint(self, painter, option, index) -> None:
        super().paint(painter, self._cell(option), index)

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802 (Qt's name)
        return super().editorEvent(event, model, self._cell(option), index)


# -- drop-downs --------------------------------------------------------------------


class _Arrowed:
    """A drop-down's arrow: a style sheet can only draw one from a file."""

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale, colors = scale_of(self), colors_of(self)
        x, y = self.width() - 9.5 * scale, self.height() / 2 + 0.4 * scale
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.secondary))
        if not self.isEnabled():
            painter.setOpacity(0.5)
        painter.drawPolygon([QPointF(x - 3.4 * scale, y - 2.2 * scale),
                             QPointF(x + 3.4 * scale, y - 2.2 * scale),
                             QPointF(x, y + 2.2 * scale)])

    def mark_color(self) -> QColor:
        return QColor(colors_of(self).accent)


class CardCombo(_Arrowed, DropDown):
    """A drop-down in the drawer."""


class NarrowCardCombo(_Arrowed, NarrowComboBox):
    """One that gets as narrow as its longest choice."""
