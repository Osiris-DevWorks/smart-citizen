"""What the player earns and spends in a play session (5.0.0). Qt-free.

Two things are read, both of them the game's own and neither of them the
telemetry recording's:

* the wallet in the telemetry feed (``sc_telemetry.PlayerState.wallet``). It
  going up is money earned, it going down is money spent. The game log had
  each payout for a few weeks (``Awarded 52500 aUEC``) and has none since July
  2026, so the wallet is the one place that tells;
* the missions finished, in ``Game.log`` (``MissionLogTail``).

``EarningsTracker`` puts them together: it is handed every state of the feed
and every finished mission, and ``summary()`` says how the session stands. A
payout is put to the mission it came with by the time alone (``payouts``).
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import asdict, dataclass, field
from typing import Iterable, List, Optional, Sequence

from src.utils.blueprint_log_scanner import LogTail, _parse_ts
from src.utils.blueprint_meta import clean_mission_title

# How long before and after a mission's end the wallet may go up for it. In 288
# payouts of the logs that still had them: 1.9 s before to 14 s after.
PAID_BEFORE_S = 3.0
PAID_AFTER_S = 15.0
# Away from the game for longer than this ends the session. Less is a crash, or
# a new server, and the session goes on.
BREAK_S = 30 * 60.0
# The feed gone for less than this is no login when it comes back.
FEED_GAP_S = 60.0
# The most that one step of the clock counts for: the feed comes five times a
# second, and a PC that slept has not been played on.
STEP_MAX_S = 10.0
# Before this much play an hour's earnings would be a guess from one payout.
RATE_AFTER_S = 5 * 60.0

IN_GAME = "in_game"         # sc_telemetry.GAME_STATES
LOCAL_SHARD = "local_shard"     # what the game calls the shard of its own menu

# How a session stands (EarningsSummary.state).
NONE = "none"               # none was started yet
WAITING = "waiting"         # it runs, and the player is not in the game
RUNNING = "running"
ENDED = "ended"

STATE_VERSION = 1


@dataclass(frozen=True)
class Mission:
    """A mission the player finished."""
    id: str
    title: str              # "" when the log does not name it
    at: float               # Unix time
    taken: Optional[float] = None       # when it was accepted, None if in an older log


@dataclass(frozen=True)
class Move:
    """The wallet went up, or down for an amount below 0."""
    amount: int
    at: float               # Unix time
    played: float = 0.0     # and how many seconds into the session


@dataclass(frozen=True)
class Payout:
    """One mission, or the few that ended together, and what came of it."""
    titles: tuple
    pay: Optional[int]      # None when the wallet did not go up for it
    at: float
    taken: Optional[float] = None       # the first of them accepted
    paid: tuple = ()        # the ``Move``s that were its pay
    sure: bool = True       # False when more came in then than missions ended


@dataclass(frozen=True)
class EarningsSummary:
    state: str = NONE
    wallet: Optional[int] = None
    seconds: float = 0.0
    earned: int = 0
    spent: int = 0
    per_hour: Optional[int] = None
    missions: int = 0
    payouts: tuple = ()     # the newest first
    moves: tuple = ()       # every ``Move``, as they came
    net_per_hour: Optional[int] = None      # what they kept of it

    @property
    def net(self) -> int:
        return self.earned - self.spent


def payouts(missions: Iterable[Mission], moves: Iterable[Move]) -> List[Payout]:
    """Each finished mission with what it paid, in the order they ended.

    Missions often end together (a load of hauls handed in: more than half of
    651 ended within 15 s of another). As many payouts as missions are theirs
    one by one. Fewer say only what they all paid, so they stay together as
    one. Of more, the nearest are theirs and the others are other income: no
    mission of those logs paid twice, and 95 % of them within 0.3 s. That is
    not ``sure``, though: a party's share can come after a friend's transfer."""
    groups: list = []
    for mission in sorted(missions, key=lambda one: one.at):
        if groups and mission.at - groups[-1][-1].at <= PAID_AFTER_S:
            groups[-1].append(mission)
        else:
            groups.append([mission])
    paid: list = [[] for _ in groups]
    for move in sorted((one for one in moves if one.amount > 0), key=lambda one: one.at):
        near = [(min(abs(move.at - mission.at) for mission in group), number)
                for number, group in enumerate(groups)
                if group[0].at - PAID_BEFORE_S <= move.at <= group[-1].at + PAID_AFTER_S]
        if near:
            away, number = min(near)
            paid[number].append((away, move))
    found = []
    for group, near in zip(groups, paid):
        nearest = sorted(near, key=lambda one: one[0])[:len(group)]
        own = sorted((move for _away, move in nearest), key=lambda move: move.at)
        sure = len(near) <= len(group)
        if len(own) == len(group):
            found += [_payout([mission], [move], sure) for mission, move in zip(group, own)]
        else:
            found.append(_payout(group, own, sure))
    return found


def _payout(group: Sequence[Mission], own: Sequence[Move], sure: bool) -> Payout:
    return Payout(
        tuple(mission.title for mission in group),
        sum(move.amount for move in own) if own else None, group[-1].at,
        min((mission.taken for mission in group if mission.taken is not None), default=None),
        tuple(own), sure=sure)


@dataclass
class _Session:
    started_at: float
    on: bool = True
    seconds: float = 0.0
    moves: list = field(default_factory=list)
    missions: list = field(default_factory=list)
    account: str = ""                   # whose wallet it is (``_account``)
    servers: str = ""                   # and on which servers (``_servers``)
    wallet: Optional[int] = None        # the last one counted
    seen_at: Optional[float] = None     # and when
    # The missions that count: finished from here on, None while they are not
    # tracked, and until the session ended, which the log can tell later.
    missions_from: Optional[float] = None
    ended_at: Optional[float] = None


def _account(name: Optional[str], started_at: float) -> str:
    """A code for the player, another one each session: two accounts are told
    apart by it, and the session is saved without the character's name."""
    if not name:
        return ""
    return hashlib.sha256(f"{started_at!r} {name}".encode("utf-8")).hexdigest()[:16]


