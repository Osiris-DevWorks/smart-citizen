"""The SCO drawer's Commodity section (3.1.0, #630): where to buy and sell a
commodity, and the best trade routes, from UEX's player-reported prices.

From the top:

- the commodity: every traded commodity is listed with a click on the box
  (or narrowed by typing), and with none picked the routes cover all of
  them (#630, Amr: nothing has to be typed);
- **I'm at**, **Ship** and **Wallet**: where the player is (any UEX trade
  terminal), their ship (its hold and largest cargo box) and their aUEC.
  The player sets them here. ``set_telemetry`` fills them from the game's
  telemetry instead, marked "telemetry", once a reader hands values over;
- **Affordable Hold** / **Full Hold**: a route's profit for the SCU the
  wallet pays for and the ship carries, or for a full hold;
- filters (star system, station or ground, stock that fills the hold) and
  the sort (best price, or nearest to where the player is);
- one tree: Best routes, Buy at and Sell at, each with the price and the
  distance in Gm. A row's tooltip has the rest (prices, stock, report age).
  With no commodity picked it holds the best routes of every commodity,
  each named, since Buy at and Sell at need one;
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

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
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
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.utils import uex_commodities as uc
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.uex_shops import UEX_SITE

# How tall a picker's list of matches may get.
PICKER_LIST_HEIGHT = 120
# The mark after a place in another star system than where you are.
OTHER_SYSTEM_MARK = "⤳"
# Shown for a distance not known (yet).
NO_DISTANCE = "–"
# Columns of the tree.
COL_PLACE, COL_PRICE, COL_DISTANCE = 0, 1, 2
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
    the box is emptied. With *browse*, a click on the box lists everything
    it offers, so nothing has to be typed (a second click hides the list)."""

    picked = pyqtSignal(str)

    def __init__(self, source: Callable[[str], list[str]], parent=None,
                 browse: Optional[Callable[[], list[str]]] = None):
        super().__init__(parent)
        from src.gui.sco_overlay import DrawerSearch  # the drawer's own search box

        self._source = source
        self._browse = browse
        self.current = ""
        self.search = DrawerSearch(self)
        self.search.installEventFilter(self)
        self.search.textChanged.connect(self._on_text)
        self.search.returnPressed.connect(self._pick_first)
        self.matches = QListWidget(self)
        self.matches.setMaximumHeight(PICKER_LIST_HEIGHT)
        self.matches.itemClicked.connect(lambda item: self.pick(item.text()))
        self.matches.hide()
        _no_focus(self.matches)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.search)
        layout.addWidget(self.matches)

    def eventFilter(self, obj, event):  # noqa: N802 (Qt's name)
        if (obj is self.search and self._browse is not None
                and event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and not self.search.isReadOnly()):
            self.toggle_browse()
        return super().eventFilter(obj, event)

    def toggle_browse(self) -> None:
        """List everything the picker offers, or hide the list when it shows."""
        if self.matches.isVisible() or self._browse is None:
            self.matches.hide()
            return
        self.matches.clear()
        self.matches.addItems(self._browse())
        self.matches.setVisible(self.matches.count() > 0)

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
        if self.matches.isVisible() and self.matches.count():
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
    the terminal pairs whose distance the lists need."""

    refresh_requested = pyqtSignal(bool)
    distances_wanted = pyqtSignal(object)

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
        }

        self._commodity = DrawerPicker(self._search_commodities, browse=self._all_commodities)
        self._commodity.picked.connect(self._on_commodity)
        self._here = DrawerPicker(self._search_terminals)
        self._here.picked.connect(lambda text: self._set("here", text))
        self._ship = DrawerPicker(self._search_ships)
        self._ship.picked.connect(lambda text: self._set("ship", text))
        from src.gui.sco_overlay import DrawerSearch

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

        self._hold_buttons = {mode: self._toggle(lambda _c, m=mode: self._set("hold", m))
                              for mode in uc.HOLD_MODES}
        self._sort_buttons = {mode: self._toggle(lambda _c, m=mode: self._set("sort", m))
                              for mode in uc.SORT_MODES}
        self._system = self._combo(lambda: self._set("system", self._system.currentData() or ""))
        self._place = self._combo(lambda: self._set("place", self._place.currentData()))
        self._stock = self._combo(lambda: self._set("stock", self._stock.currentData()))
        hold_row = QHBoxLayout()
        for btn in self._hold_buttons.values():
            hold_row.addWidget(btn, 1)
        filter_row = QHBoxLayout()
        for combo in (self._system, self._place, self._stock):
            filter_row.addWidget(combo, 1)
        sort_row = QHBoxLayout()
        self._sort_label = QLabel()
        self._sort_label.setProperty("role", "secondary")
        sort_row.addWidget(self._sort_label)
        for btn in self._sort_buttons.values():
            sort_row.addWidget(btn, 1)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setWordWrap(True)
        self.tree.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_PLACE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_PRICE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_DISTANCE, QHeaderView.ResizeMode.ResizeToContents)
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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self._commodity)
        layout.addWidget(self._no_telemetry)
        layout.addLayout(form)
        layout.addLayout(hold_row)
        layout.addLayout(filter_row)
        layout.addLayout(sort_row)
        layout.addWidget(self._note)
        layout.addWidget(self.tree, 1)
        layout.addLayout(footer)

        self._commodity.set_current(self.state["commodity"])
        self._here.set_current(self.state["here"])
        self._ship.set_current(self.state["ship"])
        self._wallet.blockSignals(True)
        self._wallet.setText("" if self.state["wallet"] is None else str(self.state["wallet"]))
        self._wallet.blockSignals(False)
        self.retranslate_ui()

    def _on_refresh(self) -> None:
        # Distances that failed earlier may be asked for again.
        self._asked.clear()
        self.refresh_requested.emit(True)
        self.render()

    # --- building blocks ----------------------------------------------------

    def _toggle(self, slot) -> QPushButton:
        btn = QPushButton()
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        _no_focus(btn)
        return btn

    def _combo(self, slot) -> QComboBox:
        combo = QComboBox()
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

    def _search_commodities(self, text: str) -> list[str]:
        return self.data.search_commodities(text) if self.data else []

    def _all_commodities(self) -> list[str]:
        """The browse list: All commodities first, then every traded one."""
        names = self.data.traded_commodities() if self.data else []
        return [tr("sco.commodity_all")] + names if names else []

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

    def _on_commodity(self, text: str) -> None:
        if text == tr("sco.commodity_all"):
            # Back to every commodity: an empty box says so.
            self._commodity.set_current("")
            text = ""
        self._set("commodity", text)

    def _on_wallet(self, text: str) -> None:
        try:
            value = int(text) if text.strip() else None
        except ValueError:
            value = None
        self._set("wallet", value)

    def here(self) -> Optional[uc.Terminal]:
        label = self._telemetry["here"] or self.state["here"]
        return self.data.terminal_by_label(str(label)) if self.data and label else None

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

    # --- texts --------------------------------------------------------------

    def retranslate_ui(self) -> None:
        self._commodity.search.setPlaceholderText(tr("sco.commodity_search_placeholder"))
        self._here.search.setPlaceholderText(tr("sco.commodity_here_placeholder"))
        self._ship.search.setPlaceholderText(tr("sco.commodity_ship_placeholder"))
        self._wallet.setPlaceholderText(tr("sco.commodity_wallet_placeholder"))
        for key, label in self._labels.items():
            label.setText(tr(f"sco.commodity_{key}"))
        self._no_telemetry.setText(tr("sco.commodity_no_telemetry"))
        for tag in self._tags.values():
            tag.setText(tr("sco.commodity_telemetry"))
            tag.setToolTip(tr("sco.commodity_telemetry_tip"))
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
        self.tree.setHeaderLabels([tr("sco.commodity_col_place"), tr("sco.commodity_col_price"),
                                   tr("sco.commodity_col_distance")])
        self._refresh.setText(tr("sco.commodity_refresh"))
        self._refresh.setToolTip(tr("sco.commodity_refresh_tip"))
        self.render()

    def _sync_buttons(self) -> None:
        for mode, btn in self._hold_buttons.items():
            btn.setChecked(self.state["hold"] == mode)
        for mode, btn in self._sort_buttons.items():
            btn.setChecked(self.state["sort"] == mode)
        self._sort_buttons[uc.SORT_NEAREST].setToolTip(
            "" if self.here() else tr("sco.commodity_sort_nearest_tip"))

    # --- the lists ----------------------------------------------------------

    def render(self) -> None:
        self._sync_buttons()
        self._render_source()
        self.tree.clear()
        data = self.data
        if data is None:
            self._note.setText("")
            self._note.hide()
            return
        every = not self.state["commodity"]
        cid = None if every else data.commodity_id(self.state["commodity"])
        if cid is None and not every:
            self._message(tr("sco.commodity_unknown"))
            self._show_note("")
            return
        here, ship, wallet, filters = self.here(), self.ship(), self.wallet(), self.filters()
        here_id = here.id if here else None
        hold = self.state["hold"]
        # No commodity picked: the best routes of every commodity (#630).
        trade = uc.routes(data, cid, filters, ship, hold, wallet, here_id, self.distances)
        buy = [] if every else uc.buy_listings(data, cid, filters, ship, here_id, self.distances)
        sell = [] if every else uc.sell_listings(data, cid, filters, ship, here_id,
                                                 self.distances)
        self._ask(uc.wanted_distances(here_id, buy, sell, trade)
                  | uc.nearest_candidates(data, cid, filters, ship, hold, wallet, here_id))
        notes = [tr("sco.commodity_start")] if every else []
        if hold == uc.HOLD_AFFORDABLE and ship is not None and wallet is None:
            notes.append(tr("sco.commodity_no_wallet"))
        if here is None:
            notes.append(tr("sco.commodity_no_here"))
        self._show_note(" ".join(notes))

        scu = trade[0].scu if trade else (ship.scu if ship else None)
        key = "sco.commodity_all_routes" if every else "sco.commodity_routes"
        title = (tr(f"{key}_per_scu") if ship is None
                 else tr(key, scu=ship.scu if hold == uc.HOLD_FULL or scu is None else scu))
        self._group(title, [self._route_item(r, here, named=every) for r in trade])
        if every:
            return
        nearest = filters.sort == uc.SORT_NEAREST and here is not None
        self._group(tr("sco.commodity_buy_nearest" if nearest else "sco.commodity_buy"),
                    [self._listing_item(row, here, buying=True) for row in buy])
        self._group(tr("sco.commodity_sell_nearest" if nearest else "sco.commodity_sell"),
                    [self._listing_item(row, here, buying=False) for row in sell])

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

    def _row(self, place: str, price: str, gm: Optional[float], tooltip: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([place, price, _gm(gm)])
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        item.setTextAlignment(COL_PRICE, right)
        item.setTextAlignment(COL_DISTANCE, right)
        for column in range(3):
            item.setToolTip(column, tooltip)
        return item

    def _listing_item(self, row: uc.Listing, here: Optional[uc.Terminal], *,
                      buying: bool) -> QTreeWidgetItem:
        key = "sco.commodity_buy_tip" if buying else "sco.commodity_sell_tip"
        tip = tr(key, where=where(row.terminal), price=_aUEC(row.value),
                 scu=f"{row.price.stock if buying else row.price.demand:,}",
                 age=report_age(row.price.reported))
        gm = self._from_here(row.terminal, here)
        if here is not None and row.terminal.system != here.system:
            tip += "\n" + tr("sco.commodity_other_system", system=row.terminal.system)
        return self._row(self._place_text(row.terminal, here), _aUEC(row.value), gm, tip)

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
        trip = self.distances.get(uc.pair(route.origin.id, route.destination.id))
        return self._row(place, "+" + _aUEC(route.profit), trip, tip)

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
