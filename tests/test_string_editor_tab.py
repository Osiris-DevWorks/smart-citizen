"""The String Editor tab on the app's real window (4.0.1): the filters, the list
and the full table over the same strings, and the one editor beside them, in the
tab or popped out. The pieces on their own are in test_string_filter_bar.py,
test_string_list.py and test_string_editor_panel.py."""
import logging
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QModelIndex, QPoint, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu, QStyle, QStyleOptionComboBox

from src.gui import main_window
from src.gui.string_list import (
    LIST_CATEGORY, LIST_DESCRIPTION, LIST_NAME, LIST_ORDER, LIST_STAR, LIST_STATUS, SORT_BEST,
    SORT_NAME,
)
from src.gui.string_table_model import (
    COL_CATEGORY, COL_CURRENT, COL_CUSTOM, COL_KEY, COL_ORDER, COL_STAR, COL_STATUS, widest_text,
)
from src.parser.ini_parser import load_source_files, parse_ini_file
from src.utils import user_ini_manager
from src.utils.settings import AppSettings
from src.utils.user_ini_manager import list_user_ini_backups
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]

LIST, TABLE = AppSettings.STRING_VIEWS
GLADIUS, GLADIUS_TEXT = "vehicle_NameAEGS_Gladius", "vehicle_DescAEGS_Gladius"
CUTLASS, SHIELD = "vehicle_NameDRAK_Cutlass", "item_NameSHLD_GODI_S01_Sukoran"
BASE = {
    "vehicle_NameAEGS_Gladius": "Aegis Gladius",
    "vehicle_DescAEGS_Gladius": "Manufacturer: Aegis\\nA light fighter.",
    "vehicle_NameDRAK_Cutlass": "Drake Cutlass",
    "vehicle_DescDRAK_Cutlass": "Slower than a Gladius.",
    "vehicle_NameMISC_Prospector": "MISC Prospector",
    "item_NameSHLD_GODI_S01_Sukoran": "Sukoran",
    "item_NameSHLD_GODI_S01_Sukoran_short": "Suk",
    "item_DescSHLD_GODI_S01_Sukoran": "Item Type: Shield Generator",
    "Bounty_Title_001": "Wanted",
    "Bounty_Desc_001": "Find them.\\n\\n<EM3>POTENTIAL BLUEPRINTS</EM3>\\n- Sukoran",
    "hud_fire": "Fire",
}
USER = {"vehicle_NameDRAK_Cutlass": "*02-Cutlass", "vehicle_NameMISC_Prospector": "*01-Prospector"}


class _Box:
    """QMessageBox stand-in: every question answered Yes, what is said kept."""

    class StandardButton:
        Yes, No = 1, 2

    said: list = []

    @staticmethod
    def question(_parent, _title, *text, **_kwargs):
        _Box.said.append(text[0])
        return _Box.StandardButton.Yes

    warning = information = critical = question


def _write(values, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, english_ui):
    """A real window with the strings above loaded, on this tab."""
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(main_window, "QMessageBox", _Box)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    _Box.said.clear()
    _write(BASE, AppSettings.get_base_ini_path())
    _write(USER, AppSettings.get_user_ini_path())
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(AppSettings.get_base_ini_path()))
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(AppSettings.get_user_ini_path()))
    win.tabs.setCurrentIndex(win._strings_tab_index)
    win.show()
    win.perform_merge_and_reload()
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _idx(window, key):
    return next(i for i, e in enumerate(window.entries) if e.key == key)


def _entry(window, key):
    return window.entries[_idx(window, key)]


def _names(window):
    model = window._list_model
    return [model.data(model.index(r, LIST_NAME)) for r in range(model.rowCount())]


def _keys(window):
    return [window.entries[i].key for i in window._shown_entry_indices()]


def _search(window, text):
    window.string_filters.search_box.setText(text)
    window.string_filters.search_box.returnPressed.emit()


def _pick(window, key, column=LIST_NAME):
    row = window._list_model.row_of_entry(_idx(window, key))
    window.string_list.setCurrentIndex(window._list_model.index(row, column))


def _editing(window):
    return None if window._editing is None else window.entries[window._editing].key


def _type(window, text):
    """Replace what is in the editor's box, as a user does."""
    window.string_editor.text.selectAll()
    QTest.keyClicks(window.string_editor.text, text)


# -- the strings that show -------------------------------------------------------------


def test_the_list_opens_with_a_row_for_each_thing(window):
    assert _names(window) == [
        "Prospector", "Cutlass", "Aegis Gladius", "Sukoran", "Wanted", "Fire"]
    assert window.table_status_label.text() == "Showing 11 of 11 strings"
    assert window.string_filters.category_buttons["Ships"].text() == "Ships  3"
    assert _editing(window) is None


def test_a_search_finds_names_descriptions_and_keys(window):
    _search(window, "gladius")
    assert _names(window) == ["Aegis Gladius", "Cutlass"]
    assert window.table_status_label.text() == "Showing 4 of 11 strings"
    _search(window, "FIGHTER light")
    assert _names(window) == ["Aegis Gladius"]
    window.string_filters.search_in["key"].click()
    _search(window, "shld")
    assert _names(window) == []


def test_the_columns_that_say_nothing_go(window):
    hidden = window.string_list.isColumnHidden
    assert not hidden(LIST_STAR) and not hidden(LIST_CATEGORY)
    window.string_filters.category_buttons["Ships"].click()
    assert not hidden(LIST_STAR) and hidden(LIST_CATEGORY)
    window.string_filters.category_buttons["Missions"].click()
    assert hidden(LIST_STAR) and hidden(LIST_CATEGORY)
    window.clear_filters()
    _search(window, "fire")                     # no ship among what is found
    assert hidden(LIST_STAR) and not hidden(LIST_CATEGORY)


