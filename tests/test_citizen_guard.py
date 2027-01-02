"""Citizen Guard (5.0.0): the exposure check, the tamper alert, the known
programs, the key check, the impossible death, the flight recorder and the
incident folders."""
from pathlib import Path

import pytest

from src.utils import citizen_guard as cg
from src.utils import incidents
from src.utils.key_state import KeyWatch, parse_binding
from src.utils.sc_telemetry import PlayerState, ShipState, TelemetrySnapshot

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_own_actions():
    """What Smart Citizen sent is kept for the whole process; one test's
    note must not explain another test's event."""
    cg._own_actions.clear()
    yield
    cg._own_actions.clear()


ON = tuple((name, True) for name in ("powerplants", "engines", "weapons"))
OFF = tuple((name, False) for name in ("powerplants", "engines", "weapons"))


def snap(ship=None, player=None, events=()):
    return TelemetrySnapshot(ship=ship, player=player, event_counts=tuple(events))


def flying(**fields):
    fields.setdefault("name", "Gladius")
    fields.setdefault("class_name", "AEGS_Gladius")
    fields.setdefault("power", ON)
    fields.setdefault("speed", 200.0)
    fields.setdefault("landed", False)
    return ShipState(**fields)


# -- the exposure check -------------------------------------------------------

def write_cfg(folder: Path, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "user.cfg").write_text(text, encoding="utf-8")
    return folder


def test_read_exposure_reads_user_cfg(tmp_path):
    folder = write_cfg(tmp_path / "LIVE", f"{cg.ACTIONS_KEY} = 1\n{cg.EXTERNAL_KEY}=1\n")
    exposure = cg.read_exposure(folder)
    assert exposure.actions and exposure.external
    assert cg.warnings(exposure, actions_in_use=False) == [cg.EXTERNAL, cg.ACTIONS]


def test_the_last_line_wins_and_comments_are_left_out(tmp_path):
    folder = write_cfg(tmp_path / "LIVE", f"{cg.EXTERNAL_KEY}=1\n{cg.EXTERNAL_KEY}=0 ; local\n"
                       f"; {cg.ACTIONS_KEY}=1\n")
    exposure = cg.read_exposure(folder)
    assert not exposure.external and not exposure.actions


def test_no_user_cfg_is_no_warning(tmp_path):
    assert cg.warnings(cg.read_exposure(tmp_path / "missing"), actions_in_use=False) == []


def test_actions_warn_only_when_nothing_uses_them_and_not_after_keep_on():
    exposure = cg.Exposure(actions_cfg=True)
    assert cg.warnings(exposure, actions_in_use=True) == []
    assert cg.warnings(exposure, actions_in_use=False, kept_on=True) == []
    assert cg.warnings(exposure, actions_in_use=False) == [cg.ACTIONS]


def test_live_listening_on_every_interface_counts_as_external():
    assert cg.warnings(cg.Exposure(external_live=True), actions_in_use=True) == [cg.EXTERNAL]


@pytest.mark.parametrize("phrase,weak", [("MySecret123", True), ("short", True), (None, False),
                                         ("", False), ("a-long-random-phrase-9x", False)])
def test_weak_passphrase(phrase, weak):
    assert cg.passphrase_is_weak(phrase) is weak


# -- the tamper alert ---------------------------------------------------------

def test_the_first_look_only_remembers():
    watch = cg.ExposureWatch()
    assert watch.look("LIVE", cg.Exposure(actions_cfg=True)) == []


def test_a_setting_turned_on_by_something_else_is_a_tamper():
    watch = cg.ExposureWatch()
    watch.look("LIVE", cg.Exposure())
    found = watch.look("LIVE", cg.Exposure(external_cfg=True))
    assert found == [cg.Tamper("external_cfg", "LIVE")]
    # Once seen it stays remembered, so it is said once.
    assert watch.look("LIVE", cg.Exposure(external_cfg=True)) == []


def test_smart_citizens_own_write_is_no_tamper():
    watch = cg.ExposureWatch()
    watch.look("LIVE", cg.Exposure())
    watch.wrote("LIVE", "actions_cfg", True)
    assert watch.look("LIVE", cg.Exposure(actions_cfg=True)) == []


def test_a_setting_turned_off_is_no_tamper():
    watch = cg.ExposureWatch({"LIVE": {"actions_cfg": True}})
    assert watch.look("LIVE", cg.Exposure(actions_cfg=False)) == []


