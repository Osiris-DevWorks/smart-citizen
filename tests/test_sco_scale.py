"""Scale tabs with window size when undocked (4.1.0): a drawer tab in a window of
its own, and on a tablet, fills the room it has.

The sums (``src/utils/sco_scale.py``, and the tablet page's own copy,
``assets/tablet/fit.js``, run here in Qt's JavaScript engine), the pieces a tab
is made of (``src/gui/sco_scale.py``), a real drawer's tabs in windows of many
sizes, what a tablet is told, and the option with its tick box. The cockpit's pages
lay themselves out: ``tests/test_sco_cockpit.py`` has their sizes.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import random
import re
import types
from pathlib import Path

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QDateTime, QEvent, QObject, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QBoxLayout, QCheckBox, QComboBox, QFrame, QHBoxLayout,
    QLabel, QLayout, QLineEdit, QListView, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QSizePolicy, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.gui import sco_scale as ss
from src.gui import sco_telemetry as gt
from src.gui.overlay_tab import OverlayTab
from src.gui.sco_cards import lay_low
from src.gui.sco_cockpit import PAGES
from src.gui.sco_detach import DETACHED_DEFAULT_SIZE, DETACHED_MIN_SIZE
from src.gui.sco_order import TICK_HEIGHT, StepSlider
from src.gui.sco_overlay import (
    CRAFTING_CRAFT, CRAFTING_MODES, SECTION_ICONS, BlueprintDrawer, OverlayColors, ScoOverlay,
)
from src.gui.sco_tablet import Snapshot, TabletView, page_files
from src.utils import uex_commodities as uc
from src.utils import uex_shops as us
from src.utils.blueprint_meta import BlueprintItem
from src.utils.mining_catalog import GEMS, CraftingIndex, MineralInfo
from src.utils.mining_signatures import ORE_SIGNATURES
from src.utils.sc_telemetry import ANNUNCIATORS, LIGHT_NOMINAL, POWER_SYSTEMS, TelemetrySnapshot
from src.utils.sco_scale import (
    BASE_HEIGHT, BASE_WIDTH, LARGEST_SCALE, MOST_COLUMNS, SCALE_STEP, SMALLEST_SCALE,
    best_columns, columns_across, columns_for, least_scale, run_height, scaled_css, scaled_px,
    split_blocks, stepped, window_scale,
)
from src.utils.settings import AppSettings
from tests.test_sco_order import RIFLE, _index
from tests.test_sco_telemetry_tabs import GAME, PLAYER, SHIP

pytestmark = pytest.mark.unit

TABLET_PAGE = Path(__file__).resolve().parents[1] / "assets" / "tablet"
TELEMETRY = ("ship", "player", "info")
# The tabs of labels, lists and buttons, and those of them that a tablet has.
WIDGET_TABS = [name for name in SECTION_ICONS if name not in PAGES]
ON_A_TABLET = ("minerals", "crafting", "finder", "commodity", "earnings", "info", "notes")


# -- the sums ----------------------------------------------------------------------

def _tallest(heights, runs, gap):
    return max(run_height(heights, run, gap) for run in runs)


def _every_split(count, columns):
    """Every way to cut *count* blocks, in order, into at most *columns* runs."""
    for cuts in range(min(columns, count)):
        for places in itertools.combinations(range(1, count), cuts):
            edges = (0, *places, count)
            yield [list(range(a, b)) for a, b in zip(edges, edges[1:])]


def test_blocks_are_cut_so_that_the_tallest_column_is_as_short_as_it_can_be():
    rng = random.Random(1)
    for _ in range(300):
        heights = [rng.randint(10, 300) for _ in range(rng.randint(1, 7))]
        columns, gap = rng.randint(1, 5), rng.choice([0, 8])
        runs = split_blocks(heights, columns, gap)
        assert [i for run in runs for i in run] == list(range(len(heights)))    # in order
        assert len(runs) <= columns and all(runs)
        least = min(_tallest(heights, other, gap) for other in _every_split(len(heights), columns))
        assert _tallest(heights, runs, gap) == least
    assert split_blocks([], 3) == [[]]


class _Counted(list):
    """Heights that count how often one is looked at, and that is not often."""

    looks = 0

    def __getitem__(self, i):
        self.looks += 1
        assert self.looks < 300 * len(self)             # every way took over 900 million
        return super().__getitem__(i)


def test_a_search_with_over_a_thousand_rows_is_cut_without_trying_every_way():
    """The Crafting search cuts what it finds on every key: a letter typed in
    the docked drawer once took 20 seconds."""
    rng = random.Random(5)
    heights = _Counted(1 + rng.randint(0, 8) for _ in range(1400))
    assert split_blocks(heights, 1) == [list(range(1400))] and heights.looks == 0
    runs = split_blocks(heights, 4)
    each = [sum(heights[i] for i in run) for run in runs]
    assert len(runs) == 4 and max(each) - min(each) < 3 * max(heights)


def test_the_columns_picked_are_the_ones_that_let_it_be_largest():
    rng = random.Random(2)
    for _ in range(300):
        heights = [rng.randint(20, 260) for _ in range(rng.randint(1, 7))]
        width, height = rng.randint(200, 2600), rng.randint(160, 1500)
        around = (rng.randint(0, 40), rng.randint(0, 80))
        columns, scale = best_columns(heights, 8, 316, 24, width, height, 1.0, around)

        def largest(count):
            tall = _tallest(heights, split_blocks(heights, count, 8), 8) + around[1]
            wide = count * 316 + (count - 1) * 24 + around[0]
            return min(width / wide, height / tall, LARGEST_SCALE)

        assert 1 <= columns <= MOST_COLUMNS
        assert scale == max(1.0, stepped(max(largest(n) for n in range(1, MOST_COLUMNS + 1))))
        if scale > 1:                                   # it fits, with nothing to scroll
            assert largest(columns) >= scale - 1e-6


def test_a_scale_goes_down_to_a_whole_step_within_its_limits():
    assert stepped(1.049) == 1.0 and stepped(1.05) == 1.05 and stepped(1.0999) == 1.05
    assert stepped(0.1) == SMALLEST_SCALE and stepped(99) == LARGEST_SCALE
    assert stepped(0.9, least=1.0) == 1.0
    for steps in range(16, round(LARGEST_SCALE / SCALE_STEP)):      # none is lost to rounding
        assert stepped(steps * SCALE_STEP) == round(steps * SCALE_STEP, 2)


def test_a_list_is_as_large_as_its_window_and_the_first_one_is_the_drawers():
    assert window_scale(BASE_WIDTH, BASE_HEIGHT) == 1.0
    assert window_scale(BASE_WIDTH * 2, BASE_HEIGHT * 2) == 2.0
    assert window_scale(BASE_WIDTH * 2, BASE_HEIGHT) == 1.0       # the shorter side decides
    assert window_scale(300, BASE_HEIGHT) < 1.0
    assert least_scale(3000, 2000) == 1.0 and least_scale(300, 2000) == window_scale(300, 2000)
    assert DETACHED_DEFAULT_SIZE == QSize(BASE_WIDTH, BASE_HEIGHT)


def test_a_list_takes_no_more_columns_than_it_needs():
    assert [columns_for(rows, 10, 3) for rows in (0, 1, 10, 11, 20, 21, 500)] == [
        1, 1, 1, 2, 2, 3, 3]
    assert columns_for(500, 0, 4) == 4
    assert [columns_across(width, 280, 12) for width in (0, 280, 571, 572, 864, 9000)] == [
        1, 1, 1, 2, 3, MOST_COLUMNS]


def test_a_style_sheet_grows_with_its_text_and_edges():
    css = ("QLabel#sco12px { font-size: 12px; padding: 1px 6px; border: 1px solid #101820;"
           " border-radius: 5px; }")
    assert scaled_css(css, 1) == css
    assert scaled_css(css, 1.5) == (
        "QLabel#sco12px { font-size: 13.500pt; padding: 2px 9px; border: 2px solid #101820;"
        " border-radius: 7px; }")
    # A line stays one pixel at least, and what is nothing stays nothing.
    assert scaled_css("border: 1px; margin: 0px;", 0.8) == "border: 1px; margin: 0px;"
    assert scaled_px(1, 0.3) == 1 and scaled_px(0, 3) == 0


# -- the tablet page's own copy of them ----------------------------------------------

@pytest.fixture(scope="module")
def fit(qapp):
    """``Fit`` from the page's fit.js: ``fit("splitBlocks", ...)``."""
    from PyQt6.QtQml import QJSEngine

    engine = QJSEngine()
    loaded = engine.evaluate((TABLET_PAGE / "fit.js").read_text(encoding="utf-8"), "fit.js")
    assert not loaded.isError(), loaded.toString()

    def call(name, *args):
        value = engine.evaluate(
            f"JSON.stringify(Fit.{name}({', '.join(json.dumps(arg) for arg in args)}))")
        assert not value.isError(), value.toString()
        return json.loads(value.toString())

    call.engine = engine
    yield call


