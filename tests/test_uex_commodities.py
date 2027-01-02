"""The SCO Commodity tab's data (``src/utils/uex_commodities.py``, #630), Qt-free.

UEX's answers are faked with rows shaped like the real API's, so nothing
goes over the network.
"""
from __future__ import annotations

import json

import pytest

from src.utils import uex_commodities as uc

NOW = 1_800_000_000.0


def _terminal(id_, nickname, *, city=None, station=None, outpost=None, planet="ArcCorp",
              system="Stanton", live=1):
    return {"id": id_, "nickname": nickname, "displayname": city or station or outpost,
            "city_name": city, "space_station_name": station, "outpost_name": outpost,
            "planet_name": planet, "moon_name": None, "star_system_name": system,
            "is_available_live": live}


TERMINALS = [
    _terminal(1, "Area 18 TDD", city="Area 18"),
    _terminal(2, "Baijini Point", station="Baijini Point"),
    _terminal(3, "Shubin SAL-2", outpost="Shubin SAL-2", planet="MicroTech"),
    _terminal(4, "Ruin Station", station="Ruin Station", planet="Pyro V", system="Pyro"),
    _terminal(5, "Old Post", outpost="Old Post", live=0),
]


def _price(cid, tid, buy, sell, *, stock=1000, demand=1000, boxes="1,2,4,8,16,32",
           name="Laranite"):
    return {"id_commodity": cid, "id_terminal": tid, "commodity_name": name,
            "price_buy": buy, "price_sell": sell, "scu_buy": stock, "scu_sell": demand,
            "container_sizes": boxes, "date_modified": 1_799_990_000}


PRICES = [
    _price(7, 3, 2500, 0, stock=400, boxes="1,2"),     # buy at Shubin, small boxes only
    _price(7, 4, 2400, 0, stock=40),                   # buy at Ruin, cheaper, little stock
    _price(7, 1, 0, 3100, demand=2000),                # sell at Area 18
    _price(7, 2, 0, 2900, demand=100),                 # sell at Baijini
    _price(7, 5, 1, 9999),                             # terminal not in LIVE
    _price(8, 1, 0, 0, name="Nothing"),                # no price either way
]

VEHICLES = [
    {"name": "Cutlass Black", "name_full": "Drake Cutlass Black", "scu": 46,
     "container_sizes": "1,2,4,8,16"},
    {"name": "Hull C", "name_full": "MISC Hull C", "scu": 4608, "container_sizes": "32"},
    {"name": "Gladius", "name_full": "Aegis Gladius", "scu": 0},
]


def _data():
    return uc.build_commodity_data(PRICES, TERMINALS, VEHICLES, NOW)


def _opener(answers):
    calls = []

    def open_url(url):
        calls.append(url)
        answer = answers(url) if callable(answers) else answers[url]
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer).encode("utf-8")
    open_url.calls = calls
    return open_url


def _ok(rows):
    return {"status": "ok", "data": rows}


def test_build_keeps_live_terminals_priced_commodities_and_cargo_ships():
    data = _data()
    assert data.commodities == {7: "Laranite"}
    assert set(data.terminals) == {1, 2, 3, 4}
    assert data.terminals[2].station and not data.terminals[3].station
    assert set(data.ships) == {"Drake Cutlass Black", "MISC Hull C"}
    assert data.ships["Drake Cutlass Black"].max_box == 16
    assert data.systems() == ["Pyro", "Stanton"]


def test_searches_match_any_case():
    data = _data()
    assert data.matching_commodities("LARA") == [7]
    assert data.search_ships("cutlass") == ["Drake Cutlass Black"]
    found = data.search_terminals("baij")
    assert found and data.terminal_by_label(found[0]).id == 2


def test_cache_round_trip(tmp_path):
    data = _data()
    path = tmp_path / uc.COMMODITY_CACHE_FILE
    opener = _opener({uc.TERMINALS_URL: _ok(TERMINALS), uc.PRICES_URL: _ok(PRICES),
                      uc.VEHICLES_URL: _ok(VEHICLES)})
    loaded, error = uc.load_commodity_data(path, opener, now=NOW)
    assert error == "" and loaded.prices == data.prices
    again = uc.read_cache(path)
    assert again.prices == data.prices and again.ships == data.ships
    assert again.terminals == data.terminals


