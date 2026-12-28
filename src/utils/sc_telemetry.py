"""Star Citizen's game telemetry feed, read and decoded (#636). Qt-free.

The game (4.10 LIVE with ``GRPC_CLIENT_SERVER_ENABLED``, 5.0 through three
user.cfg lines, ``USER_CFG_LINES``) serves a local gRPC service,
``sc.game.telemetry.v1.GameTelemetryService``, on 127.0.0.1:2942, without TLS.
Its ``TelemetryStream`` call takes an empty request and answers with a frame
about 20 times a second: the ship the player sits in, the player, the game.

This module only ever opens that one stream, and sends the game nothing else.
The service's other call, which does one of the game's own actions, is made by
``game_controls`` alone, for a press of a control on the drawer's Controls tab
while the player has Enable game controls on, and by ``game_actions``, for Safe
Citizen's two tablet buttons, which the player presses
(``tests/test_game_controls.py`` fails on any other source that names it).
Reading the feed is a socket on the player's own PC, which the game opens
itself when the player turns it on: no memory read, hook or input.

From Star Citizen 5.0 (PTU 5.0.203.55743 on) the game answers only an app
that sends its telemetry passphrase, as gRPC metadata on every call
(``authorization: Bearer <passphrase>``; a missing or wrong one is refused
with UNAUTHENTICATED). The game makes one the first time telemetry is turned
on and saves it in the channel's profile (``game_profile.PROFILE_ATTRIBUTES``,
``GameTelemetryPassphrase``), where ``profile_passphrases`` reads it; the
player can also paste it on the Overlay tab. 4.10 asks for none and ignores
one. The passphrase goes to the game on 127.0.0.1 and nowhere else: it is
never logged.

No .proto file or generated code ships: a frame is decoded here by field
number (``decode_frame``), from the schema read out of game build 13273298 (a
copy is in the project's files, ``sco/telemetry-schema``). Every field read
here is numbered the same in PTU 5.0.205.26720. A field the game
leaves out reads as proto3 says (0, False, ""), but a section or a field the
schema marks optional reads as None, so the drawer shows a dash for it.

``TelemetryState`` keeps the last of each section a frame carried, since a
frame can leave one out, and drops the ship once no frame has carried it for
``SHIP_STALE_S`` (the player got out).
"""
from __future__ import annotations

import math
import re
import struct
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterator, Optional, overload

from src.utils.game_profile import PROFILE_ATTRIBUTES, read_profile_attribute


# Where the game serves the feed, and the one call read from it.
TELEMETRY_HOST = "127.0.0.1"
TELEMETRY_PORT = 2942
TELEMETRY_ADDRESS = f"{TELEMETRY_HOST}:{TELEMETRY_PORT}"
STREAM_METHOD = "/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream"

# The user.cfg lines that turn the feed on (Star Citizen 5.0), in order:
# (key, value). ``user_cfg.set_telemetry_lines`` adds and removes them.
USER_CFG_LINES = (
    ("grpc.client.server.enabled", "1"),
    ("grpc.client.server.port", str(TELEMETRY_PORT)),
    ("server.game.telemetry.enabled", "1"),
)

# The setting in a channel's profile that holds the telemetry passphrase.
TELEMETRY_ATTRIBUTE = "GameTelemetryPassphrase"
# The gRPC metadata the passphrase goes in.
PASSPHRASE_HEADER = "authorization"
# Where a passphrase came from, when it is not a channel's profile.
PASTED_SOURCE = "pasted"
# The longest passphrase the game makes or takes.
PASSPHRASE_MAX_LENGTH = 128

# A ship no frame has carried for this long has been left.
SHIP_STALE_S = 2.0

# Enum values by name, as the schema numbers them. 0 is "unspecified" in each,
# read as None.
MASTER_MODES = {1: "nav", 2: "scm", 3: "stealth"}
DEPLOYMENT = {1: "retracted", 2: "deploying", 3: "deployed", 4: "retracting"}
QUANTUM_STATES = {1: "off", 2: "idle", 3: "aligning", 4: "traveling", 5: "cooldown"}
GAME_STATES = {1: "front_end", 2: "loading", 3: "in_game"}
LOCOMOTION = {1: "on_foot", 2: "eva", 3: "seated"}
CREW_ROLES = {1: "pilot", 2: "gunner", 3: "crew"}
# What the player is doing (ActorOperatorMode); 1 is "inactive", read as None.
OPERATOR_MODES = {2: "flight", 3: "combat", 4: "turret", 5: "missile", 6: "scanning",
                  7: "mining", 8: "quantum", 9: "refuel", 11: "salvage"}
