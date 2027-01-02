"""Citizen Guard's Qt side (5.0.0): the alerts a look raises, the quiet
cases, the incident folder an event leaves and the tab."""
import pytest

from src.gui import citizen_guard as guard_module
from src.gui.citizen_guard import AMBER, RED, STATUS_OFF, STATUS_WARNING, CitizenGuard
from src.utils import citizen_guard as cg
from src.utils import incidents
from src.utils.sc_telemetry import ShipState, TelemetrySnapshot
from src.utils.settings import AppSettings


@pytest.fixture(autouse=True)
def no_own_actions():
    """What Smart Citizen sent is kept for the whole process; one test's
    note must not explain another test's event."""
    cg._own_actions.clear()
    yield
    cg._own_actions.clear()


ON = tuple((name, True) for name in ("powerplants", "engines", "weapons"))
OFF = tuple((name, False) for name in ("powerplants", "engines", "weapons"))


class FakePlayer:
    def __init__(self):
        self.voice, self.volume, self.said = "uk_female", 100, []

    def say(self, alert, line, first=False):
        self.said.append(line)

    def stop(self):
        pass


class FakeKeys:
    def __init__(self):
        self.running = False

    def start(self):
        self.running = True
        return True

    def stop(self):
        self.running = False

    def set_bindings(self, bindings):
        pass


@pytest.fixture
def guard(qapp, tmp_profile, monkeypatch):
    monkeypatch.setattr(CitizenGuard, "look", lambda self: None)
    AppSettings.set_citizen_guard_switch(AppSettings.CITIZEN_GUARD_ON, True)
    made = CitizenGuard(player=FakePlayer(), key_watch=FakeKeys())
    made.alerts = []
    made.alert.connect(lambda look, title, lines: made.alerts.append((look, title, lines)))
    yield made
    made.shut_down()


def look(programs=(), exposures=None, own_pid=1):
    return {"view": None, "bindings": {"kb1_u": ("v_power_toggle",)},
            "exposures": exposures or {"LIVE": cg.Exposure()},
            "programs": list(programs), "own_pid": own_pid}


def test_everything_is_off_by_default(qapp, tmp_profile, monkeypatch):
    monkeypatch.setattr(CitizenGuard, "look", lambda self: None)
    made = CitizenGuard(player=FakePlayer(), key_watch=FakeKeys())
    try:
        assert not made.on and made.status() == STATUS_OFF
    finally:
        made.shut_down()


def test_an_untrusted_program_is_an_amber_alert_once(guard):
    stranger = cg.Program(77, r"C:\Temp\thing.exe")
    guard._take_look(look([stranger]))
    guard._take_look(look([stranger]))
    assert [a[0] for a in guard.alerts] == [AMBER]
    assert "citizen_guard." not in guard.alerts[0][1]
    assert guard.player.said == [guard_module.LINE_UNKNOWN]


def test_known_trusted_and_our_own_programs_are_quiet(guard):
    AppSettings.set_citizen_guard_trusted([cg.Trusted(r"C:\Tools\deck.exe", "")])
    guard._take_look(look([cg.Program(1, ""), cg.Program(5, r"C:\Tools\deck.exe"),
                           cg.Program(6, r"C:\Wingman\WingmanAI.exe")]))
    assert guard.alerts == []


def test_trusting_a_program_keeps_it_quiet_next_time(guard):
    stranger = cg.Program(77, r"C:\Temp\thing.exe")
    guard._take_look(look([stranger]))
    guard.trust(guard.programs[stranger.path.lower()])
    guard.forget(stranger.path)
    guard.trust(guard.programs[stranger.path.lower()])
    assert [t.path for t in AppSettings.get_citizen_guard_trusted()] == [stranger.path]


def test_actions_on_with_nothing_using_them_is_a_warning(guard):
    guard._take_look(look(exposures={"LIVE": cg.Exposure(actions_cfg=True)}))
    assert guard.warnings == [cg.ACTIONS] and guard.status() == STATUS_WARNING
    guard.keep_actions_on()
    assert guard.warnings == [] and guard.status() != STATUS_WARNING


def test_a_tamper_is_a_red_alert_and_an_incident(guard, tmp_profile):
    guard._take_look(look())
    guard._take_look(look(exposures={"LIVE": cg.Exposure(external_cfg=True)}))
    assert [a[0] for a in guard.alerts] == [RED]
    assert all("citizen_guard." not in line for line in guard.alerts[0][2])
    guard.shut_down()                        # finishes the incident now
    found = incidents.list_incidents(AppSettings.get_incidents_dir())
    assert len(found) == 1 and found[0].report.is_file()
    text = found[0].report.read_text(encoding="utf-8")
    assert "not proof" in text


def test_it_was_me_clears_the_tamper(guard):
    guard._take_look(look())
    guard._take_look(look(exposures={"LIVE": cg.Exposure(actions_cfg=True)}))
    guard.it_was_me()
    assert guard.tampers == []


def snapshot(power):
    ship = ShipState(name="Gladius", class_name="AEGS_Gladius", power=power, speed=200.0,
                     landed=False)
    return TelemetrySnapshot(ship=ship)


def test_power_off_with_no_key_saves_an_incident_with_telemetry(guard):
    from src.gui.sco_telemetry import STATUS_LIVE
    guard.set_telemetry(STATUS_LIVE, snapshot(ON))
    guard.set_telemetry(STATUS_LIVE, snapshot(OFF))
    assert [a[0] for a in guard.alerts] == [RED]
    assert guard.player.said == [guard_module.LINE_POWER_OFF]
    guard.shut_down()
    found = incidents.list_incidents(AppSettings.get_incidents_dir())
    assert len(found) == 1
    assert (found[0].folder / incidents.TELEMETRY_FILE).is_file()


def test_power_off_with_stardeck_connected_is_saved_without_an_alert(guard):
    from src.gui.sco_telemetry import STATUS_LIVE
    stardeck = cg.Program(9, r"C:\x\com.cloudimperiumgames.stardeck.sdPlugin\sc-streamdeck.exe")
    guard._take_look(look([stardeck]))
    guard.set_telemetry(STATUS_LIVE, snapshot(ON))
    guard.set_telemetry(STATUS_LIVE, snapshot(OFF))
    assert guard.alerts == []
    guard.shut_down()
    assert len(incidents.list_incidents(AppSettings.get_incidents_dir())) == 1


def test_close_program_never_closes_a_known_one(guard, monkeypatch):
    closed = []
    monkeypatch.setattr("src.utils.win_connections.close_program",
                        lambda pid, path: closed.append(pid) or True)
    guard._take_look(look([cg.Program(6, r"C:\Wingman\WingmanAI.exe")]))
    assert guard.close_program(next(iter(guard.programs.values()))) is False
    assert closed == []


def test_the_tab_builds_and_shows_the_status(guard):
    from src.gui.citizen_guard_tab import CitizenGuardTab
    tab = CitizenGuardTab(guard)
    try:
        tab.show()
        guard.changed.emit()
        tab.retranslate_ui()
    finally:
        tab.close()
        tab.deleteLater()
