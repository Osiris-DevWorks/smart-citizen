"""The SCO drawer's Commodity section (4.0.0, #630): where to buy and sell a
commodity, and the best trade routes, from UEX's player-reported prices.

From the top:

- the commodity filter: a keyword box over every traded commodity (#630,
  Amr). Empty, the routes cover them all; typed, those whose name holds it,
  sorted the same way;
- **Location**, **Ship** and **Wallet**: where the player is (any UEX trade
  terminal), their ship (its hold and largest cargo box) and their aUEC.
  The player sets them here. ``set_telemetry`` fills them from the game's
  telemetry instead, once a reader hands values over, each with a ticked
  Auto fill box. Unticked, or with something else typed, a line is the
  player's own again, to plan ahead, until it is ticked or the overlay
  starts anew;
- **Affordable Hold** / **Full Hold**, for the routes alone: a route's profit for the SCU the
  wallet pays for and the ship carries, or for a full hold;
- filters (star system, station or ground, stock that fills the hold) and
  the sort: Profit, Trip (from where the player is to the start plus the
  run) or Route (the run alone); Buy at and Sell at sort by distance from
  the player under either distance sort;
- one tree: Best routes, Buy at and Sell at, each with the price and two
  distances in Gm: Trip (a route's whole trip, a place's distance from the
  player) and Route (a route's run). The sorted column's header carries an
  arrow. A row's tooltip has the rest (prices, stock, report age).
  Routes are named by commodity while the filter leaves more than one, and
  Buy at and Sell at show once it leaves exactly one;
- **Show: Routes / Prices** (Amr 2026-12-19): Prices swaps the routes for
  each commodity's cheapest buy and best sell (``uex_commodities.best_prices``)
  with sorts of its own, Name, Price and Trip, or, for one commodity, its
  whole Buy at and Sell at lists by Price or Trip. It has no Route column;
- where the prices come from, and **Refresh**.

The maths is ``src/utils/uex_commodities.py``. Distances come one pair at a
time from UEX: the section asks for the ones it shows through
``distances_wanted`` and MainWindow hands them back with ``set_distances``.
Like the rest of the drawer, only its search boxes take the keyboard (#523):
everything else is ``NoFocus`` and works by mouse.
"""

from __future__ import annotations

import re
import time
from dataclasses import replace
from datetime import datetime
from typing import Callable, Optional

from PyQt6.QtCore import QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIntValidator
from PyQt6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QSizePolicy,
    QStyle,
    QStyleOptionHeader,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.gui.sco_cards import (
    AT_BAR, AT_FOOT, CardBox, CardPage, EndTick, GroupRowDelegate, NarrowCardCombo, foot,
    main_button, place_on_tablet, set_ruled,
)
from src.gui.sco_landscape import FILLED_IN, Joined, Lines, Room, Strip, search_room
from src.gui.sco_scale import (
    ARROW, DrawerTree, Panes, StripBox, colors_of, draw_arrow, keep_sizes, scale_of,
    show_sub_tabs, sub_tab_row,
)
from src.utils import uex_commodities as uc
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.uex_shops import UEX_SITE
from src.gui.wrap_layout import WrapLayout

# How long the commodity filter waits after a key before it filters.
FILTER_DELAY_MS = 250
# How tall a picker's list of matches may get.
PICKER_LIST_HEIGHT = 120
# In a short panel the list gives its room up first, down to its header: by
# itself it would keep more, and the boxes over it would pay for that.
LIST_LEAST_HEIGHT = 23
# Between two of its controls, a row of the list, and how far one sits in under its
# heading.
PART_GAP, ROW_HEIGHT, GROUP_STEP = 7, 19, 13
# The mark after a place in another star system than where you are.
OTHER_SYSTEM_MARK = "⤳"
# Shown for a distance not known (yet).
NO_DISTANCE = "–"
# Columns of the tree.
COL_PLACE, COL_PRICE, COL_TRIP, COL_ROUTE = 0, 1, 2, 3
COLUMN_KEYS = ("place", "price", "trip", "route")
# The column each sort orders by, and the arrow its header gets.
UP, DOWN = "▲", "▼"
SORTED_COLUMN = {uc.SORT_NAME: (COL_PLACE, UP), uc.SORT_PRICE: (COL_PRICE, DOWN),
                 uc.SORT_NEAREST: (COL_TRIP, UP), uc.SORT_ROUTE: (COL_ROUTE, UP)}
# Between a heading's word and its arrow.
ARROW_GAP = 3
# The numbers.
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
# The wallet box takes up to this many aUEC.
WALLET_MAX = 2_000_000_000


def _no_focus(*widgets: QWidget) -> None:
    for widget in widgets:
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def _aUEC(value: float) -> str:  # noqa: N802 (the unit's own spelling)
    return f"{value:,.0f}"


def _profit(route: uc.Route) -> str:
    return "+" + _aUEC(route.profit)


def _gm(value: Optional[float]) -> str:
    if value is None:
        return NO_DISTANCE
    # UEX sends whole ones, the shortest 1.
    return f"{value:,.0f}" if value >= 10 or value == int(value) else f"{value:,.1f}"


