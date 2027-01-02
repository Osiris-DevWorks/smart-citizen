"""Commodity prices and trade routes, from UEX, for the SCO drawer's Commodity tab (4.0.0).

Like shop stock (``uex_shops.py``), commodity prices are not in the game
files: CIG serves them from its own servers. UEX (uexcorp.space) collects
them from player reports and serves them through a free API that needs no
key:

- ``commodities_prices_all``: every commodity at every trade terminal, with
  its buy and sell price, the SCU in stock and the SCU wanted, the cargo box
  sizes the terminal loads and when it was last reported.
- ``terminals?type=commodity``: where each trade terminal is (station, city
  or outpost, planet or moon, star system) and whether it is in LIVE.
- ``vehicles``: each ship's cargo hold (SCU) and the box sizes it carries.

Those three are fetched at most once per ``MAX_AGE_S`` (Amr: an hour, as
stock moves fast) and kept, trimmed, in one JSON file in the channel cache
(``COMMODITY_CACHE_FILE``). A fetch that fails keeps the old file, however
old, so the tab still works offline.

Distances come one pair at a time from ``terminals_distances`` (UEX has no
coordinates and no "everything from here" call). The tab asks only for the
pairs it shows, and every answer is kept in ``DISTANCE_CACHE_FILE`` for
``DISTANCE_MAX_AGE_S``, since places only move with a game patch.

Nothing about the player is sent: plain GET requests with the app's name and
version, and two terminal ids for a distance. Stdlib only, no Qt: the
workers run the fetches off the GUI thread and the tests use a fake opener.
"""
from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from src.utils.atomic_io import atomic_write_text, read_bytes_retrying
from src.utils.uex_shops import (
    UEX_API, LoadStopped, Opener, _fetch_list, pair, place_key, stoppable,
)

logger = logging.getLogger(__name__)

PRICES_URL = f"{UEX_API}/commodities_prices_all"
TERMINALS_URL = f"{UEX_API}/terminals?type=commodity"
VEHICLES_URL = f"{UEX_API}/vehicles"
DISTANCE_URL = (f"{UEX_API}/terminals_distances"
                "?id_terminal_origin={a}&id_terminal_destination={b}")
COMMODITY_CACHE_FILE = "uex_commodities.json"
DISTANCE_CACHE_FILE = "uex_distances.json"
CACHE_VERSION = 1
# Prices and stock move fast, so they are kept an hour (Amr's pick).
MAX_AGE_S = 60 * 60
# A distance only changes with a game patch.
DISTANCE_MAX_AGE_S = 30 * 24 * 60 * 60
# How many distances one worker run asks UEX for (the API allows 120 a
# minute; a search shows at most about 3 x LIST_LIMIT).
DISTANCE_BATCH_LIMIT = 60
# Rows each list shows.
LIST_LIMIT = 8
# How many of the best-priced places or routes a distance sort (Trip or
# Route) looks at before sorting by distance (each needs its distance asked
# once).
NEAREST_POOL = 20
# How many commodity names one search lists.
SEARCH_LIMIT = 20

HOLD_AFFORDABLE = "affordable"
HOLD_FULL = "full"
HOLD_MODES = (HOLD_AFFORDABLE, HOLD_FULL)
PLACE_ANY = "any"
PLACE_STATION = "station"
PLACE_GROUND = "ground"
PLACE_FILTERS = (PLACE_ANY, PLACE_STATION, PLACE_GROUND)
STOCK_ANY = "any"
STOCK_HOLD = "hold"
STOCK_FILTERS = (STOCK_ANY, STOCK_HOLD)
# The sorts: by price (routes by profit); by the whole trip, from where you
# are to the start plus the run (Buy at and Sell at: nearest to you); and
# by the run alone, buy terminal to sell terminal (Buy at and Sell at:
# nearest to you too). "nearest" keeps its old saved value.
SORT_PRICE = "price"
SORT_NEAREST = "nearest"
SORT_ROUTE = "route"
SORT_MODES = (SORT_PRICE, SORT_NEAREST, SORT_ROUTE)
SORT_BY_DISTANCE = (SORT_NEAREST, SORT_ROUTE)
# The Prices view's own: A to Z by commodity, or by price or distance from you.
# A price has one place, so it has no profit and no run to sort by.
SORT_NAME = "name"
PRICES_SORTS = (SORT_NAME, SORT_PRICE, SORT_NEAREST)
# What the tab lists: the trade routes, or plain prices (where to buy and
# sell each commodity, Amr 2026-12-19).
VIEW_ROUTES = "routes"
VIEW_PRICES = "prices"
VIEW_MODES = (VIEW_ROUTES, VIEW_PRICES)


