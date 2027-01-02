"""#636: the SCO drawer's Ship, Player and Info tabs (``src/gui/sco_telemetry.py``),
the reader thread that feeds them (``workers.GameTelemetryWorker``) and the
main window's wiring."""
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt, QThread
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
                            (gt.STATUS_WAITING, "sco.telemetry_waiting_game"),
                            (gt.STATUS_NO_FEED, "sco.telemetry_no_feed"),
                            (gt.STATUS_UNREADABLE, "sco.telemetry_unreadable")):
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
        assert ship._speed_caption.text() == tr("sco.telemetry_g_force", g="1.5")
        state = ShipSection.state_text(SHIP)
        assert tr("sco.telemetry_flying") in state and tr("sco.telemetry_gear_up") in state
        assert tr("sco.telemetry_decoys", count=12) in state
        assert "125,000 aUEC" in player._wallet.text()
        assert player._where.values["where"].text() == "Stanton › Hurston"
        assert player._where.values["zone"].text() == tr("sco.telemetry_armistice")
        assert player._outside.values["temperature"].text() == gt.DASH       # not sent

    def test_gravity_shows_as_the_game_sends_it(self, sections):
        # The game sends G (1.0 is Earth's). Taken for m/s² and divided by
        # 9.8, a station's 1 G read as 0.10 G.
        player = sections[1]
        player.set_status(gt.STATUS_LIVE)
        for sent, shown in ((1.0, "1.00 G"), (0.357, "0.36 G"), (0.0, "0.00 G"),
                            (None, gt.DASH)):
            player.set_state(TelemetrySnapshot(player=PlayerState(gravity=sent)))
            assert player._body_rows.values["gravity"].text() == shown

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

    def test_info_shows_dashes_until_the_game_section_comes(self, sections):
        info = sections[2]
        info.set_status(gt.STATUS_LIVE)
        info.set_state(TelemetrySnapshot(SHIP, PLAYER, None))
        assert info._game.values["fps"].text() == gt.DASH
        assert info._game_message.isHidden()
        info.set_state(TelemetrySnapshot(SHIP, PLAYER, GAME))
        assert info._game.values["fps"].text() != gt.DASH
        assert info._game_message.isHidden()

    def test_info_shows_the_world_clock(self, sections):
        """The world clock, as on the Righteous Kill site: two cities a
        region, each in its own zone with summer time."""
        from PyQt6.QtCore import QDate, QDateTime, QTime, QTimeZone
        info = sections[2]
        assert info._clock_heading.text() == tr("sco.clock_heading")
        assert info._regions["eu"].text() == tr("sco.clock_region_eu")
        assert info._cities["tokyo"][0].text() == tr("sco.clock_city_tokyo")
        winter = QDateTime(QDate(2026, 1, 14), QTime(12, 0), QTimeZone.utc())   # a Wednesday
        summer = QDateTime(QDate(2026, 7, 15), QTime(12, 0), QTimeZone.utc())
        info._fill_clock(winter)
        details = {city: labels[1].text() for city, labels in info._cities.items()}
        assert details["los_angeles"].endswith("UTC-8")
        assert details["london"].endswith("UTC") and details["berlin"].endswith("UTC+1")
        assert details["sydney"].endswith("UTC+11") and details["tokyo"].endswith("UTC+9")
        assert details["los_angeles"].startswith("Wed")
        info._fill_clock(summer)
        details = {city: labels[1].text() for city, labels in info._cities.items()}
        assert details["los_angeles"].endswith("UTC-7") and details["berlin"].endswith("UTC+2")
        assert details["sydney"].endswith("UTC+10") and details["perth"].endswith("UTC+8")
        tokyo = info._cities["tokyo"][2].text()
        assert tokyo == gt.clock_time_text(summer.toTimeZone(QTimeZone(b"Asia/Tokyo")))
        assert info._local_time.text() == gt.clock_time_text(summer.toLocalTime())

    @pytest.mark.parametrize("seconds, text", [(0, "UTC"), (3600, "UTC+1"), (-28800, "UTC-8"),
                                               (19800, "UTC+5:30"), (-12600, "UTC-3:30")])
    def test_utc_offset_text(self, seconds, text):
        assert gt.utc_offset_text(seconds) == text

    def test_info_shows_the_hangar_timer(self, sections):
        from src.utils import exec_hangar
        info = sections[2]
        base = exec_hangar.BUILTIN
        info._fill_hangar(base.first_open + 60)
        assert info._hangar_heading.text() == tr("sco.hangar_heading")
        assert info._hangar_state.text() == tr("sco.hangar_open")
        assert info._hangar.captions["countdown"].text() == tr("sco.hangar_closes_in")
        assert info._hangar.values["countdown"].text() == exec_hangar.countdown_text(
            base.open_s - 60)
        assert [light.property("hangar") for light in info._hangar_lights] == ["green"] * 5
        assert info._hangar.values["synced"].text() == tr("sco.hangar_builtin")
        closed = base.first_open + base.open_s + base.close_s / 2
        read = exec_hangar.HangarTiming(base.first_open, 65, 120, 262, fetched_at=closed - 7200)
        info.set_hangar_timing(read)
        info._fill_hangar(closed)
        assert info._hangar_state.text() == tr("sco.hangar_closed")
        assert info._hangar.captions["next"].text() == tr("sco.hangar_opens_at")
        assert info._hangar.captions["then"].text() == tr("sco.hangar_then_closes_at")
        assert [light.property("hangar") for light in info._hangar_lights] == \
            ["green", "green", "red", "red", "red"]
        assert info._hangar.values["synced"].text() == tr(
            "sco.hangar_synced_value", source="exec.xyxyll.com",
            age=tr("sco.telemetry_age_hours", count=2))

    def test_a_stale_hangar_timing_asks_for_a_sync_now_and_then(self, sections, monkeypatch):
        from src.utils import exec_hangar
        info = sections[2]
        asked = []
        info.hangar_sync_wanted.connect(lambda: asked.append(1))
        info._ask_for_hangar_sync(1000.0)                   # built in: ask
        info._ask_for_hangar_sync(1030.0)                   # not again so soon
        assert asked == [1]
        info._ask_for_hangar_sync(1000.0 + gt.HANGAR_ASK_EVERY_S)
        assert asked == [1, 1]
        fresh = exec_hangar.HangarTiming(0.0, fetched_at=5000.0)
        info.set_hangar_timing(fresh)
        info._ask_for_hangar_sync(5000.0 + exec_hangar.MAX_AGE_S - 1)
        assert asked == [1, 1]
        info._ask_for_hangar_sync(5000.0 + exec_hangar.MAX_AGE_S + 1)
        assert asked == [1, 1, 1]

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
                if label.objectName() == gt.LOADOUT_HINT_NAME:
                    continue                # fixed words and a link (5.0.0)
                assert label.textFormat() == Qt.TextFormat.PlainText, label

    @pytest.mark.parametrize("name, said", [
        ("Gatac Hyun", "Gatac Hyun"), ("Hyun", "Gatac Manufacture Hyun")])
    def test_the_ship_tab_names_the_maker_once(self, sections, name, said):
        """It read Gatac Manufacture Gatac Hyun."""
        ship = sections[0]
        ship.set_status(gt.STATUS_LIVE)
        ship.set_state(TelemetrySnapshot(
            ShipState(name=name, manufacturer="Gatac Manufacture"), PLAYER, GAME))
        assert ship._name.text() == said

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


