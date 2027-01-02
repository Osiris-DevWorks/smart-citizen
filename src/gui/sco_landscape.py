"""Lays the overlay drawer's tabs out wide and low: Landscape (5.0.0, #780).

A drawer docked along the top or the bottom of the screen, the corners included,
opens in landscape when the player ticks that. There its buttons are as wide as
their text and share a line with the search box, the list under them runs on in
columns, and a telemetry tab's groups stand side by side.

No widget changes its place in a page for it. A page's layouts keep what they
hold, in the order the drawer has it upright, which is what the tablet view reads
(``sco_tablet.py``). A ``StripBox`` with a plan hands its room to that instead of
laying a column out, and the plan says where each part goes. Without one it is the
column it always was, so an upright drawer and a tab in a window of its own
(``sco_scale.py``) know nothing of this.

A part can sit in a widget inside the page (the Scan sub-tab's search box). Such a
widget is one of the plan's *shells*: it gets the whole of the page, over which its
parts then lie where they would on the page itself.
"""

from __future__ import annotations

from typing import Callable, Iterable, NamedTuple, Optional, Sequence, Union

from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PyQt6.QtWidgets import (
    QAbstractButton, QComboBox, QLabel, QLayout, QLineEdit, QScrollArea, QStackedWidget,
    QWidget,
)

from src.gui.sco_cards import lay_low
from src.gui.sco_scale import (
    BLOCK_GAP, COLUMN_GAP, HALVES_GAP, LIST_GAP, LIST_WIDTH, SHELL, Blocks, ListColumns, Panes,
    Plan, TreeColumns,
)
from src.utils.sco_scale import (
    BASE_WIDTH, MOST_COLUMNS, columns_across, run_height, split_blocks,
)

# Between two parts of a group, two groups on a line, and two lines.
PART_GAP, GROUP_GAP, LINE_GAP = 6, 16, 6
# A search box takes what its line has left, from the least to the most.
SEARCH_LEAST, SEARCH_MOST = 120, 230
# Joined buttons get this much more than their text: the picked one's is bold.
JOINED_ROOM = 10
# A list this high shows enough of it, and one lower than its heading does not show.
LIST_GOOD, LIST_LEAST = 96, 24
# How wide a column of readings is at least, and about where it is split.
READINGS_LEAST, READINGS_MOST = 278, 470
# A list of short names (Minerals) goes on in columns this wide already.
SHORT_LIST_WIDTH = 200
# The room beside a tab that scrolls, for its gear.
GEAR_ROOM = 32

Part = Union[QWidget, QLayout]


def _shown(part: Part, page: QWidget) -> bool:
    """Whether *part* shows on *page*, whether or not the page does."""
    if isinstance(part, QWidget):
        return part.isVisibleTo(page)
    return not part.isEmpty() and part.parentWidget().isVisibleTo(page)


def _height(part: Part, width: int) -> int:
    """How tall *part* is, *width* wide."""
    if part.hasHeightForWidth():
        return part.heightForWidth(width)
    return max(part.sizeHint().height(), part.minimumSize().height())


def _least_height(part: QWidget, width: int) -> int:
    """As low as *part* gets, *width* wide."""
    if part.hasHeightForWidth():
        return part.layout().minimumHeightForWidth(width)
    return max(part.minimumSizeHint().height(), part.minimumHeight())


def _span(sizes: Iterable[int], gap: int) -> int:
    """What *sizes* take side by side, or under each other, with *gap* between."""
    sizes = list(sizes)
    return sum(sizes) + gap * max(len(sizes) - 1, 0)


def _wide(part: Part) -> int:
    """How wide *part* is by itself: a text that can wrap, on one line."""
    if isinstance(part, QLabel) and part.wordWrap():
        margins = part.contentsMargins()
        return (part.fontMetrics().horizontalAdvance(part.text())
                + 2 + margins.left() + margins.right())
    return part.sizeHint().width()


