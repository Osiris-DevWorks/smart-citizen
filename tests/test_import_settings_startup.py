"""After Import Settings, the next start asks one question about enhancements (#657).

Import Settings ends in a restart and leaves a flag behind
(AppSettings.POST_IMPORT_APPLY_PENDING), so the next start asks whether to
generate and apply the imported set (_maybe_prompt_post_import_apply). The
startup check for missing or out-of-date enhancements
(_check_enhancements_freshness) asked as well. The string load starts just
before the post-import question, finished inside that question's event loop,
and the check opened its category question on top of it. The imported
settings already say which categories to build, so the two asked one thing
twice, and Generate in the category question followed by Apply Now generated
the set twice.

The post-import question is now that start's enhancements question. The
startup check asks nothing while it is still to come (a box before it, or a
job that put it off), and its answer holds for the rest of the session as the
category question's does: Apply Now as Generate, Later as Skip. An import with
Restart Later leaves the question to the next start, so the session it was
made in asks nothing either. A start with no import asks the category question
as before.

A real MainWindow (tests/gui_window.py) on a temp profile, driven through the
real startup gate (_continue_startup_after_update_gate) with the real string
load on its own thread. Every box's exec() is replaced by one that records it
with how many boxes were open under it, runs the event loop as a modal box
does until the load is over, and answers.
"""
from __future__ import annotations

import os
import time

import pytest
from PyQt6.QtWidgets import QAbstractButton, QDialog, QMessageBox

from src.gui import main_window
from src.utils import settings_profile
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window, seed_strings

pytestmark = [pytest.mark.unit, pytest.mark.regression]

POST_IMPORT = "settings_backup.post_import_apply_title"
CATEGORIES = "extract.generate_dialog_title"
ONEDRIVE = "onedrive.warning_title"
APPLY_NOW = "settings_backup.post_import_apply_now_btn"
LATER = "settings_backup.post_import_apply_later_btn"
RESTART_NOW = "settings_backup.restart_now_btn"
RESTART_LATER = "settings_backup.restart_later_btn"

# The categories the imported backup turns on. It turns the rest off.
IMPORTED_ON = ("ships", "missions")


class _Boxes:
    """Every box the windows open. exec() records the box's title and how
    many boxes were open under it, runs the event loop as a modal box does
    until the string load is over, then clicks the button whose text is in
    *click* (none: the box is shut, which is Skip on the category question).
    The static questions answer Yes and the static notices are recorded."""

    def __init__(self):
        self.window = None
        self.click: set[str] = set()
        self.opened: list[tuple[str, int]] = []
        self._open = 0

    def exec(self, box) -> int:
        self.opened.append((box.windowTitle(), self._open))
        self._open += 1
        try:
            if self.window is not None:
                pump_until(lambda: self.window._loader_worker is None, seconds=30)
            for button in box.findChildren(QAbstractButton):
                if button.text() in self.click:
                    button.click()
                    break
        finally:
            self._open -= 1
        return box.result()

    def question(self, _parent, title, *_args, **_kwargs):
        self.opened.append((title, self._open))
        return QMessageBox.StandardButton.Yes

    def notice(self, _parent, title, *_args, **_kwargs):
        self.opened.append((title, self._open))
        return QMessageBox.StandardButton.Ok


@pytest.fixture
def boxes(monkeypatch):
    seen = _Boxes()
    monkeypatch.setattr(QDialog, "exec", lambda box: seen.exec(box))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(seen.question))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(seen.notice))
    return seen


@pytest.fixture
def windows(qapp, tmp_path, monkeypatch, english_ui, slot_errors):
    """Builds real MainWindows on one temp profile (a second one is the copy
    a restart starts) and retires them all. A slot that raises fails the
    test (slot_errors)."""
    built = []
    # A release whose notes are bundled shows What's New once at the start,
    # first of all its boxes. These tests are about the boxes after it.
    monkeypatch.setattr(main_window.MainWindow, "_maybe_show_whats_new", lambda self: None)

    def build():
        window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
        built.append(window)
        return window

    try:
        yield build
        assert slot_errors == []
    finally:
        for window in built:
            # The startup sweep of leftover working folders runs on its own
            # thread. Let it end before the profile goes.
            pump_until(lambda: not window._working_folder_deleters, seconds=30)
            retire_main_window(window)


