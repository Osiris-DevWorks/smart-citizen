"""A run that needs base.ini and finds none, or an outdated one, extracts
global.ini first.

On a brand new start Apply Enhancements can be clicked before startup has
asked "Extract from Data.p4k". Generation reads base.ini, which was not there
yet: the run went through the whole DataForge extraction and then failed with
"base.ini not found". The extraction question that came up meanwhile did not
help, because its Yes was refused while the DataForge run was going. A No to
that question and Clear Cache leave no base.ini either, and Generate
Enhancements, the Blueprint Tracker's own Generate and a new DataForge cache
folder start the same run. Right after a game patch the same click put the
strings from before the patch into the game.

Now such a run extracts global.ini, loads the strings (Apply has nothing to
write without them) and goes on with what was asked (_extract_base_ini_first),
and startup asks nothing while that extraction is going.

A real MainWindow (tests/gui_window.py) on a temp profile, with the real
workers, string load, generator and apply. Only the two functions that read
Data.p4k are replaced: each records that it ran, and global.ini's waits to be
let go, so a test can have startup reach its question meanwhile.
"""
from __future__ import annotations

import threading
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QDialog, QLabel, QMessageBox

from src.gui import main_window
from src.utils import pak_extractor
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window, seed_strings

pytestmark = [pytest.mark.unit, pytest.mark.regression]

GLOBAL_INI, DATAFORGE = "global.ini", "DataForge"
APPLY = "simple_mode.apply_enhancements_confirm_title"
EXTRACT = "extract.p4k_prompt_title"
CATEGORIES = "extract.generate_dialog_title"
STOCK = "k_one=Stock one\nk_two=Stock two\n"


class _Game:
    """The stand-ins for the two extractions, and what the window asked."""

    def __init__(self, channel_dir):
        self.channel_dir = channel_dir
        self.ran: list[str] = []
        self.asked: list[str] = []
        self.told: list[str] = []
        self.boxes: list[str] = []      # what the other dialogs said
        self.answers: dict[str, QMessageBox.StandardButton] = {}    # Yes to the rest
        self.while_open: dict = {}      # what happens while that question is open
        self.let_go = threading.Event()
        self.let_go.set()
        self.fail_with: Exception | None = None
        self.stop_comes_too_late = False

    def extract_global_ini(self, p4k_path, output_path, _exe, *, should_cancel, **_how):
        self.ran.append(GLOBAL_INI)
        while not self.let_go.wait(0.01):
            if should_cancel() and not self.stop_comes_too_late:
                raise pak_extractor.ExtractionCancelled("asked to stop")
        if self.fail_with is not None:
            raise self.fail_with
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(STOCK, encoding="utf-8")
        pak_extractor._write_base_ini_stamp(output_path, p4k_path.stat().st_size)
        return True

    def extract_dataforge(self, _p4k_path, _unp4k, _unforge, cache_dir, **_how):
        self.ran.append(DATAFORGE)
        (cache_dir / pak_extractor.DATAFORGE_RECORDS_SUBPATH).mkdir(parents=True, exist_ok=True)
        return True

    def question(self, _parent, title, *_args, **_kwargs):
        self.asked.append(title)
        self.while_open.pop(title, lambda: None)()
        return self.answers.get(title, QMessageBox.StandardButton.Yes)

    def notice(self, _parent, _title, text="", *_args, **_kwargs):
        self.told.append(text)
        return QMessageBox.StandardButton.Ok

    def dialog(self, box) -> int:
        self.asked.append(box.windowTitle())
        self.boxes += [label.text() for label in box.findChildren(QLabel)]
        return QDialog.DialogCode.Rejected

    @property
    def written(self) -> str:
        """The game's own file, "" while Apply has not written it."""
        path = AppSettings.get_global_ini_path()
        return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


@pytest.fixture
def game(tmp_path, monkeypatch):
    channel_dir = tmp_path / "sc" / "LIVE"
    channel_dir.mkdir(parents=True)
    (channel_dir / "Data.p4k").write_bytes(b"p4k")
    game = _Game(channel_dir)
    monkeypatch.setattr(pak_extractor, "extract_global_ini", game.extract_global_ini)
    monkeypatch.setattr(pak_extractor, "extract_dataforge", game.extract_dataforge)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(game.question))
    # Apply's own "Applied to" box, which only says what is in game.written.
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *_args, **_kwargs: QMessageBox.StandardButton.Ok))
    for name in ("warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(game.notice))
    monkeypatch.setattr(QDialog, "exec", lambda box: game.dialog(box))
    return game


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, english_ui, slot_errors, game):
    """A first start: a game with a Data.p4k, and no base.ini."""
    window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_SIMPLE)
    # The one category that reads base.ini alone, so the real generator needs
    # no records.
    for name in AppSettings.ENHANCEMENT_CATEGORY_FILES:
        AppSettings.set_enhancement_category_enabled(name, name == "medical_consumables")
    window.enhancements_tab.revert_category_checkboxes()
    try:
        yield window
        assert slot_errors == []
    finally:
        game.let_go.set()
        _wait_until_idle(window)
        retire_main_window(window)


def _wait_until_idle(window) -> bool:
    return pump_until(
        lambda: not window._job_running() and window._loader_worker is None
        and not window._working_folder_deleters, seconds=30)


def _base_ini():
    return AppSettings.get_cache_dir() / "base.ini"


def _apply(window):
    window.simple_page.generate_apply_btn.click()


def _page_is_free(window) -> bool:
    return not window._simple_run_active and window.simple_page.generate_apply_btn.isEnabled()


def _load(window) -> None:
    window._show_loading_progress()
    assert _wait_until_idle(window)


def _lose_base_ini(window) -> None:
    """As Clear Cache does. The already-applied check can still be reading it."""
    window._settle_applied_state_check()
    _base_ini().unlink()


