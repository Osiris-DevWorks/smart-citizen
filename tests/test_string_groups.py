"""The rows of the String Editor's list (src/utils/string_groups.py, 4.0.1): a
ship, an item or a mission on one row, with its name and its description. Qt-free
but for ``_group_sort_key``, which lives beside the table's model."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui.string_table_model import _group_sort_key  # noqa: E402
from src.models.string_model import StringEntry  # noqa: E402
from src.utils.string_groups import (  # noqa: E402
    IN_DESCRIPTION, IN_NAME, PART_DESCRIPTION, PART_NAME, PART_SHORT, best_match_key, found_in,
    group_strings, marked_text, plain_text, search_words,
)

pytestmark = pytest.mark.unit


def _entries(*keys):
    """An entry for each key: its own name as the text, the category its key
    gives it, or the one after a colon."""
    out = []
    for key in keys:
        key, _, category = key.partition(":")
        out.append(StringEntry(key=key, source_file="global", original_value=key, custom_value="",
                               category=category or StringEntry.extract_category(key),
                               status="Unmodified"))
    return out


def _rows(entries, titles=None):
    """Each row as {part: key}, the title it borrows too, in the order made."""
    groups = group_strings(entries, [_group_sort_key(e.key) for e in entries], titles)
    out = []
    for g in groups:
        row = {part: entries[idx].key for part, idx in g.parts()}
        if g.title is not None:
            row["title"] = entries[g.title].key
        out.append(row)
    return out


# -- what goes together -----------------------------------------------------------


@pytest.mark.parametrize("name, description", [
    ("vehicle_NameAEGS_Gladius", "vehicle_DescAEGS_Gladius"),
    ("item_NameSHLD_AEGS_S01", "item_DescSHLD_AEGS_S01"),
    ("items_commodities_gold", "items_commodities_gold_desc"),
    ("covalex_hauling_title_001", "covalex_hauling_desc_001"),
    ("Journal_Salvage_Title", "Journal_Salvage_Content"),
    ("Bengal", "Bengal_Desc"),
])
def test_a_name_and_its_description_share_a_row(name, description):
    expected = [{PART_NAME: name, PART_DESCRIPTION: description}]
    assert _rows(_entries(name, description)) == expected
    assert _rows(_entries(description, name)) == expected


@pytest.mark.parametrize("name, short", [
    ("item_Name_rifle_01", "item_Name_rifle_01_short"),
    ("missionManager_Research06_Title", "missionManager_Research06_Title_Short"),
    ("operatorMode_Refuel", "operatorMode_Refuel_Short"),
])
def test_a_short_form_joins_what_it_is_short_for(name, short):
    expected = [{PART_NAME: name, PART_SHORT: short}]
    assert _rows(_entries(name, short)) == expected
    assert _rows(_entries(short, name)) == expected


def test_a_short_form_alone_is_a_row_of_its_own():
    assert _rows(_entries("item_Name_rifle_01_short")) == [{PART_SHORT: "item_Name_rifle_01_short"}]
    assert _rows(_entries("masterMode_SCM_short")) == [{PART_NAME: "masterMode_SCM_short"}]


def test_different_things_never_share_a_row():
    rows = _rows(_entries("vehicle_NameAEGS_Gladius", "vehicle_DescAEGS_Gladius_Valiant",
                          "item_NameAEGS_Gladius", "hud_hello"))
    assert len(rows) == 4


def test_a_marked_title_wins_over_a_plain_key():
    for order in (("foo", "foo_desc", "foo_title"), ("foo_title", "foo_desc", "foo")):
        rows = _rows(_entries(*order))
        assert {PART_NAME: "foo_title", PART_DESCRIPTION: "foo_desc"} in rows
        assert {PART_NAME: "foo"} in rows and len(rows) == 2


def test_no_string_is_lost_or_shown_twice():
    entries = _entries("Foo_Title", "foo_title", "foo_desc", "FOO_DESC", "foo", "FOO", "foo_short",
                       "item_NameA", "item_namea", "item_DescA", "vehicle_NameB", "bar")
    groups = group_strings(entries, [_group_sort_key(e.key) for e in entries])
    held = [idx for g in groups for idx in g.indices()]
    assert sorted(held) == list(range(len(entries)))


def test_the_row_goes_by_its_name_or_by_what_it_has():
    entries = _entries("item_DescX", "item_NameX", "item_DescY")
    named, unnamed = group_strings(entries, [_group_sort_key(e.key) for e in entries])
    assert entries[named.main()].key == "item_NameX"
    assert entries[unnamed.main()].key == "item_DescY"


def test_the_row_takes_the_category_that_says_something():
    """An enhancement file gives a description its category, while the key alone
    leaves the name in Other."""
    entries = _entries("item_NameMed_Pen:Other", "item_DescMed_Pen:Medical Consumables")
    (row,) = group_strings(entries, [_group_sort_key(e.key) for e in entries])
    assert row.category == "Medical Consumables"


# -- a mission description with no title of its own -----------------------------------


def test_a_description_shows_under_the_title_its_key_leads_to():
    rows = _rows(_entries("covalex_run_title_001", "covalex_run_desc_001", "covalex_run_desc_002"))
    assert {PART_DESCRIPTION: "covalex_run_desc_002", "title": "covalex_run_title_001"} in rows
    rows = _rows(_entries("covalex_run_title", "covalex_run_desc_07"))
    assert {PART_DESCRIPTION: "covalex_run_desc_07", "title": "covalex_run_title"} in rows


def test_the_generators_record_names_the_title():
    entries = _entries("vaughn_legal_title_001", "vaughn_legal_boss_desc_001")
    alone = {PART_DESCRIPTION: "vaughn_legal_boss_desc_001"}
    assert alone in _rows(entries)                      # the key alone says nothing for sure
    record = {"vaughn_legal_title_001": ("vaughn_legal_boss_desc_001",)}
    assert {**alone, "title": "vaughn_legal_title_001"} in _rows(entries, record)


def test_a_recorded_title_that_is_not_loaded_is_passed_over():
    record = {"gone_title_001": ("vaughn_legal_desc_001",)}
    assert _rows(_entries("vaughn_legal_desc_001"), record) == [
        {PART_DESCRIPTION: "vaughn_legal_desc_001"}]


# -- the text ------------------------------------------------------------------------


@pytest.mark.parametrize("value, text", [
    ("Aegis Gladius", "Aegis Gladius"),
    ("", ""),
    ("Line one\\nLine two\\n\\nLine four", "Line one Line two Line four"),
    ("<EM3>REWARDS</EM3>\\n- A rifle", "REWARDS - A rifle"),
    ("Deliver to <EM4>~mission(Destination|Address)</EM4>.", "Deliver to [Destination]."),
    ("a ~mission(Item) b", "a [Item] b"),
    ("  padded  twice ", "padded twice"),
    ("3 < 5", "3 < 5"),
])
def test_plain_text_has_no_codes(value, text):
    assert plain_text(value) == text


def test_marked_text_says_where_the_game_highlights():
    text, marks = marked_text("Big Style LMG <EM4>[BP]</EM4> <EM4>[10 Rep]</EM4>")
    assert text == "Big Style LMG [BP] [10 Rep]"
    assert [text[a:b] for a, b in marks] == ["[BP]", "[10 Rep]"]
    text, marks = marked_text("<EM4> Note: </EM4> x")
    assert text == "Note: x" and [text[a:b] for a, b in marks] == ["Note:"]
    assert marked_text("no highlight <EM4></EM4>") == ("no highlight", [])


# -- best match first ------------------------------------------------------------------


def _best(query, *rows):
    """*rows* as (name, description, category, key[, favorite, order]), best first."""
    words = search_words(query)
    return [r[0] for r in sorted(rows, key=lambda r: best_match_key(r[0], r[1], words, *r[2:]))]


def test_a_search_puts_names_before_descriptions_before_keys():
    assert _best("gladius",
                 ("Main Thruster", "", "Ship Items", "item_NameAEGS_Gladius_Main"),
                 ("Hornet", "Faster than a Gladius", "Ships", "vehicle_NameHornet"),
                 ("Gladius Model", "", "Ship Items", "item_NameModel"),
                 ("Aegis Gladius", "", "Ships", "vehicle_NameAEGS_Gladius"),
                 ) == ["Aegis Gladius", "Gladius Model", "Hornet", "Main Thruster"]


def test_a_search_puts_ships_first_and_the_shortest_name_first_in_each_category():
    """The game has a "GLADIUS" among its other texts, which is nearer to the
    words than the ship's own name and not what anybody is after."""
    assert _best("gladius",
                 ("GLADIUS", "", "Other", "hud_1"),
                 ("Aegis Gladius Valiant", "", "Ships", "vehicle_NameAEGS_Gladius_Valiant"),
                 ("Aegis Gladius", "", "Ships", "vehicle_NameAEGS_Gladius"),
                 ) == ["Aegis Gladius", "Aegis Gladius Valiant", "GLADIUS"]
    # The shortest, and not the first from A to Z. Alike in length, they go A to Z.
    assert _best("model",
                 ("Aurora Display Model", "", "Ship Items", "a"),
                 ("Yormandi Model", "", "Ship Items", "y"),
                 ("Valakkar Model", "", "Ship Items", "v"),
                 ) == ["Valakkar Model", "Yormandi Model", "Aurora Display Model"]