# -- the programs -------------------------------------------------------------

def test_known_programs_are_found_by_file_and_folder():
    stardeck = cg.Program(1, r"C:\Users\p\AppData\Roaming\Elgato\StreamDeck\Plugins"
                             r"\com.cloudimperiumgames.stardeck.sdPlugin\sc-streamdeck.exe")
    assert cg.known_program(stardeck).id == "stardeck"
    # The same file name anywhere else is not StarDeck.
    assert cg.known_program(cg.Program(2, r"C:\Temp\sc-streamdeck.exe")) is None


def test_our_own_process_is_smart_citizen_and_a_remote_one_never_known():
    assert cg.known_program(cg.Program(42, ""), own_pid=42).id == cg.SMART_CITIZEN
    assert cg.known_program(cg.Program(42, "", remote="192.168.1.9"), own_pid=42) is None


def test_trust_is_by_path_and_signer():
    trusted = [cg.Trusted(r"C:\Tools\deck.exe", "Someone")]
    assert cg.is_trusted(cg.Program(1, r"c:\tools\DECK.exe", "Someone"), trusted)
    assert not cg.is_trusted(cg.Program(1, r"C:\Tools\deck.exe", "Other"), trusted)
    assert not cg.is_trusted(cg.Program(1, r"C:\Other\deck.exe", "Someone"), trusted)


# -- the key check ------------------------------------------------------------

def checker(key_check=True, impossible_death=False):
    keys = cg.KeyLog()
    keys.set_bindings({"kb1_u": ("v_power_toggle",), "kb1_backspace": ("v_self_destruct",),
                       "kb1_ralt+y": ("v_eject",)})
    recorder = cg.FlightRecorder()
    check = cg.EventCheck(keys, recorder)
    check.key_check, check.impossible_death = key_check, impossible_death
    return keys, recorder, check


def test_power_off_with_no_key_is_a_finding():
    _keys, _rec, check = checker()
    assert check.take(snap(flying()), 100.0) == []
    found = check.take(snap(flying(power=OFF)), 100.5)
    assert [(f.kind, f.event, f.pressed) for f in found] == [(cg.KEY_CHECK, cg.POWER_OFF, "")]


def test_power_off_after_the_players_own_key_is_nothing():
    keys, _rec, check = checker()
    check.take(snap(flying()), 100.0)
    keys.pressed("kb1_u", when=99.8)
    assert check.take(snap(flying(power=OFF)), 100.5) == []


def test_a_key_pressed_too_long_ago_does_not_count():
    keys, _rec, check = checker()
    check.take(snap(flying()), 100.0)
    keys.pressed("kb1_u", when=90.0)
    assert len(check.take(snap(flying(power=OFF)), 100.5)) == 1


def test_smart_citizens_own_power_off_is_marked_as_ours():
    _keys, _rec, check = checker()
    check.take(snap(flying()), 1000.0)
    cg.note_own_action("v_power_set_off", when=1000.2)
    found = check.take(snap(flying(power=OFF)), 1000.5)
    assert found[0].pressed == "smart_citizen"


def test_leaving_the_seat_in_flight_without_a_key():
    _keys, _rec, check = checker()
    check.take(snap(flying(), events=(("leave_seat", 0),)), 10.0)
    found = check.take(snap(flying(), events=(("leave_seat", 1),)), 10.5)
    assert [f.event for f in found] == [cg.LEFT_SEAT]


def test_leaving_the_seat_landed_is_nothing():
    _keys, _rec, check = checker()
    check.take(snap(flying(landed=True, speed=0.0), events=(("leave_seat", 0),)), 10.0)
    assert check.take(snap(flying(landed=True, speed=0.0),
                           events=(("leave_seat", 1),)), 10.5) == []


def test_the_key_check_off_finds_nothing():
    _keys, _rec, check = checker(key_check=False)
    check.take(snap(flying()), 100.0)
    assert check.take(snap(flying(power=OFF)), 100.5) == []


# -- the impossible death -----------------------------------------------------

def full_player():
    return PlayerState(vitals=(("health", 1.0),))


def record_full(recorder, start, seconds=10.0, step=0.5):
    t = start
    while t < start + seconds:
        recorder.take(snap(flying(hull=1.0, shields=1.0), full_player(),
                           events=(("dead", 0),)), t, wall=t)
        t += step
    return t


