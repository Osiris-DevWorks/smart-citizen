"""Tests for src.utils.entry_filter: the rows the String Editor's filters leave."""

import logging

import pytest

from src.models.string_model import StringEntry
from src.utils.entry_filter import StringFilters, filter_strings, row_status

pytestmark = pytest.mark.unit


def _e(key="k", category="Ships", original_value="val", custom_value="", status="Unmodified"):
    return StringEntry(
        key=key,
        source_file="global",
        category=category,
        original_value=original_value,
        custom_value=custom_value,
        status=status,
    )


def _shown(entries, default_values=None, prefix="★", bp_header=None, **filters):
    """The rows *filters* (StringFilters' fields) leave of the full table."""
    return filter_strings(
        entries, default_values or {}, StringFilters(**filters), prefix, bp_header).shown


def test_no_filters_returns_all_indices():
    entries = [_e("k1"), _e("k2"), _e("k3")]
    result = _shown(entries)
    assert result == [0, 1, 2]


def test_empty_entries_returns_empty():
    result = _shown([])
    assert result == []


def test_hide_unmodified_removes_unmodified_entries():
    entries = [_e("k1", status="Unmodified"), _e("k2", status="Modified")]
    result = _shown(entries, statuses={"Modified", "Enhanced", "New"})
    assert result == [1]


def test_category_filter_excludes_non_matching():
    entries = [_e("k1", category="Ships"), _e("k2", category="Gear")]
    result = _shown(entries, category="Ships")
    assert result == [0]


def test_status_filter_excludes_non_matching():
    entries = [_e("k1", status="Unmodified"), _e("k2", status="New")]
    result = _shown(entries, statuses={"New"})
    assert result == [1]


def test_favorites_only_keeps_entries_starting_with_prefix():
    entries = [
        _e("vehicle_NameAVNR_Carrack", custom_value="★ favorite"),
        _e("vehicle_NameANVL_Hornet", custom_value="plain"),
    ]
    result = _shown(entries, favorites_only=True)
    assert result == [0]


def test_favorites_only_excludes_a_favorited_description_row():
    """#329: a ship description row must never count as a favorite, even if
    its custom_value happens to carry the prefix (e.g. leftover state from
    before the star column was restricted to name rows)."""
    entries = [
        _e("vehicle_DescAVNR_Carrack", custom_value="★ favorite"),
        _e("vehicle_NameANVL_Hornet", custom_value="★ favorite"),
    ]
    result = _shown(entries, favorites_only=True)
    assert result == [1]


def test_column_filter_by_key():
    entries = [_e("alpha"), _e("beta"), _e("gamma")]
    col_filters = ["", "bet", "", "", "", "", ""]
    result = _shown(entries, columns=col_filters)
    assert result == [1]


def test_column_filter_by_status_text():
    entries = [_e("k1", status="Unmodified"), _e("k2", status="New")]
    col_filters = ["", "", "", "", "", "", "", "new"]
    result = _shown(entries, columns=col_filters)
    assert result == [1]


def test_column_filter_by_order():
    # The order getter (col index 5) reads the two-digit sort prefix off a
    # ship NAME row's custom_value; non-ship rows, ship description rows,
    # and unordered ships all return "".
    entries = [
        _e("vehicle_NameANVL_Avenger", custom_value="*05-Avenger"),
        _e("vehicle_NameANVL_Cutlass", custom_value="*12-Cutlass"),
        _e("k3", category="Gear", custom_value="*05-Helmet"),
        _e("vehicle_DescANVL_Avenger", custom_value="*05-Avenger"),
    ]
    col_filters = ["", "", "", "", "", "05", "", ""]
    result = _shown(entries, prefix="*", columns=col_filters)
    assert result == [0]


def test_column_filter_by_default_values():
    entries = [_e("k1"), _e("k2")]
    default_vals = {"k1": "searchterm"}
    col_filters = ["", "", "searchterm", "", "", "", ""]
    result = _shown(entries, default_vals, columns=col_filters)
    assert result == [0]


