"""Safe Citizen's Qt side (5.0.0): the voice queue, the controller that a
tablet's pop-up talks to, and the Safe Citizen tab saving what it shows."""
import time

import pytest

from src.gui.safe_citizen import SAFE_TAB, SafeCitizen, VoicePlayer, sound_path
from src.utils import safe_citizen as sc
from src.utils.game_actions import STATUS_OK, ActionResult
from src.utils.sc_telemetry import ShipState, TelemetrySnapshot
from src.utils.settings import AppSettings
from tests.event_loop import pump_until


@pytest.fixture
def on(qapp, tmp_profile):
    AppSettings.set_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON, True)
    return tmp_profile


@pytest.fixture
def played():
    return []


@pytest.fixture
def safe(on, played, monkeypatch):
    monkeypatch.setattr(SafeCitizen, "_show_alert", lambda self, view: None)
    controller = SafeCitizen(lambda: [], lambda: None,
                             player=VoicePlayer(play=lambda path: played.append(path) or True))
    yield controller
    controller.shut_down()


def test_the_interdiction_line_comes_after_its_beep(qapp):
    player = VoicePlayer(play=lambda path: True)
    player.voice = "uk_female"
    assert player.clips("interdiction") == [sound_path(sc.BEEP_FILE),
                                            sound_path("voice_uk_female_interdiction.wav")]
    assert player.clips("missile") == [sound_path("voice_uk_female_missile.wav")]
    player.voice = sc.VOICE_NONE
    assert player.clips("interdiction") == []


def test_lines_play_one_after_another_and_say_when_they_end(qapp):
    played, ended = [], []
    player = VoicePlayer(play=lambda path: played.append(path) or True)
    player.finished.connect(lambda alert, _at: ended.append(alert))
    player.say(sc.MISSILE, "missile")
    player.say(sc.HULL, "ship_damaged")
    assert len(played) == 1 and player.busy(sc.HULL)
    assert pump_until(lambda: ended == [sc.MISSILE, sc.HULL], seconds=15)
    assert [p.rsplit("_", 1)[-1] for p in played] == ["missile.wav", "damaged.wav"]


def test_the_voice_test_plays_the_interdiction_line(safe, played):
    safe.voice_test()
    assert played[0].endswith(sc.BEEP_FILE)


def test_no_pop_up_on_a_tablet_until_an_interdiction(safe):
    assert safe.tablet_meta() is None
    safe.test_alert()
    meta = safe.tablet_meta()
    assert meta["tab"] == SAFE_TAB and meta["test"]
    assert [(s["id"], s["state"], s["button"]) for s in meta["steps"]] == [
        ("quantum", "now", True), ("noise", "next", False), ("power", "next", True)]


def test_a_tap_in_a_test_sends_nothing(safe, monkeypatch):
    sent = []
    monkeypatch.setattr("src.utils.game_actions.send_action",
                        lambda *a: sent.append(a) or ActionResult(STATUS_OK, ""))
    safe.test_alert()
    safe.tablet_action("step:power")       # not its turn
    assert safe.escape.current == sc.STEP_QUANTUM
    safe.tablet_action("step:quantum")
    assert safe.escape.current == sc.STEP_NOISE
    safe.tablet_action("step:noise")       # the player's own key
    assert safe.escape.current == sc.STEP_NOISE and sent == []


def test_a_tap_sends_its_one_action_and_moves_on_when_the_game_says_ok(safe, monkeypatch):
    sent = []
    monkeypatch.setattr("src.utils.game_actions.send_action",
                        lambda action, _pass: sent.append(action) or ActionResult(STATUS_OK, ""))
    safe.escape.start(time.monotonic(), ShipState(quantum_state="traveling"))
    safe.tablet_action("step:quantum")
    safe.tablet_action("step:quantum")     # a second tap while it is sent
    assert pump_until(lambda: safe.escape.current == sc.STEP_NOISE)
    assert sent == ["v_toggle_qdrive_engagement"]


def test_evade_sends_exit_quantum_then_power_off_from_one_tap(safe, monkeypatch):
    """Citizen's Watch branch: one tap, both actions, the gap between them."""
    sent = []
    monkeypatch.setattr(sc, "EVADE_GAP_S", 0.05)
    monkeypatch.setattr("src.utils.game_actions.send_action",
                        lambda action, _pass: sent.append(action) or ActionResult(STATUS_OK, ""))
    safe.escape.start(time.monotonic(), ShipState(quantum_state="traveling"))
    assert safe.tablet_meta()["evade"]["path"] == "evade"
    safe.tablet_action("evade")
    safe.tablet_action("evade")            # a second tap while it runs
    assert pump_until(lambda: safe.escape.current is None)
    assert sent == ["v_toggle_qdrive_engagement", "v_power_set_off"]
    assert "evade" not in (safe.tablet_meta() or {})


