"""The SCO Item Finder's shop data (``src/utils/uex_shops.py``), Qt-free.

UEX's answers are faked with rows shaped like the real API's (read from
api.uexcorp.uk on 2026-11-20, the ship sale and rental rows on 2026-12-03,
#633), so nothing goes over the network.
"""
from __future__ import annotations

import gzip
import json

import pytest

from src.utils import uex_shops
from src.utils.uex_shops import (
    MAX_AGE_S, PRICES_URL, SHIP_BUY_TERMINALS_URL, SHIP_BUY_URL, SHIP_RENT_TERMINALS_URL,
    SHIP_RENT_URL, TERMINALS_URL, build_shop_data, default_opener, load_shop_data, read_cache,
)

NOW = 1_800_000_000.0


def _terminal(id_, name, *, city=None, station=None, planet="ArcCorp", moon=None,
              system="Stanton", live=1):
    return {"id": id_, "name": name, "fullname": name, "displayname": city or station,
            "city_name": city, "space_station_name": station, "outpost_name": None,
            "planet_name": planet, "moon_name": moon, "star_system_name": system,
            "is_available_live": live, "type": "item"}


TERMINALS = [
    _terminal(1, "CenterMass - IO North Tower - Area 18", city="Area 18"),
    _terminal(2, "Casaba Outlet - Port Tressler", station="Port Tressler", planet="MicroTech"),
    _terminal(3, "Conscientious Objects - Levski", city="Levski", planet=None,
              moon="Delamar", system="Nyx"),
    _terminal(4, "Cordry's - Levski", city="Levski", planet=None, system="Nyx", live=0),
]


def _price(item, terminal, name, buy, modified=1_790_000_000):
    return {"id_item": item, "id_terminal": terminal, "item_name": name,
            "price_buy": buy, "price_sell": 0, "date_modified": modified,
            "date_added": 1_700_000_000}


PRICES = [
    _price(10, 1, 'P4-AR "Warhawk" Rifle', 4757),
    _price(10, 3, 'P4-AR "Warhawk" Rifle', 4600),
    _price(11, 2, "P4-AR Magazine (40 Cap)", 198),
    _price(11, 4, "P4-AR Magazine (40 Cap)", 150),   # shop not in LIVE
    _price(12, 1, "Sell-only thing", 0),             # no buy price
    _price(13, 99, "Unknown shop item", 50),         # terminal UEX did not list
]


SHIP_TERMINALS = [
    _terminal(20, "New Deal - Lorville", city="Lorville", planet="Hurston"),
    _terminal(21, "Vantage Rentals - Lorville", city="Lorville", planet="Hurston"),
    _terminal(22, "Traveler Rentals - Port Tressler", station="Port Tressler",
              planet="MicroTech"),
    _terminal(23, "Teach's - Levski", city="Levski", planet=None, system="Nyx", live=0),
]


def _ship_buy(ship, terminal, name, buy, modified=1_795_000_000):
    return {"id_vehicle": ship, "id_terminal": terminal, "vehicle_name": name,
            "price_buy": buy, "date_modified": modified, "date_added": 1_700_000_000}


def _ship_rent(ship, terminal, name, rent, modified=1_795_000_000):
    return {"id_vehicle": ship, "id_terminal": terminal, "vehicle_name": name,
            "price_rent": rent, "date_modified": modified, "date_added": 1_700_000_000}


SHIP_BUYS = [
    _ship_buy(60, 20, "Cutlass Black", 2_010_960),
    _ship_buy(61, 23, "Cutlass Steel", 3_000_000),   # showroom not in LIVE
]
SHIP_RENTS = [
    _ship_rent(60, 22, "Cutlass Black", 52_920),
    _ship_rent(60, 21, "Cutlass Black", 50_274),
    _ship_rent(62, 21, "Cutlass Red", 0),            # no rent price
]


def _data():
    return build_shop_data(PRICES, TERMINALS + SHIP_TERMINALS, NOW, SHIP_BUYS, SHIP_RENTS)