def test_death_from_full_with_no_damage_is_a_finding():
    _keys, recorder, check = checker(key_check=False, impossible_death=True)
    end = record_full(recorder, 0.0)
    check.take(snap(flying(hull=1.0, shields=1.0), full_player(), events=(("dead", 0),)), end)
    found = check.take(snap(flying(hull=1.0, shields=1.0), full_player(),
                            events=(("dead", 1),)), end + 0.5)
    assert [f.kind for f in found] == [cg.IMPOSSIBLE_DEATH]


def test_death_after_damage_is_nothing():
    _keys, recorder, check = checker(key_check=False, impossible_death=True)
    end = record_full(recorder, 0.0)
    recorder.take(snap(flying(hull=0.4, shields=0.0), full_player(),
                       events=(("dead", 0),)), end, wall=end)
    check.take(snap(flying(hull=0.4), full_player(), events=(("dead", 0),)), end + 0.2)
    assert check.take(snap(flying(hull=0.0), full_player(), events=(("dead", 1),)),
                      end + 0.5) == []


def test_a_stalled_feed_says_nothing():
    _keys, recorder, check = checker(key_check=False, impossible_death=True)
    recorder.take(snap(flying(hull=1.0, shields=1.0), full_player()), 0.0, wall=0.0)
    check.take(snap(flying(), full_player(), events=(("dead", 0),)), 5.0)
    assert check.take(snap(flying(), full_player(), events=(("dead", 1),)), 5.5) == []


def test_the_players_own_self_destruct_is_nothing():
    keys, recorder, check = checker(key_check=True, impossible_death=True)
    end = record_full(recorder, 0.0)
    keys.pressed("kb1_backspace", when=end - 5.0)
    check.take(snap(flying(hull=1.0, shields=1.0), full_player(), events=(("dead", 0),)), end)
    assert check.take(snap(flying(hull=1.0, shields=1.0), full_player(),
                           events=(("dead", 1),)), end + 0.5) == []


# -- the flight recorder ------------------------------------------------------

def test_the_recorder_keeps_forty_seconds():
    recorder = cg.FlightRecorder()
    for second in range(100):
        recorder.take(snap(flying()), float(second), wall=float(second))
    times = [item[0] for item in recorder.items()]
    assert times[0] >= 99 - cg.RECORD_BEFORE_S - cg.RECORD_AFTER_S and times[-1] == 99


def test_frames_json_and_timeline_are_plain():
    import json
    recorder = cg.FlightRecorder()
    recorder.take(snap(flying(hull=1.0)), 1.0, wall=1000.0)
    recorder.take(snap(flying(hull=0.5)), 2.0, wall=1001.0)
    frames = cg.frames_json(recorder.items(), at=2.0)
    json.dumps(frames)
    assert frames[0]["seconds"] == -1.0
    assert any("hull 50%" in line for line in cg.timeline(recorder.items(), at=2.0))


# -- the key watch ------------------------------------------------------------

@pytest.mark.parametrize("binding,parsed", [
    ("kb1_u", ("key", ord("U"))), ("kb1_ralt+y", ("key", ord("Y"))),
    ("js2_button7", ("joy", 7)), ("js1_x", None), ("gp1_a", None)])
def test_parse_binding(binding, parsed):
    assert parse_binding(binding) == parsed


def test_key_watch_reports_each_press_once():
    down = {ord("U"): False}
    presses = []
    watch = KeyWatch(presses.append, key_down=lambda code: down.get(code, False),
                     buttons=lambda: 0)
    watch.set_bindings(["kb1_u"])
    watch.look()
    down[ord("U")] = True
    watch.look()
    watch.look()
    down[ord("U")] = False
    watch.look()
    assert presses == ["kb1_u"]


def test_the_key_watch_sends_nothing():
    # EAC rule: the key check reads key state only.
    text = (ROOT / "src/utils/key_state.py").read_text(encoding="utf-8")
    for forbidden in ("SendInput", "keybd_event", "SetWindowsHookEx", "RegisterRawInputDevices",
                      "ReadProcessMemory", "mouse_event"):
        assert forbidden not in text


