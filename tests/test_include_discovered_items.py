"""Include discovered items, from the tick box to the game's file (#671).

A discovered item is a string with the status New: the game's data names its
key, the game's own file (base.ini) lacks it, and the generator made a text
for it. The Config tab's Include discovered items let those into the merge, but
the writer only filled in keys base.ini has, so ticking it never changed the
file. A text the user typed for such a string never reached the game either.

strip_unwritten_new_keys is the one rule for which New strings are written. The
merge Apply and the already-applied check share, and the Config tab's Apply
Preview, all use it, so what is written, compared and counted agrees. The first
class tests the rule alone. The others drive a real MainWindow
(tests/gui_window.py) on a tmp data folder and a tmp game folder, with the real
tick box, Apply, check and preview. The writer itself is in test_ini_merger.py.
"""
from __future__ import annotations

import os
import re

import pytest
from PyQt6.QtCore import Qt

from src.gui import config_tab, main_window
from src.gui.string_table_model import COL_CUSTOM
from src.parser.ini_parser import parse_ini_file, strip_unwritten_new_keys
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]

GLOBAL, USER = AppSettings.SOURCE_GLOBAL, AppSettings.SOURCE_USER
ENHANCEMENTS = AppSettings.SOURCE_ENHANCEMENTS


class TestTheRule:
    def _strip(self, enhancements, typed=None, ticked=False, stock=None):
        sources = {
            GLOBAL: {"a": "Stock a"} if stock is None else stock,
            ENHANCEMENTS: dict(enhancements),
            USER: dict(typed or {}),
        }
        written = strip_unwritten_new_keys(sources, typed or {}, ticked)
        return written, sources

    def test_discovered_items_follow_the_tick_box(self):
        made = {"a": "Enhanced a", "new": "made up"}
        written, sources = self._strip(made)
        assert written == set()
        assert sources[ENHANCEMENTS] == {"a": "Enhanced a"}

        written, sources = self._strip(made, ticked=True)
        assert written == {"new"}
        assert sources[ENHANCEMENTS] == made

    @pytest.mark.parametrize("ticked", [False, True])
    def test_a_typed_text_is_always_written(self, ticked):
        """For a discovered item, and for a key only user.ini has, such as
        one the language loaded now lacks."""
        typed = {"a": "My a", "new": "Mine", "only_mine": "Mine too"}
        written, sources = self._strip({"new": "made up"}, typed, ticked)
        assert written == {"new", "only_mine"}
        assert sources[USER] == typed

    def test_a_text_equal_to_the_made_up_one_is_not_typed(self):
        """What the String Editor leaves when an edit is undone. user.ini does
        not keep it, so writing it would last until the next start only."""
        written, sources = self._strip({"new": "made up"}, {"new": "made up"})
        assert written == set()
        assert sources[ENHANCEMENTS] == sources[USER] == {}
        assert self._strip({"new": "made up"}, {"new": "made up"}, ticked=True)[0] == {"new"}

    def test_an_item_with_no_text_is_left_out(self):
        written, sources = self._strip({"new": "", "new_2": "made up"}, ticked=True)
        assert written == {"new_2"}
        assert "new" not in sources[ENHANCEMENTS]

    def test_a_key_the_file_has_with_other_capitals_is_left_out(self):
        """The game looks strings up whatever their capitals and keeps the
        first one it loads, so that string is not missing."""
        written, sources = self._strip({"A": "made up"}, {"A": "Mine"}, ticked=True)
        assert written == set()
        assert sources[ENHANCEMENTS] == sources[USER] == {}

    def test_two_that_differ_only_by_capitals_are_written_once(self):
        assert self._strip({"NEW": "made up", "new": "made up"}, ticked=True)[0] == {"NEW"}
        assert self._strip({"NEW": "made up"}, {"new": "Mine"}, ticked=True)[0] == {"new"}

    def test_with_no_stock_source_only_typed_texts_are_left(self):
        """Nothing can be told to be discovered then: every enhancement would
        look like it."""
        written, sources = self._strip({"a": "Enhanced a"}, {"b": "Mine"}, ticked=True, stock={})
        assert written == {"b"}
        assert sources[ENHANCEMENTS] == {}


# ── The real window ─────────────────────────────────────────────────────────

SHIP = "vehicle_DescAAA_Stock"
NEW_SHIP = "vehicle_DescBBB_New"
NEW_JOURNAL = "Journal_CCC_New_Content"
# No line break after the last line, as the German and Turkish files end.
BASE = f"; the game's own file\n{SHIP}=Stock ship\nui_Ready=Ready"
MADE_UP = {NEW_SHIP: "bbb new\\nCrew: 2", NEW_JOURNAL: "A made up journal"}
GENERATED = {SHIP: "Stock ship\\n\\nSCM: 100 m/s", **MADE_UP}