def test_clear_filters_clears_the_tables_boxes_too(window):
    window._on_string_view_picked(TABLE)
    window.filter_header._filters[COL_KEY].setText("hud")
    window.apply_filters()
    assert _keys(window) == ["hud_fire"]
    window.string_filters.clear_filters_btn.click()
    assert len(_keys(window)) == 11


@pytest.mark.parametrize("typed", ["iniş", "İNİŞ"])
def test_a_box_under_a_heading_knows_the_turkish_capital_i(window, typed):
    _write({**BASE, "hud_x": "İniş Takımı"}, AppSettings.get_base_ini_path())
    window.perform_merge_and_reload()
    window._on_string_view_picked(TABLE)
    window.filter_header._filters[COL_CURRENT].setText(typed)
    window.apply_filters()
    assert _keys(window) == ["hud_x"]


def test_the_list_sorts_by_its_box_or_by_a_heading(window):
    sort, header = window.string_sort, window.string_list.horizontalHeader()
    sort.setCurrentIndex(sort.findData(SORT_NAME))
    sort.activated.emit(sort.currentIndex())
    assert _names(window) == sorted(_names(window), key=str.lower)
    header.setSortIndicator(LIST_STATUS, Qt.SortOrder.AscendingOrder)       # what a click does
    assert _names(window)[:2] == ["Cutlass", "Prospector"]                  # the modified ones
    assert sort.currentIndex() == -1 and sort.placeholderText() == "Status"
    sort.setCurrentIndex(sort.findData(SORT_BEST))
    sort.activated.emit(sort.currentIndex())
    assert _names(window)[0] == "Prospector" and header.sortIndicatorSection() == -1


# -- what is picked, and what that puts in the editor ----------------------------------


def test_a_row_puts_its_name_in_the_editor(window):
    _pick(window, GLADIUS)
    editor = window.string_editor
    assert _editing(window) == GLADIUS
    assert editor.text.toPlainText() == editor.title.text() == "Aegis Gladius"
    _pick(window, SHIELD)
    assert [p for p, b in editor.part_buttons.items() if not b.isHidden()] == [
        "name", "short", "description"]


def test_the_part_last_picked_is_the_one_that_opens(window):
    _pick(window, GLADIUS)
    window.string_editor.part_buttons["description"].click()
    assert _editing(window) == GLADIUS_TEXT
    _pick(window, "Bounty_Title_001")
    assert _editing(window) == "Bounty_Desc_001"
    _pick(window, "hud_fire")                   # it has no description
    assert _editing(window) == "hud_fire"
    _pick(window, GLADIUS)
    assert _editing(window) == GLADIUS_TEXT


def test_a_search_that_only_the_description_holds_opens_that(window):
    _search(window, "fighter")
    _pick(window, GLADIUS)
    assert _editing(window) == GLADIUS_TEXT
    _search(window, "aegis gladius")
    window.string_list.setCurrentIndex(QModelIndex())
    _pick(window, GLADIUS)
    assert _editing(window) == GLADIUS


def test_both_views_have_the_same_string_picked(window):
    _pick(window, GLADIUS)
    window.string_filters.view_buttons[TABLE].click()
    assert AppSettings.get_string_view() == TABLE
    assert _editing(window) == GLADIUS
    assert window.table.currentIndex().row() == window._model.source_row_for_entry_index(
        _idx(window, GLADIUS))
    # The table has the description on a row of its own.
    window.string_editor.part_buttons["description"].click()
    assert window.table.currentIndex().row() == window._model.source_row_for_entry_index(
        _idx(window, GLADIUS_TEXT))
    row = window._model.source_row_for_entry_index(_idx(window, "hud_fire"))
    window.table.setCurrentIndex(window._model.index(row, COL_KEY))
    assert _editing(window) == "hud_fire"
    window.string_filters.view_buttons[LIST].click()
    assert window.string_list.currentIndex().row() == window._list_model.row_of_entry(
        _idx(window, "hud_fire"))


def test_a_sort_of_the_table_keeps_the_string_picked(window):
    """The highlight stayed on its place in the table, which is another string
    after a sort."""
    window._on_string_view_picked(TABLE)
    row = window._model.source_row_for_entry_index(_idx(window, GLADIUS))
    window.table.setCurrentIndex(window._model.index(row, COL_KEY))

    def picked():
        return window.entries[window._entry_index_for_row(window.table.currentIndex().row())].key

    for order in (Qt.SortOrder.DescendingOrder, Qt.SortOrder.AscendingOrder):
        window.table.sortByColumn(COL_KEY, order)
        assert picked() == _editing(window) == GLADIUS
    window.string_filters.grouped_sort_btn.click()
    assert picked() == _editing(window) == GLADIUS
    window._recompute_owned()                   # it resets the table
    assert picked() == _editing(window) == GLADIUS


def test_the_rows_start_at_the_top_but_for_the_one_picked_before(window, qapp):
    _write({**BASE, **{f"hud_{n:03}": f"Text {n:03}" for n in range(200)}},
           AppSettings.get_base_ini_path())
    window.perform_merge_and_reload()
    qapp.processEvents()
    bar = window.string_list.verticalScrollBar()
    _pick(window, "hud_190")
    assert bar.value() > 0
    _search(window, "text")                     # a search starts at its best match
    assert _editing(window) == "hud_190" and bar.value() == 0
    window.perform_merge_and_reload()           # a reload goes back to where they were
    assert _editing(window) == "hud_190" and bar.value() > 0


def test_a_filter_that_drops_the_row_empties_the_editor(window):
    _pick(window, GLADIUS)
    _search(window, "aegis")
    assert _editing(window) == GLADIUS
    _search(window, "sukoran")
    assert _editing(window) is None
    assert window.string_editor.title.text() == "(no row selected)"
    assert not window.string_list.currentIndex().isValid()