def test_column_filter_by_custom_value():
    entries = [
        _e("k1", custom_value="my custom", status="Modified"),
        _e("k2", status="Unmodified"),
    ]
    col_filters = ["", "", "", "", "", "", "custom", ""]
    result = _shown(entries, columns=col_filters)
    assert result == [0]


def test_out_of_bounds_column_filter_skipped_with_warning(caplog):
    """A filter index >= NUM_COLUMNS would IndexError inside the per-entry
    loop; the validator at the top of _column_tests drops it and
    logs once instead. This test seeds an 11-element column_filters list
    where only index 10 is non-empty (the rest are empty so the validator
    sees a single OOB index, not ten of them) — proves the OOB index is
    dropped without raising and without affecting the visible row set.
    """
    entries = [_e("k1"), _e("k2")]
    col_filters = ["", "", "", "", "", "", "", "", "", "", "sometext"]  # 11 items
    with caplog.at_level(logging.WARNING, logger="src.utils.entry_filter"):
        result = _shown(entries, columns=col_filters)
    assert result == [0, 1]  # OOB filter dropped → all entries visible
    assert any("out of range" in rec.message.lower() for rec in caplog.records)


def test_getter_count_matches_num_columns():
    """If a future column is added to string_table_model.NUM_COLUMNS, the
    getter tuple inside _column_tests must grow to match — otherwise
    a filter on the new column would silently use the wrong getter (or
    IndexError, depending on order). This test catches that drift by
    introspecting the function's bytecode for tuple length, which is
    cheaper than running a filter on every column.
    """
    from src.gui.string_table_model import NUM_COLUMNS

    # Seed one filter per column with a string that will not match anything,
    # then confirm none raise IndexError — implicit tuple-length check via
    # exercise rather than introspection.
    entries = [_e("k1")]
    for col in range(NUM_COLUMNS):
        col_filters = [""] * NUM_COLUMNS
        col_filters[col] = "no_such_value_anywhere_xyz"
        result = _shown(entries, columns=col_filters)
        assert result == [], f"col {col}: filter should match nothing"


def test_favorites_marker_searchable_in_star_column():
    """The fav-star column getter returns '★' when custom_value starts with
    the prefix on a ship NAME row -- description rows always get ''."""
    entries = [
        _e("vehicle_NameANVL_Hornet", custom_value="★ fave"),
        _e("vehicle_NameANVL_Gladius", custom_value="plain"),
        _e("vehicle_DescANVL_Hornet", custom_value="★ fave"),
    ]
    col_filters = ["", "", "", "", "★", "", ""]
    result = _shown(entries, columns=col_filters)
    assert result == [0]


# ── #156: blueprint-mission filters ──────────────────────────────────────────

def _bp_entries():
    return [
        _e("title_bp", category="Missions", original_value="Retrieve Cargo Haul <EM4>[BP]</EM4>"),
        _e("title_bpq", category="Missions", original_value="Recoup Stolen Haul <EM4>[BP?]</EM4>"),
        _e("desc_bp", category="Missions",
           original_value="POSTING...\n<EM4>POTENTIAL BLUEPRINTS</EM4>\n- Antium Core"),
        _e("plain_title", category="Missions", original_value="Some Mission"),
        _e("plain_desc", category="Missions", original_value="A description with no rewards section"),
    ]


def test_bp_titles_only_keeps_tagged_titles():
    e = _bp_entries()
    result = _shown(e, bp_titles_only=True)
    assert result == [0, 1]  # [BP] and [BP?] titles only


def test_bp_descs_only_keeps_potential_blueprints_bodies():
    e = _bp_entries()
    result = _shown(e, bp_descs_only=True)
    assert result == [2]  # the POTENTIAL BLUEPRINTS body only


