"""The SCO drawer's Earnings tab and what runs its session
(``src/gui/sco_earnings.py``). The sums are in ``test_earnings.py``."""
from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import pytest
from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette, QPen
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from src.gui.sco_earnings import (
    RATE_COLOR, EarningsKeeper, EarningsSection, earnings_icon, short_money,
)
from src.gui.sco_icons import draw_icon
from src.gui.sco_overlay import OverlayColors
from src.gui.sco_telemetry import (
    DASH, STATUS_LIVE, STATUS_NO_FEED, STATUS_OFF, STATUS_WAITING,
)
from src.utils.dcb_items import dump_items
from src.utils.earnings import (
    CARGO, CLAIM, ENDED, ITEM, NONE, OTHER, RUNNING, WAITING, EarningsSummary, Move, Payout,
)
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.test_earnings import T0, bought, end, note, seen, sold

EVENING = datetime(2026, 12, 20, 21, 34).timestamp()
HAULED, SPENT, PAID = Move(96_000, 0, 1000), Move(-20_000, 0, 3000), Move(52_500, 0, 5000)
BUSY = EarningsSummary(
    state=RUNNING, wallet=3_412_750, seconds=5040, earned=612_500, spent=148_200,
    per_hour=437_500, net_per_hour=331_643, missions=5, moves=(HAULED, SPENT, PAID), payouts=(
        Payout(("Bounty",), 52_500, EVENING, EVENING - 36 * 60, (PAID,)),
        Payout(("Haul", "Haul 2", "Haul 3"), 96_000, EVENING - 60, None, (HAULED,)),
        Payout(("",), None, EVENING - 120)))


@pytest.fixture
def section(qapp, tmp_profile, english_ui):
    made = EarningsSection()
    yield made
    made.deleteLater()


def rows(section):
    tree = section.tree
    return [tuple(tree.topLevelItem(i).text(column) for column in range(3))
            for i in range(tree.topLevelItemCount())]


def values(section):
    return {name: label.text() for name, label in
            (*section._values.items(), ("net", section._net), ("missions", section._count))}


def test_the_session_as_it_stands(section):
    section.show_earnings(STATUS_LIVE, BUSY)
    assert section._wallet.text() == "3,412,750"
    assert values(section) == {"earned": "612,500", "spent": "148,200", "net": "+464,300",
                               "per_hour": "437,500", "missions": "5"}
    assert rows(section) == [
        ("Bounty", "+52,500", "20:58 \u2192 21:34"), ("Haul and 2 more", "+96,000", "21:33"),
        (tr("sco.earnings_unnamed"), DASH, "21:32")]
    assert section.tree.topLevelItem(1).toolTip(0) == "Haul\nHaul 2\nHaul 3"
    assert section.button.text() == tr("sco.earnings_stop") and not section.message_text()
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, spent=700_000))
    assert values(section)["net"] == "-87,500"


@pytest.mark.parametrize("amount, says", [
    (None, DASH), (0, "0"), (9_999_999, "9,999,999"), (12_640_000, "12.6M"),
    (1_250_000_000, "1,250.0M")])
def test_a_tile_has_the_whole_figure_in_its_tooltip(section, amount, says):
    """That each has room on it is in ``test_sco_drawer_fits.py``."""
    assert short_money(amount) == says
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, earned=amount or 0))
    assert f"{amount or 0:,}" in section._tiles["earned"].toolTip()
    assert tr("sco.earnings_per_hour_tip") in section._tiles["per_hour"].toolTip()


@pytest.mark.parametrize("status, state, says, button, works", [
    (STATUS_LIVE, NONE, "sco.earnings_press_start", "start", True),
    (STATUS_LIVE, ENDED, "sco.earnings_press_start", "start", True),
    (STATUS_LIVE, WAITING, "sco.earnings_paused", "stop", True),
    (STATUS_WAITING, WAITING, "sco.earnings_paused", "stop", True),
    (STATUS_WAITING, NONE, "sco.telemetry_waiting_game", "start", True),
    (STATUS_NO_FEED, WAITING, "sco.telemetry_no_feed", "stop", True),
    (STATUS_OFF, NONE, "sco.telemetry_off", "start", False),
    (STATUS_OFF, WAITING, "sco.telemetry_off", "stop", True),
])
def test_it_says_what_the_player_has_to_do(section, status, state, says, button, works):
    section.show_earnings(status, EarningsSummary(state=state))
    assert section._message.text() == tr(says)
    assert section.button.text() == tr(f"sco.earnings_{button}")
    assert section.button.isEnabled() is works