def test_a_reload_keeps_the_string_the_category_and_the_search(window):
    window.string_filters.category_buttons["Ships"].click()
    _search(window, "gladius")
    _pick(window, GLADIUS)
    _write({**BASE, GLADIUS: "Aegis Gladius Mk II"}, AppSettings.get_base_ini_path())
    window.perform_merge_and_reload()
    assert _names(window) == ["Aegis Gladius Mk II", "Cutlass"]
    assert _editing(window) == GLADIUS
    assert window.string_editor.text.toPlainText() == "Aegis Gladius Mk II"
    assert window.string_list.currentIndex().row() == 0
    _write({k: v for k, v in BASE.items() if k != GLADIUS}, AppSettings.get_base_ini_path())
    window.perform_merge_and_reload()
    assert _editing(window) is None


def test_clear_cache_leaves_an_empty_tab(window):
    _pick(window, GLADIUS)
    window.entries = []
    window._model.set_data_source([], {}, "*")
    window._show_loaded_strings()
    assert _names(window) == [] and _editing(window) is None
    assert window.table_status_label.text() == "No data loaded"
    assert window.string_filters.category_buttons["Ships"].text() == "Ships"


# -- editing ---------------------------------------------------------------------------


def test_typing_changes_the_string_everywhere_at_once(window):
    window._set_apply_btn_dirty(False)
    _pick(window, SHIELD)
    _type(window, "My shield")
    entry = _entry(window, SHIELD)
    assert (entry.custom_value, entry.status) == ("My shield", "Modified")
    assert "My shield" in _names(window)
    assert window.string_editor.title.text() == "My shield"
    assert window.string_editor.status.text() == "Modified"
    assert "My shield" in window.string_editor.preview.toPlainText()
    assert window._apply_dirty
    window.string_editor.undo_btn.click()


def test_the_stock_text_typed_back_is_no_text_of_the_users_own(window):
    _pick(window, SHIELD)
    _type(window, "Sukora")
    assert _entry(window, SHIELD).custom_value == "Sukora"
    QTest.keyClicks(window.string_editor.text, "n")
    entry = _entry(window, SHIELD)
    assert (entry.custom_value, entry.status) == ("", "Unmodified")


def test_a_ship_keeps_its_star_and_its_number(window):
    _pick(window, CUTLASS)
    assert window.string_editor.text.toPlainText() == "Cutlass"
    _type(window, "Old Faithful")
    assert _entry(window, CUTLASS).custom_value == "*02-Old Faithful"
    window.string_editor.order_box.setValue(7)
    assert _entry(window, CUTLASS).custom_value == "*07-Old Faithful"
    window.string_editor.favorite_btn.click()
    assert _entry(window, CUTLASS).custom_value == "07-Old Faithful"
    assert window.string_editor.favorite_btn.text() == "★ Add to Favorites"
    window.string_editor.order_box.set_order("")
    assert _entry(window, CUTLASS).custom_value == "Old Faithful"


@pytest.mark.parametrize("typed, star, number", [
    ("*Dart", True, ""), ("05-Dart", False, "05"), ("*05-Dart", True, "05"),
    ("00-Dart", False, "00")])
def test_a_star_or_a_number_typed_with_the_name_is_the_ships(window, typed, star, number):
    """The way a name is written in the full table and in the game."""
    _pick(window, GLADIUS)
    _type(window, typed)
    assert _entry(window, GLADIUS).custom_value == typed
    editor = window.string_editor
    assert editor.order_box.order() == number
    assert editor.favorite_btn.text() == (
        "★ Remove from Favorites" if star else "★ Add to Favorites")
    assert editor.title.text() == "Dart"


def test_the_ship_list_shows_where_a_ship_lands(window):
    def ships():
        return [line.strip() for line in window.string_editor.preview.toPlainText().split("\n")
                if line.strip()]

    _pick(window, GLADIUS)
    assert ships() == ["*01-Prospector", "*02-Cutlass", "Aegis Gladius"]
    window.string_editor.favorite_btn.click()
    window.string_editor.order_box.setValue(1)
    assert ships() == ["*01-Aegis Gladius", "*01-Prospector", "*02-Cutlass"]


def test_a_contract_reads_as_one_whichever_part_is_edited(window):
    _pick(window, "Bounty_Title_001")
    name = window.string_editor.preview.toPlainText()
    assert name.split()[:3] == ["Wanted", "Find", "them."]
    window.string_editor.part_buttons["description"].click()
    assert window.string_editor.preview.toPlainText() == name
    _pick(window, SHIELD)
    window.string_editor.part_buttons["short"].click()
    assert window.string_editor.preview.toPlainText().strip() == "Suk"


def test_reset_to_original_can_be_undone(window):
    _pick(window, CUTLASS)
    window.string_editor.reset_btn.click()
    entry = _entry(window, CUTLASS)
    assert (entry.custom_value, entry.status) == ("", "Unmodified")
    assert window.string_editor.text.toPlainText() == "Drake Cutlass"
    assert not window.string_editor.reset_btn.isEnabled()
    window.string_editor.undo_btn.click()
    assert entry.custom_value == "Cutlass"


def test_an_edit_in_the_table_shows_in_the_editor_and_the_list(window):
    window._on_string_view_picked(TABLE)
    row = window._model.source_row_for_entry_index(_idx(window, SHIELD))
    window.table.setCurrentIndex(window._model.index(row, COL_CUSTOM))
    assert window._model.setData(window._model.index(row, COL_CUSTOM), "From a cell",
                                 Qt.ItemDataRole.EditRole)
    assert window.string_editor.text.toPlainText() == "From a cell"
    window._on_string_view_picked(LIST)
    assert "From a cell" in _names(window)