@dataclass(frozen=True)
class Terminal:
    """One trade terminal and where it is."""
    id: int
    name: str        # "TDD Area 18": UEX's short name for the terminal
    place: str       # "Area 18": the city, station or outpost
    body: str        # "ArcCorp": the planet or moon, "" in open space
    system: str      # "Stanton"
    station: bool    # a space station (else on the ground)

    def label(self) -> str:
        """How the tab names a place you can be at: the terminal, then its body."""
        if self.body and self.body not in self.name:
            return f"{self.name} ({self.body})"
        return self.name


@dataclass(frozen=True)
class Price:
    """A commodity at one terminal. A price of 0 means the terminal does
    not buy (``sell``) or sell (``buy``) it."""
    terminal: int
    buy: float        # what the player pays, aUEC per SCU
    sell: float       # what the player gets, aUEC per SCU
    stock: int        # SCU the terminal has to sell
    demand: int       # SCU the terminal will take
    boxes: tuple[int, ...]   # cargo box sizes it loads, SCU
    reported: int     # Unix time of the last report (0: unknown)


@dataclass(frozen=True)
class Ship:
    name: str
    scu: int
    max_box: int      # the largest box it carries, 0 when unknown


@dataclass
class CommodityData:
    """What the tab searches: commodities, terminals, prices and ships."""
    fetched_at: float = 0.0
    commodities: dict[int, str] = field(default_factory=dict)
    terminals: dict[int, Terminal] = field(default_factory=dict)
    prices: dict[int, list[Price]] = field(default_factory=dict)
    ships: dict[str, Ship] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not self.prices

    def systems(self) -> list[str]:
        return sorted({t.system for t in self.terminals.values() if t.system})

    def matching_commodities(self, keyword: str) -> list[int]:
        """The traded commodities whose name holds *keyword* (any case), all
        of them for an empty one: the tab's search box is a keyword filter
        over every commodity (#630, Amr). A commodity whose whole name it is
        comes alone, so Gold shows Gold's prices though Gold (Ore) holds it
        too."""
        folded = keyword.strip().casefold()
        found = [cid for cid in self.prices
                 if folded in self.commodities.get(cid, "").casefold()]
        exact = [cid for cid in found
                 if self.commodities.get(cid, "").casefold() == folded]
        return exact if folded and exact else found

    def terminal_by_label(self, label: str) -> Optional[Terminal]:
        folded = label.strip().casefold()
        for terminal in self.terminals.values():
            if folded in (terminal.label().casefold(), terminal.name.casefold()):
                return terminal
        return None

    def terminal_at(self, places) -> Optional[Terminal]:
        """The terminal where the player is, from the game's location (its
        names, widest first: system, body, city, ...): the deepest name that
        is a terminal's place or name, by letters and digits alone (the game
        writes "Area18", UEX "Area 18"). A place with several terminals takes
        its trade terminal (TDD) first, then the lowest id. None when no
        name matches."""
        for place in reversed(tuple(places or ())):
            key = place_key(place)
            if not key:
                continue
            found = [terminal for terminal in self.terminals.values()
                     if key in (place_key(terminal.place), place_key(terminal.name))]
            if found:
                return min(found, key=lambda t: ("tdd" not in t.name.casefold(), t.id))
        return None

    def search_terminals(self, needle: str, limit: int = SEARCH_LIMIT) -> list[str]:
        """Places you can be at whose name, place, body or system holds *needle*."""
        needle = needle.strip().casefold()
        if not needle:
            return []
        found = []
        for terminal in self.terminals.values():
            words = " ".join((terminal.name, terminal.place, terminal.body, terminal.system))
            if needle in words.casefold():
                found.append(terminal.label())
        ranked = sorted(set(found),
                        key=lambda s: (not s.casefold().startswith(needle), s.casefold()))
        return ranked[:limit]

    def search_ships(self, needle: str, limit: int = SEARCH_LIMIT) -> list[str]:
        return _search(self.ships, needle, limit)

    def ship(self, name: str) -> Optional[Ship]:
        folded = name.strip().casefold()
        for ship_name, ship in self.ships.items():
            if ship_name.casefold() == folded:
                return ship
        return None