def test_the_page_works_a_tab_out_as_the_app_does(fit):
    rng = random.Random(3)
    for _ in range(150):
        heights = [round(rng.uniform(20, 260), 2) for _ in range(rng.randint(1, 7))]
        size = {"column": 420, "gap": 14, "between": 28, "across": rng.randint(0, 40),
                "down": rng.randint(0, 60)}
        width, height = rng.randint(320, 2600), rng.randint(320, 1500)
        columns = rng.randint(1, 5)
        assert fit("splitBlocks", heights, columns, size["gap"]) == split_blocks(
            heights, columns, size["gap"])
        best = fit("bestColumns", heights, size, width, height, 1)
        assert (len(best["runs"]), stepped(best["zoom"], 1.0)) == best_columns(
            heights, size["gap"], size["column"], size["between"], width, height, 1.0,
            (size["across"], size["down"]))
        tall = _tallest(heights, best["runs"], size["gap"]) + size["down"]
        assert best["scroll"] == (tall * best["zoom"] > height + 0.01
                                  or size["column"] + size["across"] > width)
    assert fit("splitBlocks", [], 3, 14) == [[]]
    assert fit.engine.evaluate("Fit.LARGEST").toNumber() == LARGEST_SCALE


def test_the_page_deals_a_lists_rows_out_in_order(fit):
    """With a heading (#682) kept by the rows it is for, as in a wide window."""
    def dealt(names, columns):
        rows = [{"name": name, **({"folds": True, "open": name != "SHUT"}
                                  if name.isupper() else {})} for name in names]
        return [[row["name"] for row in part] for part in fit("dealRows", rows, columns)]

    assert dealt("abcdefg", 3) == [list("abc"), list("def"), ["g"]]
    assert dealt("AabBcde", 2) == [list("Aab"), list("Bcde")]
    assert dealt(["A", "a", "b", "SHUT", "c", "d", "e"], 2) == [["A", "a", "b", "SHUT"],
                                                                ["c", "d", "e"]]
    assert dealt("AabBcdef", 2) == [list("AabB"), list("cdef")]
    assert dealt("ab", 5) == [["a"], ["b"], [], [], []]


def test_the_page_cuts_a_long_list_without_trying_every_way_either(fit):
    rng = random.Random(6)
    heights = [rng.randint(20, 260) for _ in range(400)]
    fit.engine.globalObject().setProperty("looks", 0)
    count = "{ get(all, i) { looks += 1; return all[i]; } }"
    assert fit("splitBlocks", heights, 4, 14) == split_blocks(heights, 4, 14)
    assert not fit.engine.evaluate(
        f"Fit.splitBlocks(new Proxy({json.dumps(heights)}, {count}), 4, 14)").isError()
    assert 0 < fit.engine.globalObject().property("looks").toInt() < 300 * len(heights)


def test_a_list_on_a_phone_or_a_tablet_keeps_its_size_and_a_monitor_draws_it_larger(fit):
    for width, height in ((390, 844), (844, 390), (800, 1280), (1280, 800), (1024, 768)):
        assert fit("listZoom", width, height) == 1
    assert fit("listZoom", 2560, 1440) == fit("listZoom", 1440, 2560) > 1.5
    assert fit("listZoom", 370, 9000) <= 370 / 360      # never wider than a phone needs


# -- the pieces --------------------------------------------------------------------

def _laid_out(widget, width, height):
    widget.resize(width, height)
    widget.show()
    for _ in range(4):
        QApplication.processEvents()


def _blocks(heights):
    blocks = ss.Blocks()
    for height in heights:
        block, label = QWidget(), QLabel("reading")
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label)
        label.setFixedHeight(height)
        blocks.add_block(block)
    blocks.sync_shown()
    return blocks


def _places(blocks):
    """The blocks that show, down each column in turn."""
    shown = [i for i in blocks.shown()]
    return sorted(shown, key=lambda i: (blocks.blocks[i].x(), blocks.blocks[i].y()))


def test_blocks_go_side_by_side_and_back_in_reading_order(qapp):
    heights = [60, 40, 50, 30, 70]
    blocks = _blocks(heights)
    _laid_out(blocks, 700, 400)
    before = [block.geometry() for block in blocks.blocks]
    assert blocks.columns == 1 and blocks.heights(300) == heights
    assert len({block.x() for block in blocks.blocks}) == 1
    for columns in (2, 3, 2):
        blocks.set_columns(columns, heights)
        _laid_out(blocks, 700, 400)
        assert blocks.columns == columns == len({block.x() for block in blocks.blocks})
        assert _places(blocks) == list(range(5))
        assert max(block.geometry().bottom() for block in blocks.blocks) < 200
    blocks.set_columns(1)
    _laid_out(blocks, 700, 400)
    assert [block.geometry() for block in blocks.blocks] == before
    blocks.deleteLater()


def test_a_block_that_comes_up_shows_where_it_belongs(qapp):
    blocks = _blocks([60, 60, 60, 60])
    blocks.boxed.add(blocks.blocks[1])                  # it says itself when it shows
    blocks.blocks[1].hide()
    blocks.set_columns(2, blocks.heights(300))
    blocks.blocks[1].show()
    _laid_out(blocks, 700, 400)
    assert _places(blocks) == [0, 1, 2, 3]
    assert blocks.blocks[1].x() == blocks.blocks[0].x()
    blocks.deleteLater()


def test_a_block_with_nothing_left_in_it_takes_no_room(qapp):
    blocks = _blocks([60, 60, 60])
    blocks.blocks[1].findChild(QLabel).hide()
    blocks.sync_shown()
    assert blocks.shown() == [0, 2]
    _laid_out(blocks, 300, 400)
    assert blocks.blocks[2].y() == 60 + ss.BLOCK_GAP
    blocks.blocks[1].findChild(QLabel).show()
    blocks.sync_shown()
    assert blocks.shown() == [0, 1, 2]
    blocks.deleteLater()


def test_the_controls_are_over_the_list_or_beside_it(qapp):
    side, main = QLabel("controls"), QLabel("the list")
    panes = ss.Panes(side, main, gap=5)
    _laid_out(panes, 800, 300)
    over = (side.geometry(), main.geometry())
    assert not panes.beside and main.y() == side.geometry().bottom() + 1 + 5
    panes.set_beside(True)
    _laid_out(panes, 800, 300)
    assert panes.beside and side.width() == ss.SIDE_WIDTH and side.y() == 0
    assert main.x() == side.width() + ss.COLUMN_GAP and main.height() == 300
    panes.set_beside(False)
    _laid_out(panes, 800, 300)
    assert (side.geometry(), main.geometry()) == over
    panes.deleteLater()


