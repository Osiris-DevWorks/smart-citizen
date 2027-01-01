"""What Smart Citizen can ask Star Citizen to do: the game controls (4.1.0). Qt-free.

The game's telemetry service (``sc_telemetry``) has a call beside the feed,
``TriggerGameAction``, that does one of the game's own actions. The overlay
drawer's Controls tab uses it for the ship's controls, those of mining and
salvage, and a few on foot, and the tablet view's cockpit for more of the
ship's, once the player turns on **Enable game controls**
(``AppSettings.SCO_GAME_CONTROLS``, off by default) and the game's own **Game
Telemetry Actions** option.

What holds it to that:

* ``ACTIONS`` is every action there is here, 123 of them, each a choice of one
  of the controls. ``control_request`` makes the call's message from a
  control and a choice, never from an action's name, so nothing else can be
  asked for: no weapon fires, no cargo is dropped, nothing ejects or
  self-destructs.
* ``press_control`` is the only code that makes the call. It runs for a press
  of a control and for nothing else: CIG's terms for the service want each
  action started by the player, and never by a display that updates.
* The call goes to the game on 127.0.0.1, over the connection the feed comes
  in on. It is no key press and no mouse input, and nothing touches the
  game's process.

``control_state`` reads how the ship stands on a control from the feed, for the
controls that have a reading (``STATED``). The game reports nothing back for the
rest: mining, salvage and what the player does on foot.

``tests/test_game_controls.py`` locks all of it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from src.utils.game_profile import read_profile_attribute
from src.utils.sc_telemetry import (
    Message, PlayerState, ShipState, TelemetryDecodeError, enc_int, enc_str, grpc_code,
    read_profile_passphrase,
)
from src.utils.ship_top_views import top_view_name, top_view_path

# The game's emotes that another app may start, in its own order.
EMOTES = (
    "agree", "angry", "atease", "attention", "blah", "bored", "bow", "burp", "cheer", "chicken",
    "clap", "come", "cry", "dance", "disagree", "failure", "flex", "flirt", "gasp", "gloat",
    "greet", "laugh", "launch", "point", "rude", "salute", "sit", "sleep", "smell", "taunt",
    "threaten", "wait", "wave", "whistle",
)

CONTROL_METHOD = "/sc.game.telemetry.v1.GameTelemetryService/TriggerGameAction"

# Every control of the Controls tab, in its order, with the game's action
# behind each choice. The game has toggles for most of these too; the actions
# here say what they want, so pressing one twice changes nothing.
ACTIONS = {
    "mode": {"scm": "v_master_mode_set_scm", "nav": "v_master_mode_set_nav"},
    "gear": {"up": "v_retract_landing_system", "down": "v_deploy_landing_system"},
    "lights": {"off": "v_lights_off", "on": "v_lights_on"},
    # The game's Flight has no button (``MODES``). It does nothing in SCM: a ship
    # with guns is in Combat there, and in NAV it is what is left with Quantum put
    # away. It is the mode a ship without guns goes back to (``OFF``).
    "operator": {
        "combat": "v_set_guns_mode", "scanning": "v_set_scan_mode",
        "quantum": "v_set_quantum_mode", "mining": "v_set_mining_mode",
        "salvage": "v_set_salvage_mode", "refuel": "v_set_refuel_mode",
        "flight": "v_set_flight_mode",
    },
    "power": {"off": "v_power_set_off", "on": "v_power_set_on"},
    "weapons": {"off": "v_power_set_weapons_off", "on": "v_power_set_weapons_on"},
    # The game's action says thrusters, its reading engines: one and the same.
    "engines": {"off": "v_power_set_thrusters_off", "on": "v_power_set_thrusters_on"},
    "shields": {"off": "v_power_set_shields_off", "on": "v_power_set_shields_on"},
    # On the tablet view's cockpit pages alone, from here to "night": each has
    # a reading too, and is there only while the pilot can use it.
    "vtol": {"off": "v_vtol_off", "on": "v_vtol_on"},
    "wings": {"off": "v_transform_retract", "on": "v_transform_deploy"},
    "doors": {"off": "v_close_all_doors", "on": "v_open_all_doors"},
    "locks": {"off": "v_unlock_all_doors", "on": "v_lock_all_doors"},
    "limiter": {"off": "v_ifcs_speed_limiter_off", "on": "v_ifcs_speed_limiter_on"},
    "gimbals": {"off": "v_weapon_gimbals_state_set_unlocked",
                "on": "v_weapon_gimbals_state_set_locked"},
    "staggered": {"off": "v_weapon_staggered_fire_off", "on": "v_weapon_staggered_fire_on"},
    "precision": {"off": "v_weapon_pip_prec_line_off", "on": "v_weapon_pip_prec_line_on"},
    "fade": {"off": "v_weapon_pip_fade_off", "on": "v_weapon_pip_fade_on"},
    "lag": {"off": "v_weapon_pip_set_lead", "on": "v_weapon_pip_set_lag"},
    "single": {"off": "v_weapon_pip_combination_type_set_combined_weapon_group",
               "on": "v_weapon_pip_combination_type_set_single"},
    "gsafe": {"off": "v_ifcs_gsafe_off", "on": "v_ifcs_gsafe_on"},
    # A toggle for both ways (``TOGGLED``). Its reading says which way it goes, and a
    # press on what it is on already is never sent. The game has no other for ESP.
    "esp": {"off": "v_ifcs_toggle_esp", "on": "v_ifcs_toggle_esp"},
    "gravity": {"off": "v_ifcs_gravity_compensation_off", "on": "v_ifcs_gravity_compensation_on"},
    # A toggle as well, and the game does nothing at its one for each way either (``CIG_BUGS``).
    # Wind compensation and stability are left out: they do nothing in game yet (LIVE 5.0.205).
    "proximity": {"off": "v_ifcs_proximity_assist_toggle", "on": "v_ifcs_proximity_assist_toggle"},
    # A toggle as well. The game has one for each way too, but the wrong way round: its on
    # flies coupled and its off decoupled (LIVE 5.0.205). A press on either asked for what
    # the ship did already, and the game said OK.
    "decoupled": {"off": "v_ifcs_vector_decoupling_toggle",
                  "on": "v_ifcs_vector_decoupling_toggle"},
    # Cruise control is a throttle that stays where it is let go.
    "cruise": {"off": "v_ifcs_throttle_set_normal", "on": "v_ifcs_throttle_set_sticky"},
    "night": {"off": "v_light_amplification_off", "on": "v_light_amplification_on"},
    # From here on the game sends no reading of how a control stands.
    "ship": {
        "landing": "v_atc_request", "dock": "v_toggle_docking_request",
        "ping": "v_invoke_ping", "hail": "v_target_hail",
        "engage": "v_toggle_qdrive_engagement", "ports": "v_toggle_all_portlocks",
    },
    # More focus is a narrower scan (tried in LIVE 5.0.205).
    "scan": {"scan": "v_scanning_trigger_scan", "narrower": "v_inc_scan_focus_level",
             "wider": "v_dec_scan_focus_level"},
    "limit": {"less": "v_ifcs_speed_limiter_down", "more": "v_ifcs_speed_limiter_up"},
    # In mining mode: "modes" swaps the laser between fracturing and extraction.
    # The laser's power is neither here nor in the feed: the game takes no action
    # that turns it up or down, and its Toggle Laser Beam (High / low),
    # v_mining_use_permanent_modifier, did nothing in game. The laser never fires
    # from here, and dropping the cargo (v_jettison_volatile_cargo) is left out on
    # purpose.
    "mining": {"modes": "v_toggle_mining_laser_type"},
    "mining_module": {"1": "v_mining_use_consumable1", "2": "v_mining_use_consumable2",
                      "3": "v_mining_use_consumable3"},
    # In salvage mode.
    "salvage_focus": {
        "all": "v_salvage_focus_all_heads", "left": "v_salvage_focus_left",
        "right": "v_salvage_focus_right", "fracture": "v_salvage_focus_fracture",
        "disintegrate": "v_salvage_focus_disintegrate",
    },
    "salvage_modifier": {
        "focused": "v_salvage_cycle_modifiers_focused", "left": "v_salvage_cycle_modifiers_left",
        "right": "v_salvage_cycle_modifiers_right",
        "structural": "v_salvage_cycle_modifiers_structural",
    },
    "salvage_gimbal": {"switch": "v_salvage_toggle_gimbal_mode", "reset": "v_salvage_reset_gimbal"},
    "salvage_spacing": {"less": "v_salvage_decrease_beam_spacing",
                        "more": "v_salvage_increase_beam_spacing"},
    "salvage_axis": {"switch": "v_salvage_toggle_beam_spacing_axis"},
    # On foot.
    "foot": {
        "visor": "visor_wipe", "helmet": "toggleEquipHelmet", "flashlight": "toggle_flashlight",
        "inventory": "pc_pit_inventory", "mobiglas": "mobiglas", "starmap": "v_starmap",
    },
    "emote": {name: f"emote_{name}" for name in EMOTES},
}
# The controls the feed has a reading for: those of the drawer's tab too, and
# the ship's other switches (``sc_telemetry.ShipState.switches``).
SWITCHES = ("limiter", "gimbals", "staggered", "precision", "fade", "lag", "single", "gsafe",
            "esp", "gravity", "proximity", "decoupled", "cruise", "night")
STATED = ("mode", "gear", "lights", "operator", "power", "weapons", "engines", "shields",
          "vtol", "wings", "doors", "locks") + SWITCHES
# Of those the ones with one action for both ways: asked for twice, it is off again.
TOGGLED = tuple(control for control in STATED if len(set(ACTIONS[control].values())) == 1)
# What the game says OK to and does not do (LIVE 5.0.205, the doors' locks are
# cig-oss/starcitizen-sdk#17). Their buttons say so, and a press sends nothing. Take one out
# here, and out of the test plan, once the game does it.
CIG_BUGS = ("locks", "esp", "proximity")
# The actions the game holds down when asked, for as long as they take effect:
# a ping is charged, a scan runs while it is held, and the speed limiter goes
# on moving. Milliseconds, and no other action may have any.
HOLD_MS = {("ship", "ping"): 1000, ("scan", "scan"): 3000, ("limit", "less"): 300,
           ("limit", "more"): 300}
# The feed's power reading (``sc_telemetry.POWER_SYSTEMS``) behind each power
# control but "power", which goes by those and the sensors. The rest of a ship can be on
# in one that is not started (recordings of 5.0).
POWER_READINGS = {"weapons": "weapons", "engines": "engines", "shields": "shield_generators"}
STARTED = (*POWER_READINGS.values(), "sensors")
# What a press asks for as well, once the game has done the first: its own power on
# leaves the engines off (LIVE 5.0.205).
AND_THEN = {("power", "on"): ("engines", "on")}
# So long after the game took a press on the power the feed may show the ship from before it yet:
# a frame is on its way for a moment, and a ship's systems go on and off one after the other.
FRAME_LATE_S = 1.5
# The master mode a choice needs: Combat belongs to SCM and Quantum to NAV, where the
# game also keeps the shields' power off. Every other operator mode goes with both.
NEEDS_MODE = {("operator", "combat"): "scm", ("operator", "quantum"): "nav",
              ("shields", "on"): "scm", ("ship", "engage"): "nav"}

# What the game blocks in a ship that is landed (LIVE 5.0.205).
IN_FLIGHT = ("limiter", "limit")
# The operator mode these belong to. The game has their actions in that one alone.
MODE_OF = {"scan": "scanning", "mining": "mining", "mining_module": "mining",
           **dict.fromkeys((control for control in ACTIONS if control.startswith("salvage_")),
                           "salvage")}

# The operator modes with a button.
MODES = tuple(mode for mode in ACTIONS["operator"] if mode != "flight")
# The ships with the gear for a mode, as ``ship_top_views`` names them: those that have
# a mining or a salvage controller in the game's own loadout for them, or a refuelling
# arm (LIVE 5.0.205). A tractor beam goes by a salvage controller too. The game says OK
# to the mode in any other ship, and nothing comes of it.
GEAR_SHIPS = {
    "mining": ("argo_mole", "drak_golem", "gama_hyun", "misc_prospector"),
    "salvage": (
        "aegs_reclaimer", "argo_moth", "argo_mpuv_1t", "argo_raft", "argo_srv", "cnou_nomad",
        "crus_spirit_a1", "crus_spirit_c1", "drak_caterpillar", "drak_cutlass_black",
        "drak_cutlass_blue", "drak_cutlass_red", "drak_cutlass_steel", "drak_golem_ox",
        "drak_ironclad", "drak_vulture", "espr_prowler_utility", "gama_hyun", "gama_railen",
        "gama_tyilui", "misc_fortune", "misc_hull_b", "misc_hull_c", "misc_reliant",
        "misc_reliant_mako", "misc_reliant_sen", "misc_reliant_tana", "orig_315p",
        "rsi_constellation_taurus", "rsi_hermes", "rsi_polaris", "rsi_salvation", "rsi_zeus_cl"),
    "refuel": ("misc_starfarer", "misc_starfarer_gemini", "misc_starlite"),
}
# Those a second press leaves again, as the game's own key for each does. The game
# takes no such toggle from another app, so a press says ``OFF``, and the tab asks
# for the mode the ship is in without them (``ControlsSection.press``).
OFF_AGAIN = ("scanning", "mining", "salvage", "refuel")
OFF = "off"

# How long the game gets to answer a press.
ANSWER_TIMEOUT_S = 3.0
# TriggerGameActionStatus, by number.
STATUS_OK = 1
# The same action again within 200 ms: the one before it is being done.
STATUS_SAME_AGAIN = 4
STATUSES = {0: "UNSPECIFIED", 1: "OK", 2: "UNKNOWN_ACTION", 3: "MAP_INACTIVE", 4: "RATE_LIMITED",
            5: "FAILED", 6: "HOLD_NOT_ALLOWED", 7: "FILTERED"}
# The game looked at the action and said not now: no such control in this seat
# or on foot, a menu or a cutscene. So it does take controls.
NOT_NOW = (3, 7)
# gRPC's codes for a call the server does not take at all.
OFF_CODES = ("PERMISSION_DENIED", "FAILED_PRECONDITION", "UNIMPLEMENTED")
# The game's Game Telemetry Actions option, in a channel's profile.
ACTIONS_OPTION = "GameTelemetryTriggerActions"
# The most of the game's own words about an answer that goes in the log.
DETAIL_LENGTH = 200


def pressed_again(control: str, choice: str) -> str:
    """What a press on *choice* asks for while *control* is on it already."""
    return OFF if control == "operator" and choice in OFF_AGAIN else choice


def control_request(control: str, choice: str) -> bytes:
    """The call's message for *choice* on *control*: its action's name, and
    for those of ``HOLD_MS`` how long it is held. KeyError for what ``ACTIONS``
    lacks."""
    request = enc_str(1, ACTIONS[control][choice])
    held = HOLD_MS.get((control, choice))
    return request + enc_int(2, held) if held else request


@dataclass(frozen=True)
class Answer:
    """How the game answered a press."""

    took: bool                      # it did it, and the feed shows the change
    # Whether it takes controls at all, None when the answer does not say.
    taking: Optional[bool] = None
    detail: str = ""                # for the log
    not_now: bool = False           # it may well do it a moment later


def read_answer(call, stated: bool = False) -> Answer:
    """The answer of a finished call (a gRPC future). The game does the same action again
    only after 200 ms. One of a control that is *stated* is asked for once more then: it can
    be the way back, or another one came between the two. Any other counts as taken, since
    the first is being done and a second one could undo it."""
    try:
        reply = Message(call.result())
        status = reply.int_at(1)
        words = " ".join(reply.str_at(2).split())[:DETAIL_LENGTH]
    except TelemetryDecodeError as e:
        return Answer(False, None, f"an answer that could not be read ({e})")
    except Exception as e:                      # grpc.RpcError, or a call cut off
        code = grpc_code(e)
        return Answer(False, False if code in OFF_CODES else None, code or type(e).__name__)
    detail = STATUSES.get(status, str(status))
    if words:
        detail += f" ({words})"
    if status == STATUS_OK or status == STATUS_SAME_AGAIN and not stated:
        return Answer(True, None, detail)
    not_now = status in NOT_NOW or status == STATUS_SAME_AGAIN
    return Answer(False, True if not_now else None, detail, not_now)


def press_control(stream, control: str, choice: str, answered: Callable[[Answer], None]) -> None:
    """Ask the game for *choice* on *control*, over the connection of *stream*
    (``sc_telemetry.TelemetryStream``). Returns at once; *answered* gets the
    ``Answer`` on one of gRPC's threads."""
    request = control_request(control, choice)
    # Citizen Guard's key check: a power off from here is Smart Citizen's own.
    from src.utils.citizen_guard import note_own_action
    note_own_action(ACTIONS[control][choice])
    call = stream.channel.unary_unary(CONTROL_METHOD).future(
        request, timeout=ANSWER_TIMEOUT_S, metadata=stream.metadata)
    call.add_done_callback(lambda done: answered(read_answer(done, control in STATED)))


