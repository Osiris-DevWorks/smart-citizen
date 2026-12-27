"""Citizen's Watch's danger score (crowdsourced conflict map, own branch).
Qt-free and standard library only: the server (``citizens_watch/``) and the
app both use it, the server for its Auto and Default values, the app for a
player's Custom ones.

A place's score: each report adds its event's weight when it arrives, and
the score falls by ``fade`` a minute, never below 0, so it drops by itself
once fighting stops. Its level: Quiet with no report in ``quiet_after_min``
minutes, else Low under ``medium_at``, Medium from it, High from ``high_at``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

# What a report says happened to the player who sent it.
EVENT_DEATH = "death"
EVENT_SHIP_DESTROYED = "ship_destroyed"
EVENT_DOWNED = "downed"
EVENT_HULL_HIT = "hull_hit"
EVENT_SHOT_ON_FOOT = "shot_on_foot"
EVENT_WEIGHTS = {EVENT_DEATH: 2.0, EVENT_SHIP_DESTROYED: 1.5, EVENT_DOWNED: 1.0,
                 EVENT_HULL_HIT: 0.5, EVENT_SHOT_ON_FOOT: 0.5}
EVENTS = tuple(EVENT_WEIGHTS)
# Heavier first: in one report window the heaviest event wins.
EVENT_RANK = {event: rank for rank, event in enumerate(
    sorted(EVENTS, key=lambda event: -EVENT_WEIGHTS[event]))}

# Who the attacker was, as Game.log tells it. An NPC's attack counts half.
ATTACKER_PLAYER = "player"
ATTACKER_NPC = "npc"
ATTACKERS = (ATTACKER_PLAYER, ATTACKER_NPC)
NPC_SHARE = 0.5

LEVEL_QUIET = "quiet"
LEVEL_LOW = "low"
LEVEL_MEDIUM = "medium"
LEVEL_HIGH = "high"
LEVELS = (LEVEL_QUIET, LEVEL_LOW, LEVEL_MEDIUM, LEVEL_HIGH)
# The map's colours, the same in every theme (green, yellow, orange, red).
LEVEL_COLORS = {LEVEL_QUIET: "#5CFF8A", LEVEL_LOW: "#FFE15C", LEVEL_MEDIUM: "#FF9A3C",
                LEVEL_HIGH: "#FF5C5C"}

# How long the server keeps a report, and so the oldest a score looks at.
KEEP_MIN = 24 * 60


@dataclass(frozen=True)
class Severity:
    """The values a score and its level are worked out with."""
    fade: float = 0.1               # score lost a minute
    medium_at: float = 2.0
    high_at: float = 4.0
    quiet_after_min: float = 30.0

    def clamped(self) -> "Severity":
        """Within sane bounds, whatever a settings file or a server says."""
        fade = min(2.0, max(0.01, float(self.fade)))
        medium = min(50.0, max(0.1, float(self.medium_at)))
        high = min(100.0, max(medium, float(self.high_at)))
        quiet = min(KEEP_MIN, max(1.0, float(self.quiet_after_min)))
        return Severity(fade, medium, high, quiet)


DEFAULT_SEVERITY = Severity()


def weight(event: str, attacker: str) -> float:
    """What one report adds to its place's score."""
    base = EVENT_WEIGHTS.get(event, 0.0)
    return base * (NPC_SHARE if attacker == ATTACKER_NPC else 1.0)


def score(reports: Iterable[tuple[float, float]], severity: Severity = DEFAULT_SEVERITY) -> float:
    """The score now, from each report's ``(minutes ago, weight)``."""
    fade = severity.fade
    total, last = 0.0, None
    for ago, add in sorted(reports, key=lambda report: -report[0]):    # oldest first
        if last is not None:
            total = max(0.0, total - fade * (last - ago))
        total += add
        last = ago
    if last is None:
        return 0.0
    return max(0.0, total - fade * max(0.0, last))


def level(reports: list[tuple[float, float]], severity: Severity = DEFAULT_SEVERITY) -> str:
    """The level now (``LEVEL_*``), from the same ``(minutes ago, weight)``."""
    if not any(ago <= severity.quiet_after_min for ago, _add in reports):
        return LEVEL_QUIET
    value = score(reports, severity)
    if value >= severity.high_at:
        return LEVEL_HIGH
    if value >= severity.medium_at:
        return LEVEL_MEDIUM
    return LEVEL_LOW


def level_at_least(have: str, wanted: str) -> bool:
    """Whether level *have* is *wanted* or worse."""
    return LEVELS.index(have) >= LEVELS.index(wanted) if have in LEVELS and wanted in LEVELS \
        else False
