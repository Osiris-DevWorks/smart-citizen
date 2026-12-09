"""The Executive Hangar (PYAM) timer on the SCO drawer's Info tab (4.0.0).

The hangars at PYAM open and close on one fixed cycle for every shard: 120
minutes closed, then 65 minutes open, with a small drift per cycle that the
community measures. Nothing in the game says where the cycle is now, so the
timer counts from a known opening, as Xyxyll's timer at exec.xyxyll.com
does. That page is one MIT-licensed script (``APP_JS_URL``) that holds the
values it counts from:

- ``INITIAL_OPEN_TIME``: when the hangars opened once, to the millisecond.
- ``CYCLE_DRIFT_MS``: how much longer than 185 minutes one cycle runs.
- ``DESIGN_ONLINE_MIN`` / ``DESIGN_OFFLINE_MIN``: 65 and 120.

Xyxyll corrects them after a patch shifts the cycle, so the app reads them
from that script (``parse_app_js``) at most every ``MAX_AGE_S``, keeps them
in a small JSON file in the channel cache (``HANGAR_CACHE_FILE``) and falls
back to that file, and then to the values below (``BUILTIN``), when the
site cannot be reached. The player never has to do anything.

The open and close lengths and the five lights follow Xyxyll's own steps
(``hangar_state``), so the two timers always agree: while open, the five
green lights go out one each 12/65 of the open time; while closed, the red
lights turn green one each fifth of the closed time.

Stdlib only, no Qt: ``workers.ExecHangarTimingWorker`` runs
``load_timing`` off the GUI thread, and the tests run it with a fake
opener. Nothing about the player is sent: one plain GET with the app's
name and version.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.request import Request, urlopen

from src.utils.atomic_io import atomic_write_text, read_bytes_retrying

logger = logging.getLogger(__name__)

APP_JS_URL = "https://exec.xyxyll.com/app.js"
# What the Info tab names as the source of the values.
SOURCE_SITE = "exec.xyxyll.com"
HANGAR_CACHE_FILE = "exec_hangar.json"
CACHE_VERSION = 1
# How often the values are read again while the overlay shows the Info tab.
MAX_AGE_S = 6 * 60 * 60
# After a failed read, how long before the site is asked again.
RETRY_S = 10 * 60
REQUEST_TIMEOUT_S = 20
# The script is about 12 KB; anything far bigger is not it.
MAX_SCRIPT_BYTES = 1024 * 1024

LIGHT_COUNT = 5
LIGHT_GREEN = "green"
LIGHT_RED = "red"
LIGHT_EMPTY = "empty"

Opener = Callable[[str], bytes]


@dataclass(frozen=True)
class HangarTiming:
    """The values the timer counts from. ``fetched_at`` is when they were
    read from the site (seconds since the epoch), 0 for the built-in ones."""

    first_open: float  # seconds since the epoch, a known opening
    online_min: float = 65
    offline_min: float = 120
    drift_ms: float = 0
    fetched_at: float = 0

    @property
    def cycle_s(self) -> float:
        return (self.online_min + self.offline_min) * 60 + self.drift_ms / 1000

    @property
    def open_s(self) -> float:
        """Xyxyll's OPEN_DURATION: the drift shared by the two phases, the
        open phase's share rounded to the millisecond."""
        design = self.online_min + self.offline_min
        return round(self.cycle_s * 1000 * self.online_min / design) / 1000

    @property
    def close_s(self) -> float:
        return self.cycle_s - self.open_s

    @property
    def built_in(self) -> bool:
        return not self.fetched_at


def _iso_seconds(text: str) -> float:
    """An ISO 8601 time with its offset, as Date() reads it, in seconds."""
    moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"no time zone in {text!r}")
    return moment.timestamp()


# Xyxyll's values on 2026-11-29 (app.js 2.2.34, after 4.10.3), used until
# the site is first read and whenever it cannot be.
BUILTIN = HangarTiming(
    first_open=_iso_seconds("2026-11-12T15:01:40.977-04:00"),
    online_min=65,
    offline_min=120,
    drift_ms=262,
)


def _number(script: str, name: str) -> float:
    found = re.search(
        rf"\b(?:const|let|var)\s+{name}\s*=\s*(-?\d+(?:\.\d+)?)\s*;", script
    )
    if not found:
        raise ValueError(f"{name} not found")
    return float(found.group(1))