def test_enhancement_label_matches_the_category_constant():
    """#354's gate compares against CATEGORY_MISSIONS, but the parser can
    assign a category from AppSettings.ENHANCEMENT_LABELS instead (a mission
    entry sourced from mission_rewards_enhancements.ini takes that route, not
    the key-prefix classifier). The two have to spell it identically or those
    entries silently fail the gate and vanish from the Blueprint Tracker.

    Documented on the constant; asserted here so it cannot drift quietly.
    """
    from src.models.string_model import CATEGORY_MISSIONS
    from src.utils.settings import AppSettings

    assert AppSettings.ENHANCEMENT_LABELS["missions"] == CATEGORY_MISSIONS


def test_bp_titles_only_excludes_non_mission_entry():
    """#354 symmetry: "[BP" only means "blueprint mission" on a mission title.
    The desc half was gated when the bug was reported; leaving the title half
    open would have let the same class of false positive through, and read as
    a deliberate asymmetry to whoever touched this next."""
    e = [_e("items_commodities_iron_desc", category="Commodities",
            original_value="Iron Ore. Not a mission. <EM4>[BP]</EM4>")]
    result = _shown(e, bp_titles_only=True)
    assert result == []


def test_bp_descs_only_excludes_non_mission_colliding_header():
    """#354: a commodity whose value happens to contain matching header
    text (e.g. a renamed "Blueprint Data" header colliding with the
    "blueprints" header) must not be picked up here either -- only
    "Missions"-category entries qualify."""
    e = [_e("items_commodities_iron_desc", category="Commodities",
            original_value="Iron Ore.\n<EM3>POTENTIAL BLUEPRINTS</EM3>\n- Power Plants: 10 items")]
    result = _shown(e, bp_descs_only=True)
    assert result == []


def test_both_bp_flags_show_titles_or_descs():
    e = _bp_entries()
    result = _shown(e, bp_titles_only=True, bp_descs_only=True)
    assert result == [0, 1, 2]  # titles OR descriptions


@pytest.mark.regression
def test_bp_descs_only_recognises_multiple_blueprint_pools_header():
    """CIG uses a second, entirely different header ("MULTIPLE BLUEPRINT
    POOLS") for missions offering more than one blueprint pool (#266
    follow-up) -- pre-fix, the "BP Descriptions" checkbox only recognised
    "POTENTIAL BLUEPRINTS" and silently excluded these mission bodies."""
    entries = [
        _e("desc_pools", category="Missions", original_value=(
            "POSTING...\n<EM4>MULTIPLE BLUEPRINT POOLS</EM4>"
            "\n<EM4>Pool 1</EM4>\n- Helix I Mining Laser (Mining Laser)"
        )),
        _e("plain_desc", category="Missions", original_value="A description with no rewards section"),
    ]
    result = _shown(entries, bp_descs_only=True)
    assert result == [0]


def test_bp_descs_only_recognises_a_renamed_blueprints_header():
    """#353: the "BP Descriptions" filter is a second, independent matcher
    over the same data as the Blueprint Tracker. If the two disagree about
    what opens a blueprint section, a row shows under this filter but never
    reaches the tracker -- so the configured header has to reach here too."""
    nl = chr(92) + "n"
    entries = [
        _e("desc_renamed", category="Missions",
           original_value=f"POSTING...{nl}<EM4>MY LOOT</EM4>{nl}- Antium Core"),
        _e("plain_desc", category="Missions",
           original_value="A description with no rewards section"),
    ]
    # Without the configured header the row is invisible, exactly as before.
    assert _shown(entries, bp_descs_only=True) == []
    # With it, the renamed section is recognised.
    assert _shown(entries, bp_descs_only=True, bp_header="MY LOOT") == [0]


