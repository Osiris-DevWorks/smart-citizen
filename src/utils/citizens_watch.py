"""Citizen's Watch, the app's side (crowdsourced danger map, own branch).

Qt-free. Three parts:

- ``ReportWatch`` turns telemetry snapshots and Game.log events into
  reports of this player being attacked (never of their own kills): a death
  or ship loss by weapon, being downed, a hull hit with the HIT light on and
  PROX off, a health drop on foot outside armistice. A report holds the
  place (display names), jurisdiction, what happened, player or NPC, the
  ship's class name, the time to 5 minutes and the shard. Nothing names a
  player: the handle is only compared with Game.log's names, on this PC.
- ``Client`` gets an install token (a proof-of-work puzzle, a day) and sends
  reports, reads the shard's map; plain urllib, answers capped in size.
- ``DangerMap`` reads the map, works out each place's level by the
  player's severity choice, rolls levels up to the places above (a planet
  shows its moons' fighting), and ``AlertWatch`` says when to warn.

CIG's SDK licence (s5) forbids pooling telemetry across players today, so
this lives on its own branch and is never merged until CIG allows it.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from src.utils import danger_score as ds
from src.utils import game_log_events as gl

DEFAULT_SERVER = "https://watch.osiris-devworks.invalid"     # set once Amr has a domain
MAX_ANSWER_BYTES = 512 * 1024
TIMEOUT_S = 10
POLL_S = 10
TIME_STEP_S = 300                    # a report's time, rounded
HEALTH_DROP = 0.02                   # a smaller drop is no shot
HULL_DROP = 0.005
LIGHT_ON = ("minor", "major")        # sc_telemetry.LIGHT_MINOR / LIGHT_MAJOR
# Where the server is: SERVER_ENV wins, for a test server.
SERVER_ENV = "SMART_CITIZEN_WATCH_SERVER"

SEVERITY_AUTO = "auto"
SEVERITY_DEFAULT = "default"
SEVERITY_CUSTOM = "custom"
SEVERITY_MODES = (SEVERITY_AUTO, SEVERITY_DEFAULT, SEVERITY_CUSTOM)

# The quantum alert: off, or the least level that warns.
ALERT_OFF = "off"
ALERT_CHOICES = (ds.LEVEL_HIGH, ds.LEVEL_MEDIUM, ds.LEVEL_LOW, ALERT_OFF)

_NAME_RE = re.compile(r"[^\w \-'.()&/:]", re.UNICODE)
_SHIP_RE = re.compile(r"[^A-Za-z0-9_]")


def server_url(environ=None) -> str:
    import os
    environ = os.environ if environ is None else environ
    url = environ.get(SERVER_ENV, "").strip()
    return url if url.startswith(("https://", "http://127.0.0.1", "http://localhost")) \
        else DEFAULT_SERVER


def clean_name(text: str) -> str:
    return _NAME_RE.sub("", str(text or "")).strip()[:64]


def clean_place(location: Iterable[str]) -> tuple[str, ...]:
    names = [clean_name(name) for name in location]
    return tuple(name for name in names if name)[:6]


@dataclass(frozen=True)
class Report:
    place: tuple
    jurisdiction: str
    event: str
    attacker: str
    ship: str
    time: int
    shard: str

    def body(self, install: str) -> dict:
        return {"install": install, "place": list(self.place), "jurisdiction": self.jurisdiction,
                "event": self.event, "attacker": self.attacker, "ship": self.ship,
                "time": self.time, "shard": self.shard}


def _light(ship, name: str) -> Optional[str]:
    return dict(ship.lights).get(name) if ship is not None else None


def _health(player) -> Optional[float]:
    return dict(player.vitals).get("health") if player is not None else None


class ReportWatch:
    """What to report, from each snapshot and the Game.log lines since the last."""

    def __init__(self):
        self._hull: Optional[float] = None
        self._health: Optional[float] = None
        self._downed = None
        self._lost_ships: set[str] = set()
        self._sent: dict[tuple, float] = {}       # (place, window) -> heaviest weight
        self.shard = ""
        self._place: tuple = ()
        self._jurisdiction = ""
        self._ship = ""

    def take(self, snapshot, log_events=(), now: Optional[float] = None) -> list[Report]:
        now = time.time() if now is None else now
        player = snapshot.player if snapshot is not None else None
        ship = snapshot.ship if snapshot is not None else None
        game = snapshot.game if snapshot is not None else None
        joined = gl.last_shard(log_events)
        if joined:
            self.shard = joined
        elif game is not None and game.shard and not self.shard:
            self.shard = clean_name(game.shard)
        if player is not None and player.location:
            self._place = clean_place(player.location)
            self._jurisdiction = clean_name(player.jurisdiction)
        if ship is not None:
            self._ship = _SHIP_RE.sub("", ship.class_name)[:80]
        found: list[tuple[str, str]] = []           # (event, attacker)

        for event in log_events:
            if isinstance(event, gl.LogDeath) and event.mine and event.weapon:
                found.append((ds.EVENT_DEATH, event.attacker))
            elif (isinstance(event, gl.LogShipLoss) and event.mine and event.weapon
                  and event.level >= 1 and event.vehicle_id not in self._lost_ships):
                self._lost_ships.add(event.vehicle_id)
                found.append((ds.EVENT_SHIP_DESTROYED, event.attacker))

        if snapshot is not None:
            downed = snapshot.event_count("downed")
            if self._downed is not None and downed > self._downed and player is not None \
                    and player.armistice is False:
                found.append((ds.EVENT_DOWNED, ds.ATTACKER_NPC))
            newly_downed = self._downed is not None and downed > self._downed
            self._downed = downed

            hull = ship.hull if ship is not None else None
            if hull is not None and self._hull is not None and hull < self._hull - HULL_DROP \
                    and _light(ship, "HIT") in LIGHT_ON and _light(ship, "PROX") not in LIGHT_ON:
                found.append((ds.EVENT_HULL_HIT, ds.ATTACKER_NPC))
            self._hull = hull

            health = _health(player)
            on_foot = ship is None and player is not None and player.locomotion != "seated"
            if on_foot and health is not None and self._health is not None \
                    and health < self._health - HEALTH_DROP and not newly_downed \
                    and player.armistice is False:
                found.append((ds.EVENT_SHOT_ON_FOOT, ds.ATTACKER_NPC))
            self._health = health

        return self._reports(found, now)

    def _reports(self, found, now) -> list[Report]:
        if not found or not self.shard or not self._place:
            return []        # no shard, no report: the map is per shard
        # One a place a 10-minute window, the heaviest: as the server keeps it.
        found.sort(key=lambda item: -ds.weight(*item))
        event, attacker = found[0]
        key = (self._place, int(now // 600))
        weight = ds.weight(event, attacker)
        if self._sent.get(key, 0.0) >= weight:
            return []
        self._sent = {k: v for k, v in self._sent.items() if k[1] >= key[1] - 1}
        self._sent[key] = weight
        return [Report(self._place, self._jurisdiction, event, attacker, self._ship,
                       int(round(now / TIME_STEP_S) * TIME_STEP_S), self.shard)]


# -- the server -------------------------------------------------------------

class ServerError(Exception):
    pass


def leading_zero_bits(data: bytes) -> int:
    bits = 0
    for byte in data:
        if byte == 0:
            bits += 8
            continue
        return bits + (8 - byte.bit_length())
    return bits


def _unb64(text: str) -> bytes:
    import base64
    text = str(text)
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def solve_puzzle(puzzle: dict, should_stop: Callable[[], bool] = lambda: False) -> Optional[int]:
    seed = _unb64(puzzle["seed"])
    bits, n, r, p = (int(puzzle[k]) for k in ("bits", "n", "r", "p"))
    if not (0 < bits <= 24 and n <= 2 ** 14 and r <= 16 and p <= 4):
        raise ServerError("puzzle out of range")
    nonce = 0
    while not should_stop():
        digest = hashlib.scrypt(nonce.to_bytes(8, "big"), salt=seed, n=n, r=r, p=p, dklen=32)
        if leading_zero_bits(digest) >= bits:
            return nonce
        nonce += 1
    return None


def default_opener(user_agent: str):
    def open_url(url: str, data: Optional[bytes] = None) -> bytes:
        request = urllib.request.Request(url, data=data, headers={
            "User-Agent": user_agent, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:
                raw = answer.read(MAX_ANSWER_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise ServerError(f"HTTP {error.code}") from None
        except (urllib.error.URLError, OSError) as error:
            raise ServerError(str(getattr(error, "reason", error))) from None
        if len(raw) > MAX_ANSWER_BYTES:
            raise ServerError("answer too large")
        return raw
    return open_url


class Client:
    def __init__(self, server: str, opener, clock=time.time):
        self.server = server.rstrip("/")
        self.opener, self.clock = opener, clock
        self._token = ""
        self._token_until = 0.0
        self.sent = 0

    def _json(self, path: str, body: Optional[dict] = None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        try:
            return json.loads(self.opener(self.server + path, data))
        except ValueError:
            raise ServerError("not JSON") from None

    def token(self, should_stop=lambda: False) -> str:
        if self._token and self.clock() < self._token_until:
            return self._token
        puzzle = self._json("/v1/puzzle")
        nonce = solve_puzzle(puzzle, should_stop)
        if nonce is None:
            raise ServerError("stopped")
        answer = self._json("/v1/token", {"puzzle": puzzle["puzzle"], "nonce": nonce})
        self._token = str(answer.get("token", ""))
        self._token_until = self.clock() + max(60, int(answer.get("expires_in", 0)) - 600)
        return self._token

    def send(self, report: Report, should_stop=lambda: False) -> bool:
        answer = self._json("/v1/report", report.body(self.token(should_stop)))
        stored = bool(answer.get("stored")) if isinstance(answer, dict) else False
        self.sent += 1
        return stored

    def map_for(self, shard: str) -> "DangerMap":
        return DangerMap.read(self._json("/v1/map/" + urllib.request.quote(shard, safe="")),
                              self.clock())


# -- the map ----------------------------------------------------------------

@dataclass(frozen=True)
class Hit:
    """One report as the map gives it."""
    ago: float              # minutes, when the map was built
    weight: float
    event: str
    attacker: str
    ship: str


@dataclass
class PlaceNode:
    name: str
    path: tuple
    reports: list = field(default_factory=list)       # Hits at or under it
    own: list = field(default_factory=list)           # this place's alone
    children: dict = field(default_factory=dict)
    unconfirmed: bool = False


@dataclass
class DangerMap:
    shard: str = ""
    built: float = 0.0
    fetched: float = 0.0
    paused: bool = False
    auto: ds.Severity = ds.DEFAULT_SEVERITY
    roots: dict = field(default_factory=dict)

    @staticmethod
    def read(raw, fetched: float) -> "DangerMap":
        """The server's answer, every value checked and every name plain text."""
        if not isinstance(raw, dict):
            raise ServerError("bad map")
        out = DangerMap(shard=clean_name(raw.get("shard", "")), fetched=fetched,
                        paused=bool(raw.get("paused", False)))
        try:
            out.built = float(raw.get("built", fetched))
            severity = raw.get("severity") or {}
            out.auto = ds.Severity(**{k: float(v) for k, v in severity.items()
                                      if k in ds.Severity.__dataclass_fields__}).clamped()
        except (TypeError, ValueError, AttributeError):
            out.auto = ds.DEFAULT_SEVERITY
        places = raw.get("places") or []
        if not isinstance(places, list):
            raise ServerError("bad map")
        for item in places[:1000]:
            if not isinstance(item, dict):
                continue
            names, entries = item.get("place"), item.get("r")
            if not isinstance(names, list) or not isinstance(entries, list):
                continue
            path = clean_place(n for n in names if isinstance(n, str))
            reports = []
            for entry in entries[:500]:
                try:
                    ago, weight = float(entry[0]), float(entry[1])
                except (TypeError, ValueError, IndexError):
                    continue
                event = entry[2] if len(entry) > 2 and entry[2] in ds.EVENTS else ""
                attacker = entry[3] if len(entry) > 3 and entry[3] in ds.ATTACKERS \
                    else ds.ATTACKER_NPC
                ship = _SHIP_RE.sub("", entry[4])[:80] if len(entry) > 4 \
                    and isinstance(entry[4], str) else ""
                if 0 <= ago <= ds.KEEP_MIN and 0 < weight <= 2:
                    reports.append(Hit(ago, weight, event, attacker, ship))
            if path and reports:
                out._add(path, reports, bool(item.get("unconfirmed", False)))
        return out

    def _add(self, path, reports, unconfirmed):
        level, node = self.roots, None
        for depth, name in enumerate(path):
            node = level.setdefault(name, PlaceNode(name, path[:depth + 1]))
            node.reports.extend(reports)
            level = node.children
        node.own.extend(reports)
        node.unconfirmed = node.unconfirmed or unconfirmed

    def minutes_since_built(self, now: float) -> float:
        return max(0.0, (now - self.fetched) / 60) + max(0.0, (self.fetched - self.built) / 60)

    def hits(self, node: Optional["PlaceNode"], now: float, view: "View" = None,
             own: bool = False) -> list[Hit]:
        """A place's reports as they stand now, in the player's view."""
        if node is None:
            return []
        view = view or View()
        extra = self.minutes_since_built(now)
        out = []
        for hit in (node.own if own else node.reports):
            ago = hit.ago + extra
            if ago > view.range_min or (view.players_only and hit.attacker != ds.ATTACKER_PLAYER):
                continue
            out.append(Hit(ago, hit.weight, hit.event, hit.attacker, hit.ship))
        return out

    def aged(self, reports, now: float) -> list:
        extra = self.minutes_since_built(now)
        return [(hit.ago + extra, hit.weight) for hit in reports]

    def find(self, path) -> Optional[PlaceNode]:
        level, node = self.roots, None
        for name in path:
            node = next((n for key, n in level.items() if key.casefold() == name.casefold()),
                        None)
            if node is None:
                return None
            level = node.children
        return node

    def find_named(self, name: str) -> Optional[PlaceNode]:
        """The place called *name* anywhere (a quantum destination)."""
        wanted = clean_name(name).casefold()
        stack = list(self.roots.values())
        while stack:
            node = stack.pop()
            if node.name.casefold() == wanted:
                return node
            stack.extend(node.children.values())
        return None

    def all_places(self) -> list[PlaceNode]:
        out, stack = [], list(self.roots.values())
        while stack:
            node = stack.pop()
            if node.own:
                out.append(node)
            stack.extend(node.children.values())
        return out


