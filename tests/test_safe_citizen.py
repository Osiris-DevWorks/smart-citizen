"""Safe Citizen (5.0.0): the alerts, the escape steps, the game actions it
may send, the player's keys and the lines every voice has."""
from pathlib import Path

import pytest

from src.utils import safe_citizen as sc
from src.utils.sc_telemetry import (LIGHT_MAJOR, LIGHT_MINOR, PlayerState, ShipState,
                                    TelemetrySnapshot)

ROOT = Path(__file__).resolve().parent.parent


def snap(ship=None, player=None, events=()):
    return TelemetrySnapshot(ship=ship, player=player, event_counts=tuple(events))


def ship(**fields):
    fields.setdefault("class_name", "AEGS_Gladius")
    return ShipState(**fields)


def lines(callouts):
    return [callout.line for callout in callouts]


# -- the voices ---------------------------------------------------------------

def test_every_voice_has_every_line_and_the_beep():
    folder = ROOT / sc.SOUND_DIR
    assert (folder / sc.BEEP_FILE).is_file()
    missing = [sc.line_file(voice, line) for voice in sc.VOICES for line in sc.LINES
               if not (folder / sc.line_file(voice, line)).is_file()]
    assert missing == []


def test_no_voice_plays_nothing():
    assert sc.line_file(sc.VOICE_NONE, "interdiction") is None
    assert sc.line_file("uk_female", "no_such_line") is None
    assert sc.VOICE_DEFAULT == "uk_female"


# -- shields: the overall level for a bubble, the face for the rest ------------

def test_a_bubble_shield_speaks_for_the_whole():
    watch = sc.AlertWatch()
    watch.take(snap(ship(shields=1.0, shield_faces=(1.0,))), 0)
    said = lines(watch.take(snap(ship(shields=0.45, shield_faces=(0.45,))), 1))
    assert "shields_hit" in said and "shields_50" in said


def test_a_quadrant_shield_names_the_face():
    watch = sc.AlertWatch()
    full = (1.0, 1.0, 1.0, 1.0)
    watch.take(snap(ship(shields=1.0, shield_faces=full)), 0)
    # Front, Back, Left, Right: the left face loses the most.
    said = lines(watch.take(snap(ship(shields=0.8, shield_faces=(0.9, 1.0, 0.2, 1.0))), 1))
    assert "shield_port_hit" in said
    assert "shield_port_25" in said and "shield_port_50" in said
    assert not any(line.startswith("shields_") for line in said)


def test_two_faces_are_fore_and_aft():
    assert sc.shield_face_names(2) == ("fore", "aft")
    assert sc.shield_face_names(4) == ("fore", "aft", "port", "starboard")
    assert sc.shield_face_names(1) == () and sc.shield_face_names(0) == ()


def test_a_stage_left_unticked_is_not_said_and_a_stage_fires_once():
    watch = sc.AlertWatch()     # 75% is off by default
    watch.take(snap(ship(shields=1.0, shield_faces=(1.0,))), 0)
    assert "shields_75" not in lines(watch.take(snap(ship(shields=0.7, shield_faces=(0.7,))), 20))
    watch.take(snap(ship(shields=0.45, shield_faces=(0.45,))), 40)
    assert "shields_50" not in lines(watch.take(snap(ship(shields=0.44, shield_faces=(0.44,))), 60))


def test_a_new_hit_is_said_only_after_a_quiet_spell():
    watch = sc.AlertWatch()
    watch.take(snap(ship(shields=1.0)), 0)
    assert "shields_hit" in lines(watch.take(snap(ship(shields=0.98)), 1))
    assert "shields_hit" not in lines(watch.take(snap(ship(shields=0.96)), 2))
    assert "shields_hit" in lines(watch.take(snap(ship(shields=0.94)), 2 + sc.NEW_HIT_AFTER_S))


# -- the other alerts ----------------------------------------------------------