def test_only_live_shops_and_buy_prices_are_kept():
    data = _data()
    assert set(data.items) == {10, 11}
    assert set(data.terminals) == {1, 2, 3, 20, 21, 22}
    assert [t for t, _, _ in data.prices[11]] == [2]


def test_ships_keep_their_live_showrooms_and_rental_desks():
    data = _data()
    assert data.ships == {60: "Cutlass Black"}
    assert sorted(data.ship_prices[60]) == [
        (20, 2_010_960, 1_795_000_000, 0),
        (21, 50_274, 1_795_000_000, 1),
        (22, 52_920, 1_795_000_000, 1),
    ]


def test_a_ship_lists_its_sales_then_its_rentals_each_cheapest_first():
    matches, total = _data().search("cutlass")
    assert total == 1
    ship = matches[0]
    assert ship.ship and ship.name == "Cutlass Black"
    assert [(loc.shop, loc.price, loc.rent) for loc in ship.locations] == [
        ("New Deal", 2_010_960, False),
        ("Vantage Rentals", 50_274, True),
        ("Traveler Rentals", 52_920, True),
    ]


def test_ships_and_items_are_found_together_by_name():
    data = build_shop_data([_price(14, 1, "Cutlass Black Paint", 900)],
                           TERMINALS + SHIP_TERMINALS, NOW, SHIP_BUYS, SHIP_RENTS)
    matches, total = data.search("cutlass black")
    assert total == 2
    assert [(m.name, m.ship) for m in matches] == [
        ("Cutlass Black", True), ("Cutlass Black Paint", False)]
    assert not any(loc.rent for loc in matches[1].locations)


def test_ships_alone_are_not_empty():
    assert not build_shop_data([], SHIP_TERMINALS, NOW, SHIP_BUYS).is_empty()


def test_a_shop_is_named_by_its_shop_and_place():
    data = _data()
    assert data.terminals[1] == ("CenterMass", "Area 18", "ArcCorp", "Stanton")
    assert data.terminals[2] == ("Casaba Outlet", "Port Tressler", "MicroTech", "Stanton")
    # A moon wins over its planet as the body.
    assert data.terminals[3] == ("Conscientious Objects", "Levski", "Delamar", "Nyx")


def test_search_finds_items_any_case_and_lists_cheapest_first():
    matches, total = _data().search("p4-ar")
    assert total == 2
    assert [m.name for m in matches] == ["P4-AR \"Warhawk\" Rifle", "P4-AR Magazine (40 Cap)"]
    rifle = matches[0]
    assert [(loc.place, loc.price) for loc in rifle.locations] == [
        ("Levski", 4600),
        ("Area 18", 4757),
    ]
    assert rifle.locations[0].reported == 1_790_000_000


def test_search_is_capped_but_counts_every_match():
    matches, total = _data().search("p4", limit=1)
    assert len(matches) == 1 and total == 2


def test_an_empty_search_finds_nothing():
    assert _data().search("  ") == ([], 0)


def _opener(calls, *, fail=False):
    def open_url(url):
        calls.append(url)
        if fail:
            raise OSError("no network")
        rows = {TERMINALS_URL: TERMINALS, SHIP_BUY_TERMINALS_URL: SHIP_TERMINALS[:1],
                SHIP_RENT_TERMINALS_URL: SHIP_TERMINALS[1:], PRICES_URL: PRICES,
                SHIP_BUY_URL: SHIP_BUYS, SHIP_RENT_URL: SHIP_RENTS}[url]
        return json.dumps({"status": "ok", "data": rows}).encode()
    return open_url