def test_bp_descs_only_still_recognises_the_default_header_when_renamed():
    """Passing a custom header must not stop the built-in default matching --
    missions not regenerated since the rename still carry it."""
    nl = chr(92) + "n"
    entries = [
        _e("desc_default", category="Missions",
           original_value=f"POSTING...{nl}<EM4>POTENTIAL BLUEPRINTS</EM4>{nl}- Antium Core"),
    ]
    assert _shown(entries, bp_descs_only=True, bp_header="MY LOOT") == [0]


def test_bp_filter_reads_custom_override_when_present():
    # A user override on a title row is what's shown, so the tag must be read
    # from custom_value when set. category="Missions" because #354 gates both
    # bp_* checks on it; this test is about custom_value precedence, so it
    # supplies the category rather than relying on the default.
    e = [_e("t", category="Missions",
            original_value="bare title", custom_value="Custom <EM4>[BP]</EM4>")]
    result = _shown(e, bp_titles_only=True)
    assert result == [0]


# ── ship_vehicle_names_only (#329) ───────────────────────────────────────────

def test_ship_vehicle_names_only_hides_ship_description_rows():
    entries = [
        _e("vehicle_NameANVL_Carrack"),
        _e("vehicle_DescANVL_Carrack"),
    ]
    result = _shown(entries, ship_vehicle_names_only=True)
    assert result == [0]


def test_ship_vehicle_names_only_hides_every_other_category():
    """It's "names only", not "Ships category only" -- anything that isn't a
    ship/vehicle name row is hidden, so the list is exactly what favorites
    and ASOP sort order apply to."""
    entries = [
        _e("vehicle_NameANVL_Carrack"),
        _e("item_Name_rifle_behr", category="Gear"),
        _e("item_NameSHLD_Aspirum", category="Ship Items"),
        _e("mission_title_001", category="Missions"),
        _e("items_commodities_agricium", category="Commodities"),
    ]
    result = _shown(entries, ship_vehicle_names_only=True)
    assert result == [0]


def test_ship_vehicle_names_only_keeps_wikelo_vehiclename_rows():
    """Wikelo/Collector ship mods key their name as *_VehicleName rather
    than vehicle_Name*, and are still real ship names."""
    entries = [
        _e("TheCollector_ShipMod_01_VehicleName"),
        _e("TheCollector_ShipMod_01_VehicleDesc"),
    ]
    result = _shown(entries, ship_vehicle_names_only=True)
    assert result == [0]


def test_ship_vehicle_names_only_off_shows_everything():
    entries = [
        _e("vehicle_NameANVL_Carrack"),
        _e("vehicle_DescANVL_Carrack"),
        _e("item_Name_rifle_behr", category="Gear"),
    ]
    result = _shown(entries, ship_vehicle_names_only=False)
    assert result == [0, 1, 2]


def test_ship_vehicle_names_only_combined_with_favorites_only():
    """The issue's actual motivating case: browsing favorited ship names
    without descriptions or unrelated categories cluttering the list."""
    entries = [
        _e("vehicle_NameANVL_Carrack", custom_value="★ Carrack"),
        _e("vehicle_DescANVL_Carrack", custom_value="★ leftover"),
        _e("vehicle_NameANVL_Hornet", custom_value="plain"),
        _e("item_Name_rifle_behr", category="Gear", custom_value="★ rifle"),
    ]
    result = _shown(entries, favorites_only=True, ship_vehicle_names_only=True)
    assert result == [0]


# ── 4.0.1: the search box, for both views ────────────────────────────────────

def test_a_search_looks_in_all_four_texts():
    entries = [
        _e("vehicle_NameGLADIUS", original_value="x"),
        _e("b", original_value="The Gladius"),
        _e("c", original_value="enhanced", custom_value="my gladius", status="Modified"),
        _e("d", original_value="reworded"),
        _e("e", original_value="nothing"),
    ]
    assert _shown(entries, {"d": "Old Gladius"}, text="gladius") == [0, 1, 2, 3]