def parse_app_js(script: str, fetched_at: float) -> HangarTiming:
    """The timing values in Xyxyll's ``app.js``. Raises ValueError when the
    script no longer holds them or they make no sense."""
    found = re.search(
        r"\bINITIAL_OPEN_TIME\s*=\s*new\s+Date\(\s*(['\"])([^'\"]+)\1\s*\)", script
    )
    if not found:
        raise ValueError("INITIAL_OPEN_TIME not found")
    timing = HangarTiming(
        first_open=_iso_seconds(found.group(2)),
        online_min=_number(script, "DESIGN_ONLINE_MIN"),
        offline_min=_number(script, "DESIGN_OFFLINE_MIN"),
        drift_ms=_number(script, "CYCLE_DRIFT_MS"),
        fetched_at=fetched_at,
    )
    # A hangar cycle has been 185 minutes since it began; anything far from
    # that is a script the app misread, not a new cycle.
    if not (
        30 <= timing.online_min <= 180
        and 30 <= timing.offline_min <= 360
        and abs(timing.drift_ms) < 60_000
    ):
        raise ValueError(f"implausible hangar cycle {timing}")
    return timing


@dataclass(frozen=True)
class HangarState:
    """Where the cycle is at one moment."""

    is_open: bool
    next_change: float  # seconds since the epoch
    opens_at: float  # the next opening (after this one, while open)
    closes_at: float  # the next closing
    lights: tuple  # LIGHT_COUNT of LIGHT_GREEN / LIGHT_RED / LIGHT_EMPTY


def _lights(green: int, rest: str) -> tuple:
    return (LIGHT_GREEN,) * green + (rest,) * (LIGHT_COUNT - green)


def hangar_state(timing: HangarTiming, now: Optional[float] = None) -> HangarState:
    """Open or closed at *now*, the next changes and the five lights, the
    way exec.xyxyll.com shows them."""
    now = time.time() if now is None else now
    cycle, open_s, close_s = timing.cycle_s, timing.open_s, timing.close_s
    into = (now - timing.first_open) % cycle
    cycle_start = now - into
    if into < open_s:
        # Five green, one going out each 12 minutes of 65 (the last 5 dark).
        step = int(into / open_s * timing.online_min // 12)
        closes = cycle_start + open_s
        return HangarState(
            True,
            closes,
            closes + close_s,
            closes,
            _lights(max(0, LIGHT_COUNT - step), LIGHT_EMPTY),
        )
    # Five red, one turning green each fifth of the closed time.
    step = min(LIGHT_COUNT - 1, int((into - open_s) / close_s * LIGHT_COUNT))
    opens = cycle_start + cycle
    return HangarState(False, opens, opens, opens + open_s, _lights(step, LIGHT_RED))


def countdown_text(seconds: float) -> str:
    """A countdown as m:ss, or h:mm:ss from an hour."""
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


# -- the cache and the site ---------------------------------------------------


def read_cache(path: Path) -> Optional[HangarTiming]:
    """The values last read from the site, or None."""
    try:
        raw = json.loads(read_bytes_retrying(path).decode("utf-8"))
        if raw.get("version") != CACHE_VERSION:
            return None
        return HangarTiming(
            first_open=float(raw["first_open"]),
            online_min=float(raw["online_min"]),
            offline_min=float(raw["offline_min"]),
            drift_ms=float(raw["drift_ms"]),
            fetched_at=float(raw["fetched_at"]),
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        logger.warning(
            f"Executive Hangar cache {path} could not be read ({e}), ignoring it"
        )
        return None


def _to_json(timing: HangarTiming) -> str:
    return json.dumps({"version": CACHE_VERSION, **asdict(timing)})


def default_opener(user_agent: str) -> Opener:
    """GET a URL and return its body."""

    def open_url(url: str) -> bytes:
        request = Request(url, headers={"User-Agent": user_agent})
        with urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
            return response.read(MAX_SCRIPT_BYTES + 1)

    return open_url


def load_timing(
    cache_path: Optional[Path], opener: Opener, *, now: Optional[float] = None
) -> tuple[HangarTiming, str]:
    """The values to count from, and the error when the site was asked and
    failed ("" otherwise).

    A cache younger than ``MAX_AGE_S`` is used as it is. Otherwise the site
    is read and the answer saved over the cache; when that fails the cache
    is used however old, and without one ``BUILTIN``.
    """
    now = time.time() if now is None else now
    cached = read_cache(cache_path) if cache_path is not None else None
    if cached is not None and 0 <= now - cached.fetched_at < MAX_AGE_S:
        return cached, ""
    fallback = cached or BUILTIN
    try:
        body = opener(APP_JS_URL)
        if len(body) > MAX_SCRIPT_BYTES:
            raise ValueError("the timer script is too large")
        timing = parse_app_js(body.decode("utf-8", errors="replace"), now)
    except Exception as e:  # network, HTTP, a changed script: count on
        logger.warning(
            f"Executive Hangar timer could not be read from {SOURCE_SITE} ({e}); "
            f"using {'the values read before' if cached else 'the built-in values'}"
        )
        return fallback, str(e) or type(e).__name__
    if cache_path is not None:
        try:
            atomic_write_text(cache_path, _to_json(timing))
        except OSError as e:
            logger.warning(
                f"Executive Hangar cache {cache_path} could not be written ({e})"
            )
    logger.info(
        f"Executive Hangar timer read from {SOURCE_SITE}: drift {timing.drift_ms:g} ms"
    )
    return timing, ""
