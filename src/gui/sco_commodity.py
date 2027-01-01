"""The SCO drawer's Commodity section (4.0.0, #630): where to buy and sell a
commodity, and the best trade routes, from UEX's player-reported prices.

From the top:

- the commodity filter: a keyword box over every traded commodity (#630,
  Amr). Empty, the routes cover them all; typed, those whose name holds it,
  sorted the same way;
- **I'm at**, **Ship** and **Wallet**: where the player is (any UEX trade
  terminal), their ship (its hold and largest cargo box) and their aUEC.
  The player sets them here. ``set_telemetry`` fills them from the game's
  telemetry instead, marked "telemetry", once a reader hands values over;
- **Affordable Hold** / **Full Hold**: a route's profit for the SCU the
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
  each commodity's cheapest buy and best sell, A to Z with the sort greyed
  (``uex_commodities.best_prices``), or, for one commodity, its whole Buy at
  and Sell at lists;
- where the prices come from, and **Refresh**.

The maths is ``src/utils/uex_commodities.py``. Distances come one pair at a
time from UEX: the section asks for the ones it shows through
``distances_wanted`` and MainWindow hands them back with ``set_distances``.
Like the rest of the drawer, only its search boxes take the keyboard (#523):
everything else is ``NoFocus`` and works by mouse.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Callable, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIntValidator
from PyQt6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QPushButton,
    QSizePolicy,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.gui.sco_landscape import Lines, Room, Strip, search_room
from src.gui.sco_scale import DrawerTree, Panes, StripBox, keep_sizes
from src.utils import uex_commodities as uc
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.uex_shops import UEX_SITE
from src.gui.combo_box import NarrowComboBox
from src.gui.wrap_layout import WrapLayout

# How long the commodity filter waits after a key before it filters.
FILTER_DELAY_MS = 250
# How tall a picker's list of matches may get.
PICKER_LIST_HEIGHT = 120
# In a short panel the list gives its room up first, down to its header: by
# itself it would keep more, and the boxes over it would pay for that.
LIST_LEAST_HEIGHT = 23
# The mark after a place in another star system than where you are.
OTHER_SYSTEM_MARK = "⤳"
# Shown for a distance not known (yet).
NO_DISTANCE = "–"
# Columns of the tree.
COL_PLACE, COL_PRICE, COL_TRIP, COL_ROUTE = 0, 1, 2, 3
COLUMN_KEYS = ("place", "price", "trip", "route")
# The column each sort orders by, and the arrow its header gets.
SORTED_COLUMN = {uc.SORT_PRICE: (COL_PRICE, "▼"), uc.SORT_NEAREST: (COL_TRIP, "▲"),
                 uc.SORT_ROUTE: (COL_ROUTE, "▲")}
# The wallet box takes up to this many aUEC.
WALLET_MAX = 2_000_000_000


def _no_focus(*widgets: QWidget) -> None:
    for widget in widgets:
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def _aUEC(value: float) -> str:  # noqa: N802 (the unit's own spelling)
    return f"{value:,.0f}"


def _gm(value: Optional[float]) -> str:
    if value is None:
        return NO_DISTANCE
    return f"{value:,.0f}" if value >= 10 or value == 0 else f"{value:,.1f}"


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
        self._here.picked.connect(lambda text: self._set("here", text))
        self._ship = DrawerPicker(self._search_ships)
        self._ship.picked.connect(lambda text: self._set("ship", text))

        self._wallet = DrawerSearch()
        self._wallet.setValidator(QIntValidator(0, WALLET_MAX, self._wallet))
        self._wallet.textChanged.connect(self._on_wallet)
        # Says the game's telemetry is not coming in, so the three fields
        # below are the player's own; hidden once any value comes from it.
        self._no_telemetry = QLabel()
        self._no_telemetry.setProperty("role", "secondary")
        self._no_telemetry.setWordWrap(True)
        self._labels = {key: QLabel() for key in ("here", "ship", "wallet")}
        self._tags = {key: QLabel() for key in ("here", "ship", "wallet")}
        for tag in self._tags.values():
            tag.setProperty("role", "secondary")
            tag.hide()
        form = QGridLayout()
        form.setHorizontalSpacing(6)
        form.setVerticalSpacing(3)
        for row, (key, widget) in enumerate((("here", self._here), ("ship", self._ship),
                                             ("wallet", self._wallet))):
            self._labels[key].setProperty("role", "secondary")
            form.addWidget(self._labels[key], row, 0, Qt.AlignmentFlag.AlignTop)
            form.addWidget(widget, row, 1)
            form.addWidget(self._tags[key], row, 2, Qt.AlignmentFlag.AlignTop)
        form.setColumnStretch(1, 1)

        self._view_buttons = {mode: self._toggle(lambda _c, m=mode: self._set("view", m))
                              for mode in uc.VIEW_MODES}
        self._hold_buttons = {mode: self._toggle(lambda _c, m=mode: self._set("hold", m))
                              for mode in uc.HOLD_MODES}
        self._sort_buttons = {mode: self._toggle(lambda _c, m=mode: self._set("sort", m))
                              for mode in uc.SORT_MODES}
        self._system = self._combo(lambda: self._set("system", self._system.currentData() or ""))
        self._place = self._combo(lambda: self._set("place", self._place.currentData()))
        self._stock = self._combo(lambda: self._set("stock", self._stock.currentData()))
        view_row = QHBoxLayout()
        self._view_label = QLabel()
        self._view_label.setProperty("role", "secondary")
        view_row.addWidget(self._view_label)
        for btn in self._view_buttons.values():
            view_row.addWidget(btn, 1)
        hold_row = QHBoxLayout()
        for btn in self._hold_buttons.values():
            hold_row.addWidget(btn, 1)
        # The third goes under the first two in a language they do not fit in.
        filter_row = WrapLayout(gap=None, line_gap=None)
        for combo in (self._system, self._place, self._stock):
            filter_row.addWidget(combo)
        sort_row = QHBoxLayout()
        self._sort_label = QLabel()
        self._sort_label.setProperty("role", "secondary")
        sort_row.addWidget(self._sort_label)
        for btn in self._sort_buttons.values():
            sort_row.addWidget(btn, 1)

        self.tree = DrawerTree()
        self.tree.setColumnCount(len(COLUMN_KEYS))
        self.tree.setWordWrap(True)
        self.tree.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        header = self.tree.header()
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
        self._refresh = QPushButton()
        self._refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh.clicked.connect(self._on_refresh)
        _no_focus(self._refresh)
        footer = QHBoxLayout()
        footer.addWidget(self._source, 1)
        footer.addWidget(self._refresh, 0, Qt.AlignmentFlag.AlignBottom)

        # Everything that says what the list shows, over it or, in a wide
        # window of its own, beside it.
        controls = QWidget()
        rows = StripBox(controls)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(5)
        rows.addWidget(self._commodity)
        rows.addLayout(view_row)
        rows.addWidget(self._no_telemetry)
        rows.addLayout(form)
        rows.addLayout(hold_row)
        rows.addLayout(filter_row)
        rows.addLayout(sort_row)
        rows.addWidget(self._note)

        layout = StripBox(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(5)
        self._panes = Panes(controls, self.tree, gap=5)
        layout.addWidget(self._panes, 1)
        layout.addLayout(footer)

        self._commodity.blockSignals(True)
        self._commodity.setText(self.state["commodity"])
        self._commodity.blockSignals(False)
        self._here.set_current(self.state["here"])
        self._ship.set_current(self.state["ship"])
        self._wallet.blockSignals(True)
        self._wallet.setText("" if self.state["wallet"] is None else str(self.state["wallet"]))
        self._wallet.blockSignals(False)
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
                   [self._view_label, *self._view_buttons.values()],
                   [*self._hold_buttons.values()],
                   [self._sort_label, *self._sort_buttons.values()], [self._no_telemetry],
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

    def _toggle(self, slot) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("scoPick")        # filled while it is the one picked
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        _no_focus(btn)
        return btn

    def _combo(self, slot) -> QComboBox:
        combo = NarrowComboBox()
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

    def _on_wallet(self, text: str) -> None:
        try:
            value = int(text) if text.strip() else None
        except ValueError:
            value = None
        self._set("wallet", value)

    def here(self) -> Optional[uc.Terminal]:
        label = self._telemetry["here"] or self.state["here"]
        return self.data.terminal_by_label(str(label)) if self.data and label else None

    def here_from_game(self) -> bool:
        """Where the player is comes from the game's telemetry, not I'm at."""
        return self._telemetry["here"] is not None

    def ship(self) -> Optional[uc.Ship]:
        name = self._telemetry["ship"] or self.state["ship"]
        return self.data.ship(str(name)) if self.data and name else None

    def wallet(self) -> Optional[int]:
        value = self._telemetry["wallet"]
        return int(value) if value is not None else self.state["wallet"]

    def filters(self) -> uc.Filters:
        return uc.Filters(self.state["system"], self.state["place"], self.state["stock"],
                          self.state["sort"])

    def set_telemetry(self, here: Optional[str] = None, ship: Optional[str] = None,
                      wallet: Optional[int] = None) -> None:
        """Values from the game's telemetry: where the player is (a UEX
        terminal's name), their ship and their aUEC. Each one given replaces
        the player's own choice, marked "telemetry", and None hands it back."""
        self._telemetry = {"here": here, "ship": ship, "wallet": wallet}
        for key, picker in (("here", self._here), ("ship", self._ship)):
            value = self._telemetry[key]
            picker.search.setReadOnly(value is not None)
            picker.set_current(str(value) if value is not None else self.state[key])
        self._wallet.setReadOnly(wallet is not None)
        self._wallet.blockSignals(True)
        shown = wallet if wallet is not None else self.state["wallet"]
        self._wallet.setText("" if shown is None else str(shown))
        self._wallet.blockSignals(False)
        for key, tag in self._tags.items():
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
        for mode, btn in self._sort_buttons.items():
            btn.setText(tr(f"sco.commodity_sort_{mode}"))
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

    def _all_prices(self) -> bool:
        """The Prices view over more than one commodity: one row each, A to
        Z, so the sort does not apply."""
        if self.state["view"] != uc.VIEW_PRICES or self.data is None:
            return False
        return len(self.data.matching_commodities(self.state["commodity"])) > 1

    def sorted_column(self) -> int:
        """The column the routes are ordered by: Trip sorts by profit until
        where you are is set. -1 where the lists run A to Z."""
        if self._all_prices():
            return -1
        sort = self.state["sort"]
        if sort == uc.SORT_NEAREST and self.here() is None:
            sort = uc.SORT_PRICE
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
        # Greyed where it changes nothing: the A to Z price lists.
        sortable = not self._all_prices()
        for btn in self._sort_buttons.values():
            btn.setEnabled(sortable)
        self._sort_label.setEnabled(sortable)
        for mode, btn in self._hold_buttons.items():
            btn.setChecked(self.state["hold"] == mode)
        for mode, btn in self._sort_buttons.items():
            btn.setChecked(self.state["sort"] == mode)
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

    def _render_prices(self, data: uc.CommodityData, cids: list[int], one: Optional[int],
                       here: Optional[uc.Terminal], ship: Optional[uc.Ship],
                       filters: uc.Filters) -> None:
        """The Prices view: one commodity's whole Buy at and Sell at lists,
        or, over many, each one's cheapest buy and best sell, A to Z."""
        here_id = here.id if here else None
        self._show_note(tr("sco.commodity_no_here") if here is None else "")
        if one is not None:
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
        best_buy = uc.best_prices(data, cids, filters, ship, buying=True)
        best_sell = uc.best_prices(data, cids, filters, ship, buying=False)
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
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for column in (COL_PRICE, COL_TRIP, COL_ROUTE):
            item.setTextAlignment(column, right)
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
        return self._row(place, _aUEC(row.value), _gm(gm), "", tip)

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
        return self._row(place, "+" + _aUEC(route.profit), _gm(trip), _gm(run), tip)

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