def test_a_missile_lock_is_held_and_repeats_after_the_line_and_its_quiet():
    watch = sc.AlertWatch()
    locked = ship(lights=(("MISL", LIGHT_MINOR),))
    assert lines(watch.take(snap(locked), 0)) == ["missile"]
    watch.spoken(sc.MISSILE, 1.0)      # the line ended at 1 s: 3 s of quiet
    assert lines(watch.take(snap(locked), 3.9)) == []
    assert lines(watch.take(snap(locked), 4.0)) == ["missile"]
    assert lines(watch.take(snap(ship()), 5)) == []


def test_the_worst_fault_light_wins():
    watch = sc.AlertWatch()
    lit = ship(lights=(("PWR", LIGHT_MINOR), ("SHLD", LIGHT_MAJOR)))
    assert lines(watch.take(snap(lit), 0)) == ["critical_shields"]


POWER_ON = tuple((name, True) for name in ("powerplants", "engines", "weapons", "coolers",
                                           "life_support", "gravity_generators", "sensors",
                                           "shield_generators", "shield_emitters"))


def powered(**off):
    return tuple((name, not off.get(name, False)) for name, _on in POWER_ON)


def test_weapons_light_in_nav_mode_is_not_a_fault():
    watch = sc.AlertWatch()
    lit = ship(master_mode="nav", master_spooled=True, lights=(("WPN", LIGHT_MINOR),))
    assert lines(watch.take(snap(lit), 0)) == []


def test_weapons_light_in_scm_mode_is_a_fault():
    watch = sc.AlertWatch()
    lit = ship(master_mode="scm", master_spooled=True, lights=(("WPN", LIGHT_MINOR),))
    assert lines(watch.take(snap(lit), 0)) == ["fault_weapons"]


def test_quantum_light_in_scm_mode_is_not_a_fault():
    watch = sc.AlertWatch()
    lit = ship(master_mode="scm", master_spooled=True, lights=(("QDRV", LIGHT_MAJOR),))
    assert lines(watch.take(snap(lit), 0)) == []


def test_lights_while_the_mode_spools_say_nothing():
    watch = sc.AlertWatch()
    lit = ship(master_mode="scm", master_spooled=False,
               lights=(("WPN", LIGHT_MINOR), ("QDRV", LIGHT_MINOR)))
    assert lines(watch.take(snap(lit), 0)) == []


def test_a_system_switched_off_is_not_a_fault():
    watch = sc.AlertWatch()
    lit = ship(power=powered(coolers=True), lights=(("COOL", LIGHT_MINOR),))
    assert lines(watch.take(snap(lit), 0)) == []
    # Another light still speaks.
    lit = ship(power=powered(coolers=True), lights=(("COOL", LIGHT_MINOR), ("THR", LIGHT_MINOR)))
    assert lines(watch.take(snap(lit), 1)) == ["fault_thrusters"]


def test_a_ship_switched_off_has_no_faults():
    watch = sc.AlertWatch()
    off = tuple((name, False) for name, _on in POWER_ON)
    lit = ship(power=off, lights=tuple((light, LIGHT_MAJOR) for light in sc.FAULT_LIGHTS))
    assert lines(watch.take(snap(lit), 0)) == []


def test_shields_switched_off_are_not_a_hit_or_down():
    watch = sc.AlertWatch(sc.AlertSettings(shield_stages=set(sc.SHIELD_STAGES)))
    watch.take(snap(ship(shields=1.0, power=POWER_ON)), 0)
    off = ship(shields=0.0, power=powered(shield_generators=True))
    assert lines(watch.take(snap(off), 1)) == []
    # Back on and charging: nothing on the way up, and a real hit later speaks.
    for second, level in ((2, 0.2), (4, 0.6), (8, 1.0)):
        assert lines(watch.take(snap(ship(shields=level, power=POWER_ON)), second)) == []
    assert "shields_hit" in lines(watch.take(snap(ship(shields=0.9, power=POWER_ON)), 9))


