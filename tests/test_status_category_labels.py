"""The String Editor's Status and Category text follows the UI language.

StringEntry.status and .category stay English (the filters, colours and
parser compare them); what the table, the filter drop-downs and the
editor dock show goes through tr() via status_label() / category_label().
"""

import ast
import inspect
import json
from pathlib import Path

import pytest

from src.gui.string_table_model import (
    CATEGORY_LABEL_KEYS, COL_CATEGORY, COL_ORDER, COL_OWNED, COL_STAR, COL_STATUS,
    STATUS_FILTER_KEYS, STATUS_LABEL_KEYS, StringTableModel, category_label,
    status_filter_label, status_label,
)
from src.models import string_model
from src.models.string_model import CATEGORY_MISSIONS, StringEntry
from src.utils import i18n
from src.utils.entry_filter import StringFilters, filter_strings
from src.utils.settings import AppSettings

pytestmark = pytest.mark.unit

LANG_DIR = Path(__file__).resolve().parent.parent / "languages"
TOOLTIP_KEYS = [
    "strings_tab.tip_favorite_remove", "strings_tab.tip_favorite_add",
    "strings_tab.tip_sort_order", "strings_tab.tip_owned", "strings_tab.tip_ownable",
]
LANGUAGES = sorted(p.name for p in LANG_DIR.iterdir() if (p / "ui.json").is_file())


@pytest.fixture(autouse=True)
def _english_after():
    yield
    i18n.set_language("english")


def _leaf(lang: str, dotted: str) -> str:
    node = json.loads((LANG_DIR / lang / "ui.json").read_text(encoding="utf-8"))
    for part in dotted.split("."):
        node = node[part]
    return node["ht"] or node["at"]


def _classifier_categories() -> set[str]:
    """Every literal category _extract_category_impl can return."""
    tree = ast.parse(inspect.getsource(string_model._extract_category_impl).lstrip())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and node.value is not None:
            if isinstance(node.value, ast.Constant):
                found.add(node.value.value)
            elif isinstance(node.value, ast.IfExp):
                for side in (node.value.body, node.value.orelse):
                    if isinstance(side, ast.Constant):
                        found.add(side.value)
    found.add(CATEGORY_MISSIONS)
    return found


def test_every_category_has_a_label_key():
    cats = _classifier_categories() | set(AppSettings.ENHANCEMENT_LABELS.values())
    assert cats <= set(CATEGORY_LABEL_KEYS)


def test_english_labels_match_the_internal_values():
    i18n.set_language("english")
    for status in STATUS_LABEL_KEYS:
        assert status_label(status) == status
    for category in CATEGORY_LABEL_KEYS:
        assert category_label(category) == category
    for status in STATUS_FILTER_KEYS:
        assert status_filter_label(status) == status


@pytest.mark.parametrize("lang", [lang for lang in LANGUAGES if lang != "english"])
def test_every_language_translates_status_and_category(lang):
    keys = (list(STATUS_LABEL_KEYS.values()) + list(STATUS_FILTER_KEYS.values())
            + list(CATEGORY_LABEL_KEYS.values()) + TOOLTIP_KEYS)
    english = {k: _leaf("english", k) for k in TOOLTIP_KEYS}
    for key in keys:
        assert _leaf(lang, key), f"{lang} has no text for {key}"
    i18n.set_language(lang)
    for status, key in STATUS_LABEL_KEYS.items():
        assert status_label(status) == _leaf(lang, key)
    for status, key in STATUS_FILTER_KEYS.items():
        assert status_filter_label(status) == _leaf(lang, key)
    for category, key in CATEGORY_LABEL_KEYS.items():
        assert category_label(category) == _leaf(lang, key)
    for key in TOOLTIP_KEYS:
        assert _leaf(lang, key) != english[key], f"{lang} {key} is still English"
    # Ships/Ship Items etc. must actually change from the English word,
    # except where the word is shared ("Missions", "Journal" in French).
    assert status_label("Modified") != "Modified"
    assert category_label("Ship Items") != "Ship Items"


def test_russian_rows_read_singular_while_the_filter_reads_plural():
    i18n.set_language("russian")
    assert status_label("Modified") == "Изменено"
    assert status_filter_label("Modified") == "Изменённые"


def test_unknown_values_pass_through():
    i18n.set_language("german")
    assert status_label("Whatever") == "Whatever"
    assert category_label("Custom") == "Custom"


def _entry(category="Ships", status="Modified"):
    return StringEntry(key="vehicle_NameX", source_file="global", category=category,
                       original_value="X", custom_value="", status=status)


def test_table_cells_show_the_translated_text(qapp):
    i18n.set_language("german")
    model = StringTableModel()
    model.set_data_source([_entry()], {}, "*")
    from PyQt6.QtCore import Qt
    assert model.data(model.index(0, COL_STATUS), Qt.ItemDataRole.DisplayRole) == "Geändert"
    assert model.data(model.index(0, COL_CATEGORY), Qt.ItemDataRole.DisplayRole) == "Schiffe"


def test_star_order_and_owned_tooltips_are_translated(qapp):
    from PyQt6.QtCore import Qt
    i18n.set_language("german")
    model = StringTableModel()
    model.set_data_source([_entry()], {}, "*")
    tip = Qt.ItemDataRole.ToolTipRole
    star_tip = model.data(model.index(0, COL_STAR), tip)
    assert star_tip == _leaf("german", "strings_tab.tip_favorite_add")
    order_tip = model.data(model.index(0, COL_ORDER), tip)
    assert order_tip == _leaf("german", "strings_tab.tip_sort_order")
    model._is_bp_item = lambda entry: True
    model._owned_name = lambda entry: "X"
    model._owned_items = set()
    assert model.data(model.index(0, COL_OWNED), tip) == _leaf("german", "strings_tab.tip_ownable")
    model._owned_items = {"X"}
    assert model.data(model.index(0, COL_OWNED), tip) == _leaf("german", "strings_tab.tip_owned")


def test_column_filter_matches_what_the_cell_shows():
    i18n.set_language("german")
    entries = [_entry(status="Modified"), _entry(category="Gear", status="Unmodified")]
    filters = [""] * 9
    filters[COL_STATUS] = "geänd"
    assert filter_strings(entries, {}, StringFilters(columns=filters), "*").shown == [0]
    filters = [""] * 9
    filters[COL_CATEGORY] = "ausrüst"
    assert filter_strings(entries, {}, StringFilters(columns=filters), "*").shown == [1]
    # The category buttons and state ticks still compare the English internal values.
    assert filter_strings(entries, {}, StringFilters(category="Gear", statuses={"Unmodified"}),
                          "*").shown == [1]
