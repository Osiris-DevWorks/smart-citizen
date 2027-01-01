"""Safe Citizen (5.0.0): voice alerts from the game's telemetry, and the
interdiction escape steps. Qt-free and settings-free.

Star Citizen's telemetry licence lets a display change by itself on what the
game sends, but never a gameplay action: "A display may update automatically
in response to telemetry. That update must never trigger a gameplay action."
So nothing here presses anything. ``AlertWatch`` only says which lines to
speak; ``EscapeSteps`` only says which step the player is on. A step the
player does in the game (or taps on a tablet, which sends that one action,
``game_actions``) moves the steps on when the telemetry shows it done.

``AlertWatch.take(snapshot, now)`` compares each telemetry snapshot with the
last one and returns the ``Callout``s to speak. Each alert has its own on/off,
repeat and, for a "low" one, the level it speaks at (``AlertSettings``). A
condition that holds (fuel low, a missile lock) is spoken when it starts and,
with a repeat, again that long after the line ends; a level fires once on the
way down and is ready again once the value is back above it.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

from src.utils.sc_telemetry import (
    LIGHT_MAJOR, LIGHT_MINOR, PlayerState, ShipState, TelemetrySnapshot,
)

# -- the alerts ----------------------------------------------------------------

INTERDICTION = "interdiction"
MISSILE = "missile"
SHIELDS = "shields"
HULL = "hull"
FAULTS = "faults"
QUANTUM_INTERRUPTED = "quantum_interrupted"
COUNTERMEASURES = "countermeasures"
FUEL = "fuel"
BOOST = "boost"
OXYGEN = "oxygen"
HEALTH = "health"

# Each alert in the Safe Citizen tab's order: (id, on by default, repeat by
# default in seconds, 0 for once).
ALERTS = (
    (INTERDICTION, True, 5),
    (MISSILE, True, 3),
    (SHIELDS, True, 0),
    (HULL, True, 0),
    (FAULTS, True, 0),
    (QUANTUM_INTERRUPTED, True, 0),
    (COUNTERMEASURES, True, 0),
    (FUEL, True, 30),
    (BOOST, False, 0),
    (OXYGEN, True, 10),
    (HEALTH, True, 10),
)
ALERT_IDS = tuple(alert for alert, _on, _repeat in ALERTS)
ALERT_ON_DEFAULT = {alert: on for alert, on, _repeat in ALERTS}
ALERT_REPEAT_DEFAULT = {alert: repeat for alert, _on, repeat in ALERTS}

# The seats each alert speaks in (the player's crew role): the pilot flies
# and escapes, a gunner fights, the crew keeps the ship running. Oxygen and
# health are the player's own, so every seat hears them. A player whose role
# the game does not send (on foot, or an older feed) hears every alert.
PILOT, GUNNER, CREW = "pilot", "gunner", "crew"
ALERT_ROLES = {
    INTERDICTION: {PILOT},
    MISSILE: {PILOT},
    SHIELDS: {PILOT, GUNNER, CREW},
    HULL: {PILOT, GUNNER, CREW},
    FAULTS: {PILOT, CREW},
    QUANTUM_INTERRUPTED: {PILOT},
    COUNTERMEASURES: {PILOT},
    FUEL: {PILOT},
    BOOST: {PILOT},
    OXYGEN: {PILOT, GUNNER, CREW},
    HEALTH: {PILOT, GUNNER, CREW},
}


def heard_in(alert: str, role: Optional[str]) -> bool:
    """Whether *alert* speaks for a player in *role* (None: any seat)."""
    return role is None or role in ALERT_ROLES.get(alert, (role,))


# The repeat choices, seconds of quiet after a line ends; 0 is once.
REPEAT_CHOICES = (0, 1, 2, 3, 5, 10, 15, 30)

# The "low" alerts' levels: the percent drop-down on their rows. Countermeasures
# count against what the ship carried when the player sat in (the telemetry
# gives no maximum); the rest are the game's own 0 to 1 gauges.
LEVEL_CHOICES = (10, 15, 20, 25, 30, 40, 50)
LEVEL_DEFAULT = {COUNTERMEASURES: 25, FUEL: 20, OXYGEN: 25, HEALTH: 30}

# The stages a shield and a hull alert can call, each with its own tick.
SHIELD_STAGES = ("75", "50", "25", "down")
HULL_STAGES = ("75", "50", "25")
STAGE_LEVELS = {"75": 0.75, "50": 0.50, "25": 0.25, "down": 0.01}
# Ticked until the player changes them: 75% is off, as a light hit reaches it.
SHIELD_STAGES_DEFAULT = ("50", "25", "down")
HULL_STAGES_DEFAULT = ("50", "25")

# A level is ready to fire again once the value is this far back above it.
REARM_MARGIN = 0.05
# A shield or hull drop this long after the last one is a new attack, spoken
# again even when the alert speaks once.
NEW_HIT_AFTER_S = 10.0
# A drop smaller than this is the gauge settling, not a hit.
HIT_MIN_DROP = 0.005
# Quantum travel that stopped with more than this many seconds left ended
# early.
QUANTUM_EARLY_S = 3.0

# The warning lights a fault speaks for, and the word in their lines.
FAULT_LIGHTS = {"PWR": "power", "WPN": "weapons", "THR": "thrusters", "SHLD": "shields",
                "COOL": "cooling", "QDRV": "quantum", "RADR": "radar"}
# The power switches behind each light. A light whose system the pilot has
# switched off is lit for that, not for a fault, so it says nothing.
LIGHT_POWER = {"PWR": ("powerplants",), "WPN": ("weapons",), "THR": ("engines",),
               "SHLD": ("shield_generators", "shield_emitters"), "COOL": ("coolers",),
               "RADR": ("sensors",)}
# The lights a master mode switches off: NAV takes the weapons, SCM the
# quantum drive. While the ship spools from one mode to the other, both.
MODE_OFF_LIGHTS = {"nav": ("WPN",), "scm": ("QDRV",)}
# For this long after a switch (a master mode change, a power switch, the ship
# switched on or off) the faults and shields say nothing: the ship is settling.
SETTLE_S = 5.0


def ship_powered_off(ship: ShipState) -> bool:
    """Whether the whole ship is switched off (the feed sends its power, and
    nothing has any)."""
    power = dict(ship.power)
    return bool(power) and not any(power.values())


def switched_off_lights(ship: ShipState) -> set:
    """The warning lights lit because the pilot switched their system off:
    by its power switch, by the master mode, or all of them in a ship that
    is switched off."""
    if ship_powered_off(ship):
        return set(FAULT_LIGHTS)
    power = dict(ship.power)
    off = {light for light, systems in LIGHT_POWER.items()
           if any(power.get(system) is False for system in systems)}
    if ship.master_spooled is False:
        off.update(light for lights in MODE_OFF_LIGHTS.values() for light in lights)
    else:
        off.update(MODE_OFF_LIGHTS.get(ship.master_mode, ()))
    return off


def shields_switched_off(ship: ShipState) -> bool:
    """Whether the ship's shields are off by the pilot's hand."""
    power = dict(ship.power)
    return ship_powered_off(ship) or any(power.get(system) is False
                                         for system in LIGHT_POWER["SHLD"])


# -- the voices ---------------------------------------------------------------

VOICE_NONE = "none"
VOICES = ("uk_female", "uk_male", "us_female", "us_male")
VOICE_CHOICES = VOICES + (VOICE_NONE,)
VOICE_DEFAULT = "uk_female"
SOUND_DIR = "assets/sounds/safe_citizen"
BEEP_FILE = "interdiction_beep.wav"
# The Volume slider: percent of the recording, in steps, 0 is silent.
VOLUME_DEFAULT = 100
VOLUME_STEP = 5


def clamp_volume(percent) -> int:
    """*percent* as the Volume slider keeps it: 0 to 100, in ``VOLUME_STEP``s."""
    try:
        percent = int(percent)
    except (TypeError, ValueError):
        return VOLUME_DEFAULT
    return max(0, min(100, round(percent / VOLUME_STEP) * VOLUME_STEP))


# The shield faces the game sends, in its order (Front, Back, Left, Right),
# named as a pilot says them. Two faces are fore and aft; one is a bubble,
# spoken as "Shields".
SHIELD_FACES = ("fore", "aft", "port", "starboard")


def shield_face_names(count: int) -> tuple:
    """The face names for a ship with *count* shield faces: () for a bubble
    or none, whose alerts use the overall level."""
    return SHIELD_FACES[:count] if count in (2, 4) else ()


# Every line a voice has, its file "voice_<voice>_<line>.wav".
LINES = (
    "interdiction", "quantum_pulled", "missile",
    "shields_hit", "shields_75", "shields_50", "shields_25", "shields_down",
    *(f"shield_{face}_{part}" for face in SHIELD_FACES
      for part in ("hit", "75", "50", "25", "down")),
    "ship_damaged", "ship_75", "ship_50", "ship_25",
    *(f"fault_{name}" for name in FAULT_LIGHTS.values()),
    *(f"critical_{name}" for name in FAULT_LIGHTS.values()),
    "noise_low", "noise_empty", "decoys_low", "decoys_empty",
    "hydrogen_low", "quantum_fuel_low", "boost_critical",
    "oxygen_low", "air_unbreathable", "health_low", "downed",
    # Citizen Guard's (src/gui/citizen_guard.py), in the same voices.
    "guard_unknown_program", "guard_power_off", "guard_settings_changed",
)


def line_file(voice: str, line: str) -> Optional[str]:
    """The file name of *line* in *voice*, or None (no voice, or no such
    line)."""
    if voice not in VOICES or line not in LINES:
        return None
    return f"voice_{voice}_{line}.wav"


@dataclass(frozen=True)
class Callout:
    """One line to speak: the alert it is for and the line."""
    alert: str
    line: str


@dataclass(frozen=True)
class AlertSettings:
    """What the Safe Citizen tab sets for the alerts."""
    on: dict = field(default_factory=lambda: dict(ALERT_ON_DEFAULT))
    repeat: dict = field(default_factory=lambda: dict(ALERT_REPEAT_DEFAULT))
    levels: dict = field(default_factory=lambda: dict(LEVEL_DEFAULT))
    shield_stages: frozenset = frozenset(SHIELD_STAGES_DEFAULT)
    hull_stages: frozenset = frozenset(HULL_STAGES_DEFAULT)

    def is_on(self, alert: str) -> bool:
        return bool(self.on.get(alert, ALERT_ON_DEFAULT.get(alert, False)))

    def repeat_s(self, alert: str) -> int:
        return int(self.repeat.get(alert, ALERT_REPEAT_DEFAULT.get(alert, 0)))

    def level(self, alert: str) -> float:
        return int(self.levels.get(alert, LEVEL_DEFAULT.get(alert, 25))) / 100


# -- a condition that holds, spoken when it starts and repeated --------------

@dataclass
class _Held:
    """A condition that is spoken when it starts and, with a repeat, again
    that long after its line has ended."""
    line: str = ""
    due: Optional[float] = None       # when to speak it again, None: not again

    def start(self, line: str) -> None:
        self.line, self.due = line, None

    def stop(self) -> None:
        self.line, self.due = "", None


@dataclass
class _Level:
    """A value that fires once on its way under *level* and is ready again
    once it is back above it."""
    fired: bool = False

    def crossed(self, value: Optional[float], level: float) -> bool:
        if value is None:
            return False
        if self.fired:
            if value > level + REARM_MARGIN:
                self.fired = False
            return False
        if value <= level:
            self.fired = True
            return True
        return False


class AlertWatch:
    """The alerts' memory between snapshots. ``take`` returns what to speak
    now; ``spoken(alert, ends_at)`` says when a repeated line has finished,
    so its next time is counted from then."""

    def __init__(self, settings: Optional[AlertSettings] = None):
        self.settings = settings or AlertSettings()
        self._ship: Optional[ShipState] = None
        self._player: Optional[PlayerState] = None
        self._class_name = ""
        self._held: dict[str, _Held] = {}
        self._levels: dict[str, _Level] = {}
        self._last_hit: dict[str, float] = {}
        self._carried: dict[str, int] = {}       # noise / decoys at seat-in, or more
        self._quantum_eta: Optional[float] = None
        self._settle_until = 0.0                 # shields quiet until then
        self._downs: Optional[int] = None
        self._role: Optional[str] = None         # the player's crew role now

    def set_settings(self, settings: AlertSettings) -> None:
        self.settings = settings
        for alert, held in self._held.items():
            if not settings.is_on(alert):
                held.stop()

    def reset(self) -> None:
        """Forget everything: telemetry stopped, or Safe Citizen was turned off."""
        self.__init__(self.settings)

    def spoken(self, alert: str, ended_at: float) -> None:
        """A line of *alert* finished at *ended_at*: a repeated one is due
        again its repeat after that."""
        repeat = self.settings.repeat_s(alert)
        held = self._held.get(alert)
        if held is not None and held.line and repeat:
            held.due = ended_at + repeat

    # -- the snapshot --------------------------------------------------------

    def take(self, snapshot: Optional[TelemetrySnapshot], now: float) -> list[Callout]:
        """What to speak for *snapshot* (None: no telemetry)."""
        out: list[Callout] = []
        ship = snapshot.ship if snapshot is not None else None
        player = snapshot.player if snapshot is not None else None
        downs = snapshot.event_count("downed") if snapshot is not None else 0
        downed = self._downs is not None and downs > self._downs
        self._role = player.crew_role if player is not None else None
        self._downs = downs if snapshot is not None else None
        if ship is None or ship.class_name != self._class_name:
            self._new_ship(ship)
        if ship is not None:
            self._ship_alerts(ship, now, out)
        else:
            for alert in (MISSILE, FAULTS, FUEL, BOOST):
                self._hold(alert, "", now, out)
        self._player_alerts(player, now, downed, out)
        self._ship, self._player = ship, player
        return out

    def _new_ship(self, ship: Optional[ShipState]) -> None:
        """The player sat in another ship, or got out: its levels start again."""
        self._class_name = ship.class_name if ship is not None else ""
        for key in [key for key in self._levels if not key.startswith("player.")]:
            del self._levels[key]
        self._last_hit.clear()
        self._carried = {}
        self._quantum_eta = None
        self._settle_until = 0.0
        self._ship = None

    def _heard(self, alert: str) -> bool:
        return self.settings.is_on(alert) and heard_in(alert, self._role)

    def _say(self, alert: str, line: str, out: list) -> None:
        if self._heard(alert):
            out.append(Callout(alert, line))

    def _hold(self, alert: str, line: str, now: float, out: list) -> None:
        """*alert*'s condition is *line* now ("" when it does not hold)."""
        held = self._held.setdefault(alert, _Held())
        if not self._heard(alert) or not line:
            held.stop()
            return
        if line != held.line:
            held.start(line)
            out.append(Callout(alert, line))
        elif held.due is not None and now >= held.due:
            held.due = None
            out.append(Callout(alert, line))

    def _level(self, key: str, value: Optional[float], level: float) -> bool:
        return self._levels.setdefault(key, _Level()).crossed(value, level)

    def _hit(self, alert: str, before: Optional[float], after: Optional[float],
             now: float) -> bool:
        """Whether *after* is a new drop from *before*: the first in
        ``NEW_HIT_AFTER_S``, or any drop when the alert repeats and its
        repeat has passed."""
        if before is None or after is None or before - after < HIT_MIN_DROP:
            return False
        last = self._last_hit.get(alert)
        self._last_hit[alert] = now
        repeat = self.settings.repeat_s(alert)
        if last is None or now - last >= NEW_HIT_AFTER_S:
            self._last_hit[alert + ".said"] = now
            return True
        said = self._last_hit.get(alert + ".said", 0.0)
        if repeat and now - said >= repeat:
            self._last_hit[alert + ".said"] = now
            return True
        return False

    def _settling(self, before: Optional[ShipState], ship: ShipState, now: float) -> bool:
        """Whether the ship is settling after a switch: the master mode
        changed or still spools, or a power switch (the whole ship's
        included) changed. The faults and shields say nothing until
        ``SETTLE_S`` after the last one."""
        switched = ship.master_spooled is False or ship_powered_off(ship)
        if before is not None:
            switched |= (before.master_mode != ship.master_mode
                         or before.master_spooled != ship.master_spooled
                         or before.power != ship.power)
        if switched:
            self._settle_until = now + SETTLE_S
        return now < self._settle_until

    def _shield_alerts(self, before: Optional[ShipState], ship: ShipState, now: float,
                       settling: bool, out: list) -> None:
        # The stages keep count while quiet, so shields that come back on
        # and charge past them say nothing on the way.
        quiet = settling or shields_switched_off(ship)
        names = shield_face_names(len(ship.shield_faces))
        if names:
            levels = dict(zip(names, ship.shield_faces))
            was = (dict(zip(names, before.shield_faces))
                   if before is not None and len(before.shield_faces) == len(names) else {})
        else:
            levels, was = {"": ship.shields}, {"": before.shields} if before is not None else {}
        # The hit names the face that lost the most.
        drops = {face: was[face] - value for face, value in levels.items()
                 if value is not None and was.get(face) is not None}
        if drops and not quiet:
            face = max(drops, key=drops.get)
            if self._hit(SHIELDS, was[face], levels[face], now):
                self._say(SHIELDS, f"shield_{face}_hit" if face else "shields_hit", out)
        for face, value in levels.items():
            for stage in SHIELD_STAGES:
                if self._level(f"shields.{face}.{stage}", value, STAGE_LEVELS[stage]) \
                        and stage in self.settings.shield_stages and before is not None \
                        and not quiet:
                    self._say(SHIELDS, f"shield_{face}_{stage}" if face else f"shields_{stage}",
                              out)

    def _ship_alerts(self, ship: ShipState, now: float, out: list) -> None:
        before = self._ship
        settings = self.settings
        lights = dict(ship.lights)
        # A missile lock, while its light is lit.
        self._hold(MISSILE, "missile" if lights.get("MISL") in (LIGHT_MINOR, LIGHT_MAJOR)
                   else "", now, out)
        # The system lights: the worst one lit, critical over a fault.
        settling = self._settling(before, ship, now)
        fault = ""
        off = set(FAULT_LIGHTS) if settling else switched_off_lights(ship)
        for light, word in FAULT_LIGHTS.items():
            if light in off:
                continue
            state = lights.get(light)
            if state == LIGHT_MAJOR:
                fault = f"critical_{word}"
                break
            if state == LIGHT_MINOR and not fault:
                fault = f"fault_{word}"
        self._hold(FAULTS, fault, now, out)
        # Shields and hull: the hit, then each stage ticked. A ship with
        # two or four faces names the face; a bubble speaks for the whole.
        self._shield_alerts(before, ship, now, settling, out)
        if before is not None and self._hit(HULL, before.hull, ship.hull, now):
            self._say(HULL, "ship_damaged", out)
        for stage in HULL_STAGES:
            if self._level(f"hull.{stage}", ship.hull, STAGE_LEVELS[stage]) \
                    and stage in settings.hull_stages and before is not None:
                self._say(HULL, f"ship_{stage}", out)
        # Quantum travel that stopped before it arrived.
        if ship.quantum_state == "traveling":
            if ship.quantum_eta_s is not None:
                self._quantum_eta = ship.quantum_eta_s
        else:
            was = before.quantum_state if before is not None else None
            if was == "traveling" and (self._quantum_eta or 0.0) > QUANTUM_EARLY_S:
                self._say(QUANTUM_INTERRUPTED, "quantum_pulled", out)
            self._quantum_eta = None
        # Countermeasures, against what the ship carried.
        level = settings.level(COUNTERMEASURES)
        for kind, count in (("noise", ship.noise), ("decoys", ship.decoys)):
            if count is None:
                continue
            carried = max(self._carried.get(kind, 0), count)
            self._carried[kind] = carried
            if carried <= 0:
                continue
            if self._level(f"{kind}.empty", count / carried, 0.0) and before is not None:
                self._say(COUNTERMEASURES, f"{kind}_empty", out)
            elif self._level(f"{kind}.low", count / carried, level) and before is not None:
                self._say(COUNTERMEASURES, f"{kind}_low", out)
        # Fuel, held while low.
        level = settings.level(FUEL)
        fuel = ""
        if ship.hydrogen_fuel is not None and ship.hydrogen_fuel <= level:
            fuel = "hydrogen_low"
        elif ship.quantum_fuel is not None and ship.quantum_fuel <= level:
            fuel = "quantum_fuel_low"
        self._hold(FUEL, fuel, now, out)
        self._hold(BOOST, "boost_critical" if ship.boost_critical else "", now, out)

    def _player_alerts(self, player: Optional[PlayerState], now: float, downed: bool,
                       out: list) -> None:
        vitals = dict(player.vitals) if player is not None else {}
        if downed:
            self._say(HEALTH, "downed", out)
        health = vitals.get("health")
        self._hold(HEALTH, "health_low" if health is not None
                   and health <= self.settings.level(HEALTH) else "", now, out)
        oxygen = vitals.get("oxygen")
        self._hold(OXYGEN, "oxygen_low" if oxygen is not None
                   and oxygen <= self.settings.level(OXYGEN) else "", now, out)
        # Air that cannot be breathed: spoken when it starts, not repeated
        # (a walk in space is all such air).
        was = self._player.breathable if self._player is not None else None
        if player is not None and player.breathable is False and was is True:
            self._say(OXYGEN, "air_unbreathable", out)