def test_shields_that_drop_on_a_mode_change_are_not_a_hit():
    watch = sc.AlertWatch()
    watch.take(snap(ship(shields=1.0, master_mode="scm", master_spooled=True)), 0)
    switching = ship(shields=0.6, master_mode="nav", master_spooled=False)
    assert lines(watch.take(snap(switching), 1)) == []
    settled = ship(shields=0.5, master_mode="nav", master_spooled=True)
    assert lines(watch.take(snap(settled), 3)) == []
    hit = ship(shields=0.3, master_mode="nav", master_spooled=True)
    assert "shields_hit" in lines(watch.take(snap(hit), 20))


def test_faults_wait_until_the_ship_settles_after_a_switch():
    watch = sc.AlertWatch()
    watch.take(snap(ship(master_mode="scm", master_spooled=True, power=POWER_ON)), 0)
    # Mode switched: a light that flickers on meanwhile says nothing.
    flicker = ship(master_mode="nav", master_spooled=True, power=POWER_ON,
                   lights=(("THR", LIGHT_MINOR),))
    assert lines(watch.take(snap(flicker), 1)) == []
    assert lines(watch.take(snap(flicker), 1 + sc.SETTLE_S - 0.1)) == []
    # Still lit once settled: a real fault.
    assert lines(watch.take(snap(flicker), 1 + sc.SETTLE_S)) == ["fault_thrusters"]


def test_powering_the_ship_on_says_no_fault_while_it_wakes():
    watch = sc.AlertWatch()
    off = tuple((name, False) for name, _on in POWER_ON)
    watch.take(snap(ship(power=off)), 0)
    waking = ship(power=POWER_ON, lights=(("PWR", LIGHT_MINOR), ("COOL", LIGHT_MAJOR)))
    assert lines(watch.take(snap(waking), 1)) == []
    settled = ship(power=POWER_ON)
    assert lines(watch.take(snap(settled), 3)) == []
    assert lines(watch.take(snap(settled), 10)) == []


def test_each_alert_speaks_only_in_the_seats_it_matters_to():
    locked = ship(lights=(("MISL", LIGHT_MINOR), ("COOL", LIGHT_MINOR)), boost_critical=True)
    heard = {}
    for role in ("pilot", "gunner", "crew", None):
        watch = sc.AlertWatch(sc.AlertSettings(on={**sc.ALERT_ON_DEFAULT, sc.BOOST: True}))
        player = PlayerState(crew_role=role, vitals=(("health", 0.1),))
        heard[role] = set(lines(watch.take(snap(locked, player), 0)))
    assert heard["pilot"] == {"missile", "fault_cooling", "boost_critical", "health_low"}
    assert heard["gunner"] == {"health_low"}
    assert heard["crew"] == {"fault_cooling", "health_low"}
    assert heard[None] == heard["pilot"]


def test_every_alert_names_its_seats():
    assert set(sc.ALERT_ROLES) == set(sc.ALERT_IDS)
    assert not sc.heard_in(sc.INTERDICTION, "gunner")
    assert sc.heard_in(sc.INTERDICTION, None)


def test_quantum_travel_cut_short_is_said_but_an_arrival_is_not():
    watch = sc.AlertWatch()
    watch.take(snap(ship(quantum_state="traveling", quantum_eta_s=40.0)), 0)
    assert "quantum_pulled" in lines(watch.take(snap(ship(quantum_state="cooldown")), 1))
    watch.take(snap(ship(quantum_state="traveling", quantum_eta_s=0.5)), 2)
    assert "quantum_pulled" not in lines(watch.take(snap(ship(quantum_state="cooldown")), 3))


def test_countermeasures_low_against_what_the_ship_carried():
    watch = sc.AlertWatch()
    watch.take(snap(ship(noise=8, decoys=20)), 0)
    assert "noise_low" in lines(watch.take(snap(ship(noise=2, decoys=20)), 1))
    assert "noise_empty" in lines(watch.take(snap(ship(noise=0, decoys=20)), 2))