def actions_off(channel_dir) -> bool:
    """Whether the game's own Game Telemetry Actions option is off, as a
    channel's profile has it. The game leaves out an option nobody changed,
    and this one starts off, so a profile with a telemetry passphrase and no
    word on it means off. One with neither says nothing."""
    option = read_profile_attribute(channel_dir, ACTIONS_OPTION)
    if option is None:
        return read_profile_passphrase(channel_dir) is not None
    return option != "1"


# -- how the ship stands ------------------------------------------------------

def on_foot(ship: Optional[ShipState], player: Optional[PlayerState]) -> bool:
    """Whether the player is out of any ship's seat: walking or floating, or
    in no ship at all."""
    if player is None:
        return False
    return player.locomotion in ("on_foot", "eva") or ship is None


def needed_mode(control: str, choice: str, master_mode: str) -> str:
    """The master mode *choice* on *control* needs in a ship that is in the
    other one (*master_mode*), "" when nothing stands in its way."""
    if master_mode not in ACTIONS["mode"]:      # a ship without them
        return ""
    needs = NEEDS_MODE.get((control, choice), "")
    return "" if needs == master_mode else needs


def modes_of(ship: Optional[ShipState], doing: str = "") -> tuple:
    """The operator modes with a button in *ship*: Mining, Salvage and Refuel only where
    it has the gear (``GEAR_SHIPS``). A ship that the app does not know, by its picture or
    from there, can be a new one that mines or salvages, so it has those two. The mode it
    is in, *doing*, is always there."""
    class_name = ship.class_name if ship is not None else ""
    picture = top_view_path(class_name)
    name = picture.stem if picture else top_view_name(class_name, (
        known for ships in GEAR_SHIPS.values() for known in ships))
    return tuple(mode for mode in MODES if mode == doing or mode not in GEAR_SHIPS
                 or (name in GEAR_SHIPS[mode] if name or mode == "refuel" else True))