@pytest.mark.parametrize("played, says, share", [
    (0, "In 5 min", 0.0), (59, "In 5 min", 59 / 300), (60, "In 4 min", 0.2),
    (241, "In 1 min", 241 / 300), (299.9, "In 1 min", 299.9 / 300)])
@pytest.mark.parametrize("state", [RUNNING, WAITING])
def test_per_hour_says_how_long_it_takes_yet(section, played, says, share, state):
    section.show_earnings(STATUS_LIVE, EarningsSummary(state=state, seconds=played, earned=9))
    assert values(section)["per_hour"] == says
    assert section._tiles["per_hour"].waited == pytest.approx(share)
    assert section._tiles["earned"].waited is None and values(section)["earned"] == "9"


def test_nothing_moves_as_the_number_takes_the_place_of_the_wait(section):
    section.resize(324, 700)
    section.show()
    early = dataclasses.replace(BUSY, seconds=200.0, per_hour=None)
    places = []
    for summary in (early, BUSY, early):
        section.show_earnings(STATUS_LIVE, summary)
        QApplication.processEvents()
        places.append([(part.y(), part.height()) for part in (
            section._tiles["per_hour"], section._values["per_hour"], section._captions["per_hour"],
            section._missions)])
    assert places[0] == places[1] == places[2]


def test_a_session_that_ended_before_that_waits_for_nothing(section):
    section.show_earnings(STATUS_LIVE, EarningsSummary(state=RUNNING, seconds=90.0))
    section.show_earnings(STATUS_LIVE, EarningsSummary(state=ENDED, seconds=90.0))
    assert values(section)["per_hour"] == DASH and section._tiles["per_hour"].waited is None
    assert section._tiles["per_hour"].property("waits") == "false"


def test_the_tick_shows_the_net_per_hour_beside_the_net(section):
    section.resize(900, 700)                # the tests' own letters are wide
    section.show()
    section.show_earnings(STATUS_LIVE, BUSY)
    line = section._net_rate
    before = section.graph.geometry(), section.tree.geometry()
    assert not line.isVisible()
    section.net_per_hour.click()
    assert AppSettings.get_sco_earnings_net_per_hour() is True
    assert line.isVisible() and line.text() == "331,643 per hour"
    QApplication.processEvents()
    assert (section.graph.geometry(), section.tree.geometry()) == before    # nothing moves
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, net_per_hour=-12_640_000))
    assert line.text() == "-12.6M per hour" and line.toolTip() == "-12,640,000"
    section.show_earnings(STATUS_LIVE, dataclasses.replace(
        BUSY, seconds=60.0, per_hour=None, net_per_hour=None))
    assert not line.isVisible()                             # the tile says when it can be told


def test_the_gear_opens_the_settings_over_the_button(section):
    section.resize(324, 700)
    section.show()
    section.show_earnings(STATUS_LIVE, BUSY)
    ticks = section.net_per_hour, section.auto_start, section.track_missions, section.combine
    assert not section.options.isVisible() and section.gear.toolTip() == "Settings"
    room = section.tree.height()
    section.gear.click()
    assert pump_until(lambda: section.tree.height() < room)
    tops = [box.mapTo(section, QPoint(0, 0)).y() for box in ticks]
    assert tops == sorted(tops) and tops[-1] < section.button.y()
    assert section.gear.height() == section.button.height()
    # All of the line ticks the box at its end.
    box = section.net_per_hour
    off = box.grab().toImage()
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=box.rect().center())
    assert box.isChecked() and AppSettings.get_sco_earnings_net_per_hour() is True
    assert box.grab().toImage() != off
    box.click()
    assert box.grab().toImage() == off
    QTest.mousePress(box, Qt.MouseButton.LeftButton)        # let go of beside it is no click
    QTest.mouseRelease(box, Qt.MouseButton.LeftButton, pos=QPoint(-20, 5))
    assert not box.isChecked()
    longest = ticks[-1]                      # goes on in a second line where it has to
    line = longest.sizeHint()
    assert longest.heightForWidth(line.width() - 9) > line.height()
    section.gear.click()
    assert pump_until(lambda: section.tree.height() == room)