class Room:
    """A part that has no width of its own: a box or a text that takes what its
    line leaves, from *least* to *most*. One to type in takes what it says while it
    is empty where there is room for that, and a list to pick from is never wider
    than its longest choice."""

    def __init__(self, part: Part, least: int, most: int):
        self.part, self._least, self._most = part, least, most

    def sizes(self, hints: bool) -> tuple[int, int]:
        """The least and the most it gets: the least with room for its hint with
        *hints*."""
        if isinstance(self.part, QComboBox):
            longest = self.part.sizeHint().width()
            return min(self._least, longest), min(self._most, longest)
        hint = self._hint()
        return max(self._least, hint) if hints else self._least, max(self._most, hint)

    def _hint(self) -> int:
        box = self.part if isinstance(self.part, QLineEdit) else self.part.findChild(QLineEdit)
        if box is None or box.property(FILLED_IN) and box.text():
            return 0
        letters = box.fontMetrics().horizontalAdvance
        edges = box.sizeHint().width() - 17 * letters("x")      # Qt's own: 17 of these wide
        return edges + letters(box.placeholderText()) + 2


# A box with what the game says in it, which needs no room for its hint.
FILLED_IN = "scoFilledIn"


class Joined:
    """A row of joined *buttons* (sub-tabs), each as wide as the widest needs."""

    def __init__(self, row: QWidget, buttons: Iterable[QAbstractButton],
                 before: Optional[QLabel] = None):
        self.part, self.buttons, self.before = row, list(buttons), before

    def sizes(self, _hints: bool) -> tuple[int, int]:
        shown = [button for button in self.buttons if not button.isHidden()]
        widest = max(button.sizeHint().width() for button in shown)
        first = self.before.sizeHint().width() + PART_GAP if self.before is not None else 0
        whole = first + (widest + JOINED_ROOM) * len(shown)
        return whole, whole


class _Placed(NamedTuple):
    """A part on a line, and how wide it gets there."""
    part: Part
    least: int
    most: int


def _needs(parts: Iterable[_Placed]) -> int:
    """The least width *parts* take beside each other."""
    return _span((part.least for part in parts), PART_GAP)


class InnerPages(NamedTuple):
    """The pages of a stack inside a tab, for the ``Lines`` of the tab: what of them goes
    on its lines, over its list and under it, and the plans of those that take the rest."""
    flow: Sequence[Optional[Sequence]] = ()
    tucked: Sequence[Sequence] = ()
    over: Sequence[Part] = ()
    under: Sequence[QWidget] = ()
    shells: Sequence[QWidget] = ()
    plans: Sequence[tuple[QWidget, Plan]] = ()


