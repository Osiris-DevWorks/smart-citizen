"""The SCO drawer's Commodity section (#630, ``src/gui/sco_commodity.py``),
offscreen with settings in ``tmp_profile``: the not-available line, the three
lists, the telemetry hand-over, the distance requests and the saved state."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui.sco_commodity import LIST_LEAST_HEIGHT, CommoditySection  # noqa: E402
from src.gui.sco_overlay import DEFAULT_OVERLAY_COLORS, drawer_panel_style  # noqa: E402
from src.gui.sco_tablet import Snapshot  # noqa: E402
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
    assert section.ship().name == section._ship.search.text() == "MISC Hull C"
    assert section._tags["ship"].isChecked()
    section.set_telemetry()
    assert section.ship().name == section._ship.search.text() == "Drake Cutlass Black"


class TestPlanningAhead:
    """Telemetry locked the lines it filled in, so one could only trade from where
    the player was, with what was in the wallet."""

    @pytest.fixture
    def places(self, section):
        section.show()
        first, second = (section.data.terminals[i].label() for i in (1, 3))
        section.set_telemetry(here=first, wallet=5000)
        return first, second

    def test_typing_in_a_line_takes_it_over_and_leaves_the_others(self, section, places):
        moved = []
        section.here_changed.connect(lambda: moved.append(section.here_from_game()))
        section._here.search.setText(places[1][:4])
        assert section.here().label() == places[0]          # until one is picked
        section._here.pick(places[1])
        assert section.here().label() == places[1] and not section.here_from_game()
        assert section._here.search.cursorPosition() == 0
        assert moved and moved[-1] is False
        ticked = {key: tag.isChecked() for key, tag in section._tags.items() if not tag.isHidden()}
        assert ticked == {"here": False, "wallet": True}
        # The game goes on, and what was typed stays.
        section.set_telemetry(here=places[0], wallet=7000)
        assert section._here.search.text() == places[1] and section._wallet.text() == "7000"
        assert section.wallet() == 7000

    def test_the_tick_goes_back_to_the_game_and_the_plan_is_kept(self, section, places):
        tick = section._tags["wallet"]
        tick.click()                                        # none of their own yet: the game's
        assert section.wallet() == 5000 and section._wallet.text() == "5000"
        section._wallet.setText("90000")
        section.set_telemetry(here=places[0], wallet=6000)
        assert section.wallet() == 90000
        tick.click()
        assert section.wallet() == 6000 and section._wallet.text() == "6000"
        tick.click()
        assert section.wallet() == 90000 and section._wallet.text() == "90000"

    def test_a_line_can_be_emptied(self, section, places):
        section._here.search.setText("")
        section._wallet.setText("")
        section.set_telemetry(here=places[0], wallet=6000)
        assert section.here() is None and section.wallet() is None
        assert not section.plans_from_here()

    def test_the_overlay_starts_with_the_games_values(self, section, places):
        section._here.pick(places[1])
        assert section.plans_from_here()
        assert [tag.text() for tag in section._tags.values()] == ["Auto fill"] * 3
        section.set_telemetry()                     # switched off: nothing to fill in with
        assert all(tag.isHidden() for tag in section._tags.values())
        assert section._here.search.text() == places[1]
        section.set_telemetry(here=places[0])
        section.follow_telemetry()
        assert section.here_from_game() and section._here.search.text() == places[0]
        assert section._tags["here"].isChecked()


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
    assert {row.text(2) for row in rows} >= {"12 Gm"}               # with its unit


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
    assert ("5 Gm", "4 Gm") in texts    # 1 Gm to the start, then 4 Gm of route
    # Buy at / Sell at rows give their distance from you as Trip, no Route.
    buys = tree.topLevelItem(1)
    assert all(buys.child(j).text(COL_ROUTE) == "" for j in range(buys.childCount()))
    section._here.pick(section.data.terminals[3].label())
    far = {tree.topLevelItem(i).child(j).text(COL_TRIP) for i in (1, 2)
           for j in range(tree.topLevelItem(i).childCount())}
    assert "Here" in far and "0 Gm" not in far          # as Item Search has it


def test_the_prices_view_lists_each_commoditys_best_buy_and_sell(section):
    """Amr 2026-12-19: plain prices for every commodity, not only routes."""
    section.set_data(_two_commodities())
    section._view_buttons[uc.VIEW_PRICES].click()
    groups = _groups(section)
    assert [title for title, _rows in groups] == [tr("sco.commodity_buy_all"),
                                                  tr("sco.commodity_sell_all")]
    for _title, rows in groups:
        assert [row.split(":")[0] for row in rows] == ["Agricium", "Laranite"]
    # One commodity: its whole lists.
    _filter(section, "Laranite")
    titles = [title for title, _rows in _groups(section)]
    assert titles == [tr("sco.commodity_buy"), tr("sco.commodity_sell")]
    assert AppSettings.get_sco_commodity()["view"] == uc.VIEW_PRICES
    section._view_buttons[uc.VIEW_ROUTES].click()
    assert _groups(section)[0][0].startswith(tr("sco.commodity_routes", scu=0).split("(")[0])


def _sorts(section) -> list:
    return [(button.text(), button.property("edge")) for button in section._sort_buttons.values()
            if not button.isHidden()]


def test_the_prices_have_sorts_of_their_own(section):
    """They were greyed out over the A to Z list, which nothing said."""
    routes = [("Profit", "first"), ("Trip", "mid"), ("Route", "last")]
    section.set_data(_two_commodities())
    section._sort_buttons[uc.SORT_ROUTE].click()
    assert _sorts(section) == routes and not section.tree.isColumnHidden(3)
    section._view_buttons[uc.VIEW_PRICES].click()
    assert _sorts(section) == [("Name", "first"), ("Price", "mid"), ("Trip", "last")]
    assert section.tree.isColumnHidden(3)                   # a price has no route
    assert section._hold_row.isHidden()                     # nor a load to size
    assert section.tree.headerItem().text(0) == "Place ▲"
    section._sort_buttons[uc.SORT_NEAREST].click()
    assert section.sorted_column() == 0                     # until a Location is set
    section._here.pick(section.data.terminals[1].label())
    assert section.sorted_column() == 2
    section._sort_buttons[uc.SORT_NAME].click()
    # One commodity's places have no names to go by: the best price, as before.
    _filter(section, "Laranite")
    assert _sorts(section) == [("Price", "first"), ("Trip", "last")]
    assert section.sorted_column() == 1 and section._sort_buttons[uc.SORT_PRICE].isChecked()
    # Each view keeps its own.
    section._view_buttons[uc.VIEW_ROUTES].click()
    assert not section._hold_row.isHidden()
    assert _sorts(section) == routes and section._sort_buttons[uc.SORT_ROUTE].isChecked()
    saved = AppSettings.get_sco_commodity()
    assert (saved["sort"], saved["prices_sort"]) == (uc.SORT_ROUTE, uc.SORT_NAME)


def _shown(section, data):
    section.setStyleSheet(drawer_panel_style(DEFAULT_OVERLAY_COLORS))
    section.resize(330, 700)
    section.show()
    section.set_data(data)
    section._here.pick(section.data.terminals[1].label())
    section.set_distances({uc.pair(a, b): 30.0 * (b - a) for a in range(1, 6)
                           for b in range(a + 1, 6)})
    return section.tree.header()


def _drawn(header, left, right):
    """Whether anything is drawn between *left* and *right* of the headings."""
    picture = QImage(header.size(), QImage.Format.Format_RGB32)
    picture.fill(QColor("black"))
    header.render(picture)
    return any(picture.pixelColor(x, y).lightness() > 70 for x in range(left, right)
               for y in range(2, picture.height() - 4))


@pytest.mark.parametrize("view", uc.VIEW_MODES)
def test_no_heading_moves_with_the_sort(section, view):
    """The arrow was part of the word, which it moved, and it made its column wider,
    which moved the ones before it."""
    header = _shown(section, _two_commodities())
    section._view_buttons[view].click()
    words, picked = {}, set()
    for mode in section._sort_modes():
        section._sort_buttons[mode].click()
        QApplication.processEvents()
        picked.add(section.sorted_column())
        shown = [c for c in range(4) if not header.isSectionHidden(c)]
        at = {c: header._word_at(c) for c in shown}
        for column, after in zip(shown, [*shown[1:], None]):
            words.setdefault(column, set()).add((at[column].left(), header.sectionSize(column)))
            assert _drawn(header, at[column].left(), at[column].right())
            free = at[after].left() if after else header.width()
            beside = _drawn(header, at[column].right() + 2, free - 1)
            assert beside == (column == section.sorted_column())
    assert len(picked) == 3 and all(len(at) == 1 for at in words.values())


def test_a_dragged_heading_is_drawn_under_the_mouse(section):
    """Qt has it drawn in a picture of its own for that."""
    header = _shown(section, _two_commodities())
    for column in range(4):
        picture = QImage(header.sectionSize(column), header.height(), QImage.Format.Format_RGB32)
        picture.fill(QColor("black"))
        painter = QPainter(picture)
        header.paintSection(painter, picture.rect(), column)
        painter.end()
        assert any(picture.pixelColor(x, y).lightness() > 70 for x in range(picture.width())
                   for y in range(2, picture.height() - 4))


def test_a_line_the_game_fills_in_has_no_x(section):
    """Only once the line is the player's, so that a stray click takes none from the game. On
    the tablet's page too, where the browser draws an X of its own."""
    section.resize(700, 700)
    section.show()
    section.set_telemetry(here=section.data.terminals[1].label(), ship="MISC Hull C", wallet=7000)
    boxes = {"here": section._here.search, "ship": section._ship.search, "wallet": section._wallet}
    for key, box in boxes.items():
        tag, filled = section._tags[key], box.text()
        assert filled and box.clear_button.isHidden() and Snapshot().widget_node(box)["filled"]
        tag.click()
        assert box.text() == filled and not box.clear_button.isHidden()
        assert not Snapshot().widget_node(box)["filled"]
        box.clear_button.click()
        assert box.text() == "" and section.state[key] in ("", None) and not tag.isChecked()
        tag.click()
        assert box.text() == filled and box.clear_button.isHidden()
        box.insert("1")                                     # the first key makes it the player's
        assert not tag.isChecked() and not box.clear_button.isHidden()