# -- the helmet reminder ------------------------------------------------------

# Why the helmet reminder is up: the air round the player cannot be breathed,
# or their oxygen is at the Oxygen alert's level. The game does not say
# whether the helmet is on, so it goes by these alone.
HELMET_AIR = "air"
HELMET_OXYGEN = "oxygen"


def helmet_need(player: Optional[PlayerState], settings: AlertSettings) -> Optional[str]:
    """Why the helmet reminder shows now (``HELMET_AIR`` first, then
    ``HELMET_OXYGEN``), or None: no player, the Oxygen and air alert off, or
    nothing wrong. It shows while the condition holds and closes with it."""
    if player is None or not settings.is_on(OXYGEN):
        return None
    if player.breathable is False:
        return HELMET_AIR
    return HELMET_OXYGEN if _oxygen_low(player, settings) else None


def _oxygen_low(player: PlayerState, settings: AlertSettings) -> bool:
    oxygen = dict(player.vitals).get("oxygen")
    return oxygen is not None and oxygen <= settings.level(OXYGEN)


# How long the Air not breathable reminder stays up. Out in space the air is
# never breathable, so it would stay up the whole walk; it closes after this
# and comes back only once the air was breathable again. Oxygen low still
# shows while the air is bad.
HELMET_AIR_SHOW_S = 10.0


