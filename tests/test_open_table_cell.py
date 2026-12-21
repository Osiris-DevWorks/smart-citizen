"""A cell of the String Editor's table that is still open, and the # cell.

What is typed in an open cell counted only after Enter or a click elsewhere, so
closing the window lost it, and so did a blueprint found meanwhile: its [Owned]
tag starts the table afresh, which closes the cell. The # cell showed a ship's
00 as 0 and took it away with Enter. The window tests build a real MainWindow
(tests/gui_window.py) on a tmp data folder.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from src.gui import main_window
from src.gui.string_table_model import COL_CUSTOM, COL_KEY, COL_ORDER
from src.parser.ini_parser import parse_ini_file
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]

GLADIUS, CUTLASS = "vehicle_NameAEGS_Gladius", "vehicle_NameDRAK_Cutlass"
SHIELD = "item_NameSHLD_GODI_S01_Sukoran"
BASE = {GLADIUS: "Aegis Gladius", CUTLASS: "Drake Cutlass", SHIELD: "Sukoran"}
USER = {CUTLASS: "*02-Cutlass"}


def _write(values, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, english_ui):
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    _write(BASE, AppSettings.get_base_ini_path())
    _write(USER, AppSettings.get_user_ini_path())
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(AppSettings.get_base_ini_path()))
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(AppSettings.get_user_ini_path()))
    win.tabs.setCurrentIndex(win._strings_tab_index)
    # These are the table's cells: the String Editor opens on its list (#675).
    win._on_string_view_picked(AppSettings.STRING_VIEW_TABLE)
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


def _saved():
    return parse_ini_file(AppSettings.get_user_ini_path(), strip_values=False)


def _open_cell(window, qapp, key, column):
    """Open a cell of the table, as a double-click does, and return the box in
    it, which has the focus and its text marked."""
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
    (SHIELD, COL_CUSTOM, "My shield", "My shield"),
    (GLADIUS, COL_ORDER, "5", "05-Aegis Gladius"),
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
    box.return_value.clickedButton.return_value = box.return_value.addButton.return_value  # Cancel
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
    box = window.filter_header._filters[COL_KEY]
    box.setFocus()
    window._recompute_owned()
    assert box.hasFocus()


def test_the_number_cell_knows_a_00_from_none(window, qapp):
    """It showed a 0 for it, and took it away with Enter and nothing typed."""
    entry = _entry(window, GLADIUS)
    entry.custom_value = "00-Dart"

    def leave(key):
        box = _open_cell(window, qapp, GLADIUS, COL_ORDER)
        shown = box.text()
        if key is not None:
            QTest.keyClick(box, key)
        QTest.keyClick(box, Qt.Key.Key_Return)
        qapp.processEvents()
        return shown, entry.custom_value

    assert leave(None) == ("00", "00-Dart")
    assert leave(Qt.Key.Key_Up) == ("00", "01-Dart")
    assert leave(Qt.Key.Key_Delete) == ("1", "Dart")
    assert leave(None) == (" ", "Dart")


def test_the_number_cell_opens_wide_enough_for_its_number(window, qapp):
    """The column is as wide as its numbers, and the arrows hid half of one."""
    box = _open_cell(window, qapp, CUTLASS, COL_ORDER)
    assert box.width() >= box.minimumSizeHint().width()
    assert box.lineEdit().width() >= box.fontMetrics().horizontalAdvance("99")