def test_the_net_per_hour_goes_under_the_net_where_there_is_no_room(section):
    host = QWidget()                        # a window would never get narrower than its texts
    section.setParent(host)
    host.show()
    section.show()
    section.net_per_hour.setChecked(True)
    section.show_earnings(STATUS_LIVE, dataclasses.replace(
        BUSY, earned=9_888_888, spent=0, net_per_hour=8_888_888))
    net, line = section._net, section._net_rate
    needs = section._net_line_width() + section._card_edges()
    for width, under in ((needs + 1, False), (needs - 1, True), (needs + 1, False)):
        section.resize(width, 700)
        assert pump_until(lambda: (line.y() >= net.geometry().bottom()) is under), width
        assert line.width() >= line.sizeHint().width() and net.width() >= net.sizeHint().width()
    section.setParent(None)


def test_the_figures_stay_once_a_session_has_ended(section):
    section.show_earnings(STATUS_WAITING, EarningsSummary(state=ENDED, earned=500, seconds=60))
    assert values(section)["earned"] == "500"
    section.show_earnings(STATUS_WAITING, EarningsSummary())
    assert set(values(section).values()) == {DASH}


def test_what_was_not_a_missions_pay_says_what_it_was(section):
    section.item_name = {"item_Name_Focus": "Focus II Module\\n", "item_Name_None": ""}.get
    section.show_earnings(STATUS_LIVE, EarningsSummary(state=RUNNING, payouts=(
        Payout((), 25_000, EVENING, kind=OTHER), Payout((), 18_400, EVENING, kind=CARGO),
        Payout(("item_Name_Focus",), 1_084, EVENING, kind=ITEM),
        Payout(("item_Name_None",), 7, EVENING, kind=ITEM))))
    assert rows(section) == [
        ("Unknown income", "+25,000", "21:34"), ("Cargo sold", "+18,400", "21:34"),
        ("Sold: Focus II Module", "+1,084", "21:34"), ("Unknown income", "+7", "21:34")]
    assert section.tree.topLevelItem(2).toolTip(0) == "Sold: Focus II Module"


def test_the_switch_shows_what_was_spent_and_back(section):
    section.item_name = {"item_Name_Arms": "ADP Arms Dark Red"}.get
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, spending=(
        Payout((), -109_845, EVENING, kind=CLAIM), Payout((), -66_862, EVENING, kind=CARGO),
        Payout(("item_Name_Arms",), -1_559, EVENING, kind=ITEM),
        Payout((), -5, EVENING, kind=OTHER))))
    earned, buttons = rows(section), section._list_buttons
    assert buttons["earned"].isChecked() and len(earned) == 3
    buttons["spent"].click()
    assert rows(section) == [
        ("Ship claim", "-109,845", "21:34"), ("Cargo bought", "-66,862", "21:34"),
        ("Bought: ADP Arms Dark Red", "-1,559", "21:34"), ("Unknown expense", "-5", "21:34")]
    assert not buttons["earned"].isChecked()
    tips = [section.tree.topLevelItem(row).toolTip(0) for row in (2, 3)]
    assert tips == ["Bought: ADP Arms Dark Red", tr("sco.earnings_unknown_expense_tip")]
    buttons["earned"].click()
    assert rows(section) == earned


def test_combined_they_are_one_list_without_the_switch(section):
    section.show()
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, spending=(
        Payout((), -66_862, EVENING - 90, kind=CARGO),)))
    section._list_buttons["spent"].click()
    QApplication.processEvents()
    apart, place = rows(section), section._switch.geometry()
    section.combine.click()
    QApplication.processEvents()
    assert AppSettings.get_sco_earnings_combined() is True
    assert [pay for _name, pay, _times in rows(section)] == ["+52,500", "+96,000", "-66,862", DASH]
    assert not section._switch.isVisible()
    assert section._header.isVisible() and section._header.text() == "Transactions"
    assert section._header.geometry() == place              # so the list stays where it is
    assert section._tiles["earned"].isVisible() and section._tiles["spent"].isVisible()
    section.refresh_options()                       # as at a start
    assert section.combine.isChecked()
    section.combine.click()
    assert section._switch.isVisible() and not section._header.isVisible()
    assert rows(section) == apart                   # the one picked before