def test_a_fresh_cache_is_used_and_force_asks_again(tmp_path):
    path = tmp_path / uc.COMMODITY_CACHE_FILE
    opener = _opener({uc.TERMINALS_URL: _ok(TERMINALS), uc.PRICES_URL: _ok(PRICES),
                      uc.VEHICLES_URL: _ok(VEHICLES)})
    uc.load_commodity_data(path, opener, now=NOW)
    asked = len(opener.calls)
    uc.load_commodity_data(path, opener, now=NOW + uc.MAX_AGE_S - 1)
    assert len(opener.calls) == asked
    uc.load_commodity_data(path, opener, now=NOW + 10, force=True)
    assert len(opener.calls) > asked


def test_a_failed_fetch_keeps_the_old_cache(tmp_path):
    path = tmp_path / uc.COMMODITY_CACHE_FILE
    good = _opener({uc.TERMINALS_URL: _ok(TERMINALS), uc.PRICES_URL: _ok(PRICES),
                    uc.VEHICLES_URL: _ok(VEHICLES)})
    uc.load_commodity_data(path, good, now=NOW)
    data, error = uc.load_commodity_data(path, _opener(lambda url: OSError("offline")),
                                         now=NOW + uc.MAX_AGE_S + 1)
    assert data is not None and data.commodities == {7: "Laranite"}
    assert "offline" in error


@pytest.mark.parametrize("sent", [0, 3])
def test_asked_to_stop_it_sends_no_further_request_and_keeps_the_cache(tmp_path, caplog, sent):
    """Before the first request, and after the last."""
    path = tmp_path / uc.COMMODITY_CACHE_FILE
    answers = {uc.TERMINALS_URL: _ok(TERMINALS), uc.PRICES_URL: _ok(PRICES),
               uc.VEHICLES_URL: _ok(VEHICLES)}
    uc.load_commodity_data(path, _opener(answers), now=NOW)
    before, opener = path.read_bytes(), _opener(answers)
    caplog.clear()
    data, error = uc.load_commodity_data(path, opener, force=True, now=NOW + 1,
                                         should_stop=lambda: len(opener.calls) >= sent)
    assert len(opener.calls) == sent
    assert (data.fetched_at, error) == (NOW, "")
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]
    assert caplog.records == []     # nothing failed


def test_no_cache_and_no_network_gives_none(tmp_path):
    data, error = uc.load_commodity_data(tmp_path / "x.json",
                                         _opener(lambda url: OSError("offline")), now=NOW)
    assert data is None and error


def test_plan_sizes_affordable_and_full_holds():
    ship = uc.Ship("Drake Cutlass Black", 46, 16)
    assert uc.plan_for(ship, uc.HOLD_FULL, 1000, 100).scu == 46
    assert uc.plan_for(ship, uc.HOLD_AFFORDABLE, 1000, 100).scu == 10
    assert uc.plan_for(ship, uc.HOLD_AFFORDABLE, None, 100).scu == 46
    assert uc.plan_for(None, uc.HOLD_FULL, None, 100).scu is None


def test_filters_system_place_and_ship_boxes():
    data = _data()
    stanton = uc.buy_listings(data, 7, uc.Filters(system="Stanton"), None, None, {})
    assert [row.terminal.id for row in stanton] == [3]
    stations = uc.sell_listings(data, 7, uc.Filters(place=uc.PLACE_STATION), None, None, {})
    assert [row.terminal.id for row in stations] == [2]
    # A Hull C loads 32 SCU boxes only; Shubin hands out 1 and 2 SCU ones,
    # whose smallest still fits, so the ship fit rule keeps it.
    hull_c = data.ship("MISC Hull C")
    assert [r.terminal.id for r in uc.buy_listings(data, 7, uc.Filters(), hull_c, None, {})] \
        == [4, 3]


def test_stock_filter_drops_places_that_cannot_fill_the_hold():
    data = _data()
    ship = data.ship("Drake Cutlass Black")
    rows = uc.buy_listings(data, 7, uc.Filters(stock=uc.STOCK_HOLD), ship, None, {})
    assert [row.terminal.id for row in rows] == [3]


def test_routes_are_sized_and_sorted_by_profit():
    data = _data()
    ship = data.ship("Drake Cutlass Black")
    best = uc.routes(data, [7], uc.Filters(), ship, uc.HOLD_FULL, None, None, {})
    assert best
    top = best[0]
    assert top.sell.sell > top.buy.buy
    assert all(a.profit >= b.profit for a, b in zip(best, best[1:]))
    assert top.scu <= ship.scu


def test_affordable_hold_limits_a_route_to_the_wallet():
    data = _data()
    ship = data.ship("Drake Cutlass Black")
    poor = uc.routes(data, [7], uc.Filters(), ship, uc.HOLD_AFFORDABLE, 5000, None, {})
    assert poor and all(r.scu <= 2 for r in poor)


