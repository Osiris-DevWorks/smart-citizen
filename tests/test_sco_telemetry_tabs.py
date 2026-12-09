"""#636: the SCO drawer's Ship, Player and Info tabs (``src/gui/sco_telemetry.py``),
the reader thread that feeds them (``workers.GameTelemetryWorker``) and the
main window's wiring."""
import threading
import time
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QWidget

from src.gui import sco_telemetry as gt
from src.gui.sco_telemetry import InfoSection, PlayerSection, ShipSection
from src.utils.i18n import tr
from src.utils.sc_telemetry import (GameInfo, PlayerState, ShipState,
                                    TelemetrySnapshot, enc_bytes, enc_float,
                                    enc_str)
from tests.event_loop import pump_until

SHIP = ShipState(name="Gladius", manufacturer="Aegis", master_mode="scm", speed=212.0,
                 g_force=1.5, shields=0.9, hull=0.8, landed=False, gear="retracted",
                 lights_on=True, decoys=12, power=(("engines", True), ("weapons", False)))
PLAYER = PlayerState(wallet=125000, location=("Stanton", "Hurston"), armistice=True,
                     vitals=(("health", 0.8), ("oxygen", None)))
GAME = GameInfo(state="in_game", fps=60.0, ping_ms=35.0, server_fps=30.0, shard="pub_1")


@pytest.fixture
def sections(qapp, english_ui):
    made = [ShipSection(), PlayerSection(), InfoSection()]
    yield made
    for section in made:
        section.deleteLater()


class TestSections:
    def test_each_status_says_why_there_is_nothing(self, sections):
        ship, player, _info = sections
        for status, key in ((gt.STATUS_OFF, "sco.telemetry_off"),
                            (gt.STATUS_NO_READER, "sco.telemetry_no_reader"),
                            (gt.STATUS_WAITING, "sco.telemetry_waiting_game")):
            for section in (ship, player):
                section.set_status(status)
                assert section.message == tr(key)
        ship.set_status(gt.STATUS_LIVE)
        player.set_status(gt.STATUS_LIVE)
        assert ship.message == tr("sco.telemetry_no_ship")
        assert player.message == tr("sco.telemetry_waiting_player")

    def test_live_state_fills_the_readouts(self, sections):
        ship, player, _info = sections
        snapshot = TelemetrySnapshot(SHIP, PLAYER, GAME)
        for section in (ship, player):
            section.set_status(gt.STATUS_LIVE)
            section.set_state(snapshot)
            assert section.message == ""
        assert ship._name.text() == "Aegis Gladius" and ship._mode.text() == "SCM"
        assert ship._speed.text().startswith("212")
        assert ship._speed_caption.text() == tr("sco.telemetry_speed_g", g="1.5")
        state = ShipSection.state_text(SHIP)
        assert tr("sco.telemetry_flying") in state and tr("sco.telemetry_gear_up") in state
        assert tr("sco.telemetry_decoys", count=12) in state
        assert "125,000 aUEC" in player._wallet.text()
        assert player._where.values["where"].text() == "Stanton › Hurston"
        assert player._where.values["zone"].text() == tr("sco.telemetry_armistice")
        assert player._outside.values["temperature"].text() == gt.DASH       # not sent

    def test_a_ship_with_nothing_sent_shows_dashes(self, sections):
        ship = sections[0]
        ship.set_status(gt.STATUS_LIVE)
        ship.set_state(TelemetrySnapshot(ShipState(name="Aurora")))
        assert ship._speed.text() == gt.DASH and ship._shields.text() == gt.DASH
        assert ShipSection.state_text(ShipState()) == gt.DASH

    def test_info_shows_the_app_and_data_ages_without_telemetry(self, sections):
        info = sections[2]
        info.set_status(gt.STATUS_OFF)
        info.set_app_state("LIVE", "german", True)
        now = time.time()
        info.set_data_ages(now - 30, now - 3 * 3600, None)
        assert info.message == ""                       # always has something
        assert info._app.values["channel"].text() == "LIVE"
        assert info._app.values["applied"].text() == tr("sco.telemetry_applied_yes")
        assert info._app.values["reader"].text() == tr("sco.telemetry_status_off")
        assert info._ages.values["uex_prices"].text() == tr("sco.telemetry_age_now")
        assert info._ages.values["uex_shops"].text() == tr("sco.telemetry_age_hours", count=3)
        assert info._ages.values["enhancements"].text() == gt.DASH
        assert info._game.values["fps"].text() == gt.DASH
        info.set_app_state("LIVE", "german", None)
        assert info._app.values["applied"].text() == gt.DASH

    def test_info_says_fps_ping_and_shard_need_5_0(self, sections):
        """Star Citizen 4.10's feed sends no game section (#645, #648)."""
        info = sections[2]
        info.set_status(gt.STATUS_LIVE)
        info.set_state(TelemetrySnapshot(SHIP, PLAYER, None))
        assert info._game_message.text() == tr("sco.telemetry_needs_5_0")
        assert not info._game_message.isHidden()
        assert info._game.values["fps"].text() == gt.DASH
        info.set_state(TelemetrySnapshot(SHIP, PLAYER, GAME))
        assert info._game_message.isHidden()
        assert not gt.game_info_missing(gt.STATUS_LIVE, None)      # no frame yet
        assert not gt.game_info_missing(gt.STATUS_WAITING, TelemetrySnapshot())

    def test_age_text(self, english_ui):
        assert gt.age_text(None) == gt.DASH
        assert gt.age_text(100.0, now=100.0 + 5 * 60) == tr("sco.telemetry_age_minutes", count=5)
        assert gt.age_text(100.0, now=100.0 + 3 * 86400) == tr("sco.telemetry_age_days", count=3)

    def test_nothing_takes_the_keyboard(self, sections):
        for section in sections:
            for widget in section.findChildren(QWidget):
                assert widget.focusPolicy() == Qt.FocusPolicy.NoFocus, widget

    def test_feed_text_is_never_read_as_html(self, sections):
        # Any program on the PC could serve the telemetry port, so a name it
        # sends must show as typed, never as rich text.
        ship, player, _info = sections
        tagged = ShipState(name="<b>Gladius</b>", manufacturer="Aegis")
        for section in (ship, player):
            section.set_status(gt.STATUS_LIVE)
            section.set_state(TelemetrySnapshot(tagged, PLAYER, GAME))
        assert ship._name.text() == "Aegis <b>Gladius</b>"
        for section in sections:
            for label in section.findChildren(QLabel):
                assert label.textFormat() == Qt.TextFormat.PlainText, label

    def test_the_icons_are_drawn(self):
        for icon in (gt.ship_icon(), gt.player_icon(), gt.info_icon()):
            assert not icon.isEmpty()
            assert icon.boundingRect().width() > 10

    def test_the_drawer_has_the_three_tabs(self, qapp, english_ui):
        from src.gui.sco_overlay import SECTION_ICONS, BlueprintDrawer
        assert {"ship", "player", "info"} <= set(SECTION_ICONS)
        drawer = BlueprintDrawer()
        try:
            drawer.set_telemetry(gt.STATUS_WAITING, None)
            assert drawer.ship.message == tr("sco.telemetry_waiting_game")
            drawer.set_telemetry(gt.STATUS_LIVE, TelemetrySnapshot(SHIP, PLAYER, GAME))
            assert drawer.ship._name.text() == "Aegis Gladius"
            assert drawer.info._game.values["shard"].text() == "pub_1"
        finally:
            drawer.deleteLater()