class HelmetReminder:
    """``helmet_need`` with the Air not breathable reminder closing by itself
    after ``HELMET_AIR_SHOW_S``."""

    def __init__(self):
        self._air_since: Optional[float] = None

    def need(self, player: Optional[PlayerState], settings: AlertSettings,
             now: float) -> Optional[str]:
        need = helmet_need(player, settings)
        if need != HELMET_AIR:
            self._air_since = None
            return need
        if self._air_since is None:
            self._air_since = now
        if now - self._air_since < HELMET_AIR_SHOW_S:
            return HELMET_AIR
        return HELMET_OXYGEN if _oxygen_low(player, settings) else None


# -- the interdiction escape --------------------------------------------------

STEP_QUANTUM = "quantum"
STEP_NOISE = "noise"
STEP_POWER = "power"
STEPS = (STEP_QUANTUM, STEP_NOISE, STEP_POWER)
# The game action a tablet's button sends for a step (``game_actions``); the
# noise step has none, the player presses their own key.
STEP_ACTIONS = {STEP_QUANTUM: "v_toggle_qdrive_engagement", STEP_POWER: "v_power_set_off"}

# How long the steps wait for the player before they go away by themselves.
ESCAPE_GIVE_UP_S = 180.0
# The combat advisor's time choices, seconds, and its default.
ADVISOR_CHOICES = (15, 30, 45, 60)
ADVISOR_DEFAULT = 30
# A test runs one step this long after the last, with no game.
TEST_STEP_S = 3.0