def test_nearest_sort_uses_known_distances():
    data = _data()
    distances = {uc.pair(1, 3): 40.0, uc.pair(1, 4): 900.0}
    rows = uc.buy_listings(data, 7, uc.Filters(sort=uc.SORT_NEAREST), None, 1, distances)
    assert [row.terminal.id for row in rows] == [3, 4]


def test_wanted_distances_names_each_shown_pair_once():
    data = _data()
    buy = uc.buy_listings(data, 7, uc.Filters(), None, 2, {})
    sell = uc.sell_listings(data, 7, uc.Filters(), None, 2, {})
    wanted = uc.wanted_distances(2, buy, sell, [])
    assert uc.pair(2, 3) in wanted and uc.pair(2, 4) in wanted
    assert all(a <= b and a != b for a, b in wanted)


def test_distances_are_fetched_once_and_cached(tmp_path):
    path = tmp_path / uc.DISTANCE_CACHE_FILE

    def answer(url):
        return _ok({"distance": "12.5"})
    opener = _opener(answer)
    known, error = uc.update_distances(path, opener, {(3, 1), (1, 3), (2, 2)}, now=NOW)
    assert error == "" and known == {(1, 3): 12.5}
    assert len(opener.calls) == 1
    known, _ = uc.update_distances(path, opener, {(1, 3)}, now=NOW + 60)
    assert known == {(1, 3): 12.5} and len(opener.calls) == 1


def test_a_distance_failure_keeps_what_was_found(tmp_path):
    path = tmp_path / uc.DISTANCE_CACHE_FILE
    known, error = uc.update_distances(path, _opener(lambda url: OSError("offline")),
                                       {(1, 2)}, now=NOW)
    assert known == {} and "offline" in error


def test_old_distances_expire(tmp_path):
    path = tmp_path / uc.DISTANCE_CACHE_FILE
    uc.update_distances(path, _opener(lambda url: _ok({"distance": 5})), {(1, 2)}, now=NOW)
    assert uc.read_distances(path, NOW + uc.DISTANCE_MAX_AGE_S + 1) == {}


def _two_commodities():
    """Laranite and a second commodity with a better margin per SCU."""
    prices = PRICES + [
        _price(9, 2, 1000, 0, name="Agricium"),
        _price(9, 1, 0, 2000, name="Agricium"),
    ]
    return uc.build_commodity_data(prices, TERMINALS, VEHICLES, NOW)


def test_the_keyword_filter_matches_part_of_any_commodity_name():
    data = _two_commodities()
    # Empty: every traded commodity. "Nothing" has no price, so it is not traded.
    assert sorted(data.matching_commodities("")) == [7, 9]
    assert data.matching_commodities("  ICIUM ") == [9]
    assert sorted(data.matching_commodities("i")) == [7, 9]
    assert data.matching_commodities("gold") == []


def test_a_whole_commodity_name_wins_over_names_that_hold_it():
    """Gold must show Gold's own prices, though Gold (Ore) holds its name."""
    prices = PRICES + [
        _price(9, 2, 1000, 0, name="Laranite (Ore)"),
        _price(9, 1, 0, 2000, name="Laranite (Ore)"),
    ]
    data = uc.build_commodity_data(prices, TERMINALS, VEHICLES, NOW)
    assert data.matching_commodities(" laranite ") == [7]
    assert data.matching_commodities("Laranite (Ore)") == [9]
    # Part of a name still lists every commodity that holds it.
    assert sorted(data.matching_commodities("lara")) == [7, 9]


def test_nearest_without_a_commodity_asks_only_for_route_distances():
    data = _two_commodities()
    filters = uc.Filters(sort=uc.SORT_NEAREST)
    pairs = uc.nearest_candidates(data, None, filters, None, uc.HOLD_FULL, None, 3)
    every = uc.routes(data, None, uc.Filters(), None, limit=uc.NEAREST_POOL)
    assert pairs == uc.wanted_distances(3, [], [], every)


def test_trip_sorts_the_routes_of_every_commodity_the_filter_leaves():
    """#630 (Amr): Trip sorts across commodities by the way to the start plus the run."""
    data = _two_commodities()
    filters = uc.Filters(sort=uc.SORT_NEAREST)
    distances = {uc.pair(1, 3): 1.0, uc.pair(1, 2): 2.0, uc.pair(1, 4): 3.0,
                 uc.pair(2, 3): 10.0, uc.pair(2, 4): 0.5}
    nearest = uc.routes(data, None, filters, None, here=1, distances=distances)
    # Trips: 3->1 is 1+1, 4->2 is 3+0.5, 2->1 is 2+2, 4->1 is 3+3, 3->2 is 1+10.
    assert [(r.commodity, r.origin.id, r.destination.id) for r in nearest] == [
        ("Laranite", 3, 1), ("Laranite", 4, 2), ("Agricium", 2, 1),
        ("Laranite", 4, 1), ("Laranite", 3, 2)]
    assert [uc.trip_length(r, 1, distances) for r in nearest] == [2.0, 3.5, 4.0, 6.0, 11.0]