def test_a_fetch_is_saved_and_a_fresh_cache_is_used_without_asking(tmp_path):
    cache = tmp_path / "uex_shops.json"
    calls = []
    data, error = load_shop_data(cache, _opener(calls), now=NOW)
    assert error == "" and calls == [TERMINALS_URL, SHIP_BUY_TERMINALS_URL,
                                     SHIP_RENT_TERMINALS_URL, PRICES_URL, SHIP_BUY_URL,
                                     SHIP_RENT_URL]
    assert read_cache(cache).prices == data.prices
    assert read_cache(cache).ship_prices == data.ship_prices
    assert read_cache(cache).search("cutlass") == data.search("cutlass")
    calls.clear()
    again, error = load_shop_data(cache, _opener(calls), now=NOW + MAX_AGE_S - 1)
    assert calls == [] and error == ""
    assert again.search("magazine")[0][0].locations == data.search("magazine")[0][0].locations


def test_an_old_cache_is_fetched_again(tmp_path):
    cache = tmp_path / "uex_shops.json"
    load_shop_data(cache, _opener([]), now=NOW)
    calls = []
    data, _ = load_shop_data(cache, _opener(calls), now=NOW + MAX_AGE_S + 1)
    assert calls and data.fetched_at == NOW + MAX_AGE_S + 1


def test_force_asks_even_with_a_fresh_cache(tmp_path):
    cache = tmp_path / "uex_shops.json"
    load_shop_data(cache, _opener([]), now=NOW)
    calls = []
    load_shop_data(cache, _opener(calls), force=True, now=NOW + 1)
    assert calls


def test_offline_falls_back_to_the_old_cache(tmp_path):
    cache = tmp_path / "uex_shops.json"
    load_shop_data(cache, _opener([]), now=NOW)
    data, error = load_shop_data(cache, _opener([], fail=True), now=NOW + 2 * MAX_AGE_S)
    assert data is not None and data.fetched_at == NOW
    assert "no network" in error


def test_offline_with_no_cache_gives_nothing(tmp_path):
    data, error = load_shop_data(tmp_path / "none.json", _opener([], fail=True), now=NOW)
    assert data is None and error


@pytest.mark.parametrize("answer", [
    {"status": "requests_limit_reached", "data": None},
    {"status": "ok", "data": {"not": "a list"}},
    ["not", "a", "dict"],
])
def test_an_answer_that_is_not_ok_keeps_the_cache(tmp_path, answer):
    cache = tmp_path / "uex_shops.json"
    load_shop_data(cache, _opener([]), now=NOW)
    data, error = load_shop_data(cache, lambda url: json.dumps(answer).encode(),
                                 force=True, now=NOW + 1)
    assert data.fetched_at == NOW and error


def test_an_answer_with_no_prices_keeps_the_cache(tmp_path):
    cache = tmp_path / "uex_shops.json"
    load_shop_data(cache, _opener([]), now=NOW)
    empty = json.dumps({"status": "ok", "data": []}).encode()
    data, error = load_shop_data(cache, lambda url: empty, force=True, now=NOW + 1)
    assert data.fetched_at == NOW and error
    assert read_cache(cache).fetched_at == NOW


def test_a_broken_or_old_format_cache_reads_as_none(tmp_path):
    cache = tmp_path / "uex_shops.json"
    cache.write_text("{not json", encoding="utf-8")
    assert read_cache(cache) is None
    cache.write_text(json.dumps({"version": 0}), encoding="utf-8")
    assert read_cache(cache) is None
    # A cache from before ships (#633) is fetched again, not read without them.
    cache.write_text(json.dumps({"version": 1, "fetched_at": NOW, "items": {},
                                 "terminals": {}, "prices": {}}), encoding="utf-8")
    assert read_cache(cache) is None


def test_the_opener_sends_the_app_name_and_unpacks_gzip(monkeypatch):
    seen = {}

    class Response:
        headers = {"Content-Encoding": "gzip"}

        def read(self):
            return gzip.compress(b'{"status": "ok", "data": []}')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout):
        seen["agent"] = request.get_header("User-agent")
        seen["timeout"] = timeout
        return Response()

    monkeypatch.setattr(uex_shops, "urlopen", fake_urlopen)
    body = default_opener("SmartCitizen/4.0.0")(PRICES_URL)
    assert json.loads(body) == {"status": "ok", "data": []}
    assert seen == {"agent": "SmartCitizen/4.0.0", "timeout": uex_shops.REQUEST_TIMEOUT_S}


