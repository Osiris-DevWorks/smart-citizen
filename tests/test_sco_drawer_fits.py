"""Nothing in the overlay's drawer is cut off, in any language (4.1.0).

The drawer is 340 px wide. A row that needed more than that took the right side
of its whole tab out of it: on Ship in Spanish, French and Brazilian Portuguese
the shields' percent, SCM, the levels' numbers and two of the warning lights.
"""
from __future__ import annotations

import os
import re
from dataclasses import replace
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QRect, QTextBoundaryFinder
from PyQt6.QtGui import QFont, QFontDatabase, QFontMetricsF
from PyQt6.QtWidgets import QApplication, QComboBox, QScrollArea, QWidget

from src.gui import theme
from src.gui.combo_box import NarrowComboBox
from src.gui.sco_overlay import (
    CRAFTING_MODES, LAST_TABS, SECTION_ICONS, SETTINGS_TAB, BlueprintDrawer, OverlayColors,
)
from src.gui.sco_tablet import Snapshot
from src.gui.sco_telemetry import STATUS_LIVE, ShipSection, breakable, power_across
from src.utils import i18n
from src.utils.earnings import RUNNING, EarningsSummary, Move, Payout
from src.utils.sc_telemetry import (
    ANNUNCIATORS, LIGHT_NOMINAL, POWER_SYSTEMS, GameInfo, PlayerState, ShipState,
    TelemetrySnapshot,
)
from tests.test_sco_order import ARMOR, RIFLE, _index
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

LANGUAGES = sorted(path.parent.name for path in Path("languages").glob("*/ui.json"))
# The app's own look, and a ship maker with wide letters.
THEMES = ("scle", "rsi")
SHIP = ShipState(
    name="Hercules Starlifter C2", class_name="CRUS_Starlifter_C2",
    manufacturer="Crusader Industries", master_mode="scm", speed=1212.0, g_force=11.1,
    shields=1.0, shield_faces=(1.0,) * 4, hull=1.0, hydrogen_fuel=1.0, quantum_fuel=1.0,
    boost=1.0, lights=tuple((name, LIGHT_NOMINAL) for name in ANNUNCIATORS), landed=False,
    gear="retracted", lights_on=False, doors_locked=False, decoys=24, noise=8,
    quantum_state="traveling", quantum_destination="Hurston", quantum_eta_s=3214.0,
    quantum_spool=1.0, quantum_calibration=1.0, quantum_distance_m=41_200_000_000.0)
PLAYER = PlayerState(
    name="SpacePilot42", wallet=1_842_500_000, location=("Stanton", "microTech", "New Babbage"),
    armistice=True, seat="Pilot Seat", operator_mode="scanning",
    vitals=(("health", 1.0), ("oxygen", 1.0), ("hunger", 1.0), ("thirst", 1.0)),
    heart_rate=178.0, body_temperature=36.8, gravity=9.81, crime_stat=2, breathable=False,
    outside_temperature=-121.0, radiation=0.0)
GAME = GameInfo(state="in_game", game_mode="Persistent Universe", fps=192.0, ping_ms=138.0,
                server_fps=29.0, shard="pub_use1b_5150450_120")
# As wide as a tile's figures get: from ten million on they are short.
EARNED = EarningsSummary(
    state=RUNNING, wallet=1_842_500_000, seconds=86_340.0, earned=9_888_888, spent=988_800_000,
    per_hour=8_888_888, net_per_hour=-98_888_888, missions=888,
    moves=(Move(9_888_888, 0.0, 60.0),), payouts=(
        Payout(("Direct Cargo Haul to Baijini Point from Port Tressler",) * 3, 9_888_888,
               1_798_000_000.0, 1_797_990_000.0, sure=False),))


@pytest.fixture(scope="module")
def windows_font(qapp):
    """The font the app has on Windows: the tests have none, and each of their letters is
    as wide as the next."""
    fonts = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"
    added = [QFontDatabase.addApplicationFont(str(fonts / name))
             for name in ("segoeui.ttf", "segoeuib.ttf")]
    if min(added) < 0:
        pytest.skip("no Segoe UI here")
    before = QApplication.font()
    QApplication.setFont(QFont("Segoe UI", 9))
    theme.load_maker_fonts()
    yield
    QApplication.setFont(before)
    for number in added:
        QFontDatabase.removeApplicationFont(number)