# -- the reader ---------------------------------------------------------------

class FakeStream:
    """Hands out frames, then ends or blocks until cancelled."""

    def __init__(self, frames, block=False):
        self.frames = list(frames)
        self.block = block
        self.cancelled = threading.Event()

    def __iter__(self):
        yield from self.frames
        if self.block:
            self.cancelled.wait(10)

    def cancel(self):
        self.cancelled.set()


def _frame(name="Gladius"):
    return enc_bytes(3, enc_bytes(2, enc_str(1, name) + enc_float(11, 0.5)))


def _run(qapp, opens):
    from src.gui.workers import GameTelemetryWorker
    calls = iter(opens)

    def open_stream(address):
        item = next(calls, None)
        if item is None:
            raise ConnectionError("no game")
        if isinstance(item, Exception):
            raise item
        return item

    worker = GameTelemetryWorker(open_stream=open_stream)
    worker.RECONNECT_DELAYS_S = (0.01,)
    statuses, states = [], []
    worker.status_changed.connect(statuses.append)
    worker.state_changed.connect(states.append)
    return worker, statuses, states


class TestReader:
    def test_reads_frames_and_says_when_the_feed_stops(self, qapp):
        worker, statuses, states = _run(qapp, [FakeStream([_frame(), _frame()])])
        worker.start()
        assert pump_until(lambda: statuses[-1:] == ["waiting"] and None in states)
        worker.stop()
        assert worker.wait(5000)
        assert statuses[:3] == ["waiting", "live", "waiting"]
        assert states[0].ship.name == "Gladius" and states[-1] is None

    def test_retries_until_the_game_serves_the_feed(self, qapp, caplog):
        caplog.set_level("INFO")
        opens = [ConnectionError("no"), ConnectionError("no"), FakeStream([_frame()], block=True)]
        worker, statuses, states = _run(qapp, opens)
        worker.start()
        assert pump_until(lambda: "live" in statuses and states)
        stream_logs = [r for r in caplog.records if "no feed" in r.getMessage()]
        assert len(stream_logs) == 1                          # said once per streak
        assert not [r for r in caplog.records if r.levelname in ("ERROR", "CRITICAL")]
        worker.stop()
        assert worker.wait(5000)

    def test_stop_cancels_a_blocking_call(self, qapp):
        stream = FakeStream([_frame()], block=True)
        worker, statuses, _states = _run(qapp, [stream])
        worker.start()
        assert pump_until(lambda: "live" in statuses)
        started = time.monotonic()
        worker.stop()
        assert worker.wait(5000) and time.monotonic() - started < 2
        assert stream.cancelled.is_set()

    def test_a_bad_frame_is_skipped_with_one_warning(self, qapp, caplog):
        worker, statuses, states = _run(qapp, [FakeStream([b"\x08", b"\x08", _frame("Aurora")])])
        worker.start()
        assert pump_until(lambda: any(s is not None for s in states))
        worker.stop()
        worker.wait(5000)
        assert [s for s in states if s is not None][0].ship.name == "Aurora"
        assert len([r for r in caplog.records if "could not be read" in r.getMessage()]) == 1

    def test_no_grpcio_says_no_reader(self, qapp, monkeypatch):
        import sys

        from src.gui.workers import GameTelemetryWorker
        monkeypatch.setitem(sys.modules, "grpc", None)       # import grpc raises
        worker = GameTelemetryWorker()
        statuses = []
        worker.status_changed.connect(statuses.append)
        worker.start()
        assert worker.wait(5000)
        assert pump_until(lambda: statuses == ["no_reader"])


