"""The String Editor's filters (4.0.1): all of them in view at any width, each
with how many rows it holds."""
from collections import Counter

import pytest
from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from src.gui.string_filter_bar import StringFilterBar
from src.gui.wrap_layout import WrapLayout
from src.utils.entry_filter import (
    ALL_CATEGORIES, SEARCH_FIELDS, SEARCH_KEY, STATUSES, Matches, StringFilters,
)
from src.utils.settings import AppSettings

pytestmark = pytest.mark.unit

LIST, TABLE = AppSettings.STRING_VIEWS


# -- lines that go on to the next ------------------------------------------------------


class _Block(QLabel):
    """A widget of one size, so the lines can be worked out by hand."""

    def __init__(self, width, height=20):
        super().__init__()
        self.setFixedSize(width, height)


def _wrapped(qapp, *widths, width):
    page = QWidget()
    layout = WrapLayout(page, gap=10, line_gap=5)
    blocks = [_Block(w) for w in widths]
    for block in blocks:
        layout.addWidget(block)
        block.show()
    layout.setGeometry(QRect(0, 0, width, 100))
    return page, layout, blocks


def test_what_does_not_fit_goes_on_to_the_next_line(qapp):
    _page, layout, blocks = _wrapped(qapp, 100, 100, 100, width=220)
    assert [(b.x(), b.y()) for b in blocks] == [(0, 0), (110, 0), (0, 25)]
    assert layout.heightForWidth(220) == 45
    assert layout.heightForWidth(320) == 20        # 3 x 100 and 2 gaps fit exactly
    assert layout.heightForWidth(319) == 45


def test_the_widest_is_the_least_it_needs(qapp):
    _page, layout, _blocks = _wrapped(qapp, 40, 130, 60, width=50)
    assert layout.minimumSize().width() == 130
    assert layout.sizeHint().width() == 40 + 130 + 60 + 2 * 10
    assert layout.heightForWidth(10) == 3 * 20 + 2 * 5     # one on each line, at the worst


def test_what_is_hidden_takes_no_room(qapp):
    _page, layout, blocks = _wrapped(qapp, 100, 100, 100, width=220)
    blocks[1].hide()
    layout.setGeometry(QRect(0, 0, 220, 100))
    assert (blocks[2].x(), blocks[2].y()) == (110, 0)


def test_each_stands_in_the_middle_of_its_line(qapp):
    page = QWidget()
    layout = WrapLayout(page)
    low, high = _Block(10, 10), _Block(10, 30)
    for block in (low, high):
        layout.addWidget(block)
        block.show()
    layout.setGeometry(QRect(0, 0, 100, 30))
    assert (low.y(), high.y()) == (10, 0)


class _Growing(QLabel):
    """One that expands, from *width* on."""

    def __init__(self, width):
        super().__init__()
        self.setMinimumWidth(width)
        self.setFixedHeight(20)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)


def _placed(layout, blocks, width):
    for block in blocks:
        layout.addWidget(block)
        block.show()
    layout.setGeometry(QRect(0, 0, width, 100))
    return [(b.x(), b.y(), b.width()) for b in blocks]


@pytest.mark.parametrize("widths, width, expected", [
    # As wide as each other, to the last pixel.
    ((40, 40, 40), 320, [(0, 0, 100), (110, 0, 100), (220, 0, 100)]),
    ((40, 40, 40), 322, [(0, 0, 100), (110, 0, 101), (221, 0, 101)]),
    # One that needs more than its share leaves the others less.
    ((40, 160, 40), 320, [(0, 0, 70), (80, 0, 160), (250, 0, 70)]),
    # By what each needs, all on one line, or else the last alone on the next.
    ((100, 100, 100), 320, [(0, 0, 100), (110, 0, 100), (220, 0, 100)]),
    ((100, 100, 100), 319, [(0, 0, 154), (164, 0, 155), (0, 25, 319)]),
])
def test_what_expands_shares_its_line(qapp, widths, width, expected):
    page = QWidget()
    layout = WrapLayout(page, gap=10, line_gap=5)
    assert _placed(layout, [_Growing(w) for w in widths], width) == expected
    assert layout.heightForWidth(width) == expected[-1][1] + 20


def test_one_that_expands_leaves_the_others_as_they_are(qapp):
    page = QWidget()
    layout = WrapLayout(page, gap=10, line_gap=5)
    assert _placed(layout, [_Block(60), _Growing(30), _Block(50)], 300) == [
        (0, 0, 60), (70, 0, 170), (250, 0, 50)]


def test_its_gaps_can_be_those_of_the_layout_it_is_in(qapp):
    page = QWidget()
    column = QVBoxLayout(page)
    column.setSpacing(13)
    layout = WrapLayout(gap=None, line_gap=None)
    column.addLayout(layout)
    assert _placed(layout, [_Block(100), _Block(100), _Block(100)], 220) == [
        (0, 0, 100), (113, 0, 100), (0, 33, 100)]


# -- the filters -----------------------------------------------------------------------


@pytest.fixture
def bar(qapp, english_ui):
    bar = StringFilterBar()
    bar.set_categories({"Other", "Missions", "Ships", "Gear"})
    bar.changes = []
    bar.changed.connect(lambda: bar.changes.append(bar.filters()))
    return bar


def test_it_starts_with_everything_showing(bar):
    assert bar.filters() == StringFilters()