class _Box:
    """QMessageBox stand-in: Yes to every question, each text kept."""

    class StandardButton:
        Yes, No = 1, 2

    shown: list = []

    @classmethod
    def question(cls, _parent, _title, text, *_args, **_kwargs):
        cls.shown.append(text)
        return cls.StandardButton.Yes

    warning = question
    information = question
    critical = question


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors):
    """A real MainWindow with a game folder of its own, its boxes answered. A
    slot that raises (the tick box's signal) fails the test (slot_errors)."""
    (tmp_path / "sc" / "LIVE").mkdir(parents=True)
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(main_window, "QMessageBox", _Box)
    monkeypatch.setattr(config_tab, "QMessageBox", _Box)
    _Box.shown = []
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _seed(language: str = "english") -> None:
    """The language's base.ini and an empty user.ini, with the sources on them."""
    AppSettings.set_selected_language(language)
    base = AppSettings.get_base_ini_path(language)
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_bytes(BASE.encode("utf-8"))
    AppSettings.set_source_path(GLOBAL, str(base))
    user_ini = AppSettings.get_user_ini_path()
    user_ini.parent.mkdir(parents=True, exist_ok=True)
    user_ini.write_text("", encoding="utf-8")
    AppSettings.set_source_path(USER, str(user_ini))


def _generate(language: str = "english", strings=GENERATED) -> None:
    """What a generation leaves beside that language's base.ini."""
    folder = AppSettings.get_enhancements_dir(language)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / AppSettings.ENHANCEMENTS_FILES["ship_descs"]).write_text(
        "".join(f"{key}={text}\n" for key, text in strings.items()), encoding="utf-8")


def _tick(window, on: bool) -> None:
    window.config_tab.include_new_cb.setChecked(on)


def _type(window, key: str, text: str) -> None:
    """Type *text* into the key's Custom cell, as the table's editor does."""
    row = next(r for r in range(window._model.rowCount())
               if window.entries[window._entry_index_for_row(r)].key == key)
    assert window._model.setData(
        window._model.index(row, COL_CUSTOM), text, Qt.ItemDataRole.EditRole) is True


def _apply(window) -> bytes:
    """Apply Enhancements for real. Returns the bytes in the game's folder."""
    assert window.apply_to_game() is True, _Box.shown
    return AppSettings.get_global_ini_path().read_bytes()


def _button_is_green(window) -> bool:
    """Once no already-applied check runs or waits, as in the running app. A
    green Apply is a disabled one."""
    assert pump_until(lambda: window._applied_state_worker is None)
    return not window.apply_btn.isEnabled()


def _reads_as_applied(window) -> bool:
    """What the check says now, on its real thread."""
    window._refresh_apply_dirty_after_reload()
    return _button_is_green(window)


def _lines(data: bytes) -> list:
    return data.decode("utf-8-sig").split(os.linesep)


class TestTheTickBoxReachesTheGame:
    @pytest.mark.parametrize("language, folder", [
        ("english", "english"), ("german", "german_(germany)"),
    ])
    def test_ticked_adds_each_item_once_and_unticked_takes_them_out(
            self, window, tmp_path, language, folder):
        _seed(language)
        _generate(language)
        window.perform_merge_and_reload()
        assert {e.key for e in window.entries if e.status == "New"} == set(MADE_UP)

        without = _apply(window)
        assert (tmp_path / "sc/LIVE/data/Localization" / folder / "global.ini").exists()
        assert _lines(without) == [
            "; the game's own file", f"{SHIP}={GENERATED[SHIP]}", "ui_Ready=Ready"]
        assert _reads_as_applied(window)

        _tick(window, True)
        assert window.apply_btn.isEnabled() is True
        assert not _reads_as_applied(window)
        ticked = _apply(window)

        # What was there is there unchanged, and the new lines follow it.
        assert ticked.startswith(without + os.linesep.encode())
        added = _lines(ticked[len(without):])[1:]
        assert added[1:] == [f"{NEW_SHIP}={MADE_UP[NEW_SHIP]}", ""]
        assert added[0].startswith(f"{NEW_JOURNAL}={MADE_UP[NEW_JOURNAL]}\\n\\n[Edited with")
        assert _reads_as_applied(window)

        _tick(window, False)
        assert not _reads_as_applied(window)
        assert _apply(window) == without
        assert _reads_as_applied(window)

    @pytest.mark.parametrize("ticked", [False, True])
    def test_your_own_text_is_written_either_way(self, window, ticked):
        _seed()
        _generate()
        window.perform_merge_and_reload()
        _tick(window, ticked)
        _type(window, NEW_SHIP, "My own words")

        data = _apply(window)

        assert _lines(data).count(f"{NEW_SHIP}=My own words") == 1
        assert MADE_UP[NEW_SHIP] not in data.decode("utf-8-sig")
        assert (NEW_JOURNAL in data.decode("utf-8-sig")) is ticked
        assert _reads_as_applied(window)
        window.perform_merge_and_reload()  # and it comes back from user.ini
        assert _button_is_green(window)

    def test_an_undone_edit_is_not_your_own_text(self, window):
        _seed()
        _generate()
        window.perform_merge_and_reload()
        without = _apply(window)
        _type(window, NEW_SHIP, "x")
        _type(window, NEW_SHIP, MADE_UP[NEW_SHIP])
        assert _apply(window) == without

    @pytest.mark.parametrize("ticked", [False, True])
    def test_simple_mode_applies_before_the_table_knows_them(self, window, ticked):
        """Simple mode generates, applies and only then reloads, so on a first
        run the table holds no discovered item. The box still decides."""
        _seed()
        window.perform_merge_and_reload()
        _tick(window, ticked)
        _generate()
        assert not any(e.status == "New" for e in window.entries)

        keys = parse_ini_file(AppSettings.get_global_ini_path()) if _apply(window) else {}

        assert set(MADE_UP) <= set(keys) if ticked else not set(MADE_UP) & set(keys)
        window.perform_merge_and_reload()
        assert _button_is_green(window)


