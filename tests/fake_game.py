"""A stand-in for Star Citizen's telemetry service (a helper module, not a test
file, like event_loop.py).

``FakeGame`` is a real gRPC server on a free port of this PC with the two calls
Smart Citizen makes: ``TelemetryStream``, a frame every ``FRAME_S`` with the ship
as it stands, and the call that does one of the game's actions, which changes
that ship the way the game's own recordings show it (NAV takes a while to spool
and switches the shields' power off, the gear takes a while to move, and each
operator mode belongs to its master mode). It asks for the passphrase as the
game does, and keeps every action it was asked for in ``pressed``, with how long
it is held in ``held``. ``error``, ``status``, ``first`` and ``deaf`` make it
refuse one the ways the game can, and ``answer_s`` makes it slow to answer.

``tests/test_game_controls.py`` and ``tests/test_sco_cockpit.py`` run the
reader, the drawer and the tablet view against it.
"""
from __future__ import annotations

import threading
import time
from concurrent import futures

import grpc

from src.utils.sc_telemetry import (
    POWER_SYSTEMS, Message, enc_bytes, enc_float, enc_int, enc_str, wire_fields,
)

SERVICE = "sc.game.telemetry.v1.GameTelemetryService"
FRAME_S = 0.05
NAV, SCM = 1, 2
RETRACTED, DEPLOYING, DEPLOYED, RETRACTING = 1, 2, 3, 4
ON_FOOT, SEATED = 1, 3
OPERATOR = {"v_set_guns_mode": 3, "v_set_scan_mode": 6, "v_set_mining_mode": 7,
            "v_set_quantum_mode": 8, "v_set_refuel_mode": 9, "v_set_salvage_mode": 11}
# The operator modes this ship has, by the master mode they belong to: asked
# for another, the game says OK and does nothing.
IN_BOTH = {"v_set_scan_mode", "v_set_mining_mode", "v_set_salvage_mode"}
FITTED = {NAV: {"v_set_quantum_mode", *IN_BOTH}, SCM: {"v_set_guns_mode", *IN_BOTH}}
POWER = {"weapons": ("weapons",), "thrusters": ("engines",),
         "shields": ("shield_generators", "shield_emitters")}
# The ship's other switches: the action for each way, and what it makes of which. It
# says OK to the two for the doors' locks and to ESP's one as well, and does nothing. And
# it has the two for decoupled flight the wrong way round (LIVE 5.0.205).
SWITCHED = {
    "v_vtol_on": ("vtol", True), "v_vtol_off": ("vtol", False),
    "v_transform_deploy": ("wings", True), "v_transform_retract": ("wings", False),
    "v_open_all_doors": ("doors", True), "v_close_all_doors": ("doors", False),
    "v_ifcs_speed_limiter_on": ("limiter", True), "v_ifcs_speed_limiter_off": ("limiter", False),
    "v_ifcs_gsafe_on": ("gsafe", True), "v_ifcs_gsafe_off": ("gsafe", False),
    "v_ifcs_gravity_compensation_on": ("gravity", True),
    "v_ifcs_gravity_compensation_off": ("gravity", False),
    "v_ifcs_vector_decoupling_on": ("decoupled", False),
    "v_ifcs_vector_decoupling_off": ("decoupled", True),
    "v_ifcs_throttle_set_sticky": ("cruise", True), "v_ifcs_throttle_set_normal": ("cruise", False),
    "v_light_amplification_on": ("night", True), "v_light_amplification_off": ("night", False),
    "v_weapon_gimbals_state_set_locked": ("gimbals", True),
    "v_weapon_gimbals_state_set_unlocked": ("gimbals", False),
    "v_weapon_staggered_fire_on": ("staggered", True),
    "v_weapon_staggered_fire_off": ("staggered", False),
    "v_weapon_pip_prec_line_on": ("precision", True),
    "v_weapon_pip_prec_line_off": ("precision", False),
    "v_weapon_pip_fade_on": ("fade", True), "v_weapon_pip_fade_off": ("fade", False),
    "v_weapon_pip_set_lag": ("lag", True), "v_weapon_pip_set_lead": ("lag", False),
    "v_weapon_pip_combination_type_set_single": ("single", True),
    "v_weapon_pip_combination_type_set_combined_weapon_group": ("single", False),
}
# The proximity assist has an action for each way too, and the game does nothing at either.
TOGGLES = {"v_ifcs_vector_decoupling_toggle": "decoupled",
           "v_ifcs_proximity_assist_toggle": "proximity"}