def _game_and_strings(tmp_path) -> None:
    """The active channel's game folder with a Data.p4k, and its base.ini
    and user.ini with the sources pointed at them: a load has strings, the
    startup check has a game to generate from, and no enhancement is
    generated yet."""
    channel = tmp_path / "sc" / AppSettings.get_active_channel()
    channel.mkdir(parents=True, exist_ok=True)
    p4k = channel / "Data.p4k"
    p4k.write_bytes(b"p4k")
    an_hour_ago = time.time() - 3600
    os.utime(p4k, (an_hour_ago, an_hour_ago))    # base.ini is newer: no extraction asked
    seed_strings("k_one=Mine\n")


def _import(window, boxes, tmp_path, monkeypatch, restart: str) -> list:
    """Run the real Import Settings on a backup that turns IMPORTED_ON on
    and the other categories off. Its done box clicks *restart*, and a
    restart is only recorded. Returns the restarts."""
    backup = tmp_path / "settings.zip"
    settings = {f"enhancements/categories/{key}/enabled": key in IMPORTED_ON
                for key in AppSettings.ENHANCEMENT_LABELS}
    settings_profile.write_profile_zip(
        backup, settings=settings,
        overrides={AppSettings.get_active_channel(): "k_one=Imported\n"},
        app_version="4.0.1", source_mode=settings_profile.SOURCE_MODE_PORTABLE)
    monkeypatch.setattr(main_window.QFileDialog, "getOpenFileName",
                        staticmethod(lambda *_a, **_k: (str(backup), "")))
    restarts = []
    monkeypatch.setattr(window, "_relaunch_app", lambda: restarts.append(True))
    boxes.click = {tr(restart)}
    window._handle_import_settings()
    return restarts


def _pipeline_runs(window, monkeypatch) -> list:
    """Record the enhancements pipeline instead of running it: it would
    start a DataForge extraction with the real unp4k on a made-up Data.p4k."""
    runs = []
    monkeypatch.setattr(window, "_run_enhancements_pipeline", lambda: runs.append(True))
    return runs


def _start(window, boxes) -> None:
    """The startup gate, as the startup update check opens it, then until
    the string load it starts is over."""
    boxes.window = window
    window._startup_gate_pending = True
    window._continue_startup_after_update_gate()
    assert pump_until(lambda: window._loader_worker is None, seconds=30)


@pytest.mark.parametrize("answer", [LATER, APPLY_NOW])
def test_the_start_after_an_import_asks_only_the_import_question(
        windows, boxes, tmp_path, monkeypatch, answer):
    """The issue's steps: Import Settings, Restart Now, and the next start.
    Before the fix the category question opened on top of the post-import
    one (one box under it)."""
    first = windows()
    _game_and_strings(tmp_path)
    assert _import(first, boxes, tmp_path, monkeypatch, RESTART_NOW) == [True]
    assert AppSettings.get_post_import_apply_pending()
    boxes.opened.clear()

    restarted = windows()    # the copy the restart starts
    runs = _pipeline_runs(restarted, monkeypatch)
    boxes.click = {tr(answer)}
    _start(restarted, boxes)

    assert boxes.opened == [(tr(POST_IMPORT), 0)]
    assert runs == ([True] if answer == APPLY_NOW else [])
    assert not AppSettings.get_post_import_apply_pending()
    # The imported categories are the ones Apply Now generates.
    assert AppSettings.get_enabled_enhancement_categories() == {
        file_key for key in IMPORTED_ON
        for file_key in AppSettings.ENHANCEMENT_CATEGORY_FILES[key]}