def test_a_heading_stands_over_what_most_numbers_take(section):
    """One long price makes the column wide, and the others are at its right end."""
    data = _two_commodities()
    header = _shown(section, data)
    section._view_buttons[uc.VIEW_PRICES].click()
    letters, numbers = header.fontMetrics().horizontalAdvance, ["6,840", "1,015", "72,214"]
    end = header.sectionViewportPosition(1) + header.sectionSize(1) - header._beside()
    for texts in (numbers, [*numbers, "123,456,789"]):
        header.set_numbers(1, texts)
        most = letters(sorted(texts, key=len)[len(texts) // 2])
        word = header._word_at(1)
        middle = min(end - most / 2, end - word.width() / 2)
        assert abs(word.left() + word.width() / 2 - middle) <= 1
    assert header.sectionSizeFromContents(1).width() > letters("123,456,789")


def test_a_column_has_room_for_every_sort_there_is(section):
    """By Trip and by Route the best profit may not be in the list, whose column got narrower."""
    numbers, seen = section.tree.header()._numbers, []
    for mode in uc.SORT_MODES:
        section._sort_buttons[mode].click()
        seen.append(numbers[1])
    assert seen[0] == seen[1] == seen[2]
    profits = {re.sub(r"\d", "0", f"+{route.profit:,.0f}")
               for route in uc.routes(section.data, None, uc.Filters(), None)}
    assert profits and profits <= set(seen[0])
    section._view_buttons[uc.VIEW_PRICES].click()
    assert numbers[1] and not profits & set(numbers[1])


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
                if button.grab().toImage().pixelColor(2, button.height() // 2).name()
                == QColor(colors.accent).name()]
    rows = section._view_buttons, section._hold_buttons, section._sort_buttons
    assert [filled(row) for row in rows] == [
        [uc.VIEW_ROUTES], [uc.HOLD_AFFORDABLE], [uc.SORT_PRICE]]
    section._hold_buttons[uc.HOLD_FULL].click()
    section._sort_buttons[uc.SORT_NEAREST].click()
    section._hold_buttons[uc.HOLD_FULL].click()         # once more changes nothing
    assert [filled(row) for row in rows] == [[uc.VIEW_ROUTES], [uc.HOLD_FULL], [uc.SORT_NEAREST]]
    section.set_data(_two_commodities())
    section._view_buttons[uc.VIEW_PRICES].click()
    assert filled(section._view_buttons) == [uc.VIEW_PRICES]
    assert filled(section._sort_buttons) == [uc.SORT_NAME]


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