def test_route_sorts_by_the_run_alone_and_needs_no_place():
    data = _two_commodities()
    filters = uc.Filters(sort=uc.SORT_ROUTE)
    distances = {uc.pair(1, 3): 1.0, uc.pair(1, 2): 2.0, uc.pair(1, 4): 3.0,
                 uc.pair(2, 3): 10.0, uc.pair(2, 4): 0.5}
    by_route = uc.routes(data, None, filters, None, here=None, distances=distances)
    assert [uc.route_length(r, distances) for r in by_route] == [0.5, 1.0, 2.0, 3.0, 10.0]
    # A route with no distance yet goes last, the most profitable first.
    some = uc.routes(data, None, filters, None, distances={uc.pair(1, 3): 1.0})
    assert [(r.origin.id, r.destination.id) for r in some] == [
        (3, 1), (2, 1), (4, 1), (4, 2), (3, 2)]


def test_trip_and_route_lengths_need_both_distances():
    data = _two_commodities()
    route = next(r for r in uc.routes(data, None, uc.Filters(), None)
                 if (r.origin.id, r.destination.id) == (4, 2))
    assert uc.route_length(route, {}) is None
    assert uc.trip_length(route, 1, {uc.pair(2, 4): 0.5}) is None
    assert uc.trip_length(route, 1, {uc.pair(1, 4): 3.0}) is None
    assert uc.trip_length(route, 4, {uc.pair(2, 4): 0.5}) == 0.5


def test_route_sort_asks_for_route_distances_without_a_place():
    data = _two_commodities()
    pairs = uc.nearest_candidates(data, None, uc.Filters(sort=uc.SORT_ROUTE), None,
                                  uc.HOLD_FULL, None, None)
    every = uc.routes(data, None, uc.Filters(), None, limit=uc.NEAREST_POOL)
    assert pairs == {uc.pair(r.origin.id, r.destination.id) for r in every}
    assert uc.nearest_candidates(data, None, uc.Filters(sort=uc.SORT_NEAREST), None,
                                 uc.HOLD_FULL, None, None) == set()


def test_nearest_for_one_commodity_also_asks_for_buy_and_sell_places():
    data = _two_commodities()
    filters = uc.Filters(sort=uc.SORT_NEAREST)
    pairs = uc.nearest_candidates(data, [7], filters, None, uc.HOLD_FULL, None, 3)
    buy = uc.buy_listings(data, 7, uc.Filters(), None, limit=uc.NEAREST_POOL)
    assert {uc.pair(3, row.terminal.id) for row in buy if row.terminal.id != 3} <= pairs


def test_best_prices_lists_each_commodity_once_a_to_z():
    data = _two_commodities()
    filters = uc.Filters("", uc.PLACE_ANY, uc.STOCK_ANY, uc.SORT_ROUTE)
    buy = uc.best_prices(data, None, filters, None, buying=True)
    sell = uc.best_prices(data, None, filters, None, buying=False)
    assert [name for name, _row in buy] == ["Agricium", "Laranite"]
    assert [name for name, _row in sell] == ["Agricium", "Laranite"]
    # Each is the commodity's own best: the same as its list's first row.
    by_price = uc.Filters("", uc.PLACE_ANY, uc.STOCK_ANY, uc.SORT_PRICE)
    assert buy[1][1] == uc.buy_listings(data, 7, by_price, None)[0]
    assert sell[1][1] == uc.sell_listings(data, 7, by_price, None)[0]
    assert uc.best_prices(data, [9], filters, None, buying=True)[0][0] == "Agricium"


def test_best_prices_go_by_price_or_distance_when_asked():
    data = _two_commodities()

    def names(sort, buying, here=None, distances=None):
        return [name for name, _row in uc.best_prices(
            data, None, uc.Filters(sort=sort), None, here, distances, buying=buying)]
    values = {buying: {name: row.value for name, row in uc.best_prices(
        data, None, uc.Filters(sort=uc.SORT_NAME), None, buying=buying)} for buying in (True, False)}
    assert names(uc.SORT_PRICE, True) == sorted(values[True], key=values[True].get)
    assert names(uc.SORT_PRICE, False) == sorted(values[False], key=values[False].get, reverse=True)
    place = {name: row.terminal.id for name, row in uc.best_prices(
        data, None, uc.Filters(), None, buying=True)}
    away = 99
    near = {uc.pair(away, place["Laranite"]): 3.0, uc.pair(away, place["Agricium"]): 8.0}
    assert names(uc.SORT_NEAREST, True, away, near) == ["Laranite", "Agricium"]
    assert names(uc.SORT_NAME, True, away, near) == ["Agricium", "Laranite"]
    del near[uc.pair(away, place["Laranite"])]              # not known yet: last
    assert names(uc.SORT_NEAREST, True, away, near) == ["Agricium", "Laranite"]
    assert names(uc.SORT_NEAREST, True) == ["Agricium", "Laranite"]


