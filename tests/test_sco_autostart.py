"""The overlay starting by itself, and how the game stands (4.0.1).

``GameWatch`` says when Star Citizen's window comes and goes, and ``MainWindow``
starts and stops the overlay on that, or with Smart Citizen, as the Overlay
tab's Auto start says. The tab's card also says which screen the game is on and
whether it is set to Borderless, which ``game_profile`` reads from the file the
game keeps its options in. No window is looked for and no real game folder read.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QPushButton

from src.gui.main_window import MainWindow
from src.gui.overlay_tab import OverlayStatus
from src.gui.sco_autostart import GameWatch, game_running
from src.utils import game_profile
from src.utils.game_profile import PROFILE_ATTRIBUTES, is_borderless, read_profile_attribute
from src.utils.settings import AppSettings

pytestmark = pytest.mark.unit

MANUAL, WITH_APP, WITH_GAME = AppSettings.SCO_START_MODES


# -- the watch --------------------------------------------------------------------

@pytest.fixture
def watch(qapp):
    game = SimpleNamespace(there=False, looks=0)

    def running():
        game.looks += 1
        return game.there

    w = GameWatch(running)
    w.game, w.heard = game, []
    w.started.connect(lambda: w.heard.append("started"))
    w.closed.connect(lambda: w.heard.append("closed"))
    yield w
    w.set_watching(False)


def test_it_says_when_the_game_comes_and_goes(watch):
    watch.set_watching(True)
    assert watch.is_watching() and watch.heard == []
    for there in (False, True, True, False, False, True):
        watch.game.there = there
        watch._timer.timeout.emit()
    assert watch.heard == ["started", "closed", "started"]


def test_a_game_already_running_counts_as_started(watch):
    watch.game.there = True
    watch.set_watching(True)
    assert watch.heard == ["started"]                                 # at once
    watch.set_watching(True)
    assert watch.heard == ["started"] and watch.game.looks == 1
    watch.set_watching(False)
    assert not watch.is_watching() and watch.heard == ["started"]     # off is not closed
    watch.set_watching(True)
    assert watch.heard == ["started", "started"]


def test_the_game_is_looked_for_by_its_window(monkeypatch):
    """Its window's class or title (``game_screen``), never its process."""
    monkeypatch.setattr("src.gui.sco_autostart.find_game_window", lambda: 4242)
    assert game_running() is True
    monkeypatch.setattr("src.gui.sco_autostart.find_game_window", lambda: 0)
    assert game_running() is False


# -- what starts the overlay --------------------------------------------------------

def test_the_start_mode_setting(tmp_profile):
    assert AppSettings.get_sco_start_mode() == MANUAL
    AppSettings.set_sco_start_mode(WITH_GAME)
    assert AppSettings.get_sco_start_mode() == WITH_GAME
    assert AppSettings.export_all_values()[AppSettings.SCO_START_MODE] == WITH_GAME
    AppSettings.settings().setValue(AppSettings.SCO_START_MODE, "whenever")
    assert AppSettings.get_sco_start_mode() == MANUAL
    assert AppSettings.profile_default_values()[AppSettings.SCO_START_MODE] == MANUAL


@pytest.fixture
def window(qapp, tmp_profile, monkeypatch):
    """A stand-in window: the real start and stop methods and the toolbar's
    real button, with the overlay itself left out."""
    me = MagicMock(_close_committed=False, _game_watch=None, _sco_started_by_game=False,
                   _sco_decoder_stopped=False, _borderless_read=(None, None))
    for name in ("_start_sco_by_itself", "_sync_game_watch", "_on_star_citizen_started",
                 "_on_star_citizen_closed", "_toggle_sco_overlay", "_stop_sco_overlay",
                 "_mirror_sco_running", "_sync_sco_btn_text", "_show_sco_status",
                 "_game_is_borderless", "_on_sco_decoder_failed"):
        setattr(me, name, getattr(MainWindow, name).__get__(me))
    me.sco_btn = QPushButton()
    me.sco_btn.setCheckable(True)
    me.sco_btn.toggled.connect(me._toggle_sco_overlay)
    game = me.game = SimpleNamespace(there=False)

    def make(parent=None):
        assert parent is me
        return GameWatch(lambda: game.there)

    monkeypatch.setattr("src.gui.sco_autostart.GameWatch", make)
    yield me
    if me._game_watch is not None:
        me._game_watch.set_watching(False)