def _tree_columns(rows):
    columns = ss.TreeColumns(ss.DrawerTree)
    columns.tree.setHeaderHidden(True)
    for i in range(rows):
        row = QTreeWidgetItem([f"row {i}"])
        row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        row.setCheckState(0, Qt.CheckState.Checked if i % 3 == 0 else Qt.CheckState.Unchecked)
        row.addChild(QTreeWidgetItem([f"in {i}"]))
        columns.tree.addTopLevelItem(row)
        row.setExpanded(i % 4 == 0)
    return columns


def _rows_of(trees):
    return [(tree.topLevelItem(i).text(0), tree.topLevelItem(i).isExpanded(),
             tree.topLevelItem(i).checkState(0), tree.topLevelItem(i).childCount())
            for tree in trees for i in range(tree.topLevelItemCount())]


def test_a_trees_rows_run_on_in_more_columns_as_they_stand(qapp):
    columns = _tree_columns(80)
    _laid_out(columns, 900, 300)
    before = _rows_of(columns.trees)
    columns.spread()
    assert columns.columns == 1                         # until there is room for more
    columns.set_most(3)
    assert columns.columns == 3
    each = [tree.topLevelItemCount() for tree in columns.trees]
    assert sum(each) == 80 and max(each) - min(each) <= 2
    assert _rows_of(columns.trees) == before            # open and ticked as they were
    columns.gather()
    assert _rows_of([columns.tree]) == before
    columns.spread()
    columns.set_most(1)
    assert columns.columns == 1 and _rows_of([columns.tree]) == before
    columns.clear()
    assert not any(tree.topLevelItemCount() for tree in columns.trees)
    columns.deleteLater()


def test_a_short_tree_stays_one_column_and_open_rows_count(qapp):
    columns = _tree_columns(4)
    _laid_out(columns, 900, 300)
    columns.spread()
    columns.set_most(3)
    assert columns.columns == 1
    columns.deleteLater()
    opened = _tree_columns(8)
    for i in range(8):
        row = opened.tree.topLevelItem(i)
        row.setExpanded(i == 0)
    for i in range(30):
        opened.tree.topLevelItem(0).addChild(QTreeWidgetItem([f"more {i}"]))
    _laid_out(opened, 900, 300)
    opened.set_most(2)
    opened.spread(by_rows=True)                         # what is under the first counts
    assert [tree.topLevelItemCount() for tree in opened.trees] == [1, 7]
    opened.deleteLater()


def test_a_lists_rows_run_on_across_and_back(qapp):
    rows = ss.ListColumns()
    for i in range(60):
        item = QListWidgetItem(f"{i}")
        item.setCheckState(Qt.CheckState.Unchecked)
        rows.addItem(item)
    _laid_out(rows, 900, 300)
    before = [rows.visualItemRect(rows.item(i)) for i in range(4)]
    rows.set_most(3)
    _laid_out(rows, 900, 300)
    assert rows.columns == 3
    places = [rows.visualItemRect(rows.item(i)) for i in range(6)]
    assert [place.y() for place in places[:3]] == [places[0].y()] * 3
    assert [place.x() for place in places[3:]] == [place.x() for place in places[:3]]
    assert places[3].y() > places[0].y() and places[0].x() < places[1].x() < places[2].x()
    assert rows.horizontalScrollBar().maximum() == 0
    for i in range(55):                                 # a search leaves a few
        rows.takeItem(0)
    rows.settle()
    assert rows.columns == 1
    rows.set_most(1)
    for i in range(55):
        rows.addItem(f"{i}")
    _laid_out(rows, 900, 300)
    assert [rows.visualItemRect(rows.item(i)).topLeft() for i in range(4)] == [
        place.topLeft() for place in before]
    rows.deleteLater()


def test_a_name_too_long_for_a_column_does_not_send_the_list_round(qapp, monkeypatch):
    """One column showed a scroll bar under it, two did not, and that bar's
    height was what told them apart, so each asked for the other until the
    stack ran out."""
    rows = ss.ListColumns()
    for name in ["W" * 90, *(f"Item {i:02}" for i in range(24))]:
        rows.addItem(name)
    asked, settle = [0], ss.ListColumns._settle

    def counted(self):
        asked[0] += 1
        if asked[0] < 20:                               # where the stack still holds
            settle(self)

    monkeypatch.setattr(ss.ListColumns, "_settle", counted)
    _laid_out(rows, 700, 300)
    rows.set_most(2)
    seen = set()
    for height in range(300, 700, 3):
        asked[0] = 0
        rows.resize(700, height)
        QApplication.processEvents()
        columns = rows.columns
        rows.settle()
        assert rows.columns == columns and asked[0] < 6, height
        seen.add(columns)
    assert seen == {1, 2}
    rows.deleteLater()


def test_what_opens_has_an_arrow_as_large_as_its_text(qapp):
    button = ss.ArrowButton(True)

    def arrow():
        return button.icon().pixmap(button.iconSize()).toImage()

    opened = arrow()
    button.set_open(False)
    closed = arrow()
    assert button.iconSize().width() == ss.ARROW_ROOM and opened != closed
    button.setProperty("scoScale", 2.0)
    button.set_scale(2.0)
    assert button.iconSize().width() == 2 * ss.ARROW_ROOM
    button.setProperty("scoScale", 1.0)
    button.set_open(True)
    assert button.iconSize().width() == ss.ARROW_ROOM and arrow() == opened
    button.deleteLater()


def test_set_sizes_and_layouts_grow_and_come_back(qapp):
    page = QWidget()
    row = QHBoxLayout(page)
    row.setContentsMargins(4, 5, 6, 7)
    row.setSpacing(3)
    light = QLabel()
    ss.keep_sizes(light, width=12, height=12)
    row.addWidget(light)
    ss.scale_widgets(page, 2.5)
    margins = row.contentsMargins()
    assert (light.width(), light.height()) == (30, 30) and row.spacing() == 8
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (10, 12, 15, 18)
    ss.scale_widgets(page, 1.0)
    margins = row.contentsMargins()
    assert (light.width(), light.height()) == (12, 12) and row.spacing() == 3
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (4, 5, 6, 7)
    page.deleteLater()


def test_a_drop_downs_own_list_is_laid_out_on_linux_too(qapp, monkeypatch):
    """PyQt there refuses a protected call on a list that Qt made, and the reviews run there."""
    asked = []

    def as_on_linux(view):
        if not sip.ispycreated(view):
            raise RuntimeError("no access to protected functions")
        asked.append(view)

    for kind in (QAbstractItemView, QListView, QListWidget):       # each has one of its own
        monkeypatch.setattr(kind, "scheduleDelayedItemsLayout", as_on_linux)
    page = QWidget()
    combo, mine = QComboBox(page), QListWidget(page)
    assert not sip.ispycreated(combo.view())
    for lay_out in (lambda: ss.scale_widgets(page, 2.0), lambda: lay_low(page, True)):
        asked.clear()
        lay_out()
        assert asked == [mine]
    page.deleteLater()


# -- a page that has to settle ---------------------------------------------------------

class _Reading(QWidget):
    """A reading as tall as *height* says for its width and its scale, whatever
    font the tests have."""

    def __init__(self, height):
        super().__init__()
        self._height = height
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def heightForWidth(self, width):  # noqa: N802 (Qt's name)
        return round(self._height(width, ss.scale_of(self)))

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return QSize(100, self.heightForWidth(self.width()))

    def set_scale(self, _scale):
        self.updateGeometry()


