"""The String Editor's list (4.0.1): a ship, an item or a mission on each row."""
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QStyle, QStyleOptionViewItem

from src.gui.string_list import (
    LIST_CATEGORY, LIST_DESCRIPTION, LIST_NAME, LIST_ORDER, LIST_STAR, LIST_STATUS, MARKS_ROLE,
    SORT_BEST, SORT_KEY, SORT_NAME, StringListDelegate, StringListModel, StringListView, entry_text,
)
from src.gui.string_preview import highlight_color
from src.gui.string_table_model import _group_sort_key, widest_text
from src.gui.theme import get_title_color, is_light
from src.models.string_model import StringEntry
from src.utils.string_groups import PART_DESCRIPTION, group_strings, search_words

pytestmark = pytest.mark.unit


def _entry(key, text, category, custom="", status="Unmodified"):
    return StringEntry(key=key, source_file="global", category=category, original_value=text,
                       custom_value=custom, status="Modified" if custom else status)


def _strings():
    return [
        _entry("vehicle_NameAEGS_Gladius", "Aegis Gladius", "Ships", "*01-Dart"),
        _entry("vehicle_DescAEGS_Gladius", "A light fighter.\\nFast.", "Ships", status="Enhanced"),
        _entry("vehicle_NameDRAK_Cutlass", "Drake Cutlass", "Ships"),
        _entry("item_NameRifle", "P4 Rifle", "Gear"),
        _entry("Bounty_Title_001", "Wanted <EM4>[BP]</EM4>", "Missions"),
        _entry("Bounty_Desc_001", "Find them.", "Missions"),
        _entry("Raid_Desc_002", "Find them again, " + "far away, " * 12 + "with a rifle.",
               "Missions"),
        _entry("hud_fire", "Fire", "Other"),
    ]


@pytest.fixture
def entries():
    return _strings()


@pytest.fixture
def model(qapp, english_ui, entries):
    model = StringListModel()
    groups = group_strings(entries, [_group_sort_key(e.key) for e in entries],
                           {"Bounty_Title_001": ["Bounty_Desc_001"]})
    model.set_source(entries, groups, "*")
    model.set_rows(list(range(len(groups))), [])
    return model


def _column(model, column):
    return [model.data(model.index(row, column)) for row in range(model.rowCount())]


def _search(model, *words):
    model.set_rows(list(range(len(model.groups))), list(words))


# -- what a row shows ------------------------------------------------------------------


def test_a_row_for_each_thing_with_its_name_and_its_description(model):
    rows = dict(zip(_column(model, LIST_NAME), _column(model, LIST_DESCRIPTION)))
    assert rows["Dart"] == "A light fighter. Fast."
    assert rows["Wanted [BP]"] == "Find them."
    assert rows["P4 Rifle"] == ""
    # A description with no title of its own goes by its key.
    assert rows["Raid_Desc_002"].startswith("Find them again, far away")
    assert len(rows) == model.rowCount() == 6


def test_a_ships_star_and_number_have_columns_of_their_own(model, entries):
    row = model.row_of_entry(0)
    assert [model.data(model.index(row, c)) for c in (LIST_STAR, LIST_ORDER, LIST_NAME)] == [
        "★", "01", "Dart"]
    other = model.row_of_entry(2)
    assert [model.data(model.index(other, c)) for c in (LIST_STAR, LIST_ORDER)] == ["☆", ""]
    assert model.data(model.index(model.row_of_entry(3), LIST_STAR)) == ""    # no ship
    assert entry_text(entries[0], "*") == "Dart"
    assert entry_text(_entry("vehicle_NameX", "Stock", "Ships", "*02-"), "*") == "Stock"


def test_the_state_is_the_one_that_says_the_most(model, entries):
    assert model.data(model.index(model.row_of_entry(0), LIST_STATUS)) == "Modified"
    entries[0].custom_value, entries[0].status = "", "Unmodified"
    assert model.data(model.index(model.row_of_entry(0), LIST_STATUS)) == "Enhanced"


