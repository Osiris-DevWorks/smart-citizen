"""Detached SCO drawer tabs and their saved layouts, without Qt (#631,
``src/utils/sco_layouts.py``): reading back what was saved, never raising on
junk, the layout list's edits and the two arrangements."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.utils import sco_layouts as sl  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402

pytestmark = [pytest.mark.unit]

KNOWN = {"blueprints", "minerals", "order"}


def test_the_detached_state_reads_back_as_it_was_saved():
    state = sl.DetachedTabs({"minerals": (10, 20, 300, 400), "order": (-1900, 0, 500, 800)},
                            sl.ARRANGE_TILE, "\\\\.\\DISPLAY2")
    assert sl.parse_detached(sl.dump_detached(state), KNOWN) == state


def test_full_screen_tabs_read_back_and_junk_in_them_is_left_out():
    state = sl.DetachedTabs({"minerals": (1, 2, 3, 4), "order": (5, 6, 7, 8)},
                            full={"order"})
    assert sl.parse_detached(sl.dump_detached(state), KNOWN) == state
    assert "full" not in sl.DetachedTabs({"minerals": (1, 2, 3, 4)}).to_dict()
    raw = ('{"tabs": {"minerals": [1, 2, 3, 4]},'
           ' "full": ["minerals", "order", "gone", 5]}')     # order is not out
    assert sl.parse_detached(raw, KNOWN).full == {"minerals"}
    assert sl.parse_detached('{"tabs": {"minerals": [1, 2, 3, 4]}, "full": "minerals"}',
                             KNOWN).full == set()


@pytest.mark.parametrize("raw", ["", "not json", "[]", "3", '{"tabs": 5}',
                                 '{"tabs": {"minerals": [1, 2, 0, 4]}}',
                                 '{"tabs": {"minerals": [1, 2, "a", 4]}}',
                                 '{"tabs": {"minerals": [1, 2, 3]}}'])
def test_junk_reads_as_no_detached_tabs(raw):
    assert sl.parse_detached(raw, KNOWN) == sl.DetachedTabs()


def test_a_section_a_later_version_dropped_and_a_bad_arrangement_are_left_out():
    raw = ('{"tabs": {"minerals": [1, 2, 3, 4], "gone": [1, 2, 3, 4]},'
           ' "arrangement": "spiral", "screen": 7}')
    state = sl.parse_detached(raw, KNOWN)
    assert state == sl.DetachedTabs({"minerals": (1, 2, 3, 4)}, sl.ARRANGE_FREE, "")


def test_layout_names_are_trimmed_and_cut():
    assert sl.layout_name("  Trading   run ") == "Trading run"
    assert sl.layout_name("") == "" and sl.layout_name(None) == ""
    assert len(sl.layout_name("x" * 100)) == sl.LAYOUT_NAME_MAX


def test_layouts_keep_their_order_and_skip_junk_and_repeats():
    a = sl.TabLayout("Trading", sl.DetachedTabs({"order": (1, 2, 3, 4)}))
    b = sl.TabLayout("Mining", sl.DetachedTabs())
    raw = sl.dump_layouts([a, b])
    assert sl.parse_layouts(raw, KNOWN) == [a, b]
    junk = ('[{"name": "Mining", "state": {}}, {"name": "mining", "state": {}}, 5,'
            ' {"name": "  ", "state": {}}, {"state": {}}]')
    assert [layout.name for layout in sl.parse_layouts(junk, KNOWN)] == ["Mining"]
    assert sl.parse_layouts("{}", KNOWN) == [] and sl.parse_layouts("nope", KNOWN) == []


def test_saving_renaming_and_deleting_layouts():
    a = sl.TabLayout("Trading", sl.DetachedTabs())
    b = sl.TabLayout("Mining", sl.DetachedTabs({"order": (1, 2, 3, 4)}))
    layouts = sl.with_layout([a], b)
    assert [x.name for x in layouts] == ["Trading", "Mining"]
    # Saved again under the same name, any case: in its old place.
    c = sl.TabLayout("TRADING", sl.DetachedTabs({"minerals": (5, 6, 7, 8)}))
    layouts = sl.with_layout(layouts, c)
    assert layouts == [c, b]
    assert sl.find_layout(layouts, " trading ") is c
    renamed = sl.renamed_layout(layouts, "mining", "Salvage")
    assert [x.name for x in renamed] == ["TRADING", "Salvage"]
    assert renamed[1].state == b.state
    # Renamed onto another layout's name: that one is replaced.
    assert [x.name for x in sl.renamed_layout(layouts, "Mining", "trading")] == ["trading"]
    assert sl.renamed_layout(layouts, "nope", "x") == layouts
    assert sl.without_layout(layouts, "MINING") == [c]


def test_tile_fills_the_area_in_an_even_grid():
    rects = sl.tile_rects((0, 0, 1000, 600), 3, 10)
    # Two columns, two rows.
    assert rects == [(10, 10, 485, 285), (505, 10, 485, 285), (10, 305, 485, 285)]
    assert sl.tile_rects((0, 0, 1000, 600), 0, 10) == []
    one = sl.tile_rects((100, 50, 800, 400), 1, 8)
    assert one == [(108, 58, 784, 384)]


@pytest.mark.parametrize("side,left", [("left", 8), ("right", 1000 - 8 - 300)])
def test_single_column_stacks_down_one_edge(side, left):
    rects = sl.column_rects((0, 0, 1000, 600), 2, 300, 8, side)
    assert [r[0] for r in rects] == [left, left]
    assert rects[0][1] == 8 and rects[1][1] == 8 + rects[0][3] + 8
    assert all(r[2] == 300 for r in rects)
    # Never wider than the area.
    assert sl.column_rects((0, 0, 200, 600), 1, 300, 8, side)[0][2] == 184


def test_the_layouts_and_window_places_stay_on_this_pc():
    for key in (AppSettings.SCO_DETACHED_TABS, AppSettings.SCO_TAB_LAYOUTS,
                AppSettings.SCO_ARRANGE_SCREEN, AppSettings.SCO_ARRANGE_MODE,
                AppSettings.SCO_DRAWER_SCREEN):
        assert key in AppSettings.PROFILE_EXCLUDE_KEYS


def test_the_settings_read_back(tmp_profile):
    assert AppSettings.get_sco_detached_tabs() == "" and AppSettings.get_sco_tab_layouts() == ""
    AppSettings.set_sco_detached_tabs('{"tabs": {}}')
    AppSettings.set_sco_tab_layouts("[]")
    assert AppSettings.get_sco_detached_tabs() == '{"tabs": {}}'
    assert AppSettings.get_sco_tab_layouts() == "[]"
    assert AppSettings.get_sco_arrange_mode() == "tile"
    AppSettings.set_sco_arrange_mode("column")
    assert AppSettings.get_sco_arrange_mode() == "column"
    AppSettings.set_sco_arrange_mode("spiral")
    assert AppSettings.get_sco_arrange_mode() == "tile"
    AppSettings.set_sco_arrange_screen("DISPLAY2")
    assert AppSettings.get_sco_arrange_screen() == "DISPLAY2"


@pytest.mark.parametrize("value, rect", [
    ([0, 0, 1, 1], (0, 0, 1, 1)),
    ([0, 0, 0, 10], None),
    ([0, 0, 10, 0], None),
    ([0, 0, sl.LARGEST_PX, 10], (0, 0, sl.LARGEST_PX, 10)),
    ([0, 0, sl.LARGEST_PX + 1, 10], None),
])
def test_a_window_needs_some_size_and_no_more_than_the_largest(value, rect):
    assert sl._rect(value) == rect
