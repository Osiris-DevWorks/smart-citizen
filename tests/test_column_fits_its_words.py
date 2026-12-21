"""The Status and Category columns are wide enough for their words.

Both size to their heading, which is shorter than "Unmodified" and
"Ship Items", so the cells were cut off. The window tests build a real
MainWindow (tests/gui_window.py) on a tmp data folder.
"""
from __future__ import annotations

import pytest

from src.gui.string_table_model import COL_CATEGORY, COL_STATUS
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, english_ui):
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    base = AppSettings.get_base_ini_path()
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text("item_NameSHLD_Test=Test shield\nitem_DescSHLD_Test=It holds.\n",
                    encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
    win.perform_merge_and_reload()
    qapp.processEvents()
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _widths(window, column):
    """The column's width, and what Qt says its cells need."""
    return window.filter_header.sectionSize(column), window.table.sizeHintForColumn(column)


def test_the_status_column_shows_unmodified_whole(window):
    assert {e.status for e in window.entries} == {"Unmodified"}
    width, needed = _widths(window, COL_STATUS)
    assert width >= needed, (width, needed)


def test_the_category_column_shows_ship_items_whole(window):
    assert {e.category for e in window.entries} == {"Ship Items"}
    width, needed = _widths(window, COL_CATEGORY)
    assert width >= needed, (width, needed)


def test_a_status_no_row_has_yet_still_fits(window):
    """A row can change to any status, and Unmodified is the longest."""
    for entry in window.entries:
        entry.status = "New"
    window._invalidate_section_size_hints()
    window._apply_default_column_layout()
    metrics = window.table.fontMetrics()
    assert window.filter_header.sectionSize(COL_STATUS) > metrics.horizontalAdvance("Unmodified")