class _ReadingsWindow(QWidget):
    """A window with a block for each of *readings*, in a scroll area as a
    telemetry tab has them, and nothing else, drawn as large as fits."""

    def __init__(self, *readings):
        super().__init__()
        self.drawn = 0
        self._frame, page = QWidget(self), QWidget()
        self.area, self.blocks = QScrollArea(), ss.Blocks()
        self.bar = self.area.verticalScrollBar()
        for outer, inner in ((self._frame, page), (page, self.area)):
            layout = QVBoxLayout(outer)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(inner)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setWidget(self.blocks)
        for reading in readings:
            self.blocks.add_block(_Reading(reading))
        self.fit = ss.PageFit(self, self._frame, page, self._drew)
        self.fit.set_on(True)

    def _drew(self, _scale):
        self.drawn += 1
        if self.drawn > 40:
            self.fit.on = False                         # it would never stop

    def _fill(self, _event):
        self._frame.setGeometry(self.rect())
        self.fit.fit()

    showEvent = resizeEvent = _fill                     # as in a real one

    def show_at(self, width, height):
        self.drawn = 0
        self.resize(width, height)
        self.show()
        _pump()

    def all_show(self):
        """Every block does, with no scroll bar beside them."""
        return (not self.bar.isVisible() and self.bar.maximum() == 0
                and all(self.area.viewport().rect().contains(block.geometry())
                        for block in self.blocks.blocks if block.isVisible()))


def test_a_bar_that_shows_for_a_moment_does_not_send_the_tab_round(qapp):
    """One step larger, the blocks were taller than worked out and went in other
    columns. Back at the step that fits they still lay in those, so the scroll
    bar still showed, and its width made that step look like one never seen:
    the tab tried the larger one again, without end."""
    window = _ReadingsWindow(*(
        lambda _width, scale, heights=heights: heights[scale > 2.25] * scale
        for heights in zip((61, 61, 110, 40), (75, 68, 95, 36))))
    larger = sum(round(height * 2.3) for height in (95, ss.BLOCK_GAP, 36))
    window.show_at(2500, 296)
    assert window.fit.scale == 2.25 and window.all_show()
    for height in range(297, larger + 5):               # as its corner is dragged
        window.show_at(2500, height)
        assert window.drawn <= 4 and window.all_show(), height
        assert window.fit.scale == (2.25 if height < larger else 2.3), height
        assert not window.fit._grow_back.isActive(), height
    window.deleteLater()


def test_a_bar_goes_once_the_tab_fits(qapp):
    """It showed for a group that came up, until the tab was smaller. Four
    columns then took all the width there was, and one narrower by the bar
    needs another line, for which Qt kept the bar."""
    window = _ReadingsWindow(
        *(lambda _width, scale, height=height: height * scale for height in (61, 61, 90, 100)),
        lambda width, scale: (110 if width >= ss.BLOCK_WIDTH * scale - 1 else 180) * scale)
    group = window.blocks.blocks[3]
    window.blocks.boxed.add(group)                      # it says itself when it shows
    group.hide()
    window.show_at(2280, 300)
    before = window.fit.scale
    assert window.blocks.columns == 3 and window.all_show()
    group.show()
    _pump()
    assert window.blocks.columns == 4 and window.fit.scale < before and window.all_show()
    window.deleteLater()


def test_a_tab_too_long_for_its_window_scrolls_beside_its_bar(qapp):
    window = _ReadingsWindow(*[lambda _width, scale: 400 * scale] * 4)
    beside = window.bar.sizeHint().width()
    two = 2 * ss.BLOCK_WIDTH + ss.COLUMN_GAP + window.blocks.layout().contentsMargins().right()
    for width, columns in ((two, 1), (two + beside - 1, 1), (two + beside, 2)):
        window.show_at(width, BASE_HEIGHT)
        assert window.fit.scale == 1.0 and window.blocks.columns == columns, width
        assert window.bar.isVisible() and window.bar.maximum() > 0
    window.show_at(two, 808)                            # as tall as two columns are
    assert window.fit.scale == 1.0 and window.blocks.columns == 2 and window.all_show()
    window.fit.release()                                # in the drawer it scrolls again
    _pump()
    assert window.blocks.columns == 1 and window.bar.isVisible() and window.bar.maximum() > 0
    window.deleteLater()


# -- what draws itself, or is made later -------------------------------------------

def _inked(widget, area=None) -> QRect:
    """What *widget* draws on its own background (in *area*): the box round it."""
    image = widget.grab(area if area is not None else widget.rect()).toImage()
    back = image.pixelColor(image.width() - 1, 0)
    at = [(x, y) for x in range(image.width()) for y in range(image.height())
          if image.pixelColor(x, y) != back]
    assert at
    left, top = min(x for x, _y in at), min(y for _x, y in at)
    return QRect(left, top, max(x for x, _y in at) - left + 1, max(y for _x, y in at) - top + 1)


def test_the_shield_ring_and_its_percents_grow(qapp):
    rose = gt.ShieldRose()
    rose.set_faces((0.6, 0.6, 0.6, 0.6))
    wide = {}
    for scale in (1.0, 1.5, 2.0):
        rose.setStyleSheet(ss.font_css(scale))          # as its window has it
        ss.draw_at(rose, scale)
        rose.resize(round(330 * scale), rose.height())
        wide[scale] = _inked(rose).size()
    for scale in (1.5, 2.0):
        assert wide[scale].width() == pytest.approx(wide[1.0].width() * scale, rel=0.04)
        assert wide[scale].height() == pytest.approx(wide[1.0].height() * scale, rel=0.04)
    rose.deleteLater()


def test_the_makers_logo_grows(qapp):
    header = gt.MakerHeader()
    header.set_colors(OverlayColors.for_theme("misc"))
    before = header.logo.pixmap().deviceIndependentSize()
    ss.draw_at(header, 2.0)
    after = header.logo.pixmap().deviceIndependentSize()
    assert (after.width(), after.height()) == pytest.approx(
        (2 * before.width(), 2 * before.height()), abs=2)
    ss.draw_at(header, 1.0)
    assert header.logo.pixmap().deviceIndependentSize() == before
    header.deleteLater()


def test_a_sliders_ticks_grow(qapp):
    slider = StepSlider()
    slider.setRange(0, 1000)
    slider.set_steps((500,))
    slider.setValue(0)                                  # the handle is out of the way
    under = {}
    for scale in (1.0, 3.0):
        ss.draw_at(slider, scale)
        slider.resize(300, slider.minimumHeight())
        middle = QRect(140, slider.height() - scaled_px(TICK_HEIGHT, scale) - 1, 20,
                       scaled_px(TICK_HEIGHT, scale) + 1)
        under[scale] = _inked(slider, middle).height()
    assert under == {1.0: TICK_HEIGHT, 3.0: 3 * TICK_HEIGHT}
    slider.deleteLater()


def test_a_trees_arrows_grow(qapp):
    columns = _tree_columns(1)
    tree = columns.tree
    _laid_out(columns, 400, 200)
    drawn = {}
    for scale in (1.0, 2.0):
        ss.draw_at(tree, scale)
        QApplication.processEvents()
        row = tree.visualItemRect(tree.topLevelItem(0))
        drawn[scale] = _inked(tree.viewport(), QRect(0, row.y(), tree.indentation(), row.height()))
    assert drawn[2.0].width() > 1.5 * drawn[1.0].width()
    assert drawn[2.0].height() > 1.5 * drawn[1.0].height()
    columns.deleteLater()


def test_a_row_of_a_list_in_columns_takes_its_whole_cell(qapp):
    """By itself it is as wide as its text beside a check box of the style's
    size: with a larger one the text was cut."""
    rows = ss.ListColumns()
    for i in range(60):
        rows.addItem(f"{i}")
    _laid_out(rows, 900, 300)
    rows.set_most(3)
    _laid_out(rows, 900, 300)
    assert rows.columns == 3
    wide = {rows.visualItemRect(rows.item(i)).width() for i in range(60)}
    assert wide == {rows.cell}
    rows.deleteLater()


def test_an_item_added_to_the_order_comes_as_large_as_the_rest(drawer):
    drawer.set_catalog(drawer._minerals, _index())
    drawer.set_crafting_mode(CRAFTING_CRAFT)
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "crafting", 1500, 900)
    assert window.scale > 1.4
    drawer._order.add(RIFLE)
    [card] = drawer._order._cards
    assert card._count.minimumWidth() == scaled_px(26, window.scale)
    assert ss.scale_of(card) == window.scale
    [slider] = [slider for slider in card.findChildren(StepSlider)][:1]
    assert slider._tick == scaled_px(TICK_HEIGHT, window.scale)


