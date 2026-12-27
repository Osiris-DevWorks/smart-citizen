"""What Citizen's Watch reads from Star Citizen's Game.log (own branch).

Three kinds of line, each read only for what a report needs, with every
player name dropped right here on the PC:

- ``<Actor Death>``: who died, who killed them and the damage type. Kept:
  whether the one who died is this player, whether the killer was a player
  or an NPC, and whether the damage was a weapon's (not a crash, a fall,
  suffocation or the like).
- ``<Vehicle Destruction>``: a ship destroyed, who flew it and what caused
  it. Kept: whether this player flew it, player or NPC, weapon or not.
- ``<Join PU>``: the shard the player joined.

The line formats are those of Star Citizen 4.x and are UNVERIFIED on 5.0:
check them against a real 5.0 Game.log (see the Test Plan). Qt-free and
stdlib only; ``blueprint_log_scanner.GameLogTail`` feeds it new lines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional

ACTOR_DEATH_RE = re.compile(
    r"<Actor Death>.*?'(?P<victim>[^']*)'\s*\[\d+\].*?killed by '(?P<killer>[^']*)'\s*\[\d+\]"
    r".*?with damage type '(?P<damage>[^']*)'")
VEHICLE_DESTRUCTION_RE = re.compile(
    r"<Vehicle Destruction>.*?Vehicle '(?P<vehicle>[^']*)'\s*\[(?P<id>\d+)\].*?"
    r"driven by '(?P<driver>[^']*)'.*?advanced from destroy level (?P<old>\d+) to (?P<new>\d+)"
    r".*?caused by '(?P<cause>[^']*)'.*?with '(?P<damage>[^']*)'")
JOIN_PU_RE = re.compile(r"<Join PU>.*?shard\[(?P<shard>[A-Za-z0-9_.\-]{1,64})\]")

# Damage that is no attack: a death or ship loss with one of these is never
# reported (lower case, matched as a part of the type).
ACCIDENT_DAMAGE = ("collision", "crash", "fall", "selfdestruct", "self_destruct", "suicide",
                   "suffocation", "starvation", "dehydration", "bleed", "hazard",
                   "vehicledestruction",
                   "backspace", "decompression", "temperature", "radiation")
# How Game.log names an NPC killer: by its entity's template, never a handle.
NPC_MARKERS = ("pu_", "npc_", "_npc", "aimodule", "kopion", "marok", "vanduul")
# A killer the game does not name.
NO_NAME = ("", "unknown", "none")
# A player handle: letters, digits, - and _, 3 to 30 of them. NPC names are
# templates with an entity number on the end.
_HANDLE_RE = re.compile(r"^[A-Za-z0-9_\-]{3,30}$")
_ENTITY_NUMBER_RE = re.compile(r"_\d{8,}$")

ATTACKER_PLAYER = "player"
ATTACKER_NPC = "npc"


@dataclass(frozen=True)
class LogDeath:
    mine: bool              # this player died
    attacker: str           # ATTACKER_*
    weapon: bool            # weapon damage, not an accident


@dataclass(frozen=True)
class LogShipLoss:
    mine: bool              # this player flew it
    attacker: str
    weapon: bool
    vehicle_id: str         # to count one ship once
    level: int


@dataclass(frozen=True)
class LogJoin:
    shard: str


def is_weapon_damage(damage: str) -> bool:
    text = (damage or "").strip().lower().replace(" ", "")
    return bool(text) and not any(word in text for word in ACCIDENT_DAMAGE)


def attacker_kind(killer: str) -> str:
    """Player or NPC, from the killer's name alone (never kept)."""
    name = (killer or "").strip()
    lowered = name.lower()
    if lowered in NO_NAME or any(marker in lowered for marker in NPC_MARKERS):
        return ATTACKER_NPC
    if _ENTITY_NUMBER_RE.search(name) or not _HANDLE_RE.match(name):
        return ATTACKER_NPC
    return ATTACKER_PLAYER


def _same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and a.strip().casefold() == b.strip().casefold()


def parse_line(line: str, me: str):
    """One Game.log line as a ``Log*`` event, or None. *me* is this player's
    handle, from the telemetry; it is only compared, never kept."""
    if "<Actor Death>" in line:
        found = ACTOR_DEATH_RE.search(line)
        if not found:
            return None
        victim, killer = found["victim"], found["killer"]
        suicide = _same(victim, killer)
        return LogDeath(mine=_same(victim, me),
                        attacker=attacker_kind(killer),
                        weapon=is_weapon_damage(found["damage"]) and not suicide)
    if "<Vehicle Destruction>" in line:
        found = VEHICLE_DESTRUCTION_RE.search(line)
        if not found:
            return None
        driver, cause = found["driver"], found["cause"]
        return LogShipLoss(mine=_same(driver, me), attacker=attacker_kind(cause),
                           weapon=is_weapon_damage(found["damage"]) and not _same(driver, cause),
                           vehicle_id=found["id"], level=int(found["new"]))
    if "<Join PU>" in line:
        found = JOIN_PU_RE.search(line)
        return LogJoin(found["shard"]) if found else None
    return None


def parse_lines(lines: Iterable[str], me: str) -> list:
    out = []
    for line in lines:
        event = parse_line(line, me)
        if event is not None:
            out.append(event)
    return out


def last_shard(events: Iterable) -> Optional[str]:
    shard = None
    for event in events:
        if isinstance(event, LogJoin):
            shard = event.shard
    return shard


class LogLines:
    """New lines of one Game.log, from where it ended when first read: a
    death from before Smart Citizen watched is never reported. That first
    read only looks for the last ``<Join PU>``, so the shard is known at
    once. A replaced or shrunk file (the game rotates it at launch) is read
    from its top. Lines are cut at ``\\n``; a half-written one waits."""

    READ_CHUNK = 1 << 20
    LINE_MAX = 8192

    def __init__(self, path):
        from pathlib import Path
        self.path = Path(path)
        self._offset: Optional[int] = None
        self._file_id = None
        self._partial = b""
        self.shard: Optional[str] = None

    def poll(self) -> list[str]:
        try:
            st = self.path.stat()
        except OSError:
            self._offset, self._partial = 0, b""
            return []
        first = self._offset is None
        if not first and ((self._file_id is not None and st.st_ino != self._file_id)
                          or st.st_size < self._offset):
            self._offset, self._partial = 0, b""
        self._file_id = st.st_ino
        start = 0 if first else self._offset
        if st.st_size == start:
            self._offset = start
            return []
        lines: list[str] = []
        try:
            with open(self.path, "rb") as fh:
                fh.seek(start)
                at = start
                while at < st.st_size:
                    chunk = fh.read(min(self.READ_CHUNK, st.st_size - at))
                    if not chunk:
                        break
                    at += len(chunk)
                    complete, sep, rest = (self._partial + chunk).rpartition(b"\n")
                    self._partial = rest[-self.LINE_MAX:]
                    if sep:
                        lines.extend(complete.decode("utf-8", errors="replace").splitlines())
                self._offset = at
        except OSError:
            return []
        if first:
            self.shard = last_shard(e for e in (parse_line(line, "") for line in lines
                                                if "<Join PU>" in line) if e)
            self._partial = b""
            return []
        return lines