@pytest.fixture
def made(windows_font, english_ui, tmp_profile):
    """Makes a drawer in a language and a theme, with a ship and a player in it."""
    drawers = []

    def make(language: str, look: str = "scle") -> BlueprintDrawer:
        i18n.set_language(language)
        drawer = BlueprintDrawer()
        drawers.append(drawer)
        drawer.apply_colors(OverlayColors.for_theme(look))
        drawer.set_sections(list(SECTION_ICONS))
        drawer.set_show_settings(True)
        drawer.set_catalog({}, _index())
        drawer.show_docked()
        send(drawer)
        return drawer

    yield make
    for drawer in drawers:
        drawer.hide()
        drawer.deleteLater()


def settle() -> None:
    for _ in range(4):
        QApplication.processEvents()


def send(drawer, player: PlayerState = PLAYER, powered: bool = True) -> None:
    ship = replace(SHIP, power=tuple((name, powered) for name in POWER_SYSTEMS))
    drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(ship, player, GAME, 1))


def too_wide(drawer, name: str) -> list:
    """What on the tab *name* needs more than it has, and how much of each."""
    if drawer._current != name:
        drawer.open_section(name)
    settle()
    page = drawer._section_pages[name]
    boxes = [(page, page.width())] + [
        (area.widget(), area.viewport().width())
        for area in page.findChildren(QScrollArea) if area.isVisible()]
    return [(name, box.minimumSizeHint().width(), room) for box, room in boxes
            if box.minimumSizeHint().width() > room]


@pytest.mark.parametrize("look", THEMES)
@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_every_tab_fits(made, language, look):
    drawer = made(language, look)
    found = []
    for name in (*SECTION_ICONS, *LAST_TABS):
        if name != "minerals":                              # #746 gives it its own
            found += too_wide(drawer, name)
    send(drawer, powered=False)                             # the other word for each
    found += too_wide(drawer, "ship")
    drawer.earnings.net_per_hour.setChecked(True)
    drawer.earnings.gear.setChecked(True)
    for figures in (EARNED, replace(EARNED, seconds=9.0, per_hour=None)):
        drawer.earnings.show_earnings(STATUS_LIVE, figures)
        found += too_wide(drawer, "earnings")
        for line in (drawer.earnings._values["per_hour"], drawer.earnings._net,
                     drawer.earnings._net_rate):
            found += [line.text()] if line.sizeHint().width() > line.width() else []
    drawer._order.add(RIFLE, 2)
    drawer._order.add(ARMOR)
    for mode in CRAFTING_MODES:
        drawer.set_crafting_mode(mode)
        found += too_wide(drawer, "crafting")
    assert found == []


@pytest.mark.parametrize("look", THEMES)
@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_every_setting_shows_whole(made, language, look):
    """The Settings tab (5.0.0) with all its groups open: each line ends inside the page, and
    each tick has the height its text takes."""
    drawer = made(language, look)
    page = drawer.settings_page
    for group in page.groups:
        group.set_open(True)
    assert too_wide(drawer, SETTINGS_TAB) == []
    room = page.findChild(QScrollArea).viewport()
    shown = [*page._texts, *page.pickers.values(), *page.notes.values(), page.set_area_btn,
             page.reset_area_btn, page.transparency]
    for widget in shown:
        if widget.isVisible():
            assert widget.mapTo(room, QPoint(widget.width(), 0)).x() <= room.width(), widget
    for tick in page._texts:
        if tick.isVisible():
            assert tick.height() >= tick.heightForWidth(tick.width()), tick.text()


@pytest.mark.parametrize("language", ["spanish", "french", "portuguese_br"])
def test_the_ship_tabs_right_side_is_in_the_drawer(made, language):
    drawer = made(language)
    assert too_wide(drawer, "ship") == []
    ship = drawer._section_pages["ship"]
    room = ship._scroll.viewport()
    last_lights = [ship._lights[name] for name in ANNUNCIATORS[4::5]]
    for shown in (ship._mode, ship._shields, *ship._levels[2].values(), *last_lights):
        right = shown.mapTo(room, QPoint(shown.width(), 0)).x()
        assert shown.isVisible() and room.width() - 5 <= right <= room.width()