class TestTheApplyButton:
    def test_ticking_lights_a_green_one_at_once(self, window, monkeypatch):
        """A green Apply is disabled, so without this the box could be ticked
        but not applied."""
        _seed()
        _generate()
        window.perform_merge_and_reload()
        _apply(window)
        assert window.apply_btn.isEnabled() is False
        checks = []
        monkeypatch.setattr(window, "_refresh_apply_dirty_after_reload",
                            lambda: checks.append("check"))
        window._initial_load_done = True

        _tick(window, True)

        assert AppSettings.get_include_new_lines() is True
        assert window.apply_btn.isEnabled() is True
        assert window._session_has_unapplied_edit is True, "closing offers Apply Now"
        assert checks == ["check"]

    def test_with_nothing_discovered_it_turns_green_again(self, window):
        _seed()
        _generate(strings={SHIP: GENERATED[SHIP]})
        window.perform_merge_and_reload()
        _apply(window)
        window._initial_load_done = True

        _tick(window, True)
        assert window.apply_btn.isEnabled() is True

        assert _button_is_green(window)
        assert window._session_has_unapplied_edit is False

    def test_with_nothing_loaded_nothing_is_checked(self, window, monkeypatch):
        checks = []
        monkeypatch.setattr(window, "_refresh_apply_dirty_after_reload",
                            lambda: checks.append("check"))
        window._initial_load_done = True
        assert not window.entries

        _tick(window, True)

        assert checks == []
        assert window._session_has_unapplied_edit is False


class TestTheCountsSayWhatIsWritten:
    @pytest.mark.parametrize("ticked, typed", [
        (False, False), (True, False), (False, True), (True, True),
    ])
    def test_the_success_box_and_the_preview_match_the_file(self, window, ticked, typed):
        _seed()
        _generate()
        window.perform_merge_and_reload()
        _tick(window, ticked)
        if typed:
            _type(window, NEW_SHIP, "My own words")

        written = parse_ini_file(AppSettings.get_global_ini_path()) if _apply(window) else {}
        success = _Box.shown[-1]
        window.config_tab._on_preview_clicked()
        preview = _Box.shown[-1]

        enhanced = len(set(written) & set(GENERATED))
        assert enhanced == (3 if ticked else 2 if typed else 1)
        assert f"enhancements ({enhanced} total)" in success
        assert f"User edits: {int(typed)}" in success
        assert f"Smart Citizen Enhancements ({enhanced} keys total)" in preview
        assert f"Total Keys: {len(written)}\n" in preview
        statuses = {name: int(n) for name, n in re.findall(r"^  (\w+): (\d+)$", preview, re.M)}
        assert sum(statuses.values()) == len(written)
        # A New row with a text of the user's own reads Modified.
        assert statuses.get("New", 0) == (2 - typed if ticked else 0)

    @pytest.mark.parametrize("enhancements, editor", [
        (False, True), (True, False), (False, False),
    ])
    def test_neither_counts_what_a_feature_switch_keeps_out(self, window, enhancements, editor):
        _seed()
        _generate()
        window.perform_merge_and_reload()
        _type(window, "ui_Ready", "My own words")
        _type(window, NEW_SHIP, "My own words")
        ticks = window.config_tab.features_box.ticks
        ticks[AppSettings.FEATURE_ENHANCEMENTS].setChecked(enhancements)
        ticks[AppSettings.FEATURE_STRING_EDITOR].setChecked(editor)

        written = parse_ini_file(AppSettings.get_global_ini_path()) if _apply(window) else {}
        success = _Box.shown[-1]
        status = window.statusBar().currentMessage()
        window.config_tab._on_preview_clicked()
        preview = _Box.shown[-1]

        assert (written[SHIP] != "Stock ship") is enhancements
        assert (written["ui_Ready"] == "My own words") is editor
        assert f"User edits: {2 if editor else 0}\n" in success
        assert f"{2 if editor else 0} user edits" in status
        rows = dict(re.findall(r"^  \d\. (.+?) \((\d+) keys", preview, re.M))
        assert rows.get("Smart Citizen Enhancements") == (
            str(1 + editor) if enhancements else None)
        assert rows.get("User") == ("2" if editor else None)
        assert f"Total Keys: {len(written)}\n" in preview
        statuses = {name: int(n) for name, n in re.findall(r"^  (\w+): (\d+)$", preview, re.M)}
        assert statuses.get("Enhanced", 0) == enhancements
        assert sum(statuses.values()) == len(written)
