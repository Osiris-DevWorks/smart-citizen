"""Star Citizen 5.0's telemetry (#636 follow-up): the passphrase the game asks
for, the fields 5.0 adds (operator mode, tracked contract, quantum travel,
debug figures) and where they show (Ship, Player, Info and Commodity tabs,
Overlay tab)."""
import os
import threading
from unittest.mock import MagicMock

import pytest

from src.gui import sco_telemetry as gt
from src.gui.sco_telemetry import InfoSection, PlayerSection, ShipSection
from src.utils import sc_telemetry as st
from src.utils.i18n import tr
from src.utils.json_settings import JsonSettings
from src.utils.game_profile import PROFILE_ATTRIBUTES
from src.utils.sc_telemetry import (
    ContractInfo, GameInfo, PlayerState, ShipState, TelemetrySnapshot, TelemetryState,
    decode_frame, enc_bytes, enc_double, enc_float, enc_int, enc_str,
)
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.test_sco_telemetry_tabs import FakeRpcError, FakeStream, _frame

pytestmark = pytest.mark.unit


def _profile(channel_dir, value):
    path = channel_dir / PROFILE_ATTRIBUTES
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('<Attributes Version="1">\n'
                    ' <Attr name="GameTelemetryEnabled" value="1"/>\n'
                    f' <Attr name="{st.TELEMETRY_ATTRIBUTE}" value="{value}"/>\n'
                    '</Attributes>\n', encoding="utf-8")


@pytest.fixture
def json_backend(tmp_path):
    saved = AppSettings._backend
    AppSettings._backend = JsonSettings(tmp_path / "config.json")
    yield AppSettings._backend
    AppSettings._backend = saved


# -- the passphrase -----------------------------------------------------------

class TestPassphrase:
    def test_read_from_the_profile_unescaped(self, tmp_path):
        _profile(tmp_path, "a&amp;b&lt;c&quot;d")
        assert st.read_profile_passphrase(tmp_path) == 'a&b<c"d'

    def test_none_without_a_profile_or_the_attribute(self, tmp_path):
        assert st.read_profile_passphrase(tmp_path) is None
        path = tmp_path / PROFILE_ATTRIBUTES
        path.parent.mkdir(parents=True)
        path.write_text('<Attributes><Attr name="Other" value="x"/></Attributes>')
        assert st.read_profile_passphrase(tmp_path) is None

    def test_each_channel_open_one_first_each_phrase_once(self, tmp_path):
        for channel, phrase in (("LIVE", "one"), ("PTU", "two"), ("EPTU", "two")):
            _profile(tmp_path / channel, phrase)
        assert st.profile_passphrases(tmp_path, "PTU") == [("PTU", "two"), ("LIVE", "one")]
        assert st.profile_passphrases("", "LIVE") == []

    def test_found_ones_are_read_again_only_when_a_game_wrote_its_profile(self, tmp_path):
        for channel, value in (("LIVE", "one"), ("PTU", "two"), ("HOTFIX", "one"), ("EPTU", "")):
            _profile(tmp_path / channel, value)
        (tmp_path / "TECH-PREVIEW").mkdir()                         # its game never ran
        read = st.found_passphrases(tmp_path, "HOTFIX")
        # A shared one is there for both channels: the feed can be either's.
        assert read[1] == [("HOTFIX", "one"), ("LIVE", "one"), ("PTU", "two")]
        assert st.found_passphrases(tmp_path, "HOTFIX", read) is read
        assert st.found_passphrases(tmp_path, "ptu", read)[1][0] == ("PTU", "two")
        no_profile = st.found_passphrases(tmp_path, "TECH-PREVIEW")
        path = tmp_path / "LIVE" / PROFILE_ATTRIBUTES
        written = path.stat().st_mtime_ns
        path.write_text(path.read_text(encoding="utf-8").replace("one", "new"), encoding="utf-8")
        os.utime(path, ns=(1, written))
        assert st.found_passphrases(tmp_path, "HOTFIX", read) is read
        os.utime(path, ns=(1, written + 10**9))
        assert st.found_passphrases(tmp_path, "HOTFIX", read)[1][1] == ("LIVE", "new")
        assert st.found_passphrases(tmp_path, "TECH-PREVIEW", no_profile)[1][0] == ("LIVE", "new")
        assert st.found_passphrases(tmp_path / "gone", "LIVE", read)[1] == []
        assert st.found_passphrases("", "LIVE", read) == (None, [])

    def test_sent_as_a_bearer_header(self):
        assert st.passphrase_metadata("abc") == (("authorization", "Bearer abc"),)
        assert st.passphrase_metadata(None) is None and st.passphrase_metadata("") is None

    def test_kept_on_this_pc_only(self):
        key = AppSettings.SCO_TELEMETRY_PASSPHRASE
        assert key in AppSettings.PROFILE_EXCLUDE_KEYS
        assert key in AppSettings.SMART_SYNC_LOCAL_KEYS

    def test_pasted_one_saved_trimmed_and_emptied(self, json_backend):
        AppSettings.set_sco_telemetry_passphrase("  abc  ")
        assert AppSettings.get_sco_telemetry_passphrase() == "abc"
        AppSettings.set_sco_telemetry_passphrase("")
        assert AppSettings.get_sco_telemetry_passphrase() == ""

    def test_main_window_offers_profiles_then_the_pasted_one(self, monkeypatch):
        from src.gui.main_window import MainWindow
        monkeypatch.setattr(AppSettings, "get_sc_install_root", staticmethod(lambda: "root"))
        monkeypatch.setattr(AppSettings, "get_active_channel", staticmethod(lambda: "PTU"))
        monkeypatch.setattr(st, "profile_passphrases",
                            lambda root, first: [("PTU", "two")] if root == "root" else [])
        monkeypatch.setattr(AppSettings, "get_sco_telemetry_passphrase",
                            staticmethod(lambda: "pasted"))
        assert MainWindow._telemetry_passphrases() == [("PTU", "two"), ("pasted", "pasted")]
        monkeypatch.setattr(AppSettings, "get_sco_telemetry_passphrase",
                            staticmethod(lambda: "two"))
        assert MainWindow._telemetry_passphrases() == [("PTU", "two")]


