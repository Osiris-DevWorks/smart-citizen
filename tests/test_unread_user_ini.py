"""A load that could not read user.ini never saves over it (#700).

user.ini held open by another program for a moment (OneDrive, a backup tool,
an antivirus scan) was read as empty, with only a WARNING: parse_ini_file
reads a file it cannot open as {}. On the first load nothing recorded what
user.ini held yet (#531), so the table looked like one with no edits, and the
next save wrote the table's edits alone over the file: Apply at once, even
with no edit made (an empty user.ini, Simple mode's Apply included), and a
close after an edit. #692's save after a pause did it a moment after the edit.

The load now says when it could not read the file (``read_user_ini`` raises,
``load_sources_from_settings(unread=...)`` collects an ``UnreadUserIni``,
FileLoaderWorker hands it on), and while the table holds no edit read from
that user.ini (``MainWindow._user_ini_unread``) nothing is saved over it:
Apply shows the user.ini Could Not Be Read box and stops, a close saves
nothing, Smart Sync's edits from another PC wait in the file, and the record
(#531) stays off that file, so #692's save after a pause, which saves only to
the user.ini the table was read from, never starts. The same box tells the
user once the load is over. A later load that reads the file ends it, with
the edits made meanwhile put back on top, and so do Restore user.ini and
Reset user.ini, which leave the table holding what the file holds.

A real MainWindow (tests/gui_window.py) on a tmp data folder. user.ini is
held for real, opened with no sharing as another program can, and let go
before the save, as OneDrive does a moment later.
"""
from __future__ import annotations

import ctypes
import json
import logging
import sys
import threading
from ctypes import wintypes
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication

from src.gui import main_window
from src.gui.string_table_model import COL_CUSTOM
from src.gui.workers import FileLoaderWorker
from src.parser.ini_parser import load_sources_from_settings, read_user_ini
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.user_ini_manager import backup_user_ini
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [
    pytest.mark.unit, pytest.mark.regression,
    pytest.mark.skipif(sys.platform != "win32", reason="holds a file the Windows way"),
]

REPO = Path(__file__).resolve().parent.parent
BASE = "k_one=Stock one\nk_two=Stock two\n"
SAVED = "k_one=Mine\nk_two=Also mine\n"
TITLE_KEY = "dialogs.user_ini_unread_title"
BODY_KEY = "dialogs.user_ini_unread_body"


def _hold(path: Path):
    """Open *path* with no sharing at all, as another program can, and
    return the release."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    generic_read, open_existing, attribute_normal = 0x80000000, 3, 0x80
    handle = k32.CreateFileW(str(path), generic_read, 0, None, open_existing,
                             attribute_normal, None)
    assert handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
    released = threading.Lock()

    def release():
        if released.acquire(blocking=False):
            k32.CloseHandle(handle)

    return release


def _reason_while_held(path: Path) -> str:
    """Windows' own reason for a read of *path* that another program holds,
    in this PC's Windows language, as the box shows it."""
    release = _hold(path)
    try:
        with pytest.raises(PermissionError) as error:
            path.read_bytes()
    finally:
        release()
    return error.value.strerror