def test_a_change_to_a_string_no_row_shows_still_counts(window):
    """Smart Sync can change any string, whatever the filters show."""
    window._set_apply_btn_dirty(False)
    window._on_string_view_picked(TABLE)
    _search(window, "fire")
    window.reset_to_original(_idx(window, CUTLASS))
    assert window._apply_dirty and window._edits_timer.isActive()


def _open_cell(window, qapp, key, column):
    """Open a cell of the full table, as a double-click does, and return the box
    in it, which has the focus and its text marked."""
    window._on_string_view_picked(TABLE)
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    row = window._model.source_row_for_entry_index(_idx(window, key))
    window.table.edit(window._model.index(row, column))
    qapp.processEvents()
    box = QApplication.focusWidget()
    assert window.table.viewport().isAncestorOf(box)
    box.selectAll()
    return box


@pytest.mark.parametrize("key, column, typed, saved", [
    (SHIELD, COL_CUSTOM, "My shield", "My shield"), (GLADIUS, COL_ORDER, "5", "05-Aegis Gladius"),
])
def test_a_cell_still_open_at_closing_counts(window, qapp, monkeypatch, key, column, typed, saved):
    """It only did after Enter or a click elsewhere."""
    QTest.keyClicks(_open_cell(window, qapp, key, column), typed)
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    monkeypatch.setattr(window, "_mark_apply_dirty", lambda *_args: None)   # so nothing is asked
    window.close()
    assert _saved()[key] == saved


def test_closing_asks_about_what_is_in_an_open_cell_too(window, qapp, monkeypatch):
    box = MagicMock()
    box.return_value.clickedButton.return_value = box.return_value.addButton.return_value   # Cancel
    monkeypatch.setattr(main_window, "QMessageBox", box)
    QTest.keyClicks(_open_cell(window, qapp, SHIELD, COL_CUSTOM), "My shield")
    window._initial_load_done, window._session_has_unapplied_edit = True, False
    window.close()
    box.return_value.exec.assert_called_once_with()
    assert window.isVisible() and _entry(window, SHIELD).custom_value == "My shield"


def test_a_blueprint_found_meanwhile_keeps_what_is_in_an_open_cell(window, qapp):
    """Its tag is put on the names, which starts the table afresh."""
    QTest.keyClicks(_open_cell(window, qapp, SHIELD, COL_CUSTOM), "My shield")
    window._recompute_owned()
    assert _entry(window, SHIELD).custom_value == "My shield"
    # With none open the focus stays where the user is typing.
    window.string_filters.search_box.setFocus()
    window._recompute_owned()
    assert window.string_filters.search_box.hasFocus()


def test_the_number_cell_knows_a_00_from_none(window, qapp):
    """It showed a 0 for it, and took it away with Enter and nothing typed."""
    window._set_custom_value(_idx(window, GLADIUS), "00-Dart")

    def leave(key):
        box = _open_cell(window, qapp, GLADIUS, COL_ORDER)
        shown = box.text()
        if key is not None:
            QTest.keyClick(box, key)
        QTest.keyClick(box, Qt.Key.Key_Return)
        qapp.processEvents()
        return shown, _entry(window, GLADIUS).custom_value

    assert leave(None) == ("00", "00-Dart")
    assert leave(Qt.Key.Key_Up) == ("00", "01-Dart")
    assert leave(Qt.Key.Key_Delete) == ("1", "Dart")
    assert leave(None) == (" ", "Dart")


def test_the_number_cell_opens_wide_enough_for_its_number(window, qapp):
    """The column is as wide as its numbers, and the arrows hid half of one."""
    box = _open_cell(window, qapp, CUTLASS, COL_ORDER)
    assert box.width() >= box.minimumSizeHint().width()
    assert box.lineEdit().width() >= box.fontMetrics().horizontalAdvance("99")


def test_the_tags_woven_in_after_a_load_show(window):
    _pick(window, "Bounty_Title_001")
    window.string_editor.part_buttons["description"].click()
    row = window._list_model.row_of_entry(_idx(window, "Bounty_Desc_001"))
    description = window._list_model.index(row, LIST_DESCRIPTION)
    assert "[Owned]" not in window._list_model.data(description)
    AppSettings.set_owned_items({"Sukoran"})
    window._recompute_owned()
    assert "Sukoran [Owned]" in window._list_model.data(description)
    assert "[Owned]" in window.string_editor.text.toPlainText()


# -- the mouse, the keyboard and the menu ----------------------------------------------


def _click(view, index, double=False):
    act = QTest.mouseDClick if double else QTest.mouseClick
    act(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        view.visualRect(index).center())


def test_a_click_on_a_star_makes_a_favorite(window, qapp):
    qapp.processEvents()
    row = window._list_model.row_of_entry(_idx(window, GLADIUS))
    _click(window.string_list, window._list_model.index(row, LIST_STAR))
    assert _entry(window, GLADIUS).custom_value == "*Aegis Gladius"
    _click(window.string_list, window._list_model.index(row, LIST_NAME))
    assert _entry(window, GLADIUS).custom_value == "*Aegis Gladius"
    window._on_string_view_picked(TABLE)
    row = window._model.source_row_for_entry_index(_idx(window, GLADIUS))
    window.table.clicked.emit(window._model.index(row, COL_STAR))
    assert _entry(window, GLADIUS).custom_value == ""