def shown_readings(ship: Optional[ShipState], player: Optional[PlayerState]) -> tuple:
    """How the controls stand in a frame, to tell a frame that changes them
    from the many that do not."""
    return (on_foot(ship, player), None if player is None else player.operator_mode,
            None if ship is None else (
                ship.master_mode, ship.gear, ship.lights_on, ship.power, ship.vtol, ship.wings,
                ship.doors_open, ship.doors_locked, ship.switches))


@dataclass(frozen=True)
class ControlState:
    """How the ship stands on one control."""

    choice: str = ""        # the choice it is on, "" while on none of them
    there: bool = True      # False when the ship has no such control


NO_CONTROL = ControlState(there=False)


def _on_or_off(on) -> str:
    return "on" if on else "off"


def _switch(on: Optional[bool]) -> ControlState:
    return NO_CONTROL if on is None else ControlState(_on_or_off(on))


def control_state(control: str, ship: ShipState, player: Optional[PlayerState]) -> ControlState:
    """How *ship* stands on *control* (one of ``STATED``), from the feed's
    latest frame: a gear or a master mode still on its way counts as there."""
    if control in SWITCHES:
        return _switch(dict(ship.switches).get(control))
    if control in ("vtol", "wings"):
        shape = getattr(ship, control)
        return _switch(None if shape is None else shape in ("deploying", "deployed"))
    if control in ("doors", "locks", "lights"):
        return _switch({"doors": ship.doors_open, "locks": ship.doors_locked,
                        "lights": ship.lights_on}[control])
    if control == "mode":
        if ship.master_spooled is None:         # the ship has no master modes
            return NO_CONTROL
        mode = ship.master_mode or ""
        return ControlState(mode if mode in ACTIONS["mode"] else "")
    if control == "gear":
        if ship.gear is None:
            return NO_CONTROL
        return ControlState("down" if ship.gear in ("deploying", "deployed") else "up")
    if control == "operator":
        doing = (player.operator_mode if player is not None else None) or ""
        return ControlState(doing if doing in ACTIONS["operator"] else "")
    powered = dict(ship.power)
    if not powered:
        return NO_CONTROL
    if control == "power":
        # The ship is on for as long as any of these is. With the weapons, the
        # engines and the shields off it still runs, and has its sensors.
        return ControlState(_on_or_off(any(powered.get(name) for name in STARTED)))
    return ControlState(_on_or_off(powered.get(POWER_READINGS[control], False)))