def _seed(user_text: str) -> Path:
    """This channel's base.ini and user.ini, with the sources pointed at them."""
    base = AppSettings.get_base_ini_path()
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text(BASE, encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
    user_ini = AppSettings.get_user_ini_path()
    user_ini.parent.mkdir(parents=True, exist_ok=True)
    user_ini.write_text(user_text, encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(user_ini))
    return user_ini


def _load(window):
    """A load as the window starts one: the real FileLoaderWorker's work,
    run here rather than on its thread, into the real slots."""
    worker = FileLoaderWorker(language_tables=window._language_name_tables)
    worker.finished.connect(window._on_loading_finished)
    worker.error.connect(window._on_loading_error)
    worker.run()


def _load_while_held(window, user_ini: Path, load: str) -> None:
    """A load while another program holds user.ini, which lets go of it
    straight after, before anything is saved."""
    release = _hold(user_ini)
    try:
        if load == "startup":
            _load(window)
        else:
            window.perform_merge_and_reload()
    finally:
        release()


def _entry(window, key):
    return next(e for e in window.entries if e.key == key)


def _edit(window, key, text):
    """Type *text* into the key's Custom cell, as the table's editor does."""
    row = next(r for r in range(window._model.rowCount())
               if window.entries[window._entry_index_for_row(r)].key == key)
    index = window._model.index(row, COL_CUSTOM)
    assert window._model.setData(index, text, Qt.ItemDataRole.EditRole) is True


def _box_texts(user_ini: Path, reason: str):
    return (tr(TITLE_KEY), tr(BODY_KEY, path=str(user_ini), reason=reason))


@pytest.fixture
def boxes(monkeypatch):
    """Every box the window opens, as (title, text). A question is answered
    Yes, and closeEvent's unapplied-changes prompt is left with Exit Without
    Applying."""
    shown = []

    class Box:
        class StandardButton:
            Yes, No, Cancel = 1, 2, 3

        class Icon:
            Information = Warning = 1

        class ButtonRole:
            AcceptRole = RejectRole = DestructiveRole = 1

        def __init__(self, _parent=None):
            self.buttons = {}

        @staticmethod
        def warning(_parent, title, text, *_args, **_kwargs):
            shown.append((title, text))
            return Box.StandardButton.Yes

        question = information = critical = warning

        def addButton(self, text, _role=None):
            return self.buttons.setdefault(text, object())

        def clickedButton(self):
            return self.buttons.get(tr("dialogs.unapplied_changes_exit"))

        def __getattr__(self, _name):   # setText, exec and the rest
            return lambda *_args, **_kwargs: None

    monkeypatch.setattr(main_window, "QMessageBox", Box)
    return shown


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, boxes):
    """A real MainWindow, its boxes recorded. A slot that raises fails the
    test (slot_errors)."""
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    # The flows below start the async loader. Run its work here instead.
    monkeypatch.setattr(win, "_show_loading_progress", lambda *_a, **_k: _load(win))
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


@pytest.fixture
def game(tmp_path, monkeypatch):
    """A game folder for apply_to_game to write into. Returns the file."""
    folder = tmp_path / "game"
    target = folder / "global.ini"
    monkeypatch.setattr(AppSettings, "get_game_install_path", staticmethod(lambda: str(folder)))
    monkeypatch.setattr(AppSettings, "get_global_ini_path",
                        staticmethod(lambda language=None: target))
    return target


class TestReadUserIni:
    """The load's read of user.ini, which tells a file it could not read
    from one with no edits."""

    def test_a_held_file_raises(self, tmp_path):
        user_ini = tmp_path / "user.ini"
        user_ini.write_text(SAVED, encoding="utf-8")
        release = _hold(user_ini)
        try:
            with pytest.raises(PermissionError):
                read_user_ini(user_ini)
        finally:
            release()

    def test_a_missing_file_reads_as_no_edits(self, tmp_path):
        assert read_user_ini(tmp_path / "user.ini") == {}

    def test_values_are_kept_as_they_are(self, tmp_path):
        """As parse_ini_file(strip_values=False) reads them: a favourite
        prefix of one space stays (#100)."""
        user_ini = tmp_path / "user.ini"
        user_ini.write_text("k_one= Mine\n; a comment\nk_two=x\n", encoding="utf-8")
        assert read_user_ini(user_ini) == {"k_one": " Mine", "k_two": "x"}