def test_without_the_missions_their_box_goes_and_the_income_stays(section):
    section.show()
    section.show_earnings(STATUS_LIVE, BUSY)
    section.track_missions.click()
    assert AppSettings.get_sco_earnings_missions() is False
    assert not section._missions.isVisible()
    assert section._switch.isVisible() and len(rows(section)) == 3
    section.track_missions.click()
    assert section._missions.isVisible()


def test_a_list_that_is_the_same_is_left_alone(section):
    section.show_earnings(STATUS_LIVE, BUSY)
    first = section.tree.topLevelItem(0)
    section.show_earnings(STATUS_LIVE, BUSY)
    assert section.tree.topLevelItem(0) is first


def test_a_long_name_goes_on_in_a_second_line(section):
    long = Payout(("Direct Cargo Haul to Baijini Point from Port Tressler", "b", "c"),
                  96_000, EVENING)
    section.resize(324, 700)
    section.show()
    section.show_earnings(STATUS_LIVE, EarningsSummary(
        state=RUNNING, payouts=(Payout(("Haul",), 1, EVENING), long)))
    tree, line = section.tree, section.tree.fontMetrics().height()

    def height(row):
        return tree.visualItemRect(tree.topLevelItem(row)).height()
    assert pump_until(lambda: height(1) - height(0) >= line - 1)
    section.resize(1000, 700)                   # and in a wide window it is one again
    assert pump_until(lambda: height(1) == height(0))


def test_an_estimate_says_so_under_the_pay(section):
    pays = [Payout(("Haul",), 500, EVENING, sure=sure) for sure in (True, False)]
    section.resize(324, 700)
    section.show()
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, payouts=tuple(pays)))
    assert names(section) == ["Haul", "Haul\n" + tr("sco.earnings_estimated")]
    tree = section.tree
    plain, noted = (tree.topLevelItem(row) for row in (0, 1))
    assert noted.toolTip(0) == "Haul"
    assert pump_until(lambda: tree.visualItemRect(noted).height()
                      > tree.visualItemRect(plain).height() + tree.fontMetrics().height() * 0.7)
    whole = tree.viewport().grab().toImage()
    noted.setText(0, "Haul\n ")                    # the same height with nothing on its line
    assert tree.viewport().grab().toImage() != whole


# -- the graph -------------------------------------------------------------------

AREA = QRectF(0, 0, 504, 100)


def test_the_graph_steps_with_the_wallet(section):
    section.show_earnings(STATUS_LIVE, BUSY)
    steps = [(move, round(start.x()), round(start.y()), round(stop.y()))
             for move, start, stop in section.graph.steps(AREA)]
    # From 0 at the bottom to 128,500 at the top, over 5,040 seconds.
    assert steps == [(None, 0, 100, 100), (HAULED, 100, 100, 25), (SPENT, 300, 25, 41),
                     (PAID, 500, 41, 0), (None, 504, 0, 0)]


def test_a_dot_is_money_that_came_in_and_one_for_a_batch(section):
    batch = tuple(Move(10, 0, 1000 + second) for second in range(3))
    section.show_earnings(STATUS_LIVE, dataclasses.replace(
        BUSY, moves=(SPENT, *batch, PAID, Move(5, 0, 5010)), payouts=(
            Payout(("One",), 52_500, EVENING, None, (PAID,)),
            *(Payout(("Haul",), 10, EVENING, None, (move,)) for move in batch))))
    graph = section.graph
    steps = graph.steps(AREA)
    dots = graph.dots(steps, 1.0)
    assert dots == [steps[4][2], steps[5][2]]   # the last of the batch, and the other one


@pytest.mark.parametrize("moves", [(), (Move(-5, 0, 0.0),), (Move(5, 0, 9e9),)])
def test_the_graph_draws_whatever_there_is(section, moves):
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, seconds=0.0, moves=moves,
                                                           payouts=()))
    steps = section.graph.steps(AREA)
    assert all(AREA.contains(stop) or stop.y() in (0, 100) for _m, _s, stop in steps)
    section.resize(324, 700)
    assert not section.grab().isNull()


