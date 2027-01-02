"""Citizen Guard (5.0.0): signs that something other than the player is
using Star Citizen's telemetry service. Qt-free; the GUI side is
``src/gui/citizen_guard.py``.

Star Citizen 5.0's telemetry service (``sc_telemetry``) can also do the
game's own actions, self-destruct, eject and power off among them, for any
program that knows the passphrase, once the player has turned on Game
Telemetry Actions. The passphrase is saved in the player's profile, where any
program on the PC can read it, and Local Services Access set to External
opens the service to the whole network, unencrypted. Nothing here can stop
such a program; it can only notice and say so:

- ``read_exposure`` and ``ExposureWatch``: the risky settings (Actions on
  while nothing the player uses needs it, External, a weak passphrase), and
  a change to Actions or External that Smart Citizen did not make.
- ``KNOWN_PROGRAMS`` and ``known_program``: the programs a connection to the
  service is expected from.
- ``KeyLog`` and ``EventCheck``: a power off or a seat left in flight with
  none of the player's own keys for it pressed just before, and a death from
  full health with no damage seen (``Finding``).
- ``FlightRecorder``: the last seconds of telemetry, saved with an incident.

Every finding is a sign to look into, never proof: a bug, lag or one of the
player's own tools can look the same. Nothing here reads the game's memory,
hooks anything or sends input (the EAC rule), and nothing is sent anywhere:
the player attaches what they choose to a support ticket (CIG's SDK licence
keeps telemetry on the PC).
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from typing import Iterable, Optional

# -- the game's settings -------------------------------------------------------

ACTIONS_KEY = "server.game.telemetry.trigger.actions.enabled"
EXTERNAL_KEY = "grpc.client.server.external"
PASSPHRASE_KEY = "server.game.telemetry.passphrase"
# The same two options as the game's profile saves them. The Actions one is
# read on 5.0 (``game_controls.ACTIONS_OPTION``); the profile's name for Local
# Services Access is not known, so any attribute whose name says it is taken.
PROFILE_ACTIONS = "GameTelemetryTriggerActions"
PROFILE_EXTERNAL_RE = re.compile(r'<Attr\s+name="([^"]*(?:External|LocalServices)[^"]*)"\s+'
                                 r'value="([^"]*)"', re.IGNORECASE)
# Passphrases anyone can guess: the one in CIG's own documentation and the
# like. Shorter than ``STRONG_LENGTH`` counts as weak too.
WEAK_PASSPHRASES = frozenset({"mysecret123", "password", "passphrase", "starcitizen",
                              "123456", "12345678", "changeme", "secret"})
STRONG_LENGTH = 12

ACTIONS = "actions"
EXTERNAL = "external"
WEAK = "weak"


@dataclass(frozen=True)
class Exposure:
    """What the game's settings say. None where nothing says either way."""
    actions_cfg: Optional[bool] = None
    actions_profile: Optional[bool] = None
    external_cfg: Optional[bool] = None
    external_profile: Optional[bool] = None
    # The service is listening on every network interface right now (the
    # connection list), None while the game does not run.
    external_live: Optional[bool] = None
    passphrase_weak: bool = False

    @property
    def actions(self) -> bool:
        return bool(self.actions_cfg or self.actions_profile)

    @property
    def external(self) -> bool:
        return bool(self.external_cfg or self.external_profile or self.external_live)

    def watched(self) -> dict:
        """The values a tamper check compares, by where they come from."""
        return {"actions_cfg": self.actions_cfg, "actions_profile": self.actions_profile,
                "external_cfg": self.external_cfg, "external_profile": self.external_profile}


def _cfg_values(text: str) -> dict:
    """``key = value`` lines of a user.cfg, keys in lower case, the last
    line winning as the game reads it."""
    values = {}
    for line in text.splitlines():
        line = line.split(";", 1)[0].split("--", 1)[0].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip().lower()] = value.strip().strip('"').strip()
    return values


def _flag(value: Optional[str]) -> Optional[bool]:
    if value is None:
        return None
    return value.strip().lower() in ("1", "true", "yes", "on")