class TestTheLoaderSaysSo:
    def test_a_held_user_ini_is_named_with_windows_reason(self, tmp_profile, caplog):
        user_ini = _seed(SAVED)
        reason = _reason_while_held(user_ini)
        unread = []
        release = _hold(user_ini)
        try:
            with caplog.at_level(logging.WARNING):
                sources, _hierarchy, _categories = load_sources_from_settings(unread=unread)
        finally:
            release()
        assert unread == [(str(user_ini), reason)]
        assert AppSettings.SOURCE_USER not in sources
        assert AppSettings.SOURCE_GLOBAL in sources
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1 and str(user_ini) in warnings[0].getMessage()
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]

    @pytest.mark.parametrize("text", [None, "", "; only a comment\n"])
    def test_a_missing_or_empty_user_ini_is_read(self, tmp_profile, text):
        user_ini = _seed(text or "")
        if text is None:
            user_ini.unlink()
        unread = []
        sources, _hierarchy, _categories = load_sources_from_settings(unread=unread)
        assert unread == []
        assert AppSettings.SOURCE_USER not in sources

    def test_the_worker_hands_it_on(self, tmp_profile, qapp):
        user_ini = _seed(SAVED)
        reason = _reason_while_held(user_ini)
        got = []
        worker = FileLoaderWorker()
        worker.finished.connect(lambda *args: got.append(args))
        release = _hold(user_ini)
        try:
            worker.run()
        finally:
            release()
        assert len(got) == 1 and got[0][4] == (str(user_ini), reason)

        worker.run()
        assert got[1][4] is None


@pytest.mark.parametrize("load", ["startup", "sync"])
class TestAFirstLoadThatCouldNotRead:
    """The issue's case: the first load meets user.ini held by another
    program, which lets go of it a moment later."""

    def test_the_user_is_told_once(self, window, boxes, load):
        user_ini = _seed(SAVED)
        reason = _reason_while_held(user_ini)
        _load_while_held(window, user_ini, load)
        assert _entry(window, "k_one").custom_value == ""

        QApplication.processEvents()   # the box waits for the load to be over
        assert boxes == [_box_texts(user_ini, reason)]

        _load_while_held(window, user_ini, load)
        QApplication.processEvents()
        assert len(boxes) == 1

    def test_a_close_after_an_edit_saves_nothing(self, window, load):
        user_ini = _seed(SAVED)
        _load_while_held(window, user_ini, load)
        _edit(window, "k_two", "Edited")

        window.closeEvent(QCloseEvent())

        assert user_ini.read_text(encoding="utf-8") == SAVED

    @pytest.mark.parametrize("edited", [False, True])
    def test_apply_saves_nothing_and_applies_nothing(self, window, game, boxes, load, edited):
        """With no edit at all too: Apply wrote the table's edits alone, so
        after such a load an empty user.ini (Simple mode's Apply as well)."""
        user_ini = _seed(SAVED)
        reason = _reason_while_held(user_ini)
        _load_while_held(window, user_ini, load)
        if edited:
            _edit(window, "k_two", "Edited")
        boxes.clear()

        assert window.apply_to_game() is False

        assert boxes == [_box_texts(user_ini, reason)]
        assert user_ini.read_text(encoding="utf-8") == SAVED
        assert not game.exists()

    def test_the_record_stays_off_the_file(self, window, load):
        """#692 saves an edit after a pause only to the user.ini the table
        was read from (_saved_overrides_source), so this keeps that save off
        it too."""
        user_ini = _seed(SAVED)
        _load_while_held(window, user_ini, load)
        _edit(window, "k_two", "Edited")
        assert window._saved_overrides_source != AppSettings.get_source_path(
            AppSettings.SOURCE_USER)

    def test_a_load_that_reads_it_brings_the_edits_back(self, window, game, load):
        """Every edit the file held, and the one made meanwhile on top, and
        then Apply saves them all."""
        user_ini = _seed(SAVED)
        _load_while_held(window, user_ini, load)
        _edit(window, "k_two", "Edited")

        _load(window)

        assert _entry(window, "k_one").custom_value == "Mine"
        assert _entry(window, "k_two").custom_value == "Edited"
        assert window.apply_to_game() is True
        assert sorted(user_ini.read_text(encoding="utf-8").splitlines()) == [
            "k_one=Mine", "k_two=Edited"]