class TestThePowerSystems:
    @staticmethod
    def spots(drawer) -> list[tuple[int, int]]:
        ship = drawer._section_pages["ship"]
        return [ship._power_grid.getItemPosition(ship._power_grid.indexOf(label))[:2]
                for pair in ship._power.values() for label in pair]

    @pytest.mark.parametrize("language, across", [
        ("english", 2), ("german", 2), ("turkish", 2), ("russian", 2), ("japanese", 2),
        ("spanish", 1), ("french", 1), ("portuguese_br", 1)])
    def test_two_side_by_side_where_their_words_fit(self, made, language, across):
        drawer = made(language)
        assert power_across() == across
        assert self.spots(drawer) == [
            (index // across, index % across * 2 + part)
            for index in range(len(POWER_SYSTEMS)) for part in (0, 1)]

    @pytest.mark.parametrize("language", ["english", "spanish"])
    def test_they_have_their_places_before_any_telemetry(self, windows_font, english_ui, language):
        """A label with no parent is a window of its own."""
        i18n.set_language(language)
        ship = ShipSection()
        assert all(label.window() is ship for pair in ship._power.values() for label in pair)
        ship.deleteLater()

    def test_one_to_a_row_reads_as_the_other_readouts_do(self, made):
        """Its word ends where theirs do, at the right edge, in rows as far apart."""
        drawer = made("spanish")
        assert too_wide(drawer, "ship") == []
        ship = drawer._section_pages["ship"]
        assert ship._power_grid.verticalSpacing() == ship._quantum.layout.verticalSpacing()
        above = ship._quantum.values["distance"]
        for _caption, value in ship._power.values():
            assert value.alignment() == above.alignment()
            assert value.geometry().right() == above.geometry().right()

    def test_a_change_of_language_lays_them_out_again(self, made):
        drawer = made("english")
        two = self.spots(drawer)
        i18n.set_language("spanish")
        drawer.retranslate_ui()
        assert self.spots(drawer) != two and too_wide(drawer, "ship") == []
        i18n.set_language("english")
        drawer.retranslate_ui()
        assert self.spots(drawer) == two

    def test_a_wider_window_or_larger_letters_change_nothing(self, made):
        """Only the words do, or a window that scales could go to and fro."""
        drawer = made("spanish")
        drawer.detach_section("ship", QRect(0, 0, 1200, 700))
        drawer._detached["ship"].setStyleSheet("* { font-size: 6px; }")
        settle()
        send(drawer)
        assert self.spots(drawer)[2] == (1, 0)


class TestALongPlayerName:
    """It is one word, which nothing broke."""

    @pytest.mark.parametrize("name, said", [
        ("SpacePilot42", ["SpacePilot42"]), ("Osiris_Pilot", ["Osiris_Pilot"]),
        ("Captain_Longname_042", ["Captain_", "Longname_", "042"]),
        ("dash-and_score", ["dash-", "and_", "score"]),
        ("TwelveLetter", ["TwelveLetter"]), ("AboutThirteen", list("AboutThirteen")),
        ("Rather_Astonishingly", ["Rather_", *"Astonishingly"]), ("", [""])])
    def test_where_it_may_break(self, name, said):
        assert breakable(name).split("\u200b") == said

    @pytest.mark.parametrize("name, look", [
        ("Captain_Longname_042", "tumbril"), ("AVeryLongHandleWithoutAnyDash", "tumbril"),
        ("AVeryLongHandleWithoutAnyDash", "scle")])
    def test_it_goes_on_to_the_next_line(self, made, name, look):
        drawer = made("russian", look)                      # with the widest mode beside it
        send(drawer, replace(PLAYER, name=name))
        assert too_wide(drawer, "player") == []
        label = drawer._section_pages["player"]._name
        assert label.text().replace("\u200b", "") == name
        assert label.height() >= label.heightForWidth(label.width())
        assert label.fontMetrics().height() < label.height() < 3 * label.fontMetrics().height()


class TestTheListsOnCommodity:
    @staticmethod
    def lists(drawer) -> list[QRect]:
        assert too_wide(drawer, "commodity") == []
        found = drawer._commodity.findChildren(QComboBox)
        assert len(found) == 3
        return [combo.geometry() for combo in found]

    def test_they_share_a_line_where_they_fit_on_one(self, made):
        """As wide as each other in English, by what they need in French."""
        boxes = self.lists(made("english"))
        assert len({box.y() for box in boxes}) == 1
        assert max(box.width() for box in boxes) - min(box.width() for box in boxes) <= 1
        boxes = self.lists(made("french"))
        assert len({box.y() for box in boxes}) == 1
        assert boxes[1].width() < boxes[0].width() == boxes[2].width()

    def test_the_third_goes_under_the_others_where_they_do_not(self, made):
        drawer = made("spanish")
        one, two, three = self.lists(drawer)
        assert one.y() == two.y() < three.y() and abs(one.width() - two.width()) <= 1
        assert one.left() == three.left() and two.right() == three.right()
        assert three.width() == drawer._commodity.width()


def test_a_list_is_as_narrow_as_its_longest_choice(windows_font):
    """All of it shows, and one pixel less cuts it off."""
    lists = NarrowComboBox(), QComboBox()
    for combo in lists:
        combo.addItems(["Any stock", "Fills my hold"])
        combo.setCurrentIndex(1)
    narrow, plain = lists
    least = narrow.minimumSizeHint()
    assert least.width() < plain.minimumSizeHint().width()
    assert least.height() == plain.minimumSizeHint().height()

    def text(width: int):
        narrow.resize(width, least.height())
        return narrow.grab(QRect(3, 3, least.width() - 24, least.height() - 6)).toImage()

    assert text(least.width()) == text(least.width() + 40)
    assert text(least.width() - 1) != text(least.width() + 40)
    assert NarrowComboBox().minimumSizeHint().isValid()     # with no choices yet


class TestThePowerSystemsOnAPhone:
    """The tablet page cut their longest names short there in Russian, Italian and
    Japanese. It has no browser here, so what its style sheet counts on is measured."""

    # What is round them on the page, at least: a value may stand in it.
    PADDING = 10

    @staticmethod
    def number(file: str, *rule: str) -> float:
        """The number (#) that *rule* has in one of the page's files."""
        rule = r"\s*".join(map(re.escape, rule)).replace(r"\#", r"([\d.]+)")
        found = re.search(rule, Path("assets/tablet", file).read_text(encoding="utf-8"))
        assert found, f"{file} has no {rule}"
        return float(found[1])

    @staticmethod
    def grids(drawer) -> list[dict]:
        found, look_in = [], [Snapshot().page_node(drawer._section_pages["ship"])]
        while look_in:
            node = look_in.pop()
            found += [node] if node["t"] == "grid" else []
            look_in += node.get("kids", []) + [cell["n"] for cell in node.get("cells", [])]
        return found

    def longest(self, drawer) -> list[float]:
        """The widest word in each column of the power systems, on the page."""
        scale = self.number("tablet.js", "const SCALE = #;")
        columns = [0.0] * 4
        for cell in next(g for g in self.grids(drawer) if len(g["stretch"]) == 4)["cells"]:
            font = QFont("Segoe UI")
            font.setPixelSize(100)
            text, breaks, start = cell["n"]["text"], [], 0
            finder = QTextBoundaryFinder(QTextBoundaryFinder.BoundaryType.Line, text)
            while finder.toNextBoundary() >= 0:
                breaks.append(finder.position())
            for end in breaks:
                wide = QFontMetricsF(font).horizontalAdvance(text[start:end].strip())
                columns[cell["c"]] = max(columns[cell["c"]], wide * cell["n"]["px"] * scale / 100)
                start = end
        return columns

    def test_the_page_tells_them_by_their_four_columns(self, made):
        page = Path("assets/tablet/tablet.js").read_text(encoding="utf-8")
        assert 'class: "grid", style: `grid-template-columns: ${columns}` }' in page
        four = [g for g in self.grids(made("russian")) if len(g["stretch"]) == 4]
        assert [g["stretch"] for g in four] == [[0] * 4]        # each "auto" there
        assert len(four[0]["cells"]) == 2 * len(POWER_SYSTEMS)
        assert not [g for g in self.grids(made("spanish")) if len(g["stretch"]) == 4]

    @pytest.mark.parametrize("language", [
        name for name in LANGUAGES if name not in ("spanish", "french", "portuguese_br")])
    def test_their_longest_words_fit(self, made, language):
        drawer = made(language)
        on = self.longest(drawer)
        send(drawer, powered=False)
        columns = [max(pair) for pair in zip(on, self.longest(drawer))]
        assert min(columns) > 0
        # A name goes on to the next line, and no word of it is broken from *room* on.
        them = '.grid[style$=": auto auto auto auto"]'
        gap = self.number("tablet.css", f"{them} > .label.nowrap {{ white-space: pre-wrap; }}",
                          "@container blocks (max-width: 346px) {",
                          f"{them} {{ column-gap: #px; }}")
        room = self.number("tablet.css",
                           "@container blocks (min-width: #px) and (max-width: 699px) {",
                           f"{them} > .label.nowrap {{",
                           "overflow-wrap: normal; min-width: min-content; }")
        assert sum(columns) + 3 * gap <= room + self.PADDING


def test_a_tablet_still_gets_each_as_a_row(made):
    """It wraps its rows for its own screen, whatever this one has room for."""
    drawer = made("russian")
    for name in ("commodity", "crafting"):
        too_wide(drawer, name)
    drawer.set_crafting_mode(CRAFTING_MODES[-1])

    def rows(page: QWidget) -> list[list[str]]:
        found, look_in = [], [Snapshot().page_node(page)]
        while look_in:
            node = look_in.pop()
            if node["t"] == "row":
                found.append([kid["t"] for kid in node["kids"]])
            look_in += node.get("kids", [])
        return found

    pages = drawer._section_pages
    assert ["combo"] * 3 in rows(pages["commodity"])
    assert ["button"] * 3 in rows(pages["crafting"])