def test_evade_stops_when_the_game_refuses(safe, monkeypatch):
    sent = []
    refused = ActionResult("map_inactive", "")
    monkeypatch.setattr("src.utils.game_actions.send_action",
                        lambda action, _pass: sent.append(action) or refused)
    safe.escape.start(time.monotonic(), ShipState(quantum_state="traveling"))
    safe.tablet_action("evade")
    assert pump_until(lambda: sent and not safe._sending)
    assert sent == ["v_toggle_qdrive_engagement"]
    assert safe.escape.current == sc.STEP_QUANTUM


def test_evade_in_a_test_sends_nothing(safe, monkeypatch):
    sent = []
    monkeypatch.setattr("src.utils.game_actions.send_action", lambda *a: sent.append(a))
    safe.test_alert()
    safe.tablet_action("evade")
    assert safe.escape.current is None and sent == []


def test_telemetry_alone_never_sends_an_action(safe, monkeypatch):
    from src.gui.sco_telemetry import STATUS_LIVE
    sent = []
    monkeypatch.setattr("src.utils.game_actions.send_action", lambda *a: sent.append(a))
    safe.escape.start(time.monotonic(), ShipState(quantum_state="traveling", noise=8))
    for state, noise in (("traveling", 8), ("idle", 8), ("idle", 7)):
        safe.set_telemetry(STATUS_LIVE, TelemetrySnapshot(
            ship=ShipState(quantum_state=state, noise=noise)))
    assert safe.escape.current == sc.STEP_POWER
    qapp_wait = time.monotonic() + 0.3
    pump_until(lambda: time.monotonic() > qapp_wait)
    assert sent == []


def test_the_tab_saves_what_it_shows(on):
    from src.gui.safe_citizen_tab import SafeCitizenTab
    tab = SafeCitizenTab()
    changes = []
    tab.changed.connect(lambda: changes.append(1))
    assert tab.voice.currentData() == sc.VOICE_DEFAULT
    tab.voice.setCurrentIndex(tab.voice.findData("us_male"))
    tab.advisor_time.setCurrentIndex(tab.advisor_time.findData(60))
    tab._ticks["alert_missile"].setChecked(False)
    tab._repeats[sc.FUEL].setCurrentIndex(tab._repeats[sc.FUEL].findData(1))
    tab._stage_ticks[(sc.SHIELDS, "75")].setChecked(True)
    assert AppSettings.get_safe_citizen_voice() == "us_male"
    assert AppSettings.get_safe_citizen_advisor_seconds() == 60
    assert not AppSettings.get_safe_citizen_alert_on(sc.MISSILE)
    assert not tab._repeats[sc.MISSILE].isEnabled()
    assert AppSettings.get_safe_citizen_alert_repeat(sc.FUEL) == 1
    assert "75" in AppSettings.get_safe_citizen_shield_stages()
    assert len(changes) == 5
    tab.deleteLater()


def test_the_helmet_pop_up_shows_the_key_until_the_air_is_breathable(safe):
    from src.gui.sco_telemetry import STATUS_LIVE
    from src.utils.sc_telemetry import PlayerState
    safe.set_telemetry(STATUS_LIVE, TelemetrySnapshot(player=PlayerState(breathable=False)))
    helmet = safe.tablet_meta()["helmet"]
    assert helmet["key"] == "Left Alt + H" and "steps" not in safe.tablet_meta()
    # An escape goes first; the helmet waits behind it.
    safe.test_alert()
    assert "helmet" not in safe.tablet_meta()
    safe.escape.stop()
    safe.set_telemetry(STATUS_LIVE, TelemetrySnapshot(player=PlayerState(breathable=True)))
    assert safe.tablet_meta() is None


def test_the_pc_pop_up_draws_the_helmet_reminder(qapp):
    from src.gui.safe_citizen_alert import SafeCitizenAlert, helmet_closes
    alert = SafeCitizenAlert()
    alert.set_helmet(sc.HELMET_OXYGEN, "Left Alt + H", 25)
    alert.show_view(sc.EscapeView())
    assert alert.isVisible() and alert.helmet_up
    assert "25" in helmet_closes(sc.HELMET_OXYGEN, 25)
    alert.grab()                          # paints without raising
    alert.set_helmet(None)
    alert.show_view(sc.EscapeView())
    assert not alert.isVisible()
    alert.deleteLater()