def _fresh_dataforge_cache(game) -> None:
    """A DataForge cache extracted from this Data.p4k, so a run goes straight
    to its generation."""
    p4k = game.channel_dir / "Data.p4k"
    cache = AppSettings.get_dataforge_cache_dir()
    records = cache / pak_extractor.DATAFORGE_RECORDS_SUBPATH
    records.mkdir(parents=True)
    (records / "x.xml").write_text("<x/>", encoding="utf-8")
    (cache / pak_extractor.P4K_MTIME_STAMP).write_text(str(p4k.stat().st_mtime))
    (cache / pak_extractor.P4K_SIZE_STAMP).write_text(str(p4k.stat().st_size))
    pak_extractor.write_dataforge_keep_stamp(cache)
    (cache / pak_extractor.DATAFORGE_TAGS_FILE).write_text("{}")
    assert pak_extractor.dataforge_cache_is_fresh(p4k, cache)


class TestApplyEnhancementsOnAFirstStart:
    def test_it_extracts_global_ini_first_and_then_applies(self, window, game):
        """What a new player does: open it, click the one button, Yes."""
        assert not _base_ini().exists()
        _apply(window)
        assert _wait_until_idle(window)

        assert game.told == []
        assert game.asked == [tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert len(window.entries) == 2
        assert _page_is_free(window)

    def test_startup_asks_nothing_while_that_extraction_runs(self, window, game):
        """The order seen on 2026-12-25: the click, its Yes, then startup's own
        question, whose Yes was refused because a job was running."""
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._start_startup_sync()
        assert game.asked == [tr(APPLY)]
        game.let_go.set()
        assert _wait_until_idle(window)

        assert game.told == [] and game.asked == [tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert _page_is_free(window)

    def test_a_no_to_startups_question_is_not_kept(self, window, game):
        """There is still no base.ini to go on with, so the click extracts it."""
        game.answers[tr(EXTRACT)] = QMessageBox.StandardButton.No
        window._start_startup_sync()
        assert _wait_until_idle(window)
        assert game.asked == [tr(EXTRACT)] and game.ran == []
        _apply(window)
        assert _wait_until_idle(window)

        assert game.told == [] and game.asked == [tr(EXTRACT), tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert _page_is_free(window)

    def test_startup_during_the_load_after_it_does_not_end_the_run(
        self, window, game, monkeypatch
    ):
        """Startup starts a load of its own there, in place of the first."""
        real = window._show_loading_progress
        loads = []

        def load(*args):
            real(*args)
            loads.append(1)
            if len(loads) == 1:
                window._start_startup_sync()

        monkeypatch.setattr(window, "_show_loading_progress", load)
        _apply(window)
        assert _wait_until_idle(window)

        assert game.told == [] and game.asked == [tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert _page_is_free(window)

    def test_an_outdated_dataforge_cache_is_not_asked_about(self, window, game):
        """Records with no stamp, as a cut-off extraction leaves them. Startup
        asks to extract them again after its own global.ini, and here the run
        does that itself."""
        records = AppSettings.get_dataforge_cache_leaf() / pak_extractor.DATAFORGE_LIBS_SUBPATH
        records.mkdir(parents=True)
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._start_startup_sync()
        game.let_go.set()
        assert _wait_until_idle(window)
        assert game.told == [] and game.asked == [tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    @pytest.mark.parametrize("loads", [True, False], ids=["loads", "fails"])
    def test_another_load_that_ends_meanwhile_is_not_its_own(self, window, game, loads):
        """A load started before the click and hidden with Esc: the run goes on
        after its own strings, not after this one, whichever way it ends."""
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        if loads:
            window._on_loading_finished([], {}, [])
        else:
            window._show_loading_progress()     # nothing to load yet: an error
            assert pump_until(lambda: window._loader_worker is None)
            assert len(game.told) == 1
        assert window._simple_run_active and game.ran == [GLOBAL_INI]
        game.let_go.set()
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert _page_is_free(window)

    @pytest.mark.parametrize("still_loading", [False, True], ids=["loaded", "loading"])
    def test_with_base_ini_there_it_is_not_extracted_again(self, window, game, monkeypatch,
                                                           still_loading):
        """Nor are its strings loaded again, when they are there or on the way."""
        seed_strings("", base_text=STOCK)
        loads = []
        real = window._show_loading_progress
        monkeypatch.setattr(window, "_show_loading_progress",
                            lambda *args: loads.append(1) or real(*args))
        window._show_loading_progress()
        if not still_loading:
            assert _wait_until_idle(window)
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert len(loads) == 2      # that one, and the reload that ends the run


class TestStartupWaitsForTheApplyBox:
    """Startup's own boxes used to open on top of it (the user's test), and a
    Yes to the extraction then went a long way round: the categories question,
    a generation, and the Apply box still there to start another one."""

    @pytest.fixture(autouse=True)
    def update_check(self, window, monkeypatch):
        """Startup is where it waits for the update check to come back."""
        monkeypatch.setattr(type(window), "_maybe_show_whats_new", lambda self: None)
        window._startup_gate_pending = True

    def test_after_a_yes_it_asks_nothing(self, window, game):
        game.while_open[tr(APPLY)] = window._continue_startup_after_update_gate
        _apply(window)
        assert _wait_until_idle(window)
        assert game.told == [] and game.asked == [tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert window._startup_gate_pending is False
        assert _page_is_free(window)

    def test_after_a_no_it_goes_on_as_ever(self, window, game):
        game.answers[tr(APPLY)] = QMessageBox.StandardButton.No
        game.while_open[tr(APPLY)] = window._continue_startup_after_update_gate
        _apply(window)
        assert _wait_until_idle(window)
        assert game.asked == [tr(APPLY), tr(EXTRACT), tr(CATEGORIES)]
        assert game.ran == [GLOBAL_INI] and game.written == ""
        assert _page_is_free(window)

    @pytest.mark.parametrize("startup_comes", ["while it is open", "after the Yes"])
    def test_whats_new_is_read_while_the_run_goes(self, window, game, monkeypatch,
                                                  startup_comes):
        """After an update of the app, with nothing to extract. What's New
        holds startup up, and with it the strings: the run ended behind it in
        "Please load a file first"."""
        seed_strings("", base_text=STOCK)
        _fresh_dataforge_cache(game)
        monkeypatch.setattr(type(window), "_maybe_show_whats_new", lambda self: pump_until(
            lambda: not self._simple_run_active, seconds=30))
        if startup_comes == "after the Yes":
            _apply(window)
            window._continue_startup_after_update_gate()
        else:
            game.while_open[tr(APPLY)] = window._continue_startup_after_update_gate
            _apply(window)
        assert _wait_until_idle(window)
        assert game.told == [] and game.asked == [tr(APPLY)]
        assert "k_one=Stock one" in game.written
        assert window._startup_gate_pending is False
        assert _page_is_free(window)

    def test_the_strings_are_loaded_once(self, window, game, monkeypatch):
        """Startup goes on right after the Yes, and waited for the run's load
        with the window frozen, only to throw it away and start its own."""
        seed_strings("", base_text=STOCK)
        _fresh_dataforge_cache(game)
        loads = []
        real = window._show_loading_progress
        monkeypatch.setattr(window, "_show_loading_progress",
                            lambda *args: loads.append(1) or real(*args))
        game.while_open[tr(APPLY)] = window._continue_startup_after_update_gate
        _apply(window)
        assert _wait_until_idle(window)
        assert "k_one=Stock one" in game.written and game.asked == [tr(APPLY)]
        assert len(loads) == 2      # that one, and the reload that ends the run

    @pytest.mark.parametrize("answer", ["Yes", "No"])
    def test_a_load_that_ends_meanwhile_asks_nothing_over_it(self, window, game, answer):
        """Startup's load, its box closed with Esc before the click, ends in
        the question about the enhancements."""
        seed_strings("", base_text=STOCK)
        game.answers[tr(APPLY)] = QMessageBox.StandardButton[answer]
        asked_over_it = []

        def the_load_ends():
            window._check_enhancements_after_loading = True
            window._on_loading_finished([], {}, [])
            asked_over_it.extend(game.asked[1:])

        game.while_open[tr(APPLY)] = the_load_ends
        _apply(window)
        assert _wait_until_idle(window)
        assert asked_over_it == []
        assert game.asked == [tr(APPLY)] + [tr(CATEGORIES)] * (answer == "No")
        assert bool(game.written) is (answer == "Yes")

    @pytest.mark.parametrize("answer", ["Yes", "No"])
    def test_so_does_the_update_box(self, window, game, monkeypatch, answer):
        """A newer version is out. Its box waits for the answer as well, and
        after a Yes for the run, since Update now is refused while a job runs.
        Startup is not held up by it."""
        seen, updates = [], []

        class Box:
            CHOICE_UPDATE, CHOICE_OPEN_PAGE, choice = 1, 2, 1

            def __init__(self, *_args, **_kwargs):
                pass

            def exec(self):
                seen.append((window._apply_question_open, window._job_running()))

        monkeypatch.setattr(main_window, "UpdateDialog", Box)
        monkeypatch.setattr(window, "_start_update_download",
                            lambda *args: updates.append(args[0]))
        game.answers[tr(APPLY)] = QMessageBox.StandardButton[answer]
        game.while_open[tr(APPLY)] = lambda: window._on_update_available(
            "9.9.9", "https://example.invalid", "notes", "", 0)
        _apply(window)
        assert pump_until(lambda: updates, seconds=30)
        assert _wait_until_idle(window)
        assert seen == [(False, False)] and updates == ["9.9.9"]
        assert bool(game.written) is (answer == "Yes")
        # An update that is being fetched is what startup waits for, as ever.
        assert window._startup_gate_pending is (answer == "No")

    def test_a_run_that_fails_still_leaves_the_update_named(self, window, game):
        """Its box waits for the load that ends a run, and there is none here.
        The version in the corner says it at once, and links to it."""
        named = []

        def the_check_is_back():
            window._on_update_available("9.9.9", "https://example.invalid", "notes", "", 0)
            named.append((window._update_check_state, window._latest_release_url))

        game.while_open[tr(APPLY)] = the_check_is_back
        game.fail_with = pak_extractor.P4kLockedError("Data.p4k is in use")
        _apply(window)
        assert _wait_until_idle(window)
        assert named == [(("available", "9.9.9"), "https://example.invalid")]
        assert game.written == "" and _page_is_free(window)
        assert window._startup_gate_pending is False

    def test_the_end_of_a_load_does_not_take_startups_place(self, window, game):
        """Both waited for the answer, and startup never went on."""
        seed_strings("", base_text=STOCK)
        game.answers[tr(APPLY)] = QMessageBox.StandardButton.No

        def both_come():
            window._continue_startup_after_update_gate()
            window._check_enhancements_after_loading = True
            window._on_loading_finished([], {}, [])

        game.while_open[tr(APPLY)] = both_come
        _apply(window)
        assert _wait_until_idle(window)
        assert window._startup_gate_pending is False
        assert game.asked == [tr(APPLY), tr(CATEGORIES)]

    def test_nothing_is_asked_over_an_update_that_is_fetched(self, window):
        """Startup's other questions were put off with the update box. Update
        now closes the app under an answer to them."""
        asked = []

        def update_now():
            asked.append("update")
            window._update_download_worker = object()

        rest = [lambda: asked.append("OneDrive"), lambda: asked.append("import")]
        window._asks_after_the_job = [update_now, *rest]
        window._flush_asks_after_the_job()
        window._update_download_worker = None
        assert asked == ["update"] and window._asks_after_the_job == rest
        window._flush_asks_after_the_job()      # the download failed, say
        assert asked == ["update", "OneDrive", "import"]

    @pytest.mark.parametrize("answer", ["Yes", "No"])
    def test_the_answer_does_not_hurry_the_update_check(self, window, game, answer):
        """Startup goes on after the answer only when it had got that far."""
        game.answers[tr(APPLY)] = QMessageBox.StandardButton[answer]
        _apply(window)
        assert _wait_until_idle(window)
        assert game.asked == [tr(APPLY)]
        assert window._startup_gate_pending is True


class TestAfterAGamePatch:
    """base.ini is there, from the Data.p4k before the patch."""

    @pytest.fixture(autouse=True)
    def patched(self, window, game):
        seed_strings("", base_text="k_one=Before the patch\n")
        pak_extractor._write_base_ini_stamp(_base_ini(), 999)
        assert not pak_extractor.base_ini_is_fresh(game.channel_dir / "Data.p4k", _base_ini())

    def test_a_click_before_startups_question_gets_the_new_strings(self, window, game):
        """The question's Yes was refused while the DataForge run was going,
        and the strings from before the patch went into the game."""
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._start_startup_sync()
        game.let_go.set()
        assert _wait_until_idle(window)
        assert game.told == [] and game.asked == [tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    def test_a_no_to_startups_question_holds(self, window, game):
        game.answers[tr(EXTRACT)] = QMessageBox.StandardButton.No
        window._start_startup_sync()
        assert _wait_until_idle(window)
        assert game.asked == [tr(EXTRACT), tr(CATEGORIES)]
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [DATAFORGE]
        assert "k_one=Before the patch" in game.written

    def test_a_no_is_forgotten_at_the_next_check(self, window, game):
        """A channel switch looks again. With nothing to ask about there, the
        No given for the channel before does not count for it."""
        game.answers[tr(EXTRACT)] = QMessageBox.StandardButton.No
        window._start_startup_sync()
        assert _wait_until_idle(window)
        pak_extractor._write_base_ini_stamp(_base_ini(), 3)     # the other channel's is up to date
        assert window._check_p4k_freshness() is False
        assert game.asked == [tr(EXTRACT), tr(CATEGORIES)]
        (game.channel_dir / "Data.p4k").write_bytes(b"a larger p4k")
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    def test_a_yes_takes_an_earlier_no_back(self, window, game):
        """Asked again, a channel switch and back later, the user said Yes. That
        the extraction was refused does not bring the No back."""
        for answer in ("No", "Yes"):
            game.answers[tr(EXTRACT)] = QMessageBox.StandardButton[answer]
            game.fail_with = pak_extractor.P4kLockedError("Data.p4k is in use")
            window._start_startup_sync()
            assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI]
        game.fail_with = None
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    @pytest.mark.parametrize("answer", ["Yes", "No"])
    def test_a_click_while_startups_question_is_open(self, window, game, answer):
        """The box holds the mouse off the button, but not what a screen reader
        presses. Seen on the built program: only an answer counts, and there
        is none yet."""
        game.answers[tr(EXTRACT)] = QMessageBox.StandardButton[answer]
        game.while_open[tr(EXTRACT)] = lambda: _apply(window)
        window._start_startup_sync()
        assert _wait_until_idle(window)
        assert game.told == [] and game.asked == [tr(EXTRACT), tr(APPLY)]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written
        assert _page_is_free(window)

    @pytest.mark.parametrize("startup_comes", [True, False], ids=["startup", "alone"])
    @pytest.mark.parametrize("how", ["refused", "stopped"])
    def test_another_click_after_it_did_not_finish(self, window, game, how, startup_comes):
        """The launcher changed Data.p4k a moment ago, so it is refused, or the
        user stopped it. That is no No: the next click tries again, and never
        goes on with the old strings."""
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        if startup_comes:
            window._start_startup_sync()
        if how == "stopped":
            window._p4k_progress.reject()
        else:
            game.fail_with = pak_extractor.P4kLockedError("Data.p4k changed a moment ago")
            game.let_go.set()
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI] and game.written == ""
        assert _page_is_free(window)

        game.fail_with = None
        game.let_go.set()
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    @pytest.mark.parametrize("first", ["Apply", "a No and Extract"])
    def test_the_next_patch_in_the_same_session(self, window, game, first):
        """Neither a run's own extraction nor a No about an older Data.p4k
        says anything of this one."""
        if first == "Apply":
            _apply(window)
        else:
            game.answers[tr(EXTRACT)] = QMessageBox.StandardButton.No
            window._start_startup_sync()
            assert _wait_until_idle(window)
            assert window._run_p4k_extraction()     # the Config tab's Extract
        assert _wait_until_idle(window)
        seed_strings("", base_text="k_one=Before the patch\n")
        pak_extractor._write_base_ini_stamp(_base_ini(), 3)     # from the Data.p4k there now
        (game.channel_dir / "Data.p4k").write_bytes(b"a larger p4k")
        game.ran.clear()
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    def test_a_patch_while_the_program_is_open(self, window, game):
        """Startup found nothing to ask about, so nothing says to keep it."""
        pak_extractor._write_base_ini_stamp(_base_ini(), 3)     # as extracted from this one
        window._start_startup_sync()
        assert _wait_until_idle(window)
        assert game.asked == [tr(CATEGORIES)]
        (game.channel_dir / "Data.p4k").write_bytes(b"a larger p4k")
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written

    def test_one_that_reads_as_outdated_again_is_not_extracted_twice(self, window, game,
                                                                     monkeypatch):
        """Data.p4k changed again while it was read, say. Startup's own
        question is the one to ask about that."""
        monkeypatch.setattr("src.gui.main_window.base_ini_is_fresh", lambda *_args: False)
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written


class TestAnExtractionThatDoesNotFinish:
    """Nothing is generated or applied, and the page is ready for another try."""

    def _assert_the_run_ended(self, window, game):
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI]
        assert game.written == ""
        assert window._after_base_ini is None
        assert _page_is_free(window)

    def test_stopped_from_its_dialog(self, window, game):
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._p4k_progress.reject()       # Esc
        self._assert_the_run_ended(window, game)
        assert game.told == []
        assert window.statusBar().currentMessage() == tr("extract.p4k_stopped")

    def test_a_stop_that_comes_too_late_still_ends_the_run(self, window, game):
        """global.ini was already written: the strings load, and startup's
        question about the enhancements comes as it does after any extraction."""
        game.stop_comes_too_late = True
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._p4k_progress.reject()
        game.let_go.set()
        self._assert_the_run_ended(window, game)
        assert len(window.entries) == 2
        assert game.asked == [tr(APPLY), tr(CATEGORIES)]

    def test_failed(self, window, game):
        """Data.p4k locked by the launcher, say: its own box, once."""
        game.fail_with = pak_extractor.P4kLockedError("Data.p4k is in use")
        _apply(window)
        self._assert_the_run_ended(window, game)
        assert game.told == ["Data.p4k is in use"]

    def test_startup_goes_on_as_after_a_no(self, window, game):
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._start_startup_sync()
        window._p4k_progress.reject()
        self._assert_the_run_ended(window, game)
        assert game.asked == [tr(APPLY)]
        assert window.statusBar().currentMessage() == tr("status_bar.no_strings_loaded")

    def test_the_strings_did_not_load(self, window, game, monkeypatch):
        from src.gui import workers

        def broken(*_args, **_kwargs):
            raise RuntimeError("no strings today")

        monkeypatch.setattr(workers, "load_sources_from_settings", broken)
        _apply(window)
        self._assert_the_run_ended(window, game)
        assert any("no strings today" in text for text in game.told)

    @pytest.mark.parametrize("startup_waits", [True, False])
    def test_the_data_folder_is_gone(self, window, game, monkeypatch, slot_errors,
                                     startup_waits):
        """On a drive that was unplugged. The run says so and frees the page,
        and startup, which waited for the answer, goes on."""
        seed_strings("", base_text=STOCK)
        _load(window)
        went_on = []
        monkeypatch.setattr(type(window), "_start_startup_sync", lambda self: went_on.append(1))
        monkeypatch.setattr(type(window), "_maybe_show_whats_new", lambda self: None)
        window._startup_gate_pending = startup_waits

        def gone():
            raise FileNotFoundError("[WinError 3] X:")

        def unplug():
            patch.setattr(AppSettings, "get_cache_dir", staticmethod(gone))
            window._continue_startup_after_update_gate()

        with monkeypatch.context() as patch:
            game.while_open[tr(APPLY)] = unplug
            _apply(window)
            assert _wait_until_idle(window)
        assert game.written == "" and _page_is_free(window)
        assert "[WinError 3] X:" in " ".join(game.told + game.boxes)
        assert went_on == [1] * startup_waits
        # The tab looks for that folder again as the generation ends.
        assert [str(error) for error in slot_errors] == ["[WinError 3] X:"]
        slot_errors.clear()

    def test_generate_stays_lit(self, window, game):
        """Nothing was generated, so the Enhancements tab still offers it."""
        _fresh_dataforge_cache(game)
        window.enhancements_tab._on_generate_enhancements_clicked()
        assert _wait_until_idle(window)
        assert not window.enhancements_tab._generate_enhancements_btn.isEnabled()
        _lose_base_ini(window)
        window.enhancements_tab.mark_enhancements_dirty()
        game.let_go.clear()
        window.enhancements_tab._on_generate_enhancements_clicked()
        assert pump_until(lambda: game.ran.count(GLOBAL_INI) == 2)
        window._p4k_progress.reject()
        assert _wait_until_idle(window)
        assert window.enhancements_tab._generate_enhancements_btn.isEnabled()

    @pytest.mark.parametrize("how", ["refused", "stopped"])
    def test_a_new_cache_folder_says_how_it_ended(self, window, game, tmp_path, how):
        """Its status went on saying that the cache is extracted again, and the
        card on the Enhancements tab that all is up to date."""
        _fresh_dataforge_cache(game)
        seed_strings("", base_text=STOCK)
        _load(window)
        tab = window.enhancements_tab
        tab._on_generate_enhancements_clicked()
        assert _wait_until_idle(window)
        assert not tab._generate_enhancements_btn.isEnabled()
        _lose_base_ini(window)
        AppSettings.set_cache_dir(tmp_path / "another cache")
        game.let_go.clear()
        window._on_cache_dir_changed("another cache")
        assert pump_until(lambda: game.ran)
        if how == "stopped":
            window._p4k_progress.reject()
        else:
            game.fail_with = pak_extractor.P4kLockedError("Data.p4k is in use")
            game.let_go.set()
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI]
        assert window.statusBar().currentMessage() == tr(
            "extract.p4k_stopped" if how == "stopped" else "extract.dataforge_extraction_failed")
        assert tab._bar_title.text() == tr("enhancements.forge_status_not_extracted")
        assert tab._generate_enhancements_btn.isEnabled()

    @pytest.mark.parametrize("where", ["the extraction", "the load", "the run", "the click"])
    def test_an_error_nobody_expected(self, window, game, monkeypatch, slot_errors, where):
        """Whatever it was, it does not leave the page busy, nor everything
        locked, until a restart."""
        def broken(*_args, **_kwargs):
            raise RuntimeError("out of the blue")

        if where == "the extraction":       # as it ends, before its strings load
            monkeypatch.setattr(window.config_tab, "_refresh_p4k_status", broken)
        elif where == "the load":
            monkeypatch.setattr(window, "_recompute_owned", broken)
        else:
            if where == "the click":        # nothing to wait for first
                seed_strings("", base_text=STOCK)
                _load(window)
            monkeypatch.setattr(window.enhancements_tab, "mark_enhancements_clean", broken)
        _apply(window)
        assert _wait_until_idle(window)
        assert [str(error) for error in slot_errors] == ["out of the blue"]
        slot_errors.clear()
        assert game.written == "" and window._after_base_ini is None
        assert not window._job_running() and _page_is_free(window)
        assert window.config_tab.channel_combo.isEnabled()

    def test_no_load_starts_while_the_window_closes(self, window):
        seed_strings("", base_text=STOCK)
        window._close_committed = True
        try:
            assert window._load_strings_first(window._run_enhancements_pipeline) is False
        finally:
            window._close_committed = False
        assert window._loader_worker is None and window._after_base_ini is None

    def test_one_that_is_refused_leaves_nothing_waiting(self, window, game, monkeypatch):
        """While the window closes, say."""
        monkeypatch.setattr(window, "_run_p4k_extraction", lambda: False)
        assert window._extract_base_ini_first(window._run_enhancements_pipeline) is False
        assert window._after_base_ini is None

    def test_another_click_then_goes_through(self, window, game):
        game.let_go.clear()
        _apply(window)
        assert pump_until(lambda: game.ran)
        window._p4k_progress.reject()
        self._assert_the_run_ended(window, game)
        game.let_go.set()
        _apply(window)
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI, GLOBAL_INI, DATAFORGE]
        assert "k_one=Stock one" in game.written


class TestTheRunIsOneJob:
    """From the extraction through the load to the generation."""

    def test_what_it_depends_on_stays_locked(self, window, game, monkeypatch):
        """The load between the two extractions let go of the channel, and the
        run then went on for another one."""
        locked = []
        real = window._show_loading_progress

        def load(*args):
            real(*args)
            locked.append(not window.config_tab.channel_combo.isEnabled())

        monkeypatch.setattr(window, "_show_loading_progress", load)
        window.enhancements_tab._on_generate_enhancements_clicked()
        assert _wait_until_idle(window)
        assert locked == [True, False]      # the run's own strings, and the reload that ends it
        assert window.config_tab.channel_combo.isEnabled()

    def test_nothing_is_asked_or_cleared_while_it_waits(self, window, game):
        """A Yes to the extraction would be refused, and Clear Cache would take
        the base.ini the run goes on with."""
        seed_strings("", base_text=STOCK)
        pak_extractor._write_base_ini_stamp(_base_ini(), 999)       # outdated
        window._after_base_ini = lambda: None
        try:
            assert window._check_p4k_freshness() is False
            window.clear_cache()
        finally:
            window._after_base_ini = None
        assert game.asked == [] and _base_ini().exists()
        assert window.statusBar().currentMessage() == tr("dialogs.clear_cache_busy")

    def test_a_tick_not_saved_yet_is_still_built(self, window, game, monkeypatch):
        """The generation's launch saves the ticks, which the tab refuses while
        locked. With a DataForge cache that is up to date it starts at once.
        An apply after it saves them too, which is too late to build them."""
        _fresh_dataforge_cache(game)
        built = []
        real = main_window.EnhancementsGeneratorWorker
        monkeypatch.setattr(main_window, "EnhancementsGeneratorWorker",
                            lambda **how: built.append(how["categories"]) or real(**how))
        window.enhancements_tab._enhancements_checkboxes["missions"].setChecked(True)
        window.enhancements_tab._on_generate_enhancements_clicked()
        assert _wait_until_idle(window)
        assert game.ran == [GLOBAL_INI]
        assert ["mission_rewards" in categories for categories in built] == [True]


class TestTheOtherStarts:
    @pytest.mark.parametrize("apply_when_done", [True, False])
    def test_the_enhancements_tab(self, window, game, apply_when_done):
        """And it keeps its own end: on to the game only with its box ticked."""
        AppSettings.set_apply_when_done(apply_when_done)
        window.enhancements_tab._on_generate_enhancements_clicked()
        assert _wait_until_idle(window)
        assert game.told == [] and game.ran == [GLOBAL_INI, DATAFORGE]
        assert ("k_one=Stock one" in game.written) is apply_when_done
        assert AppSettings.enhancements_built_from_current_dataforge()
        assert window._tab_run_active is False

    def test_the_blueprint_tracker(self, window, game):
        """It ticks Missions too, which the real generator finds nothing for."""
        window.blueprint_tracker_tab.generate_requested.emit()
        assert _wait_until_idle(window)
        assert game.told == [] and game.ran == [GLOBAL_INI, DATAFORGE]
        assert AppSettings.get_enhancement_category_enabled("missions")

    def test_after_clear_cache_kept_the_dataforge_cache(self, window, game):
        """Clear Cache takes base.ini and asks about the DataForge cache on its
        own. Kept and up to date, it is not extracted again."""
        _fresh_dataforge_cache(game)
        _apply(window)
        assert _wait_until_idle(window)
        assert game.told == [] and game.ran == [GLOBAL_INI]
        assert "k_one=Stock one" in game.written

    def test_a_new_dataforge_cache_folder(self, window, game):
        """Its re-extraction ends in a generation as well, and in no apply."""
        window._on_cache_dir_changed("anywhere")
        assert _wait_until_idle(window)
        assert game.told == [] and game.ran == [GLOBAL_INI, DATAFORGE]
        assert AppSettings.enhancements_built_from_current_dataforge()
        assert game.written == ""

    @pytest.mark.parametrize("what", ["Data.p4k", "unp4k.exe"])
    def test_with_nothing_to_extract_with_the_dataforge_run_says_so(
        self, window, game, tmp_path, monkeypatch, what
    ):
        """As before: one box, from the run itself."""
        def missing(*_args, **_how):
            game.ran.append(DATAFORGE)
            raise FileNotFoundError(f"{what} not found")

        monkeypatch.setattr(pak_extractor, "extract_dataforge", missing)
        if what == "Data.p4k":
            (game.channel_dir / what).unlink()
        else:
            monkeypatch.setattr(AppSettings, "get_unp4k_exe_path",
                                staticmethod(lambda: tmp_path / what))
        window._run_enhancements_pipeline()
        assert _wait_until_idle(window)
        assert game.ran == [DATAFORGE]
        assert any(f"{what} not found" in text for text in game.told)


GERMAN = "german"
GERMAN_STOCK = "k_one=Eins\nk_two=Zwei\n"
FAILED = "dialogs.language_download_failed"


class _Downloads:
    """The stand-in for the fetch of a language's file."""

    def __init__(self):
        self.asked: list[Path] = []
        self.let_go = threading.Event()
        self.let_go.set()
        self.fail_with: Exception | None = None

    def fetch(self, _source, dest):
        self.asked.append(Path(dest))
        assert self.let_go.wait(30)
        if self.fail_with is not None:
            raise self.fail_with
        _write_german(Path(dest))
        return True


def _write_german(path, text=GERMAN_STOCK) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _german(channel=None):
    return AppSettings.get_base_ini_leaf(GERMAN, channel)


def _shown(window) -> list:
    return [entry.original_value for entry in window.entries]


@pytest.fixture
def downloads(window, monkeypatch):
    """German is selected, and the channel has only the English strings."""
    downloads = _Downloads()
    monkeypatch.setattr("src.utils.updater.fetch_language_base", downloads.fetch)
    seed_strings("", base_text=STOCK)
    pak_extractor._write_base_ini_stamp(_base_ini(), 3)
    AppSettings.set_selected_language(GERMAN)
    _load(window)
    yield downloads
    downloads.let_go.set()
    assert pump_until(lambda: window._lang_check_worker is None
                      and window._lang_dl_worker is None, seconds=30)


class TestARunWithoutTheLanguagesFile:
    """With another language selected generation reads that language's own
    base.ini, a download, and failed with "base.ini not found" after the whole
    DataForge extraction where the channel had none (#757)."""

    def _assert_it_ended(self, window, game, *told):
        assert _wait_until_idle(window)
        assert game.told == list(told)
        assert game.written == ""
        assert window._after_base_ini is None and window._language_progress is None
        assert _page_is_free(window)
        assert window.enhancements_tab._generate_enhancements_btn.isEnabled()

    def test_it_is_fetched_first_and_applied(self, window, game, downloads, monkeypatch):
        locked = []
        real = window._show_loading_progress
        monkeypatch.setattr(window, "_show_loading_progress", lambda *args: (
            real(*args), locked.append(not window.config_tab.channel_combo.isEnabled())))
        _apply(window)
        assert _wait_until_idle(window)
        assert locked == [True, False]      # its own strings, and the reload that ends it
        assert game.told == [] and game.asked == [tr(APPLY)]
        assert downloads.asked == [_german()]
        assert game.ran == [DATAFORGE]
        assert "k_one=Eins" in game.written
        assert _shown(window) == ["Eins", "Zwei"]
        assert AppSettings.enhancements_built_from_current_dataforge(GERMAN)
        assert _page_is_free(window)

    def test_one_that_is_there_is_not_fetched_again(self, window, game, downloads):
        _write_german(_german())
        _apply(window)
        assert _wait_until_idle(window)
        assert downloads.asked == [] and game.ran == [DATAFORGE]

    def test_on_a_first_start_global_ini_comes_first(self, window, game, downloads):
        """Neither file is there. The tags are made from the English one."""
        _lose_base_ini(window)
        _apply(window)
        assert _wait_until_idle(window)
        assert game.told == [] and downloads.asked == [_german()]
        assert game.ran == [GLOBAL_INI, DATAFORGE]
        assert "k_one=Eins" in game.written

    def test_a_download_that_fails_ends_it_at_once(self, window, game, downloads):
        """In one box, before the DataForge extraction and not minutes after it."""
        downloads.fail_with = OSError("no network")
        _apply(window)
        self._assert_it_ended(window, game, tr(FAILED, language=GERMAN))
        assert game.ran == [] and game.asked == [tr(APPLY)]
        assert window.statusBar().currentMessage() == tr(
            "status_bar.enhancement_generation_failed")

        downloads.fail_with = None
        _apply(window)
        assert _wait_until_idle(window)
        assert "k_one=Eins" in game.written

    def test_the_table_has_it_when_the_run_fails_after_it(self, window, game, downloads,
                                                          monkeypatch):
        def locked(*_args, **_how):
            raise pak_extractor.P4kLockedError("Data.p4k is in use")

        monkeypatch.setattr(pak_extractor, "extract_dataforge", locked)
        _apply(window)
        assert _wait_until_idle(window)
        assert "Data.p4k is in use" in game.told[0] and game.written == ""
        assert _shown(window) == ["Eins", "Zwei"]

    def test_no_source_for_the_language(self, window, game, downloads, monkeypatch):
        """Korean until its file is mapped."""
        monkeypatch.setattr(AppSettings, "get_language_base_url", staticmethod(lambda _lang: ""))
        no_source = tr("dialogs.language_no_url", language=GERMAN)
        _apply(window)
        self._assert_it_ended(window, game, no_source)
        window.enhancements_tab._on_generate_enhancements_clicked()
        self._assert_it_ended(window, game, no_source, no_source)
        assert downloads.asked == [] and game.ran == []
        assert window._tab_run_active is False

    def test_an_error_nobody_expected(self, window, game, downloads, monkeypatch, slot_errors):
        def broken(*_args):
            raise RuntimeError("out of the blue")

        monkeypatch.setattr(AppSettings, "sync_global_source_path", staticmethod(broken))
        _apply(window)
        self._assert_it_ended(window, game)
        assert [str(error) for error in slot_errors] == ["out of the blue"]
        slot_errors.clear()
        assert window.config_tab.channel_combo.isEnabled()

    def test_nothing_is_fetched_while_the_window_closes(self, window, downloads):
        window._close_committed = True
        try:
            assert window._fetch_language_first(window._run_enhancements_pipeline) is False
        finally:
            window._close_committed = False
        assert downloads.asked == [] and window._language_progress is None

    def test_esc_ends_the_run_and_the_table_still_gets_the_file(self, window, game, downloads):
        downloads.let_go.clear()
        _apply(window)
        assert pump_until(lambda: downloads.asked)
        assert not window.config_tab.channel_combo.isEnabled()
        window._language_progress.reject()
        self._assert_it_ended(window, game)
        assert window.config_tab.channel_combo.isEnabled()
        assert window.statusBar().currentMessage() == tr(
            "status_bar.enhancement_generation_stopped")
        downloads.let_go.set()
        assert pump_until(lambda: _shown(window) == ["Eins", "Zwei"])
        assert _wait_until_idle(window)
        assert game.ran == [] and game.written == ""

    def test_startups_check_is_fetching_it_already(self, window, game, downloads):
        """And a load that ends meanwhile does not send the run on without it."""
        downloads.let_go.clear()
        window._check_language_translation_at_startup()
        _apply(window)
        window._on_loading_finished([], {}, [])
        assert game.ran == []
        downloads.let_go.set()
        assert _wait_until_idle(window)
        assert downloads.asked == [_german()] and game.told == []
        assert "k_one=Eins" in game.written

    def test_the_dataforge_extraction_by_itself(self, window, game, downloads):
        """It ends in a generation. The new cache is kept whatever comes of it."""
        downloads.fail_with = OSError("no network")
        downloads.let_go.clear()
        window._on_cache_dir_changed("anywhere")
        assert pump_until(lambda: window._language_progress is not None)
        assert window._forge_progress_dialog is None        # one dialog at a time
        downloads.let_go.set()
        self._assert_it_ended(window, game, tr(FAILED, language=GERMAN))
        assert game.ran == [DATAFORGE]

        downloads.fail_with = None
        window._on_cache_dir_changed("anywhere")
        assert _wait_until_idle(window)
        assert AppSettings.enhancements_built_from_current_dataforge(GERMAN)


class TestASwitchToAChannelWithoutTheLanguagesFile:
    """The table turned English there until the next start (#757)."""

    @pytest.fixture(autouse=True)
    def on_live(self, window, game, downloads):
        """LIVE has the German file. PTU is installed and has nothing yet."""
        _write_german(_german(), "k_one=LIVE eins\n")
        AppSettings.sync_global_source_path("for the test")
        _load(window)
        ptu = game.channel_dir.parent / "PTU"
        ptu.mkdir()
        (ptu / "Data.p4k").write_bytes(b"p4k")

    def _switch(self, window, channel="PTU"):
        AppSettings.set_active_channel(channel)
        window._on_channel_changed(channel)

    def test_it_is_fetched_and_shown(self, window, game, downloads):
        self._switch(window)
        assert _wait_until_idle(window)
        assert downloads.asked == [_german("PTU")] and game.told == []
        assert _shown(window) == ["Eins", "Zwei"]
        # As for a channel that had it: the extraction, then the enhancements.
        assert game.asked == [tr(EXTRACT), tr(CATEGORIES)]
        self._switch(window, "LIVE")
        assert _wait_until_idle(window)
        assert len(downloads.asked) == 1 and _shown(window) == ["LIVE eins"]

    def test_the_channel_is_locked_meanwhile(self, window, game, downloads):
        """And let go of with nothing to extract after it."""
        ptu_base = AppSettings.get_base_ini_leaf(AppSettings.DEFAULT_LANGUAGE, "PTU")
        ptu_base.parent.mkdir(parents=True)
        ptu_base.write_text(STOCK, encoding="utf-8")
        pak_extractor._write_base_ini_stamp(ptu_base, 3)
        downloads.let_go.clear()
        self._switch(window)
        assert game.asked == [] and not window.config_tab.channel_combo.isEnabled()
        downloads.let_go.set()
        assert _wait_until_idle(window)
        assert game.asked == [] and window.config_tab.channel_combo.isEnabled()

    def test_an_error_meanwhile_does_not_keep_the_file_from_the_table(
        self, window, game, downloads
    ):
        """One in another load ends what waits (_ends_its_run_on_an_error)."""
        downloads.let_go.clear()
        self._switch(window)
        window._after_base_ini = None
        downloads.let_go.set()
        assert pump_until(lambda: _shown(window) == ["Eins", "Zwei"])

    def test_closed_while_it_says_that_the_download_failed(self, window, game, downloads,
                                                           monkeypatch):
        """The tray menu's Quit. Nothing is asked after it."""
        monkeypatch.setattr(window, "_warn_about_language",
                            lambda *_args: setattr(window, "_close_committed", True))
        downloads.fail_with = OSError("no network")
        self._switch(window)
        assert pump_until(lambda: window._close_committed)
        window._close_committed = False
        assert game.asked == [] and game.ran == []

    def test_a_download_that_fails_shows_english(self, window, game, downloads):
        downloads.fail_with = OSError("no network")
        self._switch(window)
        assert _wait_until_idle(window)
        assert game.told == [tr(FAILED, language=GERMAN)]
        assert game.asked == [tr(EXTRACT)]
        assert _shown(window) == ["Stock one", "Stock two"]

    def test_no_source_shows_english_and_says_nothing(self, window, game, downloads, monkeypatch):
        monkeypatch.setattr(AppSettings, "get_language_base_url", staticmethod(lambda _lang: ""))
        self._switch(window)
        assert _wait_until_idle(window)
        assert game.told == [] and downloads.asked == []
        assert _shown(window) == ["Stock one", "Stock two"]

    def test_esc_goes_on_in_english_until_it_is_there(self, window, game, downloads):
        downloads.let_go.clear()
        self._switch(window)
        assert pump_until(lambda: downloads.asked)
        window._language_progress.reject()
        assert pump_until(lambda: _shown(window) == ["Stock one", "Stock two"])
        assert _wait_until_idle(window)
        downloads.let_go.set()
        assert pump_until(lambda: _shown(window) == ["Eins", "Zwei"])
        assert _wait_until_idle(window)
        assert game.told == []

    @pytest.mark.parametrize("ptu_has_it", [True, False])
    def test_the_check_for_the_channel_before_is_not_taken_for_this_one(
        self, window, game, downloads, ptu_has_it
    ):
        """LIVE's own check still runs. It put LIVE's strings on PTU."""
        if ptu_has_it:
            _write_german(_german("PTU"), "k_one=PTU eins\n")
        AppSettings.set_enhancements_stamp("a build", GERMAN)
        live = AppSettings.get_enhancements_dir(GERMAN)
        downloads.let_go.clear()
        window._check_language_translation_at_startup()
        self._switch(window)
        downloads.let_go.set()
        assert pump_until(lambda: window._lang_check_worker is None)
        assert _wait_until_idle(window)
        assert downloads.asked == [_german("LIVE")] + [_german("PTU")] * (not ptu_has_it)
        assert _shown(window) == (["PTU eins"] if ptu_has_it else ["Eins", "Zwei"])
        assert AppSettings.get_source_path(AppSettings.SOURCE_GLOBAL) == str(_german("PTU"))
        # LIVE's set was made from the file this one replaced.
        assert (live / AppSettings.ENHANCEMENTS_STAMP_NAME).read_text().strip() == ""

    def test_a_new_data_folder(self, window, game, downloads, tmp_path):
        AppSettings.set_user_data_dir(tmp_path / "another folder")
        window._on_data_dir_changed("another folder")
        assert _wait_until_idle(window)
        assert downloads.asked == [_german()] and game.told == []
        assert _shown(window) == ["Eins", "Zwei"]


class TestWhileTheLanguagesFileIsFetched:
    def test_a_language_switch_is_one_job(self, window, game, downloads):
        """With its dialog closed, Generate fetched the same file beside it, and
        a channel switch got the strings of the channel before."""
        downloads.let_go.clear()
        window._apply_language_base_source(GERMAN)
        assert window._job_running() and not window.config_tab.channel_combo.isEnabled()
        downloads.let_go.set()
        assert _wait_until_idle(window)
        assert window.config_tab.channel_combo.isEnabled()
        assert _shown(window) == ["Eins", "Zwei"]

    @pytest.mark.parametrize("has_it", [True, False])
    def test_startups_check_that_fails(self, window, game, downloads, caplog, has_it):
        """It says so only where English takes the language's place, and once."""
        if has_it:
            _write_german(_german())
        downloads.fail_with = OSError("no network")
        window._check_language_translation_at_startup()
        assert pump_until(lambda: window._lang_check_worker is None)
        pump_until(lambda: game.told, seconds=1)
        assert game.told == [tr(FAILED, language=GERMAN)] * (not has_it)
        assert [r.levelname for r in caplog.records if "no network" in r.getMessage()] == [
            "WARNING"]