# -- a real drawer's tabs in windows of their own -------------------------------------

FULL_SHIP = dataclasses.replace(
    SHIP, name="Anvil Asgard", class_name="ANVL_Asgard", shield_faces=(0.6,), hydrogen_fuel=0.9,
    quantum_fuel=0.8, boost=1.0, lights=tuple((name, LIGHT_NOMINAL) for name in ANNUNCIATORS),
    power=tuple((name, True) for name in POWER_SYSTEMS))
JUMP = dataclasses.replace(
    FULL_SHIP, quantum_state="traveling", quantum_destination="Hurston", quantum_eta_s=184.0,
    quantum_spool=1.0, quantum_calibration=1.0, quantum_distance_m=2.31e10)


def _fill(drawer):
    names = [f"Item {i:03}" for i in range(150)]
    drawer.set_items({name: BlueprintItem(name, frozenset({"Haul"}), "Cooler") for name in names},
                     set(names[::5]))
    names = sorted(ore.title() for ore in ORE_SIGNATURES) + sorted(set().union(*GEMS.values()))
    minerals = {name: MineralInfo(name, "", ("Aaron Halo", "Yela")) for name in names}
    drawer.set_catalog(minerals, CraftingIndex(
        {"gold": {"names": ["Gold"], "items": [["Cooler", name] for name in names[:40]]}}))
    terminals = [{"id": t, "is_available_live": 1, "name": f"Shop {t} - Town {t}",
                  "city_name": f"Town {t}", "star_system_name": "Stanton"} for t in range(1, 7)]
    drawer.set_shop_data(us.build_shop_data(
        [{"id_item": item, "item_name": f"Rifle {item}", "id_terminal": t, "price_buy": 10 * t}
         for item in range(1, 90) for t in range(1, 7)], terminals, 1_800_000_000))
    trade = [{"id": t, "is_available_live": 1, "nickname": f"TDD {t}", "city_name": f"Town {t}",
              "star_system_name": "Stanton"} for t in range(1, 7)]
    drawer.commodity.set_data(uc.build_commodity_data(
        [{"id_commodity": c, "commodity_name": f"Good {c}", "id_terminal": t,
          "price_buy": 100 * c if t % 2 else 0, "price_sell": 0 if t % 2 else 130 * c,
          "scu_buy": 500, "scu_sell": 500, "container_sizes": "1,2,4,8", "date_modified": 0}
         for c in range(1, 9) for t in range(1, 7)], trade,
        [{"name_full": "Anvil Asgard", "scu": 180, "container_sizes": "1,2,4,8"}], 1_800_000_000))
    _live(drawer, FULL_SHIP)


def _live(drawer, ship):
    drawer.set_telemetry(gt.STATUS_LIVE, TelemetrySnapshot(ship, PLAYER, GAME))


@pytest.fixture
def still_clock(monkeypatch):
    """Info's clock, its countdown and its ages stand still. They change every
    second, and each change asks for a new layout."""
    now, fill = 1_800_000_000, gt.InfoSection._fill_clock
    monkeypatch.setattr(gt, "time", types.SimpleNamespace(time=lambda: float(now)))
    monkeypatch.setattr(gt.InfoSection, "_fill_clock", lambda self, utc=None: fill(
        self, utc or QDateTime.fromSecsSinceEpoch(now).toUTC()))


@pytest.fixture
def drawer(qapp, english_ui, tmp_profile, still_clock):
    made = BlueprintDrawer()
    made.set_sections(SECTION_ICONS)
    _fill(made)
    made.show_docked()
    made.set_detached_visible(True)
    yield made
    for window in list(made._detached.values()):
        window.hide()
    made.hide()


def _pump(times=6):
    for _ in range(times):
        QApplication.processEvents()


def _undock(drawer, name, width=BASE_WIDTH, height=BASE_HEIGHT):
    drawer.detach_section(name, QRect(0, 0, BASE_WIDTH, BASE_HEIGHT))
    window = drawer._detached[name]
    window.resize(width, height)        # the tests' screen is smaller than some of them
    _pump()
    return window


def _look(window):
    fit = window._fit
    blocks = fit._blocks
    return (fit.scale, [list(run) for run in blocks._runs] if blocks is not None else None,
            [columns.columns for columns in window.page.findChildren(ss.TreeColumns)],
            [columns.columns for columns in window.page.findChildren(ss.ListColumns)],
            [panes.beside for panes in window.page.findChildren(ss.Panes)])


def test_with_the_option_off_a_window_changes_nothing(drawer):
    window = _undock(drawer, "ship")
    first = _look(window)
    assert first[0] == window.scale == 1.0
    for size in ((1500, 900), (260, 200), (700, 1200)):
        window.resize(*size)
        _pump()
        assert _look(window) == first
        assert window._frame.geometry() == window.rect()
    assert "font-size" not in ss.font_css(window.scale)


@pytest.mark.parametrize("name", WIDGET_TABS)
def test_every_tab_grows_with_its_window(drawer, name):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, name)
    drawer.notes.box.setText("Refining at CRU-L1")          # a tab with no other text
    small = (window.scale, window.font().pointSizeF(), window._title.font().pointSizeF())
    # The drawer's own size, but for a list so short that it leaves room.
    assert small[0] == 1.0 or (name == "minerals" and 1.0 < small[0] < 1.4)
    window.resize(1900, 1060)
    _pump()
    assert window.scale >= 1.4
    assert window._title.font().pointSizeF() == pytest.approx(
        small[2] / small[0] * window.scale, rel=0.01)
    texts = [widget for kind in (QLabel, QCheckBox, QPushButton, QLineEdit)
             for widget in window.page.findChildren(kind) if widget.isVisible() and widget.text()]
    assert texts and all(widget.font().pointSizeF() > 1.3 * small[1] for widget in texts)
    window.resize(BASE_WIDTH, BASE_HEIGHT)
    _pump()
    assert window.scale == small[0]


@pytest.mark.parametrize("name", ["ship", "minerals"])
def test_a_tab_is_twice_as_large_on_a_4k_screen_as_on_a_full_hd_one(drawer, name):
    """It stopped growing at four times its size in the drawer."""
    drawer.set_scale_with_window(True)
    _live(drawer, SHIP)                 # with little on it: the tests' font is a wide one
    window = _undock(drawer, name, 1920, 1080)
    full_hd = window.scale
    window.resize(3840, 2160)
    _pump()
    assert window.scale == pytest.approx(2 * full_hd, rel=0.05)


@pytest.mark.parametrize("name", TELEMETRY)
def test_a_telemetry_tab_fills_its_window_with_nothing_to_scroll(drawer, name):
    """Whatever the window's shape, and it is never drawn smaller than in the
    drawer to get there."""
    drawer.set_scale_with_window(True)
    window = _undock(drawer, name)
    blocks, bar = window._fit._blocks, window.page._scroll.verticalScrollBar()
    columns = set()
    for size in ((1900, 1060), (1060, 1900), (1500, 700), (2560, 1440), (900, 900)):
        window.resize(*size)
        _pump()
        assert window.scale >= 1.0 and bar.maximum() == 0, size
        assert _places(blocks) == blocks.shown()
        columns.add(blocks.columns)
    assert len(columns) > 1                             # a wide one is not laid out as a tall one


