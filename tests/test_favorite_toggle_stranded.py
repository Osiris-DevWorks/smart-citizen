"""#330 follow-up: toggle_favorite's removal path for stranded favorites.

#329/#330 restricted favoriting to ship/vehicle NAME rows, but favorites made
on description rows by older builds keep the prefix on custom_value (still
applied to the game text) while losing the star click and the context-menu
affordance. toggle_favorite now sheds a stranded prefix from any row; adding
stays name-row only. Driven on a lightweight stub self (no QApplication),
same pattern as test_ui_mode's _apply_ui_mode tests.
"""
import pytest

from src.gui.main_window import MainWindow
from src.models.string_model import StringEntry, is_favoritable_ship
from src.utils.settings import AppSettings

pytestmark = pytest.mark.unit


def _entry(key, category="Ships", original="v", custom=""):
    return StringEntry(
        key=key,
        source_file="global",
        category=category,
        original_value=original,
        custom_value=custom,
        status="Modified" if custom else "Unmodified",
    )


class _ModelStub:
    def __init__(self):
        self.changed = []

    def notify_entry_changed(self, idx):
        self.changed.append(idx)


class _Stub:
    """Carries just what toggle_favorite touches."""

    _set_custom_value = MainWindow._set_custom_value
    _fleet, _fleet_with = MainWindow._fleet, MainWindow._fleet_with
    _take_fleet = MainWindow._take_fleet
    _has_stray_star = staticmethod(MainWindow._has_stray_star)

    def __init__(self, entries):
        self.entries = entries
        # The stock base source the rows come from: a cleared row's status
        # is read against it (status_without_override).
        self.default_values = {e.key: e.original_value for e in entries}
        self._model = _ModelStub()
        self._ship_rows = {e.key: i for i, e in enumerate(entries) if is_favoritable_ship(e)}

    def _show_fleet(self):
        pass

    def toggle(self, entry_idx=0):
        MainWindow.toggle_favorite(self, entry_idx)


@pytest.fixture(autouse=True)
def star_prefix(monkeypatch):
    for name, value in (("get_favorite_prefix", "*"), ("get_ship_markers", "*"),
                        ("get_asop_style", ""), ("get_asop_ships", set())):
        monkeypatch.setattr(AppSettings, name, staticmethod(lambda value=value: value))


def test_stranded_description_prefix_is_removable():
    stub = _Stub([_entry("vehicle_DescANVL_Carrack", original="Lore", custom="*Lore")])
    stub.toggle()
    assert stub.entries[0].custom_value == ""
    assert stub.entries[0].status == "Unmodified"
    assert stub._model.changed == [0]


def test_stranded_removal_keeps_a_real_custom_edit():
    stub = _Stub(
        [_entry("vehicle_DescANVL_Carrack", original="Stock", custom="*My lore")]
    )
    stub.toggle()
    assert stub.entries[0].custom_value == "My lore"
    assert stub.entries[0].status == "Modified"


def test_stranded_removal_works_outside_the_ships_category():
    stub = _Stub(
        [_entry("item_NameSHLD_Aspirum", category="Components", original="Aspirum", custom="*Aspirum")]
    )
    stub.toggle()
    assert stub.entries[0].custom_value == ""


def test_description_without_prefix_cannot_be_favorited():
    stub = _Stub([_entry("vehicle_DescANVL_Carrack", original="Lore")])
    stub.toggle()
    assert stub.entries[0].custom_value == ""
    assert stub._model.changed == []


def test_name_row_add_and_remove_still_work():
    stub = _Stub([_entry("vehicle_NameANVL_Carrack", original="Carrack")])
    stub.toggle()
    assert stub.entries[0].custom_value == "*Carrack"
    assert stub.entries[0].status == "Modified"
    stub.toggle()
    assert stub.entries[0].custom_value == ""
    assert stub.entries[0].status == "Unmodified"


def test_removing_a_favourite_from_an_enhanced_name_reads_enhanced():
    """The row's value comes from the enhancements, so with the favourite
    gone it reads as a load would show it, not Unmodified (#531)."""
    entry = _entry("vehicle_NameANVL_Carrack", original="Carrack [S3]", custom="*Carrack [S3]")
    entry.source_file = AppSettings.SOURCE_ENHANCEMENTS
    stub = _Stub([entry])
    stub.toggle()
    assert stub.entries[0].custom_value == ""
    assert stub.entries[0].status == "Enhanced"


def test_empty_prefix_never_touches_non_name_rows(monkeypatch):
    """startswith('') is True for everything; the stranded path must not turn
    that degenerate prefix into a value-clearing no-op on description rows."""
    monkeypatch.setattr(AppSettings, "get_favorite_prefix", staticmethod(lambda: ""))
    stub = _Stub([_entry("vehicle_DescANVL_Carrack", original="Lore", custom="Lore")])
    stub.toggle()
    assert stub.entries[0].custom_value == "Lore"
    assert stub._model.changed == []


@pytest.mark.parametrize("text, left", [("3Lore", ""), ("300 years old", "300 years old")])
def test_a_digit_as_the_prefix_is_told_from_a_text(monkeypatch, text, left):
    monkeypatch.setattr(AppSettings, "get_favorite_prefix", staticmethod(lambda: "3"))
    stub = _Stub([_entry("vehicle_DescANVL_Carrack", original="Lore", custom=text)])
    stub.toggle()
    assert stub.entries[0].custom_value == left


def test_an_entry_that_is_gone_is_a_noop():
    stub = _Stub([])
    stub.toggle(5)
    assert stub._model.changed == []