# -- the reader ---------------------------------------------------------------

def _reader(qapp, answers, passphrases):
    """A reader whose game answers each passphrase as *answers* says: a list
    of streams or errors per passphrase, used in turn."""
    from src.gui.workers import GameTelemetryWorker
    sent = []

    def open_stream(address, passphrase=None):
        sent.append(passphrase)
        queue = answers.get(passphrase, [])
        item = queue.pop(0) if queue else FakeRpcError("UNAUTHENTICATED")
        if isinstance(item, Exception):
            raise item
        return item

    worker = GameTelemetryWorker(open_stream=open_stream, game_running=lambda: False,
                                 passphrases=passphrases)
    worker.RECONNECT_DELAYS_S = (0.01,)
    statuses, sources = [], []
    worker.status_changed.connect(statuses.append)
    worker.passphrase_source.connect(sources.append)
    return worker, sent, statuses, sources


class TestReaderPassphrase:
    def test_a_refused_one_moves_on_to_the_next(self, qapp):
        answers = {"good": [FakeStream([_frame()], block=True)]}
        worker, sent, statuses, sources = _reader(
            qapp, answers, lambda: [("LIVE", "old"), ("pasted", "good")])
        worker.start()
        assert pump_until(lambda: "live" in statuses)
        worker.stop()
        assert worker.wait(5000)
        assert sent[:2] == ["old", "good"]
        assert sources == ["pasted"] and "passphrase" not in statuses

    def test_every_one_refused_says_wrong_passphrase_without_logging_it(self, qapp, caplog):
        caplog.set_level("DEBUG")
        worker, sent, statuses, _sources = _reader(qapp, {}, lambda: [("LIVE", "secret-1")])
        worker.start()
        assert pump_until(lambda: "passphrase" in statuses and len(sent) >= 3)
        worker.stop()
        assert worker.wait(5000)
        assert statuses.count("passphrase") == 1
        assert not [r for r in caplog.records if "secret-1" in r.getMessage()]
        # Nor anything about it at all (Osiris, 4.1.0).
        assert not [r for r in caplog.records if "passphrase" in r.getMessage().lower()]

    def test_none_found_still_connects_for_4_10(self, qapp):
        answers = {None: [FakeStream([_frame()], block=True)]}
        worker, sent, statuses, sources = _reader(qapp, answers, lambda: [])
        worker.start()
        assert pump_until(lambda: "live" in statuses)
        worker.stop()
        assert worker.wait(5000)
        assert sent[0] is None and sources == [""]

    def test_the_one_taken_goes_first_next_time(self, qapp):
        answers = {"b": [FakeStream([_frame()]), FakeStream([_frame()], block=True)]}
        worker, sent, statuses, _sources = _reader(qapp, answers, lambda: [("x", "a"), ("y", "b")])
        worker.start()
        assert pump_until(lambda: statuses.count("live") == 2)
        worker.stop()
        assert worker.wait(5000)
        assert sent[:3] == ["a", "b", "b"]


