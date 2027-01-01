"""Where items and ships are sold in game, from UEX, for the SCO drawer's
Item Finder (4.0.0; ships and rentals, #633).

The game files no longer hold shop stock: CIG serves it from its own
servers, so Data.p4k has nothing to read. UEX (uexcorp.space) collects it
from player reports and serves it through a free API that needs no key:

- ``items_prices_all``: every item at every shop terminal, with its last
  reported buy price (about 24,000 rows, 6 MB).
- ``terminals?type=item``: where each shop terminal is (shop, city or
  station, planet or moon, star system) and whether it is in the LIVE game.
- ``vehicles_purchases_prices_all`` and ``vehicles_rentals_prices_all``:
  every ship at every showroom and rental desk, with its price (a rental is
  UEX's one-day price), and ``terminals?type=vehicle_buy`` /
  ``vehicle_rent`` for where those are (#633).
- ``marketplace_prices_averages_all``: what players ask for each item on
  UEX's player marketplace, averaged per crafted quality tier, with how
  many listings are live (#765). This covers parts no shop sells too.

All are fetched at most once per ``MAX_AGE_S`` (UEX itself caches them for
12 hours) and only what the finder shows is kept, in one small JSON file
in the channel cache (``SHOP_CACHE_FILE``). A fetch that fails falls back to
that file, however old, so the finder still works offline. Nothing about
the player is sent: plain GET requests with the app's name and version.

With a Nearest sort (#652) the finder orders an item's shops by distance
from where the player is (``Here``, ``nearest_first``), with the
terminal-to-terminal distances the Commodity tab already asks UEX for
(``uex_commodities.update_distances``): item terminals share one id space
with the trade terminals, so either kind can be where the player is.

Stdlib only, no Qt: ``workers.UexShopDataWorker`` runs ``load_shop_data``
off the GUI thread, and the tests run it with a fake opener.
"""
from __future__ import annotations

import gzip
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence, Union
from urllib.parse import quote
from urllib.request import Request, urlopen

from src.utils.atomic_io import atomic_write_text, read_bytes_retrying

logger = logging.getLogger(__name__)

UEX_API = "https://api.uexcorp.uk/2.0"
PRICES_URL = f"{UEX_API}/items_prices_all"
TERMINALS_URL = f"{UEX_API}/terminals?type=item"
SHIP_BUY_URL = f"{UEX_API}/vehicles_purchases_prices_all"
SHIP_BUY_TERMINALS_URL = f"{UEX_API}/terminals?type=vehicle_buy"
SHIP_RENT_URL = f"{UEX_API}/vehicles_rentals_prices_all"
SHIP_RENT_TERMINALS_URL = f"{UEX_API}/terminals?type=vehicle_rent"
MARKET_URL = f"{UEX_API}/marketplace_prices_averages_all"
# Where the finder sends a player who wants more than it shows.
UEX_SITE = "uexcorp.space"
SHOP_CACHE_FILE = "uex_shops.json"
CACHE_VERSION = 3   # 2: ships and rentals (#633); 3: player market (#765)
# UEX refreshes these every 12 hours, so fetching more often gains nothing.
MAX_AGE_S = 12 * 60 * 60
# After a load, how long the app waits before it tries UEX again (offline,
# every overlay option change would otherwise ask).
UEX_RETRY_S = 10 * 60
REQUEST_TIMEOUT_S = 20
# Where "Find on UEX" sends a player: UEX's marketplace, searched for the item.
UEX_MARKET_SEARCH = "https://uexcorp.space/marketplace/home/?search={name}&type=item"
# How many items one search lists; typing more narrows it.
MATCH_LIMIT = 50

Opener = Callable[[str], bytes]


def place_key(name: str) -> str:
    """A place's name by its letters and digits, case folded (the game
    writes "Area18", UEX "Area 18")."""
    return "".join(ch for ch in (name or "").casefold() if ch.isalnum())


def pair(a: int, b: int) -> tuple[int, int]:
    """A distance's key: the two terminal ids, smaller first (A to B is B to A)."""
    return (a, b) if a <= b else (b, a)