def _far(gm: Optional[float]) -> str:
    """A distance in the list, with its unit."""
    return NO_DISTANCE if gm is None else tr("sco.finder_distance", gm=_gm(gm))


def report_age(reported: int, now: Optional[float] = None) -> str:
    """How long ago a price was reported, in words."""
    if reported <= 0:
        return tr("sco.commodity_age_unknown")
    seconds = max(0, (time.time() if now is None else now) - reported)
    if seconds < 3600:
        return tr("sco.commodity_age_minutes", n=max(1, int(seconds // 60)))
    if seconds < 2 * 86400:
        return tr("sco.commodity_age_hours", n=int(seconds // 3600))
    return tr("sco.commodity_age_days", n=int(seconds // 86400))


def where(terminal: uc.Terminal) -> str:
    """A terminal's place, body and system, without repeats."""
    parts = []
    for part in (terminal.place, terminal.body, terminal.system):
        if part and part not in parts:
            parts.append(part)
    return ", ".join(parts)


class DrawerPicker(QWidget):
    """A search box over a list of matches: type, then click a match (or
    press Enter for the first). ``picked`` carries the chosen text, "" when
    the box is emptied."""

    picked = pyqtSignal(str)

    def __init__(self, source: Callable[[str], list[str]], parent=None):
        super().__init__(parent)
        from src.gui.sco_overlay import DrawerSearch  # the drawer's own search box

        self._source = source
        self.current = ""
        self.search = DrawerSearch(self)
        self.search.textChanged.connect(self._on_text)
        self.search.returnPressed.connect(self._pick_first)
        self.matches = QListWidget(self)
        keep_sizes(self.matches, max_height=PICKER_LIST_HEIGHT)
        self.matches.itemClicked.connect(lambda item: self.pick(item.text()))
        self.matches.hide()
        _no_focus(self.matches)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.search)
        layout.addWidget(self.matches)

    def set_current(self, text: str) -> None:
        """Show *text* as chosen, without asking for a pick."""
        self.current = text
        self.search.blockSignals(True)
        self.search.setText(text)
        self.search.setCursorPosition(0)        # a name too long for it shows its start
        self.search.blockSignals(False)
        self.matches.hide()

    def pick(self, text: str) -> None:
        self.set_current(text)
        self.picked.emit(text)

    def _pick_first(self) -> None:
        if not self.matches.isHidden() and self.matches.count():
            self.pick(self.matches.item(0).text())

    def _on_text(self, text: str) -> None:
        if not text.strip():
            self.matches.hide()
            if self.current:
                self.current = ""
                self.picked.emit("")
            return
        if text == self.current:
            self.matches.hide()
            return
        self.matches.clear()
        self.matches.addItems(self._source(text))
        self.matches.setVisible(self.matches.count() > 0)


class SortedHeader(QHeaderView):
    """The list's headings. A column of numbers has room for the longest one any
    sort shows there, and its word stands over the middle of what most of them
    take (``set_numbers``): they are at the right, and one long one makes the
    column wide. The sorted one's arrow, the end of its text, is drawn beside the
    word and has its room in every column. So nothing moves with the sort."""

    def __init__(self, parent: QWidget):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self._numbers: dict[int, list[str]] = {}
        self.setSectionsMovable(True)                       # as a tree's own
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def set_numbers(self, column: int, texts: list[str]) -> None:
        """What the rows say in *column*, the same ones whatever the sort is."""
        self._numbers[column] = sorted((re.sub(r"\d", "0", text) for text in texts),
                                       key=self.fontMetrics().horizontalAdvance)
        self.viewport().update()

    def _text(self, column: int) -> str:
        return str(self.model().headerData(column, self.orientation()) or "")

    def _word(self, column: int) -> str:
        return self._text(column).rstrip(f" {UP}{DOWN}")

    def _arrow_room(self) -> int:
        return round((ARROW_GAP + ARROW) * scale_of(self))

    def _beside(self) -> int:
        """What a row keeps free at each side of its text."""
        return self.style().pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, self) + 1

    def _word_at(self, column: int) -> QRect:
        """Where the word of *column* goes."""
        rect = QRect(self.sectionViewportPosition(column), 0, self.sectionSize(column),
                     self.height())
        option = QStyleOptionHeader()
        self.initStyleOption(option)
        option.rect = rect
        option.section = column
        letters = self.fontMetrics().horizontalAdvance
        word = QRect(self.style().subElementRect(QStyle.SubElement.SE_HeaderLabel, option, self))
        word.setWidth(letters(self._word(column)))
        numbers = self._numbers.get(column)
        if numbers is None:
            return word
        end = rect.right() + 1 - self._beside()
        middle = end - letters(numbers[len(numbers) // 2]) / 2 if numbers else rect.center().x()
        # The arrow can be where the next column has nothing before its own word.
        after = [c for c in sorted(range(self.count()), key=self.visualIndex)
                 if self.visualIndex(c) > self.visualIndex(column) and not self.isSectionHidden(c)]
        free = self._word_at(after[0]).left() - ARROW_GAP if after else rect.right() + 1
        word.moveLeft(round(max(min(middle - word.width() / 2, end - word.width(),
                                    free - self._arrow_room() - word.width()), rect.left())))
        return word

    def initStyleOptionForIndex(self, option, column: int) -> None:  # noqa: N802 (Qt's name)
        super().initStyleOptionForIndex(option, column)
        option.text = ""                                    # paintSection draws it

    def sectionSizeFromContents(self, column: int) -> QSize:  # noqa: N802 (Qt's name)
        size, letters = super().sectionSizeFromContents(column), self.fontMetrics().horizontalAdvance
        word = letters(self._word(column))
        # A part of a pixel of a row's text counts as one.
        around = 2 * self._beside() + 1
        # The arrow's on both sides, for a word that is in the middle.
        size.setWidth(max(size.width() - letters(self._text(column)) + word,
                          word + 2 * self._arrow_room(),
                          *(letters(text) + around for text in self._numbers.get(column, [])[-1:])))
        return size

    def paintSection(self, painter, rect, column: int) -> None:  # noqa: N802 (Qt's name)
        super().paintSection(painter, rect, column)
        # *rect* is another place while the heading is dragged.
        text, word = self._text(column), self._word_at(column).translated(
            rect.left() - self.sectionViewportPosition(column), 0)
        color, scale = colors_of(self).secondary, scale_of(self)
        painter.save()
        painter.setPen(QColor(color))
        painter.drawText(word, Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextDontClip,
                         self._word(column))
        if text.endswith((UP, DOWN)):
            painter.translate(word.right() + 1 + (ARROW_GAP + ARROW / 2) * scale,
                              word.y() + word.height() / 2)
            if text.endswith(UP):
                painter.rotate(180)
            draw_arrow(painter, 0, 0, scale, True, color)
        painter.restore()


class CommoditySection(QWidget):
    """The drawer's Commodity page. ``refresh_requested(force)`` asks
    MainWindow for the price data (force: the Refresh button, else only
    when it is missing or over an hour old); ``distances_wanted`` carries
    the terminal pairs whose distance the lists need; ``here_changed`` says
    where the player is may have changed (the Item Finder's Nearest sort
    reads it too, #652)."""

    refresh_requested = pyqtSignal(bool)
    distances_wanted = pyqtSignal(object)
    here_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: Optional[uc.CommodityData] = None
        self._error = ""
        self.distances: dict = {}
        # Pairs already asked for, so a render never asks twice.
        self._asked: set = set()
        # Values from the game's telemetry, None where it gives none.
        self._telemetry: dict[str, Optional[object]] = {"here": None, "ship": None, "wallet": None}
        # The lines the player took over from it, for as long as this overlay runs.
        self._own: set[str] = set()
        state = AppSettings.get_sco_commodity()
        self.state = {
            "commodity": str(state.get("commodity", "")),
            "here": str(state.get("here", "")),
            "ship": str(state.get("ship", "")),
            "wallet": state.get("wallet") if isinstance(state.get("wallet"), int) else None,
            "hold": state.get("hold") if state.get("hold") in uc.HOLD_MODES else uc.HOLD_AFFORDABLE,
            "system": str(state.get("system", "")),
            "place": state.get("place") if state.get("place") in uc.PLACE_FILTERS else uc.PLACE_ANY,
            "stock": state.get("stock") if state.get("stock") in uc.STOCK_FILTERS else uc.STOCK_ANY,
            "sort": state.get("sort") if state.get("sort") in uc.SORT_MODES else uc.SORT_PRICE,
            "prices_sort": (state.get("prices_sort") if state.get("prices_sort") in uc.PRICES_SORTS
                            else uc.SORT_NAME),
            "view": state.get("view") if state.get("view") in uc.VIEW_MODES else uc.VIEW_ROUTES,
        }

        from src.gui.sco_overlay import DrawerSearch

        # A keyword filter over every commodity, not a picker (#630, Amr):
        # empty, the routes cover them all.
        self._commodity = DrawerSearch()
        self._commodity.textChanged.connect(lambda _t: self._filter_timer.start())
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(FILTER_DELAY_MS)
        self._filter_timer.timeout.connect(
            lambda: self._set("commodity", self._commodity.text().strip()))
        self._here = DrawerPicker(self._search_terminals)
        self._ship = DrawerPicker(self._search_ships)
        self._pickers = {"here": self._here, "ship": self._ship}
        for key, picker in self._pickers.items():
            picker.picked.connect(lambda text, k=key: self._on_picked(k, text))
            picker.search.textChanged.connect(lambda _t, k=key: self._take_over(k))

        self._wallet = DrawerSearch()
        self._wallet.setValidator(QIntValidator(0, WALLET_MAX, self._wallet))
        self._wallet.textChanged.connect(self._on_wallet)
        # Says the game's telemetry is not coming in, so the three fields
        # below are the player's own; hidden once any value comes from it.
        self._no_telemetry = QLabel()
        self._no_telemetry.setProperty("role", "secondary")
        self._no_telemetry.setWordWrap(True)
        self._labels = {key: QLabel() for key in ("here", "ship", "wallet")}
        self._tags = {key: EndTick() for key in ("here", "ship", "wallet")}
        for key, tag in self._tags.items():
            tag.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
            tag.clicked.connect(lambda on, k=key: self._follow(k, on))
            tag.hide()
        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(5)
        form.setContentsMargins(0, 3, 0, 3)
        set_ruled(form)
        for row, (key, widget) in enumerate((("here", self._here), ("ship", self._ship),
                                             ("wallet", self._wallet))):
            # Level with the box, also with a list of matches open under it.
            self._labels[key].setContentsMargins(0, 3, 0, 3)
            form.addWidget(self._labels[key], row, 0, Qt.AlignmentFlag.AlignTop)
            form.addWidget(widget, row, 1)
            form.addWidget(self._tags[key], row, 2, Qt.AlignmentFlag.AlignTop)
        form.setColumnStretch(1, 1)

        self._view_label, self._sort_label = QLabel(), QLabel()
        self._view_row, self._view_buttons = sub_tab_row(
            None, uc.VIEW_MODES, lambda mode: self._set("view", mode), self._view_label)
        self._hold_row, self._hold_buttons = sub_tab_row(
            None, uc.HOLD_MODES, lambda mode: self._set("hold", mode))
        self._sort_row, self._sort_buttons = sub_tab_row(
            None, (uc.SORT_NAME, *uc.SORT_MODES),
            lambda mode: self._set("prices_sort" if self._prices() else "sort", mode),
            self._sort_label)
        self._system = self._combo(lambda: self._set("system", self._system.currentData() or ""))
        self._place = self._combo(lambda: self._set("place", self._place.currentData()))
        self._stock = self._combo(lambda: self._set("stock", self._stock.currentData()))
        # The third goes under the first two in a language they do not fit in.
        filter_row = WrapLayout(gap=None, line_gap=None)
        for combo in (self._system, self._place, self._stock):
            filter_row.addWidget(combo)

        self.tree = DrawerTree(ruled=True)
        self.tree.setItemDelegate(GroupRowDelegate(self.tree, ROW_HEIGHT))
        self.tree.setIndentation(GROUP_STEP)
        self.tree.setColumnCount(len(COLUMN_KEYS))
        self.tree.setWordWrap(True)
        self.tree.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        header = SortedHeader(self.tree)
        self.tree.setHeader(header)
        for column in (COL_TRIP, COL_ROUTE):
            header.set_numbers(column, [_far(100.0)])       # no distance has more digits
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_PLACE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_PRICE, QHeaderView.ResizeMode.ResizeToContents)
        for column in (COL_TRIP, COL_ROUTE):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        keep_sizes(self.tree, min_height=LIST_LEAST_HEIGHT)
        _no_focus(self.tree)

        self._note = QLabel()
        self._note.setProperty("role", "secondary")
        self._note.setWordWrap(True)
        self._source = QLabel()
        self._source.setProperty("role", "secondary")
        self._source.setWordWrap(True)
        self._refresh = main_button()
        self._refresh.clicked.connect(self._on_refresh)

        # Everything that says what the list shows, over it or, in a wide
        # window of its own, beside it.
        controls = CardPage()
        rows = StripBox(controls)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(PART_GAP)
        rows.addWidget(self._view_row)
        rows.addWidget(self._commodity)
        rows.addWidget(self._no_telemetry)
        mine = CardBox()
        mine.addLayout(form)
        rows.addLayout(mine)
        rows.addWidget(self._hold_row)
        rows.addLayout(filter_row)
        rows.addWidget(self._sort_row)
        rows.addWidget(self._note)

        layout = StripBox(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PART_GAP)
        self._panes = Panes(controls, self.tree, gap=PART_GAP)
        layout.addWidget(self._panes, 1)
        last = foot(self._refresh)
        layout.addWidget(self._source)
        layout.addLayout(last)
        place_on_tablet(AT_BAR, self._view_row, self._commodity)
        place_on_tablet(AT_FOOT, self._source, last)

        self._commodity.blockSignals(True)
        self._commodity.setText(self.state["commodity"])
        self._commodity.blockSignals(False)
        for key in self._tags:
            self._show_value(key)
        self.retranslate_ui()

    def strip(self) -> Strip:
        """The tab in the drawer's landscape: all that says what the list shows on
        two lines over it, or three in a narrow one."""
        mine = [(self._labels[key], Room(box, least, most), self._tags[key])
                for key, box, least, most in (("here", self._here, 100, 160),
                                              ("ship", self._ship, 85, 130),
                                              ("wallet", self._wallet, 60, 90))]
        return Strip(self, Lines(
            self, [[search_room(self._commodity)],
                   [Joined(self._view_row, self._view_buttons.values(), self._view_label)],
                   [Joined(self._hold_row, self._hold_buttons.values())],
                   [Joined(self._sort_row, self._sort_buttons.values(), self._sort_label)],
                   [self._no_telemetry],
                   None, mine,
                   [self._system, self._place, self._stock]],
            mains=[self.tree], tucked=[[self._refresh]], under=[self._source, self._note],
            shells=[self._panes, self._panes.side]), turned=self._wrap_matches)

    def _wrap_matches(self, on: bool) -> None:
        """A name too long for a box that is only as wide as its line has room for."""
        for picker in (self._here, self._ship):
            picker.matches.setWordWrap(on)
            picker.matches.setResizeMode(QListWidget.ResizeMode.Adjust if on
                                         else QListWidget.ResizeMode.Fixed)
            picker.matches.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff if on
                else Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def _on_refresh(self) -> None:
        # Distances that failed earlier may be asked for again.
        self._asked.clear()
        self.refresh_requested.emit(True)
        self.render()

    # --- building blocks ----------------------------------------------------

    def _combo(self, slot) -> QComboBox:
        combo = NarrowCardCombo()
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.activated.connect(lambda _i: slot())
        _no_focus(combo, combo.view())
        return combo

    @staticmethod
    def _fill(combo: QComboBox, items: list[tuple[str, str]], current: str) -> None:
        combo.blockSignals(True)
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        index = combo.findData(current)
        combo.setCurrentIndex(max(0, index))
        combo.blockSignals(False)

    # --- the searches -------------------------------------------------------

    def _search_terminals(self, text: str) -> list[str]:
        return self.data.search_terminals(text) if self.data else []

    def _search_ships(self, text: str) -> list[str]:
        return self.data.search_ships(text) if self.data else []

    # --- state --------------------------------------------------------------

    def _set(self, key: str, value) -> None:
        if self.state.get(key) == value:
            self._sync_buttons()
            return
        self.state[key] = value
        AppSettings.set_sco_commodity(self.state)
        self.render()
        if key == "here":
            self.here_changed.emit()

    def _on_picked(self, key: str, text: str) -> None:
        self._take_over(key)
        self._set(key, text)

    def _on_wallet(self, text: str) -> None:
        self._take_over("wallet")
        try:
            value = int(text) if text.strip() else None
        except ValueError:
            value = None
        self._set("wallet", value)

    def _given(self, key: str) -> Optional[object]:
        """What the game's telemetry fills *key* in with: None where it gives
        nothing, or the player took the line over."""
        return None if key in self._own else self._telemetry[key]

    def _take_over(self, key: str) -> None:
        """Something was typed in a line the game fills in: it is the player's
        from here on, and starts from what the game gave."""
        given = self._given(key)
        if given is not None:
            self.state[key] = given if key == "wallet" else str(given)
            self._change_hands(key, False)

    def _follow(self, key: str, on: bool) -> None:
        """The line's Auto fill was clicked. The player's own value comes
        back as it is unticked, or stays the game's where there was none."""
        if not on and self.state[key] in ("", None):
            self._take_over(key)
        else:
            self._change_hands(key, on)
        self._show_value(key)

    def _change_hands(self, key: str, to_game: bool) -> None:
        (self._own.discard if to_game else self._own.add)(key)
        self._tags[key].setChecked(to_game)
        self._mark(key)
        AppSettings.set_sco_commodity(self.state)
        self.render()
        if key == "here":
            self.here_changed.emit()

    def _show_value(self, key: str) -> None:
        """What *key* stands at in its box: the game's value or the player's."""
        given = self._given(key)
        value = self.state[key] if given is None else given
        text = "" if value is None else str(value)
        self._mark(key)
        if key != "wallet":
            self._pickers[key].set_current(text)
            return
        self._wallet.blockSignals(True)
        self._wallet.setText(text)
        self._wallet.blockSignals(False)

    def _mark(self, key: str) -> None:
        box = self._wallet if key == "wallet" else self._pickers[key].search
        box.setProperty(FILLED_IN, self._given(key) is not None)
        box.updateGeometry()

    def follow_telemetry(self) -> None:
        """The overlay starts: every line is the game's again, so that a plan
        made another time is never left on unseen."""
        for key in sorted(self._own):
            self._follow(key, True)

    def here(self) -> Optional[uc.Terminal]:
        label = self._given("here") or self.state["here"]
        return self.data.terminal_by_label(str(label)) if self.data and label else None

    def here_from_game(self) -> bool:
        """Where the player is comes from the game's telemetry, not from what
        they set as their Location."""
        return self._given("here") is not None

    def plans_from_here(self) -> bool:
        """The player set a Location of their own while the game gives one."""
        return "here" in self._own and self.here() is not None

    def ship(self) -> Optional[uc.Ship]:
        name = self._given("ship") or self.state["ship"]
        return self.data.ship(str(name)) if self.data and name else None

    def wallet(self) -> Optional[int]:
        value = self._given("wallet")
        return int(value) if value is not None else self.state["wallet"]

    def filters(self) -> uc.Filters:
        return uc.Filters(self.state["system"], self.state["place"], self.state["stock"],
                          self._picked_sort())

    def set_telemetry(self, here: Optional[str] = None, ship: Optional[str] = None,
                      wallet: Optional[int] = None) -> None:
        """Values from the game's telemetry: where the player is (a UEX
        terminal's name), their ship and their aUEC. Each one given replaces
        the player's own choice, with its Auto fill ticked, and None hands it
        back and takes the box away. A line the player took over is left alone."""
        self._telemetry = {"here": here, "ship": ship, "wallet": wallet}
        for key, tag in self._tags.items():
            if key not in self._own:
                self._show_value(key)
            tag.setChecked(key not in self._own)
            tag.setVisible(self._telemetry[key] is not None)
        self._no_telemetry.setVisible(not self.has_telemetry())
        self.render()
        self.here_changed.emit()

    def has_telemetry(self) -> bool:
        return any(value is not None for value in self._telemetry.values())

    # --- data ---------------------------------------------------------------

    def set_data(self, data: Optional[uc.CommodityData], error: str = "") -> None:
        """The price data (None while none has loaded) and, when the last
        fetch failed, why."""
        self.data = data
        self._error = error
        self._fill_systems()
        self.render()
        self.here_changed.emit()

    def set_distances(self, distances: dict) -> None:
        """Every distance known so far (``uex_commodities.update_distances``)."""
        self.distances = dict(distances)
        self.render()

    def _fill_systems(self) -> None:
        systems = self.data.systems() if self.data else []
        self._fill(self._system, [(tr("sco.commodity_system_all"), "")] + [(s, s) for s in systems],
                   self.state["system"])

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self.refresh_requested.emit(False)

    def tablet_opened(self) -> None:
        """A tablet opened this tab (#654): ask for prices as a show does."""
        self.refresh_requested.emit(False)

    # --- texts --------------------------------------------------------------

    def retranslate_ui(self) -> None:
        self._commodity.setPlaceholderText(tr("sco.commodity_search_placeholder"))
        self._here.search.setPlaceholderText(tr("sco.commodity_here_placeholder"))
        self._ship.search.setPlaceholderText(tr("sco.commodity_ship_placeholder"))
        self._wallet.setPlaceholderText(tr("sco.commodity_wallet_placeholder"))
        for key, label in self._labels.items():
            label.setText(tr(f"sco.commodity_{key}"))
        self._no_telemetry.setText(tr("sco.commodity_no_telemetry"))
        for tag in self._tags.values():
            tag.setText(tr("sco.commodity_telemetry"))
            tag.setToolTip(tr("sco.commodity_telemetry_tip"))
        self._view_label.setText(tr("sco.commodity_show"))
        for mode, btn in self._view_buttons.items():
            btn.setText(tr(f"sco.commodity_view_{mode}"))
        for mode, btn in self._hold_buttons.items():
            btn.setText(tr(f"sco.commodity_hold_{mode}"))
            btn.setToolTip(tr(f"sco.commodity_hold_{mode}_tip"))
        self._sort_label.setText(tr("sco.commodity_sort"))
        self._fill(self._place, [(tr(f"sco.commodity_place_{p}"), p) for p in uc.PLACE_FILTERS],
                   self.state["place"])
        self._fill(self._stock, [(tr(f"sco.commodity_stock_{s}"), s) for s in uc.STOCK_FILTERS],
                   self.state["stock"])
        self._fill_systems()
        self._fill_header()
        self._refresh.setText(tr("sco.commodity_refresh"))
        self._refresh.setToolTip(tr("sco.commodity_refresh_tip"))
        self.render()

    def _prices(self) -> bool:
        return self.state["view"] == uc.VIEW_PRICES

    def _sort_modes(self) -> tuple:
        """The sorts the view has. One commodity's places have no names to go by."""
        if not self._prices():
            return uc.SORT_MODES
        one = (self.data is not None
               and len(self.data.matching_commodities(self.state["commodity"])) == 1)
        return tuple(m for m in uc.PRICES_SORTS if not (one and m == uc.SORT_NAME))

    def _picked_sort(self) -> str:
        modes, sort = self._sort_modes(), self.state["prices_sort" if self._prices() else "sort"]
        return sort if sort in modes else modes[0]

    def sorted_column(self) -> int:
        """The column the list is ordered by: Trip sorts as the view's first
        sort does until where you are is set."""
        sort = self._picked_sort()
        if sort == uc.SORT_NEAREST and self.here() is None:
            sort = self._sort_modes()[0]
        return SORTED_COLUMN[sort][0]

    def _fill_header(self) -> None:
        sorted_column = self.sorted_column()
        arrows = {column: arrow for column, arrow in SORTED_COLUMN.values()}
        item = self.tree.headerItem()
        for column, key in enumerate(COLUMN_KEYS):
            text = tr(f"sco.commodity_col_{key}")
            if column == sorted_column:
                text = f"{text} {arrows[column]}"
            item.setText(column, text)
            tip = tr(f"sco.commodity_col_{key}_tip") if column in (COL_TRIP, COL_ROUTE) else ""
            item.setToolTip(column, tip)

    def _sync_buttons(self) -> None:
        for mode, btn in self._view_buttons.items():
            btn.setChecked(self.state["view"] == mode)
        for mode, btn in self._hold_buttons.items():
            btn.setChecked(self.state["hold"] == mode)
        self._hold_row.setVisible(not self._prices())       # a price is for one SCU
        picked = self._picked_sort()
        for mode, btn in self._sort_buttons.items():
            btn.setChecked(mode == picked)
        show_sub_tabs(self._sort_buttons, self._sort_modes())
        for mode in (uc.SORT_NAME, *uc.SORT_MODES):
            # A route's price is what it makes.
            key = "value" if mode == uc.SORT_PRICE and self._prices() else mode
            self._sort_buttons[mode].setText(tr(f"sco.commodity_sort_{key}"))
        self.tree.setColumnHidden(COL_ROUTE, self._prices())
        self._sort_buttons[uc.SORT_NEAREST].setToolTip(
            "" if self.here() else tr("sco.commodity_sort_nearest_tip"))

    # --- the lists ----------------------------------------------------------

    def render(self) -> None:
        self._sync_buttons()
        self._fill_header()
        self._render_source()
        self.tree.clear()
        data = self.data
        if data is None:
            self._note.setText("")
            self._note.hide()
            return
        keyword = self.state["commodity"]
        cids = data.matching_commodities(keyword)
        if not cids:
            self._message(tr("sco.commodity_unknown"))
            self._show_note("")
            return
        here, ship, wallet, filters = self.here(), self.ship(), self.wallet(), self.filters()
        here_id = here.id if here else None
        hold = self.state["hold"]
        one = cids[0] if len(cids) == 1 else None
        if self.state["view"] == uc.VIEW_PRICES:
            self._render_prices(data, cids, one, here, ship, filters)
            return
        # The routes of every commodity the filter leaves, sorted as picked
        # whatever is typed (#630, Amr). Buy at and Sell at need one commodity.
        trade = uc.routes(data, cids, filters, ship, hold, wallet, here_id, self.distances)
        by_price = replace(filters, sort=uc.SORT_PRICE)
        best = (trade if filters.sort == uc.SORT_PRICE
                else uc.routes(data, cids, by_price, ship, hold, wallet))
        self.tree.header().set_numbers(
            COL_PRICE, [_profit(route) for route in best] + self._prices_of(data, one))
        buy = [] if one is None else uc.buy_listings(data, one, filters, ship, here_id,
                                                     self.distances)
        sell = [] if one is None else uc.sell_listings(data, one, filters, ship, here_id,
                                                       self.distances)
        self._ask(uc.wanted_distances(here_id, buy, sell, trade)
                  | uc.nearest_candidates(data, cids, filters, ship, hold, wallet, here_id))
        notes = [tr("sco.commodity_start")] if one is None else []
        if hold == uc.HOLD_AFFORDABLE and ship is not None and wallet is None:
            notes.append(tr("sco.commodity_no_wallet"))
        if here is None:
            notes.append(tr("sco.commodity_no_here"))
        self._show_note(" ".join(notes))

        scu = trade[0].scu if trade else (ship.scu if ship else None)
        key = "sco.commodity_routes" if keyword else "sco.commodity_all_routes"
        title = (tr(f"{key}_per_scu") if ship is None
                 else tr(key, scu=ship.scu if hold == uc.HOLD_FULL or scu is None else scu))
        self._group(title, [self._route_item(r, here, named=one is None) for r in trade])
        if one is None:
            return
        nearest = filters.sort in uc.SORT_BY_DISTANCE and here is not None
        self._group(tr("sco.commodity_buy_nearest" if nearest else "sco.commodity_buy"),
                    [self._listing_item(row, here, buying=True) for row in buy])
        self._group(tr("sco.commodity_sell_nearest" if nearest else "sco.commodity_sell"),
                    [self._listing_item(row, here, buying=False) for row in sell])

    def _prices_of(self, data: uc.CommodityData, one: Optional[int]) -> list[str]:
        """What the Buy at and Sell at of one commodity can show."""
        return [_aUEC(value) for price in data.prices.get(one, ())
                for value in (price.buy, price.sell) if value > 0]

    def _render_prices(self, data: uc.CommodityData, cids: list[int], one: Optional[int],
                       here: Optional[uc.Terminal], ship: Optional[uc.Ship],
                       filters: uc.Filters) -> None:
        """The Prices view: one commodity's whole Buy at and Sell at lists,
        or, over many, each one's cheapest buy and best sell."""
        here_id = here.id if here else None
        self._show_note(tr("sco.commodity_no_here") if here is None else "")
        numbers = self.tree.header().set_numbers
        if one is not None:
            numbers(COL_PRICE, self._prices_of(data, one))
            buy = uc.buy_listings(data, one, filters, ship, here_id, self.distances)
            sell = uc.sell_listings(data, one, filters, ship, here_id, self.distances)
            self._ask(uc.wanted_distances(here_id, buy, sell, [])
                      | uc.nearest_candidates(data, [one], filters, ship, self.state["hold"],
                                              self.wallet(), here_id))
            nearest = filters.sort in uc.SORT_BY_DISTANCE and here is not None
            self._group(tr("sco.commodity_buy_nearest" if nearest else "sco.commodity_buy"),
                        [self._listing_item(row, here, buying=True) for row in buy])
            self._group(tr("sco.commodity_sell_nearest" if nearest else "sco.commodity_sell"),
                        [self._listing_item(row, here, buying=False) for row in sell])
            return
        best_buy, best_sell = (
            uc.best_prices(data, cids, filters, ship, here_id, self.distances, buying=buying)
            for buying in (True, False))
        numbers(COL_PRICE, [_aUEC(row.value) for _name, row in best_buy + best_sell])
        self._ask(uc.wanted_distances(here_id, [r for _n, r in best_buy],
                                      [r for _n, r in best_sell], []))
        for key, rows, buying in (("sco.commodity_buy_all", best_buy, True),
                                  ("sco.commodity_sell_all", best_sell, False)):
            self._group(tr(key), [self._listing_item(row, here, buying=buying, commodity=name)
                                  for name, row in rows])

    def _show_note(self, text: str) -> None:
        self._note.setText(text)
        self._note.setVisible(bool(text))

    def _message(self, text: str) -> None:
        item = QTreeWidgetItem([text])
        self.tree.addTopLevelItem(item)
        item.setFirstColumnSpanned(True)

    def _group(self, title: str, children: list[QTreeWidgetItem]) -> None:
        top = QTreeWidgetItem([title])
        self.tree.addTopLevelItem(top)
        top.setFirstColumnSpanned(True)
        if not children:
            children = [QTreeWidgetItem([tr("sco.commodity_none")])]
        top.addChildren(children)
        for child in children:
            child.setFirstColumnSpanned(child.text(COL_PRICE) == "")
        top.setExpanded(True)

    def _place_text(self, terminal: uc.Terminal, here: Optional[uc.Terminal]) -> str:
        other = here is not None and terminal.system and terminal.system != here.system
        return f"{terminal.name} {OTHER_SYSTEM_MARK}" if other else terminal.name

    def _from_here(self, terminal: uc.Terminal, here: Optional[uc.Terminal]) -> Optional[float]:
        if here is None:
            return None
        if here.id == terminal.id:
            return 0.0
        return self.distances.get(uc.pair(here.id, terminal.id))

    def _row(self, place: str, price: str, trip: str, route: str,
             tooltip: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([place, price, trip, route])
        for column in (COL_PRICE, COL_TRIP, COL_ROUTE):
            item.setTextAlignment(column, RIGHT)
        for column in range(len(COLUMN_KEYS)):
            item.setToolTip(column, tooltip)
        return item

    def _listing_item(self, row: uc.Listing, here: Optional[uc.Terminal], *,
                      buying: bool, commodity: str = "") -> QTreeWidgetItem:
        key = "sco.commodity_buy_tip" if buying else "sco.commodity_sell_tip"
        tip = tr(key, where=where(row.terminal), price=_aUEC(row.value),
                 scu=f"{row.price.stock if buying else row.price.demand:,}",
                 age=report_age(row.price.reported))
        gm = self._from_here(row.terminal, here)
        if here is not None and row.terminal.system != here.system:
            tip += "\n" + tr("sco.commodity_other_system", system=row.terminal.system)
        place = self._place_text(row.terminal, here)
        if commodity:
            place = tr("sco.commodity_route_named", commodity=commodity, route=place)
        there = here is not None and here.id == row.terminal.id
        return self._row(place, _aUEC(row.value), tr("sco.finder_here") if there else _far(gm),
                         "", tip)

    def _route_item(self, route: uc.Route, here: Optional[uc.Terminal], *,
                    named: bool = False) -> QTreeWidgetItem:
        place = tr("sco.commodity_route", origin=self._place_text(route.origin, here),
                   destination=self._place_text(route.destination, here))
        if named:
            place = tr("sco.commodity_route_named", commodity=route.commodity, route=place)
        tip = tr("sco.commodity_route_tip", buy=_aUEC(route.buy.buy), sell=_aUEC(route.sell.sell),
                 margin=_aUEC(route.margin), origin=where(route.origin),
                 destination=where(route.destination), stock=f"{route.buy.stock:,}",
                 demand=f"{route.sell.demand:,}", buy_age=report_age(route.buy.reported),
                 sell_age=report_age(route.sell.reported))
        start = self._from_here(route.origin, here)
        if start is not None:
            tip += "\n" + tr("sco.commodity_route_from_you", gm=_gm(start))
        trip = uc.trip_length(route, here.id, self.distances) if here is not None else None
        run = uc.route_length(route, self.distances)
        return self._row(place, _profit(route), _far(trip), _far(run), tip)

    def _ask(self, pairs: set) -> None:
        missing = {p for p in pairs if p not in self.distances and p not in self._asked}
        if missing:
            self._asked |= missing
            self.distances_wanted.emit(missing)

    def distances_failed(self, pairs) -> None:
        """MainWindow could not get these pairs: let a later render ask again."""
        self._asked -= set(pairs)

    def _render_source(self) -> None:
        if self.data is None:
            self._source.setText(tr("sco.commodity_failed") if self._error
                                 else tr("sco.commodity_loading"))
            return
        updated = datetime.fromtimestamp(self.data.fetched_at).strftime("%H:%M")
        text = tr("sco.commodity_source", site=UEX_SITE, updated=updated)
        if self._error:
            text = f"{text}\n{tr('sco.commodity_offline')}"
        self._source.setText(text)