# Where the feed has them: the flight settings by field number, and the weapons'
# settings.
FLIGHT_FIELDS = {"esp": 2, "gravity": 3, "gsafe": 4, "limiter": 7, "proximity": 8}
WEAPON_FIELDS = {"precision": 3, "staggered": 4, "lag": 5, "single": 6, "fade": 7, "gimbals": 8}
# What the game holds down when asked. Any other action asked for with a time it
# refuses.
HOLDABLE = {"foip_viewownplayer", "v_ifcs_speed_limiter_down", "v_ifcs_speed_limiter_up",
            "v_invoke_ping", "v_scanning_trigger_scan"}
FAR = 3.4028234663852886e38                     # a height the game has none for


class FakeGame:
    def __init__(self, passphrase: str = "a phrase", spool_s: float = 0.3, gear_s: float = 0.3):
        self.passphrase = passphrase
        self.spool_s, self.gear_s = spool_s, gear_s
        self.pressed: list[str] = []            # each action's name, in order
        self.held: dict[str, int] = {}          # and for how long, in milliseconds
        self.requests: list[list[int]] = []     # and which fields its message had
        self.error = None                       # a grpc.StatusCode to fail the call with
        self.status = None                      # a TriggerGameActionStatus to answer
        self.first: list[int] = []              # the same for the next few only
        self.deaf = False                       # it answers OK and does nothing
        # So often after its power came on it says OK to its engines and leaves them off.
        self.starting, self._not_yet = 0, 0
        self.answer_s = 0.0                     # how long it takes to answer
        # An Event: what it is asked for now it does, and answers once that is set.
        self.hold = None
        self.in_ship = True
        self.mode, self.spooled_at = SCM, 0.0
        self.gear, self.gear_at = RETRACTED, 0.0
        self.landed = False
        self.lights = False
        self.operator = OPERATOR["v_set_guns_mode"]
        self.power = dict.fromkeys(POWER_SYSTEMS, True)
        self.shields = True                     # as the pilot has them: NAV has them off
        # Off, all of them: it has VTOL and no other shape.
        self.switches = dict.fromkeys((
            "vtol", "doors", "locks", "night", "decoupled", "cruise", *FLIGHT_FIELDS,
            *WEAPON_FIELDS), False)
        self.altitude = 1840.0                  # None in space
        self.guns = ("KLWE_LaserRepeater_S3_902296844062", "BEHR_BallisticCannon_S3_902296844070")
        self.port = 0
        self._stopping = threading.Event()
        self._server = None

    # -- running --------------------------------------------------------------

    def start(self) -> str:
        """Serve; returns the address."""
        self._server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        self._server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(SERVICE, {
            "TelemetryStream": grpc.unary_stream_rpc_method_handler(self._stream),
            "TriggerGameAction": grpc.unary_unary_rpc_method_handler(self._act)}),))
        self.port = self._server.add_insecure_port("127.0.0.1:0")
        self._server.start()
        return f"127.0.0.1:{self.port}"

    def stop(self) -> None:
        self._stopping.set()
        if self._server is not None:
            self._server.stop(None).wait(5)

    def _check(self, context) -> None:
        sent = dict(context.invocation_metadata()).get("authorization")
        if sent != f"Bearer {self.passphrase}":
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "")

    # -- its two calls --------------------------------------------------------

    def _stream(self, _request, context):
        self._check(context)
        while context.is_active() and not self._stopping.is_set():
            yield self.frame()
            time.sleep(FRAME_S)

    def _act(self, request, context):
        self._check(context)
        name, held, hold = Message(request).str_at(1), Message(request).int_at(2), self.hold
        self.pressed.append(name)
        if held:
            self.held[name] = held
            if name not in HOLDABLE:
                return enc_int(1, 6)
        self.requests.append([number for number, _kind, _value in wire_fields(request)])
        self._stopping.wait(self.answer_s)
        if self.error is not None:
            context.abort(self.error, "")
        status = self.first.pop(0) if self.first else self.status
        if status is None and self.landed and name.startswith("v_ifcs_speed_limiter_"):
            status = 7                          # FILTERED, as the game has it there
        if status is not None:
            return enc_int(1, status) + enc_str(2, "said the game")
        if not self.deaf:
            self.do(name)
        if hold is not None:
            hold.wait(10)
        return enc_int(1, 1)

    # -- the ship -------------------------------------------------------------

    def do(self, name: str) -> None:
        """What the ship does for an action, or for the player's own key."""
        now = time.monotonic()
        if name in ("v_master_mode_set_scm", "v_master_mode_set_nav"):
            self.mode = NAV if name.endswith("nav") else SCM
            self.spooled_at = now + self.spool_s
            self._power("shields", self.shields)
            self.operator = OPERATOR["v_set_quantum_mode" if self.mode == NAV
                                     else "v_set_guns_mode"]
        elif name in ("v_deploy_landing_system", "v_retract_landing_system"):
            self.gear = DEPLOYED if name.startswith("v_deploy") else RETRACTED
            self.gear_at = now + self.gear_s
        elif name.startswith("v_lights_"):
            self.lights = name.endswith("_on")
        elif name == "v_power_set_thrusters_on" and self._not_yet:
            self._not_yet -= 1
        elif name in ("v_power_set_on", "v_power_set_off"):
            self._not_yet = self.starting
            for system in self.power:
                if name.endswith("_on"):        # the engines are left as they are
                    self.power[system] |= system != "engines"
                else:                           # and the weapons say that they are on yet
                    self.power[system] = system == "weapons"    # cig-oss/starcitizen-sdk#16
            self._power("shields", name.endswith("_on"))
        elif name.startswith("v_power_set_"):
            _set, system, on = name.removeprefix("v_power_").split("_")
            self._power(system, on == "on")
        elif name in FITTED[self.mode]:
            self.operator = OPERATOR[name]
        elif name in TOGGLES:
            self.switches[TOGGLES[name]] = not self.switches[TOGGLES[name]]
        elif name in SWITCHED:
            switch, on = SWITCHED[name]
            if switch in self.switches:
                self.switches[switch] = on

    def _power(self, system: str, on: bool) -> None:
        if system == "shields":
            self.shields, on = on, on and self.mode == SCM
        for name in POWER[system]:
            self.power[name] = on

    def frame(self) -> bytes:
        now = time.monotonic()
        gear = self.gear
        if now < self.gear_at:
            gear = DEPLOYING if gear == DEPLOYED else RETRACTING
        actor = (enc_int(1, SEATED) + enc_int(5, self.operator) if self.in_ship
                 else enc_int(1, ON_FOOT))
        frame = enc_bytes(1, enc_int(1, 1)) + enc_bytes(6, enc_bytes(2, actor))
        frame += enc_bytes(9, enc_int(1, 3))
        if self.in_ship:
            on = self.switches
            moved = enc_int(1, self.landed) + enc_int(2, gear)
            if "vtol" in on:
                moved += enc_int(3, DEPLOYED if on["vtol"] else RETRACTED)
            # Each has two flags: the pilot's switch, and whether that is in effect now.
            # ESP and G-Safe are not without engines, nor is the proximity assist with
            # nothing near (recordings of 5.0). What the game reports is flying coupled.
            # Last, the flight computer.
            idle = {"proximity"} | (set() if self.power["engines"] else {"esp", "gsafe"})
            flags = {number: (on[name], on[name] and name not in idle)
                     for name, number in FLIGHT_FIELDS.items()}
            coupled, cruise = not on["decoupled"], on["cruise"]
            flags |= {1: (coupled, coupled), 5: (cruise, cruise), 11: (True, True)}
            assists = b"".join(enc_bytes(number, enc_int(1, is_set) + enc_int(2, works))
                               for number, (is_set, works) in flags.items())
            instruments = enc_float(1, 182.0) + enc_float(2, 0.82)
            if self.altitude is None:           # in space: no height, and the ground too far
                instruments += enc_float(7, FAR)
            else:
                instruments += (enc_float(6, self.altitude) + enc_float(7, self.altitude - 230)
                                + enc_float(8, -3.4) + enc_float(10, 99.0))
            flight = (enc_bytes(1, moved) + enc_bytes(2, assists + enc_int(19, on["night"]))
                      + enc_bytes(3, instruments))
            fire = b"".join(enc_int(number, on[name]) for name, number in WEAPON_FIELDS.items())
            frame += enc_bytes(4, enc_bytes(1, fire) + enc_str(3, "All Weapons") + b"".join(
                enc_bytes(4, enc_str(1, gun) + enc_int(2, 1) + enc_int(3, 1))
                for gun in self.guns))
            power = b"".join(enc_int(number, on) for number, on
                             in enumerate(self.power.values(), 1) if on)
            mode = enc_int(1, self.mode) + (enc_int(2, 1) if now >= self.spooled_at else b"")
            state = (enc_str(1, "Cutlass Black") + enc_str(2, "DRAK_Cutlass_Black")
                     + enc_str(3, "Drake") + enc_int(5, self.lights)
                     + enc_bytes(6, enc_int(1, 1 if on["doors"] else 2)
                                 + enc_int(2, 2 if on["locks"] else 1)) + enc_bytes(8, flight)
                     + enc_bytes(9, power) + enc_bytes(12, mode))
            frame += enc_bytes(3, enc_bytes(2, state))
        return frame