@dataclass(frozen=True)
class ShopLocation:
    """One shop that sells an item, and where it is."""
    shop: str        # "Casaba Outlet"
    place: str       # "Area 18": a city, station or outpost
    body: str        # "ArcCorp": the planet or moon, "" in open space
    system: str      # "Stanton"
    price: float     # last reported price, aUEC (a rental's is for one day)
    reported: int    # when that price was reported, Unix time (0: unknown)
    rent: bool = False   # a ship rental desk, not a shop or showroom
    terminal: int = 0    # UEX's terminal id, for its distance from the player (#652)


@dataclass(frozen=True)
class Here:
    """Where the player is, for the Nearest sort (#652): a UEX terminal (an
    item shop's or a trade terminal's) and its place."""
    terminal: int
    label: str       # "Area 18 (ArcCorp)": how the finder names it
    place: str       # "Area 18": a shop here is at the same place
    system: str
    from_game: bool  # from the game's telemetry, else the Commodity tab's I'm at

    def is_at(self, loc: ShopLocation) -> bool:
        """The shop is at the player's own city, station or outpost."""
        return (loc.terminal == self.terminal
                or (bool(place_key(self.place)) and place_key(loc.place) == place_key(self.place)
                    and loc.system == self.system))


@dataclass(frozen=True)
class MarketTier:
    """What players ask for an item of one crafted quality tier on UEX's
    marketplace (#765)."""
    tier: int        # 0 for an item that is not crafted
    price: float     # average asking price, aUEC
    listings: int    # live listings; 0 means the price is UEX's 30-day average


@dataclass(frozen=True)
class ItemMatch:
    """An item or ship the search found, with every shop that sells it (and,
    for a ship, every desk that rents it), sales first, each cheapest first,
    and an item's player-market prices by quality tier (#765)."""
    name: str
    locations: tuple[ShopLocation, ...]
    ship: bool = False
    market: tuple[MarketTier, ...] = ()


def market_average(tiers) -> Optional[float]:
    """The item's average market price across its quality tiers, each tier
    counted once per live listing and at least once, as Battlestations
    works it out. None without tiers."""
    tiers = tuple(tiers)
    if not tiers:
        return None
    weights = [max(1, t.listings) for t in tiers]
    return round(sum(t.price * w for t, w in zip(tiers, weights)) / sum(weights))


def market_range(tiers) -> Optional[tuple[float, float]]:
    """The lowest and highest tier average, None without tiers."""
    prices = [t.price for t in tiers]
    return (min(prices), max(prices)) if prices else None


def market_listings(tiers) -> int:
    """How many live listings the tiers hold together."""
    return sum(t.listings for t in tiers)


def market_url(name: str) -> str:
    """UEX's marketplace searched for *name*."""
    return UEX_MARKET_SEARCH.format(name=quote(name, safe=""))


@dataclass
class ShopData:
    """What the finder searches: item and ship names and where to get each."""
    fetched_at: float = 0.0
    items: dict[int, str] = field(default_factory=dict)
    # id -> (shop, place, body, system); item, showroom and rental terminals
    terminals: dict[int, tuple[str, str, str, str]] = field(default_factory=dict)
    # item id -> [(terminal id, price, reported)]
    prices: dict[int, list[tuple[int, float, int]]] = field(default_factory=dict)
    ships: dict[int, str] = field(default_factory=dict)
    # ship id -> [(terminal id, price, reported, rent)], rent 1 for a rental
    ship_prices: dict[int, list[tuple[int, float, int, int]]] = field(default_factory=dict)
    # item id -> [(quality tier, average price, live listings)], by tier (#765)
    market: dict[int, list[tuple[int, float, int]]] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not self.prices and not self.ship_prices

    def search(self, needle: str, limit: int = MATCH_LIMIT) -> tuple[list[ItemMatch], int]:
        """Items and ships whose name holds *needle* (any case), by name, and
        how many matched in all (more than *limit* when the list was cut short)."""
        needle = needle.strip().casefold()
        if not needle:
            return [], 0
        found = sorted(
            (name.casefold(), ship, key)
            for ship, names, priced in ((False, self.items, (self.prices, self.market)),
                                        (True, self.ships, (self.ship_prices,)))
            for key, name in names.items()
            if any(key in table for table in priced) and needle in name.casefold())
        matches = []
        for _, ship, key in found[:limit]:
            rows = (self.ship_prices.get(key, []) if ship
                    else [(*row, 0) for row in self.prices.get(key, [])])
            locations = [ShopLocation(*self.terminals[terminal_id], price, reported, bool(rent),
                                      terminal_id)
                         for terminal_id, price, reported, rent in rows
                         if terminal_id in self.terminals]
            market = () if ship else tuple(MarketTier(*row) for row in self.market.get(key, ()))
            if locations or market:
                locations.sort(key=lambda loc: (loc.rent, loc.price, loc.system,
                                                loc.place, loc.shop))
                name = (self.ships if ship else self.items)[key]
                matches.append(ItemMatch(name, tuple(locations), ship, market))
        return matches, len(found)

    def here_at(self, places) -> Optional[Here]:
        """Where the player is, from the game's location (its names, widest
        first): the deepest name that is a shop terminal's place, by letters
        and digits alone, as ``CommodityData.terminal_at`` reads it. None
        when no name matches."""
        for name in reversed(tuple(places or ())):
            key = place_key(name)
            if not key:
                continue
            found = [t for t, (_shop, place, _body, _system) in self.terminals.items()
                     if place_key(place) == key]
            if found:
                terminal = min(found)
                _shop, place, body, system = self.terminals[terminal]
                label = f"{place} ({body})" if body and body not in place else place
                return Here(terminal, label, place, system, True)
        return None