class TestWhatEndsIt:
    def test_restore_user_ini(self, window, game, monkeypatch):
        """A snapshot put back is what user.ini holds, and the table takes it."""
        user_ini = _seed(SAVED)
        backup_user_ini(user_ini)
        _load_while_held(window, user_ini, "startup")

        class Picker:
            @staticmethod
            def getItem(_parent, _title, _label, items, *_args):
                return items[0], True

        monkeypatch.setattr(main_window, "QInputDialog", Picker)
        window._handle_restore_user_ini()

        assert window._user_ini_unread is None
        assert _entry(window, "k_one").custom_value == "Mine"
        assert window.apply_to_game() is True
        assert sorted(user_ini.read_text(encoding="utf-8").splitlines()) == [
            "k_one=Mine", "k_two=Also mine"]

    def test_reset_user_ini(self, window, game):
        """The user emptied it: the table holds what it holds, nothing."""
        user_ini = _seed(SAVED)
        _load_while_held(window, user_ini, "startup")

        window._handle_reset_user_ini()

        assert window._user_ini_unread is None
        assert window.apply_to_game() is True

    def test_not_a_smart_sync_of_some_keys(self, window):
        """Another PC's edit of one string, written to user.ini by Smart Sync,
        waits in the file for the load that reads it. Put into its row and
        recorded, it would leave the table without the file's other edits
        while it counted as read."""
        user_ini = _seed(SAVED)
        _load_while_held(window, user_ini, "startup")
        user_ini.write_text("k_one=Synced\nk_two=Also mine\n", encoding="utf-8")

        window._take_synced_user_ini({"k_one": "Mine", "k_two": "Also mine"},
                                     {"k_one": "Synced", "k_two": "Also mine"})

        assert _entry(window, "k_one").custom_value == ""
        assert window._user_ini_unread is not None
        assert window._saved_overrides_source != AppSettings.get_source_path(
            AppSettings.SOURCE_USER)
        _load(window)
        assert _entry(window, "k_one").custom_value == "Synced"
        assert _entry(window, "k_two").custom_value == "Also mine"
        assert window._user_ini_unread is None


def _languages():
    return sorted(p.name for p in (REPO / "languages").iterdir()
                  if (p / "ui.json").exists() and p.name != "english")


def _leaf(language: str, key: str) -> dict:
    node = json.loads((REPO / "languages" / language / "ui.json").read_text(encoding="utf-8"))
    for part in key.split("."):
        node = node[part]
    return node


class TestTheBoxInEveryLanguage:
    def test_english(self):
        assert _leaf("english", TITLE_KEY) == {"ht": "user.ini Could Not Be Read", "at": ""}
        body = _leaf("english", BODY_KEY)
        assert body["at"] == ""
        assert body["ht"] == (
            "Smart Citizen could not read user.ini, which holds your string edits:\n\n"
            "{path}\n\n{reason}\n\n"
            "The String Editor does not show those edits. To keep them safe, nothing is "
            "saved to the file or applied to the game until it can be read, so edits made "
            "now are not kept. Close any program that might have it open (OneDrive, a "
            "backup tool, an antivirus scan), then close Smart Citizen and open it again.")

    @pytest.mark.parametrize("language", _languages())
    def test_an_ai_text_with_the_fields(self, language):
        title, body = _leaf(language, TITLE_KEY), _leaf(language, BODY_KEY)
        assert title["ht"] == "" and title["at"].strip()
        assert body["ht"] == "" and body["at"].strip()
        lines = body["at"].format(path="PATH", reason="REASON").split("\n")
        assert "PATH" in lines and "REASON" in lines
        assert "user.ini" in body["at"]