@pytest.mark.parametrize("name", ("minerals", *TELEMETRY))
def test_a_tab_is_as_large_whichever_way_its_window_got_there(drawer, name, monkeypatch):
    """To the step, and in a few looks however far the window jumped: leaving
    full screen, it once tried every size on the way down."""
    drawer.set_scale_with_window(True)
    window = _undock(drawer, name)
    looks, seen = [0], {}
    draw = window._fit._draw

    def counted(scale):
        looks[0] += scale != window.scale
        draw(scale)

    monkeypatch.setattr(window._fit, "_draw", counted)
    sizes = [(340, 520), (700, 520), (1280, 720), (1900, 1060), (520, 1300), (900, 640)]
    for size in sizes + sizes[::-1] + sizes[::2] + sizes[1::2]:
        looks[0] = 0
        window.resize(*size)
        _pump()
        assert looks[0] <= 4, size
        assert abs(seen.setdefault(size, window.scale) - window.scale) < 1.5 * SCALE_STEP, size
        bars = [tree.verticalScrollBar() for tree in window.page.findChildren(ss.DrawerTree)
                if tree.isVisible()] or [window.page._scroll.verticalScrollBar()]
        # It scrolls only where it is no larger than in the drawer.
        assert window.scale <= 1.0 or not any(bar.maximum() for bar in bars), size


@pytest.mark.parametrize("name", ("minerals", *TELEMETRY))
def test_at_any_size_it_settles_and_then_rests(drawer, name, qapp):
    """Two sizes could each send the tab to the other, and the window then
    drew itself without end."""
    drawer.set_scale_with_window(True)
    window = _undock(drawer, name)

    class Watch(QObject):
        asked = 0

        def eventFilter(self, _thing, event):  # noqa: N802 (Qt's name)
            Watch.asked += event.type() == QEvent.Type.LayoutRequest
            return False

    watch = Watch()
    for width, height in itertools.product(range(240, 1900, 166), range(160, 1100, 188)):
        window.resize(width, height)
        _pump()
        look = _look(window)
        window._fit.fit()
        assert _look(window) == look, (width, height)
        _pump()
        qapp.installEventFilter(watch)
        Watch.asked = 0
        _pump(4)
        qapp.removeEventFilter(watch)
        assert Watch.asked == 0 and _look(window) == look, (width, height)


def test_a_group_that_comes_up_fits_at_once_and_its_room_comes_back_later(drawer):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "ship")
    bar, tried = window.page._scroll.verticalScrollBar(), 0
    for size in ((1280, 720), (1000, 800), (700, 1000), (1600, 760)):
        _live(drawer, FULL_SHIP)
        window.resize(*size)
        _pump()
        before = window.scale
        _live(drawer, JUMP)
        _pump()
        during = window.scale
        assert during <= before and bar.maximum() == 0
        if during == before:
            continue                                    # there was room for it here
        tried += 1
        _live(drawer, FULL_SHIP)
        _pump()
        assert window.scale == during and window._fit._grow_back.isActive()
        assert window._fit._grow_back.interval() == ss.GROW_BACK_MS
        window._fit._grow_back.timeout.emit()
        assert window.scale == before
    assert tried


def test_a_list_runs_on_in_columns_and_its_controls_go_beside_it(drawer):
    drawer.set_scale_with_window(True)
    wide, tall = (1900, 700), (420, 900)
    minerals = _undock(drawer, "minerals", *wide)
    trees = drawer._mineral_columns.trees
    assert drawer._mineral_columns.columns > 1
    # Under three headings, one of the gems twice, with salvage.
    assert sum(tree.topLevelItemCount() for tree in trees) == len(ORE_SIGNATURES) + 10 + 4
    minerals.resize(*tall)
    _pump()
    assert drawer._mineral_columns.columns == 1
    commodity = _undock(drawer, "commodity", *wide)
    [panes] = commodity.page.findChildren(ss.Panes)
    assert panes.beside
    commodity.resize(*tall)
    _pump()
    assert not panes.beside
    crafting = _undock(drawer, "crafting", *wide)
    assert drawer._list.columns > 1
    crafting.resize(*tall)
    _pump()
    assert drawer._list.columns == 1


def test_an_ore_in_the_second_column_is_watched_as_in_the_first(drawer):
    drawer.set_scale_with_window(True)
    _undock(drawer, "minerals", 1900, 700)
    heard = []
    drawer.watched_changed.connect(lambda ores: heard.append(set(ores)))
    second = drawer._mineral_columns.trees[1]
    row = second.topLevelItem(0)
    assert row.text(0).lower() in ORE_SIGNATURES
    row.setCheckState(1, Qt.CheckState.Checked)
    ore = row.text(0).lower()
    assert heard == [{ore}]
    drawer.set_watched({ore})
    ticked = [tree.topLevelItem(i).text(0) for tree in drawer._mineral_columns.trees
              for i in range(tree.topLevelItemCount())
              if tree.topLevelItem(i).checkState(1) == Qt.CheckState.Checked]
    assert ticked == [ore.title()]


def _in_columns(drawer):
    """The names that show in each of the Minerals tab's columns."""
    return [[tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())
             if not tree.topLevelItem(i).isHidden()]
            for tree in drawer._mineral_columns.trees if not tree.isHidden()]


def test_a_heading_folds_its_minerals_in_every_column(drawer):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "minerals", 1900, 700)
    before, scale = _in_columns(drawer), window.scale
    assert len(before) > 1 and before[0][0] == "Ship Mineable"
    assert before[1][0].lower() in ORE_SIGNATURES           # its rows run on into the next one
    # A few are left open: the closed list is dealt out as if they were not.
    tree = drawer._mineral_columns.trees[1]
    left_open = before[1][:5]
    for i in range(5):
        tree.topLevelItem(i).setExpanded(True)

    def click(name):
        for tree in drawer._mineral_columns.trees:
            for row in tree.findItems(name, Qt.MatchFlag.MatchExactly):
                QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                                 pos=tree.visualItemRect(row).center())
                _pump()
                return

    click("Ship Mineable")
    after = [name for column in _in_columns(drawer) for name in column]
    assert after[:3] == ["Ship Mineable", "ROC/GEO Mineable", "Beradon"]
    assert len(after) == 14 and window.scale == scale       # the text stays its size
    click("Ship Mineable")
    assert _in_columns(drawer) == before
    rows = [tree.topLevelItem(i) for tree in drawer._mineral_columns.trees
            for i in range(tree.topLevelItemCount())]
    assert [row.text(0) for row in rows if row.isExpanded()] == left_open
    # A small group leaves enough for as many columns, and takes no room in them.
    click("ROC/GEO Mineable")
    after = _in_columns(drawer)
    names = [name for column in before for name in column]
    start = names.index("Beradon")
    assert [name for column in after for name in column] == names[:start] + names[start + 4:]
    assert len(after) == len(before)
    assert max(map(len, after)) == -(-(len(names) - 4) // len(after))


def test_a_heading_is_not_left_at_the_foot_of_a_column(qapp):
    """It goes with the rows it is for where the next column has room for it."""
    def dealt(names, most):
        columns = ss.TreeColumns(QTreeWidget)
        columns._wanted = lambda: most
        for name in names:
            row = QTreeWidgetItem([name])
            if name.isupper():
                ss.set_heading(row, not name.startswith("SHUT"))
            columns.tree.addTopLevelItem(row)
        columns.spread()
        return [[tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
                for tree in columns.trees]

    assert dealt(["A", "a", "b", "B", "c", "d", "e"], 2) == [["A", "a", "b"],
                                                             ["B", "c", "d", "e"]]
    # A folded one has nothing after it, and a full column takes no more.
    assert dealt(["A", "a", "b", "SHUT", "c", "d", "e"], 2) == [["A", "a", "b", "SHUT"],
                                                                ["c", "d", "e"]]
    assert dealt(["A", "a", "b", "B", "c", "d", "e", "f"], 2) == [["A", "a", "b", "B"],
                                                                  ["c", "d", "e", "f"]]


def test_a_heading_has_a_larger_arrow_beside_larger_text(drawer):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "minerals", 1900, 700)
    assert window.scale > 1
    tree, image = drawer._mineral_tree, drawer._mineral_tree.viewport().grab().toImage()
    step = tree.indentation()
    assert step > 20 and tree.columnWidth(2) == step        # the margin grows as it does

    def arrow(row, left):
        rect = tree.visualItemRect(tree.topLevelItem(row))
        return {(x, y - rect.top()) for y in range(rect.top(), rect.bottom() + 1)
                for x in range(step) if image.pixelColor(left + x, y).alpha() > 100}

    assert tree.topLevelItem(0).text(0) == "Ship Mineable"
    opened, closed = arrow(0, 0), arrow(1, step)            # the mineral's a step in
    assert len(closed) > 20 and opened != closed
    assert abs(len(opened) - len(closed)) < len(closed) / 4
    assert not arrow(1, 0)


def test_an_item_left_open_stays_open_in_its_column(drawer):
    drawer.set_scale_with_window(True)
    _undock(drawer, "finder", 1900, 700)
    drawer._finder_search.setText("rifle")
    _pump()
    columns = drawer._finder_columns
    assert columns.columns > 1
    row = columns.trees[1].topLevelItem(1)
    name = row.text(0)
    row.setExpanded(True)
    drawer._render_finder()                             # as when a distance comes in
    opened = [tree.topLevelItem(i).text(0) for tree in columns.trees
              for i in range(tree.topLevelItemCount()) if tree.topLevelItem(i).isExpanded()]
    assert opened == [name]


def _least(window):
    """The least its corner can be dragged to, as Qt works it out."""
    return QLayout.closestAcceptableSize(window, DETACHED_MIN_SIZE)


def test_the_window_holds_to_its_texts_while_its_tab_does_not_scale(drawer):
    """As it did before there was the option: Commodity's boxes were cut off
    in a window dragged too low."""
    window = _undock(drawer, "commodity")
    held = _least(window)
    assert held.height() > 1.5 * DETACHED_MIN_SIZE.height()
    drawer.set_scale_with_window(True)
    assert _least(window) == DETACHED_MIN_SIZE
    drawer.set_scale_with_window(False)
    _pump()
    assert _least(window) == held
    window.resize(500, 700)
    _pump()
    assert window._frame.geometry() == window.rect()


def test_no_layout_holds_a_tab_that_scales_to_a_height(drawer):
    """Windows keeps a window to the height its layout says its texts need, so
    one drawn larger could not be dragged smaller again."""
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "ship", 1900, 1060)
    assert window.layout() is None and not window.hasHeightForWidth()
    assert window.minimumSize() == DETACHED_MIN_SIZE
    window.resize(DETACHED_MIN_SIZE)
    _pump()
    assert window.size() == DETACHED_MIN_SIZE and window._frame.geometry() == window.rect()
    assert window.scale == SMALLEST_SCALE