def test_the_games_sign_is_before_the_balance_and_the_net_while_there_is_one(section):
    section.show()
    for wallet, state in ((None, NONE), (5, NONE), (None, WAITING), (5, RUNNING)):
        section.show_earnings(STATUS_LIVE, EarningsSummary(wallet=wallet, state=state))
        assert section._wallet_sign.isVisible() is (wallet is not None)
        assert section._net_sign.isVisible() is (state != NONE)
    QApplication.processEvents()
    for sign, number in ((section._wallet_sign, section._wallet),
                         (section._net_sign, section._net)):
        gap = number.mapTo(section, number.rect().topLeft()).x() - sign.mapTo(
            section, sign.rect().topRight()).x()
        assert 0 < gap <= 9 and sign.height() == number.height()
        # Level with the digits: on their line, and as tall as they are.
        metrics, place = number.fontMetrics(), sign.digits()
        line = (number.height() - metrics.height()) / 2 + metrics.ascent()
        assert abs(place.bottom() - line) <= 1 and abs(place.height() - metrics.capHeight()) <= 1


@pytest.mark.parametrize("theme, gain, loss", [
    ("odw", "#5cff8a", "#e85f4f"), ("light", "#0a5224", "#8f1510")])
def test_the_net_shows_by_its_color_whether_money_was_made(section, theme, gain, loss):
    section.apply_colors(OverlayColors.for_theme(theme))
    plain = section._wallet.palette().color(QPalette.ColorRole.WindowText).name()
    for earned, spent, color in ((5, 2, gain), (2, 5, loss), (5, 5, plain), (5, 2, gain)):
        section.show_earnings(STATUS_LIVE, EarningsSummary(
            state=RUNNING, earned=earned, spent=spent))
        shown = section._net.palette().color(QPalette.ColorRole.WindowText).name()
        assert shown == color, (earned, spent)
    section.show_earnings(STATUS_LIVE, EarningsSummary())
    assert section._net.property("way") == ""


def test_the_games_sign_is_even_and_fits_an_icons_grid(qapp):
    sign, middle = earnings_icon(), QPointF(12, 12)
    assert abs(sign.boundingRect().height() - 18) < .01
    # Each point has its mirrored ones, so the four quarters are the same.
    points = {(round(at.x - 12, 3), round(at.y - 12, 3))
              for at in map(sign.elementAt, range(sign.elementCount()))}
    assert len(points) > 60 and all({(-x, y), (x, -y)} <= points for x, y in points)
    # A ring with an empty middle, and a ray to each corner.
    assert not sign.contains(middle)
    for x, y in ((0, -6), (6, 0), (0, 6), (-6, 0),
                 (6.5, 7.3), (-6.5, 7.3), (6.5, -7.3), (-6.5, -7.3)):
        assert sign.contains(middle + QPointF(x, y)), (x, y)