def _servers(shard: str) -> str:
    """LIVE's or the PTU's, "pub" or "ptu" (``ptu_use1b_13459838_020``), where
    one character has a wallet each. "" for a shard that does not say: the game
    names it only with Game Telemetry Debug Info on."""
    return "" if shard == LOCAL_SHARD else shard.partition("_")[0]


class EarningsTracker:
    """The session, from one ``start`` to its end. Handed the time each call,
    Unix time as the game log has it, so that a payout can be put to its
    mission."""

    def __init__(self, state: Optional[dict] = None):
        self.wallet: Optional[int] = None
        self._in_game = False
        self._in_game_at: Optional[float] = None
        self._missions_tracked = True
        self._session = _load(state)

    @property
    def running(self) -> bool:
        return self._session is not None and self._session.on

    def start(self, now: float) -> None:
        """A new session: the one before is gone."""
        self._session = _Session(
            started_at=now, missions_from=now if self._missions_tracked else None)

    def stop(self, now: float) -> None:
        if self.running:
            self._session.on, self._session.ended_at = False, now

    def track_missions(self, on: bool, now: float) -> bool:
        """Whether missions count. One finished while they did not stays out,
        though the log still has it. Returns whether that changed the session."""
        self._missions_tracked = on
        if not self.running or on is (self._session.missions_from is not None):
            return False
        self._session.missions_from = now if on else None
        return True

    def another_channel(self) -> None:
        """The game is another one, with a wallet of its own: what that has more
        or less than the last one was not earned or spent."""
        if self._session is not None:
            self._session.wallet = None

    def see(self, snapshot, now: float, start_by_itself: bool = False) -> bool:
        """The feed's state (``TelemetrySnapshot``), or None while there is no
        feed. Returns whether money moved, or the session began or ended."""
        ended = self.end_after_a_break(now)
        player = getattr(snapshot, "player", None)
        game = getattr(snapshot, "game", None)
        # The game leaves a wallet it does not know at 0.
        wallet = (getattr(player, "wallet", None) or None) if player is not None else None
        self.wallet = wallet
        in_game = game is not None and game.state == IN_GAME and wallet is not None
        if not in_game:
            # A feed that is gone for a moment is no logout, the menu is one.
            if snapshot is not None and game is not None and game.state != IN_GAME:
                self._in_game_at = None
            self._in_game = False
            return ended
        logged_in = self._in_game_at is None or now - self._in_game_at > FEED_GAP_S
        counted, self._in_game = self._in_game, True
        self._in_game_at = now
        began = logged_in and start_by_itself and not self.running
        if began:
            self.start(now)
        return self._count(player.name, game.shard, wallet, now, counted) or began or ended

    def end_after_a_break(self, now: float) -> bool:
        """End it once the player has been away for too long, as of when that was."""
        session = self._session
        if not self.running or session.seen_at is None or now - session.seen_at <= BREAK_S:
            return False
        self.stop(session.seen_at + BREAK_S)
        return True

    def _count(self, name: str, shard: str, wallet: int, now: float, counted: bool) -> bool:
        session = self._session
        if not self.running:
            return False
        # Another player's wallet, or the same one's on other servers. What the
        # game does not say, now or before, is no change.
        account, servers = _account(name, session.started_at), _servers(shard)
        if (account and session.account not in ("", account)
                or servers and session.servers not in ("", servers)):
            session.wallet = None
        session.account = account or session.account
        session.servers = servers or session.servers
        change = 0 if session.wallet is None else wallet - session.wallet
        if counted and session.seen_at is not None:
            session.seconds += min(max(now - session.seen_at, 0.0), STEP_MAX_S)
        if change:
            session.moves.append(Move(change, now, session.seconds))
        session.wallet, session.seen_at = wallet, now
        return bool(change)

    def add_missions(self, missions: Iterable[Mission]) -> bool:
        """Missions finished, as the log gives them, which can be just after the
        session ended. One from before it or after it, from while they were not
        tracked, or that it has already, is left out."""
        session = self._session
        if session is None or session.missions_from is None:
            return False
        until = math.inf if session.on else session.ended_at or 0.0
        known = {mission.id for mission in session.missions}
        new = [mission for mission in missions
               if session.missions_from <= mission.at <= until and mission.id not in known]
        session.missions += new
        return bool(new)

    def summary(self) -> EarningsSummary:
        session = self._session
        if session is None:
            return EarningsSummary(wallet=self.wallet)
        earned = sum(move.amount for move in session.moves if move.amount > 0)
        spent = -sum(move.amount for move in session.moves if move.amount < 0)

        def per_hour(amount: int) -> Optional[int]:
            return (round(amount * 3600 / session.seconds)
                    if session.seconds >= RATE_AFTER_S else None)
        return EarningsSummary(
            state=ENDED if not session.on else RUNNING if self._in_game else WAITING,
            wallet=self.wallet,
            seconds=session.seconds,
            earned=earned,
            spent=spent,
            per_hour=per_hour(earned),
            missions=len(session.missions),
            payouts=tuple(reversed(payouts(session.missions, session.moves))),
            moves=tuple(session.moves),
            net_per_hour=per_hour(earned - spent),
        )

    def dump(self) -> dict:
        """The session, for ``AppSettings.set_sco_earnings_session``."""
        if self._session is None:
            return {}
        return {"version": STATE_VERSION, **asdict(self._session)}