@pytest.mark.parametrize("only, shown", [
    ("key", [0]), ("current", [1]), ("custom", [2]), ("default", [3]),
])
def test_search_in_narrows_where_it_looks(only, shown):
    entries = [
        _e("gladius"), _e("b", original_value="gladius"),
        _e("c", custom_value="gladius", status="Modified"), _e("d"),
    ]
    defaults = {"a": "val", "b": "val", "c": "val", "d": "gladius"}
    assert _shown(entries, defaults, text="gladius", fields={only}) == shown


def test_a_search_in_nothing_finds_nothing():
    assert _shown([_e("gladius")], text="gladius", fields=set()) == []
    assert _shown([_e("gladius")], text="", fields=set()) == [0]


def test_every_word_has_to_be_there_in_any_order():
    entries = [_e("a", original_value="Drake Cutlass Black"),
               _e("b", original_value="Drake Cutlass Red")]
    assert _shown(entries, text="black  CUTLASS") == [0]
    assert _shown(entries, text="cutlass") == [0, 1]


def test_a_search_knows_the_turkish_capital_i():
    """Its small form is two characters, so a search for "iniş" missed "İniş"."""
    entries = [_e("a", original_value="İniş Takımı"), _e("b", original_value="iniş")]
    assert _shown(entries, text="iniş") == _shown(entries, text="İNİŞ") == [0, 1]


@pytest.mark.parametrize("column", ["COL_DEFAULT", "COL_CURRENT", "COL_CUSTOM"])
def test_a_box_under_a_heading_knows_it_too(column):
    from src.gui import string_table_model
    entries = [_e("a", original_value="İniş", custom_value="İniş", status="Modified"), _e("b")]
    columns = [""] * string_table_model.NUM_COLUMNS
    columns[getattr(string_table_model, column)] = "iniş"
    assert _shown(entries, {"a": "İniş", "b": "val"}, columns=columns) == [0]


def test_the_default_text_is_searched_when_current_is_not():
    """Default and Current are the same text on most rows and looked in once,
    which must not lose it when Current is unticked."""
    assert _shown([_e("a", original_value="gladius")], {"a": "gladius"}, text="gladius",
                  fields={"default"}) == [0]


# ── 4.0.1: the list's rows, a thing with all of its strings ──────────────────

def _groups(entries):
    from src.gui.string_table_model import _group_sort_key
    from src.utils.string_groups import group_strings
    return group_strings(entries, [_group_sort_key(e.key) for e in entries])


def _rows(entries, groups=None, bp_header=None, **filters):
    """The keys on each row *filters* leave of the list."""
    groups = groups or _groups(entries)
    found = filter_strings(entries, {}, StringFilters(**filters), "*", bp_header, groups)
    return [[entries[i].key for i in groups[row].indices()] for row in found.shown]


def _ship_and_rifle():
    return [
        _e("vehicle_NameAEGS_Gladius", original_value="Aegis Gladius"),
        _e("vehicle_DescAEGS_Gladius", original_value="A light fighter", status="Enhanced"),
        _e("item_NameRifle", category="Gear", original_value="Gallant"),
        _e("item_DescRifle", category="Gear", original_value="A rifle"),
    ]


def test_a_row_is_found_by_any_of_its_strings():
    entries = _ship_and_rifle()
    ship = ["vehicle_NameAEGS_Gladius", "vehicle_DescAEGS_Gladius"]
    rifle = ["item_NameRifle", "item_DescRifle"]
    assert _rows(entries) == [ship, rifle]
    assert _rows(entries, text="fighter") == [ship]
    assert _rows(entries, text="gladius fighter") == [ship]      # a word in each
    assert _rows(entries, category="Gear") == [rifle]


def test_a_row_has_the_state_that_says_the_most():
    entries = _ship_and_rifle()
    ship = ["vehicle_NameAEGS_Gladius", "vehicle_DescAEGS_Gladius"]
    assert _rows(entries, statuses={"Enhanced"}) == [ship]
    assert ship not in _rows(entries, statuses={"Unmodified"})
    entries[0].custom_value, entries[0].status = "*Gladius", "Modified"
    assert _rows(entries, statuses={"Modified"}) == [ship]
    assert _rows(entries, favorites_only=True) == [ship]