@dataclass(frozen=True)
class EscapeView:
    """What the alert windows show: the step on now (None when the steps are
    done), each step done or not, and the advisor's seconds left (None while
    it is not up)."""
    active: bool = False
    current: Optional[str] = None
    done: tuple = ()
    advisor_left: Optional[int] = None
    test: bool = False


class EscapeSteps:
    """The escape, from the warning to the advisor's last second. Moves on
    when the telemetry shows a step done, or a tablet's button was pressed
    for it (``pressed``); never presses anything itself."""

    def __init__(self):
        self._active = False
        self._done: list[str] = []
        self._started = 0.0
        self._advisor_until: Optional[float] = None
        self._advisor_s = ADVISOR_DEFAULT
        self._noise_at_start: Optional[int] = None
        self._test = False
        self._test_next = 0.0

    @property
    def active(self) -> bool:
        return self._active

    @property
    def test(self) -> bool:
        return self._test

    @property
    def current(self) -> Optional[str]:
        for step in STEPS:
            if step not in self._done:
                return step
        return None

    def start(self, now: float, ship: Optional[ShipState] = None, advisor_s: int = 0,
              test: bool = False) -> None:
        """The warning was seen (or a test). *advisor_s* 0: no advisor."""
        if self._active and not test:
            return
        self._active, self._done, self._started = True, [], now
        self._advisor_until, self._advisor_s = None, advisor_s
        self._noise_at_start = ship.noise if ship is not None else None
        self._test, self._test_next = test, now + TEST_STEP_S
        if not test and ship is not None and ship.quantum_state not in ("traveling", None):
            self._done.append(STEP_QUANTUM)     # already out of quantum

    def stop(self) -> None:
        self.__init__()

    def pressed(self, step: str, now: float) -> bool:
        """A tablet's button for *step* was pressed (and its action sent):
        True when it was the step on now. The noise step has no button."""
        if not self._active or step != self.current or step not in STEP_ACTIONS:
            return False
        self._finish(step, now)
        return True

    def _finish(self, step: str, now: float) -> None:
        if step not in self._done:
            self._done.append(step)
        if self.current is None and self._advisor_until is None:
            if self._advisor_s:
                self._advisor_until = now + self._advisor_s
            else:
                self._active = False

    def take(self, ship: Optional[ShipState], now: float) -> None:
        """Move on for what the telemetry shows."""
        if not self._active:
            return
        if self._test:
            if self.current is not None and now >= self._test_next:
                self._finish(self.current, now)
                self._test_next = now + TEST_STEP_S
        elif ship is not None:
            step = self.current
            if step == STEP_QUANTUM and ship.quantum_state not in ("traveling", None):
                self._finish(step, now)
            elif step == STEP_NOISE and ship.noise is not None:
                if self._noise_at_start is None or ship.noise > self._noise_at_start:
                    self._noise_at_start = ship.noise
                elif ship.noise < self._noise_at_start:
                    self._finish(step, now)
            elif step == STEP_POWER and ship.power and not dict(ship.power).get(
                    "powerplants", True):
                self._finish(step, now)
        if self._advisor_until is not None and now >= self._advisor_until:
            self._active = False
        elif self.current is not None and now - self._started > ESCAPE_GIVE_UP_S:
            self._active = False

    def view(self, now: float) -> EscapeView:
        if not self._active:
            return EscapeView()
        left = None
        if self._advisor_until is not None:
            left = max(0, int(self._advisor_until - now + 0.999))
        return EscapeView(True, self.current, tuple(self._done), left, self._test)


def stages_from(values: Iterable[str], allowed: tuple) -> frozenset:
    """The ticked stages among *values*, in ``allowed``."""
    return frozenset(value for value in values if value in allowed)


def with_alert(settings: AlertSettings, alert: str, on: Optional[bool] = None,
               repeat: Optional[int] = None, level: Optional[int] = None) -> AlertSettings:
    """*settings* with one alert changed."""
    changes = {}
    if on is not None:
        changes["on"] = {**settings.on, alert: bool(on)}
    if repeat is not None:
        changes["repeat"] = {**settings.repeat, alert: int(repeat)}
    if level is not None:
        changes["levels"] = {**settings.levels, alert: int(level)}
    return replace(settings, **changes)