def test_a_press_on_a_name_or_a_description_is_on_that(window, qapp):
    qapp.processEvents()
    model, row = window._list_model, window._list_model.row_of_entry(_idx(window, GLADIUS))
    for column, key in ((LIST_DESCRIPTION, GLADIUS_TEXT), (LIST_NAME, GLADIUS),
                        (LIST_DESCRIPTION, GLADIUS_TEXT), (LIST_STATUS, GLADIUS_TEXT)):
        _click(window.string_list, model.index(row, column))
        assert _editing(window) == key
    # And the next row opens on the same, with the keyboard too.
    QTest.keyClick(window.string_list, Qt.Key.Key_Up)
    assert _editing(window) == "vehicle_DescDRAK_Cutlass"
    nothing_there = model.row_of_entry(_idx(window, "hud_fire"))
    _click(window.string_list, model.index(nothing_there, LIST_DESCRIPTION))
    assert _editing(window) == "hud_fire"


def test_a_double_click_or_enter_goes_on_to_the_editor(window, qapp, monkeypatch):
    qapp.processEvents()
    focused = []
    monkeypatch.setattr(window.string_editor.text, "setFocus", lambda *_a: focused.append(
        _editing(window)))
    row = window._list_model.row_of_entry(_idx(window, GLADIUS))
    for column, key in ((LIST_NAME, GLADIUS), (LIST_DESCRIPTION, GLADIUS_TEXT)):
        _click(window.string_list, window._list_model.index(row, column))
        _click(window.string_list, window._list_model.index(row, column), double=True)
        assert focused.pop() == key
    QTest.keyClick(window.string_list, Qt.Key.Key_Return)
    assert focused.pop() == GLADIUS_TEXT        # what is showing
    _click(window.string_list, window._list_model.index(row, LIST_STAR), double=True)
    assert focused == []


def test_a_click_on_a_ships_number_goes_on_to_its_box(window, qapp, monkeypatch):
    """Its tip says "click to pick a number". A double-click or Enter there is on
    the number too, not on the name beside it."""
    qapp.processEvents()
    editor, focused = window.string_editor, []
    for name in ("order_box", "text"):
        monkeypatch.setattr(getattr(editor, name), "setFocus",
                            lambda *_a, box=name: focused.append((box, _editing(window))))
    view, model = window.string_list, window._list_model
    ship, item = (model.row_of_entry(_idx(window, key)) for key in (GLADIUS, SHIELD))
    _click(view, model.index(ship, LIST_DESCRIPTION))
    _click(view, model.index(ship, LIST_ORDER))
    assert focused == [("order_box", GLADIUS)]          # the box goes with the name
    _click(view, model.index(ship, LIST_ORDER), double=True)
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert set(focused) == {("order_box", GLADIUS)}
    focused.clear()
    _click(view, model.index(item, LIST_ORDER))
    assert focused == []                                # no number there
    _click(view, model.index(item, LIST_ORDER), double=True)
    assert focused == [("text", SHIELD)]


def _menu(window, monkeypatch, view, index):
    """The right-click menu on a cell, as {text: action}, and where it opens."""
    opened = {}

    def keep(menu, position):
        opened["actions"] = {a.text(): a for a in menu.actions() if a.text()}
        opened["position"], opened["menu"] = position, menu

    monkeypatch.setattr(QMenu, "exec", keep)
    window.show_context_menu(view, view.visualRect(index).center())
    return opened


@pytest.mark.parametrize("view", [LIST, TABLE])
def test_a_load_closes_the_menu_on_a_row(window, qapp, view):
    """The row may be another string's by then, or gone, and Edit opened the
    crash box."""
    window._on_string_view_picked(view)
    qapp.processEvents()
    rows, still_open = window._string_rows_view(), []

    def load():
        _write({GLADIUS: "Aegis Gladius"}, AppSettings.get_base_ini_path())
        window.perform_merge_and_reload()
        menu = QApplication.activePopupWidget()
        still_open.append(menu is not None)
        if menu is not None:
            menu.close()                # or the test would wait for it

    QTimer.singleShot(0, load)
    last = rows.model().index(rows.model().rowCount() - 1, LIST_NAME)
    window.show_context_menu(rows, rows.visualRect(last).center())
    assert still_open == [False]


def test_the_menu_is_about_the_string_under_the_pointer(window, qapp, monkeypatch):
    qapp.processEvents()
    copied = []
    monkeypatch.setattr("pyperclip.copy", copied.append)
    model, view = window._list_model, window.string_list
    row = model.row_of_entry(_idx(window, GLADIUS))
    opened = _menu(window, monkeypatch, view, model.index(row, LIST_DESCRIPTION))
    assert list(opened["actions"]) == [
        "Copy Cell", "Copy Key", "Edit", "Reset to Original", "Copy All Filtered",
        "★ Add to Favorites"]
    # By the pointer, not a heading's height above it.
    assert opened["position"] == view.viewport().mapToGlobal(
        view.visualRect(model.index(row, LIST_DESCRIPTION)).center())
    opened["actions"]["Copy Cell"].trigger()
    opened["actions"]["Copy Key"].trigger()
    assert copied == ["Manufacturer: Aegis A light fighter.", GLADIUS_TEXT]
    opened["actions"]["Edit"].trigger()
    assert _editing(window) == GLADIUS_TEXT
    opened["actions"]["★ Add to Favorites"].trigger()
    assert _entry(window, GLADIUS).custom_value == "*Aegis Gladius"
    opened = _menu(window, monkeypatch, view, model.index(row, LIST_NAME))
    opened["actions"]["Reset to Original"].trigger()
    assert _entry(window, GLADIUS).custom_value == ""


def test_the_tables_menu_works_on_its_rows(window, qapp, monkeypatch):
    window._on_string_view_picked(TABLE)
    qapp.processEvents()
    edited = []
    monkeypatch.setattr(window.table, "edit", lambda index: edited.append(index.column()))
    row = window._model.source_row_for_entry_index(_idx(window, CUTLASS))
    opened = _menu(window, monkeypatch, window.table, window._model.index(row, COL_KEY))
    assert "★ Remove from Favorites" in opened["actions"]
    opened["actions"]["Edit"].trigger()
    assert edited == [COL_CUSTOM]