class Lines(Plan):
    """Controls in as many lines as they take, and the list under them.

    *flow* are groups of parts that stay together, in order, with ``None`` where
    a new line starts. A group too long for one line is broken where a tuple of
    parts in it ends, or anywhere in one that has none. *tucked* are more groups,
    against the right end of the first line with room for them. *over* are parts
    as wide as the page between the lines and the list, and *under* the line below
    it, whose last part takes what the others leave. *mains* are the lists, of
    which the one that shows gets the rest, and *pages* have a plan of their own for
    the rest instead."""

    def __init__(self, page: QWidget, flow: Sequence[Optional[Sequence]],
                 mains: Sequence[QWidget], tucked: Sequence[Sequence] = (),
                 over: Sequence[Part] = (), under: Sequence[QWidget] = (),
                 shells: Sequence[QWidget] = (), list_width: int = LIST_WIDTH,
                 pages: Optional[InnerPages] = None):
        self._page, self._list_width = page, list_width
        self._mains, inner = mains, pages or InnerPages()
        self._flow, self._tucked = (*flow, *inner.flow), (*tucked, *inner.tucked)
        self._over, self._under = (*over, *inner.over), (*under, *inner.under)
        self.shells, self._pages = (*shells, *inner.shells), inner.plans

    # -- on and off ----------------------------------------------------------

    def start(self) -> None:
        # The shells lie over the whole page now, its own parts over them.
        controls = (part for group in (*self._flow, *self._tucked)
                    for unit in self._units(group or ()) for part in unit)
        for part in (*(getattr(part, "part", part) for part in controls),
                     *self._over, *self._mains, *self._under):
            if isinstance(part, QWidget):
                part.raise_()
        for _page, plan in self._pages:
            plan.start()

    def stop(self) -> None:
        for kind in (TreeColumns, ListColumns):
            for columns in self._page.findChildren(kind):
                columns.set_most(1)
        for _page, plan in self._pages:
            plan.stop()

    # -- laying it out -------------------------------------------------------

    @staticmethod
    def _units(group: Sequence) -> list[tuple]:
        """The parts of *group* that no line break comes between."""
        return [unit if isinstance(unit, tuple) else (unit,) for unit in group]

    def _shown_units(self, group: Sequence, width: int, hints: bool) -> list[list[_Placed]]:
        """What of *group* shows now, no part of it wider than *width*."""
        found = []
        for unit in self._units(group):
            found.append([])
            for part in unit:
                held = isinstance(part, (Room, Joined))
                here = part.part if held else part
                if _shown(here, self._page):
                    sizes = part.sizes(hints) if held else (_wide(part), _wide(part))
                    found[-1].append(_Placed(here, *(min(size, width) for size in sizes)))
        return [unit for unit in found if unit]

    def lines(self, width: int, hints: bool = True) -> list[tuple[list, list]]:
        """The lines in *width*: the groups of each, and what is tucked in at its
        right end. The boxes have room for their *hints*, or not."""
        lines: list[tuple[list, list]] = []
        taken: list[int] = []
        anew = True
        for group in self._flow:
            if group is None:
                anew = True
                continue
            units = self._shown_units(group, width, hints)
            if not units:
                continue
            whole = [part for unit in units for part in unit]
            broken = _needs(whole) > width      # too long for one line in this language
            for unit in units if broken else [whole]:
                gap = PART_GAP if broken and unit is not units[0] else GROUP_GAP
                if anew or taken[-1] + gap + _needs(unit) > width:
                    lines.append(([unit], []))
                    taken.append(_needs(unit))
                else:
                    if gap == PART_GAP:
                        lines[-1][0][-1].extend(unit)
                    else:
                        lines[-1][0].append(unit)
                    taken[-1] += gap + _needs(unit)
                anew = False
        tucked = [[part for unit in self._shown_units(group, width, hints) for part in unit]
                  for group in self._tucked]
        tucked = [group for group in tucked if group]
        while tucked:
            needs = _span(map(_needs, tucked), GROUP_GAP)
            at = next((i for i, used in enumerate(taken) if used + GROUP_GAP + needs <= width),
                      None)
            if at is not None:
                lines[at][1].extend(tucked)
                break
            if needs <= width or len(tucked) == 1:
                lines.append(([], tucked))
                break
            lines.append(([], [tucked.pop(0)]))     # one by one, the last ones together
            taken.append(width)
        return lines

    @staticmethod
    def _tall(line: tuple[list, list]) -> int:
        """How tall a line is."""
        return max(_height(part.part, part.least) for groups in line for group in groups
                   for part in group)

    def _all_tall(self, lines: list, over: list) -> int:
        """How much height *lines* and what is *over* the list take."""
        return sum(tall + LINE_GAP for tall in (*map(self._tall, lines),
                                                *(tall for _part, tall in over)))

    def _place_line(self, line: tuple[list, list], room: QRect, most: int) -> int:
        """Put one line at the top of *room*, no taller than *most*, and give its
        height."""
        groups, tucked = line
        spare = room.width() - _span(map(_needs, (*groups, *tucked)), GROUP_GAP)
        heights = {id(part): _height(part.part, part.least)
                   for group in (*groups, *tucked) for part in group}
        # One that opened a list under itself (a picker) hangs down from the line.
        usual = max(height for height in heights.values() if height <= 2 * min(heights.values()))
        most = max(most, usual)

        def put(part: _Placed, x: int, width: int) -> None:
            tall = min(heights[id(part)], most)
            y = room.y() + max((usual - tall) // 2, 0)
            part.part.setGeometry(QRect(x, y, width, tall))

        x = room.x()
        for number, group in enumerate((*groups, *tucked)):
            if number == len(groups):           # the rest is against the right end
                x += max(spare, 0)
            for part in group:
                more = min(max(spare, 0), part.most - part.least)
                spare -= more
                put(part, x, part.least + more)
                x += part.least + more + PART_GAP
            x += GROUP_GAP - PART_GAP
        return min(max(heights.values()), most)

    def height_for(self, width: int) -> int:
        """Only for controls with no list under them."""
        if self._mains:
            return -1
        return _span(map(self._tall, self.lines(width)), LINE_GAP)

    def place(self, room: QRect) -> None:
        for shell in self.shells:
            shell.setGeometry(QRect(QPoint(), self._page.size()))
        self._place_under(room)
        over = [(part, _height(part, room.width())) for part in self._over
                if _shown(part, self._page)]
        lines = self.lines(room.width())
        rest = self._all_tall(lines, over)
        if self._mains and room.height() - rest < LIST_GOOD:
            # A line more of the list is worth more than a hint.
            tight = self.lines(room.width(), hints=False)
            if len(tight) < len(lines):
                lines, rest = tight, self._all_tall(tight, over)
        for line in lines:
            rest -= self._tall(line) + LINE_GAP     # what is still to come under it
            tall = self._place_line(line, room, room.height() - rest)
            room.setTop(room.top() + tall + LINE_GAP)
        for part, tall in over:
            part.setGeometry(QRect(room.topLeft(), QSize(room.width(), tall)))
            room.setTop(room.top() + tall + LINE_GAP)
        for main in self._mains:
            if _shown(main, self._page):
                fits = room.height() >= LIST_LEAST      # not under a picker's own list
                main.setGeometry(room if fits else QRect())
                self._spread(main, room.width())
        for page, plan in self._pages:
            if _shown(page, self._page):
                plan.place(room)

    def _place_under(self, room: QRect) -> None:
        """The line under the list, taken off *room*."""
        parts = [part for part in self._under if _shown(part, self._page)]
        if not parts:
            return
        natural = [min(_wide(part), room.width() // 2) for part in parts[:-1]]
        widths, heights = min(
            (self._shared(parts, room.width(), natural, share) for share in (100, 85, 70, 55, 40)),
            key=lambda found: max(found[1]))
        top, x = room.bottom() + 1 - max(heights), room.x()
        for part, width, tall in zip(parts, widths, heights):
            part.setGeometry(x, top + (max(heights) - tall) // 2, width, tall)
            x += width + GROUP_GAP
        room.setBottom(top - 1 - LINE_GAP)

    @staticmethod
    def _shared(parts: list, width: int, natural: list[int], share: int
                ) -> tuple[list[int], list[int]]:
        """The widths of *parts* in *width*, all but the last as wide as *share* percent
        of what they are by themselves, and the heights they have then."""
        widths = [each * share // 100 for each in natural]
        widths.append(max(width - sum(widths) - GROUP_GAP * len(widths), 0))
        return widths, [_height(part, wide) for part, wide in zip(parts, widths)]

    def _spread(self, main: QWidget, width: int) -> None:
        """As many columns of its list as there is room for."""
        most = columns_across(width, self._list_width, LIST_GAP,
                              max(MOST_COLUMNS, width // BASE_WIDTH))
        if isinstance(main, TreeColumns):
            main.set_most(most, fill=True)
        elif isinstance(main, ListColumns):
            main.set_most(most)


class Squeeze:
    """What a page does with less height than it needs: *turn* does it (True) or takes it
    back, and *saves* says how much height it saves while it is done."""

    def __init__(self, turn: Callable[[bool], None], saves: Callable[[], int]):
        self._turn, self.saves, self.on = turn, saves, False

    def set_on(self, on: bool) -> None:
        if on != self.on:
            self.on = on
            self._turn(on)


class Columns(Plan):
    """The parts of a page in columns, each read down.

    *columns* are pairs: how wide a column is in a page of some width, or None for
    the one that gets the rest, and its parts. One of the *growing* takes the height
    its column has left, down to the least it can do with. What comes after ``None``
    in a column is at its bottom, and parts in *away* do not show. With too little
    height the *squeezes* are done, one after the other until it is enough, and then
    the parts go in *lower* columns."""

    def __init__(self, page: QWidget,
                 columns: Sequence[tuple[Optional[Callable[[int], int]],
                                         Sequence[Optional[Part]]]],
                 growing: Sequence[QWidget] = (), away: Sequence[QWidget] = (),
                 shells: Sequence[QWidget] = (), squeezes: Sequence[Squeeze] = (),
                 lower: Sequence = ()):
        self._page, self._columns, self._squeezes = page, columns, squeezes
        self._growing, self._away, self.shells = growing, away, shells
        self._lower = lower or columns

    def start(self) -> None:
        for _width, parts in self._columns:
            for part in parts:
                if isinstance(part, QWidget):
                    part.raise_()

    def stop(self) -> None:
        for squeeze in self._squeezes:
            squeeze.set_on(False)

    def _columns_in(self, columns: Sequence, width: int
                    ) -> list[tuple[int, list[tuple[Optional[Part], int]]]]:
        """How wide each of *columns* is, and its parts with their least heights."""
        def tall(part: Optional[Part], width: int) -> int:
            if part is None:
                return 0
            return (_least_height if part in self._growing else _height)(part, width)
        widths = [wide(width) if wide is not None else 0 for wide, _parts in columns]
        rest = width - _span(widths, COLUMN_GAP)
        return [(wide or rest, [(part, tall(part, wide or rest))
                                for part in parts if part is None or _shown(part, self._page)])
                for wide, (_width, parts) in zip(widths, columns)]

    def _tallest(self, columns: Sequence, width: int) -> int:
        return max(self._tall(parts) for _width, parts in self._columns_in(columns, width))

    def place(self, room: QRect) -> None:
        for shell in self.shells:
            shell.setGeometry(QRect(QPoint(), self._page.size()))
        for part in self._away:
            part.setGeometry(QRect())
        # What it needs with nothing squeezed, and what is left of that after each.
        needs = self._tallest(self._columns, room.width()) + sum(
            squeeze.saves() for squeeze in self._squeezes if squeeze.on)
        for squeeze in self._squeezes:
            squeeze.set_on(needs > room.height())
            needs -= squeeze.saves() if squeeze.on else 0
        columns = self._columns if needs <= room.height() else self._lower
        x = room.x()
        for width, parts in self._columns_in(columns, room.width()):
            left = max(room.height() - self._tall(parts), 0)
            y = room.y()
            for part, tall in parts:
                if part is None:
                    y += left
                    continue
                tall += left if part in self._growing else 0
                part.setGeometry(QRect(x, y, width, tall))
                y += tall + LINE_GAP
            x += width + COLUMN_GAP

    @staticmethod
    def _tall(parts: Iterable[tuple[Optional[Part], int]]) -> int:
        """How tall a column of *parts* is."""
        return _span((height for part, height in parts if part is not None), LINE_GAP)


class _Arranged(NamedTuple):
    """How a tab's groups go in some room."""
    count: int                  # in so many columns
    heights: list[int]          # how tall each is there
    fits: bool                  # whether they all show
    last: int                   # how far down the last column goes


class Readings(QObject, Plan):
    """A telemetry tab: its groups of readings side by side, and its gear in the
    corner instead of on a line of its own. (A QObject too: the groups tell it when
    they change.)"""

    def __init__(self, page: QWidget, message: QLabel, gear: QWidget, area: QScrollArea,
                 blocks: Blocks, under: Sequence[QWidget] = (),
                 fit: Optional[Callable[[int], None]] = None):
        super().__init__(page)
        self._page, self._message, self._gear = page, message, gear
        self._area, self._blocks, self._under = area, blocks, under
        # Told how much height there is, for a part drawn to fit (the shield ring).
        self._fit = fit
        # How many columns it took in each room the page had at the size it has, so
        # that a reading which comes and goes does not send the tab to and fro.
        self._size, self._columns = QSize(), {}
        self._on = False

    def start(self) -> None:
        self._on, self._size = True, QSize()
        self._blocks.installEventFilter(self)
        self._gear.raise_()

    def stop(self) -> None:
        self._on = False
        self._blocks.removeEventFilter(self)
        self._area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._blocks.set_columns(1)

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802 (Qt's name)
        if self._on and event.type() == QEvent.Type.LayoutRequest:
            self._page.layout().invalidate()    # a reading came, went or grew
        return False

    def _arranged(self, room: QSize) -> _Arranged:
        margins = self._blocks.layout().contentsMargins()
        width = room.width() - margins.left() - margins.right()
        least = max(READINGS_LEAST, self._blocks.least_width())
        most = columns_across(width, least, COLUMN_GAP)
        first = min(most, max(1, -(-width // READINGS_MOST)))
        if self._page.size() != self._size:
            self._size, self._columns = self._page.size(), {}
        at = room.width(), room.height()
        first = min(most, max(first, self._columns.get(at, 1)))
        for count in range(first, most + 1):
            heights = self._blocks.heights((width - (count - 1) * COLUMN_GAP) // count)
            runs = [run_height(heights, run, BLOCK_GAP)
                    for run in split_blocks(heights, count, BLOCK_GAP)]
            fits = max(runs, default=0) <= room.height()
            if fits:
                break
        self._columns[at] = count
        return _Arranged(count, heights, fits, runs[-1] if len(runs) == count else 0)

    def place(self, room: QRect) -> None:
        for part in self._under:
            if _shown(part, self._page) or part.sizePolicy().retainSizeWhenHidden():
                tall = _height(part, room.width()) if _shown(part, self._page) else 0
                part.setGeometry(room.x(), room.bottom() + 1 - tall, room.width(), tall)
                room.setBottom(room.bottom() - tall - (LINE_GAP if tall else 0))
        if self._fit is not None:
            self._fit(room.height())
        gear = self._gear.sizeHint()
        beside = _shown(self._gear, self._page)
        if self._message.text():
            wide = room.width() - (GEAR_ROOM if beside else 0)
            self._message.setGeometry(room.x(), room.y(), wide, _height(self._message, wide))
        else:
            self._message.setGeometry(QRect(room.topLeft(), QSize()))
        groups = self._arranged(room.size())
        area, corner = QRect(room), QPoint(
            room.right() + 1 - gear.width(), room.bottom() + 1 - gear.height())
        has_to = not groups.fits or bool(self._message.text())
        if beside and (has_to or groups.last > room.height() - gear.height()):
            # In the corner it would hide what it lies on. It goes beside the groups,
            # but never makes a tab scroll that shows all of them.
            narrower = room.adjusted(0, 0, -GEAR_ROOM, 0)
            found = self._arranged(narrower.size())
            if has_to or found.fits:
                area, groups = narrower, found
                corner.setY(room.y())
        if beside:
            self._gear.setGeometry(QRect(corner, gear))
        self._area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff if groups.fits
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._area.setGeometry(area)
        self._blocks.set_columns(groups.count, groups.heights)


class Groups(Plan):
    """The Settings tab's groups side by side, on a page that scrolls. *shares*
    gives them for a width: each column's groups and how many shares of the width
    it gets. One whose texts need more takes that from the widest, and a group that
    is hidden leaves its room to the others."""

    def __init__(self, shares: Callable[[int], Sequence[tuple[Sequence[QWidget], int]]]):
        self._shares = shares

    def _columns(self, width: int) -> list[tuple[int, int, Sequence[QWidget]]]:
        columns = [(shown, share) for groups, share in self._shares(width)
                   if (shown := [group for group in groups if not group.isHidden()])]
        parts = sum(share for _groups, share in columns)
        one = (width - COLUMN_GAP * (parts - 1)) // parts
        widths = [one * share + COLUMN_GAP * (share - 1) for _groups, share in columns]
        widest = widths.index(max(widths))
        for i, (groups, _share) in enumerate(columns):
            more = max(group.minimumSizeHint().width() for group in groups) - widths[i]
            if more > 0 and i != widest:
                widths[i] += more
                widths[widest] -= more
        found, x = [], 0
        for wide, (groups, _share) in zip(widths, columns):
            found.append((x, wide, groups))
            x += wide + COLUMN_GAP
        return found

    def height_for(self, width: int) -> int:
        return max(_span((_height(group, wide) for group in groups), LINE_GAP)
                   for _x, wide, groups in self._columns(width))

    def place(self, room: QRect) -> None:
        for x, wide, groups in self._columns(room.width()):
            y = room.y()
            for group in groups:
                tall = _height(group, wide)
                group.setGeometry(room.x() + x, y, wide, tall)
                y += tall + LINE_GAP


class Halves(Plan):
    """The lines of one group in two columns, the first ones in the first."""

    def __init__(self, box: QLayout):
        self._box, self._gap = box, box.spacing()

    def _runs(self, width: int) -> tuple[int, list[tuple[list, list[int]]]]:
        half = (width - HALVES_GAP) // 2
        items = [self._box.itemAt(i).widget() for i in range(self._box.count())]
        items = [item for item in items if not item.isHidden()]
        heights = [_height(item, half) for item in items]
        return half, [([items[i] for i in run], [heights[i] for i in run])
                      for run in split_blocks(heights, 2, self._gap)]

    def height_for(self, width: int) -> int:
        return max((_span(heights, self._gap) for _items, heights in self._runs(width)[1]),
                   default=0)

    def place(self, room: QRect) -> None:
        half, runs = self._runs(room.width())
        for number, (items, heights) in enumerate(runs):
            y = room.y()
            for item, tall in zip(items, heights):
                item.setGeometry(room.x() + number * (half + HALVES_GAP), y, half, tall)
                y += tall + self._gap


class Strip:
    """One tab in landscape: its page, the plan for it, and the plans of what is
    inside it, each with the layout it is for. *turned* is called with True or
    False for whatever else the tab does differently then."""

    def __init__(self, page: QWidget, plan: Plan, inner: Sequence[tuple[QLayout, Plan]] = (),
                 turned: Optional[Callable[[bool], None]] = None):
        self.page, self.plan, self._inner, self._turned = page, plan, inner, turned
        self.on = False

    def _boxes(self) -> list[tuple[QLayout, Plan]]:
        shells = [(shell.layout(), SHELL) for shell in self.plan.shells
                  if not isinstance(shell, QStackedWidget)]
        return [*shells, *self._inner, (self.page.layout(), self.plan)]

    def set_on(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        lay_low(self.page, on)
        for box, plan in self._boxes():
            box.set_plan(plan if on else None)
        for _box, plan in (*self._inner, (None, self.plan)):
            (plan.start if on else plan.stop)()
        if self._turned is not None:
            self._turned(on)

    def refresh(self) -> None:
        """Something else of the tab shows now (a sub-tab)."""
        if self.on:
            self.page.layout().invalidate()


class Turned:
    """A tab that lays itself out for landscape, and is only told when it lies. In the place
    of a ``Strip``."""

    def __init__(self, turn: Callable[[bool], None]):
        self.set_on = turn

    def refresh(self) -> None:
        """It has no plan that something else on it would change."""


class Landscape:
    """The drawer's tabs in landscape. ``set_on`` turns those in the drawer, a tab
    that leaves for a window of its own is given back first (``release``), and one
    that comes back is ``taken`` again."""

    def __init__(self):
        self.on = False
        self._strips: dict[str, Union[Strip, Turned]] = {}
        self._away: set[str] = set()

    def add(self, name: str, strip: Union[Strip, Turned]) -> None:
        self._strips[name] = strip
        strip.set_on(self.on and name not in self._away)

    def set_on(self, on: bool) -> None:
        self.on = on
        for name, strip in self._strips.items():
            strip.set_on(on and name not in self._away)

    def release(self, name: str) -> None:
        self._away.add(name)
        if name in self._strips:
            self._strips[name].set_on(False)

    def take(self, name: str) -> None:
        self._away.discard(name)
        if name in self._strips:
            self._strips[name].set_on(self.on)

    def refresh(self, name: str) -> None:
        if name in self._strips:
            self._strips[name].refresh()


def search_room(box: QWidget, most: int = SEARCH_MOST) -> Room:
    return Room(box, SEARCH_LEAST, most)


def beside(page: QWidget) -> Callable[[bool], None]:
    """For a tab whose controls go beside its list by themselves (``Panes``)."""
    def turned(on: bool) -> None:
        for panes in page.findChildren(Panes):
            panes.set_beside(on)
    return turned