class FakeRpcError(Exception):
    """A failed gRPC call, with the status code grpcio gives it."""

    def __init__(self, name):
        super().__init__(name)
        self.name = name

    def code(self):
        return type("Code", (), {"name": self.name})()


def _run(qapp, opens, game_running=lambda: False):
    from src.gui.workers import GameTelemetryWorker
    calls = iter(opens)

    def open_stream(address, passphrase=None):
        item = next(calls, None)
        if item is None:
            raise ConnectionError("no game")
        if isinstance(item, Exception):
            raise item
        return item

    worker = GameTelemetryWorker(open_stream=open_stream, game_running=game_running)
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

    def test_a_game_that_runs_without_a_feed_says_so(self, qapp):
        worker, statuses, _states = _run(qapp, [], game_running=lambda: True)
        worker.GAME_RUNNING_GRACE_S = 0.0
        worker.GAME_CHECK_EVERY_S = 0.0
        worker.start()
        assert pump_until(lambda: "no_feed" in statuses)
        worker.stop()
        assert worker.wait(5000)
        assert statuses[:2] == ["waiting", "no_feed"]          # each status said once

    def test_no_feed_waits_for_the_game_to_have_run_a_while(self, qapp):
        worker, statuses, _states = _run(qapp, [], game_running=lambda: True)
        worker.GAME_CHECK_EVERY_S = 0.0                          # grace stays 90 s
        worker.start()
        time.sleep(0.3)
        worker.stop()
        assert worker.wait(5000)
        pump_until(lambda: statuses)
        assert statuses == ["waiting"]

    def test_a_closed_game_stays_waiting(self, qapp):
        worker, statuses, _states = _run(qapp, [])
        worker.GAME_RUNNING_GRACE_S = 0.0
        worker.GAME_CHECK_EVERY_S = 0.0
        worker.start()
        time.sleep(0.3)
        worker.stop()
        assert worker.wait(5000)
        pump_until(lambda: statuses)
        assert statuses == ["waiting"]

    def test_frames_it_cannot_read_say_the_feed_changed(self, qapp, caplog):
        unknown = enc_str(20, "moved")
        worker, statuses, states = _run(qapp, [FakeStream([unknown] * 3, block=True)])
        worker.UNREADABLE_AFTER_S = 0.0
        worker.start()
        assert pump_until(lambda: "unreadable" in statuses)
        worker.stop()
        assert worker.wait(5000)
        assert "live" not in statuses and not [s for s in states if s is not None]
        changed = [r for r in caplog.records if "may have changed" in r.getMessage()]
        assert len(changed) == 1 and changed[0].levelname == "WARNING"

    def test_a_readable_frame_after_unknown_ones_goes_live(self, qapp):
        frames = [enc_str(20, "moved"), _frame("Aurora")]
        worker, statuses, states = _run(qapp, [FakeStream(frames, block=True)])
        worker.start()
        assert pump_until(lambda: "live" in statuses and states)
        worker.stop()
        assert worker.wait(5000)
        assert "unreadable" not in statuses                    # 10 s had not passed

    def test_a_game_without_the_call_says_the_feed_changed(self, qapp, caplog):
        caplog.set_level("INFO")
        opens = [FakeRpcError("UNIMPLEMENTED")] * 3
        worker, statuses, _states = _run(qapp, opens)
        worker.start()
        assert pump_until(lambda: "unreadable" in statuses)
        worker.stop()
        assert worker.wait(5000)
        assert statuses.count("unreadable") == 1
        assert [r for r in caplog.records if "UNIMPLEMENTED" in r.getMessage()]

    def test_the_log_names_the_grpc_code_once_per_code(self, qapp, caplog):
        caplog.set_level("INFO")
        opens = [FakeRpcError("UNAVAILABLE"), FakeRpcError("UNAVAILABLE"),
                 FakeRpcError("DEADLINE_EXCEEDED"), FakeStream([_frame()], block=True)]
        worker, statuses, _states = _run(qapp, opens)
        worker.start()
        assert pump_until(lambda: "live" in statuses)
        worker.stop()
        assert worker.wait(5000)
        lines = [r.getMessage() for r in caplog.records if "no feed" in r.getMessage()]
        assert len(lines) == 2
        assert "UNAVAILABLE" in lines[0] and "DEADLINE_EXCEEDED" in lines[1]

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
        win._telemetry_commodity = (None, None, None)
        win._uex_commodities = None
        win._telemetry_terminal = lambda location: MainWindow._telemetry_terminal(win, location)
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
        drawer.commodity.set_telemetry.assert_called_once_with(
            here=None, ship="Gladius", wallet=125000)
        win.overlay_tab.set_telemetry_status.assert_called_with("live", [])
        mw._show_telemetry(win)                             # unchanged: no second render
        drawer.commodity.set_telemetry.assert_called_once()
        win._telemetry_snapshot = None
        mw._show_telemetry(win)
        drawer.commodity.set_telemetry.assert_called_with(here=None, ship=None, wallet=None)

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
        safe = {"on": False}
        monkeypatch.setattr(AppSettings, "get_safe_citizen_switch",
                            staticmethod(lambda key: safe["on"]))
        win._citizen_guard = None
        assert mw._telemetry_wanted(win)
        win._sco_overlay.is_running.return_value = False
        assert not mw._telemetry_wanted(win)
        safe["on"] = True           # Safe Citizen reads it with the overlay stopped (5.0.0)
        assert mw._telemetry_wanted(win)
        safe["on"] = False
        # Citizen Guard reads it too, with the overlay stopped, while it is
        # on and a check that needs it is ticked (5.0.0).
        win._citizen_guard = SimpleNamespace(on=True, wants_telemetry=True)
        assert mw._telemetry_wanted(win)
        win._citizen_guard.wants_telemetry = False
        assert not mw._telemetry_wanted(win)
        win._citizen_guard = None
        win._sco_overlay.is_running.return_value = True
        win._close_committed = True
        assert not mw._telemetry_wanted(win)
        win._close_committed = False
        monkeypatch.setattr(AppSettings, "get_sco_read_telemetry", staticmethod(lambda: False))
        assert not mw._telemetry_wanted(win)

    def test_the_hangar_timing_is_read_only_for_a_shown_info_tab(self, monkeypatch, tmp_path):
        import src.gui.workers as workers
        from src.utils import exec_hangar
        from src.utils.settings import AppSettings
        win, mw = self._window()
        win._close_committed = False
        win._hangar_worker = None
        win._hangar_timing = None
        win._hangar_tried_at = None
        info_switch = AppSettings.SCO_DRAWER_SECTION_PREFIX + "info"
        options = {AppSettings.SCO_DRAWER: True, info_switch: False}
        monkeypatch.setattr(AppSettings, "get_sco_option",
                            staticmethod(lambda name: options.get(name, False)))
        monkeypatch.setattr(AppSettings, "get_cache_dir", staticmethod(lambda: tmp_path))
        started = []

        class FakeWorker:
            def __init__(self, cache_file):
                self.finished = MagicMock()
                started.append(cache_file)

            def start(self):
                pass

        monkeypatch.setattr(workers, "ExecHangarTimingWorker", FakeWorker)
        mw._refresh_sco_hangar(win)
        assert started == []                                # Info tab off
        options[info_switch] = True
        mw._refresh_sco_hangar(win)
        assert started == [tmp_path / exec_hangar.HANGAR_CACHE_FILE]
        mw._on_hangar_timing_loaded(win, exec_hangar.BUILTIN, "offline")
        assert win._hangar_worker is None
        win._sco_overlay.drawer.info.set_hangar_timing.assert_called_with(exec_hangar.BUILTIN)
        mw._refresh_sco_hangar(win)
        assert len(started) == 1                            # failed: wait RETRY_S
        win._hangar_tried_at -= exec_hangar.RETRY_S + 1
        mw._refresh_sco_hangar(win)
        assert len(started) == 2
        mw._on_hangar_timing_loaded(win, exec_hangar.HangarTiming(
            exec_hangar.BUILTIN.first_open, fetched_at=time.time()), "")
        win._hangar_tried_at -= exec_hangar.RETRY_S + 1
        mw._refresh_sco_hangar(win)
        assert len(started) == 2                            # fresh: no read

    def test_a_reader_told_to_stop_is_held_until_it_has_ended(self, qapp):
        """Once its run() had returned only its own connections did, in a circle: a pass
        of Python's collector before Qt had wound the thread up ended the app."""
        class Reader(QThread):
            def __init__(self):
                super().__init__()
                self.told, self.may_end = threading.Event(), threading.Event()

            def run(self):
                self.may_end.wait(20)

            def stop(self):
                self.told.set()

        win, mw = self._window()
        win._ending_readers = set()
        reader = Reader()
        reader.finished.connect(lambda w=reader: mw._on_telemetry_reader_done(win, w))
        win._telemetry_worker = reader
        reader.start()
        try:
            mw._stop_telemetry_reader(win)
            assert reader.told.is_set() and reader.isRunning()
            assert win._telemetry_worker is None and win._ending_readers == {reader}
        finally:                    # let go while it runs, it would end this run too
            reader.may_end.set()
            assert reader.wait(5000)
        assert pump_until(lambda: not win._ending_readers)

    def test_closing_stops_the_reader(self):
        win, mw = self._window()
        worker = MagicMock()
        win._telemetry_worker = worker
        mw._stop_telemetry_reader(win, wait=True)
        worker.stop.assert_called_once()
        worker.wait.assert_called_once()
        assert win._telemetry_worker is None