# -- Copy Filtered and Export CSV ------------------------------------------------------


def test_copy_filtered_has_every_string_and_its_stock_text(window, monkeypatch):
    """The Original Value column used to hold the Current Value again."""
    copied = []
    monkeypatch.setattr("pyperclip.copy", copied.append)
    _entry(window, GLADIUS).original_value = "Gladius [S1]"
    _search(window, "gladius")
    window.copy_filtered_btn.click()
    rows = [line.split("\t") for line in copied[0].split("\n")]
    assert rows[0] == ["Key", "Original Value", "Current Value", "Custom Value", "Status"]
    assert [row[0] for row in rows[1:]] == [
        GLADIUS, GLADIUS_TEXT, CUTLASS, "vehicle_DescDRAK_Cutlass"]
    assert rows[1][1:3] == ["Aegis Gladius", "Gladius [S1]"]


def test_export_csv_has_the_strings_that_show(window, monkeypatch, tmp_path):
    from src.utils import strings_csv
    monkeypatch.setattr(main_window.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *_a, **_k: (str(tmp_path / "out.csv"), "")))
    written = []
    monkeypatch.setattr(strings_csv, "write_strings_csv",
                        lambda _path, rows: written.extend(rows) or len(rows))
    _search(window, "shield generator")
    window._export_csv()
    assert [row.key for row in written] == [
        SHIELD, SHIELD + "_short", "item_DescSHLD_GODI_S01_Sukoran"]


# -- popped out ------------------------------------------------------------------------


def test_the_editor_pops_out_and_comes_back(window, qapp):
    _pick(window, GLADIUS)
    window.string_editor.pop_out_btn.click()
    qapp.processEvents()
    dock = window.editor_dock
    assert dock.isFloating() and dock.isVisible()
    assert dock.widget().isAncestorOf(window.string_editor)
    assert window._editor_place.isHidden() and window.string_editor.pop_out_btn.isHidden()
    # With nothing beside it, the list keeps clear of the tab's edge.
    assert window._list_box.contentsMargins().right() > 0
    _type(window, "Edited out there")
    assert _entry(window, GLADIUS).custom_value == "Edited out there"
    _pick(window, SHIELD)
    assert window.string_editor.text.toPlainText() == "Sukoran"
    dock.close()
    QTest.qWait(20)
    assert window._editor_place.isAncestorOf(window.string_editor)
    assert window._editor_place.isVisible() and window.string_editor.isVisible()
    assert window.string_editor.pop_out_btn.isVisible()
    assert window._list_box.contentsMargins().right() == 0


def test_simple_mode_takes_the_popped_out_editor_with_it(window, qapp):
    window.pop_out_editor()
    window._apply_ui_mode(AppSettings.UI_MODE_SIMPLE)
    QTest.qWait(20)
    assert window.editor_dock.isHidden()
    assert window._editor_place.isAncestorOf(window.string_editor)


def test_popped_out_is_remembered(window, qapp, tmp_path, monkeypatch):
    window.pop_out_editor()
    AppSettings.set_window_state(window.saveState())
    again = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        assert not again.editor_dock.isHidden()
        assert again.editor_dock.widget().isAncestorOf(again.string_editor)
        assert again._editor_place.isHidden()
    finally:
        retire_main_window(again)


def test_what_was_dragged_is_kept_for_the_next_start(window, tmp_path, monkeypatch):
    """Through a real close, the way the window geometry is."""
    window._user_string_split = [700, 400]
    window.string_list.horizontalHeader().resizeSection(LIST_NAME, 321)
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    window.close()
    assert AppSettings.get_string_editor_split() == [700, 400]
    assert AppSettings.get_string_name_width() == 321
    again = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        assert again.string_list.columnWidth(LIST_NAME) == 321
        monkeypatch.setattr(again, "_size_window_for_mode", lambda _mode: None)
        again._reset_window_proportions()
        assert again.string_list.name_width() == AppSettings.get_string_name_width() == 0
        assert again._user_string_split == AppSettings.get_string_editor_split() == []
    finally:
        retire_main_window(again)


def test_the_editors_width_is_kept_once_dragged(window, qapp, tmp_path, monkeypatch):
    window.showNormal()
    window.resize(1600, 800)
    qapp.processEvents()
    split = window._string_split
    left, right = split.sizes()
    assert left > right                         # the strings have the more of it
    assert window._user_string_split == []
    split.moveSplitter(left - 40, 1)
    assert window._user_string_split == split.sizes() != [left, right]
    monkeypatch.setattr(AppSettings, "get_string_editor_split", staticmethod(lambda: [500, 500]))
    again = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        assert again._user_string_split == [500, 500]
    finally:
        retire_main_window(again)


# -- user.ini follows the edits --------------------------------------------------------


def _saved(window=None):
    return parse_ini_file(AppSettings.get_user_ini_path(), strip_values=False)


def _wait_is_over(window):
    assert window._edits_timer.isActive()
    window._edits_timer.stop()
    window._edits_timer.timeout.emit()


def test_edits_are_saved_once_the_typing_stops(window):
    """Only Apply and a normal close wrote them, so a crash lost them all."""
    _pick(window, SHIELD)
    _type(window, "My shield")
    assert SHIELD not in _saved()
    _wait_is_over(window)
    assert _saved() == {**USER, SHIELD: "My shield"}
    assert window._snapshot_pending_user_edits() == {}