# -- the new fields -----------------------------------------------------------

def _actor_frame(revision, details=b""):
    contract = enc_int(1, revision) + (enc_bytes(2, details) if details else b"")
    state = (enc_int(5, 7) + enc_bytes(7, contract) + enc_str(9, "Osiris_Pilot"))
    return enc_bytes(6, enc_bytes(2, state))


DETAILS = (enc_str(1, "c1") + enc_str(2, "Clear the outpost") + enc_str(3, "Hurston Security")
           + enc_bytes(4, enc_str(1, "Kill the guards")) + enc_int(5, 2) + enc_int(6, 5)
           + enc_int(7, 1_700_000_600_000))


class TestDecode:
    def test_player_name_operator_mode_and_contract(self):
        player = decode_frame(_actor_frame(3, DETAILS)).player
        assert player.name == "Osiris_Pilot" and player.operator_mode == "mining"
        assert player.contract_revision == 3
        assert player.contract == ContractInfo("Clear the outpost", "Hurston Security",
                                               "Kill the guards", 2, 5, 1_700_000_600_000)

    def test_contract_details_kept_while_the_revision_holds(self):
        state = TelemetryState()
        state.take(decode_frame(_actor_frame(3, DETAILS)), 0.0)
        state.take(decode_frame(_actor_frame(3)), 0.1)
        assert state.player.contract.title == "Clear the outpost"
        state.take(decode_frame(_actor_frame(4)), 0.2)            # a new one, no details yet
        assert state.player.contract is None
        state.take(decode_frame(enc_bytes(6, enc_bytes(2, enc_int(4, 10)))), 0.3)
        assert state.player.contract_revision is None and state.player.contract is None

    def test_quantum_travel(self):
        quantum = (enc_int(1, 2) + enc_float(2, 1.0) + enc_float(3, 0.5) + enc_float(5, 42.0)
                   + enc_double(6, 3.2e9))
        ship = decode_frame(enc_bytes(3, enc_bytes(2, enc_str(1, "Cutter")
                                                   + enc_bytes(13, quantum)))).ship
        assert ship.quantum_spool == 1.0 and ship.quantum_calibration == 0.5
        assert ship.quantum_eta_s == 42.0 and ship.quantum_distance_m == pytest.approx(3.2e9)

    def test_game_debug_figures_and_game_time(self):
        debug = (enc_float(1, 58.0) + enc_float(2, 17.2) + enc_float(5, 11.5)
                 + enc_bytes(6, enc_int(1, 7800) + enc_int(2, 12000))
                 + enc_bytes(7, enc_float(1, 40.0) + enc_float(2, 0.4))
                 + enc_bytes(8, enc_float(1, 28.0) + enc_int(4, 3)))
        frame = decode_frame(enc_bytes(1, enc_int(1, 9) + enc_int(2, 1_700_000_000_000))
                             + enc_bytes(9, enc_int(1, 3) + enc_str(3, "Persistent Universe")
                                         + enc_bytes(5, debug)))
        game = frame.game
        assert frame.game_time_ms == 1_700_000_000_000
        assert game.game_mode == "Persistent Universe"
        assert game.frame_ms == pytest.approx(17.2) and game.gpu_ms == pytest.approx(11.5)
        assert (game.vram_used_mb, game.vram_budget_mb) == (7800, 12000)
        assert game.server_hitches == 3


# -- the tabs -----------------------------------------------------------------

@pytest.fixture
def sections(qapp, english_ui):
    made = [ShipSection(), PlayerSection(), InfoSection()]
    for section in made:
        section.set_status(gt.STATUS_LIVE)
    yield made
    for section in made:
        section.deleteLater()