def test_a_borrowed_title_is_dimmed_and_changes_with_the_title(qapp, english_ui):
    entries = _strings()
    groups = group_strings(entries, [_group_sort_key(e.key) for e in entries],
                           {"Bounty_Title_001": ["Bounty_Desc_001", "Raid_Desc_002"]})
    model = StringListModel()
    model.set_source(entries, groups, "*")
    model.set_rows(list(range(len(groups))), [])
    own, borrowed = model.row_of_entry(4), model.row_of_entry(6)
    assert model.data(model.index(borrowed, LIST_NAME)) == "Wanted [BP]"
    assert not model.is_dimmed(model.index(own, LIST_NAME))
    assert model.is_dimmed(model.index(borrowed, LIST_NAME))
    entries[4].custom_value = "Hunted"
    changed = []
    model.dataChanged.connect(lambda first, _last, _roles: changed.append(first.row()))
    model.notify_entry_changed(4)
    assert sorted(changed) == sorted((own, borrowed))
    assert model.data(model.index(borrowed, LIST_NAME)) == "Hunted"


def test_a_tooltip_names_every_key_of_the_row(model):
    row = model.row_of_entry(0)
    assert model.data(model.index(row, LIST_NAME), Qt.ItemDataRole.ToolTipRole) == (
        "vehicle_NameAEGS_Gladius\nvehicle_DescAEGS_Gladius")
    assert "remove" in model.data(model.index(row, LIST_STAR), Qt.ItemDataRole.ToolTipRole)


def test_a_cell_stands_for_the_string_it_shows(model):
    row = model.row_of_entry(0)
    assert model.entry_for_cell(model.index(row, LIST_DESCRIPTION)) == 1
    assert model.entry_for_cell(model.index(row, LIST_NAME)) == 0
    assert model.entry_for_cell(model.index(row, LIST_STATUS)) == 0
    no_description, only_one = model.row_of_entry(3), model.row_of_entry(6)
    assert model.entry_for_cell(model.index(no_description, LIST_DESCRIPTION)) == 3
    assert model.entry_for_cell(model.index(only_one, LIST_NAME)) == 6
    assert model.part_for_cell(model.index(only_one, LIST_NAME)) == PART_DESCRIPTION


def test_every_string_of_the_rows_that_show(model):
    assert sorted(model.shown_entries()) == list(range(8))
    number = model.groups.index(model.group_of_entry(0))
    model.set_rows([number], [])
    assert model.shown_entries() == [0, 1]
    assert model.row_of_entry(3) is None


def test_texts_that_changed_behind_its_back_show(model, entries):
    """The [BP Complete] and [Owned] tags are put in the texts after a load."""
    assert "Wanted [BP]" in _column(model, LIST_NAME)
    entries[4].original_value = "Wanted <EM4>[BP Complete]</EM4>"
    model.notify_texts_changed()
    assert "Wanted [BP Complete]" in _column(model, LIST_NAME)


# -- the order -------------------------------------------------------------------------


def test_with_no_search_ships_come_first_and_favorites_lead(model):
    assert _column(model, LIST_NAME) == [
        "Dart", "Drake Cutlass", "P4 Rifle", "Raid_Desc_002", "Wanted [BP]", "Fire"]


def test_a_search_puts_names_before_descriptions(model):
    _search(model, "rifle")
    names = _column(model, LIST_NAME)
    assert names.index("P4 Rifle") == 0 and names.index("Raid_Desc_002") == 1


def test_the_other_orders(model):
    model.sort_by(SORT_NAME)
    assert _column(model, LIST_NAME) == sorted(_column(model, LIST_NAME), key=str.lower)
    model.sort_by(SORT_KEY)
    assert _column(model, LIST_NAME)[-1] == "Drake Cutlass"     # vehicle_NameDRAK...
    model.sort_by(SORT_BEST)
    assert _column(model, LIST_NAME)[0] == "Dart"