# A shop's distance on the Nearest sort, past its Gm: at the player's place,
# not asked of UEX yet, or one UEX has none for.
HERE_DISTANCE = 0.0
PENDING = "pending"
UNKNOWN = "unknown"


def shop_distance(loc: ShopLocation, here: Here, distances: dict) -> Union[float, str]:
    """The shop's distance from the player in Gm, ``HERE_DISTANCE`` at the
    same place, ``PENDING`` until UEX has been asked, ``UNKNOWN`` when UEX
    has no distance for the pair."""
    if here.is_at(loc):
        return HERE_DISTANCE
    key = pair(here.terminal, loc.terminal)
    if key not in distances:
        return PENDING
    gm = distances[key]
    return UNKNOWN if gm is None else gm


def nearest_first(locations, here: Here,
                  distances: dict) -> list[tuple[ShopLocation, Union[float, str]]]:
    """The shops with their ``shop_distance``, nearest first: the player's
    own place, then by Gm, then those with no distance yet or at all, each
    tie cheapest first."""
    rows = [(loc, shop_distance(loc, here, distances)) for loc in locations]
    rows.sort(key=lambda row: (isinstance(row[1], str),
                               row[1] if not isinstance(row[1], str) else 0.0,
                               row[0].price, row[0].system, row[0].place, row[0].shop))
    return rows


def wanted_pairs(locations, here: Here, distances: dict) -> set[tuple[int, int]]:
    """The terminal pairs whose distance UEX must be asked for the shops."""
    return {pair(here.terminal, loc.terminal) for loc in locations
            if loc.terminal and shop_distance(loc, here, distances) == PENDING}


def _shop_and_place(terminal: dict) -> tuple[str, str, str, str]:
    """A terminal's shop, place, body and system. UEX names a shop terminal
    "<shop> - <more> - <place>"; the place is taken from its own fields."""
    place = (terminal.get("city_name") or terminal.get("space_station_name")
             or terminal.get("outpost_name") or terminal.get("displayname") or "")
    name = terminal.get("name") or terminal.get("fullname") or ""
    shop = name.split(" - ")[0].strip() or place
    body = terminal.get("moon_name") or terminal.get("planet_name") or ""
    return shop, place.strip(), body, terminal.get("star_system_name") or ""


def _price_rows(rows: Sequence, kind: str, price_key: str, terminals: dict):
    """``(id, name, terminal id, price, reported)`` for each of UEX's price
    rows (*kind* ``item`` or ``vehicle``) with a price at a known terminal."""
    for row in rows:
        try:
            key, terminal_id = int(row[f"id_{kind}"]), int(row["id_terminal"])
            price = float(row.get(price_key) or 0)
        except (KeyError, TypeError, ValueError):
            continue
        name = (row.get(f"{kind}_name") or "").strip()
        if price <= 0 or not name or terminal_id not in terminals:
            continue
        yield key, name, terminal_id, price, int(row.get("date_modified")
                                                 or row.get("date_added") or 0)


def _positive(value) -> Optional[float]:
    """A price above zero (UEX sends some as strings, "48500"), else None."""
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if price > 0 else None