@dataclass(frozen=True)
class View:
    """What the player looks at: reports of the last *range_min* minutes,
    players' attacks only or all. The level always uses every report, so a
    filter never makes a place read calmer than it is."""
    range_min: float = 60
    players_only: bool = False


RANGE_CHOICES = (30, 60, 180, 1440)


def severity_for(mode: str, danger_map: Optional[DangerMap], custom: ds.Severity) -> ds.Severity:
    if mode == SEVERITY_CUSTOM:
        return custom.clamped()
    if mode == SEVERITY_AUTO and danger_map is not None:
        return danger_map.auto
    return ds.DEFAULT_SEVERITY


def node_level(danger_map: DangerMap, node: Optional[PlaceNode], severity: ds.Severity,
               now: float, own: bool = False) -> str:
    if node is None:
        return ds.LEVEL_QUIET
    return ds.level(danger_map.aged(node.own if own else node.reports, now), severity)


def node_score(danger_map: DangerMap, node: Optional[PlaceNode], severity: ds.Severity,
               now: float, own: bool = False) -> float:
    if node is None:
        return 0.0
    return ds.score(danger_map.aged(node.own if own else node.reports, now), severity)


class AlertWatch:
    """When to warn: once per quantum trip toward a place at the chosen
    level or worse, and once when the place the player is at reaches it."""

    def __init__(self):
        self._trip: Optional[str] = None
        self._here_warned: Optional[tuple] = None

    def take(self, snapshot, danger_map: Optional[DangerMap], severity: ds.Severity,
             quantum_at: str, here_at: str, now: float) -> list[tuple[str, str, str]]:
        """``(kind, place name, level)`` for each warning due now; kind is
        ``"quantum"`` or ``"here"``."""
        out = []
        if snapshot is None or danger_map is None or danger_map.paused:
            return out
        ship, player = snapshot.ship, snapshot.player
        traveling = ship is not None and ship.quantum_state in ("aligning", "traveling") \
            and ship.quantum_destination
        if not traveling:
            self._trip = None
        elif quantum_at != ALERT_OFF and ship.quantum_destination != self._trip:
            self._trip = ship.quantum_destination
            node = danger_map.find_named(ship.quantum_destination)
            level = node_level(danger_map, node, severity, now)
            if node is not None and ds.level_at_least(level, quantum_at):
                out.append(("quantum", node.name, level))
        if player is not None and player.location and here_at != ALERT_OFF:
            node = danger_map.find(clean_place(player.location))
            level = node_level(danger_map, node, severity, now)
            if node is not None and ds.level_at_least(level, here_at):
                if self._here_warned != node.path:
                    self._here_warned = node.path
                    out.append(("here", node.name, level))
            else:
                self._here_warned = None
        return out
