"""#662: closing Smart Citizen while the update check still waits for GitHub
ends it cleanly, and nothing the check says afterwards is acted on.

The check runs at every start and from Check for Updates, and its request can
take ``REQUEST_TIMEOUT_SECONDS`` to give up. Its ``QThread`` had the window as
its Qt parent, so a close meanwhile deleted it while it ran, and Qt aborted
the process (exit code 0xC0000409) instead of letting it exit. An update's
download, the Config tab's install scan and the Test Plan's Discord post were
given a parent inside the window too, and a close during them ended the same
way. A thread with no parent, as every other worker is, ends with the process.

``TestTheProcessExits`` closes a real window in a process of its own, which
the abort needs (it takes the whole process down), and reads its exit code.
The workers that ask a website for the overlay are held there too: closing
waited for their answers with the window on the screen (#801).
``TestTheWebWorkersAreAskedToStop`` covers how they are asked and waited for.
``TestAnAnswerDuringTheClose``: Qt still delivers an answer queued before the
window closed. ``TestNoWorkerHasAQtParent`` keeps the parent out of every
worker, a new one included.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt

import src.gui.main_window as main_window
from src.gui import workers
from src.gui.main_window import MainWindow
from src.utils import uex_shops
from src.utils.app_updater import AppUpdateDownloadWorker
from src.utils.settings import AppSettings

pytestmark = pytest.mark.regression

REPO = Path(__file__).resolve().parent.parent

# What the child prints as it closes the window, with the threads running then.
_CLOSING = "CLOSING THE WINDOW DURING: "
# A held call outlasts the parent's patience, so a close that waited for its
# thread fails the test as an abort does.
_HELD_S = 600
_CHILD_TIMEOUT_S = 120

# Each thread that had a parent in the window: how it starts, and where it is held.
_THREADS = {
    "check": (lambda w: w._start_post_tutorial_tasks(),
              lambda w: w._update_check_worker),
    "download": (lambda w: w._start_update_download(
                     "9.9.9", "https://example.invalid/page",
                     "https://example.invalid/SmartCitizen-9.9.9-Setup.exe", 1000),
                 lambda w: w._update_download_worker),
    "scan": (lambda w: w.config_tab._check_other_installs(),
             lambda w: w.config_tab._dupe_worker),
    "post": (lambda w: w._ensure_test_plan_dock().widget()._submit(),
             lambda w: w.test_plan_panel._submit_worker),
}


def _web_worker(attr: str, build) -> tuple:
    def start(window):
        setattr(window, attr, build(AppSettings.get_user_data_dir() / f"{attr}.json"))
        getattr(window, attr).start()
    return start, lambda window: getattr(window, attr)


# And each that asks a website for the overlay (the link waits for the browser
# instead, until it is cancelled).
_WEB_THREADS = {
    "shops": _web_worker("_uex_shop_worker", workers.UexShopDataWorker),
    "prices": _web_worker("_uex_commodity_worker", workers.UexCommodityDataWorker),
    "distances": _web_worker("_uex_distance_worker",
                             lambda path: workers.UexDistanceWorker(path, {(1, 2)})),
    "hangar": _web_worker("_hangar_worker", workers.ExecHangarTimingWorker),
    "loadout": _web_worker("_bs_loadout_worker",
                           lambda path: workers.BattlestationsLoadoutWorker("MISC_X", "")),
    "unlink": _web_worker("_bs_unlink_worker",
                          lambda path: workers.BattlestationsUnlinkWorker("x")),
}
_THREADS.update(_WEB_THREADS)


def _close_during(folder: str, *names: str) -> None:
    """Runs in the child process (see ``_run``): the end of ``main()`` on a
    real window, closed once each named thread is inside its blocking call."""
    import urllib.request

    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    from src.utils import exec_hangar, install_scanner
    from tests.gui_window import build_main_window

    held = []

    def hold(*args, **kwargs):
        held.append(args)
        time.sleep(_HELD_S)

    for module in (urllib.request, uex_shops, exec_hangar):
        module.urlopen = hold       # no request leaves this process
    install_scanner.scan_installs = hold
    AppSettings.get_test_webhook_url = staticmethod(lambda: "https://example.invalid/hook")

    app = QApplication([])
    window = build_main_window(Path(folder), pytest.MonkeyPatch(), "advanced")
    window.show()
    for name in names:
        _THREADS[name][0](window)

    def close_once_all_are_held():
        if len(held) < len(names):
            return
        timer.stop()
        running = [name for name in names if _THREADS[name][1](window).isRunning()]
        print(_CLOSING + " ".join(running), flush=True)
        window.close()

    timer = QTimer()
    timer.timeout.connect(close_once_all_are_held)
    timer.start(10)
    sys.exit(app.exec())


def _run(tmp_path, *names: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8",
               TEMP=str(tmp_path), TMP=str(tmp_path))
    return subprocess.run(
        [sys.executable, "-c",
         "import sys; from tests.test_close_while_threads_run import _close_during; "
         "_close_during(*sys.argv[1:])", str(tmp_path), *names],
        cwd=REPO, env=env, capture_output=True, encoding="utf-8", errors="replace",
        timeout=_CHILD_TIMEOUT_S,
    )


@pytest.mark.integration
class TestTheProcessExits:
    @pytest.mark.parametrize(
        "names", [("check",), ("download", "scan", "post"), tuple(_WEB_THREADS)], ids=" ".join)
    def test_a_close_meanwhile_exits_with_0_and_does_not_wait(self, tmp_path, names):
        run = _run(tmp_path, *names)
        output = run.stdout + run.stderr
        # The control: every one of them was still running at the close.
        assert _CLOSING + " ".join(names) in run.stdout, output
        assert run.returncode == 0, f"exit code {run.returncode & 0xFFFFFFFF:#x}\n{output}"


class TestAnAnswerDuringTheClose:
    """A slot run once the close is committed does nothing at all: no box
    with no window behind it, no rest of startup, no installer."""

    ANSWERS = {
        "_on_update_available": ("9.9.9", "https://example.invalid", "notes", "", 0),
        "_on_update_up_to_date": ("4.0.1",),
        "_on_update_check_error": ("URLError: no route",),
        "_on_update_download_finished": ("SmartCitizen-9.9.9-Setup.exe",),
        "_on_update_download_error": ("URLError: no route",),
        "_continue_startup_after_update_gate": (),
    }

    @pytest.mark.parametrize("slot", ANSWERS)
    @pytest.mark.parametrize("closing", [True, False], ids=["closing", "open"])
    def test_it_is_dropped(self, monkeypatch, slot, closing):
        for name in ("UpdateDialog", "QMessageBox", "QDesktopServices"):
            monkeypatch.setattr(main_window, name, MagicMock())
        me = MagicMock()
        me._close_committed = closing
        me._force_update_dialog = True
        me._startup_gate_pending = True
        me._apply_question_open = False     # no Apply question is being read

        getattr(MainWindow, slot)(me, *self.ANSWERS[slot])

        opened = (main_window.UpdateDialog.mock_calls + main_window.QMessageBox.mock_calls
                  + main_window.QDesktopServices.mock_calls)
        if closing:
            assert me.mock_calls == [] and opened == []
        else:
            assert me.mock_calls != []   # the control: an open window acts on it


class TestAnUpdatesDownloadIsAskedToStop:
    def test_closing_asks_and_does_not_wait(self):
        me = MagicMock()
        me._WORKERS_STOPPED_ON_CLOSE = ()
        MainWindow._request_stops_for_close(me)
        me._update_download_worker.requestInterruption.assert_called_once_with()
        me._update_download_worker.wait.assert_not_called()

    def test_with_no_download_there_is_nothing_to_ask(self):
        me = MagicMock()
        me._WORKERS_STOPPED_ON_CLOSE = ()
        me._update_download_worker = None
        MainWindow._request_stops_for_close(me)   # raises nothing

    def test_a_download_asked_to_stop_deletes_its_part_file(self, tmp_path, monkeypatch):
        """The real worker on a real thread: closing is the first caller of
        the stop it has always offered."""
        first_chunk, asked = threading.Event(), threading.Event()

        class Response:
            headers = {"Content-Length": "1000"}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, size):
                first_chunk.set()
                asked.wait(10)
                return b"x" * 10

        monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: Response())
        worker = AppUpdateDownloadWorker(
            "https://example.invalid/SmartCitizen-9.9.9-Setup.exe", 1000, dest_dir=tmp_path)
        finished, failed = [], []
        worker.download_finished.connect(finished.append, Qt.ConnectionType.DirectConnection)
        worker.download_error.connect(failed.append, Qt.ConnectionType.DirectConnection)
        worker.start()
        try:
            assert first_chunk.wait(10)
            assert [p.name for p in tmp_path.iterdir()] == ["SmartCitizen-9.9.9-Setup.exe.part"]
            worker.requestInterruption()
            asked.set()
            assert worker.wait(10_000)
        finally:
            asked.set()
            worker.requestInterruption()
            worker.wait()
        assert list(tmp_path.iterdir()) == []
        assert finished == [] and len(failed) == 1


class TestTheWebWorkersAreAskedToStop:
    def test_closing_asks_every_one_and_does_not_wait_yet(self):
        me = MagicMock()
        me._WORKERS_STOPPED_ON_CLOSE = ()
        me._WEB_WORKERS = MainWindow._WEB_WORKERS
        me._hangar_worker = None
        MainWindow._request_stops_for_close(me)
        for attr in set(MainWindow._WEB_WORKERS) - {"_hangar_worker"}:
            getattr(me, attr).requestInterruption.assert_called_once_with()
            getattr(me, attr).wait.assert_not_called()

    def test_they_share_one_short_wait_with_the_window_hidden(self, monkeypatch):
        """By a clock of the test's own: Windows' moves 15.6 ms at a time for Python 3.11."""
        clock = [100.0]
        monkeypatch.setattr(main_window, "time", SimpleNamespace(monotonic=lambda: clock[0]))

        def taking(seconds):
            def wait(ms):
                clock[0] += seconds
                return False
            return wait

        me = MagicMock()
        me._WEB_WORKERS = ("first", "none", "ended", "second", "third")
        me.none = None
        me.ended.isRunning.return_value = False
        me.first.wait.side_effect = taking(1.5)
        me.second.wait.side_effect = taking(0.6)    # past the end
        MainWindow._wait_for_web_workers(me)
        calls = [(name, *args) for name, args, _ in me.mock_calls
                 if name == "hide" or name.endswith(".wait")]
        assert calls == [("hide",), ("first.wait", 2000), ("second.wait", 500), ("third.wait", 0)]

    def test_with_none_running_the_window_is_left_alone(self):
        me = MagicMock()
        me._WEB_WORKERS = ("ended",)
        me.ended.isRunning.return_value = False
        MainWindow._wait_for_web_workers(me)
        me.hide.assert_not_called()

    @pytest.mark.parametrize("build", [workers.UexShopDataWorker, workers.UexCommodityDataWorker])
    def test_a_price_load_asked_to_stop_sends_no_further_request(
            self, tmp_path, monkeypatch, build):
        """The real worker on a real thread, asked during its first request."""
        asked, answer = [], threading.Event()
        first = threading.Event()

        def opener(url):
            asked.append(url)
            first.set()
            answer.wait(10)
            return b'{"status": "ok", "data": []}'

        monkeypatch.setattr(uex_shops, "default_opener", lambda user_agent: opener)
        worker = build(tmp_path / "prices.json")
        finished = []
        worker.finished.connect(lambda *result: finished.append(result),
                                Qt.ConnectionType.DirectConnection)
        worker.start()
        try:
            assert first.wait(10)
            worker.requestInterruption()
        finally:
            answer.set()
            assert worker.wait(10_000)
        assert len(asked) == 1 and finished == [(None, "")]
        assert list(tmp_path.iterdir()) == []


# ── The drift guard ──────────────────────────────────────────────────────────


def _sources() -> dict:
    return {path.relative_to(REPO).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
            for path in sorted((REPO / "src").rglob("*.py"))}


def _thread_classes(trees: dict) -> dict:
    """Every ``QThread`` subclass in *trees*, by name, a subclass of one included."""
    classes = {node.name: node for tree in trees.values() for node in ast.walk(tree)
               if isinstance(node, ast.ClassDef)}
    found = {"QThread": None}
    while True:
        more = {name: node for name, node in classes.items() if name not in found and any(
            getattr(base, "id", getattr(base, "attr", None)) in found for base in node.bases)}
        if not more:
            break
        found.update(more)
    del found["QThread"]
    return found


def _given_a_parent(trees: dict, names) -> list:
    """Where one of the classes *names* is built with ``self`` or ``parent=``."""
    return [f"{label}:{node.lineno}" for label, tree in trees.items() for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and getattr(node.func, "id", getattr(node.func, "attr", None)) in names
            and (any(getattr(arg, "id", None) == "self" for arg in node.args)
                 or any(keyword.arg == "parent" for keyword in node.keywords))]


class TestNoWorkerHasAQtParent:
    """The window deletes its Qt children as it goes, and Qt aborts the
    process when a ``QThread`` is deleted while it runs. So a worker gets no
    parent: hold it in an attribute, and have its finished slot reap it."""

    def test_none_is_built_with_one(self):
        trees = _sources()
        workers = _thread_classes(trees)
        # The scan sees the four that were, and a subclass of a subclass.
        assert {"AppUpdateCheckWorker", "AppUpdateDownloadWorker", "InstallScanWorker",
                "TestPlanSubmitWorker", "StaleWorkingFolderSweepWorker"} <= set(workers)
        assert _given_a_parent(trees, workers) == []

    def test_none_offers_to_take_one(self):
        taking = [name for name, node in _thread_classes(_sources()).items()
                  for item in node.body
                  if isinstance(item, ast.FunctionDef) and item.name == "__init__"
                  and "parent" in {a.arg for a in item.args.args + item.args.kwonlyargs}]
        assert taking == []

    def test_every_way_of_giving_one_is_seen(self):
        trees = {"x.py": ast.parse(
            "class Busy(QThread): pass\n"
            "class Busier(Busy): pass\n"
            "a = Busy(self)\n"
            "b = workers.Busier(url, self)\n"
            "c = Busy(deep=True, parent=window)\n"
            "d = Busy(url)\n"
            "e = Dialog(self)\n")}
        workers = _thread_classes(trees)
        assert set(workers) == {"Busy", "Busier"}
        assert _given_a_parent(trees, workers) == ["x.py:3", "x.py:4", "x.py:5"]
