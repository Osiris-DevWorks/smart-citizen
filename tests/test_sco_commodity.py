"""The SCO drawer's Commodity section (#630, ``src/gui/sco_commodity.py``),
offscreen with settings in ``tmp_profile``: the not-available line, the three
lists, the telemetry hand-over, the distance requests and the saved state."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui.sco_commodity import LIST_LEAST_HEIGHT, CommoditySection  # noqa: E402
from src.gui.sco_overlay import DEFAULT_OVERLAY_COLORS, drawer_panel_style  # noqa: E402
from src.utils import uex_commodities as uc  # noqa: E402
from src.utils.i18n import tr  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.test_uex_commodities import (  # noqa: E402
    NOW,
    PRICES,
    TERMINALS,
    VEHICLES,
    _two_commodities,
)

pytestmark = [pytest.mark.unit]


@pytest.fixture
def section(qapp, tmp_profile):
    widget = CommoditySection()
    widget.set_data(uc.build_commodity_data(PRICES, TERMINALS, VEHICLES, NOW))
    yield widget
    widget.deleteLater()


def _groups(section):
    tree = section.tree
    groups = []
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        groups.append((top.text(0), [top.child(j).text(0) for j in range(top.childCount())]))
    return groups


def test_the_not_available_line_shows_until_telemetry_gives_a_value(section):
    section.show()
    assert section._no_telemetry.isVisible()
    assert section._no_telemetry.text() == tr("sco.commodity_no_telemetry")
    section.set_telemetry(wallet=5000)
    assert not section._no_telemetry.isVisible()
    assert section._tags["wallet"].isVisible() and not section._tags["here"].isVisible()
    section.set_telemetry()
    assert section._no_telemetry.isVisible()


def test_in_a_short_panel_the_list_gives_way_before_the_boxes(section):
    """On a 720 line screen with the drawer at top centre: the boxes over the
    list were squeezed to half a line while it kept its own height."""
    boxes = [section._commodity, *(picker.search for picker in (section._here, section._ship)),
             section._wallet]
    section.resize(324, 700)
    section.show()
    whole, short = [box.height() for box in boxes], 0
    for height in range(700, 200, -4):
        section.resize(324, height)
        QApplication.processEvents()
        if section.tree.height() > LIST_LEAST_HEIGHT:
            assert [box.height() for box in boxes] == whole, height
        else:
            short += 1
    assert short and section.tree.height() == LIST_LEAST_HEIGHT


def test_no_commodity_shows_every_commoditys_best_routes(section):
    """#630 (Amr): nothing has to be typed. With no commodity picked the tab
    holds the best routes of all of them, each row named."""
    section.set_data(_two_commodities())
    groups = _groups(section)
    assert [title for title, _ in groups] == [tr("sco.commodity_all_routes_per_scu")]
    assert groups[0][1][0].startswith("Agricium: ")
    assert any(row.startswith("Laranite: ") for row in groups[0][1])
    assert section._note.text().startswith(tr("sco.commodity_start"))


def _filter(section, text):
    """Type *text* in the commodity box and let its short wait run out."""
    section._commodity.setText(text)
    assert section._filter_timer.isActive()
    section._filter_timer.stop()
    section._filter_timer.timeout.emit()


def test_the_box_is_a_keyword_filter_not_a_picker(section):
    """#630 (Amr): typing filters the routes of every commodity by name;
    nothing is picked from a list."""
    section.set_data(_two_commodities())
    _filter(section, "i")  # both names hold it: routes of both, named
    groups = _groups(section)
    assert [title for title, _ in groups] == [tr("sco.commodity_routes_per_scu")]
    assert {row.split(":")[0] for row in groups[0][1]} == {"Agricium", "Laranite"}
    _filter(section, "aran")
    groups = _groups(section)
    assert groups[0][0] == tr("sco.commodity_routes_per_scu")
    assert not groups[0][1][0].startswith("Laranite: ")
    assert AppSettings.get_sco_commodity()["commodity"] == "aran"
    _filter(section, "")
    assert _groups(section)[0][0] == tr("sco.commodity_all_routes_per_scu")
    _filter(section, "gold")
    assert _groups(section) == [(tr("sco.commodity_unknown"), [])]


def test_a_filter_leaving_one_commodity_lists_routes_buys_and_sells(section):
    _filter(section, "laranite")
    groups = _groups(section)
    assert [title for title, _ in groups] == [
        tr("sco.commodity_routes_per_scu"), tr("sco.commodity_buy"), tr("sco.commodity_sell")]
    assert groups[1][1][0].startswith("Ruin Station")
    assert groups[2][1][0] == "Area 18 TDD"
    assert AppSettings.get_sco_commodity()["commodity"] == "laranite"


def test_telemetry_values_win_over_the_players_own(section):
    _filter(section, "Laranite")
    section._ship.pick("Drake Cutlass Black")
    section.set_telemetry(ship="MISC Hull C")
    assert section.ship().name == "MISC Hull C"
    assert section._ship.search.isReadOnly()
    section.set_telemetry()
    assert section.ship().name == "Drake Cutlass Black"


def test_distances_are_asked_once_for_the_rows_shown(section):
    # The all-commodities start already asked for its rows' pairs.
    asked = [set(section._asked)]
    section.distances_wanted.connect(asked.append)
    _filter(section, "Laranite")
    section._here.pick(section.data.terminals[1].label())
    wanted = set().union(*asked)
    assert {uc.pair(1, 2), uc.pair(1, 3), uc.pair(1, 4)} <= wanted
    count = len(asked)
    section.render()
    assert len(asked) == count
    section.set_distances({uc.pair(1, 3): 12.5})
    rows = [section.tree.topLevelItem(1).child(j) for j in range(2)]
    assert "12" in " ".join(row.text(2) for row in rows)


def test_trip_and_route_columns_and_the_sorted_header(section):
    """#630 (Amr): Trip and Route columns, sortable beside Profit; the sorted
    column's header carries the arrow."""
    from src.gui.sco_commodity import COL_PRICE, COL_ROUTE, COL_TRIP
    tree = section.tree
    assert tree.columnCount() == 4
    header = tree.headerItem()
    assert header.text(COL_PRICE).endswith("▼")
    assert header.text(COL_TRIP) == tr("sco.commodity_col_trip")
    section._sort_buttons[uc.SORT_ROUTE].click()
    assert header.text(COL_ROUTE).endswith("▲") and not header.text(COL_PRICE).endswith("▼")
    # Trip with nowhere set still sorts by profit, so the arrow stays on aUEC.
    section._sort_buttons[uc.SORT_NEAREST].click()
    assert section.sorted_column() == COL_PRICE
    _filter(section, "Laranite")
    section._here.pick(section.data.terminals[1].label())
    assert section.sorted_column() == COL_TRIP and header.text(COL_TRIP).endswith("▲")
    section.set_distances({uc.pair(1, 3): 1.0, uc.pair(1, 2): 2.0, uc.pair(2, 3): 4.0})
    routes = tree.topLevelItem(0)
    texts = {(routes.child(j).text(COL_TRIP), routes.child(j).text(COL_ROUTE))
             for j in range(routes.childCount())}
    assert ("5.0", "4.0") in texts   # 1 Gm to the start, then 4 Gm of route
    # Buy at / Sell at rows give their distance from you as Trip, no Route.
    buys = tree.topLevelItem(1)
    assert all(buys.child(j).text(COL_ROUTE) == "" for j in range(buys.childCount()))