class TestTabs:
    def test_player_header_and_contract(self, sections):
        player = sections[1]
        contract = ContractInfo("Clear the outpost", "Hurston Security", "Kill the guards",
                                2, 5, 1_700_000_600_000)
        player.set_state(TelemetrySnapshot(
            player=PlayerState(name="Osiris_Pilot", operator_mode="mining", contract=contract,
                               contract_revision=1),
            game_time_ms=1_700_000_000_000))
        assert player._name.text() == "Osiris_Pilot"
        assert player._mode.text() == tr("sco.telemetry_operator_mining").upper()
        assert not player._contract_box.isHidden()
        assert player._contract_title.text() == "Clear the outpost"
        assert player._contract.values["now"].text() == "Kill the guards"
        assert player._contract.values["done"].text() == tr(
            "sco.telemetry_contract_progress", done=2, total=5)
        assert player._contract.values["ends"].text() == "10 min 00 s"
        player.set_state(TelemetrySnapshot(player=PlayerState()))
        assert player._contract_box.isHidden() and player._mode.isHidden()

    def test_ship_quantum_group_only_while_under_way(self, sections):
        ship = sections[0]
        ship.set_state(TelemetrySnapshot(ShipState(
            name="Cutter", quantum_state="traveling", quantum_destination="Hurston",
            quantum_eta_s=200.0, quantum_distance_m=3.2e9, quantum_spool=1.0,
            quantum_calibration=1.0)))
        assert not ship._quantum_box.isHidden()
        assert ship._quantum_heading.text() == tr("sco.telemetry_quantum_traveling") + " → Hurston"
        assert ship._quantum.values["arrives"].text() == "3 min 20 s"
        assert ship._quantum.values["distance"].text() == "3.20 Gm"
        assert "Hurston" not in ShipSection.state_text(ship.snapshot.ship)
        ship.set_state(TelemetrySnapshot(ShipState(name="Cutter")))
        assert ship._quantum_box.isHidden()

    def test_info_game_rows_and_the_debug_tip(self, sections):
        info = sections[2]
        game = GameInfo(state="in_game", game_mode="PU", fps=58.0, frame_ms=17.2, gpu_ms=11.5,
                        vram_used_mb=7800, vram_budget_mb=12000, ping_ms=40.0,
                        packet_loss=0.4, server_fps=28.0, server_hitches=3)
        texts = InfoSection.game_texts(game)
        assert texts["state"] == tr("sco.telemetry_state_in_game") + " · PU"
        assert texts["fps"] == "58 · 17.2 ms"
        assert texts["gpu"] == "11.5 ms · 7,800 / 12,000 MB"
        assert texts["ping"] == "40 ms · " + tr("sco.telemetry_packet_loss", percent="0.4")
        assert texts["server_fps"] == "28 · " + tr("sco.telemetry_hitches", count=3)
        info.set_state(TelemetrySnapshot(game=game))
        assert info._game_message.isHidden()
        info.set_state(TelemetrySnapshot(game=GameInfo(state="in_game")))
        assert info._game_message.text() == tr("sco.telemetry_debug_tip")

    def test_the_refused_passphrase_says_what_to_do(self, sections):
        for section in sections[:2]:
            section.set_status(gt.STATUS_REFUSED)
            assert section.message == tr("sco.telemetry_passphrase")


def test_durations_and_distances():
    assert gt.duration_text(45) == "45 s" and gt.duration_text(7500) == "2 h 05 min"
    assert gt.duration_text(None) == gt.DASH and gt.duration_text(-5) == "0 s"
    assert gt.distance_text(850) == "850 m" and gt.distance_text(12_300) == "12.3 km"
    assert gt.distance_text(4.5e6) == "4.5 Mm"


# -- Commodity I'm at ---------------------------------------------------------