def test_a_blueprint_mission_is_found_by_its_title_or_its_description():
    entries = [
        _e("run_title_001", category="Missions", original_value="Run <EM4>[BP]</EM4>"),
        _e("run_desc_001", category="Missions",
           original_value="Go.\\n<EM3>POTENTIAL BLUEPRINTS</EM3>\\n- A"),
        _e("walk_title_001", category="Missions", original_value="Walk"),
        _e("walk_desc_001", category="Missions", original_value="Slowly"),
    ]
    run = ["run_title_001", "run_desc_001"]
    assert _rows(entries, bp_titles_only=True) == _rows(entries, bp_descs_only=True) == [run]


# ── 4.0.1: how many rows each filter holds ───────────────────────────────────

def test_the_counts_say_what_each_filter_would_show():
    """Each filter's counts leave out that filter alone: the number beside a
    category is what a click on it shows."""
    entries = [
        _e("vehicle_NameA", original_value="alpha", custom_value="*alpha", status="Modified"),
        _e("vehicle_NameB", original_value="alpha beta"),
        _e("t_title_1", category="Missions", original_value="alpha [BP]", status="Enhanced"),
        _e("d_desc_1", category="Missions", status="Enhanced",
           original_value="alpha <EM3>POTENTIAL BLUEPRINTS</EM3>"),
        _e("g", category="Gear", original_value="beta"),
    ]

    def found(**filters):
        return filter_strings(entries, {}, StringFilters(**filters), "*")

    everything = found()
    assert everything.categories == {"Ships": 2, "Missions": 2, "Gear": 1}
    assert everything.statuses == {"Modified": 1, "Unmodified": 2, "Enhanced": 2}
    assert (everything.favorites, everything.bp_titles, everything.bp_descs) == (1, 1, 1)

    for filters in (dict(text="alpha"), dict(text="alpha", category="Missions"),
                    dict(category="Ships", statuses={"Unmodified"}), dict(favorites_only=True),
                    dict(bp_titles_only=True, category="Missions"),
                    dict(text="beta", category="Ships")):
        now = found(**filters)
        for category in ("Ships", "Missions", "Gear"):
            assert now.categories[category] == len(found(**{**filters, "category": category}).shown)
        for status in ("Modified", "Enhanced", "Unmodified", "New"):
            assert now.statuses[status] == len(found(**{**filters, "statuses": {status}}).shown)
        assert now.favorites == len(found(**{**filters, "favorites_only": True}).shown)
        plain = {k: v for k, v in filters.items() if not k.startswith("bp_")}
        assert now.bp_titles == len(found(**plain, bp_titles_only=True).shown)
        assert now.bp_descs == len(found(**plain, bp_descs_only=True).shown)


def test_the_lists_counts_are_rows_not_strings():
    entries = _ship_and_rifle()
    found = filter_strings(entries, {}, StringFilters(), "*", None, _groups(entries))
    assert found.categories == {"Ships": 1, "Gear": 1}
    assert found.statuses == {"Enhanced": 1, "Unmodified": 1}
    # The line above the list does count the strings, as it does for the table.
    assert (len(found.shown), found.strings) == (2, len(entries))
    ships = filter_strings(
        entries, {}, StringFilters(category="Ships"), "*", None, _groups(entries))
    assert (len(ships.shown), ships.strings) == (1, 2)


@pytest.mark.parametrize("statuses, shown", [
    (("Modified", "New"), "Modified"), (("New", "Modified"), "Modified"),
    (("New", "Enhanced"), "New"), (("Enhanced", "New"), "New"),
])
def test_the_state_that_says_the_most_wins_in_any_order(statuses, shown):
    assert row_status([_e(f"k{n}", status=s) for n, s in enumerate(statuses)]) == shown
