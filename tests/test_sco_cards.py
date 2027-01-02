"""The cards that every tab of the overlay's drawer is made of (5.0.0, src/gui/sco_cards.py),
and what a tablet is told about them."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QRegion
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication, QGridLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout,
)

from src.gui import sco_cards as cards
from src.gui.sco_mining import PowerBar
from src.gui.sco_overlay import SECTION_ICONS, BlueprintDrawer, DrawerSize
from src.gui.sco_scale import FALLBACK_COLORS
from src.gui.sco_tablet import Snapshot
from src.gui.sco_telemetry import STATUS_LIVE
from src.utils.blueprint_meta import BlueprintItem
from src.utils.earnings import RUNNING, EarningsSummary, Move, Payout
from src.utils.sc_telemetry import TelemetrySnapshot
from tests.test_sco_drawer_fits import GAME, PLAYER, SHIP

pytestmark = pytest.mark.unit


def settle(times: int = 6) -> None:
    for _ in range(times):
        QApplication.processEvents()


def lines_of(card: cards.Card) -> list[int]:
    """How far down a card has a thin line, in a picture of it."""
    image, x = card.grab().toImage(), card.width() - cards.CARD_SIDE - 2
    plain = image.pixel(x, 2)
    return [y for y in range(3, card.height() - 3) if image.pixel(x, y) != plain]


@pytest.fixture
def drawer(qapp, english_ui, tmp_profile):
    made = BlueprintDrawer()
    made.set_sections(list(SECTION_ICONS))
    made.set_telemetry(STATUS_LIVE, TelemetrySnapshot(SHIP, PLAYER, GAME, 1))
    made.show_docked()
    settle()
    yield made
    made.hide()
    made.deleteLater()


def test_a_card_has_thin_lines_between_its_rows_but_none_under_its_heading(qapp):
    card = cards.Card(headed=True, ruled=True, spacing=4)
    grid = QGridLayout()
    grid.setVerticalSpacing(3)
    cards.set_ruled(grid)
    for row in range(3):
        grid.addWidget(QLabel("a reading that is long enough to go on"), row, 0)
        grid.itemAt(row).widget().setWordWrap(True)         # Qt's own cellRect is off then
    first = QLabel("first")
    for part in (cards.card_heading(), first):
        card.box.addWidget(part)
    card.box.addLayout(grid)
    card.resize(150, card.box.totalHeightForWidth(150))
    card.show()
    settle()
    rows = [grid.itemAt(row).geometry() for row in range(3)]
    between = [(first.geometry(), rows[0]), (rows[0], rows[1]), (rows[1], rows[2])]
    found = lines_of(card)
    assert len(found) == 3
    assert all(over.bottom() < y < under.top() + 1 for y, (over, under) in zip(found, between))
    first.hide()                                            # nor any beside what is not there
    settle()
    assert len(lines_of(card)) == 2
    card.deleteLater()


def test_a_card_that_gets_smaller_or_goes_leaves_nothing_behind(qapp, monkeypatch):
    """Only the rows that went were drawn again, with the rest of the card still round them."""
    painted, paint = [], cards.CardPage.paintEvent

    def watched(page, event):
        painted.append(event.region())
        paint(page, event)
    monkeypatch.setattr(cards.CardPage, "paintEvent", watched)
    page = cards.CardPage()
    column, card = QVBoxLayout(page), cards.CardBox(ruled=True)
    column.addLayout(card)
    column.addStretch(1)
    rows = [QLabel(f"Row {n}") for n in range(4)]
    for row in rows:
        card.addWidget(row)
    page.resize(200, 300)
    page.show()
    QApplication.processEvents()
    for row in reversed(rows):
        was = card.where()
        painted.clear()
        row.hide()
        QApplication.processEvents()
        drawn = QRegion()
        for region in painted:
            drawn = drawn.united(region)
        assert QRegion(was).subtracted(drawn).isEmpty()
    assert card.where() is None
    # A new text as wide as the one before moves no card: nothing to draw again.
    rows[0].show()
    settle()
    painted.clear()
    page.layout().invalidate()
    QApplication.sendEvent(page, QEvent(QEvent.Type.LayoutRequest))
    settle()
    assert not painted
    page.close()


def test_a_tick_is_at_the_end_of_its_row_and_only_there_does_a_click_tick_it(qapp):
    """The name of a row stays free for what a click on it does."""
    rows = QListWidget()
    rows.setItemDelegate(cards.EndTickDelegate(rows))
    item = QListWidgetItem("Gold", rows)
    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
    item.setCheckState(Qt.CheckState.Unchecked)
    rows.resize(200, 60)
    rows.show()
    settle()
    at = rows.visualItemRect(item)
    QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton,
                     pos=QPoint(at.left() + 8, at.center().y()))
    assert item.checkState() == Qt.CheckState.Unchecked
    for state in (Qt.CheckState.Checked, Qt.CheckState.Unchecked):
        QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(at.right() - 8, at.center().y()))
        assert item.checkState() == state
    rows.deleteLater()


def test_a_blueprints_long_name_goes_on_in_another_line(drawer, monkeypatch):
    """It made every row wider than the list, which scrolled sideways with half of each
    tick past its edge. In landscape's columns it was cut off. The ticks beside each other
    there line up, and one by itself is in the middle of its name's lines."""
    ticks: list[float] = []
    monkeypatch.setattr(cards, "draw_tick", lambda _p, _right, middle, *_: ticks.append(middle))
    rows, tag = drawer._list, "[Energy-S1]"
    metrics, name = rows.fontMetrics(), "A"
    while metrics.horizontalAdvance(f"{name} {tag}") < 350:
        name += " Hazard-Zone"
    room = metrics.horizontalAdvance(f"{name} [Energy")
    assert cards.in_lines(f"{name} {tag}", metrics, room) == f"{name}{cards.LINE_BREAK}{tag}"
    names = [f"{name} {tag}", *(f"Item {i:03}" for i in range(200))]
    drawer.set_items({each: BlueprintItem(each) for each in names}, set())
    drawer.open_section("crafting")
    for size, lines in ((DrawerSize(), 2), (DrawerSize(width=680), 1), (DrawerSize(), 2),
                        (DrawerSize(landscape=True), 2)):
        drawer.set_position("top_center")
        drawer.set_open_size(size)
        settle()
        assert (rows.columns > 1) == size.landscape
        long, short = (rows.visualItemRect(rows.item(i)) for i in (0, 1))
        assert rows.horizontalScrollBar().maximum() == 0
        assert max(long.right(), short.right()) < rows.viewport().width()
        assert (long.height() >= 2 * metrics.height()) == (lines == 2)
        assert size.landscape or short.top() == long.bottom() + 1
        ticks.clear()
        rows.viewport().grab()
        middle = (short if size.landscape else long).height() / 2
        assert ticks[:rows.columns] == [long.y() + middle] * rows.columns