# -- the main window ----------------------------------------------------------

class TestWindowWiring:
    def _window(self):
        from src.gui.main_window import MainWindow
        win = MagicMock()
        win._telemetry_commodity = (None, None)
        win._telemetry_cfg_failed = []
        win._show_telemetry = lambda: MainWindow._show_telemetry(win)
        return win, MainWindow

    def test_the_drawer_and_commodity_tab_get_the_state(self):
        win, mw = self._window()
        drawer = win._sco_drawer.return_value
        win._telemetry_status = "live"
        win._telemetry_snapshot = TelemetrySnapshot(SHIP, PLAYER, GAME)
        mw._show_telemetry(win)
        drawer.set_telemetry.assert_called_with("live", win._telemetry_snapshot)
        drawer.commodity.set_telemetry.assert_called_once_with(ship="Gladius", wallet=125000)
        win.overlay_tab.set_telemetry_status.assert_called_with("live", [], False)
        mw._show_telemetry(win)                             # unchanged: no second render
        drawer.commodity.set_telemetry.assert_called_once()
        win._telemetry_snapshot = None
        mw._show_telemetry(win)
        drawer.commodity.set_telemetry.assert_called_with(ship=None, wallet=None)
        win._telemetry_snapshot = TelemetrySnapshot(SHIP, PLAYER, None)     # 4.10
        mw._show_telemetry(win)
        win.overlay_tab.set_telemetry_status.assert_called_with("live", [], True)

    def test_the_switch_changes_user_cfg_and_the_reader(self, monkeypatch):
        win, mw = self._window()
        seen = []
        monkeypatch.setattr("src.utils.user_cfg.set_telemetry_in_installed_channels",
                            lambda on: seen.append(on) or ["bad.cfg"])
        mw._on_read_telemetry_toggled(win, True)
        mw._on_read_telemetry_toggled(win, False)
        assert seen == [True, False] and win._telemetry_cfg_failed == ["bad.cfg"]
        assert win._sync_telemetry_reader.call_count == 2

    def test_the_reader_runs_only_with_the_overlay_and_the_switch(self, monkeypatch):
        from src.utils.settings import AppSettings
        win, mw = self._window()
        win._close_committed = False
        win._sco_overlay.is_running.return_value = True
        monkeypatch.setattr(AppSettings, "get_sco_read_telemetry", staticmethod(lambda: True))
        assert mw._telemetry_wanted(win)
        win._sco_overlay.is_running.return_value = False
        assert not mw._telemetry_wanted(win)
        win._sco_overlay.is_running.return_value = True
        win._close_committed = True
        assert not mw._telemetry_wanted(win)
        win._close_committed = False
        monkeypatch.setattr(AppSettings, "get_sco_read_telemetry", staticmethod(lambda: False))
        assert not mw._telemetry_wanted(win)

    def test_closing_stops_the_reader(self):
        win, mw = self._window()
        worker = MagicMock()
        win._telemetry_worker = worker
        mw._stop_telemetry_reader(win, wait=True)
        worker.stop.assert_called_once()
        worker.wait.assert_called_once()
        assert win._telemetry_worker is None