def test_minerals_all_show_after_full_screen_too(drawer):
    """It was fitted before its size grip was back, so its last row was cut."""
    drawer.set_game_running(False)
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "minerals")
    bar, larger = drawer._mineral_tree.verticalScrollBar(), 0
    for height in range(420, 1100, 34):
        window.resize(400, height)
        _pump()
        window.set_full_screen(True)
        _pump()
        window.set_full_screen(False)
        _pump()
        assert window._grip.isVisibleTo(window)
        larger += window.scale > 1
        assert window.scale <= 1 or bar.maximum() == 0, height
    assert larger


def test_minerals_that_arrive_late_and_a_search_that_finds_none(drawer):
    """The window is fitted to its list again whenever that is filled."""
    minerals, crafting = drawer._minerals, drawer._crafting
    drawer.set_catalog({}, CraftingIndex())
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "minerals", 1900, 700)
    drawer.set_catalog(minerals, crafting)
    _pump()
    late = _look(window)
    window._fit.fit()
    assert _look(window) == late and drawer._mineral_columns.columns > 1
    drawer._mineral_search.setText("no such ore")
    _pump()
    assert not drawer._mineral_tree.topLevelItemCount()
    window.resize(900, 1060)
    _pump()
    drawer._mineral_search.setText("")
    _pump()
    after = _look(window)
    window.resize(400, 400)
    _pump()
    window.resize(900, 1060)
    _pump()
    assert _look(window) == after


def _picture(drawer, name):
    if not drawer.is_open():
        drawer.open_section(name)
    _pump()
    return drawer.grab().toImage()


@pytest.mark.parametrize("name", SECTION_ICONS)
def test_a_tab_goes_back_to_the_drawer_exactly_as_it_was(drawer, name):
    modes = CRAFTING_MODES if name == "crafting" else [None]
    for mode in modes:
        if mode is not None:
            drawer.set_crafting_mode(mode)
        before = _picture(drawer, name)
        drawer.set_scale_with_window(True)
        window = _undock(drawer, name, 1900, 1060)
        assert window.scale > 1
        drawer.attach_section(name)
        _pump()
        assert _picture(drawer, name) == before, mode
        drawer.close_drawer()
        drawer.set_scale_with_window(False)


@pytest.mark.parametrize("name", ["ship", "commodity", "crafting"])
def test_ticked_off_a_window_looks_as_if_it_was_never_on(drawer, name):
    window = _undock(drawer, name, 1500, 900)
    before = window.grab().toImage()
    drawer.set_scale_with_window(True)
    _pump()
    assert window.scale > 1 and window.grab().toImage() != before
    drawer.set_scale_with_window(False)
    _pump()
    assert window.grab().toImage() == before


@pytest.mark.parametrize("name", TELEMETRY)
def test_a_tab_that_fitted_its_window_scrolls_again_where_it_does_not_grow(drawer, name):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, name, 1500, 900)
    area = window.page._scroll
    assert window.scale > 1 and not area.verticalScrollBar().maximum()
    drawer.set_scale_with_window(False)
    window.resize(360, 240)
    _pump()
    assert area.verticalScrollBar().isVisible() and area.verticalScrollBar().maximum() > 0
    window.resize(1500, 900)
    drawer.set_scale_with_window(True)
    _pump()
    drawer.attach_section(name)
    assert area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def test_a_new_theme_looks_the_same_as_one_that_was_there_first(drawer):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "ship", 1500, 900)
    before = window.grab().toImage()
    drawer.apply_colors(OverlayColors.for_theme("anvil"))
    _pump()
    themed = window.grab().toImage()
    drawer.attach_section("ship")
    again = _undock(drawer, "ship", 1500, 900)
    assert again.grab().toImage() == themed != before


def test_the_arrows_take_a_new_themes_color(drawer):
    """They are pictures: a dark theme's stayed on a light panel, where it can
    hardly be seen."""
    drawer.set_crafting_mode(CRAFTING_CRAFT)
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "crafting", 1500, 900)
    arrow = ss.ArrowButton(True, drawer._order)
    arrow.show()

    def color():
        image = arrow.icon().pixmap(arrow.iconSize()).toImage()
        return max((image.pixelColor(x, y) for x in range(image.width())
                    for y in range(image.height())), key=QColor.alpha)

    dark = color()
    drawer.apply_colors(OverlayColors.for_theme("light"))
    _pump()
    light, theme = color(), QColor(OverlayColors.for_theme("light").secondary)
    assert window.scale > 1 and dark.lightness() - light.lightness() > 50
    assert abs(light.lightness() - theme.lightness()) < 6


def test_the_readings_open_as_large_as_their_tab(drawer):
    """And no taller than its window, also where the tab is larger than that,
    down to the size they have in the drawer. Over the gear, which is at the bottom."""
    drawer.open_section("ship")
    _pump()
    drawer.ship.open_picker()
    popup = drawer.ship._popup
    plain, size = popup.grab().toImage(), popup.size()
    popup.hide()
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "ship", 1900, 1060)
    drawer.ship.open_picker()
    scale = min(window.scale, window_scale(1900, 1060))
    assert popup.width() == scaled_px(size.width(), scale) > size.width()
    assert popup.tree.font().pointSizeF() > 1.3 * window.font().pointSizeF()
    gear = drawer.ship._gear.mapToGlobal(drawer.ship._gear.rect().topRight())
    assert window.y() <= popup.y() == gear.y() - 2 - popup.height()
    popup.hide()
    drawer.attach_section("ship")
    drawer.open_section("ship")
    _pump()
    drawer.ship.open_picker()
    assert popup.size() == size and popup.grab().toImage() == plain
    popup.hide()
    low = _undock(drawer, "ship", 500, 260)
    drawer.ship.open_picker()
    assert popup.size() == size and popup.height() > low.height()
    popup.hide()