def test_the_gear_opens_its_list_in_the_tab_and_beside_it_in_landscape(drawer):
    """A drawer that lies along the screen's edge is too low for it."""
    drawer.open_section("ship")
    ship, gear = drawer.ship, drawer.ship._gear
    settle()
    gear.click()
    settle()
    assert gear.isChecked() and ship._picks.isVisible() and ship._popup is None
    assert ship._scroll.geometry().bottom() < ship._picks.y() < gear.y()
    heard = []
    ship.readings_changed.connect(heard.append)
    ship._picks.tree._items["ship.lights"].setCheckState(0, Qt.CheckState.Unchecked)
    assert heard == [frozenset({"ship.lights"})] and not ship._lights_box.isVisible()
    gear.click()
    assert not gear.isChecked() and not ship._picks.isVisible()
    gear.click()
    drawer.set_open_size(DrawerSize(landscape=True))
    drawer.set_position("top_center")
    settle()
    assert not gear.isChecked() and not ship._picks.isVisible()
    gear.click()
    assert gear.isChecked() and ship._popup.isVisible() and not ship._picks.isVisible()
    ship._popup.hide()
    assert not gear.isChecked()


def test_a_tablet_gets_the_cards_and_where_each_part_goes(drawer):
    def page(name):
        return Snapshot(drawer.colors).page_node(drawer.tablet_pages()[name])["kids"]

    scan = [part for part in page("minerals") if "at" in part]
    assert [part["at"] for part in scan] == ["bar", "bar", "bar", "foot"]
    assert scan[2]["kids"][0]["t"] == "check"               # the decoder's switch in its card
    drawer.set_minerals_mode("break")
    rock, ship, verdict = [part for part in page("minerals") if part["t"] == "card"]
    assert (rock["at"], ship["at"], verdict.get("at")) == ("side", "side", None)
    assert rock["headed"] and rock["kids"][1]["t"] == "grid" and rock["kids"][1]["ruled"]
    clocks, *others = page("info")
    assert clocks["at"] == "wide" and all(part["t"] == "card" for part in others)


def test_a_tablet_gets_the_power_bar_with_a_rock_that_nothing_breaks(qapp):
    """What it needs is without end then, which a tablet cannot be told."""
    bar = PowerBar()
    bar.set_values(1890.0, float("inf"))
    node = bar.tablet_node()
    assert not node["breaks"] and 0 < node["have"] < node["needed"] < 1
    bar.set_values(1890.0, 1600.0)
    assert bar.tablet_node()["breaks"] and bar.tablet_node()["have"] > bar.tablet_node()["needed"]


def test_a_tablet_gets_earnings_graph_and_list(drawer):
    moves = Move(500, 0.0, 60.0), Move(-200, 0.0, 120.0)
    drawer.earnings.show_earnings(STATUS_LIVE, EarningsSummary(
        state=RUNNING, wallet=1_300, seconds=240.0, earned=500, spent=200, moves=moves,
        payouts=(Payout(("Haul",), 500, 1_798_000_000.0, paid=moves[:1]),)))
    parts = Snapshot(drawer.colors).page_node(drawer.tablet_pages()["earnings"])["kids"]
    [net] = [part for part in parts if part.get("main")]
    [graph] = [part for part in net["kids"] if part["t"] == "graph"]
    # From the start of the session at the bottom left: up at a quarter, down at half.
    assert graph["way"][0] == [0, 0] and graph["way"][-1] == graph["now"][0] == [1, 0.6]
    assert graph["dots"] == [[0.25, 1]]
    [money] = [part for part in parts if part["t"] == "tree"]
    assert (money["at"], money["look"]) == ("main", "money")
    assert parts[-1]["at"] == "foot" and [button["icon"] for button in parts[-1]["kids"]] == [
        "stop", "readings"]


def test_a_card_takes_its_look_from_the_theme(qapp):
    """Lists are cards by the style sheet, the others are painted, in one color."""
    style = cards.cards_style(FALLBACK_COLORS)
    fill = cards.rgba(FALLBACK_COLORS.secondary, cards.CARD_ALPHA)
    assert f"QListWidget, QTreeWidget {{\n            background: {fill};" in style
    card = cards.Card()
    card.box.addWidget(QLabel(" "))
    card.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    card.resize(60, 40)
    card.show()
    settle()
    painted = card.grab().toImage().pixelColor(30, 20)
    assert abs(painted.alpha() - cards.CARD_ALPHA) <= 1
    card.deleteLater()