def test_downed_is_said_once_from_the_game_event():
    watch = sc.AlertWatch()
    watch.take(snap(ship(), PlayerState(), events=(("downed", 0),)), 0)
    assert "downed" in lines(watch.take(snap(ship(), PlayerState(), events=(("downed", 1),)), 1))
    again = snap(ship(), PlayerState(), events=(("downed", 1),))
    assert "downed" not in lines(watch.take(again, 2))


def test_an_alert_switched_off_says_nothing():
    settings = sc.with_alert(sc.AlertSettings(), sc.MISSILE, on=False)
    watch = sc.AlertWatch(settings)
    assert lines(watch.take(snap(ship(lights=(("MISL", LIGHT_MINOR),))), 0)) == []


# -- the escape: telemetry moves the steps on, it never presses ------------------

def test_the_steps_run_in_order_and_end_with_the_advisor():
    steps = sc.EscapeSteps()
    steps.start(0, ship(quantum_state="traveling", noise=8), advisor_s=30)
    assert steps.current == sc.STEP_QUANTUM
    assert not steps.pressed(sc.STEP_POWER, 1)          # not its turn
    steps.take(ship(quantum_state="idle", noise=8), 1)
    assert steps.current == sc.STEP_NOISE
    assert not steps.pressed(sc.STEP_NOISE, 2)          # no button: the player's key
    steps.take(ship(quantum_state="idle", noise=7), 2)
    assert steps.current == sc.STEP_POWER
    assert steps.pressed(sc.STEP_POWER, 3)
    view = steps.view(3)
    assert view.current is None and view.advisor_left == 30
    steps.take(None, 33)
    assert not steps.view(33).active


def test_the_escape_gives_up_by_itself():
    steps = sc.EscapeSteps()
    steps.start(0, ship(quantum_state="traveling"))
    steps.take(ship(quantum_state="traveling"), sc.ESCAPE_GIVE_UP_S + 1)
    assert not steps.active


def test_a_test_moves_on_by_itself():
    steps = sc.EscapeSteps()
    steps.start(0, None, advisor_s=0, test=True)
    for n in range(1, 4):
        steps.take(None, n * sc.TEST_STEP_S)
    assert not steps.active


def test_only_the_two_escape_actions_are_sent():
    from src.utils import game_actions
    assert set(sc.STEP_ACTIONS.values()) == set(game_actions.ALLOWED_ACTIONS)
    assert sc.STEP_NOISE not in sc.STEP_ACTIONS
    with pytest.raises(ValueError):
        game_actions.send_action("v_weapon_countermeasure_noise_launch", None)


# -- the player's own keys -----------------------------------------------------

def test_the_keys_come_from_the_players_bindings(tmp_path):
    from src.utils import sc_keybinds
    path = tmp_path / sc_keybinds.ACTIONMAPS
    path.parent.mkdir(parents=True)
    path.write_text(
        '<ActionMaps><actionmap name="spaceship_movement">'
        '<action name="v_toggle_qdrive_engagement"><rebind input="kb1_lalt+b"/></action>'
        '</actionmap></ActionMaps>', encoding="utf-8")
    keys = sc_keybinds.step_keys(tmp_path)
    assert keys["quantum"] == ("Left Alt + B", False)
    assert keys["noise"] == (sc_keybinds.DEFAULT_KEYS["noise"], True)


def test_no_bindings_file_gives_the_defaults():
    from src.utils import sc_keybinds
    keys = sc_keybinds.step_keys(None)
    assert {step: text for step, (text, _default) in keys.items()} == sc_keybinds.DEFAULT_KEYS


# -- edges mutation testing found unpinned --------------------------------------