def _search(names: Iterable[str], needle: str, limit: int) -> list[str]:
    needle = needle.strip().casefold()
    if not needle:
        return []
    found = {n for n in names if needle in n.casefold()}
    return sorted(found, key=lambda s: (not s.casefold().startswith(needle), s.casefold()))[:limit]


def _boxes(text) -> tuple[int, ...]:
    sizes = []
    for part in str(text or "").split(","):
        try:
            size = int(float(part))
        except ValueError:
            continue
        if size > 0:
            sizes.append(size)
    return tuple(sorted(set(sizes)))


def _terminal(row: dict) -> Optional[Terminal]:
    try:
        tid = int(row["id"])
    except (KeyError, TypeError, ValueError):
        return None
    station = bool(row.get("space_station_name")) or bool(row.get("id_space_station"))
    place = (row.get("city_name") or row.get("space_station_name") or row.get("outpost_name")
             or row.get("displayname") or "").strip()
    name = (row.get("nickname") or row.get("displayname") or place or row.get("name") or "").strip()
    body = (row.get("moon_name") or row.get("planet_name") or "").strip()
    if not name:
        return None
    return Terminal(tid, name, place or name, body, (row.get("star_system_name") or "").strip(),
                    station)


def build_commodity_data(prices: list, terminals: list, vehicles: list,
                         fetched_at: float) -> CommodityData:
    """Keep what the tab shows from UEX's three answers: LIVE terminals,
    prices at them, and ships with a cargo hold."""
    data = CommodityData(fetched_at=fetched_at)
    for row in terminals:
        if row.get("is_available_live"):
            terminal = _terminal(row)
            if terminal is not None:
                data.terminals[terminal.id] = terminal
    for row in prices:
        try:
            cid, tid = int(row["id_commodity"]), int(row["id_terminal"])
            buy, sell = float(row.get("price_buy") or 0), float(row.get("price_sell") or 0)
            stock, demand = int(row.get("scu_buy") or 0), int(row.get("scu_sell") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        name = (row.get("commodity_name") or "").strip()
        if tid not in data.terminals or not name or (buy <= 0 and sell <= 0):
            continue
        data.commodities.setdefault(cid, name)
        reported = int(row.get("date_modified") or row.get("date_added") or 0)
        data.prices.setdefault(cid, []).append(
            Price(tid, buy, sell, stock, demand, _boxes(row.get("container_sizes")), reported))
    used = {p.terminal for rows in data.prices.values() for p in rows}
    data.terminals = {t: v for t, v in data.terminals.items() if t in used}
    for row in vehicles:
        try:
            scu = int(float(row.get("scu") or 0))
        except (TypeError, ValueError):
            continue
        name = (row.get("name_full") or row.get("name") or "").strip()
        if scu > 0 and name:
            boxes = _boxes(row.get("container_sizes"))
            data.ships[name] = Ship(name, scu, boxes[-1] if boxes else 0)
    return data


# --- cache ------------------------------------------------------------------

def _to_json(data: CommodityData) -> str:
    return json.dumps({
        "version": CACHE_VERSION,
        "fetched_at": data.fetched_at,
        "commodities": {str(k): v for k, v in data.commodities.items()},
        "terminals": [[t.id, t.name, t.place, t.body, t.system, int(t.station)]
                      for t in data.terminals.values()],
        "prices": {str(k): [[p.terminal, p.buy, p.sell, p.stock, p.demand, list(p.boxes),
                             p.reported]
                            for p in v] for k, v in data.prices.items()},
        "ships": [[s.name, s.scu, s.max_box] for s in data.ships.values()],
    }, ensure_ascii=False, separators=(",", ":"))


def read_cache(path: Path) -> Optional[CommodityData]:
    """The cached commodity data, or None when there is none or it can't be read."""
    try:
        raw = json.loads(read_bytes_retrying(path).decode("utf-8"))
        if raw.get("version") != CACHE_VERSION:
            return None
        return CommodityData(
            fetched_at=float(raw["fetched_at"]),
            commodities={int(k): v for k, v in raw["commodities"].items()},
            terminals={int(t[0]): Terminal(int(t[0]), t[1], t[2], t[3], t[4], bool(t[5]))
                       for t in raw["terminals"]},
            prices={int(k): [Price(int(p[0]), float(p[1]), float(p[2]), int(p[3]), int(p[4]),
                                   tuple(int(b) for b in p[5]), int(p[6])) for p in v]
                    for k, v in raw["prices"].items()},
            ships={s[0]: Ship(s[0], int(s[1]), int(s[2])) for s in raw["ships"]},
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        logger.warning(f"UEX commodity cache {path} could not be read ({e}), ignoring it")
        return None


def fetch_commodity_data(opener: Opener, now: Optional[float] = None) -> CommodityData:
    """Ask UEX for terminals, prices and ships. Raises on any failure."""
    terminals = _fetch_list(opener, TERMINALS_URL)
    prices = _fetch_list(opener, PRICES_URL)
    vehicles = _fetch_list(opener, VEHICLES_URL)
    return build_commodity_data(prices, terminals, vehicles, time.time() if now is None else now)


def load_commodity_data(cache_path: Path, opener: Opener, *, force: bool = False,
                        now: Optional[float] = None,
                        should_stop: Callable[[], bool] = lambda: False,
                        ) -> tuple[Optional[CommodityData], str]:
    """The data to show, and why it is that one, by ``uex_shops.load_shop_data``'s
    rule: a cache under ``MAX_AGE_S`` as it is (unless *force*), else UEX,
    else the old cache with the error, and *should_stop* as there."""
    now = time.time() if now is None else now
    cached = read_cache(cache_path)
    if cached is not None and not force and 0 <= now - cached.fetched_at < MAX_AGE_S:
        return cached, ""
    try:
        data = fetch_commodity_data(stoppable(opener, should_stop), now)
    except LoadStopped:
        return cached, ""
    except Exception as e:  # network, HTTP, JSON: all mean "use what we have"
        logger.warning(f"UEX commodity data could not be fetched ({e}); "
                       f"{'using the cache from before' if cached else 'no cache to fall back on'}")
        return cached, str(e) or type(e).__name__
    if data.is_empty():
        logger.warning("UEX sent no commodity prices; keeping the cache from before")
        return cached, "UEX sent no commodity prices"
    if should_stop():
        return cached, ""
    try:
        atomic_write_text(cache_path, _to_json(data))
    except OSError as e:
        logger.warning(f"UEX commodity cache {cache_path} could not be written ({e})")
    logger.info(f"UEX commodity data: {len(data.commodities)} commodities at "
                f"{len(data.terminals)} terminals, {len(data.ships)} ships")
    return data, ""


# --- distances --------------------------------------------------------------

def read_distances(path: Path,
                   now: Optional[float] = None) -> dict[tuple[int, int], Optional[float]]:
    """Known distances in Gm (None: UEX has none for that pair), fresher than
    ``DISTANCE_MAX_AGE_S``."""
    now = time.time() if now is None else now
    try:
        raw = json.loads(read_bytes_retrying(path).decode("utf-8"))
        rows = raw["pairs"] if raw.get("version") == CACHE_VERSION else []
        return {pair(int(a), int(b)): (None if gm is None else float(gm))
                for a, b, gm, at in rows if 0 <= now - float(at) < DISTANCE_MAX_AGE_S}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.warning(f"UEX distance cache {path} could not be read ({e}), ignoring it")
        return {}


def fetch_distance(opener: Opener, a: int, b: int) -> Optional[float]:
    """UEX's distance between two terminals in Gm, None when it has none.
    Raises on a network or HTTP failure."""
    answer = json.loads(opener(DISTANCE_URL.format(a=a, b=b)).decode("utf-8"))
    if not isinstance(answer, dict) or answer.get("status") != "ok":
        status = answer.get("status") if isinstance(answer, dict) else type(answer).__name__
        raise ValueError(f"UEX answered a distance with status {status!r}")
    data = answer.get("data")
    try:
        gm = float(data.get("distance")) if isinstance(data, dict) else None
    except (TypeError, ValueError):
        gm = None
    return gm if gm is not None and math.isfinite(gm) and gm >= 0 else None


def update_distances(path: Path, opener: Opener, wanted: Iterable[tuple[int, int]], *,
                     now: Optional[float] = None,
                     should_stop=lambda: False) -> tuple[dict, str]:
    """Ask UEX for the *wanted* pairs the cache lacks (at most
    ``DISTANCE_BATCH_LIMIT``), save them, and return every known distance
    and the first error ("" when none)."""
    now = time.time() if now is None else now
    known = read_distances(path, now)
    stamps: dict[tuple[int, int], float] = {}
    try:
        raw = json.loads(read_bytes_retrying(path).decode("utf-8"))
        if raw.get("version") == CACHE_VERSION:
            for a, b, _gm, at in raw["pairs"]:
                stamps[pair(int(a), int(b))] = float(at)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    missing = [p for p in dict.fromkeys(pair(*w) for w in wanted)
               if p[0] != p[1] and p not in known]
    error = ""
    asked = 0
    for a, b in missing[:DISTANCE_BATCH_LIMIT]:
        if should_stop():
            break
        try:
            known[(a, b)] = fetch_distance(opener, a, b)
        except Exception as e:  # keep what was found; the rest is asked next time
            error = str(e) or type(e).__name__
            logger.warning(f"UEX distance {a}-{b} could not be fetched ({error})")
            break
        stamps[(a, b)] = now
        asked += 1
    if asked:
        rows = [[a, b, known[(a, b)], stamps.get((a, b), now)] for a, b in known]
        try:
            atomic_write_text(path, json.dumps({"version": CACHE_VERSION, "pairs": rows},
                                               separators=(",", ":")))
        except OSError as e:
            logger.warning(f"UEX distance cache {path} could not be written ({e})")
    return known, error


# --- what the tab lists -----------------------------------------------------

@dataclass(frozen=True)
class Filters:
    system: str = ""            # "" for every system
    place: str = PLACE_ANY
    stock: str = STOCK_ANY      # STOCK_HOLD: only places that can fill the hold
    sort: str = SORT_PRICE


@dataclass(frozen=True)
class Plan:
    """What a trade is sized for: the SCU to carry (None: per SCU, no ship
    set) and the ship's largest box (0: any)."""
    scu: Optional[int]
    max_box: int = 0


def plan_for(ship: Optional[Ship], hold: str, wallet: Optional[int], buy_price: float) -> Plan:
    """The SCU a trade is sized for. Full Hold: the whole hold. Affordable
    Hold: the hold, or what the wallet buys at *buy_price* when that is less
    (the whole hold while no wallet is set)."""
    if ship is None:
        return Plan(None)
    scu = ship.scu
    if hold == HOLD_AFFORDABLE and wallet is not None and buy_price > 0:
        scu = min(scu, int(wallet // buy_price))
    return Plan(max(0, scu), ship.max_box)


def fits_ship(price: Price, max_box: int) -> bool:
    """The terminal can load the ship: its smallest box is no bigger than the
    ship's largest (a ship of unknown boxes fits anywhere)."""
    return not max_box or not price.boxes or price.boxes[0] <= max_box


def _passes(data: CommodityData, price: Price, filters: Filters) -> bool:
    terminal = data.terminals.get(price.terminal)
    if terminal is None:
        return False
    if filters.system and terminal.system != filters.system:
        return False
    if filters.place == PLACE_STATION and not terminal.station:
        return False
    if filters.place == PLACE_GROUND and terminal.station:
        return False
    return True


@dataclass(frozen=True)
class Listing:
    """One row of the Buy at or Sell at list."""
    terminal: Terminal
    price: Price
    value: float              # the price per SCU this list is about


@dataclass(frozen=True)
class Route:
    """Buy at *origin*, sell at *destination*."""
    origin: Terminal
    destination: Terminal
    buy: Price
    sell: Price
    scu: Optional[int]        # what the profit is for (None: per SCU)
    commodity: str = ""       # the commodity's name

    @property
    def margin(self) -> float:
        return self.sell.sell - self.buy.buy

    @property
    def profit(self) -> float:
        return self.margin * (self.scu if self.scu is not None else 1)


def _distance(distances: dict, a: Optional[int], b: int) -> Optional[float]:
    if a is None:
        return None
    if a == b:
        return 0.0
    return distances.get(pair(a, b))


def buy_listings(data: CommodityData, cid: int, filters: Filters, ship: Optional[Ship],
                 here: Optional[int] = None, distances: Optional[dict] = None,
                 limit: int = LIST_LIMIT) -> list[Listing]:
    """Where to buy, cheapest first (or nearest first)."""
    return _listings(data, cid, filters, ship, here, distances or {}, limit, buying=True)


def sell_listings(data: CommodityData, cid: int, filters: Filters, ship: Optional[Ship],
                  here: Optional[int] = None, distances: Optional[dict] = None,
                  limit: int = LIST_LIMIT) -> list[Listing]:
    """Where to sell, best price first (or nearest first)."""
    return _listings(data, cid, filters, ship, here, distances or {}, limit, buying=False)


def best_prices(data: CommodityData, cids: Optional[Iterable[int]], filters: Filters,
                ship: Optional[Ship], here: Optional[int] = None,
                distances: Optional[dict] = None, *, buying: bool) -> list[tuple[str, Listing]]:
    """Each commodity's cheapest place to buy (or best place to sell), as
    (name, listing): the Prices view over many commodities. A to Z by name,
    or, as ``filters.sort`` has it, the best price first or the nearest to
    *here* first, a distance not known yet last."""
    by_price = Filters(filters.system, filters.place, filters.stock, SORT_PRICE)
    rows = []
    for cid in (data.prices if cids is None else cids):
        best = _listings(data, cid, by_price, ship, None, None, 1, buying=buying)
        if best:
            rows.append((data.commodities.get(cid, ""), best[0]))
    rows.sort(key=lambda row: row[0].casefold())
    if filters.sort == SORT_PRICE:
        rows.sort(key=lambda row: row[1].value if buying else -row[1].value)
    elif filters.sort == SORT_NEAREST and here is not None:
        rows.sort(key=lambda row: _nearest_key(
            _distance(distances or {}, here, row[1].terminal.id)))
    return rows


def _listings(data, cid, filters, ship, here, distances, limit, *, buying) -> list[Listing]:
    rows = []
    hold = ship.scu if ship is not None else 0
    for price in data.prices.get(cid, ()):
        value = price.buy if buying else price.sell
        if value <= 0 or not _passes(data, price, filters):
            continue
        if ship is not None and not fits_ship(price, ship.max_box):
            continue
        amount = price.stock if buying else price.demand
        if filters.stock == STOCK_HOLD and hold and amount < hold:
            continue
        rows.append(Listing(data.terminals[price.terminal], price, value))
    rows.sort(key=lambda r: (r.value if buying else -r.value, r.terminal.name))
    if filters.sort in SORT_BY_DISTANCE and here is not None:
        rows = rows[:NEAREST_POOL]
        rows.sort(key=lambda r: _nearest_key(_distance(distances, here, r.terminal.id)))
    return rows[:limit]


def _nearest_key(gm: Optional[float]) -> tuple[int, float]:
    return (0, gm) if gm is not None else (1, 0.0)


def route_length(route: "Route", distances: dict) -> Optional[float]:
    """Buy terminal to sell terminal, in Gm, or None while not known."""
    return _distance(distances, route.origin.id, route.destination.id)


def trip_length(route: "Route", here: Optional[int], distances: dict) -> Optional[float]:
    """From where you are to the buy terminal, then on to the sell terminal,
    in Gm, or None while either part is not known (or you are nowhere)."""
    to_start = _distance(distances, here, route.origin.id)
    run = route_length(route, distances)
    return None if to_start is None or run is None else to_start + run


def _sorts_routes_by_distance(filters: Filters, here: Optional[int]) -> bool:
    return filters.sort == SORT_ROUTE or (filters.sort == SORT_NEAREST and here is not None)


def routes(data: CommodityData, cids: Optional[Iterable[int]], filters: Filters,
           ship: Optional[Ship],
           hold: str = HOLD_FULL, wallet: Optional[int] = None,
           here: Optional[int] = None, distances: Optional[dict] = None,
           limit: int = LIST_LIMIT) -> list[Route]:
    """Buy-here-sell-there pairs, most profit first, or of the
    ``NEAREST_POOL`` most profitable the shortest whole trip first
    (``SORT_NEAREST``, with *here*) or the shortest run first
    (``SORT_ROUTE``); a distance not known yet sorts last. With a ship,
    each is sized by ``plan_for`` and also capped by what the origin has
    and the destination takes. *cids* names the commodities to pair up,
    None taking every traded one."""
    distances = distances or {}
    cids = list(data.prices) if cids is None else list(cids)
    by_distance = _sorts_routes_by_distance(filters, here)
    pool = NEAREST_POOL if by_distance else limit
    found = []
    for one in cids:
        # Only each commodity's best can make the list, so the sort below
        # stays small however many commodities there are.
        found.extend(_commodity_routes(data, one, filters, ship, hold, wallet)[:pool])
    found.sort(key=lambda r: (-r.profit, r.commodity, r.origin.name, r.destination.name))
    if by_distance:
        found = found[:NEAREST_POOL]
        if filters.sort == SORT_ROUTE:
            found.sort(key=lambda r: (_nearest_key(route_length(r, distances)), -r.profit))
        else:
            found.sort(key=lambda r: (_nearest_key(trip_length(r, here, distances)),
                                      _nearest_key(route_length(r, distances)), -r.profit))
    return found[:limit]


def _commodity_routes(data: CommodityData, cid: int, filters: Filters, ship: Optional[Ship],
                      hold: str, wallet: Optional[int]) -> list[Route]:
    """One commodity's routes, most profit first."""
    name = data.commodities.get(cid, "")
    buys = [p for p in data.prices.get(cid, ()) if p.buy > 0 and _passes(data, p, filters)]
    sells = [p for p in data.prices.get(cid, ()) if p.sell > 0 and _passes(data, p, filters)]
    found = []
    for buy in buys:
        if ship is not None and not fits_ship(buy, ship.max_box):
            continue
        plan = plan_for(ship, hold, wallet, buy.buy)
        for sell in sells:
            if sell.terminal == buy.terminal or sell.sell <= buy.buy:
                continue
            if ship is not None and not fits_ship(sell, ship.max_box):
                continue
            scu = plan.scu
            if scu is not None and filters.stock == STOCK_HOLD:
                if buy.stock < scu or sell.demand < scu:
                    continue
            if scu is not None and scu <= 0:
                continue
            found.append(Route(data.terminals[buy.terminal], data.terminals[sell.terminal],
                               buy, sell, scu, name))
    found.sort(key=lambda r: (-r.profit, r.origin.name, r.destination.name))
    return found


def wanted_distances(here: Optional[int], buy: list[Listing], sell: list[Listing],
                     trade: list[Route]) -> set[tuple[int, int]]:
    """The pairs the lists show a distance for: from where you are to each
    place, and each route's trip."""
    pairs = set()
    if here is not None:
        for row in (*buy, *sell):
            pairs.add(pair(here, row.terminal.id))
        for route in trade:
            pairs.add(pair(here, route.origin.id))
    for route in trade:
        pairs.add(pair(route.origin.id, route.destination.id))
    return {p for p in pairs if p[0] != p[1]}


def nearest_candidates(data: CommodityData, cids: Optional[Iterable[int]], filters: Filters,
                       ship: Optional[Ship], hold: str, wallet: Optional[int],
                       here: Optional[int]) -> set[tuple[int, int]]:
    """The pairs a distance sort (Trip or Route) needs before it can sort:
    from where you are to each place in the pools it sorts, and each pooled
    route's run. Buy at and Sell at show only for one commodity, so only
    then are their places asked for."""
    if filters.sort not in SORT_BY_DISTANCE or (filters.sort == SORT_NEAREST and here is None):
        return set()
    cids = list(data.prices) if cids is None else list(cids)
    price_first = Filters(filters.system, filters.place, filters.stock, SORT_PRICE)
    one = cids[0] if len(cids) == 1 else None
    buy = [] if one is None else buy_listings(data, one, price_first, ship, limit=NEAREST_POOL)
    sell = [] if one is None else sell_listings(data, one, price_first, ship, limit=NEAREST_POOL)
    trade = routes(data, cids, price_first, ship, hold, wallet, limit=NEAREST_POOL)
    return wanted_distances(here, buy, sell, trade)
