"""BlueprintList.picked_names: hidden rows must not be actionable.

Review finding on #374/PR #376 (Osiris, 2026-08-27): hiding a row does not
deselect it, and both the Available and Owned lists allow
ExtendedSelection. Once the search box / dropdowns started filtering the
Owned list too, a selection made before filtering could survive a filter
change with some rows now hidden -- and Remove read the selection with no
visibility check, so it could silently un-own items the user could no longer
see. Same class of silent ownership loss #372 was filed over, reached
through a filter instead of a foreign log name.

Driven on the tab's own list (4.0.1), filled and filtered as the tab does it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.gui.blueprint_tracker_widgets import BlueprintList, BlueprintRow  # noqa: E402

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _list_with(names, hidden=()) -> BlueprintList:
    lst = BlueprintList()
    lst.show_names(set(names), lambda name: BlueprintRow(name, [name, "", ""], (name,) * 3, ""),
                   lambda name: True)
    lst.selectAll()         # before the filter hides any, exactly the reported sequence
    lst.filter(lambda name: name not in hidden)
    return lst


def test_hidden_selected_rows_are_excluded(qapp):
    lst = _list_with(["Colossus", "Defiant", "Endurance"], hidden={"Defiant", "Endurance"})
    assert lst.picked_names() == ["Colossus"]


def test_all_visible_selected_rows_are_returned(qapp):
    assert _list_with(["Colossus", "Defiant"]).picked_names() == ["Colossus", "Defiant"]


def test_all_selected_hidden_returns_empty(qapp):
    """The exact shape that must not silently un-own anything: everything the
    user can currently see selected is nothing, because everything selected
    is hidden -- Remove must no-op, not act on the invisible selection."""
    lst = _list_with(["Colossus", "Defiant"], hidden={"Colossus", "Defiant"})
    assert all(row.isSelected() for row in lst.rows())
    assert lst.picked_names() == []


def test_unselected_hidden_rows_are_irrelevant(qapp):
    """A hidden row that was never selected shouldn't matter either way --
    only 'selected AND hidden' is the case being guarded against."""
    lst = _list_with(["Colossus", "Defiant"])
    lst.pick({"Colossus"})
    lst.filter(lambda name: name != "Defiant")
    assert lst.picked_names() == ["Colossus"]


def test_the_selection_comes_back_with_its_rows(qapp):
    """The selection itself is kept, so clearing the filter shows it again."""
    lst = _list_with(["Colossus", "Defiant"], hidden={"Defiant"})
    lst.filter(lambda name: True)
    assert lst.picked_names() == ["Colossus", "Defiant"]