def test_a_level_is_ready_again_only_past_its_margin():
    level = sc._Level()
    assert level.crossed(0.25, 0.25)                    # on the level fires
    assert not level.crossed(0.25 + sc.REARM_MARGIN, 0.25)
    assert not level.crossed(0.2, 0.25)                 # still under: not again
    level.crossed(0.25 + sc.REARM_MARGIN + 0.01, 0.25)
    assert level.crossed(0.25, 0.25)


def test_a_level_back_inside_its_margin_stays_spent():
    level = sc._Level()
    level.crossed(0.25, 0.25)
    level.crossed(0.25 + sc.REARM_MARGIN / 2, 0.25)
    assert not level.crossed(0.25, 0.25)


def test_a_drop_of_exactly_the_smallest_hit_is_a_hit():
    watch = sc.AlertWatch()
    assert watch._hit(sc.HULL, sc.HIT_MIN_DROP, 0.0, 0)
    assert not sc.AlertWatch()._hit(sc.HULL, sc.HIT_MIN_DROP / 2, 0.0, 0)
    assert not sc.AlertWatch()._hit(sc.HULL, 0.5, 0.9, 0)      # a repair is no hit


def test_a_hit_soon_after_another_is_not_new():
    watch = sc.AlertWatch()
    assert watch._hit(sc.HULL, 1.0, 0.9, 6)
    assert not watch._hit(sc.HULL, 0.9, 0.8, 7)


def test_a_repeated_hit_is_said_again_once_its_repeat_has_passed():
    watch = sc.AlertWatch(sc.with_alert(sc.AlertSettings(), sc.HULL, repeat=5))
    assert watch._hit(sc.HULL, 1.0, 0.9, 100)
    assert not watch._hit(sc.HULL, 0.9, 0.8, 102)
    assert watch._hit(sc.HULL, 0.8, 0.7, 105)


@pytest.mark.parametrize("fields, line", [
    ({"hydrogen_fuel": 0.2}, "hydrogen_low"),
    ({"quantum_fuel": 0.2}, "quantum_fuel_low"),
])
def test_fuel_on_its_level_is_low_and_on_by_default(fields, line):
    assert line in lines(sc.AlertWatch().take(snap(ship(**fields)), 0))
    above = {name: 0.21 for name in fields}
    assert line not in lines(sc.AlertWatch().take(snap(ship(**above)), 0))


def test_health_on_its_level_is_low():
    player = PlayerState(vitals=(("health", 0.3),))
    assert "health_low" in lines(sc.AlertWatch().take(snap(ship(), player), 0))


def test_quantum_stopped_just_as_it_arrives_is_no_interruption():
    watch = sc.AlertWatch()
    watch.take(snap(ship(quantum_state="traveling", quantum_eta_s=sc.QUANTUM_EARLY_S)), 0)
    assert "quantum_pulled" not in lines(watch.take(snap(ship(quantum_state="cooldown")), 1))


def test_the_escape_waits_its_whole_time():
    steps = sc.EscapeSteps()
    steps.start(100, ship(quantum_state="traveling"))
    steps.take(ship(quantum_state="traveling"), 100 + sc.ESCAPE_GIVE_UP_S)
    assert steps.active


@pytest.mark.parametrize("was, now, said", [
    (True, False, True), (None, False, False), (False, False, False), (True, True, False),
])
def test_unbreathable_air_is_said_when_it_starts(was, now, said):
    watch = sc.AlertWatch()
    watch.take(snap(ship(), PlayerState(breathable=was)), 0)
    after = lines(watch.take(snap(ship(), PlayerState(breathable=now)), 1))
    assert ("air_unbreathable" in after) is said


def test_another_ship_starts_its_hits_again():
    watch = sc.AlertWatch()
    watch.take(snap(ship(hull=1.0)), 0)
    assert "ship_damaged" in lines(watch.take(snap(ship(hull=0.9)), 0.5))
    other = {"class_name": "DRAK_Cutlass_Black"}
    watch.take(snap(ship(hull=1.0, **other)), 1)
    assert "ship_damaged" in lines(watch.take(snap(ship(hull=0.9, **other)), 2))