def test_terminal_at_matches_the_deepest_place():
    from src.utils.uex_commodities import CommodityData, Terminal
    data = CommodityData(terminals={
        1: Terminal(1, "Admin - Area 18", "Area 18", "ArcCorp", "Stanton", False),
        2: Terminal(2, "TDD Area 18", "Area 18", "ArcCorp", "Stanton", False),
        3: Terminal(3, "Baijini Point", "Baijini Point", "ArcCorp", "Stanton", True),
    })
    assert data.terminal_at(("Stanton", "ArcCorp", "Area18", "Riker Memorial")).id == 2
    assert data.terminal_at(("Stanton", "ArcCorp", "Baijini Point")).id == 3
    assert data.terminal_at(("Stanton", "ArcCorp")) is None
    assert data.terminal_at(()) is None


def test_main_window_fills_i_m_at_from_the_location():
    from src.gui.main_window import MainWindow
    win = MagicMock()
    win._telemetry_terminal_cache = None
    win._uex_commodities.terminal_at.return_value.label.return_value = "TDD Area 18 (ArcCorp)"
    assert MainWindow._telemetry_terminal(win, ("Stanton", "Area18")) == "TDD Area 18 (ArcCorp)"
    MainWindow._telemetry_terminal(win, ("Stanton", "Area18"))
    win._uex_commodities.terminal_at.assert_called_once()          # cached
    assert MainWindow._telemetry_terminal(win, ()) is None


# -- the Overlay tab ----------------------------------------------------------

class TestOverlayTab:
    def test_paste_box_shows_when_refused_and_saves(self, qapp, json_backend, monkeypatch):
        from src.gui.overlay_tab import OverlayTab
        tab = OverlayTab()
        assert tab._passphrase_row.isHidden()
        tab.set_telemetry_status(gt.STATUS_REFUSED)
        assert not tab._passphrase_row.isHidden()
        assert tr("sco.telemetry_passphrase") in tab._telemetry_status_label.text()
        changed = []
        tab.telemetry_passphrase_changed.connect(lambda: changed.append(True))
        clipboard = MagicMock()
        clipboard.text.return_value = "  new-phrase \n"
        monkeypatch.setattr("src.gui.overlay_tab.QApplication.clipboard",
                            staticmethod(lambda: clipboard))
        tab._paste_passphrase()
        assert AppSettings.get_sco_telemetry_passphrase() == "new-phrase" and changed == [True]
        tab._save_passphrase()                                      # unchanged: no second
        assert changed == [True]

    def test_says_where_the_passphrase_came_from(self, qapp, json_backend):
        from src.gui.overlay_tab import OverlayTab
        tab = OverlayTab()
        tab.set_telemetry_status(gt.STATUS_LIVE)
        tab.set_passphrase_source("PTU")
        assert tr("overlay.passphrase_from_profile", channel="PTU") in (
            tab._telemetry_status_label.text())
        tab.set_passphrase_source(st.PASTED_SOURCE)
        assert tr("overlay.passphrase_pasted") in tab._telemetry_status_label.text()

    def test_shows_the_passphrase_found_and_then_the_one_the_game_took(self, qapp, json_backend):
        from src.gui.overlay_tab import OverlayTab
        tab = OverlayTab()
        found, says = tab._found_passphrase, tab._telemetry_status_label
        assert found.isHidden()
        tab.set_telemetry_status(gt.STATUS_WAITING)
        tab.set_found_passphrases([("LIVE", "one"), ("PTU", "two")])
        assert not found.isHidden() and found.edit.text() == "one"
        assert says.text().endswith(tr("overlay.passphrase_from_profile", channel="LIVE"))
        tab.set_passphrase_source("PTU")
        assert found.edit.text() == "one"                           # not live yet
        tab.set_telemetry_status(gt.STATUS_LIVE)
        assert found.edit.text() == "two"
        assert says.text().endswith(tr("overlay.passphrase_from_profile", channel="PTU"))
        tab.set_passphrase_source(st.PASTED_SOURCE)
        assert found.isHidden()                                     # the paste box has it
        tab.set_telemetry_status(gt.STATUS_REFUSED)
        assert found.isHidden() and "game profile" not in says.text()
        tab.set_telemetry_status(gt.STATUS_WAITING)
        assert not found.isHidden()
        tab.set_found_passphrases([])
        assert found.isHidden() and "game profile" not in says.text()

    def test_the_passphrase_is_dots_until_show_and_again_out_of_sight(self, qapp, json_backend):
        from src.gui.overlay_tab import OverlayTab
        tab = OverlayTab()
        found = tab._found_passphrase
        tab.set_found_passphrases([("LIVE", "one")])
        tab._telemetry_box.set_open(True)
        tab.show()
        width = found.button.width()
        for leave, come_back in ((tab.hide, tab.show),
                                 (lambda: tab._telemetry_box.set_open(False),
                                  lambda: tab._telemetry_box.set_open(True)),
                                 (found.button.click, lambda: None)):
            assert found.edit.displayText() != "one" and found.button.text() == "Show"
            found.button.click()
            assert found.edit.displayText() == "one" and found.button.text() == "Hide"
            assert found.button.width() == width
            leave()
            come_back()
        assert found.edit.displayText() != "one" and found.edit.isReadOnly()
        found.button.click()
        tab.set_found_passphrases([("LIVE", "one"), ("PTU", "two")])
        assert found.edit.displayText() == "one"                    # the same one stays shown
        tab.set_found_passphrases([("LIVE", "new")])
        assert found.edit.text() == "new" and found.edit.displayText() != "new"
        assert found.button.text() == "Show"
        tab.hide()