def test_every_word_counts_in_any_order():
    assert search_words("  Black  CUTLASS ") == ["black", "cutlass"]
    assert _best("black cutlass", ("Black Box", "a cutlass", "Other", "a"),
                 ("Drake Cutlass Black", "", "Ships", "b"))[0] == "Drake Cutlass Black"


def test_a_turkish_capital_is_in_the_name_too():
    assert _best("iniş", ("Alan", "iniş", "Other", "a"), ("İniş", "", "Other", "b"),
                 ) == ["İniş", "Alan"]
    # Which of the two opens in the editor goes by this.
    assert found_in("İniş", "iniş", ["iniş"]) == IN_NAME
    assert found_in("Alan", "İniş", ["iniş"]) == IN_DESCRIPTION


def test_lines_characters_say_come_last():
    assert _best("gladius", ("I love the Gladius", "", "Other", "PU_SHIPDEALER_001"),
                 ("The Gladius of old was a sword", "", "Other", "hints_12"),
                 ) == ["The Gladius of old was a sword", "I love the Gladius"]


def test_with_no_search_favorites_lead_their_category():
    assert _best("", ("Zeus", "", "Ships", "z"), ("Avenger", "", "Ships", "a"),
                 ("Andromeda", "", "Ships", "d", True, ""),
                 ("Prospector", "", "Ships", "p", True, "02"),
                 ("Gladius", "", "Ships", "g", True, "01"), ("A rifle", "", "Gear", "r"),
                 ) == ["Gladius", "Prospector", "Andromeda", "Avenger", "Zeus", "A rifle"]


def test_a_category_added_later_still_sorts():
    assert _best("", ("New", "", "Something New", "n"), ("Other", "", "Other", "o"),
                 ) == ["Other", "New"]
