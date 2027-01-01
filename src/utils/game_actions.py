"""The two game actions Safe Citizen's tablet buttons send (5.0.0). Qt-free.

Star Citizen 5.0's telemetry service also takes a call that does one of the
game's own actions, ``TriggerGameAction``, when the player has turned on Game
Telemetry Actions in the game. The SDK's licence allows "documented commands
that the player deliberately initiates" and never an action triggered by
telemetry, so this module and ``game_controls`` (the Controls tab, 4.1.0)
are the only places Smart Citizen names the call. This one sends only the
actions in ``ALLOWED_ACTIONS``, and only ``send_action`` sends one: a tablet's Exit Quantum or Power Off button, one press one action
(``MainWindow._on_safe_step_pressed``). Nothing here runs on a timer or on
what the telemetry says, and nothing is a key press: the game does the action
itself, with no input sent to Windows. ``tests/test_sc_telemetry.py`` fails
on any other module that names the call, or on another action here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from src.utils.sc_telemetry import (
    TELEMETRY_ADDRESS, Message, enc_str, passphrase_metadata,
)

ACTION_METHOD = "/sc.game.telemetry.v1.GameTelemetryService/TriggerGameAction"
# The only actions Smart Citizen sends: Safe Citizen's Exit Quantum and Power
# Off steps.
ALLOWED_ACTIONS = frozenset({"v_toggle_qdrive_engagement", "v_power_set_off"})
# How long to wait for the game's answer.
ACTION_TIMEOUT_S = 2.0

# TriggerGameActionStatus, by name.
STATUS_OK = "ok"
ACTION_STATUSES = {1: STATUS_OK, 2: "unknown_action", 3: "map_inactive", 4: "rate_limited",
                   5: "failed", 6: "hold_not_allowed", 7: "filtered"}
# Smart Citizen's own, for a call that never got an answer.
STATUS_NO_GAME = "no_game"
STATUS_REFUSED = "refused"


@dataclass(frozen=True)
class ActionResult:
    status: str
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK


def encode_request(action: str) -> bytes:
    return enc_str(1, action)


def decode_response(data: bytes) -> ActionResult:
    answer = Message(data)
    return ActionResult(ACTION_STATUSES.get(answer.int_at(1), "unspecified"), answer.str_at(2))


def send_action(action: str, passphrase: Optional[str],
                address: str = TELEMETRY_ADDRESS) -> ActionResult:
    """Ask the game to do *action* once (one of ``ALLOWED_ACTIONS``),
    blocking until it answers or ``ACTION_TIMEOUT_S``. Run off the GUI
    thread. Raises ValueError for any other action; never raises for the
    game being away."""
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"not an action Smart Citizen sends: {action}")
    # Citizen Guard's key check: this one is Smart Citizen's own.
    from src.utils.citizen_guard import note_own_action
    note_own_action(action)
    try:
        import grpc  # type: ignore[import-untyped]
    except ImportError:
        return ActionResult(STATUS_NO_GAME, "grpcio is missing")
    channel = grpc.insecure_channel(address)
    try:
        call = channel.unary_unary(ACTION_METHOD)
        data = call(encode_request(action), timeout=ACTION_TIMEOUT_S,
                    metadata=passphrase_metadata(passphrase))
        return decode_response(data)
    except grpc.RpcError as error:
        code = error.code() if hasattr(error, "code") else None
        if code == grpc.StatusCode.UNAUTHENTICATED or code == grpc.StatusCode.PERMISSION_DENIED:
            return ActionResult(STATUS_REFUSED, str(code))
        return ActionResult(STATUS_NO_GAME, str(code))
    finally:
        channel.close()