@pytest.mark.parametrize("column, first, last", [
    (LIST_STAR, "Dart", "Wanted [BP]"),
    (LIST_NAME, "Dart", "Wanted [BP]"),
    (LIST_STATUS, "Dart", "Wanted [BP]"),
    (LIST_CATEGORY, "P4 Rifle", "Drake Cutlass"),
])
def test_a_heading_sorts_by_its_column(model, column, first, last):
    model.sort(column, Qt.SortOrder.AscendingOrder)
    assert (_column(model, LIST_NAME)[0], _column(model, LIST_NAME)[-1]) == (first, last)
    model.sort(column, Qt.SortOrder.DescendingOrder)
    assert (_column(model, LIST_NAME)[0], _column(model, LIST_NAME)[-1]) == (last, first)


@pytest.mark.parametrize("column, up, down", [
    (LIST_DESCRIPTION, ["Dart", "Raid_Desc_002", "Wanted [BP]"],
     ["Wanted [BP]", "Raid_Desc_002", "Dart"]),
    (LIST_ORDER, ["Dart"], ["Dart"]),
])
def test_what_has_nothing_in_a_column_comes_last_either_way(model, column, up, down):
    orders = Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder
    for order, expected in zip(orders, (up, down)):
        model.sort(column, order)
        assert _column(model, LIST_NAME)[:len(expected)] == expected
        assert not any(_column(model, column)[len(expected):])


def test_a_string_with_no_text_goes_by_its_key(qapp, english_ui):
    entries = [_entry("item_Name_helmet", "", "Gear"), _entry("vehicle_NameX", "", "Ships", "*")]
    model = StringListModel()
    groups = group_strings(entries, [_group_sort_key(e.key) for e in entries])
    model.set_source(entries, groups, "*")
    model.set_rows([0, 1], [])
    assert sorted(_column(model, LIST_NAME)) == ["item_Name_helmet", "vehicle_NameX"]
    assert all(model.is_dimmed(model.index(row, LIST_NAME)) for row in range(2))
    assert model.name_of_entry(0) == "item_Name_helmet"


def test_an_order_picked_stays_through_a_search(model):
    model.sort_by(SORT_NAME)
    _search(model, "a")
    assert _column(model, LIST_NAME) == sorted(_column(model, LIST_NAME), key=str.lower)


def test_a_new_name_is_in_its_place_the_next_time(model, entries):
    entries[2].custom_value = "*Zeus"
    model.notify_entry_changed(2)
    assert _column(model, LIST_NAME)[1] == "Zeus"       # where it stands, for now
    entries[0].custom_value = "Dart"
    model.notify_entry_changed(0)
    _search(model)
    assert _column(model, LIST_NAME)[:2] == ["Zeus", "Dart"]


# -- what was searched for -------------------------------------------------------------


def test_a_description_starts_near_what_was_found_in_it(model):
    row = model.row_of_entry(6)
    _search(model, "rifle")
    row = model.row_of_entry(6)
    shown = model.data(model.index(row, LIST_DESCRIPTION))
    assert shown.startswith("…") and "rifle" in shown and len(shown) < 60
    assert model.whole_text(model.index(row, LIST_DESCRIPTION)).startswith("Find them again")


@pytest.mark.parametrize("description, word", [
    ("这是一艘轻型战斗机" * 8 + "角斗士 适合巡逻", "角斗士"),     # its one space is behind the word
    ("这是一艘轻型战斗机" * 8 + "角斗士", "角斗士"),
    ("İki " * 60 + "uçak", "uçak"),         # two characters for the small form of each İ
], ids=["a space behind it", "no space", "Turkish"])
def test_what_was_found_shows_in_any_language(qapp, english_ui, description, word):
    """Chinese and Japanese have hardly a space to start from. A row showed what
    comes after the word, or the whole text behind a "…"."""
    entries = [_entry("item_NameX", "X", "Gear"), _entry("item_DescX", description, "Gear")]
    model = StringListModel()
    model.set_source(
        entries, group_strings(entries, [_group_sort_key(e.key) for e in entries]), "*")
    model.set_rows([0], search_words(word))
    shown = model.data(model.index(0, LIST_DESCRIPTION))
    assert shown.startswith("…") and 0 < shown.find(word) <= 35