def _looks(window, there):
    window.game.there = there
    window._game_watch._timer.timeout.emit()
    return window.sco_btn.isChecked()


@pytest.mark.parametrize("mode, on, watching", [
    (MANUAL, False, False), (WITH_APP, True, False), (WITH_GAME, False, True)])
def test_what_each_choice_does_at_startup(window, english_ui, mode, on, watching):
    AppSettings.set_sco_start_mode(mode)
    window._start_sco_by_itself()
    assert window.sco_btn.isChecked() is on
    assert (window._game_watch is not None and window._game_watch.is_watching()) is watching
    assert window._sco_overlay.start.call_count == int(on)
    # The button a click goes through says what the next click does.
    assert window.sco_btn.text() == ("Stop Overlay" if on else "")


def test_with_star_citizen_it_starts_and_stops_with_the_game(window):
    AppSettings.set_sco_start_mode(WITH_GAME)
    window._start_sco_by_itself()
    assert _looks(window, True) is True
    assert _looks(window, False) is False
    assert window._sco_overlay.stop.call_count == 1
    assert _looks(window, True) is True                               # and again next time


def test_an_overlay_the_player_stopped_stays_off_until_the_next_game(window):
    AppSettings.set_sco_start_mode(WITH_GAME)
    window._start_sco_by_itself()
    _looks(window, True)
    window.sco_btn.setChecked(False)
    assert _looks(window, True) is False
    assert _looks(window, False) is False
    assert _looks(window, True) is True


def test_an_overlay_the_player_started_outlives_the_game(window):
    AppSettings.set_sco_start_mode(WITH_GAME)
    window._start_sco_by_itself()
    window.sco_btn.setChecked(True)                                   # before the game
    assert _looks(window, True) and _looks(window, False)
    window.sco_btn.setChecked(False)
    _looks(window, True)                                              # this one starts it
    window.sco_btn.setChecked(False)
    window.sco_btn.setChecked(True)                                   # and the player does again
    assert _looks(window, False) is True


def test_picking_it_while_the_game_runs_starts_it_now(window):
    window.game.there = True
    AppSettings.set_sco_start_mode(WITH_GAME)
    window._sync_game_watch()
    assert window.sco_btn.isChecked()
    AppSettings.set_sco_start_mode(MANUAL)
    window._sync_game_watch()
    assert not window._game_watch.is_watching() and window.sco_btn.isChecked()


def test_no_watch_while_closing(window):
    AppSettings.set_sco_start_mode(WITH_GAME)
    window._close_committed = True
    window._sync_game_watch()
    assert window._game_watch is None


def test_nothing_starts_it_once_the_app_has_closed(window):
    """Quit in the tray menu while a startup box (What's New) is open: the box
    goes, the rest of startup runs, and the overlay opened on a closed app."""
    AppSettings.set_sco_start_mode(WITH_APP)
    window._startup_gate_pending = True
    window._maybe_show_whats_new.side_effect = lambda: setattr(window, "_close_committed", True)
    MainWindow._continue_startup_after_update_gate(window)
    assert not window.sco_btn.isChecked()
    window._sco_overlay.start.assert_not_called()


def test_the_startup_asks_for_it_once_the_update_check_is_over():
    me = MagicMock(_startup_gate_pending=True, _close_committed=False,
                   _apply_question_open=False)
    MainWindow._continue_startup_after_update_gate(me)
    me._start_sco_by_itself.assert_called_once_with()
    MainWindow._continue_startup_after_update_gate(me)
    me._start_sco_by_itself.assert_called_once_with()


def test_closing_ends_the_watch_and_the_box_before_the_overlay():
    """In this order: with either still there, something could start the
    overlay, or bring its windows back, after it was stopped."""
    import ast
    import inspect
    import textwrap
    tree = ast.parse(textwrap.dedent(inspect.getsource(MainWindow.closeEvent)))
    calls = [ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)]
    lines = {ast.unparse(node.func): node.lineno for node in ast.walk(tree)
             if isinstance(node, ast.Call)}
    for before in ("self._game_watch.set_watching", "self._scan_area_picker.cancel"):
        assert before in calls
        assert lines[before] < lines["self._stop_sco_overlay"]


# -- how the game stands ------------------------------------------------------------