def _load(state: Optional[dict]) -> Optional[_Session]:
    """The session ``dump`` gave, or None for anything else."""
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION:
        return None
    try:
        values = {name: value for name, value in state.items() if name != "version"}
        values["moves"] = [Move(int(one["amount"]), float(one["at"]), float(one["played"]))
                           for one in values["moves"]]
        values["missions"] = [
            Mission(str(one["id"]), str(one["title"]), float(one["at"]),
                    None if one["taken"] is None else float(one["taken"]))
            for one in values["missions"]]
        session = _Session(**values)
        session.started_at, session.seconds = float(session.started_at), float(session.seconds)
        session.wallet = None if session.wallet is None else int(session.wallet)
        for name in ("seen_at", "missions_from", "ended_at"):
            when = getattr(session, name)
            setattr(session, name, None if when is None else float(when))
        return session
    except (KeyError, TypeError, ValueError):
        return None


# -- the missions in Game.log --------------------------------------------------

_END_MARK = b"<EndMission>"
_NOTIFICATION_MARK = b"<SHUDEvent_OnNotification> Added notification"
_END_RE = re.compile(
    r"^<(?P<ts>[^>]+)>.*?<EndMission>.*?MissionId\[(?P<id>[^\]]+)\]"
    r".*?CompletionType\[(?P<how>[^\]]+)\]")