def test_a_window_opened_later_takes_the_option_and_one_put_back_lets_go(drawer):
    drawer.set_scale_with_window(True)
    window = _undock(drawer, "player", 1500, 900)
    assert window.scale > 1
    drawer.attach_section("player")
    assert not window._fit.on and ss.scale_of(drawer.player) == 1.0
    window._fit.later()                                 # nothing asks it again
    assert not window._fit._soon.isActive()


# -- what a tablet is told ------------------------------------------------------------

def _without_ids(node):
    """A node without the names of this PC's widgets."""
    if isinstance(node, dict):
        return {key: _without_ids(value) for key, value in node.items()
                if key not in ("id", "checkIds", "path")}
    return [_without_ids(part) for part in node] if isinstance(node, list) else node


@pytest.mark.parametrize("name", ON_A_TABLET)
def test_a_tablet_reads_a_tab_the_same_however_a_window_shows_it(drawer, name):
    assert tuple(drawer.tablet_pages()) == ON_A_TABLET
    page = drawer.tablet_pages()[name]
    before = _without_ids(Snapshot(drawer.colors).page_node(page))
    drawer.set_scale_with_window(True)
    window = _undock(drawer, name, 1900, 700)
    assert window.scale > 1
    assert _without_ids(Snapshot(drawer.colors).page_node(page)) == before


def test_a_tablet_is_told_where_the_blocks_and_the_controls_are(drawer):
    pages = drawer.tablet_pages()

    def blocks_of(name):
        return Snapshot(drawer.colors).page_node(pages[name])

    # The hangars come up between two others, each keeping its number.
    drawer.set_hidden_readings({
        gt.reading_id("info", "hangar", row) for row in ("countdown", "next", "then", "synced")})
    without = blocks_of("info")
    assert [start for start, _number in without["blocks"]] == sorted(
        {start for start, _number in without["blocks"]}) and without["blocks"][0] == [0, 0]
    drawer.set_hidden_readings(())
    numbers, more = ([number for _start, number in node["blocks"]]
                     for node in (without, blocks_of("info")))
    assert set(numbers) < set(more) and more == sorted(more) and len(more) == len(numbers) + 1
    # What goes where on it, in the drawer's order: what looks through the list, what the
    # tab is told, the list itself, and at its end what can be done.
    places = [(kid.get("at"), kid["t"]) for kid in blocks_of("commodity")["kids"]]
    assert places[:2] == [("bar", "row"), ("bar", "edit")] and ("side", "card") in places
    assert ("main", "tree") in places and places[-1] == ("foot", "button")
    assert [place for place, _kind in places] == sorted(
        (place for place, _kind in places), key=["bar", "side", "main", "foot"].index)


def test_a_tablet_is_told_whether_to_scale(drawer):
    view = TabletView(drawer)
    assert view.meta()["scale"] is False
    drawer.set_scale_with_window(True)
    assert view.meta()["scale"] is True
    view.deleteLater()


def test_the_page_has_its_sums_before_it_draws():
    html = (TABLET_PAGE / "index.html").read_text(encoding="utf-8")
    for script in ("fit.js", "cockpit.js", "taps.js"):
        assert 0 < html.index(f'src="/{script}"') < html.index('src="/tablet.js"')
    files = page_files()                                # and gets all it asks for
    assert set(re.findall(r'(?:src|href)="(/[^"]+)"', html)) <= set(files)
    assert files["/fit.js"] == (TABLET_PAGE / "fit.js").read_bytes()


def _rule(css, selector):
    """The declarations of *selector*'s own rule in the page's style sheet."""
    [body] = re.findall(rf"^{re.escape(selector)} {{([^}}]*)}}", css, re.MULTILINE)
    return " ".join(body.split())


def test_the_page_counts_on_the_sizes_its_style_sheet_gives():
    """tablet.js works out what fits from these before anything is drawn, so
    with another gap here a tab would run past its screen."""
    css = (TABLET_PAGE / "tablet.css").read_text(encoding="utf-8")
    script = (TABLET_PAGE / "tablet.js").read_text(encoding="utf-8")
    script = re.sub(r"//.*", "", script)

    def number(name):
        [value] = re.findall(rf"\b{name}(?: =|:) (\d+)[,; ]", script)
        return int(value)

    across, down = number("PAGE_ACROSS") // 2, number("PAGE_DOWN") // 2
    assert f"padding: {down}px {across}px;" in _rule(css, "#page")
    [size] = re.findall(r"const SIZE = \{(.*?)\};", script, re.DOTALL)
    column, gap, between = (int(value) for value in re.fullmatch(
        r"\s*column: (\d+), gap: (\d+), between: (\d+), across: PAGE_ACROSS, down: PAGE_DOWN\s*",
        size).groups())
    assert f"gap: {between}px;" in _rule(css, ".fitcols")
    assert f"gap: {gap}px;" in _rule(css, ".fitcol")
    [scale] = re.findall(r"const SCALE = ([\d.]+);", script)
    assert column == pytest.approx(ss.BLOCK_WIDTH * float(scale), abs=2)


# -- the option ----------------------------------------------------------------------

@pytest.fixture
def tab(qapp, english_ui, tmp_profile):
    made = OverlayTab()
    yield made
    made.hide()
    made.deleteLater()


def test_the_tick_box_is_under_follow_my_ship_and_off(tab):
    tab.resize(1900, 900)
    tab.show()
    _pump()
    box, follow = tab._scale_with_window, tab._follow_ship
    at, over = (widget.mapTo(tab._looks_box, QPoint(0, 0)) for widget in (box, follow))
    assert at.x() == over.x()
    assert 0 < at.y() - over.y() < 3 * follow.height()  # the next line
    assert box.text() == "Scale tabs with window size when undocked" and box.toolTip()
    assert not box.isChecked() and not AppSettings.get_sco_scale_with_window()


def test_a_tick_is_saved_and_handed_on(tab):
    heard = []
    tab.options_changed.connect(lambda: heard.append(AppSettings.get_sco_scale_with_window()))
    tab._scale_with_window.setChecked(True)
    tab._scale_with_window.setChecked(False)
    assert heard == [True, False]
    tab._scale_with_window.setChecked(True)
    again = OverlayTab()
    assert again._scale_with_window.isChecked()
    again.deleteLater()


def test_the_overlay_hands_it_to_its_drawer(drawer, monkeypatch):
    """What MainWindow calls, on a real overlay, and what it comes to."""
    monkeypatch.setattr("src.gui.sco_overlay.BlueprintDrawer", lambda *_args: drawer)
    overlay = ScoOverlay()
    window = _undock(drawer, "ship", 1500, 900)
    assert overlay.drawer is drawer and window.scale == 1.0
    overlay.set_scale_with_window(True)
    _pump()
    assert window.scale > 1.4 and drawer.scale_with_window
    overlay.set_scale_with_window(False)
    _pump()
    assert window.scale == 1.0 and not drawer.scale_with_window


def test_a_settings_backup_carries_it(tmp_profile):
    assert AppSettings.profile_default_values()[AppSettings.SCO_SCALE_WITH_WINDOW] is False
    AppSettings.set_sco_scale_with_window(True)
    backup = AppSettings.export_all_values()
    AppSettings.set_sco_scale_with_window(False)
    AppSettings.import_values(backup)
    assert AppSettings.get_sco_scale_with_window()


def test_the_layout_direction_reads_back(qapp):
    """``Panes.beside`` is what was asked for, and the layout follows it."""
    panes = ss.Panes(QLabel("a"), QLabel("b"), gap=4)
    for beside in (True, False, True):
        panes.set_beside(beside)
        assert (panes.layout().direction() == QBoxLayout.Direction.LeftToRight) == beside
    panes.deleteLater()