COUNTERMEASURES = {1: "decoy", 2: "noise"}
# The game's events (GameEvent.type) by name, as the schema numbers them.
GAME_EVENTS = {1: "spawn", 2: "dead", 3: "enter_seat", 4: "leave_seat", 5: "respawn",
               6: "downed"}

# The warning lights (VehicleAnnunciator), in the game's order, by their field
# number, with the game's own short names.
ANNUNCIATORS = ("PWR", "WPN", "THR", "SHLD", "COOL", "QDRV", "RADR", "PROX", "HIT", "MISL")
# A light's state, the two flashing states read as their steady ones.
LIGHT_OFF, LIGHT_NOMINAL, LIGHT_MINOR, LIGHT_MAJOR = "off", "nominal", "minor", "major"
_LIGHT_STATES = {1: LIGHT_NOMINAL, 2: LIGHT_OFF, 3: LIGHT_MINOR, 4: LIGHT_MINOR,
                 5: LIGHT_MAJOR, 6: LIGHT_MAJOR}

# A height or a distance to the ground the game has none for: the largest float.
NO_HEIGHT = 1e30
# Away from a planet the ground is a station's, the pad under the ship. A farther one is that of
# the planet a ship has just jumped away from, which the game goes on sending for some seconds.
STATION_GROUND_M = 10_000
# What a pilot can switch that the feed has a reading for, by where it is: the
# flight settings that are an Availability, the one that is not, and the weapons'
# settings. An Availability has two flags. The first is the pilot's switch, and the
# second whether that is in effect now: G-Safe's goes off in a boost, and ESP's in a
# quantum jump. CIG's notes call the first "can be toggled", which is not what it does.
ASSISTS = {"esp": 2, "gravity": 3, "gsafe": 4, "cruise": 5, "limiter": 7, "proximity": 8}
# The other way round: the game reports coupled flight, and a pilot switches it off.
COUPLED = 1
# The flight computer they are all part of.
FLIGHT_COMPUTER = 11
NIGHT_VISION = 19
WEAPON_SWITCHES = {"precision": 3, "staggered": 4, "lag": 5, "single": 6, "fade": 7,
                   "gimbals": 8}

# The ship's power switches (VehiclePowerState), by field number.
POWER_SYSTEMS = ("powerplants", "engines", "weapons", "coolers", "life_support",
                 "gravity_generators", "sensors", "shield_generators", "shield_emitters")

# The player's vitals shown as bars (ActorVitals' gauges), by field number.
VITAL_BARS = ("health", "oxygen", "hunger", "thirst")


class TelemetryDecodeError(ValueError):
    """A frame that is not a well-formed protobuf message."""


# -- the protobuf wire format ----------------------------------------------

