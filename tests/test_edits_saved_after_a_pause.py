"""The String Editor's edits are saved to user.ini a moment after the last one.

Help says an edit is saved automatically on every change, and the tour that
changes are autosaved, but only Apply and a normal close wrote them, so a crash
or a kill lost every edit made since. A close also lost a reset of every edit:
a table with no edits was taken for one that could not read user.ini. The
window tests build a real MainWindow (tests/gui_window.py) on a tmp data
folder.
"""
from __future__ import annotations

import logging
import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from src.gui.string_table_model import COL_CUSTOM, COL_KEY, COL_ORDER
from src.parser.ini_parser import parse_ini_file
from src.utils import user_ini_manager
from src.utils.settings import AppSettings
from src.utils.user_ini_manager import list_user_ini_backups
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]

GLADIUS, CUTLASS = "vehicle_NameAEGS_Gladius", "vehicle_NameDRAK_Cutlass"
SHIELD = "item_NameSHLD_GODI_S01_Sukoran"
BASE = {GLADIUS: "Aegis Gladius", CUTLASS: "Drake Cutlass", SHIELD: "Sukoran"}
USER = {CUTLASS: "*02-Cutlass"}


def _write(values, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, english_ui):
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    _write(BASE, AppSettings.get_base_ini_path())
    _write(USER, AppSettings.get_user_ini_path())
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(AppSettings.get_base_ini_path()))
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(AppSettings.get_user_ini_path()))
    win.tabs.setCurrentIndex(win._strings_tab_index)
    win.perform_merge_and_reload()
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _idx(window, key):
    return next(i for i, e in enumerate(window.entries) if e.key == key)


def _row(window, key):
    return window._model.source_row_for_entry_index(_idx(window, key))


def _saved():
    return parse_ini_file(AppSettings.get_user_ini_path(), strip_values=False)


def _type(window, key, text, column=COL_CUSTOM):
    """Edit a cell of *key*'s row, as Enter in it does."""
    index = window._model.index(_row(window, key), column)
    assert window._model.setData(index, text, Qt.ItemDataRole.EditRole)


def _wait_is_over(window):
    assert window._edits_timer.isActive()
    window._edits_timer.stop()
    window._edits_timer.timeout.emit()


def test_an_edit_is_saved_a_moment_after_it(window):
    started = time.monotonic()
    _type(window, SHIELD, "My shield")
    assert SHIELD not in _saved()
    assert pump_until(lambda: SHIELD in _saved())
    assert time.monotonic() - started >= 1.4      # once the typing has stopped
    assert _saved() == {**USER, SHIELD: "My shield"}
    assert window._snapshot_pending_user_edits() == {}


def _dock(window, key, text):
    """Type *text* in the editor beside the list, with *key*'s row picked."""
    idx = next(i for i, e in enumerate(window.entries) if e.key == key)
    row = window._list_model.row_of_entry(idx)
    window.string_list.setCurrentIndex(window._list_model.index(row, 0))
    window.string_editor.text.setPlainText(text)


@pytest.mark.parametrize("how, key, saved", [
    ("cell", SHIELD, "My shield"),
    ("number", GLADIUS, "05-Aegis Gladius"),
    ("star", GLADIUS, "*Aegis Gladius"),
    ("editor", SHIELD, "From the editor"),
    ("reset", CUTLASS, None),
])
def test_each_way_of_editing_is_saved(window, how, key, saved):
    if how == "cell":
        _type(window, key, saved)
    elif how == "number":
        _type(window, key, "5", COL_ORDER)
    elif how == "star":
        window.toggle_favorite(_row(window, key))
    elif how == "editor":
        _dock(window, key, saved)
    else:
        window.reset_to_original(_row(window, key))
    _wait_is_over(window)
    assert _saved().get(key) == saved


def test_a_change_no_row_shows_is_saved_too(window):
    """Smart Sync can change any string, whatever the filters show."""
    window._on_string_view_picked(AppSettings.STRING_VIEW_TABLE)
    window.filter_header._filters[COL_KEY].setText("gladius")
    window.apply_filters()
    assert _row(window, SHIELD) is None
    window._take_synced_user_ini({}, {SHIELD: "From another PC"})
    assert window._edits_timer.isActive()


def test_a_stretch_of_edits_keeps_one_backup_of_what_was_there_before(window):
    for name in ("One", "Two", "Three"):
        _type(window, SHIELD, name)
        _wait_is_over(window)
    backups = list_user_ini_backups(AppSettings.get_user_ini_path())
    assert [parse_ini_file(b) for b in backups] == [USER]
    window.perform_merge_and_reload()           # the next stretch
    _type(window, SHIELD, "Four")
    _wait_is_over(window)
    assert len(list_user_ini_backups(AppSettings.get_user_ini_path())) == 2