# --- edges mutation testing found unpinned ----------------------------------

def _edge_data(buy, sell, *, stock=1000, demand=1000, boxes="1,2,4,8,16,32"):
    prices = [_price(7, 3, buy, 0, stock=stock, boxes=boxes),
              _price(7, 1, 0, sell, demand=demand, boxes=boxes)]
    return uc.build_commodity_data(prices, TERMINALS, VEHICLES, NOW)


def test_no_route_where_selling_pays_what_buying_cost():
    assert uc.routes(_edge_data(2500, 2500), [7], uc.Filters(), None, uc.HOLD_FULL,
                     None, None, {}) == []
    assert len(uc.routes(_edge_data(2500, 2501), [7], uc.Filters(), None, uc.HOLD_FULL,
                         None, None, {})) == 1


def test_a_route_with_stock_and_demand_for_exactly_the_hold_is_kept():
    ship = uc.Ship("Cutlass", 46, 16)
    hold = uc.Filters(stock=uc.STOCK_HOLD)
    exact = _edge_data(100, 200, stock=46, demand=46)
    assert [r.scu for r in uc.routes(exact, [7], hold, ship, uc.HOLD_FULL, None, None, {})] == [46]
    short = _edge_data(100, 200, stock=45, demand=46)
    assert uc.routes(short, [7], hold, ship, uc.HOLD_FULL, None, None, {}) == []


def test_a_place_with_stock_for_exactly_the_hold_is_listed():
    ship = uc.Ship("Cutlass", 46, 16)
    hold = uc.Filters(stock=uc.STOCK_HOLD)
    assert len(uc.buy_listings(_edge_data(100, 200, stock=46), 7, hold, ship, None, {})) == 1
    assert uc.buy_listings(_edge_data(100, 200, stock=45), 7, hold, ship, None, {}) == []


def test_a_cache_exactly_max_age_old_is_fetched_again(tmp_path):
    path = tmp_path / uc.COMMODITY_CACHE_FILE
    opener = _opener({uc.TERMINALS_URL: _ok(TERMINALS), uc.PRICES_URL: _ok(PRICES),
                      uc.VEHICLES_URL: _ok(VEHICLES)})
    uc.load_commodity_data(path, opener, now=NOW)
    asked = len(opener.calls)
    uc.load_commodity_data(path, opener, now=NOW)
    assert len(opener.calls) == asked
    uc.load_commodity_data(path, opener, now=NOW + uc.MAX_AGE_S)
    assert len(opener.calls) > asked


def test_a_free_commodity_fills_the_affordable_hold():
    ship = uc.Ship("Cutlass", 46, 16)
    assert uc.plan_for(ship, uc.HOLD_AFFORDABLE, 1000, 0).scu == 46
    assert uc.plan_for(ship, uc.HOLD_AFFORDABLE, 10, 1).scu == 10


def test_a_box_as_big_as_the_ships_largest_fits():
    data = _edge_data(100, 200, boxes="16,32")
    assert uc.fits_ship(data.prices[7][0], 16)
    assert not uc.fits_ship(data.prices[7][0], 8)


def test_the_price_sort_ignores_distances_even_with_a_place():
    data = _data()
    distances = {uc.pair(1, 3): 4.0, uc.pair(1, 4): 900.0}
    rows = uc.buy_listings(data, 7, uc.Filters(sort=uc.SORT_PRICE), None, 1, distances)
    assert [row.terminal.id for row in rows] == [4, 3]


def test_a_distance_keeps_the_time_it_was_first_fetched(tmp_path):
    path = tmp_path / uc.DISTANCE_CACHE_FILE
    opener = _opener(lambda url: _ok({"distance": 5}))
    uc.update_distances(path, opener, {(1, 2)}, now=NOW)
    uc.update_distances(path, opener, {(1, 3)}, now=NOW + 100)
    later = uc.read_distances(path, NOW + uc.DISTANCE_MAX_AGE_S + 50)
    assert later == {(1, 3): 5.0}