def test_citizen_guard_never_triggers_a_game_action():
    # CIG's SDK licence: telemetry may update a display, never trigger an action.
    for name in ("src/utils/citizen_guard.py", "src/gui/citizen_guard.py",
                 "src/gui/citizen_guard_tab.py", "src/gui/citizen_guard_windows.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "send_action" not in text and "press_control" not in text, name


# -- the incident folders -----------------------------------------------------

def test_incidents_are_listed_newest_first_and_pruned(tmp_path):
    for second in range(5):
        incidents.new_folder(tmp_path, "Power off, no key", when=1_700_000_000 + second * 60)
    (tmp_path / incidents.CLIPS_FOLDER).mkdir()
    (tmp_path / "not an incident").mkdir()
    found = incidents.list_incidents(tmp_path)
    assert len(found) == 5 and found[0].when > found[-1].when
    assert found[0].title == "Power off, no key" and found[0].clip is None
    assert len(incidents.prune(tmp_path, keep=2)) == 3
    assert len(incidents.list_incidents(tmp_path)) == 2


def test_the_same_time_gets_a_number(tmp_path):
    first = incidents.new_folder(tmp_path, "Tamper", when=1_700_000_000)
    second = incidents.new_folder(tmp_path, "Tamper", when=1_700_000_000)
    assert first != second and second.name.endswith("(2)")


def test_a_report_hides_the_windows_user_name():
    assert "amr" not in incidents.hide_user(r"C:\Users\amr\Games\x.exe", home=r"C:\Users\amr")


class _FakeKernel32:
    """Stands in for kernel32: one process, whose file can change under it."""

    def __init__(self, image: str):
        self.image = image
        self.opened = []
        self.terminated = []
        self.closed = []

    def OpenProcess(self, access, inherit, pid):  # noqa: N802 (Windows' name)
        self.opened.append((access, pid))
        self.inherit = inherit
        return 77

    def QueryFullProcessImageNameW(self, handle, flags, buffer, size):  # noqa: N802
        buffer.value = self.image
        return bool(self.image)

    def TerminateProcess(self, handle, code):  # noqa: N802
        self.terminated.append(handle)
        return True

    def CloseHandle(self, handle):  # noqa: N802
        self.closed.append(handle)
        return True


def test_close_program_ends_the_program_it_was_asked_to():
    from src.utils import win_connections as wc
    kernel32 = _FakeKernel32(r"C:\Tools\Spy.exe")
    assert wc.close_program(4242, "c:/tools/spy.exe", kernel32=kernel32) is True
    assert kernel32.terminated == [77]
    assert kernel32.opened[0][0] & wc.PROCESS_TERMINATE
    assert kernel32.opened[0][0] & wc.PROCESS_QUERY_LIMITED_INFORMATION
    assert kernel32.closed == [77]
    assert kernel32.inherit is False                # the handle is never passed on


def test_close_program_never_ends_smart_citizen_or_no_process():
    import os

    from src.utils import win_connections as wc
    for pid in (os.getpid(), 0, -1):
        kernel32 = _FakeKernel32(r"C:\Tools\Spy.exe")
        assert wc.close_program(pid, r"C:\Tools\Spy.exe", kernel32=kernel32) is False
        assert kernel32.opened == []


def test_same_file_needs_both_paths():
    from src.utils import win_connections as wc
    assert wc.same_file("", r"C:\Tools\Spy.exe") is False
    assert wc.same_file(r"C:\Tools\Spy.exe", "") is False
    assert wc.same_file("", "") is False
    assert wc.same_file(r"C:\Tools\Spy.exe", "c:/tools/spy.exe") is True


def test_close_program_leaves_a_pid_another_program_took_over():
    from src.utils import win_connections as wc
    kernel32 = _FakeKernel32(r"C:\Windows\explorer.exe")
    assert wc.close_program(4242, r"C:\Tools\Spy.exe", kernel32=kernel32) is False
    assert kernel32.terminated == []
    assert kernel32.closed == [77]


def test_close_program_needs_a_file_it_can_check():
    from src.utils import win_connections as wc
    unknown = _FakeKernel32("")
    assert wc.close_program(4242, r"C:\Tools\Spy.exe", kernel32=unknown) is False
    assert unknown.terminated == []
    nameless = _FakeKernel32(r"C:\Tools\Spy.exe")
    assert wc.close_program(4242, "", kernel32=nameless) is False
    assert nameless.opened == []