def test_whether_it_takes_the_description_to_find_it(model):
    ship = model.group_of_entry(0)
    for words, expected in (((), False), (("dart",), False), (("fighter",), True),
                            (("dart", "fighter"), True), (("vehicle_name",), False)):
        _search(model, *words)
        assert model.found_in_description(ship) is expected, words


def _pieces(model, view, row, column, selected=False, width=400):
    option = QStyleOptionViewItem()
    option.initFrom(view)
    option.widget = view
    if selected:
        option.state |= QStyle.StateFlag.State_Selected
    else:
        option.state &= ~QStyle.StateFlag.State_Selected
    index = model.index(row, column)
    shown = option.fontMetrics.elidedText(
        model.data(index), Qt.TextElideMode.ElideRight, width)
    return [(text, color.name()) for text, color in
            StringListDelegate._colored(shown, option, index)]


def test_what_was_searched_for_and_the_games_own_highlights_stand_out(model):
    view = StringListView(model)
    _search(model, "wanted")
    row, palette = model.row_of_entry(4), view.palette()
    blue = highlight_color(is_light(palette))
    assert _pieces(model, view, row, LIST_NAME) == [
        ("Wanted", get_title_color().lower()),
        (" ", palette.color(QPalette.ColorRole.Text).name()), ("[BP]", blue)]
    # One color where the row is picked, which has the theme's behind it.
    assert _pieces(model, view, row, LIST_NAME, selected=True) == [
        ("Wanted [BP]", palette.color(QPalette.ColorRole.HighlightedText).name())]


def test_a_turkish_capital_is_found_and_colored(qapp, english_ui):
    entries = [_entry("hud_x", "Yeni İniş Takımı", "Other")]
    model = StringListModel()
    model.set_source(entries, group_strings(entries, [_group_sort_key("hud_x")]), "*")
    _search(model, *search_words("iniş takım"))
    accent = get_title_color().lower()
    pieces = _pieces(model, StringListView(model), 0, LIST_NAME)
    assert [text for text, color in pieces if color == accent] == ["İniş", "Takım"]


# -- the view --------------------------------------------------------------------------


def test_columns_that_say_nothing_are_left_out(model):
    view = StringListView(model)
    view.show_columns(ships=False, category=False)
    assert [c for c in range(6) if view.isColumnHidden(c)] == [LIST_STAR, LIST_ORDER, LIST_CATEGORY]
    view.show_columns(ships=True, category=True)
    assert not any(view.isColumnHidden(c) for c in range(6))


def test_the_narrow_columns_fit_their_longest_word(model):
    view = StringListView(model)
    view.fit_columns(["Ships", "Medical Consumables"])
    assert view.columnWidth(LIST_STATUS) >= widest_text(view, ["Unmodified"])
    assert view.columnWidth(LIST_CATEGORY) >= widest_text(view, ["Medical Consumables"])


def test_names_keep_the_width_the_user_gives_them(qapp, model):
    view = StringListView(model)
    view.resize(1000, 300)
    view.show()
    qapp.processEvents()
    by_itself = view.columnWidth(LIST_NAME)
    view.resize(1400, 300)
    qapp.processEvents()
    assert view.columnWidth(LIST_NAME) > by_itself
    view.horizontalHeader().resizeSection(LIST_NAME, 333)
    view.resize(900, 300)
    qapp.processEvents()
    view.show_columns(ships=False, category=False)
    assert view.columnWidth(LIST_NAME) == view.name_width() == 333
    view.set_name_width(0)                      # Reset Window Proportions
    assert view.name_width() == 0 and view.columnWidth(LIST_NAME) > 140
    view.set_name_width(250)                    # the next start
    assert view.columnWidth(LIST_NAME) == view.name_width() == 250
    view.hide()


def test_marks_are_only_the_names(model):
    row = model.row_of_entry(4)
    assert model.data(model.index(row, LIST_NAME), MARKS_ROLE) == [(7, 11)]
    assert model.data(model.index(row, LIST_DESCRIPTION), MARKS_ROLE) == []
