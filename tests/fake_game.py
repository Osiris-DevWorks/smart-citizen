"""A stand-in for Star Citizen's telemetry service (a helper module, not a test
file, like event_loop.py).

``FakeGame`` is a real gRPC server on a free port of this PC with the two calls
Smart Citizen makes: ``TelemetryStream``, a frame every ``FRAME_S`` with the ship
as it stands, and the call that does one of the game's actions, which changes
that ship the way the game's own recordings show it (NAV takes a while to spool
and switches the shields' power off, the gear takes a while to move, and each
operator mode belongs to its master mode). It asks
for the passphrase as the game does, and keeps every action it was asked for in
``pressed``. ``error``, ``status``, ``first`` and ``deaf`` make it refuse one the
ways the game can, and ``answer_s`` makes it slow to answer.

``tests/test_game_controls.py`` runs the reader and the drawer against it.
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


class FakeGame:
    def __init__(self, passphrase: str = "a phrase", spool_s: float = 0.3, gear_s: float = 0.3):
        self.passphrase = passphrase
        self.spool_s, self.gear_s = spool_s, gear_s
        self.pressed: list[str] = []            # each action's name, in order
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
        self.lights = False
        self.operator = OPERATOR["v_set_guns_mode"]
        self.power = dict.fromkeys(POWER_SYSTEMS, True)
        self.shields = True                     # as the pilot has them: NAV has them off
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
        name, hold = Message(request).str_at(1), self.hold
        self.pressed.append(name)
        self.requests.append([number for number, _kind, _value in wire_fields(request)])
        self._stopping.wait(self.answer_s)
        if self.error is not None:
            context.abort(self.error, "")
        status = self.first.pop(0) if self.first else self.status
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
            flight = (enc_bytes(1, enc_int(2, gear))
                      + enc_bytes(3, enc_float(1, 182.0) + enc_float(2, 0.82)))
            power = b"".join(enc_int(number, on) for number, on
                             in enumerate(self.power.values(), 1) if on)
            mode = enc_int(1, self.mode) + (enc_int(2, 1) if now >= self.spooled_at else b"")
            state = (enc_str(1, "Cutlass Black") + enc_str(2, "DRAK_Cutlass_Black")
                     + enc_str(3, "Drake") + enc_int(5, self.lights) + enc_bytes(8, flight)
                     + enc_bytes(9, power) + enc_bytes(12, mode))
            frame += enc_bytes(3, enc_bytes(2, state))
        return frame