@pytest.mark.parametrize("off", [0, .2, .37, .5, .81])
@pytest.mark.parametrize("ratio", [1, 1.25, 1.5, 1.75, 2, 2.5])
def test_a_small_sign_is_sharp_and_the_same_on_every_side(qapp, ratio, off):
    """As the drawer's tab draws it on a screen of that scaling, wherever it comes to lie."""
    size = 60
    shown = QImage(size, size, QImage.Format.Format_ARGB32)
    shown.fill(0)
    painter = QPainter(shown)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(5 + off, 6 + off / 2)
    painter.scale(14 / 24 * ratio, 14 / 24 * ratio)
    draw_icon(painter, earnings_icon(), QPen(QColor(RATE_COLOR)))
    painter.end()
    rows = [[shown.pixelColor(x, y).alpha() for x in range(size)] for y in range(size)]
    rows = [row for row in rows if any(row)]
    columns = [column for column in zip(*rows) if any(column)]
    for lines in (rows, columns):
        for line, mirrored in zip(lines, reversed(lines)):
            assert all(abs(a - b) <= 4 for a, b in zip(line, mirrored))
        # Through the middle the ring begins with a full pixel: no faint one before it.
        half = lines[len(lines) // 2]
        assert next(alpha for alpha in half if alpha) > 250
    assert not columns[len(columns) // 2][len(rows) // 2]


@pytest.mark.parametrize("off", [0, .25, .5, .75])
def test_the_sign_is_the_same_wherever_it_is_drawn(qapp, off):
    """Half a pixel off, it must not go up in one place and down in the next: the Preview
    picture would differ from the drawer."""
    for tall in range(8, 40):
        pictures = []
        for place in (5, 6):
            shown = QImage(60, 60, QImage.Format.Format_ARGB32)
            shown.fill(0)
            painter = QPainter(shown)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(place + off, place + off)
            painter.scale(tall / 18, tall / 18)
            draw_icon(painter, earnings_icon(), QPen(QColor(RATE_COLOR)))
            painter.end()
            pictures.append(shown.copy(place, place, 50, 50))
        assert pictures[0] == pictures[1], tall


def test_the_graph_shows_once_there_is_a_session(section):
    section.show()
    section.show_earnings(STATUS_LIVE, EarningsSummary(wallet=5))
    assert not section.graph.isVisible()
    section.show_earnings(STATUS_WAITING, EarningsSummary(state=ENDED))
    assert section.graph.isVisible()


def test_a_long_list_scrolls_and_moves_nothing_else(section):
    section.resize(324, 640)
    section.show()
    section.show_earnings(STATUS_LIVE, BUSY)
    QApplication.processEvents()
    parts = [section.graph, section._switch, section.button]
    before = [part.mapTo(section, part.rect().topLeft()) for part in parts]
    tall = section.graph.height()
    section.show_earnings(STATUS_LIVE, dataclasses.replace(BUSY, missions=60, payouts=tuple(
        Payout((f"Haul {number}",), 5, EVENING - number) for number in range(60))))
    bar = section.tree.verticalScrollBar()
    assert pump_until(lambda: bar.maximum() > 0)
    assert [part.mapTo(section, part.rect().topLeft()) for part in parts] == before
    assert section.graph.height() == tall and bar.value() == 0
    # Read further down, it stays there while nothing is finished.
    bar.setValue(200)
    section.show_earnings(STATUS_LIVE, dataclasses.replace(section._summary, seconds=5050.0))
    assert bar.value() == 200


def test_in_a_short_panel_the_list_gives_way_first(section):
    section.show_earnings(STATUS_LIVE, BUSY)
    section.resize(324, 700)
    section.show()
    whole = section.graph.height()
    for height in range(700, section.minimumSizeHint().height(), -10):
        section.resize(324, height)
        assert section.graph.height() == whole or section.tree.height() <= 24, height
        assert section.button.geometry().bottom() < height


# -- what runs it ---------------------------------------------------------------

class Clock:
    at = T0

    def __call__(self):
        return self.at


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "Game.log"
    path.write_text("", encoding="utf-8")
    return path


@pytest.fixture
def keeper(section, log, monkeypatch):
    monkeypatch.setattr("src.gui.workers.MissionLogWorker.POLL_MS", 100)
    made = EarningsKeeper(log_path=lambda: log, clock=Clock(), item_name=lambda key: {
        "item_NameFocus": "Focus II Module"}.get(key, ""))
    made.attach(section)
    made.set_on(True)
    yield made
    made.set_on(False)


def feed(keeper, wallet, after=1.0, **how):
    keeper._clock.at += after
    keeper.set_telemetry(STATUS_LIVE, seen(wallet, **how))


def test_a_press_starts_it_and_another_ends_it(section, keeper):
    feed(keeper, 1_000)
    feed(keeper, 1_500)
    assert values(section)["earned"] == DASH
    section.button.click()
    feed(keeper, 1_500)
    feed(keeper, 2_100)
    assert values(section)["earned"] == "600"
    section.button.click()
    feed(keeper, 9_000)
    assert values(section)["earned"] == "600"
    assert AppSettings.get_sco_earnings_session()["on"] is False


def test_the_tick_starts_it_at_login(section, keeper):
    feed(keeper, 1_000, state="front_end")
    feed(keeper, 1_000)
    assert not keeper.tracker.running
    section.auto_start.click()
    feed(keeper, 1_000, state="front_end")
    feed(keeper, 1_000)
    assert keeper.tracker.running


def write(log, keeper, line):
    """A mission's end or a sale, as it happens now."""
    now = datetime.fromtimestamp(keeper._clock.at, timezone.utc)
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(line.replace(line[1:24], now.strftime("%Y-%m-%dT%H:%M:%S.000")))


def test_the_log_says_what_the_money_was_for(section, keeper, log, tmp_path, monkeypatch):
    """The whole way, with no recording: Game.log, the reader's thread, the tab."""
    monkeypatch.setattr(AppSettings, "get_dataforge_cache_leaf", lambda: tmp_path)
    (tmp_path / "item_database.json").write_text(dump_items({
        "a": '<EntityClassDefinition.Focus_MK2 __ref="1"><Localization Name="@item_NameFocus"/>'
             "</EntityClassDefinition.Focus_MK2>"}), encoding="utf-8")
    feed(keeper, 1_000)
    section.button.click()
    feed(keeper, 1_000)
    log.write_text(note("Contract Accepted:  Haul"), encoding="utf-8")
    write(log, keeper, end())
    feed(keeper, 53_500)
    feed(keeper, 53_500, after=60)
    write(log, keeper, sold("focus_mk2", "1084.000000"))
    feed(keeper, 54_584)
    told = [("Sold: Focus II Module", "+1,084"), ("Haul", "+52,500")]
    assert pump_until(lambda: [row[:2] for row in rows(section)] == told)
    section.track_missions.click()
    assert [row[:2] for row in rows(section)] == [told[0], ("Unknown income", "+52,500")]
    section.track_missions.click()          # it was finished while they were tracked
    assert [row[:2] for row in rows(section)] == told
    assert values(section)["missions"] == "1"
    assert len(section.graph.dots(section.graph.steps(AREA), 1.0)) == 2
    write(log, keeper, bought("focus_mk2", "84.000000"))
    feed(keeper, 54_500)
    section._list_buttons["spent"].click()
    assert pump_until(lambda: [row[:2] for row in rows(section)] == [
        ("Bought: Focus II Module", "-84")])
    section.item_name = lambda key: {"vehicle_NameANVL_Terrapin": "Anvil Terrapin"}.get(key, "")
    write(log, keeper, bought("ANVL_Terrapin", "500.000000"))
    feed(keeper, 54_000)
    assert pump_until(lambda: rows(section)[0][:2] == ("Bought: Anvil Terrapin", "-500"))


def test_the_log_is_read_only_while_a_session_runs(section, keeper):
    feed(keeper, 1_000)
    assert keeper._worker is None
    section.button.click()
    worker = keeper._worker
    keeper.change_channel()
    assert keeper._worker not in (None, worker)
    keeper.set_on(False)
    assert keeper._worker is None


def finish(log, name, at):
    """The game's lines as mission *name* ends, *at* in Unix time."""
    ended = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
    mission = f"{len(name):08d}-2ee3-4c87-9cc5-86cce81fb5d0"
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(note(f"Contract Accepted:  {name}", mission)
                     + end(mission=mission).replace("2026-05-03T03:42:03.672", ended)
                     + note(f"Contract Complete: {name}", mission))


def names(section):
    return [row[0] for row in rows(section)]


@pytest.fixture
def slow_log(monkeypatch, keeper):
    """The log is looked at as a session starts, and not again by itself."""
    monkeypatch.setattr("src.gui.workers.MissionLogWorker.POLL_MS", 3_600_000)


def begin(section, keeper):
    feed(keeper, 1_000)
    section.button.click()
    feed(keeper, 1_000)


def test_stop_counts_what_was_finished_since_the_last_look(section, keeper, log, slow_log):
    begin(section, keeper)
    feed(keeper, 53_500)
    finish(log, "Haul", keeper._clock.at)
    finish(log, "After the press", keeper._clock.at + 1)
    section.button.click()
    assert [row[:2] for row in rows(section)] == [("Haul", "+52,500")]
    pump_until(lambda: False, seconds=0.3)                  # nothing more comes in
    assert names(section) == ["Haul"]
    saved = AppSettings.get_sco_earnings_session()
    assert [mission["title"] for mission in saved["missions"]] == ["Haul"] and not saved["on"]


def test_a_feed_that_goes_silent_ends_it_all_the_same(section, keeper, monkeypatch):
    monkeypatch.setattr(EarningsKeeper, "BREAK_CHECK_MS", 20)
    begin(section, keeper)
    keeper.set_telemetry(STATUS_WAITING, None)              # and no word from here on
    last = keeper._clock.at
    keeper._clock.at += 30 * 60
    assert not pump_until(lambda: not keeper.tracker.running, seconds=0.3)
    keeper._clock.at += 1
    assert pump_until(lambda: not keeper.tracker.running)
    saved = AppSettings.get_sco_earnings_session()
    assert (saved["on"], saved["ended_at"]) == (False, last + 30 * 60)
    assert keeper._worker is None and not keeper._break_timer.isActive()
    assert section.button.text() == tr("sco.earnings_start")


def test_a_feed_that_is_back_in_time_goes_on_with_it(section, keeper, monkeypatch):
    monkeypatch.setattr(EarningsKeeper, "BREAK_CHECK_MS", 20)
    begin(section, keeper)
    keeper.set_telemetry(STATUS_WAITING, None)
    feed(keeper, 1_700, after=30 * 60 - 1)
    keeper._clock.at += 30 * 60
    assert not pump_until(lambda: not keeper.tracker.running, seconds=0.3)
    assert values(section)["earned"] == "700"


def test_one_from_long_ago_is_over_before_the_log_is_read(section, keeper, log):
    begin(section, keeper)
    keeper.set_on(False)
    keeper._clock.at += 3 * 3600
    finish(log, "Tonight", keeper._clock.at)
    keeper.set_on(True)
    assert not keeper.tracker.running and keeper._worker is None
    assert AppSettings.get_sco_earnings_session()["on"] is False


def test_missions_finished_while_unticked_are_not_listed_later(section, keeper, log, slow_log):
    begin(section, keeper)
    finish(log, "Before", keeper._clock.at)
    section.track_missions.click()
    keeper._clock.at += 60
    finish(log, "Meanwhile", keeper._clock.at)
    keeper._clock.at += 60
    section.track_missions.click()
    finish(log, "Ticked again", keeper._clock.at + 1)
    again = EarningsKeeper(log_path=lambda: log, clock=keeper._clock)      # after a crash
    keeper.set_on(False)
    again.attach(section)
    again.set_on(True)
    keeper._clock.at += 2
    again.set_on(False)
    assert [mission.title for mission in again.tracker._session.missions] == [
        "Before", "Ticked again"]


def test_another_channels_wallet_is_not_earned(section, keeper):
    feed(keeper, 1_000)
    section.button.click()
    feed(keeper, 1_000)
    keeper.change_channel()
    assert AppSettings.get_sco_earnings_session()["wallet"] is None     # if it closes now
    feed(keeper, 20_000_000)
    feed(keeper, 20_000_500)
    assert values(section)["earned"] == "500"


def test_smart_citizen_closed_in_the_middle_loses_nothing(section, keeper):
    feed(keeper, 1_000)
    section.button.click()
    feed(keeper, 1_000)
    feed(keeper, 1_800)
    again = EarningsKeeper(clock=Clock())
    assert again.tracker.running and again.tracker.summary().earned == 800


def test_time_alone_is_saved_once_a_minute(keeper, section, monkeypatch):
    feed(keeper, 1_000)
    section.button.click()
    saved = []
    monkeypatch.setattr(AppSettings, "set_sco_earnings_session", saved.append)
    for _ in range(120):
        feed(keeper, 1_000)
    assert len(saved) == 2


def test_nothing_runs_while_the_tab_is_off(section, keeper):
    feed(keeper, 1_000)
    section.button.click()
    keeper.set_on(False)
    feed(keeper, 1_000)
    feed(keeper, 5_000)
    assert keeper.tracker.summary().earned == 0


def test_the_session_stays_out_of_a_backup_and_the_ticks_go_along():
    assert AppSettings.SCO_EARNINGS_SESSION in AppSettings.PROFILE_EXCLUDE_KEYS
    defaults = AppSettings.profile_default_values()
    assert defaults[AppSettings.SCO_EARNINGS_AUTO_START] is False
    assert defaults[AppSettings.SCO_EARNINGS_MISSIONS] is True
    assert defaults[AppSettings.SCO_EARNINGS_NET_PER_HOUR] is False
    assert defaults[AppSettings.SCO_EARNINGS_COMBINED] is False
    assert AppSettings.SCO_OPTION_SETTING["drawer_earnings"][1] is False
