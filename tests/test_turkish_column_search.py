"""A Turkish capital İ in the String Editor's column search boxes.

Python makes the small form of İ two characters, an i and a dot above it, so
a cell holding "İniş" was not found by "iniş", and "İNİŞ" typed in a box
found nothing at all. The Turkish strings use İ all through.

#701: Python also makes I a dotted i, while the Turkish small form of I is the
dotless ı, so "ışık" typed in a box missed "IŞIK", and "IŞIK" missed "ışık".
The model's sort lowered its text the old way too, which put "İniş" after
every other word that starts with i.
"""
from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QStandardItemModel
from PyQt6.QtWidgets import QTableView

from src.gui.filter_header import FilterHeaderView
from src.gui.string_table_model import (
    COL_CATEGORY, COL_CURRENT, COL_CUSTOM, COL_DEFAULT, COL_KEY, NUM_COLUMNS,
    StringTableModel,
)
from src.models.string_model import StringEntry
from src.utils.entry_filter import StringFilters, filter_strings, lowered

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _e(key, original_value="", custom_value=""):
    return StringEntry(key=key, source_file="global", category="Other",
                       original_value=original_value, custom_value=custom_value,
                       status="Modified" if custom_value else "Unmodified")


def _shown(entries, column, text, defaults=None):
    filters = [""] * NUM_COLUMNS
    filters[column] = text
    return _found(entries, filters, defaults)


def _found(entries, columns, defaults=None):
    """The rows the full table's column boxes *columns* let through."""
    return filter_strings(entries, defaults or {}, StringFilters(columns=tuple(columns)), "★").shown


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
    assert _found(entries, texts) == [0, 1]


def test_every_box_lowers_it_alike(header):
    for column in (COL_KEY, COL_DEFAULT, COL_CUSTOM):
        header._filters[column].setText("İ")
    texts = header.get_filter_texts()
    assert [texts[c] for c in (COL_KEY, COL_DEFAULT, COL_CUSTOM)] == ["i", "i", "i"]


@pytest.mark.parametrize("typed", ["ışık", "IŞIK"])
@pytest.mark.parametrize("column, field", [
    (COL_CURRENT, "original_value"),
    (COL_CUSTOM, "custom_value"),
])
def test_a_dotless_i_and_a_capital_i_find_each_other(column, field, typed):
    entries = [_e(key, **{field: text})
               for key, text in (("a", "IŞIK"), ("b", "ışık"), ("c", "x"))]
    assert _shown(entries, column, lowered(typed)) == [0, 1]


def test_the_default_text_finds_a_dotless_i_too():
    entries = [_e("a"), _e("b")]
    defaults = {"a": "IŞIK", "b": "ışık"}
    assert _shown(entries, COL_DEFAULT, lowered("ışık"), defaults) == [0, 1]


@pytest.mark.parametrize("typed", ["ışık", "IŞIK"])
def test_a_dotless_i_typed_in_a_box_finds_both(header, typed):
    header._filters[COL_CURRENT].setText(typed)
    texts = header.get_filter_texts()
    entries = [_e("a", original_value="IŞIK"), _e("b", original_value="ışık")]
    assert _found(entries, texts) == [0, 1]


_ENGLISH = ["Item Name", "ITEM", "Inspect it", "Lights", "Ship", "Mining Laser"]


@pytest.mark.parametrize("typed", ["i", "I", "item", "IT", "ins", "Light", "LASER"])
def test_english_searches_find_what_they_did(typed):
    entries = [_e(f"k{n}", original_value=text) for n, text in enumerate(_ENGLISH)]
    found_before = [n for n, text in enumerate(_ENGLISH) if typed.lower() in text.lower()]
    assert _shown(entries, COL_CURRENT, lowered(typed)) == found_before


def _sorted(column, texts):
    """*texts* in the order the model sorts *column* from A to Z."""
    entries = [_e(f"k{n}", original_value=text, custom_value=text)
               for n, text in enumerate(texts)]
    model = StringTableModel()
    model.set_data_source(entries, {e.key: e.original_value for e in entries}, "★")
    model.sort(column, Qt.SortOrder.AscendingOrder)
    return [texts[model.entry_index_for_row(row)] for row in range(len(texts))]


@pytest.mark.parametrize("column", [COL_DEFAULT, COL_CURRENT, COL_CUSTOM])
def test_a_capital_i_sorts_among_the_other_i_words(qapp, column):
    # str.lower() put the dot above İniş's i after every letter: after iyi.
    assert _sorted(column, ["iyi", "İniş", "zebra", "ilk", "iniş"]) == [
        "ilk", "İniş", "iniş", "iyi", "zebra"]


def test_a_word_sorts_in_one_place_whatever_its_case(qapp):
    # str.lower() sorted IŞIK among the i words and ışık after zebra.
    assert _sorted(COL_CURRENT, ["ışık", "zebra", "IŞIK", "iyi"]) == [
        "iyi", "ışık", "IŞIK", "zebra"]
