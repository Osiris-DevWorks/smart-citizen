"""A Turkish capital İ in the String Editor's column search boxes.

Python makes the small form of İ two characters, an i and a dot above it, so
a cell holding "İniş" was not found by "iniş", and "İNİŞ" typed in a box
found nothing at all. The Turkish strings use İ all through.
"""
from __future__ import annotations

import pytest
from PyQt6.QtGui import QStandardItemModel
from PyQt6.QtWidgets import QTableView

from src.gui.filter_header import FilterHeaderView
from src.gui.string_table_model import (
    COL_CATEGORY, COL_CURRENT, COL_CUSTOM, COL_DEFAULT, COL_KEY, NUM_COLUMNS,
)
from src.models.string_model import StringEntry
from src.utils.entry_filter import filter_entry_indices

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _e(key, original_value="", custom_value=""):
    return StringEntry(key=key, source_file="global", category="Other",
                       original_value=original_value, custom_value=custom_value,
                       status="Modified" if custom_value else "Unmodified")


def _shown(entries, column, text, defaults=None):
    filters = [""] * NUM_COLUMNS
    filters[column] = text
    return filter_entry_indices(entries, defaults or {}, filters, "All", "All",
                                False, False, "★")


@pytest.mark.parametrize("column, field", [
    (COL_CURRENT, "original_value"),
    (COL_CUSTOM, "custom_value"),
])
def test_a_small_i_finds_a_capital_one(column, field):
    entries = [_e(key, **{field: text})
               for key, text in (("a", "İniş Takımı"), ("b", "iniş"), ("c", "x"))]
    assert _shown(entries, column, "iniş") == [0, 1]


def test_the_default_text_too():
    entries = [_e("a"), _e("b")]
    defaults = {"a": "İniş Takımı", "b": "iniş"}
    assert _shown(entries, COL_DEFAULT, "iniş", defaults) == [0, 1]


@pytest.fixture
def header(qapp):
    names = [f"c{i}" for i in range(NUM_COLUMNS)]
    table = QTableView()
    table.setModel(QStandardItemModel(1, NUM_COLUMNS))
    header = FilterHeaderView(names, table, skip_columns={COL_CATEGORY})
    table.setHorizontalHeader(header)
    yield header
    table.deleteLater()


def test_a_capital_i_typed_in_a_box_finds_both(header):
    header._filters[COL_CURRENT].setText("İNİŞ")
    texts = header.get_filter_texts()
    assert texts[COL_CURRENT] == "iniş"
    entries = [_e("a", original_value="İniş Takımı"), _e("b", original_value="iniş")]
    assert filter_entry_indices(entries, {}, texts, "All", "All", False, False, "★") == [0, 1]


def test_every_box_lowers_it_alike(header):
    for column in (COL_KEY, COL_DEFAULT, COL_CUSTOM):
        header._filters[column].setText("İ")
    texts = header.get_filter_texts()
    assert [texts[c] for c in (COL_KEY, COL_DEFAULT, COL_CUSTOM)] == ["i", "i", "i"]