def _profile(channel_dir, mode="1"):
    path = channel_dir / PROFILE_ATTRIBUTES
    path.parent.mkdir(parents=True, exist_ok=True)
    attribute = f' <Attr name="WindowMode" value="{mode}"/>\n' if mode is not None else ""
    path.write_text('<Attributes Version="36">\n <Attr name="Width" value="2560"/>\n'
                    f'{attribute} <Attr name="Note" value="a &amp; b"/>\n</Attributes>\n',
                    encoding="utf-8")
    return path


@pytest.mark.parametrize("mode, expected", [
    ("1", True), ("0", False), ("2", False), (None, None)])
def test_is_the_game_set_to_borderless(tmp_path, mode, expected):
    assert is_borderless(tmp_path) is None                            # the game never ran here
    _profile(tmp_path, mode)
    assert is_borderless(tmp_path) is expected


def test_a_profile_attribute_is_read_as_the_game_wrote_it(tmp_path):
    path = _profile(tmp_path)
    assert read_profile_attribute(tmp_path, "Note") == "a & b"
    assert read_profile_attribute(tmp_path, "windowmode") == "1"
    assert read_profile_attribute(tmp_path, "Mode") is None           # a whole name, not a part
    path.write_bytes(b'\xff\xfe <Attr name="WindowMode" value=" 1 "/>')
    assert is_borderless(tmp_path) is True                            # odd bytes elsewhere


def test_the_card_hears_the_screen_the_mode_and_the_decoder(window, monkeypatch, tmp_profile):
    path = _profile(tmp_profile / "StarCitizen" / "LIVE")
    screen = SimpleNamespace(name=lambda: "\\\\.\\DISPLAY2")
    monkeypatch.setattr("src.gui.game_screen.running_game_screen", lambda: screen)
    window._show_sco_status()
    window.overlay_tab.set_status.assert_called_with(
        OverlayStatus("\\\\.\\DISPLAY2", True, False))
    monkeypatch.setattr("src.gui.game_screen.running_game_screen", lambda: None)
    path.unlink()
    window._on_sco_decoder_failed()
    window.overlay_tab.set_status.assert_called_with(OverlayStatus(None, None, True))
    assert "Mining scan decoder stopped" in window.statusBar().showMessage.call_args[0][0]


def test_the_profile_is_read_again_only_when_the_game_wrote_it(window, monkeypatch, tmp_profile):
    """Asked every two seconds while the tab shows."""
    path = _profile(tmp_profile / "StarCitizen" / "LIVE")
    reads = []
    real = game_profile.is_borderless
    monkeypatch.setattr(game_profile, "is_borderless", lambda d: reads.append(d) or real(d))
    assert window._game_is_borderless() and window._game_is_borderless()
    assert len(reads) == 1
    _profile(tmp_profile / "StarCitizen" / "LIVE", "2")
    os.utime(path, ns=(1, path.stat().st_mtime_ns + 10**9))
    assert window._game_is_borderless() is False and len(reads) == 2
    _profile(tmp_profile / "StarCitizen" / "PTU")                     # another channel's game
    AppSettings.set_active_channel("PTU")
    assert window._game_is_borderless() is True and len(reads) == 3


def test_asking_never_looks_for_the_game_on_the_drives(window, monkeypatch, tmp_profile):
    """The usual getter searches every drive while no install is saved or the
    saved one is gone, which every two seconds would hang the window."""
    def searched(*_args):
        raise AssertionError("searched the drives")

    monkeypatch.setattr("src.utils.settings._scan_common_sc_install_locations", searched)
    AppSettings.set_sc_install_root(str(tmp_profile / "gone"))
    assert window._game_is_borderless() is None
    assert AppSettings.get_saved_channel_install_path() == str(tmp_profile / "gone" / "LIVE")
    for key in (AppSettings.SC_INSTALL_ROOT, AppSettings.GAME_INSTALL_PATH):
        AppSettings.settings().remove(key)
    assert AppSettings.get_saved_channel_install_path() == ""
    assert window._game_is_borderless() is None


def test_any_change_sets_a_stopped_decoder_going_again(window):
    """Each option pushed restarts the capture, so the card's warning goes
    until it fails again."""
    window._sco_decoder_stopped = True
    window._sco_overlay.is_running.return_value = False
    MainWindow._apply_sco_options(window)
    assert window._sco_decoder_stopped is False