def test_settings_that_keep_an_alert_on_keep_its_line_held():
    watch = sc.AlertWatch()
    locked = ship(lights=(("MISL", LIGHT_MINOR),))
    assert lines(watch.take(snap(locked), 0)) == ["missile"]
    watch.set_settings(sc.AlertSettings())
    assert lines(watch.take(snap(locked), 0.5)) == []


def test_the_alerts_defaults():
    """What a new player gets: each alert on or off, and its repeat."""
    assert sc.ALERTS == (
        (sc.INTERDICTION, True, 5), (sc.MISSILE, True, 3), (sc.SHIELDS, True, 0),
        (sc.HULL, True, 0), (sc.FAULTS, True, 0), (sc.QUANTUM_INTERRUPTED, True, 0),
        (sc.COUNTERMEASURES, True, 0), (sc.FUEL, True, 30), (sc.BOOST, False, 0),
        (sc.OXYGEN, True, 10), (sc.HEALTH, True, 10),
    )


# -- the helmet reminder ---------------------------------------------------------

def test_the_helmet_reminder_follows_the_air_and_the_oxygen():
    settings = sc.AlertSettings()
    assert sc.helmet_need(None, settings) is None
    assert sc.helmet_need(PlayerState(breathable=True, vitals=(("oxygen", 0.9),)),
                          settings) is None
    assert sc.helmet_need(PlayerState(breathable=True, vitals=(("oxygen", 0.25),)),
                          settings) == sc.HELMET_OXYGEN
    # Air that cannot be breathed comes first, whatever the oxygen.
    assert sc.helmet_need(PlayerState(breathable=False, vitals=(("oxygen", 0.1),)),
                          settings) == sc.HELMET_AIR
    assert sc.helmet_need(PlayerState(breathable=None), settings) is None


def test_the_air_reminder_closes_by_itself_in_space():
    settings, reminder = sc.AlertSettings(), sc.HelmetReminder()
    space = PlayerState(breathable=False, vitals=(("oxygen", 0.9),))
    assert reminder.need(space, settings, 100.0) == sc.HELMET_AIR
    assert reminder.need(space, settings, 100.0 + sc.HELMET_AIR_SHOW_S - 0.1) == sc.HELMET_AIR
    assert reminder.need(space, settings, 100.0 + sc.HELMET_AIR_SHOW_S) is None
    # Oxygen running low still shows while the air stays bad.
    low = PlayerState(breathable=False, vitals=(("oxygen", 0.1),))
    assert reminder.need(low, settings, 200.0) == sc.HELMET_OXYGEN
    # Breathable air again, then out: it shows again.
    assert reminder.need(PlayerState(breathable=True), settings, 300.0) is None
    assert reminder.need(space, settings, 301.0) == sc.HELMET_AIR


def test_the_helmet_reminder_is_off_with_the_oxygen_alert():
    settings = sc.with_alert(sc.AlertSettings(), sc.OXYGEN, on=False)
    assert sc.helmet_need(PlayerState(breathable=False), settings) is None


def test_the_helmet_key_comes_from_the_players_bindings(tmp_path):
    from src.utils import sc_keybinds
    assert sc_keybinds.helmet_key(None) == (sc_keybinds.DEFAULT_HELMET_KEY, True)
    assert sc_keybinds.DEFAULT_HELMET_KEY == "Left Alt + H"
    path = tmp_path / sc_keybinds.ACTIONMAPS
    path.parent.mkdir(parents=True)
    path.write_text(
        '<ActionMaps><actionmap name="player">'
        '<action name="toggle_helmet_light"><rebind input="kb1_l"/></action>'
        '<action name="player_equip_helmet"><rebind input="kb1_lctrl+h"/></action>'
        '</actionmap></ActionMaps>', encoding="utf-8")
    # An action for the helmet's light is not the helmet.
    assert sc_keybinds.helmet_key(tmp_path) == ("Left Ctrl + H", False)