def test_main_window_finds_the_passphrase_with_the_game_closed(
        qapp, tmp_path, monkeypatch, english_ui):
    """Ticking Enable game telemetry shows it, read on a thread. Nothing is kept,
    or shown by a read still under way, once the switch is off."""
    from tests.gui_window import build_main_window, retire_main_window
    for channel, value in (("LIVE", "one"), ("PTU", "two")):
        _profile(tmp_path / "sc" / channel, value)
    window = build_main_window(tmp_path, monkeypatch, "advanced")
    try:
        tab, nothing = window.overlay_tab, (None, [])

        def look():
            tab.status_wanted.emit()
            assert pump_until(lambda: window._passphrases_worker is None)
            return tab._found_passphrase.edit.text()

        assert look() == "" and window._passphrases_read == nothing
        tab._read_telemetry.setChecked(True)
        assert window._passphrases_worker is not None               # at the click, off this thread
        assert look() == "one"
        read = window._passphrases_read
        assert look() == "one" and window._passphrases_read is read
        AppSettings.set_active_channel("PTU")
        assert look() == "two"
        tab.status_wanted.emit()
        tab._read_telemetry.setChecked(False)                       # while one is being read
        assert look() == "" and window._passphrases_read == nothing
    finally:
        retire_main_window(window)


def test_a_slow_install_folder_holds_nothing_up(qapp, tmp_path, monkeypatch, english_ui):
    """One read at a time, never on the window's own thread, and an answer that
    comes as the app closes is dropped."""
    from tests.gui_window import build_main_window, retire_main_window
    window = build_main_window(tmp_path, monkeypatch, "advanced")
    let_go, threads = threading.Event(), []

    def slow(root, first, read):
        threads.append(threading.current_thread())
        let_go.wait(10)
        return "stamp", [("LIVE", "one")]

    monkeypatch.setattr(st, "found_passphrases", slow)
    try:
        AppSettings.set_sco_read_telemetry(True)
        for _ in range(3):
            window._show_found_passphrases()
        assert pump_until(lambda: threads)
        window._close_committed = True
        let_go.set()
        assert pump_until(lambda: window._passphrases_worker is None)
        assert len(threads) == 1 and threads[0] is not threading.main_thread()
        assert window.overlay_tab._found_passphrase.edit.text() == ""
        window._show_found_passphrases()
        assert window._passphrases_worker is None                   # none starts while closing
    finally:
        let_go.set()
        window._close_committed = False
        retire_main_window(window)


def test_a_read_that_fails_finds_nothing_and_logs_no_passphrase(monkeypatch, caplog):
    from src.gui.workers import FoundPassphrasesWorker

    def fails(*_asked):
        raise ValueError("secret")

    monkeypatch.setattr(st, "found_passphrases", fails)
    worker, answers = FoundPassphrasesWorker("root", "LIVE", (None, [])), []
    worker.finished.connect(answers.append)
    worker.run()
    assert answers == [(None, [])]
    assert "ValueError" in caplog.text and "secret" not in caplog.text


def test_reader_never_names_the_action_call():
    """The feed's own module stays read-only (EAC): it adds no call but the
    stream (``test_game_controls.py`` for the one module that does)."""
    import inspect
    assert "TriggerGameAction" not in inspect.getsource(st)
