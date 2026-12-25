"""Safe construction of a real ``MainWindow`` for tests.

Most GUI tests here drive a small widget, or the real unbound method against a
lightweight stub (see tests/test_ui_mode.py). A couple of properties can only
be observed on the fully assembled window, though, and building one in-process
turned out to have three separate ways of taking the whole pytest run down.
Each was found by hitting it, so they live here rather than being rediscovered
by whoever writes the third such file:

* ``showEvent`` kicks off the real startup work, including the
  ``AppUpdateCheckWorker`` network thread. That raced teardown and killed the
  process with a heap corruption (0xc0000374, faulthandler naming the thread).
  ``_maybe_start_first_run_tutorial`` is stubbed out to prevent it.
* ``MainWindow`` installs an error-dialog handler on the ROOT logger, which
  outlives the window. A later log record fires a Qt signal at it, and an
  ERROR record tries to open a modal dialog with nobody to dismiss it, hanging
  the session at exit. It has to be detached on the way out.
* Destroying a ``MainWindow`` mid-session is unsafe full stop. It owns timers,
  a model and a child tree Qt goes on touching, and ``close()`` +
  ``deleteLater()`` crashed roughly 1 run in 4 with an access violation;
  draining ``DeferredDelete`` explicitly made it 3 in 6. Windows are hidden
  and kept alive for the process instead, held in ``_LIVE_WINDOWS`` so
  Python's garbage collector can't delete the C++ object by the back door.
  That only holds while the run's one QApplication lives, which
  tests/conftest.py guarantees. Before it did, each GUI module's own app was
  destroyed at the end of that module and took these windows with it, and
  once the first app was gone PyQt6 could no longer tell when Qt deleted a
  child it had created itself (see the ``qapp`` fixture in tests/conftest.py).

Settings, user-data and cache directories are all redirected into the caller's
tmp path, so construction touches nothing real.

Prefer the stub in tests/test_ui_mode.py where it can observe what you need;
reach for this only when the behaviour is a property of the whole window.
"""
from __future__ import annotations

import logging

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from src.utils.settings import AppSettings

# Every window built by the tests, kept alive for the whole session. See the
# third bullet above: dropping the last reference is itself the crash.
_LIVE_WINDOWS: list = []


def build_main_window(tmp_dir, patch, mode: str, language: str | None = None):
    """Build a real MainWindow redirected entirely into ``tmp_dir``.

    ``patch`` is a MonkeyPatch whose undo is guaranteed by the caller (use
    ``pytest.MonkeyPatch.context()`` for a module-scoped fixture; the built-in
    ``monkeypatch`` fixture is fine for a function-scoped one). It must not be
    a bare ``pytest.MonkeyPatch()`` with ``undo()`` called after a ``yield``:
    a failure during construction would then skip the undo and leave the
    settings backend redirected for every later test in the session.

    ``language``, when given, is saved as the selected language before the
    window is built, as a start with that language saved finds it. The
    caller sets ``i18n`` to the same language first, as ``main()`` does, and
    puts it back afterwards (the ``english_ui`` fixture restores it).
    """
    shared = QSettings(str(tmp_dir / "reg.ini"), QSettings.Format.IniFormat)
    patch.setattr(AppSettings, "settings", staticmethod(lambda: shared))
    AppSettings.set_user_data_dir(tmp_dir / "data")
    AppSettings.set_cache_dir(tmp_dir / "cache")
    # The game install too. With nothing saved, get_game_install_path falls
    # back to the old installer's registry key and a scan of common install
    # folders, which on a developer's PC find their real game, and
    # MainWindow.__init__ then runs ensure_user_cfg_language on that
    # channel's real user.cfg. The temp root has no channel folder, so the
    # window resolves inside tmp_dir and that call skips.
    AppSettings.set_sc_install_root(str(tmp_dir / "sc"))
    AppSettings.set_ui_mode(mode)
    if language is not None:
        AppSettings.set_selected_language(language)

    from src.gui.main_window import MainWindow

    patch.setattr(MainWindow, "_maybe_start_first_run_tutorial",
                  lambda self: None)

    window = MainWindow()
    _LIVE_WINDOWS.append(window)
    return window


# What seed_strings writes to base.ini unless it is handed other text.
STOCK_STRINGS = "k_one=Stock one\nk_two=Stock two\n"


def seed_strings(user_text: str, base_text: str = STOCK_STRINGS):
    """The active channel's base.ini and user.ini, with the sources pointed
    at them, so a window's load has strings. Returns user.ini's path."""
    base = AppSettings.get_base_ini_path()
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text(base_text, encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
    user_ini = AppSettings.get_user_ini_path()
    user_ini.parent.mkdir(parents=True, exist_ok=True)
    user_ini.write_text(user_text, encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(user_ini))
    return user_ini


def not_retired() -> list:
    """The windows built here that still take what is logged, which
    ``retire_main_window`` ends."""
    handlers = logging.getLogger().handlers
    return [window for window in _LIVE_WINDOWS
            if getattr(window, "_error_dialog_handler", None) in handlers]


def retire_main_window(window) -> None:
    """Detach the root-logger handlers, wait for the already-applied check, drop
    a save of edits that is still to come and hide the window. Never destroys it.

    The check (``AppliedStateWorker``) reads ``AppSettings`` on its own thread.
    Left running, it could still be reading when the next test's monkeypatch
    teardown swapped the settings store, and Windows killed the run with an
    access violation in ``_compute_already_applied``. ``closeEvent`` settles it
    the same way; a retired window is never closed, so it is settled here.
    Reported by CircuitGuy on #615."""
    settle = getattr(window, "_settle_applied_state_check", None)
    if settle is not None:
        settle()
    # An edit still waiting to be written to user.ini would be, in a later
    # test's event loop.
    edits_timer = getattr(window, "_edits_timer", None)
    if edits_timer is not None:
        edits_timer.stop()
    handler = getattr(window, "_error_dialog_handler", None)
    if handler is not None:
        logging.getLogger().removeHandler(handler)
    # Its Log tab's handler too: every line logged for the rest of the run
    # would add a row to each retired window's list and start its refresh
    # timer at 0 ms, and with fifty such windows that stream of events kept
    # Windows from ever firing a later test's short timer (the overlay's
    # focus hand-back on CI, #711).
    log_tab = getattr(window, "log_tab", None)
    if log_tab is not None:
        log_tab.remove_handler()
    window.hide()
    QApplication.processEvents()