def _varint(data: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(data):
            raise TelemetryDecodeError("varint runs past the end")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise TelemetryDecodeError("varint too long")


def wire_fields(data: bytes) -> Iterator[tuple[int, int, object]]:
    """Each field of a message as (number, wire type, value): an int for a
    varint, the raw 4 or 8 bytes for a fixed field, bytes for a
    length-delimited one."""
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, wire_type = key >> 3, key & 7
        if number == 0:
            raise TelemetryDecodeError("field number 0")
        value: object
        if wire_type == 0:
            value, pos = _varint(data, pos)
        elif wire_type == 1:
            value, pos = data[pos:pos + 8], pos + 8
        elif wire_type == 5:
            value, pos = data[pos:pos + 4], pos + 4
        elif wire_type == 2:
            size, pos = _varint(data, pos)
            value, pos = data[pos:pos + size], pos + size
        else:
            raise TelemetryDecodeError(f"wire type {wire_type}")
        if pos > len(data):
            raise TelemetryDecodeError("field runs past the end")
        yield number, wire_type, value


class Message:
    """One decoded message: its fields by number, read by the type the schema
    gives them. A scalar sent more than once reads as its last value, as
    protobuf says."""

    def __init__(self, data: bytes = b""):
        self._fields: dict[int, list] = defaultdict(list)
        for number, wire_type, value in wire_fields(bytes(data)):
            self._fields[number].append((wire_type, value))

    def has(self, number: int) -> bool:
        return number in self._fields

    def is_empty(self) -> bool:
        return not self._fields

    def _last(self, number: int):
        values = self._fields.get(number)
        return values[-1] if values else None

    @overload
    def int_at(self, number: int) -> int: ...
    @overload
    def int_at(self, number: int, default: int) -> int: ...
    @overload
    def int_at(self, number: int, default: None) -> Optional[int]: ...

    def int_at(self, number: int, default: Optional[int] = 0) -> Optional[int]:
        """An int32, int64, uint or enum. A negative int64 comes as a 64-bit
        two's complement varint."""
        last = self._last(number)
        if last is None or last[0] != 0:
            return default
        value = last[1]
        return value - (1 << 64) if value >= 1 << 63 else value

    @overload
    def bool_at(self, number: int) -> bool: ...
    @overload
    def bool_at(self, number: int, default: bool) -> bool: ...
    @overload
    def bool_at(self, number: int, default: None) -> Optional[bool]: ...

    def bool_at(self, number: int, default: Optional[bool] = False) -> Optional[bool]:
        value = self.int_at(number, None)
        return default if value is None else bool(value)

    @overload
    def float_at(self, number: int) -> float: ...
    @overload
    def float_at(self, number: int, default: float) -> float: ...
    @overload
    def float_at(self, number: int, default: None) -> Optional[float]: ...

    def float_at(self, number: int, default: Optional[float] = 0.0) -> Optional[float]:
        """A float (fixed32) or double (fixed64). One that is no number, or an
        endless one, is none."""
        last = self._last(number)
        if last is None:
            return default
        wire_type, raw = last
        if wire_type == 5 and len(raw) == 4:
            value = struct.unpack("<f", raw)[0]
        elif wire_type == 1 and len(raw) == 8:
            value = struct.unpack("<d", raw)[0]
        else:
            return default
        return value if math.isfinite(value) else default

    @overload
    def str_at(self, number: int) -> str: ...
    @overload
    def str_at(self, number: int, default: str) -> str: ...
    @overload
    def str_at(self, number: int, default: None) -> Optional[str]: ...

    def str_at(self, number: int, default: Optional[str] = "") -> Optional[str]:
        last = self._last(number)
        if last is None or last[0] != 2:
            return default
        return bytes(last[1]).decode("utf-8", errors="replace")

    def msg(self, number: int) -> Optional["Message"]:
        last = self._last(number)
        if last is None or last[0] != 2:
            return None
        return Message(last[1])

    def msgs(self, number: int) -> list["Message"]:
        return [Message(value) for wire_type, value in self._fields.get(number, ())
                if wire_type == 2]

    def floats(self, number: int) -> list[float]:
        """A repeated float, packed or not."""
        values: list[float] = []
        for wire_type, raw in self._fields.get(number, ()):
            if wire_type == 2:
                count = len(raw) // 4
                values.extend(struct.unpack(f"<{count}f", raw[:count * 4]))
            elif wire_type == 5:
                values.append(struct.unpack("<f", raw)[0])
        return [value if math.isfinite(value) else 0.0 for value in values]


# -- what the drawer shows ------------------------------------------------

@dataclass(frozen=True)
class ShipState:
    """The ship the player is in (VehicleState). None where the frame gave
    nothing, a level a fraction from 0 to 1."""
    name: str = ""
    manufacturer: str = ""
    class_name: str = ""
    master_mode: Optional[str] = None           # MASTER_MODES
    # False while the ship still spools into that mode, None for a ship with
    # no master modes.
    master_spooled: Optional[bool] = None
    speed: Optional[float] = None               # metres a second
    g_force: Optional[float] = None
    shields: Optional[float] = None
    shield_faces: tuple = ()
    hull: Optional[float] = None
    hydrogen_fuel: Optional[float] = None
    quantum_fuel: Optional[float] = None
    boost: Optional[float] = None
    boost_critical: Optional[bool] = None      # the reserves too low to boost
    lights: tuple = ()                          # (ANNUNCIATORS name, LIGHT_*)
    landed: Optional[bool] = None
    gear: Optional[str] = None                  # DEPLOYMENT
    lights_on: Optional[bool] = None
    doors_locked: Optional[bool] = None
    decoys: Optional[int] = None
    noise: Optional[int] = None
    power: tuple = ()                           # (POWER_SYSTEMS name, on)
    quantum_state: Optional[str] = None         # QUANTUM_STATES
    quantum_destination: str = ""
    quantum_eta_s: Optional[float] = None
    quantum_spool: Optional[float] = None       # 0 to 1
    quantum_calibration: Optional[float] = None  # 0 to 1
    quantum_distance_m: Optional[float] = None
    # Over a planet or a moon only: in space the game sends none.
    altitude_m: Optional[float] = None
    ground_m: Optional[float] = None            # straight down, by radar
    vertical_speed: Optional[float] = None      # metres a second, up is more
    heading: Optional[float] = None             # degrees, 0 is north
    vtol: Optional[str] = None                  # DEPLOYMENT, None on a ship without
    wings: Optional[str] = None                 # the ship's other shape, the same
    doors_open: Optional[bool] = None
    # (name in ASSISTS or WEAPON_SWITCHES, "decoupled" or "night", on), each one
    # the ship has.
    switches: tuple = ()
    # (name, set, in effect), the two flags of each flight setting as the game sends them,
    # for the log. "decoupled" has those of coupled flight.
    flags: tuple = field(default=(), compare=False)
    guns: tuple = ()                            # Gun, those of the group in use
    gun_group: str = ""


@dataclass(frozen=True)
class Gun:
    """A gun of the ship (WeaponState)."""
    name: str                                   # as the game names it, see gun_name
    powered: bool
    ready: bool


def gun_name(name: str) -> str:
    """A gun's name as a player reads it. The game sends its own name for it
    with a number of that very gun (``KLWE_LaserRepeater_S3_902296844062``),
    which gives ``Laser Repeater S3``. A name with a space in it is one
    already."""
    if " " in name:
        return name
    parts = [part for part in name.split("_") if part]
    if len(parts) > 1 and len(parts[-1]) > 6 and parts[-1].isdigit():
        parts.pop()
    if len(parts) > 1 and parts[0].isupper():
        parts.pop(0)                            # the maker
    words = " ".join(parts)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", words) or name


@dataclass(frozen=True)
class ContractInfo:
    """The contract the player tracks (ContractDetails)."""
    title: str = ""
    giver: str = ""
    objective: str = ""
    done: Optional[int] = None
    total: Optional[int] = None
    ends_at_ms: Optional[int] = None            # Unix time, milliseconds


@dataclass(frozen=True)
class PlayerState:
    """The player (ActorFrame)."""
    name: str = ""
    wallet: Optional[int] = None                # aUEC
    location: tuple = ()                        # display names, widest first
    jurisdiction: str = ""
    armistice: Optional[bool] = None
    seat: str = ""
    locomotion: Optional[str] = None            # LOCOMOTION
    crew_role: Optional[str] = None             # CREW_ROLES
    crime_stat: Optional[int] = None
    operator_mode: Optional[str] = None         # OPERATOR_MODES
    # The tracked contract: its revision (None: none tracked) and details,
    # which the game may send only when the revision changes
    # (``TelemetryState`` keeps the last ones).
    contract_revision: Optional[int] = None
    contract: Optional[ContractInfo] = None
    vitals: tuple = ()                          # (VITAL_BARS name, level)
    body_temperature: Optional[float] = None
    heart_rate: Optional[float] = None
    gravity: Optional[float] = None             # G as sent (1.0 is Earth's), not m/s²
    breathable: Optional[bool] = None
    outside_temperature: Optional[float] = None
    radiation: Optional[float] = None


@dataclass(frozen=True)
class GameInfo:
    """How the game runs (GameFrame and its debug info)."""
    state: Optional[str] = None                 # GAME_STATES
    game_mode: str = ""
    menu_open: Optional[bool] = None
    # The rest only while Game Telemetry Debug Info is on in the game.
    fps: Optional[float] = None
    frame_ms: Optional[float] = None
    gpu_ms: Optional[float] = None
    vram_used_mb: Optional[int] = None
    vram_budget_mb: Optional[int] = None
    ping_ms: Optional[float] = None
    packet_loss: Optional[float] = None
    server_fps: Optional[float] = None
    server_hitches: Optional[int] = None
    shard: str = ""


@dataclass(frozen=True)
class TelemetryFrame:
    """One decoded frame: each section it carried, None for one it left out."""
    sequence: Optional[int] = None
    game_time_ms: Optional[int] = None          # the game's clock, Unix ms
    ship: Optional[ShipState] = None
    player: Optional[PlayerState] = None
    game: Optional[GameInfo] = None
    events: tuple = ()                          # GAME_EVENTS names, in order
    ship_carried: bool = False                  # a vehicle section, even an empty one
    recognised: bool = True                     # False: fields, but none the schema names


def _fraction(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return min(max(float(value), 0.0), 1.0)


def _gauge(gauge: Optional[Message]) -> Optional[float]:
    """A Gauge's current over its max, or None without a max."""
    if gauge is None:
        return None
    top = gauge.float_at(2)
    return _fraction(gauge.float_at(1) / top) if top else None


def _float_in(message: Optional[Message], number: int) -> Optional[float]:
    """A float field of a message that may not have been sent."""
    return message.float_at(number) if message is not None else None


def _location_name(location: Optional[Message]) -> str:
    if location is None:
        return ""
    return location.str_at(2) or location.str_at(1)


def decode_ship(state: Message, weapons: Optional[Message] = None) -> ShipState:
    flight = state.msg(8)
    instruments = flight.msg(3) if flight else None
    flight_state = flight.msg(1) if flight else None
    boost = instruments.msg(5) if instruments else None
    g_meter = instruments.msg(4) if instruments else None
    shields = state.msg(10)
    lights = state.msg(7)
    doors = state.msg(6)
    power = state.msg(9)
    master = state.msg(12)
    quantum = state.msg(13)
    height, ground = _height(instruments, 6), _height(instruments, 7)
    if height is None and ground is not None and ground > STATION_GROUND_M:
        ground = None
    decoys = noise = None
    if weapons is not None:
        for counter in weapons.msgs(5):
            kind = COUNTERMEASURES.get(counter.int_at(1))
            if kind == "decoy":
                decoys = (decoys or 0) + counter.int_at(2)
            elif kind == "noise":
                noise = (noise or 0) + counter.int_at(2)
    return ShipState(
        name=state.str_at(1),
        class_name=state.str_at(2),
        manufacturer=state.str_at(3),
        master_mode=MASTER_MODES.get(master.int_at(1)) if master else None,
        master_spooled=master.bool_at(2) if master else None,
        speed=instruments.float_at(1) if instruments else None,
        g_force=g_meter.float_at(1) if g_meter else None,
        shields=_fraction(shields.float_at(1)) if shields else None,
        shield_faces=tuple(_fraction(face) for face in shields.floats(2)) if shields else (),
        hull=_fraction(state.float_at(11, None)),
        hydrogen_fuel=_fraction(instruments.float_at(2)) if instruments else None,
        quantum_fuel=_fraction(instruments.float_at(3, None)) if instruments else None,
        boost=_fraction(boost.float_at(3)) if boost else None,
        boost_critical=boost.bool_at(4) if boost else None,
        lights=tuple((name, _LIGHT_STATES.get(lights.int_at(number), LIGHT_OFF))
                     for number, name in enumerate(ANNUNCIATORS, 1)) if lights else (),
        landed=flight_state.bool_at(1) if flight_state else None,
        gear=_deployment(flight_state, 2),
        lights_on=state.bool_at(5),
        doors_locked=(doors.int_at(2) == 2 if doors and doors.int_at(2) else None),
        decoys=decoys,
        noise=noise,
        power=_power(power) if power else (),
        quantum_state=QUANTUM_STATES.get(quantum.int_at(1)) if quantum else None,
        quantum_destination=_location_name(quantum.msg(4)) if quantum else "",
        quantum_eta_s=quantum.float_at(5, None) if quantum else None,
        quantum_spool=_fraction(quantum.float_at(2, None)) if quantum else None,
        quantum_calibration=_fraction(quantum.float_at(3, None)) if quantum else None,
        quantum_distance_m=quantum.float_at(6, None) if quantum else None,
        altitude_m=height,
        ground_m=ground,
        # Both mean something only over a planet: in space they stand still.
        vertical_speed=instruments.float_at(8) if height is not None else None,
        heading=instruments.float_at(10) % 360 if height is not None else None,
        vtol=_deployment(flight_state, 3),
        wings=_deployment(flight_state, 4),
        doors_open=(doors.int_at(1) == 1 if doors and doors.int_at(1) else None),
        switches=_switches(flight.msg(2) if flight else None, weapons),
        flags=_flags(flight.msg(2)) if flight and flight.msg(2) else (),
        guns=tuple(Gun(gun.str_at(1), gun.bool_at(2), gun.bool_at(3))
                   for gun in weapons.msgs(4)) if weapons is not None else (),
        gun_group=weapons.str_at(3) if weapons is not None else "",
    )


def _power(power: Message) -> tuple:
    """What of the ship has power. In a ship that is switched off the game leaves the
    weapons' on (cig-oss/starcitizen-sdk#16), and nothing is on without the rest."""
    on = {name: power.bool_at(number) for number, name in enumerate(POWER_SYSTEMS, 1)}
    on["weapons"] &= any(is_on for name, is_on in on.items() if name != "weapons")
    return tuple(on.items())


def _height(instruments: Optional[Message], number: int) -> Optional[float]:
    height = instruments.float_at(number, None) if instruments else None
    return height if height is not None and abs(height) < NO_HEIGHT else None


def _deployment(flight_state: Optional[Message], number: int) -> Optional[str]:
    if flight_state is None or not flight_state.has(number):
        return None
    return DEPLOYMENT.get(flight_state.int_at(number, None) or 0)


def _assists(settings: Message) -> list:
    """How the pilot has set the flight assists, none in a vehicle without a flight
    computer."""
    are_set = {number: assist.bool_at(1)
               for number in (*ASSISTS.values(), COUPLED, FLIGHT_COMPUTER)
               if (assist := settings.msg(number)) is not None}
    if not any(are_set.values()):
        return []
    return [*((name, are_set[number]) for name, number in ASSISTS.items() if number in are_set),
            ("decoupled", not are_set.get(COUPLED))]


def _flags(settings: Message) -> tuple:
    return tuple((name, sent.bool_at(1), sent.bool_at(2))
                 for name, number in {**ASSISTS, "decoupled": COUPLED}.items()
                 if (sent := settings.msg(number)) is not None)


def _switches(settings: Optional[Message], weapons: Optional[Message]) -> tuple:
    """How each switch of the ship stands."""
    found = []
    if settings is not None:
        found += _assists(settings)
        found.append(("night", settings.bool_at(NIGHT_VISION)))
    fire = weapons.msg(1) if weapons is not None else None
    if fire is not None and weapons.msgs(4):    # a ship without guns has none to set
        found += [(name, fire.bool_at(number)) for name, number in WEAPON_SWITCHES.items()]
    return tuple(found)


def decode_contract(details: Message) -> ContractInfo:
    objective = details.msg(4)
    return ContractInfo(
        title=details.str_at(2),
        giver=details.str_at(3),
        objective=objective.str_at(1) if objective else "",
        done=details.int_at(5, None),
        total=details.int_at(6, None),
        ends_at_ms=details.int_at(7, None),
    )


def decode_player(actor: Message) -> PlayerState:
    vitals = actor.msg(1)
    state = actor.msg(2)
    outside = actor.msg(3)
    location = state.msg(6) if state else None
    tracked = state.msg(7) if state else None
    details = tracked.msg(2) if tracked else None
    return PlayerState(
        name=state.str_at(9) if state else "",
        wallet=state.int_at(4) if state else None,
        location=tuple(name for name in (_location_name(place) for place in location.msgs(1))
                       if name) if location else (),
        jurisdiction=_location_name(location.msg(2)) if location else "",
        armistice=location.bool_at(3) if location else None,
        seat=state.str_at(3) if state else "",
        locomotion=LOCOMOTION.get(state.int_at(1)) if state else None,
        crew_role=CREW_ROLES.get(state.int_at(2)) if state else None,
        crime_stat=state.int_at(8) if state else None,
        operator_mode=OPERATOR_MODES.get(state.int_at(5)) if state else None,
        contract_revision=tracked.int_at(1) if tracked else None,
        contract=decode_contract(details) if details is not None else None,
        vitals=tuple((name, _gauge(vitals.msg(number)))
                     for number, name in enumerate(VITAL_BARS, 1)) if vitals else (),
        body_temperature=_float_in(vitals.msg(5) if vitals else None, 1),
        heart_rate=vitals.float_at(7) if vitals else None,
        gravity=vitals.float_at(8) if vitals else None,
        breathable=outside.bool_at(3) if outside else None,
        outside_temperature=outside.float_at(1) if outside else None,
        radiation=outside.float_at(2) if outside else None,
    )


def decode_game(game: Message) -> GameInfo:
    debug = game.msg(5)
    vram = debug.msg(6) if debug else None
    network = debug.msg(7) if debug else None
    server = debug.msg(8) if debug else None
    return GameInfo(
        state=GAME_STATES.get(game.int_at(1)),
        game_mode=game.str_at(3),
        menu_open=game.bool_at(2, None),
        fps=debug.float_at(1) if debug else None,
        frame_ms=debug.float_at(2, None) if debug else None,
        gpu_ms=debug.float_at(5, None) if debug else None,
        vram_used_mb=vram.int_at(1, None) if vram else None,
        vram_budget_mb=vram.int_at(2, None) if vram else None,
        ping_ms=network.float_at(1) if network else None,
        packet_loss=network.float_at(2) if network else None,
        server_fps=server.float_at(1) if server else None,
        server_hitches=server.int_at(4, None) if server else None,
        shard=(debug.str_at(11) or debug.str_at(10)) if debug else "",
    )


# A frame's top-level fields, by number, as the schema gives them: the header,
# the vehicle, its weapons, the events, the actor and the game. Each is a
# message.
FRAME_SECTIONS = (1, 3, 4, 5, 6, 9)


def decode_frame(data: bytes) -> TelemetryFrame:
    """One TelemetryStreamResponse. Raises ``TelemetryDecodeError`` for bytes
    that are not a protobuf message. A frame with fields but none of
    ``FRAME_SECTIONS`` as a message is not ``recognised``: the game's schema
    has changed from the one this decoder knows. An empty frame is."""
    frame = Message(data)
    recognised = frame.is_empty() or any(frame.msg(number) is not None
                                         for number in FRAME_SECTIONS)
    header = frame.msg(1)
    vehicle = frame.msg(3)
    state = vehicle.msg(2) if vehicle else None
    actor = frame.msg(6)
    game = frame.msg(9)
    events = frame.msg(5)
    return TelemetryFrame(
        sequence=header.int_at(1) if header else None,
        game_time_ms=header.int_at(2, None) if header else None,
        ship=decode_ship(state, frame.msg(4)) if state is not None else None,
        player=decode_player(actor) if actor is not None else None,
        game=decode_game(game) if game is not None else None,
        events=tuple(name for name in (GAME_EVENTS.get(event.int_at(1))
                                       for event in events.msgs(1)) if name)
        if events is not None else (),
        ship_carried=vehicle is not None,
        recognised=recognised,
    )


@dataclass
class TelemetryState:
    """What the drawer shows: the last of each section the frames carried.
    The ship goes once no frame has carried a vehicle for ``SHIP_STALE_S``."""
    ship: Optional[ShipState] = None
    player: Optional[PlayerState] = None
    game: Optional[GameInfo] = None
    game_time_ms: Optional[int] = None
    frames: int = 0
    # How many times each event has come since the reader started: a
    # snapshot is handed on only now and then, so a count, never a flag,
    # says one came between two of them.
    event_counts: dict = field(default_factory=dict)
    _ship_seen_at: float = field(default=0.0, repr=False)
    _contract: tuple = field(default=(None, None), repr=False)   # (revision, ContractInfo)

    def take(self, frame: TelemetryFrame, now: float) -> None:
        self.frames += 1
        for event in frame.events:
            self.event_counts[event] = self.event_counts.get(event, 0) + 1
        if frame.game_time_ms:
            self.game_time_ms = frame.game_time_ms
        if frame.ship_carried:
            self.ship = frame.ship
            self._ship_seen_at = now
        if frame.player is not None:
            self.player = self._with_contract(frame.player)
        if frame.game is not None:
            self.game = frame.game
        self.age(now)

    def _with_contract(self, player: PlayerState) -> PlayerState:
        """The player with the tracked contract's details, the last ones the
        game sent for this revision when this frame left them out."""
        revision = player.contract_revision
        if revision is None:
            self._contract = (None, None)
            return player
        if player.contract is not None:
            self._contract = (revision, player.contract)
            return player
        kept_revision, kept = self._contract
        if kept is not None and kept_revision == revision:
            return replace(player, contract=kept)
        return player

    def age(self, now: float) -> None:
        """Drop a ship not seen for ``SHIP_STALE_S``."""
        if self.ship is not None and now - self._ship_seen_at > SHIP_STALE_S:
            self.ship = None

    def snapshot(self) -> "TelemetrySnapshot":
        return TelemetrySnapshot(self.ship, self.player, self.game, self.game_time_ms,
                                 tuple(sorted(self.event_counts.items())))


@dataclass(frozen=True)
class TelemetrySnapshot:
    """A copy of the state, handed from the reader's thread to the drawer."""
    ship: Optional[ShipState] = None
    player: Optional[PlayerState] = None
    game: Optional[GameInfo] = None
    game_time_ms: Optional[int] = None          # the game's clock, Unix ms
    event_counts: tuple = ()                    # (GAME_EVENTS name, count since start)

    def event_count(self, name: str) -> int:
        return dict(self.event_counts).get(name, 0)


# -- the passphrase -----------------------------------------------------------

def read_profile_passphrase(channel_dir) -> Optional[str]:
    """The telemetry passphrase the game saved in a channel's profile, or
    None when there is none (telemetry never turned on there) or the file
    cannot be read."""
    return read_profile_attribute(channel_dir, TELEMETRY_ATTRIBUTE)


def profile_passphrases(install_root, first_channel: str = "") -> list[tuple[str, str]]:
    """``(channel, passphrase)`` for each channel installed under the Star
    Citizen folder whose profile has one, *first_channel* first. Each
    passphrase is listed once."""
    found: list[tuple[str, str]] = []
    for source, phrase in found_passphrases(install_root, first_channel)[1]:
        if all(phrase != known for _source, known in found):
            found.append((source, phrase))
    return found


def found_passphrases(install_root, first_channel: str = "", read: tuple = (None, [])) -> tuple:
    """What the Overlay tab shows before the game runs: a stamp, and the pairs
    ``profile_passphrases`` picks from. A passphrase two channels share is there
    for both, since the feed can be either's. *read* is the last answer, handed
    back as it is while no game has written its profile since."""
    from src.utils.install_scanner import channel_dirs

    if not install_root:
        return None, []
    dirs = channel_dirs(Path(install_root))
    dirs.sort(key=lambda folder: folder.name.casefold() != first_channel.casefold())
    stamp = []
    for folder in dirs:
        try:
            stamp.append((str(folder), (folder / PROFILE_ATTRIBUTES).stat().st_mtime_ns))
        except OSError:
            continue                    # its game never ran
    if stamp == read[0]:
        return read
    pairs = [(folder.name, read_profile_passphrase(folder)) for folder in dirs]
    return stamp, [(channel, phrase) for channel, phrase in pairs if phrase]


def passphrase_metadata(passphrase: Optional[str]) -> Optional[tuple]:
    """The call's metadata for *passphrase*, None without one. gRPC takes
    only printable ASCII in a header: anything else could never match."""
    if not passphrase:
        return None
    return ((PASSPHRASE_HEADER, f"Bearer {passphrase}"),)


# -- the stream ---------------------------------------------------------------

def grpc_code(error) -> str:
    """The gRPC status code's name of a failed call, or "" for an error that
    has none."""
    code = getattr(error, "code", None)
    if not callable(code):
        return ""
    try:
        value = code()
    except Exception:
        return ""
    return str(getattr(value, "name", value) or "")


class TelemetryStream:
    """One open ``TelemetryStream`` call: iterate it for each frame's bytes,
    ``cancel()`` it from any thread to end the iteration. ``channel`` is the
    connection it runs over and ``metadata`` what every call on it has to
    send, for ``game_controls``."""

    def __init__(self, call, channel, metadata=None):
        self._call = call
        self.channel = channel
        self.metadata = metadata

    def __iter__(self):
        return iter(self._call)

    def cancel(self) -> None:
        try:
            self._call.cancel()
        finally:
            self.channel.close()


def open_grpc_stream(address: str = TELEMETRY_ADDRESS,
                     passphrase: Optional[str] = None) -> TelemetryStream:
    """Open the one call Smart Citizen reads, with grpcio, no serializers
    (each frame comes back as its bytes, for ``decode_frame``), sending
    *passphrase* when there is one. Raises ImportError when grpcio is
    missing. The call fails on its first frame when the game is not serving
    the feed, or refuses the passphrase (UNAUTHENTICATED)."""
    import grpc  # type: ignore[import-untyped]  # lazy: the tabs say so when it is missing
    channel = grpc.insecure_channel(address)
    metadata = passphrase_metadata(passphrase)
    call = channel.unary_stream(STREAM_METHOD)(b"", metadata=metadata)
    return TelemetryStream(call, channel, metadata)


# -- building frames (the tests' and a sample's seam) -----------------------

def _key(number: int, wire_type: int) -> bytes:
    return encode_varint(number << 3 | wire_type)


def encode_varint(value: int) -> bytes:
    if value < 0:
        value += 1 << 64
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def enc_int(number: int, value: int) -> bytes:
    return _key(number, 0) + encode_varint(int(value))


def enc_float(number: int, value: float) -> bytes:
    return _key(number, 5) + struct.pack("<f", value)


def enc_double(number: int, value: float) -> bytes:
    return _key(number, 1) + struct.pack("<d", value)


def enc_bytes(number: int, value: bytes) -> bytes:
    return _key(number, 2) + encode_varint(len(value)) + value


def enc_str(number: int, value: str) -> bytes:
    return enc_bytes(number, value.encode("utf-8"))


def enc_floats(number: int, values) -> bytes:
    return enc_bytes(number, b"".join(struct.pack("<f", value) for value in values))