def test_nothing_is_saved_while_a_box_is_open_or_a_load_runs(window, monkeypatch):
    _type(window, SHIELD, "My shield")
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: window))
    _wait_is_over(window)
    assert SHIELD not in _saved() and window._edits_timer.isActive()     # later, then
    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: None))
    monkeypatch.setattr(window, "_loader_worker", object())
    _wait_is_over(window)
    assert SHIELD not in _saved() and window._edits_timer.isActive()
    monkeypatch.setattr(window, "_loader_worker", None)
    _wait_is_over(window)
    assert _saved()[SHIELD] == "My shield"


def test_nothing_is_saved_to_another_channels_user_ini(window, tmp_path):
    """Between a channel switch and its load the table still has the old
    channel's strings."""
    _type(window, SHIELD, "My shield")
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(tmp_path / "PTU" / "user.ini"))
    _wait_is_over(window)
    assert SHIELD not in _saved() and not window._edits_timer.isActive()


def test_a_reset_of_the_last_edit_is_saved_too(window):
    """It was back at the next start: a table with no edits was taken for one
    that could not read user.ini."""
    was = _saved()
    window.reset_to_original(_row(window, CUTLASS))
    _wait_is_over(window)
    assert _saved() == {}
    # What they were is in a snapshot.
    (snapshot,) = list_user_ini_backups(AppSettings.get_user_ini_path())
    assert parse_ini_file(snapshot, strip_values=False) == was
    window.perform_merge_and_reload()
    assert [e.key for e in window.entries if e.custom_value] == []


def test_closing_at_once_saves_it_as_well(window, monkeypatch):
    window.reset_to_original(_row(window, CUTLASS))
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    window.close()
    assert _saved() == {}


@pytest.mark.parametrize("how", ["pause", "close"])
def test_edits_that_were_never_read_are_not_wiped(window, monkeypatch, how):
    """The table holds none of user.ini's edits and has no record of reading
    any: 1.3.0 wrote that over the file."""
    before = AppSettings.get_user_ini_path().read_bytes()
    for entry in window.entries:
        entry.custom_value = ""
    window._remember_saved_overrides([])
    _type(window, SHIELD, BASE[SHIELD])         # no edit either: the stock text
    if how == "pause":
        _wait_is_over(window)
    else:
        monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
        window.close()
    assert AppSettings.get_user_ini_path().read_bytes() == before


def test_closing_leaves_edits_that_match_the_game_alone(window, monkeypatch):
    """An edit the same as the stock text is not written by a save, and a close
    with nothing changed is no reason to drop it."""
    user = AppSettings.get_user_ini_path()
    user.write_text(f"{SHIELD}={BASE[SHIELD]}\n", encoding="utf-8")
    window.perform_merge_and_reload()
    assert window.entries[_idx(window, SHIELD)].custom_value == BASE[SHIELD]
    monkeypatch.setattr(window, "_session_has_unapplied_edit", False)
    window.close()
    assert user.read_text(encoding="utf-8") == f"{SHIELD}={BASE[SHIELD]}\n"


@pytest.mark.parametrize("why", ["closing", "import", "nothing new"])
def test_when_there_is_nothing_to_save(window, monkeypatch, why):
    _type(window, SHIELD, "My shield")
    if why == "closing":
        monkeypatch.setattr(window, "_close_committed", True)
    elif why == "import":
        monkeypatch.setattr(window, "_suppress_user_ini_autosave", True)
    else:
        _type(window, SHIELD, "")               # back as it was
    before = AppSettings.get_user_ini_path().read_bytes()
    _wait_is_over(window)
    assert AppSettings.get_user_ini_path().read_bytes() == before
    assert list_user_ini_backups(AppSettings.get_user_ini_path()) == []
    assert not window._edits_timer.isActive()


def test_a_save_that_fails_leaves_the_edits_to_the_next_one(window, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError("the drive is gone")

    _type(window, SHIELD, "My shield")
    with monkeypatch.context() as patch:
        patch.setattr(user_ini_manager, "write_user_ini_text", refuse)
        logging.getLogger().removeHandler(window._error_dialog_handler)
        _wait_is_over(window)
    assert window._snapshot_pending_user_edits() == {SHIELD: "My shield"}
    window._edits_timer.start()
    _wait_is_over(window)
    assert _saved()[SHIELD] == "My shield"