# --- the Nearest sort (#652) ------------------------------------------------

def _nearest_data():
    terminals = [
        _terminal(94, "Casaba Outlet - Area 18", city="Area 18"),
        _terminal(113, "Cubby Blast - Area 18", city="Area 18"),
        _terminal(96, "Casaba Outlet - CRU-L4", station="CRU-L4 Shallow Fields Station",
                  planet=None),
        _terminal(278, "Casaba Outlet - Seraphim", station="Seraphim Station", planet="Crusader"),
        _terminal(316, "Casaba Outlet - Pyro Gateway", station="Pyro Gateway", planet=None),
    ]
    prices = [{"id_item": 5, "id_terminal": t, "item_name": "P8-SC SMG", "price_buy": p}
              for t, p in ((94, 1210), (113, 1240), (96, 1180), (278, 1250), (316, 1300))]
    return build_shop_data(prices, terminals, NOW)


def test_each_shop_carries_its_terminal_id():
    (match,), _ = _nearest_data().search("p8")
    assert {loc.terminal for loc in match.locations} == {94, 113, 96, 278, 316}


def test_here_is_the_deepest_place_in_the_games_location_that_has_a_shop():
    data = _nearest_data()
    here = data.here_at(("Stanton", "ArcCorp", "Area18"))   # the game writes Area18
    assert here == uex_shops.Here(94, "Area 18 (ArcCorp)", "Area 18", "Stanton", True)
    assert data.here_at(("Stanton", "Yela")) is None
    assert data.here_at(()) is None


def test_nearest_first_puts_your_place_first_then_by_gm_then_the_unknown():
    data = _nearest_data()
    (match,), _ = data.search("p8")
    here = data.here_at(("Stanton", "ArcCorp", "Area 18"))
    distances = {uex_shops.pair(94, 96): 26.0, uex_shops.pair(94, 278): 42.0,
                 uex_shops.pair(94, 316): None}
    rows = [(loc.terminal, gm) for loc, gm in uex_shops.nearest_first(
        match.locations, here, distances)]
    assert rows == [(94, 0.0), (113, 0.0), (96, 26.0), (278, 42.0),
                    (316, uex_shops.UNKNOWN)]
    # Only shops away from your place and not known yet are asked for.
    assert uex_shops.wanted_pairs(match.locations, here, {}) == {
        (94, 96), (94, 278), (94, 316)}
    assert uex_shops.wanted_pairs(match.locations, here, distances) == set()
    # A distance not asked yet sorts after every known one.
    pending = dict(distances)
    del pending[uex_shops.pair(94, 278)]
    rows = [(loc.terminal, gm) for loc, gm in uex_shops.nearest_first(
        match.locations, here, pending)]
    # (with no distance either way, cheapest first).
    assert rows[-2:] == [(278, uex_shops.PENDING), (316, uex_shops.UNKNOWN)]


@pytest.mark.parametrize("sent", [0, 3, 5])
def test_asked_to_stop_it_sends_no_further_request_and_keeps_the_cache(tmp_path, caplog, sent):
    """Before the first request, part way, and after the last."""
    cache = tmp_path / "uex_shops.json"
    load_shop_data(cache, _opener([]), now=NOW)
    before, asked = cache.read_bytes(), []
    caplog.clear()
    data, error = load_shop_data(cache, _opener(asked), force=True, now=NOW + 1,
                                 should_stop=lambda: len(asked) >= sent)
    assert len(asked) == sent
    assert (data.fetched_at, error) == (NOW, "")
    assert cache.read_bytes() == before and list(tmp_path.iterdir()) == [cache]
    assert caplog.records == []     # nothing failed