def test_the_prices_view_lists_each_commoditys_best_buy_and_sell(section):
    """Amr 2026-12-19: plain prices for every commodity, not only routes."""
    section.set_data(_two_commodities())
    section._view_buttons[uc.VIEW_PRICES].click()
    groups = _groups(section)
    assert [title for title, _rows in groups] == [tr("sco.commodity_buy_all"),
                                                  tr("sco.commodity_sell_all")]
    for _title, rows in groups:
        assert [row.split(":")[0] for row in rows] == ["Agricium", "Laranite"]
    assert not section._sort_buttons[uc.SORT_PRICE].isEnabled()
    assert section.sorted_column() == -1
    # One commodity: its whole lists, sortable again.
    _filter(section, "Laranite")
    titles = [title for title, _rows in _groups(section)]
    assert titles == [tr("sco.commodity_buy"), tr("sco.commodity_sell")]
    assert section._sort_buttons[uc.SORT_PRICE].isEnabled()
    assert AppSettings.get_sco_commodity()["view"] == uc.VIEW_PRICES
    section._view_buttons[uc.VIEW_ROUTES].click()
    assert _groups(section)[0][0].startswith(tr("sco.commodity_routes", scu=0).split("(")[0])


def test_the_picked_button_of_each_row_is_filled(section):
    """One could not tell which of Routes and Prices, of the two holds and of the
    three sorts was on."""
    colors = DEFAULT_OVERLAY_COLORS
    section.setStyleSheet(drawer_panel_style(colors))
    section.resize(320, 700)
    section.show()

    def filled(buttons) -> list:
        """The modes whose button has the accent under its text."""
        return [mode for mode, button in buttons.items()
                if button.grab().toImage().pixelColor(5, button.height() // 2).name()
                == QColor(colors.accent).name()]
    rows = section._view_buttons, section._hold_buttons, section._sort_buttons
    assert [filled(row) for row in rows] == [
        [uc.VIEW_ROUTES], [uc.HOLD_AFFORDABLE], [uc.SORT_PRICE]]
    section._hold_buttons[uc.HOLD_FULL].click()
    section._sort_buttons[uc.SORT_NEAREST].click()
    section._hold_buttons[uc.HOLD_FULL].click()         # once more changes nothing
    assert [filled(row) for row in rows] == [[uc.VIEW_ROUTES], [uc.HOLD_FULL], [uc.SORT_NEAREST]]
    section.set_data(_two_commodities())
    section._view_buttons[uc.VIEW_PRICES].click()       # all of them, A to Z: no sort
    assert filled(section._view_buttons) == [uc.VIEW_PRICES]
    assert not section._sort_buttons[uc.SORT_NEAREST].isEnabled()
    assert filled(section._sort_buttons) == []


def test_refresh_asks_again(section):
    forced = []
    section.refresh_requested.connect(forced.append)
    section._refresh.click()
    assert forced == [True]


def test_state_is_restored(qapp, tmp_profile):
    AppSettings.set_sco_commodity({"commodity": "Laranite", "hold": uc.HOLD_FULL,
                                   "sort": uc.SORT_NEAREST, "wallet": 900})
    widget = CommoditySection()
    assert widget._commodity.text() == "Laranite"
    assert widget._hold_buttons[uc.HOLD_FULL].isChecked()
    assert widget._sort_buttons[uc.SORT_NEAREST].isChecked()
    assert widget._wallet.text() == "900"
    widget.deleteLater()


def test_the_drawer_has_a_commodity_tab_and_its_own_switch(qapp, tmp_profile):
    from src.gui.sco_overlay import SECTION_ICONS, BlueprintDrawer
    assert list(SECTION_ICONS)[3] == "commodity"           # then #636's ship, player, info
    assert AppSettings.SCO_DRAWER_SECTION_PREFIX + "commodity" in AppSettings.SCO_OPTION_SETTING
    drawer = BlueprintDrawer()
    asked = []
    drawer.commodity_refresh_requested.connect(asked.append)
    drawer.open_section("commodity")
    assert drawer._sections.currentWidget() is drawer.commodity
    drawer.commodity._refresh.click()
    assert True in asked
    drawer.deleteLater()