@pytest.mark.parametrize("answer", [LATER, APPLY_NOW])
def test_the_answer_holds_for_the_session(windows, boxes, tmp_path, monkeypatch, answer):
    """As the category question's does. A later check (the one a global.ini
    extraction's reload runs) asks nothing: after Later it starts nothing,
    and after Apply Now, with the set still not generated, it runs the
    pipeline again as it does after Generate."""
    window = windows()
    _game_and_strings(tmp_path)
    runs = _pipeline_runs(window, monkeypatch)
    AppSettings.set_post_import_apply_pending(True)
    boxes.click = {tr(answer)}
    _start(window, boxes)
    assert boxes.opened == [(tr(POST_IMPORT), 0)]
    runs.clear()

    window._check_enhancements_freshness()

    assert boxes.opened == [(tr(POST_IMPORT), 0)]
    assert runs == ([True] if answer == APPLY_NOW else [])


def test_a_start_with_no_import_asks_the_category_question(windows, boxes, tmp_path,
                                                           monkeypatch):
    """The control: with nothing imported the startup check asks as before,
    so the tests above would see its question."""
    window = windows()
    _game_and_strings(tmp_path)
    runs = _pipeline_runs(window, monkeypatch)

    _start(window, boxes)

    assert boxes.opened == [(tr(CATEGORIES), 0)]
    assert runs == []    # shut: Skip


def test_a_box_before_the_import_question_asks_no_category_question(
        windows, boxes, tmp_path, monkeypatch):
    """The OneDrive warning comes just before the post-import question. The
    load finished inside it, while the flag was still set, and the category
    question opened on top of it, with the post-import question after."""
    window = windows()
    _game_and_strings(tmp_path)
    runs = _pipeline_runs(window, monkeypatch)
    monkeypatch.setenv("OneDrive", str(tmp_path))    # the data folder is in OneDrive
    AppSettings.set_post_import_apply_pending(True)
    boxes.click = {tr(LATER)}

    _start(window, boxes)

    assert boxes.opened == [(tr(ONEDRIVE), 0), (tr(POST_IMPORT), 0)]
    assert runs == []


def test_a_job_that_puts_the_import_question_off_puts_off_the_check_too(
        windows, boxes, tmp_path, monkeypatch):
    """A job running when the post-import question comes (the global.ini
    extraction the startup sync can start) puts it off until the load that
    ends the job (#483). That load's check asked the category question
    first, and the post-import one came after it."""
    window = windows()
    _game_and_strings(tmp_path)
    runs = _pipeline_runs(window, monkeypatch)
    AppSettings.set_post_import_apply_pending(True)
    boxes.window = window
    boxes.click = {tr(APPLY_NOW)}
    window._p4k_worker = object()    # the job
    window._maybe_prompt_post_import_apply()
    assert boxes.opened == []
    window._p4k_worker = None    # the job is over, and its reload runs
    window._check_enhancements_after_loading = True

    window._show_loading_progress()
    assert pump_until(lambda: (tr(POST_IMPORT), 0) in boxes.opened, seconds=30)

    assert boxes.opened == [(tr(POST_IMPORT), 0)]
    assert runs == [True]


def test_an_import_with_restart_later_leaves_the_question_to_the_next_start(
        windows, boxes, tmp_path, monkeypatch):
    """Restart Later keeps the window, and the post-import question comes at
    the next start. A check in the meantime (after a global.ini extraction)
    asked the category question."""
    window = windows()
    _game_and_strings(tmp_path)
    runs = _pipeline_runs(window, monkeypatch)
    boxes.window = window
    assert _import(window, boxes, tmp_path, monkeypatch, RESTART_LATER) == []
    assert pump_until(lambda: window._loader_worker is None, seconds=30)
    boxes.opened.clear()

    window._check_enhancements_freshness()

    assert boxes.opened == []
    assert runs == []
    assert AppSettings.get_post_import_apply_pending()