def test_the_counts_follow_the_edits_and_the_rows_stay(window, monkeypatch):
    modified = window.string_filters.status_checks["Modified"]
    unmodified = window.string_filters.status_checks["Unmodified"]
    modified.click()                            # the modified ones are left out
    _pick(window, SHIELD)
    _type(window, "My shield")
    assert modified.text() == "Modified  2"
    _wait_is_over(window)
    assert (modified.text(), unmodified.text()) == ("Modified  3", "Unmodified  3")
    assert "My shield" in _names(window) and _editing(window) == SHIELD
    # Worked out once for a string, not at every pause in typing it.
    counted = []
    monkeypatch.setattr(window.string_filters, "set_counts", counted.append)
    _type(window, "My own shield")
    _wait_is_over(window)
    assert counted == []
    window.string_editor.reset_btn.click()
    _wait_is_over(window)
    assert [c.statuses["Modified"] for c in counted] == [2]
    unmodified.click()
    assert "Sukoran" not in _names(window)      # now they go


def test_a_stretch_of_edits_keeps_one_backup_of_what_was_there_before(window):
    for name in ("One", "Two", "Three"):
        _pick(window, SHIELD)
        _type(window, name)
        _wait_is_over(window)
    backups = list_user_ini_backups(AppSettings.get_user_ini_path())
    assert [parse_ini_file(b) for b in backups] == [USER]
    window.perform_merge_and_reload()           # the next stretch
    _type(window, "Four")
    _wait_is_over(window)
    assert len(list_user_ini_backups(AppSettings.get_user_ini_path())) == 2


def test_nothing_is_saved_while_a_box_is_open_or_a_load_runs(window, monkeypatch):
    _pick(window, SHIELD)
    _type(window, "My shield")
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: window))
    _wait_is_over(window)
    assert SHIELD not in _saved() and window._edits_timer.isActive()     # later, then
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: None))
    monkeypatch.setattr(window, "_loader_worker", object())
    _wait_is_over(window)
    assert SHIELD not in _saved() and window._edits_timer.isActive()
    monkeypatch.setattr(window, "_loader_worker", None)
    _wait_is_over(window)
    assert _saved()[SHIELD] == "My shield"


def test_nothing_is_saved_to_another_channels_user_ini(window, tmp_path):
    """Between a channel switch and its load the table still has the old
    channel's strings."""
    _pick(window, SHIELD)
    _type(window, "My shield")
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(tmp_path / "PTU" / "user.ini"))
    _wait_is_over(window)
    assert SHIELD not in _saved() and not window._edits_timer.isActive()


def test_a_number_typed_just_before_closing_is_saved(window, monkeypatch):
    _pick(window, GLADIUS)
    box = window.string_editor.order_box
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, "5")
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    window.close()
    assert _saved()[GLADIUS] == "05-Aegis Gladius"


def _reset_them_all(window):
    for key in USER:
        window.reset_to_original(_idx(window, key))


def test_a_reset_of_the_last_edit_is_saved_too(window):
    """It was back at the next start: a table with no edits was taken for one
    that could not read user.ini."""
    was = _saved()
    _reset_them_all(window)
    _wait_is_over(window)
    assert _saved() == {}
    # What they were is in a snapshot.
    (snapshot,) = list_user_ini_backups(AppSettings.get_user_ini_path())
    assert parse_ini_file(snapshot, strip_values=False) == was
    window.perform_merge_and_reload()
    assert [e.key for e in window.entries if e.custom_value] == []


def test_closing_at_once_saves_it_as_well(window, monkeypatch):
    _reset_them_all(window)
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    window.close()
    assert _saved() == {}


@pytest.mark.parametrize("how", ["pause", "close"])
def test_edits_that_were_never_read_are_not_wiped(window, monkeypatch, how):
    """The table holds none of user.ini's edits and has no record of reading
    any: 1.3.0 wrote that over the file."""
    before = AppSettings.get_user_ini_path().read_bytes()
    for entry in window.entries:
        entry.custom_value = ""
    window._remember_user_ini({})
    shield = _idx(window, SHIELD)
    window._set_custom_value(shield, window.entries[shield].original_value)   # no edit either
    if how == "pause":
        _wait_is_over(window)
    else:
        monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
        window.close()
    assert AppSettings.get_user_ini_path().read_bytes() == before


def test_closing_leaves_edits_that_match_the_game_alone(window, monkeypatch):
    """An edit the same as the stock text is not written by a save, and a close
    with nothing changed is no reason to drop it."""
    user = AppSettings.get_user_ini_path()
    user.write_text(f"{SHIELD}={BASE[SHIELD]}\n", encoding="utf-8")
    window.perform_merge_and_reload()
    assert _entry(window, SHIELD).custom_value == BASE[SHIELD]
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    window.close()
    assert user.read_text(encoding="utf-8") == f"{SHIELD}={BASE[SHIELD]}\n"


@pytest.mark.parametrize("why", ["closing", "import", "nothing new"])
def test_when_there_is_nothing_to_save(window, monkeypatch, why):
    _pick(window, SHIELD)
    _type(window, "My shield")
    if why == "closing":
        monkeypatch.setattr(window, "_close_committed", True)
    elif why == "import":
        monkeypatch.setattr(window, "_suppress_user_ini_autosave", True)
    else:
        window.string_editor.reset_btn.click()
    before = AppSettings.get_user_ini_path().read_bytes()
    _wait_is_over(window)
    assert AppSettings.get_user_ini_path().read_bytes() == before
    assert list_user_ini_backups(AppSettings.get_user_ini_path()) == []
    assert not window._edits_timer.isActive()