def test_each_control_sets_its_own_filter(bar):
    bar.category_buttons["Ships"].click()
    assert bar.filters().category == "Ships"
    bar.status_checks["Unmodified"].click()
    assert bar.filters().statuses == set(STATUSES) - {"Unmodified"}
    bar.search_in[SEARCH_KEY].click()
    assert bar.filters().fields == set(SEARCH_FIELDS) - {SEARCH_KEY}
    for tick, name in ((bar.favorites_only_check, "favorites_only"),
                       (bar.bp_titles_check, "bp_titles_only"),
                       (bar.bp_descs_check, "bp_descs_only")):
        assert getattr(bar.filters(), name) is False
        tick.click()
        assert getattr(bar.filters(), name) is True
    assert len(bar.changes) == 6


def test_a_search_waits_for_the_typing_to_stop(bar):
    for text in ("g", "gl", "gla"):
        bar.search_box.setText(text)
    assert bar.changes == [] and bar._search_timer.isActive()
    bar._search_timer.timeout.emit()
    assert [f.text for f in bar.changes] == ["gla"]


def test_enter_searches_at_once(bar):
    bar.search_box.setText("gla")
    bar.search_box.returnPressed.emit()
    assert len(bar.changes) == 1 and not bar._search_timer.isActive()


def test_clear_puts_every_filter_back_and_says_so_once(bar):
    bar.search_box.setText("gla")
    bar.category_buttons["Gear"].click()
    for tick in (bar.status_checks["New"], bar.search_in[SEARCH_KEY], bar.favorites_only_check,
                 bar.bp_titles_check, bar.bp_descs_check, bar.ship_vehicle_names_only_check):
        tick.click()
    bar.changes.clear()
    bar.clear()
    assert bar.changes == [StringFilters()]
    assert not bar._search_timer.isActive()


def test_the_full_tables_own_filters_count_only_there(bar):
    bar.ship_vehicle_names_only_check.setChecked(True)
    assert bar.filters(("", "key")) == StringFilters()
    bar.set_view(TABLE)
    assert bar.filters(("", "key")) == StringFilters(
        ship_vehicle_names_only=True, columns=("", "key"))
    assert not bar.grouped_sort_btn.isHidden()
    bar.set_view(LIST)
    assert bar.grouped_sort_btn.isHidden() and bar.ship_vehicle_names_only_check.isHidden()


def test_picking_a_view_says_so_once(bar):
    picked = []
    bar.view_picked.connect(picked.append)
    for _ in range(2):
        bar.view_buttons[TABLE].click()
    bar.view_buttons[LIST].click()
    assert picked == [TABLE, LIST]


def test_categories_come_in_their_order_and_the_picked_one_stays(bar):
    assert list(bar.category_buttons) == [ALL_CATEGORIES, "Ships", "Gear", "Missions", "Other"]
    bar.category_buttons["Gear"].click()
    old = bar.category_buttons["Gear"]
    bar.set_categories({"Gear", "Ships", "Something New"})
    assert list(bar.category_buttons) == [ALL_CATEGORIES, "Ships", "Gear", "Something New"]
    assert bar.filters().category == "Gear" and bar.category_buttons["Gear"] is not old
    assert old.parent() is None         # a language switch must not find it still there
    bar.set_categories({"Ships"})
    assert bar.filters().category == ALL_CATEGORIES
    kept = bar.category_buttons["Ships"]
    bar.set_categories({"Ships"})               # a reload: nothing moves
    assert bar.category_buttons["Ships"] is kept


def test_every_filter_shows_how_many_rows_it_holds(bar):
    bar.set_counts(Matches(shown=[0, 1], categories=Counter({"Ships": 1200, "Gear": 3}),
                           statuses=Counter({"Modified": 2}), favorites=4, bp_titles=5, bp_descs=6))
    assert bar.category_buttons[ALL_CATEGORIES].text() == "All  1,203"
    assert bar.category_buttons["Ships"].text() == "Ships  1,200"
    assert bar.category_buttons["Missions"].text() == "Missions  0"
    assert bar.status_checks["Modified"].text() == "Modified  2"
    assert [t.text() for t in (bar.favorites_only_check, bar.bp_titles_check, bar.bp_descs_check)
            ] == ["★ Favorites Only  4", "BP Titles  5", "BP Descriptions  6"]
    bar.set_counts(None)
    assert bar.category_buttons["Ships"].text() == "Ships"


def test_a_category_with_nothing_in_it_is_grey_and_can_still_be_picked(bar):
    bar.set_counts(Matches(categories=Counter({"Ships": 1})))
    assert bar.category_buttons["Gear"].property("none") is True
    assert bar.category_buttons["Ships"].property("none") is False
    assert bar.category_buttons["Gear"].isEnabled()


def test_a_button_is_wide_enough_for_the_bold_it_turns_when_picked(bar):
    button = bar.category_buttons["Missions"]
    before = button.minimumWidth()
    button.click()
    button.ensurePolished()
    bold = button.font()
    bold.setBold(True)
    from PyQt6.QtGui import QFontMetrics
    assert button.minimumWidth() == before >= QFontMetrics(bold).horizontalAdvance("Missions") + 24


def test_a_narrow_bar_grows_higher_and_hides_nothing(bar):
    bar.show()
    least = bar.minimumSizeHint().width()
    # Not much wider than its search box, its ticks and the view switch.
    assert least < 700
    assert bar.heightForWidth(least) > bar.heightForWidth(2500)
    bar.resize(least, bar.heightForWidth(least))
    for widget in (*bar.category_buttons.values(), *bar.status_checks.values(),
                   bar.favorites_only_check, bar.bp_descs_check, bar.clear_filters_btn):
        corner = widget.mapTo(bar, widget.rect().bottomRight())
        assert bar.rect().contains(corner), widget.text()
    bar.hide()