def _market_rows(rows: Sequence) -> dict[int, list[tuple[int, float, int]]]:
    """Each item's player-market tiers from UEX's averages: aUEC only, a
    sell listing's average before a buy order's (what a buyer pays), the
    week's or month's average when UEX has no overall one."""
    best: dict[tuple[int, int], tuple[bool, float, int]] = {}
    for row in rows:
        if str(row.get("currency") or "").casefold() not in ("", "uec", "auec"):
            continue
        try:
            key, tier = int(row["id_item"]), int(row.get("quality_tier") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        price = next(filter(None, (_positive(row.get(k)) for k in (
            "price_avg", "price_avg_month", "price_avg_week", "price_sell", "price_buy"))), None)
        if price is None:
            continue
        selling = row.get("operation") == "sell"
        prev = best.get((key, tier))
        if prev is None or (selling and not prev[0]):
            try:
                listings = int(row.get("listings_count") or row.get("quality_count") or 0)
            except (TypeError, ValueError):
                listings = 0
            best[(key, tier)] = (selling, price, listings)
    market: dict[int, list[tuple[int, float, int]]] = {}
    for (key, tier), (_selling, price, listings) in sorted(best.items()):
        market.setdefault(key, []).append((tier, price, listings))
    return market


def build_shop_data(prices: list, terminals: list, fetched_at: float,
                    ship_buys: Sequence = (), ship_rents: Sequence = (),
                    market: Sequence = ()) -> ShopData:
    """Keep what the finder shows from UEX's answers: terminals in the LIVE
    game, items with a buy price at one of them, and ships with a buy or
    rental price at one (*terminals* holds the item, showroom and rental
    terminals together)."""
    data = ShopData(fetched_at=fetched_at)
    for terminal in terminals:
        if terminal.get("is_available_live") and terminal.get("id"):
            data.terminals[int(terminal["id"])] = _shop_and_place(terminal)
    for item_id, name, terminal_id, price, reported in _price_rows(
            prices, "item", "price_buy", data.terminals):
        data.items.setdefault(item_id, name)
        data.prices.setdefault(item_id, []).append((terminal_id, price, reported))
    for rent, rows, price_key in ((0, ship_buys, "price_buy"), (1, ship_rents, "price_rent")):
        for ship_id, name, terminal_id, price, reported in _price_rows(
                rows, "vehicle", price_key, data.terminals):
            data.ships.setdefault(ship_id, name)
            data.ship_prices.setdefault(ship_id, []).append(
                (terminal_id, price, reported, rent))
    data.market = _market_rows(market)
    for row in market:
        try:
            key = int(row["id_item"])
        except (KeyError, TypeError, ValueError):
            continue
        name = (row.get("item_name") or "").strip()
        if key in data.market and name:
            data.items.setdefault(key, name)
    # Only the terminals something is sold or rented at.
    used = {row[0] for table in (data.prices, data.ship_prices)
            for rows in table.values() for row in rows}
    data.terminals = {t: v for t, v in data.terminals.items() if t in used}
    return data


def _to_json(data: ShopData) -> str:
    return json.dumps({
        "version": CACHE_VERSION,
        "fetched_at": data.fetched_at,
        "items": {str(k): v for k, v in data.items.items()},
        "terminals": {str(k): list(v) for k, v in data.terminals.items()},
        "prices": {str(k): [list(r) for r in v] for k, v in data.prices.items()},
        "ships": {str(k): v for k, v in data.ships.items()},
        "ship_prices": {str(k): [list(r) for r in v] for k, v in data.ship_prices.items()},
        "market": {str(k): [list(r) for r in v] for k, v in data.market.items()},
    }, ensure_ascii=False, separators=(",", ":"))


def read_cache(path: Path) -> Optional[ShopData]:
    """The cached shop data, or None when there is none or it can't be read."""
    try:
        raw = json.loads(read_bytes_retrying(path).decode("utf-8"))
        if raw.get("version") != CACHE_VERSION:
            return None
        return ShopData(
            fetched_at=float(raw["fetched_at"]),
            items={int(k): v for k, v in raw["items"].items()},
            terminals={int(k): tuple(v) for k, v in raw["terminals"].items()},
            prices={int(k): [(int(t), float(p), int(r)) for t, p, r in v]
                    for k, v in raw["prices"].items()},
            ships={int(k): v for k, v in raw["ships"].items()},
            ship_prices={int(k): [(int(t), float(p), int(r), int(n)) for t, p, r, n in v]
                         for k, v in raw["ship_prices"].items()},
            market={int(k): [(int(t), float(p), int(n)) for t, p, n in v]
                    for k, v in raw["market"].items()},
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.warning(f"UEX shop cache {path} could not be read ({e}), ignoring it")
        return None


def default_opener(user_agent: str) -> Opener:
    """GET a URL and return its body, gzip or not."""
    def open_url(url: str) -> bytes:
        request = Request(url, headers={"User-Agent": user_agent,
                                        "Accept": "application/json",
                                        "Accept-Encoding": "gzip"})
        with urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
            body = response.read()
            if response.headers.get("Content-Encoding", "").lower() == "gzip":
                body = gzip.decompress(body)
            return body
    return open_url


class LoadStopped(Exception):
    """Raised in place of the next request once a load was asked to stop."""


def stoppable(opener: Opener, should_stop: Callable[[], bool]) -> Opener:
    """*opener*, raising ``LoadStopped`` once *should_stop* says so."""
    def open_url(url: str) -> bytes:
        if should_stop():
            raise LoadStopped
        return opener(url)
    return open_url


def _fetch_list(opener: Opener, url: str) -> list:
    answer = json.loads(opener(url).decode("utf-8"))
    if not isinstance(answer, dict) or answer.get("status") != "ok" \
            or not isinstance(answer.get("data"), list):
        status = answer.get("status") if isinstance(answer, dict) else type(answer).__name__
        raise ValueError(f"UEX answered {url} with status {status!r}")
    return answer["data"]


def fetch_shop_data(opener: Opener, now: Optional[float] = None) -> ShopData:
    """Ask UEX for the shops, showrooms and rental desks and what each sells.
    Raises on any failure."""
    terminals = [row for url in (TERMINALS_URL, SHIP_BUY_TERMINALS_URL, SHIP_RENT_TERMINALS_URL)
                 for row in _fetch_list(opener, url)]
    prices = _fetch_list(opener, PRICES_URL)
    ship_buys = _fetch_list(opener, SHIP_BUY_URL)
    ship_rents = _fetch_list(opener, SHIP_RENT_URL)
    try:
        market = _fetch_list(opener, MARKET_URL)
    except LoadStopped:
        raise
    except Exception as e:  # the shops are still worth showing without it
        logger.warning(f"UEX player-market prices could not be fetched ({e})")
        market = []
    return build_shop_data(prices, terminals, time.time() if now is None else now,
                           ship_buys, ship_rents, market)


def load_shop_data(cache_path: Path, opener: Opener, *, force: bool = False,
                   now: Optional[float] = None,
                   should_stop: Callable[[], bool] = lambda: False,
                   ) -> tuple[Optional[ShopData], str]:
    """The shop data to show, and why it is that one.

    A cache younger than ``MAX_AGE_S`` is used as it is, unless *force*.
    Otherwise UEX is asked and the answer saved over the cache; when that
    fails the old cache is used, however old, and the reason is the error.
    Returns ``(data or None, "")`` on success, ``(cache or None, error)`` on
    a failed fetch.

    Once *should_stop* says so (the app closes) no further request is sent
    and the cache is not written: ``(cache or None, "")``.
    """
    now = time.time() if now is None else now
    cached = read_cache(cache_path)
    if cached is not None and not force and 0 <= now - cached.fetched_at < MAX_AGE_S:
        return cached, ""
    try:
        data = fetch_shop_data(stoppable(opener, should_stop), now)
    except LoadStopped:
        return cached, ""
    except Exception as e:  # network, HTTP, JSON: all mean "use what we have"
        logger.warning(f"UEX shop data could not be fetched ({e}); "
                       f"{'using the cache from before' if cached else 'no cache to fall back on'}")
        return cached, str(e) or type(e).__name__
    if data.is_empty():
        logger.warning("UEX sent no shop prices; keeping the cache from before")
        return cached, "UEX sent no shop prices"
    if should_stop():
        return cached, ""
    try:
        atomic_write_text(cache_path, _to_json(data))
    except OSError as e:
        logger.warning(f"UEX shop cache {cache_path} could not be written ({e})")
    logger.info(f"UEX shop data: {len(data.items)} items and {len(data.ships)} ships "
                f"at {len(data.terminals)} shops, {len(data.market)} items on the player market")
    return data, ""