def test_a_save_that_fails_leaves_the_edits_to_the_next_one(window, monkeypatch, caplog):
    def refuse(*_args, **_kwargs):
        raise OSError("the drive is gone")

    _pick(window, SHIELD)
    _type(window, "My shield")
    with monkeypatch.context() as patch:
        patch.setattr(user_ini_manager, "write_user_ini_text", refuse)
        logging.getLogger().removeHandler(window._error_dialog_handler)
        _wait_is_over(window)
    assert window._snapshot_pending_user_edits() == {SHIELD: "My shield"}
    window._edits_timer.start()
    _wait_is_over(window)
    assert _saved()[SHIELD] == "My shield"


# -- small faults of the tab before ----------------------------------------------------


def test_the_status_and_category_columns_fit_their_longest_word(window, qapp):
    """The Status column was as wide as its heading, so "Unmodified" never fit."""
    window._on_string_view_picked(TABLE)
    qapp.processEvents()
    header = window.filter_header
    assert header.sectionSize(COL_STATUS) >= widest_text(window.table, ["Unmodified"])
    assert header.sectionSize(COL_CATEGORY) >= widest_text(window.table, ["Ship Items"])


def test_the_strings_load_in_the_same_order_every_time():
    """They came in a set's order, another one at each start, and so did the
    rows of a category."""
    sources = {"global": {"b_key": "b", "A_key": "a", "c_key": "c"}, "user": {"B2_key": "new"}}
    entries = load_source_files(sources, ["global", "user"])
    assert [e.key for e in entries] == ["A_key", "B2_key", "b_key", "c_key"]


TOUR_STEPS = ("edit", "filter_row", "editor", "preview")


def test_the_tour_points_at_what_the_tab_has_now(window):
    wiring = window._tutorial_step_wiring()
    for step in TOUR_STEPS:
        wiring[step]["pre_action"]()
        assert wiring[step]["target"]().isVisible(), step


@pytest.mark.parametrize("first", TOUR_STEPS)       # Back comes to any of them too
def test_the_tour_shows_the_list_with_a_row_picked(window, monkeypatch, first):
    """What it says is about those. The user's own view is back once it ends."""
    monkeypatch.setattr(window, "_start_post_tutorial_tasks", lambda: None)
    window._on_string_view_picked(TABLE)
    assert window._editing is None
    window._tutorial_step_wiring()[first]["pre_action"]()
    assert window._string_rows_view() is window.string_list and window.string_list.isVisible()
    # The first with both, which the one above it has not.
    assert _editing(window) == CUTLASS and _names(window)[0] == "Prospector"
    assert all(window.string_editor.part_buttons[part].isVisible()
               for part in ("name", "description"))
    assert AppSettings.get_string_view() == TABLE
    window._on_tutorial_finished(False)
    assert window._string_rows_view() is window.table and window.table.isVisible()


def test_the_tour_has_nothing_to_pick_before_the_first_load(window):
    window.entries = []
    window._model.set_data_source([], {}, "*")
    window._show_loaded_strings()
    window._tutorial_step_wiring()["edit"]["pre_action"]()
    assert window._editing is None


def test_the_tour_leaves_a_picked_row_alone(window):
    _pick(window, SHIELD)
    window._tutorial_step_wiring()["edit"]["pre_action"]()
    assert _editing(window) == SHIELD


def test_the_tour_points_at_nothing_in_another_window(window):
    """The editor popped out is not in the window the tour draws on. Docked at
    its side it is."""
    wiring = window._tutorial_step_wiring()
    window.pop_out_editor()
    for step in ("editor", "preview"):
        wiring[step]["pre_action"]()
        assert wiring[step]["target"]() is None, step
    window.editor_dock.setFloating(False)
    assert wiring["editor"]["target"]() is window.string_editor


def test_a_language_switch_renames_the_heading_in_the_sort_box(window):
    from src.utils.i18n import set_language
    window.string_list.horizontalHeader().setSortIndicator(
        LIST_CATEGORY, Qt.SortOrder.AscendingOrder)
    assert window.string_sort.placeholderText() == "Category"
    set_language("german")
    window.retranslate_ui()
    assert window.string_sort.placeholderText() == "Kategorie"
    assert window.string_sort.currentIndex() == -1


def test_a_language_switch_words_the_preview_again(window):
    """It was made before the switch, and no load has to follow one."""
    from src.utils.i18n import set_language
    _entry(window, "hud_fire").original_value = ""
    _pick(window, "hud_fire")
    preview = window.string_editor.preview
    assert preview.toPlainText() == "(empty)"
    set_language("german")
    window.retranslate_ui()
    assert preview.toPlainText() == "(leer)"


def test_the_sort_box_has_room_for_its_words_in_every_language(window, qapp):
    """It kept the width its English words had, and does not count the name of
    a picked heading by itself."""
    from src.utils.i18n import set_language
    box, headings = window.string_sort, window.string_list.horizontalHeader()

    def fits(word):
        option = QStyleOptionComboBox()
        box.initStyleOption(option)
        return box.fontMetrics().horizontalAdvance(word) <= box.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option,
            QStyle.SubControl.SC_ComboBoxEditField, box).width()

    for language in AppSettings.get_available_languages():
        set_language(language)
        window.retranslate_ui()
        for column in (LIST_NAME, LIST_DESCRIPTION, LIST_CATEGORY, LIST_STATUS):
            headings.setSortIndicator(column, Qt.SortOrder.AscendingOrder)
            word = box.placeholderText()
            assert pump_until(lambda: fits(word), 2), (language, word)
        for i in range(box.count()):
            box.setCurrentIndex(i)
            box.activated.emit(i)
            word = box.currentText()
            assert pump_until(lambda: fits(word), 2), (language, word)


def test_the_editor_stands_to_the_right_of_the_strings(window, qapp):
    qapp.processEvents()
    left, right = (w.mapTo(window, QPoint(0, 0)).x()
                   for w in (window.string_list, window.string_editor))
    assert right > left + window.string_list.width() - 1