def read_exposure(channel_dir, external_live: Optional[bool] = None) -> Exposure:
    """The risky settings of one channel folder (LIVE, PTU, ...): its
    user.cfg and the game's profile there."""
    from src.utils.game_profile import PROFILE_ATTRIBUTES, read_profile_attribute
    from src.utils.install_scanner import USER_CFG_FILE
    from src.utils.sc_telemetry import read_profile_passphrase
    folder = Path(channel_dir)
    try:
        cfg = _cfg_values((folder / USER_CFG_FILE).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        cfg = {}
    external_profile = None
    try:
        profile = (folder / PROFILE_ATTRIBUTES).read_text(encoding="utf-8", errors="replace")
    except OSError:
        profile = ""
    for _name, value in PROFILE_EXTERNAL_RE.findall(profile):
        external_profile = bool(external_profile) or _flag(value)
    passphrase = cfg.get(PASSPHRASE_KEY) or read_profile_passphrase(folder)
    return Exposure(
        actions_cfg=_flag(cfg.get(ACTIONS_KEY)),
        actions_profile=_flag(read_profile_attribute(folder, PROFILE_ACTIONS)),
        external_cfg=_flag(cfg.get(EXTERNAL_KEY)),
        external_profile=external_profile,
        external_live=external_live,
        passphrase_weak=passphrase_is_weak(passphrase),
    )


def passphrase_is_weak(passphrase: Optional[str]) -> bool:
    """A passphrase someone could guess. None (the game has not made one
    yet) is not weak: the game makes a long one."""
    if not passphrase:
        return False
    return passphrase.strip().lower() in WEAK_PASSPHRASES or len(passphrase.strip()) < STRONG_LENGTH


def warnings(exposure: Exposure, actions_in_use: bool, kept_on: bool = False) -> list:
    """The exposure check's warnings, most serious first: ``EXTERNAL``,
    ``ACTIONS`` (only while nothing the player uses needs Actions, and not
    after Keep it on) and ``WEAK``."""
    found = []
    if exposure.external:
        found.append(EXTERNAL)
    if exposure.actions and not actions_in_use and not kept_on:
        found.append(ACTIONS)
    if exposure.passphrase_weak:
        found.append(WEAK)
    return found


@dataclass(frozen=True)
class Tamper:
    """A watched setting that turned on, and where."""
    setting: str                 # a key of ``Exposure.watched()``
    channel: str


class ExposureWatch:
    """Remembers the watched settings of each channel and says which turned
    on since the last look. A value Smart Citizen wrote itself (``wrote``) is
    no tamper. The first look at a channel only remembers."""

    def __init__(self, remembered: Optional[dict] = None):
        # {channel: {setting: value}}, kept by the caller between runs.
        self.remembered: dict = {channel: dict(values)
                                 for channel, values in (remembered or {}).items()}
        self._own: dict = {}

    def wrote(self, channel: str, setting: str, value: bool) -> None:
        self._own[(channel, setting)] = value

    def look(self, channel: str, exposure: Exposure) -> list:
        now = exposure.watched()
        before = self.remembered.get(channel)
        self.remembered[channel] = {key: value for key, value in now.items()}
        if before is None:
            return []
        found = []
        for setting, value in now.items():
            own = self._own.pop((channel, setting), None)
            if value and not before.get(setting) and own is not True:
                found.append(Tamper(setting, channel))
        return found


# -- the programs a connection is expected from --------------------------------

SMART_CITIZEN = "smart_citizen"


@dataclass(frozen=True)
class KnownProgram:
    id: str
    name: str
    # The file name, lower case, and a folder its path must hold ("" for any).
    file_names: tuple
    folder: str = ""
    # What it can do: whether it can send the destructive actions.
    can_destroy: bool = False


KNOWN_PROGRAMS = (
    KnownProgram(SMART_CITIZEN, "Smart Citizen", ("smartcitizen.exe",)),
    # CIG's own Stream Deck plugin, which can send self-destruct, eject and
    # emergency exit after a 1.5 s hold on its key.
    KnownProgram("stardeck", "StarDeck", ("sc-streamdeck.exe",),
                 folder="com.cloudimperiumgames.stardeck.sdplugin", can_destroy=True),
    KnownProgram("wingman_ai", "Wingman AI", ("wingmanai.exe", "wingman ai.exe",
                                              "wingmanaicore.exe", "wingman_core.exe")),
    KnownProgram("citadel", "Citadel", ("citadel.exe",)),
)


@dataclass(frozen=True)
class Program:
    """A program connected to the telemetry service."""
    pid: int
    path: str = ""               # "" when Windows would not say
    signer: str = ""             # who signed the file, "" unsigned or not known
    remote: str = ""             # another device's address, for a connection from the network

    @property
    def file_name(self) -> str:
        return Path(self.path.replace("\\", "/")).name if self.path else ""


def known_program(program: Program, own_pid: int = -1) -> Optional[KnownProgram]:
    """The known program *program* is, or None."""
    if program.remote:
        return None
    if program.pid == own_pid:
        return KNOWN_PROGRAMS[0]
    name = program.file_name.lower()
    folders = program.path.replace("\\", "/").lower()
    for known in KNOWN_PROGRAMS:
        if name in known.file_names and (not known.folder or known.folder in folders):
            return known
    return None


@dataclass(frozen=True)
class Trusted:
    """A program the player trusted: its file and its signer when it had one."""
    path: str
    signer: str = ""

    def matches(self, program: Program) -> bool:
        same_file = program.path.lower() == self.path.lower() and bool(self.path)
        return same_file and (not self.signer or self.signer == program.signer)


def is_trusted(program: Program, trusted: Iterable[Trusted]) -> bool:
    return any(entry.matches(program) for entry in trusted)


# -- what Smart Citizen sent itself --------------------------------------------

_own_lock = threading.Lock()
_own_actions: deque = deque(maxlen=64)


def note_own_action(action: str, when: Optional[float] = None) -> None:
    """Smart Citizen asked the game for *action* (``game_actions``, the
    Controls tab): a key check does not count it as a stranger's. Safe from
    any thread."""
    with _own_lock:
        _own_actions.append((action, time.monotonic() if when is None else when))


def own_action_since(actions: Iterable[str], since: float) -> bool:
    wanted = set(actions)
    with _own_lock:
        return any(action in wanted and when >= since for action, when in _own_actions)


# -- the player's own keys -----------------------------------------------------

# The destructive actions a key check looks for, by the event that shows
# them. The game's keyboard defaults are used for an action not in the
# player's actionmaps.xml.
POWER_OFF = "power_off"
LEFT_SEAT = "left_seat"
SHIP_DESTROYED = "ship_destroyed"
EVENT_ACTIONS = {
    POWER_OFF: ("v_power_set_off", "v_power_toggle"),
    LEFT_SEAT: ("v_eject", "v_emergency_exit", "v_exit"),
    SHIP_DESTROYED: ("v_self_destruct",),
}
DEFAULT_BINDINGS = {
    "v_power_toggle": "kb1_u", "v_eject": "kb1_ralt+y", "v_emergency_exit": "kb1_lshift+u",
    "v_exit": "kb1_y", "v_self_destruct": "kb1_backspace",
}
# How far back a press counts, by event: a power off and a seat left follow
# their key at once (exit seat is held, then the game plays its animation);
# self-destruct counts down first.
LOOK_BACK_S = {POWER_OFF: 2.0, LEFT_SEAT: 5.0, SHIP_DESTROYED: 120.0}


def watched_bindings(channel_dir: Optional[Path]) -> dict:
    """``{binding as the game writes it: (action, ...)}`` for every action in
    ``EVENT_ACTIONS``: the player's own from actionmaps.xml, else the game's
    default."""
    from src.utils.sc_keybinds import ACTIONMAPS, read_bindings
    bindings = read_bindings(Path(channel_dir) / ACTIONMAPS) if channel_dir else {}
    found: dict = {}
    for actions in EVENT_ACTIONS.values():
        for action in actions:
            values = bindings.get(action) or ([DEFAULT_BINDINGS[action]]
                                              if action in DEFAULT_BINDINGS else [])
            for value in values:
                found.setdefault(value.strip().lower(), set()).add(action)
    return {binding: tuple(sorted(actions)) for binding, actions in found.items()}


class KeyLog:
    """When each watched binding was last pressed (``pressed``, from the key
    watch's thread), and whether any of an event's actions was pressed
    since a time (``pressed_since``)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last: dict = {}            # action -> when
        self.bindings: dict = {}         # binding -> (action, ...)

    def set_bindings(self, bindings: dict) -> None:
        with self._lock:
            self.bindings = dict(bindings)

    def pressed(self, binding: str, when: Optional[float] = None) -> None:
        when = time.monotonic() if when is None else when
        with self._lock:
            for action in self.bindings.get(binding, ()):
                self._last[action] = when

    def pressed_since(self, actions: Iterable[str], since: float) -> bool:
        with self._lock:
            return any(self._last.get(action, -1e18) >= since for action in actions)


# -- what the telemetry shows --------------------------------------------------

# A finding's kinds, each with the check that finds it.
KEY_CHECK = "key_check"
IMPOSSIBLE_DEATH = "impossible_death"
TAMPER = "tamper"
UNKNOWN_PROGRAM = "unknown_program"
CLIP = "clip"

# Full health, shields and hull: at or above this.
FULL = 0.98
# How long before a death everything must have stood full, and in how many
# snapshots at least (a feed that stalled says nothing).
FULL_FOR_S = 8.0
FULL_SNAPSHOTS = 10
# A seat left this fast is left in flight.
FLYING_SPEED = 15.0


@dataclass(frozen=True)
class Finding:
    """One thing a check found."""
    kind: str                    # KEY_CHECK or IMPOSSIBLE_DEATH
    event: str                   # POWER_OFF, LEFT_SEAT, SHIP_DESTROYED or "died"
    at: float                    # monotonic time
    # What the key check saw: "" none, "player" (no finding then), "smart_citizen".
    pressed: str = ""
    details: tuple = ()          # (name, value) for the report


def _power_on(ship) -> Optional[bool]:
    if ship is None or len(ship.power) < 3:
        return None
    return any(on for _name, on in ship.power)


def _full(snapshot) -> bool:
    ship, player = snapshot.ship, snapshot.player
    health = dict(player.vitals).get("health") if player is not None else None
    if health is not None and health < FULL:
        return False
    if ship is not None:
        if ship.hull is not None and ship.hull < FULL:
            return False
        if ship.shields is not None and ship.shields < FULL:
            return False
    return health is not None or ship is not None


class EventCheck:
    """Watches the snapshots for the key check's events and the impossible
    death. ``take`` returns the findings of one snapshot; a key check that
    finds the player's own key returns nothing."""

    def __init__(self, keys: KeyLog, recorder: "FlightRecorder"):
        self.keys = keys
        self.recorder = recorder
        self.key_check = False
        self.impossible_death = False
        self._last = None
        self._counts: dict = {}

    def reset(self) -> None:
        self._last = None
        self._counts = {}

    def _new(self, snapshot, event: str) -> bool:
        count = snapshot.event_count(event)
        before = self._counts.get(event)
        self._counts[event] = count
        return before is not None and count > before

    def take(self, snapshot, now: float) -> list:
        if snapshot is None:
            self._last = None
            return []
        last, self._last = self._last, snapshot
        left = self._new(snapshot, "leave_seat")
        died = self._new(snapshot, "dead")
        self._new(snapshot, "downed")
        found: list = []
        if self.key_check and last is not None:
            before_on, now_on = _power_on(last.ship), _power_on(snapshot.ship)
            if before_on and now_on is False:
                found += self._keys_for(POWER_OFF, now, last.ship)
            ship = last.ship
            if (left and ship is not None and not ship.landed
                    and (ship.speed or 0) >= FLYING_SPEED):
                found += self._keys_for(LEFT_SEAT, now, ship)
        if died and self.impossible_death and self._stood_full(now):
            ship = last.ship if last is not None else None
            destroyed = ship is not None and self.key_check
            if destroyed and self.keys.pressed_since(EVENT_ACTIONS[SHIP_DESTROYED],
                                                     now - LOOK_BACK_S[SHIP_DESTROYED]):
                return found                  # the player's own self-destruct
            details = [("in_ship", ship.name if ship is not None else "")]
            if destroyed:
                details.append(("self_destruct_key", "no"))
            found.append(Finding(IMPOSSIBLE_DEATH, "died", now, details=tuple(details)))
        return found

    def _keys_for(self, event: str, now: float, ship) -> list:
        actions = EVENT_ACTIONS[event]
        since = now - LOOK_BACK_S[event]
        if self.keys.pressed_since(actions, since):
            return []
        own = own_action_since(actions, since)
        details = (("ship", ship.name if ship is not None else ""),
                   ("speed", f"{ship.speed:.0f} m/s" if ship is not None and ship.speed else ""))
        return [Finding(KEY_CHECK, event, now, "smart_citizen" if own else "", details)]

    def _stood_full(self, now: float) -> bool:
        """Everything stood full for ``FULL_FOR_S`` before *now*, with no
        downed state, in enough snapshots to say so."""
        kept = [item for item in self.recorder.items()
                if now - FULL_FOR_S <= item[0] < now - 0.001]
        if len(kept) < FULL_SNAPSHOTS:
            return False
        downed = {item[2].event_count("downed") for item in kept}
        return len(downed) == 1 and all(_full(item[2]) for item in kept)


# -- the flight recorder -------------------------------------------------------

RECORD_BEFORE_S = 30.0
RECORD_AFTER_S = 10.0


class FlightRecorder:
    """The last ``RECORD_BEFORE_S`` of snapshots, with their wall-clock
    time: ``(monotonic, unix, snapshot)``."""

    def __init__(self, keep_s: float = RECORD_BEFORE_S + RECORD_AFTER_S):
        self.keep_s = keep_s
        self._items: deque = deque()

    def take(self, snapshot, now: float, wall: Optional[float] = None) -> None:
        if snapshot is None:
            return
        self._items.append((now, time.time() if wall is None else wall, snapshot))
        while self._items and now - self._items[0][0] > self.keep_s:
            self._items.popleft()

    def items(self) -> list:
        return list(self._items)

    def between(self, start: float, end: float) -> list:
        return [item for item in self._items if start <= item[0] <= end]


def _plain(value):
    if is_dataclass(value) and not isinstance(value, type):
        return {key: _plain(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def frames_json(items: list, at: float) -> list:
    """The recorded snapshots as plain data, each with its time and its
    seconds from the incident (*at*)."""
    return [{"unix_time": round(wall, 3), "seconds": round(when - at, 2),
             "snapshot": _plain(snapshot)} for when, wall, snapshot in items]


def timeline(items: list, at: float) -> list:
    """The report's readable lines: each second's ship, hull, shields,
    power, health and the events, only where something changed."""
    lines, last = [], None
    for when, _wall, snapshot in items:
        ship, player = snapshot.ship, snapshot.player
        parts = []
        if ship is not None:
            parts.append(ship.name or "ship")
            for label, value in (("hull", ship.hull), ("shields", ship.shields)):
                if value is not None:
                    parts.append(f"{label} {value * 100:.0f}%")
            power = _power_on(ship)
            if power is not None:
                parts.append("power on" if power else "power off")
            if ship.speed is not None:
                parts.append(f"{ship.speed:.0f} m/s")
        else:
            parts.append("on foot")
        health = dict(player.vitals).get("health") if player is not None else None
        if health is not None:
            parts.append(f"health {health * 100:.0f}%")
        events = ", ".join(f"{name} {count}" for name, count in snapshot.event_counts)
        if events:
            parts.append(f"events: {events}")
        text = ", ".join(parts)
        if text != last:
            lines.append(f"{when - at:+6.1f} s  {text}")
            last = text
    return lines