_NOTIFICATION_RE = re.compile(
    r'^<(?P<ts>[^>]+)>.*?Added notification "(?P<text>.*?)(?:: )?" \[\d+\]'
    r'.*?MissionId: \[(?P<id>[^\]]+)\]')
COMPLETED = "Complete"
# How a notification ends the words before a mission's name ("Contract Accepted: ").
_COLONS = (":", "\uff1a")


def _plain(note: str) -> str:
    """A note's text without tags, and with one space where the game has more
    ("Contract Accepted:" has two after it, "Contract Complete:" one)."""
    return clean_mission_title(" ".join(note.split()))


def _after_the_words(note: str) -> str:
    """What follows the first colon of the one note there is."""
    note = _plain(note)
    return note[min((at for at in map(note.find, _COLONS) if at >= 0), default=-1) + 1:].strip()


def mission_name(took: str, done: str) -> str:
    """A mission's name, from the game's note as it was taken and the one as it
    ended, whatever the language: what both of them end in. The words before it
    differ ("Contract Accepted: ", "Contract Complete: "), and Star Citizen 5.0
    shows some notes with the name alone."""
    took, done = _plain(took), _plain(done)
    if took and (done.endswith(took) or took.endswith(done)):
        shared = min(took, done, key=len)
    else:
        count = 0
        while count < min(len(took), len(done)) and took[-1 - count] == done[-1 - count]:
            count += 1
        shared = done[len(done) - count:]
        # What is shared may start in the words before it: they end at the colon.
        cut = min((at for at in map(shared.find, _COLONS) if at >= 0), default=-1)
        shared = shared[cut + 1:]
    return shared.strip()


class MissionLogTail(LogTail):
    """The missions finished, as the game writes them to one live log.

    ``<EndMission>`` says that one is over and how, the same in every language.
    Its name is in the note the game shows a few milliseconds later, under the
    same id, and the last note before it with that name is the one from when the
    player accepted it (all 651 of the logs this was written by had both)."""

    def __init__(self, path):
        super().__init__(path)
        self._before: dict = {}         # mission id -> [(note, when)] until it ends
        self._ending: dict = {}         # mission id -> [when it ended, the notes since]

    def poll(self) -> List[Mission]:
        before = set(self._ending)
        super().poll()
        found = []
        for mission in list(self._ending):
            at, notes = self._ending[mission]
            told = self._before.get(mission, [])
            took = told[0][0] if told else ""
            title = max((mission_name(took, note) for note in notes), key=len, default="")
            # Its note may be the next thing the game writes, so it gets one more look.
            if title or mission in before:
                del self._ending[mission]
                self._before.pop(mission, None)
                title = title or _after_the_words(took)
                taken = [when for note, when in told if title and _plain(note).endswith(title)]
                found.append(Mission(mission, title, at, taken[-1] if taken else None))
        return found

    def _events_in(self, complete: bytes) -> list:
        for line in complete.split(b"\n"):
            if _END_MARK in line:
                self._end(line.decode("utf-8", errors="replace"))
            elif _NOTIFICATION_MARK in line:
                self._note(line.decode("utf-8", errors="replace"))
        return []

    def _end(self, line: str) -> None:
        found = _END_RE.search(line)
        when = _parse_ts(found["ts"]) if found else None
        if when is None:
            return
        if found["how"] == COMPLETED:
            self._ending[found["id"]] = [when.timestamp(), []]
        else:
            self._before.pop(found["id"], None)

    def _note(self, line: str) -> None:
        found = _NOTIFICATION_RE.search(line)
        if found is None or not found["id"].strip("0-"):
            return
        when = _parse_ts(found["ts"])
        if found["id"] in self._ending:
            self._ending[found["id"]][1].append(found["text"])
        elif when is not None:
            self._before.setdefault(found["id"], []).append((found["text"], when.timestamp()))
