"""Settings management using QSettings."""
import base64
import datetime
import itertools
import json
import logging
import os
from pathlib import Path

from PyQt6.QtCore import QSettings
import winreg

from src.utils.atomic_io import atomic_write_text, read_bytes_retrying
from src.utils import sco_themes
from src.utils.sco_layouts import LARGEST_PX
from src.utils.sco_scan_area import ScanArea, dump_area, parse_area
from src.utils.install_scanner import (
    GAME_DATA_FILE,
    SC_CHANNELS,
    has_game_data,
    iter_common_sc_install_locations,
    iter_shallow_sc_install_locations,
    looks_like_sc_root,
    read_launcher_installs,
    same_path,
)

logger = logging.getLogger(__name__)

_LANG_SOURCES_CACHE: "dict | None" = None


def _bundled_language_sources() -> dict:
    """Load the bundled ``languages/sources.json`` map (language → base.ini URL).

    Cached after the first read. Returns {} if the file is missing or unreadable
    so a packaging hiccup degrades to "no mapped URL" rather than crashing.
    """
    global _LANG_SOURCES_CACHE
    if _LANG_SOURCES_CACHE is None:
        try:
            from src.utils.resource_path import get_resource_path
            path = Path(get_resource_path("languages/sources.json"))
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                _LANG_SOURCES_CACHE = data if isinstance(data, dict) else {}
            else:
                _LANG_SOURCES_CACHE = {}
        except (OSError, ValueError) as exc:
            logger.warning("Could not load languages/sources.json: %s", exc)
            _LANG_SOURCES_CACHE = {}
    return _LANG_SOURCES_CACHE


# Maps our internal language folder name → Star Citizen's language identifier
# used in Localization directory paths and g_language in user.cfg.
SC_LANGUAGE_IDS: dict[str, str] = {
    "english":       "english",
    "french":        "french_(france)",
    "spanish":       "spanish_(spain)",
    "portuguese_br": "portuguese_(brazil)",
    "japanese":      "japanese_(japan)",
    "chinese":       "chinese_(simplified)",
    "italian":       "italian_(italy)",
    "german":        "german_(germany)",
    # Turkish borrows the idle polish_(poland) slot (#404). turkish_(turkey) is
    # not a g_language value the game accepts, so Turkish has to ride on some
    # other official slot. Polish is the safest host: it is unclaimed by our own
    # languages, and Polish needs the same Latin Extended-A block Turkish does
    # (ł ą ę ż ź ć ń ś vs ğ ı İ ş), so the game font already draws our glyphs.
    # Dymerz's guide maps Turkish onto german_(germany) instead, but that slot
    # is taken by our own German and the two would overwrite each other's
    # global.ini. russian_(russia) was tried first and rejected — the game does
    # not recognise it. A borrowed slot is never shared with another of our
    # languages, with one deliberate exception: Russian and Korean below.
    "turkish":       "polish_(poland)",
    "korean":        "korean_(south_korea)",
    # Russian borrows the korean_(south_korea) slot, shared with Korean on
    # purpose (approved by the owner). russian_(russia) is not a g_language
    # value the game accepts, and the Korean font is the only in-game font that
    # covers Cyrillic, so Russian community translations ride this slot. Only
    # one of the two can be applied at a time: applying either replaces the
    # other's global.ini, and user.cfg holds the same g_language for both.
    "russian":       "korean_(south_korea)",
    "chinese_traditional": "chinese_(traditional)",
}


def _is_valid_sc_root(path: str) -> bool:
    """Return True if *path* looks like a valid Star Citizen install root.

    Checks whether the directory contains at least one channel subfolder
    (LIVE, PTU, EPTU, HOTFIX, TECH-PREVIEW).  This guards against stale
    registry values like ``SmartCitizen 1.4.1`` being returned as the
    install root.

    Deliberately does NOT require ``Data.p4k``: loosening it here would change
    which path an existing profile resolves to. The Config tab's *Check
    Install Location* button applies the stricter bar instead, and reports a
    channel folder with no game data as a leftover
    (:attr:`install_scanner.ScInstall.is_leftover`) rather than a real install.
    """
    try:
        return looks_like_sc_root(Path(path))
    except (OSError, ValueError):
        return False


def _p4k_exists(path: Path) -> bool:
    """Return True if *path* exists, False when it is missing or can't be read.

    ``Path.exists()`` swallows only a few Windows errors. Any other OSError,
    such as WinError 448 for an elevated process following a link a normal
    user made (#595), reads as missing here instead of crashing the caller.
    """
    try:
        return path.exists()
    except OSError as exc:
        logger.warning("Could not check %s: %s", path, exc)
        return False


def _path_ends_in_channel(path: str) -> bool:
    """Return True if *path*'s last component is a recognised channel name.

    Used to distinguish per-channel paths (``...\\LIVE``) from install roots
    (``...\\StarCitizen``).  Case-insensitive match against
    :data:`AppSettings.AVAILABLE_CHANNELS`.
    """
    try:
        name = Path(path).name.upper()
    except (OSError, ValueError):
        return False
    return name in {c.upper() for c in AppSettings.AVAILABLE_CHANNELS}


# Sentinel distinct from a real scan outcome — the scan legitimately returns
# None ("nothing found"), so that value can't double as "not run yet". Once
# set, the cache is ``(candidates, {active_channel: pick})``: the walk over the
# drives happens once, and only the cheap ranking is redone per channel.
_SC_SCAN_UNSET = object()
_sc_scan_cache: "tuple[list[str], dict[str, str | None]] | object" = _SC_SCAN_UNSET


def _scan_common_sc_install_locations() -> "str | None":
    """Search every local drive letter for a real Star Citizen install.

    Only a last-resort fallback (see :meth:`AppSettings.get_sc_install_root`)
    -- everywhere else, an explicit setting or a registry trace from the
    installer already told us where the game is. This exists for the case
    none of those do: a portable build's first run, or a fresh profile,
    where the only way to find an install on a non-default drive is to look.

    Candidates come from up to three sources:

    - The RSI Launcher's own log, which names the install the launcher
      maintains wherever the player put it, at any depth under any folder
      name (an install under a folder called "Other Games" was the one that
      surfaced this). A root it names must still pass
      :func:`install_scanner.is_sc_install_root`, real Star Citizen files in
      a channel folder.
    - The common RSI install paths on every drive letter
      (:func:`install_scanner.iter_common_sc_install_locations`). Cheap, since
      most drive letters don't exist and short-circuit on the first
      ``exists()`` check. These only need a channel folder
      (:func:`install_scanner.looks_like_sc_root`).
    - One folder below the top of each fixed drive
      (:func:`install_scanner.iter_shallow_sc_install_locations`), which only
      accepts a root with ``Data.p4k``. That covers a library folder the log
      does not name, for example after the launcher's logs were cleared, even
      when an old install or its empty shell is still at a common path. It is
      one directory listing per fixed drive, so it always runs.

    A root found more than once, by any of them or twice by one (a junction
    to an install and the install itself), is kept once.
    :func:`_pick_live_sc_install` ranks them all with the active channel: a
    root whose own active-channel ``Data.p4k`` is current comes first, then
    the rest by their newest ``Data.p4k``. Every candidate is logged. A
    folder with no ``Data.p4k`` in any channel is never picked, so when no
    candidate holds one the scan finds nothing and the user is asked for
    the path.

    Cached in-memory for the process's lifetime, including a "found
    nothing" result -- without this, a no-install profile re-walks every
    drive letter on every call (e.g. after each channel switch clears
    GAME_INSTALL_PATH), and a disconnected network drive can make a single
    ``exists()`` check hang for seconds. The cache resets naturally on app
    restart since it's a plain module global, not persisted to settings. The
    candidates are cached once, and the pick per active channel, since the
    ranking depends on the channel but the walk does not.
    """
    global _sc_scan_cache
    active = AppSettings.get_active_channel()
    if _sc_scan_cache is not _SC_SCAN_UNSET:
        cached_candidates, picks = _sc_scan_cache
        if active not in picks:
            picks[active] = (
                _pick_live_sc_install(cached_candidates, channel=active)
                if cached_candidates else None
            )
        return picks[active]

    # The shared generator walks drive letters and common subpaths -- the
    # "find them all" consumer is the Config tab's install check
    # (``install_scanner.scan_installs``). #370 still applies here, so
    # multiple hits are ranked by _pick_live_sc_install rather than just
    # taking the first, the way this loop used to.
    common = [str(p) for p in iter_common_sc_install_locations()]

    # Newest launcher mention first, so a tie in the ranking below goes to the
    # install the launcher last touched. The parser already dropped anything
    # that no longer exists on disk.
    logged = sorted(
        read_launcher_installs()[0].values(), key=lambda hit: hit[1], reverse=True
    )

    # The probe looks one folder below the top of each fixed drive, always.
    # Neither of the other sources proves where the live install is: the log
    # can be cleared or name only another channel's library, and a common path
    # can hold a leftover shell or an abandoned install (#370). The ranker
    # sorts it out. Every hit is checked against all that were kept before it,
    # those of its own source included, so one install counts once. The probe
    # overlaps the common paths (Program Files and RSI's own folder are both
    # one level down), and a game moved off C: leaves a junction at its old
    # path that the log or either walk can name beside the real folder.
    candidates: "list[str]" = []
    for path in itertools.chain(
        (str(root) for root, _seen in logged),
        common,
        map(str, iter_shallow_sc_install_locations()),
    ):
        if not any(_same_install(path, known) for known in candidates):
            candidates.append(path)

    result = _pick_live_sc_install(candidates, channel=active) if candidates else None
    _sc_scan_cache = (candidates, {active: result})
    return result


def _same_install(a: str, b: str) -> bool:
    r"""True if *a* and *b* are the same folder, by spelling or once any
    junction or symlink is resolved. A game moved off C: the usual way sits at
    ``D:\StarCitizen`` with a junction at its old Program Files path, and the
    log and the one-folder probe would otherwise list it twice."""
    if same_path(a, b):
        return True
    try:
        return same_path(os.path.realpath(a), os.path.realpath(b))
    except (OSError, ValueError):
        return False


def _p4k_mtimes(root: str) -> "dict[str, float]":
    r"""Each channel's ``<root>\<channel>\Data.p4k`` mtime, 0.0 when missing.

    One stat per channel, so the ranking and the support log report the same
    value for the same file. A timestamp before 1970 (a copy tool that
    dropped them) reads as missing: it cannot be compared or printed, and a
    Data.p4k nobody has patched since then is not a live install anyway.
    """
    mtimes = {}
    for channel in AppSettings.AVAILABLE_CHANNELS:
        try:
            mtimes[channel] = max(0.0, (Path(root) / channel / GAME_DATA_FILE).stat().st_mtime)
        except (OSError, ValueError):
            mtimes[channel] = 0.0
    return mtimes


# How far a channel's Data.p4k may trail the newest Data.p4k found and still
# count as maintained. LIVE is patched every few weeks, so a channel nothing
# has touched for three months while another install kept being patched is a
# leftover (#370), not the player's game.
_CHANNEL_STALE_SECONDS = 90 * 24 * 3600


def _pick_live_sc_install(candidates: "list[str]", channel: str) -> "str | None":
    r"""Choose the install the RSI Launcher is actually maintaining.

    The scan used to return its first hit and stop. That is drive-major over
    a subpath list whose first entry is ``Program Files\Roberts Space
    Industries\StarCitizen``, so an abandoned install on an earlier drive
    beat the real one every time. Issue #370 was exactly that: a leftover
    ``D:\Program Files\Roberts Space Industries\StarCitizen`` won over the
    live ``E:\Roberts Space Industries\StarCitizen``, and because the
    orphan's Data.p4k still held an older DataForge database (Game.dcb
    rather than the current Game2.dcb) every downstream step failed in ways
    that pointed anywhere but here. The user was told to verify their game
    files, which did nothing, because the launcher was dutifully verifying
    the install we were not reading.

    Newest Data.p4k wins. An abandoned install's archive is frozen at
    whenever it stopped being patched, while the live one moves with every
    game update, so recency is the one signal that separates them without
    asking the launcher where it thinks the game is. Ties and unreadable
    timestamps among candidates that hold a Data.p4k fall back to the
    original scan order, so a machine with one real install behaves exactly
    as before. A candidate with no Data.p4k is never chosen (see below).

    *channel* is the active one, and a root whose own *channel* Data.p4k is
    current comes first, newest first. Every channel path resolves against
    the chosen root, and the launcher can keep a channel in its own library
    folder, so a PTU-only library patched an hour ago must not win while LIVE
    is active. "Current" means within :data:`_CHANNEL_STALE_SECONDS` of the
    newest Data.p4k found, so an abandoned install whose *channel* stopped
    being patched still loses to the live one, even when that one only holds
    another channel. The rest follow, newest Data.p4k in any channel first.

    Every candidate is logged either way. The heuristic can still be wrong,
    and when it is, a support log that names the alternatives turns a long
    diagnostic thread into one line someone can read.

    A candidate with no ``Data.p4k`` in any channel is never chosen, and
    when no candidate holds one this returns None, so the user is asked for
    the path. Such a folder is what the game left behind when it moved (a
    channel folder with only ``Bin64`` or a build manifest). Once saved it
    would stay, because a saved root only needs a channel folder (see
    :meth:`AppSettings.get_sc_install_root`), and every extraction would
    fail on it instead. A ``Data.p4k`` whose date reads as missing (dated
    before 1970) still counts, since the file is there.
    """
    # One stat per channel per candidate, reused for both the ranking and the
    # log line below. Reading the disk a second time while building the
    # message would not just double the stat calls; the install we ranked and
    # the date we report could disagree about the same file. A root's newest
    # date takes every channel, not LIVE alone: a user who plays PTU keeps
    # that channel current while LIVE sits untouched, and going by the stalest
    # channel would get the comparison backwards.
    per_channel = {c: _p4k_mtimes(c) for c in candidates}
    mtimes = {c: max(per_channel[c].values(), default=0.0) for c in candidates}
    own = {c: per_channel[c].get(channel, 0.0) for c in candidates}
    newest = max(mtimes.values(), default=0.0)

    def rank(c: str) -> tuple:
        if own[c] and newest - own[c] <= _CHANNEL_STALE_SECONDS:
            return (0, -own[c])
        return (1, -mtimes[c])

    def day(stamp: float) -> str:
        if not stamp:
            return "none"
        try:
            return datetime.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d")
        except (OSError, OverflowError, ValueError):  # a bogus stamp must not break detection
            return "unknown"

    ranked = sorted(candidates, key=rank)
    # A dated Data.p4k proves the folder holds the game. Only a candidate whose
    # dates all read as missing needs a look at the disk, and those rank last,
    # so the disk is only read again when no dated Data.p4k was found. One
    # found that way is listed as undated in the log, not as having none.
    undated: "set[str]" = set()

    def holds_game(c: str) -> bool:
        if mtimes[c]:
            return True
        if has_game_data(Path(c)):
            undated.add(c)
            return True
        return False

    def shown(c: str, stamp: float, data_file: str) -> str:
        if c in undated and not stamp and os.path.isfile(data_file):
            return "undated"
        return day(stamp)

    chosen = next((c for c in ranked if holds_game(c)), None)
    listing = ", ".join(
        f"{c} (Data.p4k {'undated' if c in undated else day(mtimes[c])}, "
        f"{channel} {shown(c, own[c], os.path.join(c, channel, GAME_DATA_FILE))})"
        for c in ranked
    )
    if chosen is None:
        logger.warning(
            f"No Star Citizen install picked: {len(candidates)} folder(s) look like "
            f"one, but none holds a Data.p4k: {listing}. Set the install path in "
            f"the Config tab."
        )
        return None
    if len(candidates) > 1:
        logger.warning(
            f"Multiple Star Citizen installs found; using {chosen} "
            f"(a current {channel} first, then the newest Data.p4k). All "
            f"candidates: {listing}. If the wrong one was picked, set the "
            f"install path in the Config tab."
        )
    else:
        logger.info(f"Auto-detected Star Citizen install: {chosen}")
    return chosen


# Why a DataForge cache folder could not be made, for the one box the Config
# tab and the start of an extraction each show (#494). Both read the error
# through cache_folder_failure, so they cannot disagree about it.
CACHE_FOLDER_REFUSED = "refused"          # Windows denied permission (pak_extractor.windows_refused)
CACHE_FOLDER_UNREACHABLE = "unreachable"  # the folder or its drive is not there
CACHE_FOLDER_UNUSABLE = "unusable"        # anything else, told in Windows' own words
# ERROR_NOT_READY: a drive letter with no media in it, such as a card reader
# with the card taken out or an empty optical drive. Python raises it as a
# PermissionError, but nothing was refused: the drive is not there.
_ERROR_NOT_READY = 21
# ERROR_BAD_PATHNAME: a path Windows cannot parse, such as one that starts
# with four backslashes. ERROR_FILENAME_EXCED_RANGE: a path too long for
# Windows, which a deep cache folder gets where long paths are not turned on,
# as Windows ships. Python raises both as a FileNotFoundError, but nothing is
# missing: Windows will not take the path, and its reason says why.
_ERROR_BAD_PATHNAME = 161
_ERROR_FILENAME_EXCED_RANGE = 206


def cache_folder_failure(error: OSError) -> str:
    """Why *error* kept a DataForge cache folder from being made (#494).

    ``CACHE_FOLDER_UNREACHABLE`` for a folder or drive that is not there: a
    ``FileNotFoundError`` (WinError 2, 3, 15, 53, 67 and the like) or a drive
    that is not ready. ``CACHE_FOLDER_REFUSED`` when Windows denied
    permission, as #490's working folder reads it
    (``pak_extractor.windows_refused``: WinError 5, a folder's permissions
    or Controlled folder access, or 65, a share). ``CACHE_FOLDER_UNUSABLE``
    for everything else, whose box gives ``pak_extractor.windows_reason``:
    the rest of the range Python raises as ``PermissionError`` (a
    write-protected or failing drive, a file another program holds), a
    name Windows does not take, a path that runs through a file, a full
    drive, and a path Windows cannot parse or one too long for it (WinError
    161 and 206), which Python raises as a ``FileNotFoundError`` although
    nothing is missing.
    """
    from src.utils.pak_extractor import windows_refused
    winerror = getattr(error, "winerror", None)
    if winerror in (_ERROR_BAD_PATHNAME, _ERROR_FILENAME_EXCED_RANGE):
        return CACHE_FOLDER_UNUSABLE
    if isinstance(error, FileNotFoundError) or winerror == _ERROR_NOT_READY:
        return CACHE_FOLDER_UNREACHABLE
    if windows_refused(error):
        return CACHE_FOLDER_REFUSED
    return CACHE_FOLDER_UNUSABLE


class AppSettings:
    """Wrapper around QSettings for application configuration."""

    ORG_NAME = "Osiris DevWorks"
    # QSettings registry node — 0.9.2+ uses "Smart Citizen" to match the
    # product rebrand. Legacy installs at "SC Localization Editor" are
    # migrated on first launch by migrate_registry_appname().
    APP_NAME = "Smart Citizen"
    # The old node name, preserved so the one-shot migration can find it.
    _LEGACY_APP_NAME = "SC Localization Editor"

    # Settings keys - Favorites
    FAVORITE_PREFIX = "favorite_prefix"
    DEFAULT_FAVORITE_PREFIX = "*"

    # Settings keys - Test Plan panel (#144)
    TEST_PLAN_CHECKS = "test_plan/checks"        # JSON: {"hash": ..., "checked": [...]}
    TEST_PLAN_TESTER = "test_plan/tester_name"
    TEST_PLAN_ITEM_NOTES = "test_plan/item_notes"  # JSON: {"hash": ..., "notes": {key: text}}
    TEST_WEBHOOK_URL = "test_plan/webhook_url"   # falls back to env var when unset
    TEST_WEBHOOK_ENV = "SMART_CITIZEN_TEST_WEBHOOK_URL"

    # Settings keys - Mission labels
    REP_XP_LABEL = "rep_xp_label"
    MISSION_HEADER_DETAILS = "mission_header/details"
    MISSION_HEADER_BLUEPRINTS = "mission_header/blueprints"
    MISSION_HEADER_ITEMS = "mission_header/items"
    MISSION_HEADER_BLUEPRINT_DATA = "mission_header/blueprint_data"
    MISSION_HEADER_EM_TAG = "mission_header/em_tag"

    # Mission label defaults — source of truth for fallback values
    DEFAULT_REP_XP_LABEL = "Rep"
    DEFAULT_MISSION_HEADER_EM_TAG = "EM3"
    # Selectable emphasis tags. EM1/EM2 were removed in 1.5.0 — they never
    # render in-game (only EM3 = underline and EM4 = color do). See issue #99.
    MISSION_HEADER_EM_TAGS = ("EM3", "EM4")

    # Mission detail fields (#121): which generated lines appear in a mission
    # DETAILS body. All default on (the pre-#121 behaviour). Baked at
    # generation time, so a change takes effect on the next Generate
    # Enhancements run.
    # NOTE: the 2.0 "route" field moved to the Mission Titles Tag Builder tab in
    # 2.1 (route arrow / placement / location detail live there now), so it is
    # no longer a mission-detail toggle. migrate_route_toggle_to_mission_titles()
    # carries a user's old off-state into the new config.
    # "blueprint_tag" moved out entirely (2.2.0) — it never controlled a body
    # line, only the [BP]/[BP?] title tag, so it now lives under
    # MISSION_TITLE_TAG_KEYS below with the other title-only toggles.
    MISSION_FIELD_KEYS = (
        "mission_type", "difficulty", "spawns", "reputation",
        "blueprints", "ace", "resource_signatures", "cooldown",
    )
    _MISSION_FIELD_SETTING = {
        "mission_type":  "mission_field/mission_type",
        "difficulty":    "mission_field/difficulty",
        "spawns":        "mission_field/spawns",
        "reputation":    "mission_field/reputation",
        "blueprints":    "mission_field/blueprints",
        # #158, split from the title tag in 2.2.0 (see MISSION_TITLE_TAG_KEYS):
        # this key now controls ONLY the "Ace Pilot: Yes" body line.
        "ace":           "mission_field/ace",
        # #331: Recco Battaglia's Scan/Mining contracts already carry a flat
        # [RS ####] tag on the mission TITLE (MISSION_TITLE_TAG_KEYS' "rs"),
        # independent of this key. This one gates a fuller "Resource
        # Signatures:" breakdown in the DETAILS body -- one line per targeted
        # ore with its full RS value progression, not just the title's single
        # flattened number. Separate from RS_ORE_NAME_ANNOTATIONS below,
        # which patches the ore's own display name instead of adding a body
        # line -- a user can have either, both, or neither.
        "resource_signatures": "mission_field/resource_signatures",
        # The mission's personal cooldown ("Cooldown: 1 h", with the abandon
        # cooldown when it differs), read from each contract's availability.
        "cooldown": "mission_field/cooldown",
    }
    # How many ships a type lists under the mission ship lists' Ship types
    # (the Enhancements tab's Ships per type, beside the Hostiles box): a
    # bigger type lists (n - 2) / 2 at each end and counts the rest. A new
    # key, so the old Simple / All Ship Details choice
    # (mission_field/hostiles_detail) is left behind and everyone starts at 8.
    SHIPS_PER_TYPE = "mission_field/ships_per_type"
    SHIPS_PER_TYPE_CHOICES = ("4", "8", "16", "32", "64", "128", "all")
    SHIPS_PER_TYPE_DEFAULT = "8"

    # Mission TITLE tags (2.2.0, "General Tags" section): independent of the
    # mission-detail body fields above — these gate the [BP]/[ACE]/[REP]
    # markers appended to the mission TITLE only. All default on (prior
    # behaviour: blueprint_tag was already title-only and on by default; the
    # ace title tag and the rep/xp title tag were both unconditionally shown
    # before this split). migrate_title_tag_settings() carries a user's prior
    # blueprint_tag / ace choice forward once.
    MISSION_TITLE_TAG_BP_COMPLETE = "bp_complete"
    MISSION_TITLE_TAG_KEYS = (
        "rep", "blueprint", MISSION_TITLE_TAG_BP_COMPLETE, "ace", "rs", "rep_track",
    )
    _MISSION_TITLE_TAG_SETTING = {
        "rep":       "mission_title_tag/rep",
        "blueprint": "mission_title_tag/blueprint",
        "ace":       "mission_title_tag/ace",
        # RS ("resonance signature") tag for Recco Battaglia's Scan/Mining
        # contracts (4.9+) — see MINEABLE_RS_VALUES in src/utils/mining_signatures.py.
        "rs":        "mission_title_tag/rs",
        # Reputation TRACK suffix (e.g. "(Security)"/"(Contractor)") on the
        # title's Rep tag — see issue #161. Off by default (see
        # _MISSION_TITLE_TAG_DEFAULTS below): unlike the other title tags,
        # this one is new to a lot of titles at once and can make an already
        # busy title noisier, so it's opt-in. The equivalent body-line
        # suffix (MISSION DETAILS' Reputation field) is unconditional and
        # always on, independent of this toggle.
        "rep_track": "mission_title_tag/rep_track",
        # [BP Complete] on a mission whose every blueprint is owned. Unlike
        # the tags above, the generator does not write it: MainWindow weaves
        # it in on every load and Owned change, as it weaves [Owned] into
        # blueprint bullets (owned_items.apply_bp_complete_to_title), so a
        # change needs no Generate. Read by MainWindow._bp_complete_titles.
        MISSION_TITLE_TAG_BP_COMPLETE: "mission_title_tag/bp_complete",
    }
    # Per-field default for get_mission_title_tags() — every title tag
    # defaults on except where overridden here.
    _MISSION_TITLE_TAG_DEFAULTS = {
        "rep_track": False,
    }
    MISSION_HEADER_DEFAULTS = {
        "details": "MISSION DETAILS",
        # Kept in sync with owned_items.BP_SECTION_HEADER (the settings-free
        # matcher modules can't import AppSettings, so they carry the default).
        "blueprints": "POTENTIAL BLUEPRINTS",
        "items": "ITEM REWARDS",
        "blueprint_data": "BLUEPRINT DATA",
    }
    # Field name → settings key, the counterpart to MISSION_HEADER_DEFAULTS
    # above. Extracted (#383) because three places needed the same mapping:
    # get_mission_headers, set_mission_header, and profile_default_values.
    _MISSION_HEADER_SETTING = {
        "details":        MISSION_HEADER_DETAILS,
        "blueprints":     MISSION_HEADER_BLUEPRINTS,
        "items":          MISSION_HEADER_ITEMS,
        "blueprint_data": MISSION_HEADER_BLUEPRINT_DATA,
    }

    # Settings keys - Appearance
    THEME = "theme"
    # #180: "simple" (one-button generate+apply) vs "advanced" (full UI).
    # The installer writes this on a fresh registry install; the in-app
    # toggle changes it at runtime. Defaults to "simple" when unset.
    UI_MODE = "ui_mode"
    UI_MODE_SIMPLE = "simple"
    UI_MODE_ADVANCED = "advanced"
    # UI font size. Applied as a Qt scale factor at startup
    # (src/utils/ui_scale.py), so a change takes effect after a restart.
    FONT_SIZE = "font_size"
    FONT_SIZE_SMALL = "small"
    FONT_SIZE_MEDIUM = "medium"
    FONT_SIZE_LARGE = "large"
    FONT_SIZES = (FONT_SIZE_SMALL, FONT_SIZE_MEDIUM, FONT_SIZE_LARGE)

    # Settings keys - Enhancements
    ENHANCEMENTS_ENABLED = "enhancements_enabled"
    INCLUDE_NEW_LINES = "include_new_lines"

    # When the user dismisses the "your data is in OneDrive" warning with
    # "don't warn again", we stop nagging on startup (#172).
    ONEDRIVE_WARNING_DISMISSED = "onedrive_warning_dismissed"

    # Settings keys - Tutorial
    # Stores the app version string ("0.9.3") that last marked the guided tour
    # as completed, so a future release can re-trigger it if the tour gains
    # new steps worth showing again. Empty string means "never shown".
    TUTORIAL_COMPLETED_VERSION = "tutorial_completed_version"
    TUTORIAL_DISABLED = "tutorial_disabled"
    # The app version whose What's New dialog was last shown, so it shows
    # once after an install or an update. Empty means never shown.
    WHATS_NEW_SEEN_VERSION = "whats_new_seen_version"
    # The EULA version this install accepted (src/utils/eula.py). Setup writes
    # it too, from its licence page, so an install does not ask twice.
    EULA_ACCEPTED_VERSION = "eula_accepted_version"

    # Settings keys - Window
    # Minimize to the system tray instead of the taskbar (Config tab,
    # src/gui/tray.py). Off by default.
    MINIMIZE_TO_TRAY = "minimize_to_tray"
    # Whether the one-time "still running" notice has been shown, on the
    # first trip to the tray (src/gui/tray.py). Per-install state, like the
    # tour's completed version.
    TRAY_NOTICE_SHOWN = "tray_notice_shown"

    # Settings keys - Features (5.0.0): the parts of the app a player can turn
    # off, on the Config tab and the Simple page. One key a feature,
    # "features/<name>", on by default, so a new install and the first update
    # that has them start with everything on and later updates keep the
    # player's choices. Off hides the tab and stops its work; nothing is
    # deleted. They travel with Export Settings and Smart Sync.
    FEATURE_OVERLAY = "overlay"
    FEATURE_SAFE_CITIZEN = "safe_citizen"
    FEATURE_CITIZEN_GUARD = "citizen_guard"
    FEATURE_ENHANCEMENTS = "enhancements"
    FEATURE_BLUEPRINT_TRACKER = "blueprint_tracker"
    FEATURE_STRING_EDITOR = "string_editor"
    # In the order the switches are listed, the tabs' order.
    FEATURES = (FEATURE_OVERLAY, FEATURE_SAFE_CITIZEN, FEATURE_CITIZEN_GUARD, FEATURE_ENHANCEMENTS,
                FEATURE_BLUEPRINT_TRACKER, FEATURE_STRING_EDITOR)
    FEATURE_KEY_PREFIX = "features/"

    # Settings keys - App self-update check
    # Settings keys - Star Citizen channel selection
    # Star Citizen ships multiple channels (LIVE/PTU/EPTU/HOTFIX/TECH-PREVIEW)
    # under a common install root, each with its own Data.p4k. We store the
    # root directory + the active channel name separately so the rest of the
    # app can resolve channel-specific paths from a single source of truth.
    # Legacy installs with ``GAME_INSTALL_PATH = {root}\LIVE`` are migrated
    # by ``migrate_game_path_to_channel_layout`` on first launch.
    SC_INSTALL_ROOT = "sc_install_root"
    ACTIVE_CHANNEL = "active_channel"
    CHANNEL_LAYOUT_MIGRATED = "_channel_layout_migrated"  # one-shot marker

    # Channel names are the folder names Star Citizen uses under its install
    # root. Order here drives the combo box order in the Config tab.
    CHANNEL_LIVE = "LIVE"
    CHANNEL_PTU = "PTU"
    CHANNEL_EPTU = "EPTU"
    CHANNEL_HOTFIX = "HOTFIX"
    CHANNEL_TECH_PREVIEW = "TECH-PREVIEW"
    # install_scanner.SC_CHANNELS is the source of truth: that module has to
    # stay importable without PyQt6 (it is tested against a temp directory
    # tree, no QSettings registry), so it cannot import this one and the
    # dependency has to point this way. The CHANNEL_* constants above are kept
    # as readable names for the same values; test_install_scanner.py locks
    # them to this tuple so the two can never drift.
    AVAILABLE_CHANNELS = SC_CHANNELS
    DEFAULT_CHANNEL = CHANNEL_LIVE

    # Settings key - Language selection
    SELECTED_LANGUAGE = "selected_language"
    DEFAULT_LANGUAGE = "english"
    # Per-language override URL for the base.ini (global.ini) download. Set via
    # the Config tab's "Map Language File" dialog; wins over the bundled
    # languages/sources.json map. Keyed LANG_SOURCE_OVERRIDE_PREFIX/<language>.
    LANG_SOURCE_OVERRIDE_PREFIX = "language_source_url"

    # The Missions checkbox's file key (ENHANCEMENTS_FILES, ENHANCEMENT_CATEGORY_FILES).
    ENHANCEMENT_FILE_MISSIONS = "mission_rewards"

    # Enhancements cache filenames (written by generate_enhancements_ini.py into cache dir)
    ENHANCEMENTS_FILES = {
        "ship_descs":          "ships_desc_enhancements.ini",
        "component_descs":     "components_desc_enhancements.ini",
        "ship_weapon_descs":   "ship_weapons_desc_enhancements.ini",
        "fps_weapon_descs":    "fps_weapons_desc_enhancements.ini",
        ENHANCEMENT_FILE_MISSIONS: "mission_rewards_enhancements.ini",
        "commodity_crafting":  "commodity_crafting_enhancements.ini",
        "journal":            "journal_enhancements.ini",
        "missile_enhancements": "missile_enhancements.ini",
        "medical_consumables": "medical_consumables_enhancements.ini",
    }

    # User-facing category labels — match the filter categories on the main page
    ENHANCEMENT_LABELS = {
        "ships":       "Ships",
        "ship_items":  "Ship Items",
        "gear":        "Gear",
        "missions":    "Missions",
        "commodities": "Commodities",
        "journal":     "Journal",
        "medical_consumables": "Medical Consumables",
    }

    # Maps each checkbox key to the enhancement file keys it controls
    ENHANCEMENT_CATEGORY_FILES = {
        "ships":       ["ship_descs"],
        "ship_items":  ["component_descs", "ship_weapon_descs", "missile_enhancements"],
        "gear":        ["fps_weapon_descs"],
        "missions":    [ENHANCEMENT_FILE_MISSIONS],
        "commodities": ["commodity_crafting"],
        "journal":     ["journal"],
        "medical_consumables": ["medical_consumables"],
    }

    # Settings keys - Legacy (kept for migration)
    BASE_GLOBAL_PATH = "base_global_path"
    VEHICLES_PATH = "vehicles_path"
    LAST_OVERRIDES_PATH = "last_overrides_path"
    GAME_INSTALL_PATH = "game_install_path"
    AUTO_WRITE_ENABLED = "auto_write_enabled"
    WINDOW_GEOMETRY = "window_geometry"
    WINDOW_STATE = "window_state"
    # The monitor the window was closed on, by what it is and where it sits
    # (src/utils/window_placement.py): saveGeometry() keeps only its index.
    WINDOW_SCREEN = "window_screen"
    # String Editor column widths, written only once the user has actually
    # dragged (or double-click-fitted) a column. Absent means "never touched",
    # which is what keeps every fresh install opening at the same computed
    # default layout. See get_string_column_widths.
    STRING_COLUMN_WIDTHS = "string_column_widths"
    # The String Editor's two views (4.0.1): the list, a ship, an item or a
    # mission on each row, and the full table, a string on each.
    STRING_VIEW = "string_editor_view"
    STRING_VIEW_LIST, STRING_VIEW_TABLE = "list", "table"
    STRING_VIEWS = (STRING_VIEW_LIST, STRING_VIEW_TABLE)
    # How the tab is shared between them and the editor beside them, and how
    # wide the list's names are. Both written once the user has dragged them.
    STRING_EDITOR_SPLIT = "string_editor_split"
    STRING_NAME_WIDTH = "string_editor_name_width"
    # Explicit override for the user-data directory. When set, takes
    # precedence over the Documents\Smart Citizen\ default. Users who have
    # Documents redirected to OneDrive can point this at a local path to
    # avoid slow extraction / rmtree races on OneDrive-synced folders.
    USER_DATA_DIR = "user_data_dir"
    # Compatibility alias for older docs/manual registry edits. The installer
    # and current app write ``user_data_dir``; read both so either spelling works.
    USER_DATA_DIR_ALIASES = ("UserDataDir",)
    # Explicit override for the DataForge XML cache root. Independent of
    # USER_DATA_DIR so a user can keep user.ini / source cache / backups in
    # Documents (or wherever) while sending the ~1.2 GB DataForge tree to a
    # fast local SSD (or to a folder excluded from OneDrive / Defender).
    # Pre-1.4.1 the cache was hard-pinned to %LOCALAPPDATA% with no way to
    # move it; this key is the configurable replacement.
    CACHE_DIR = "cache_dir"
    # Set by the Config tab when the user accepts a cache-path change with
    # "delete old cache after re-extraction". The path is removed after the
    # next successful P4K extraction so the 1.2 GB orphan doesn't linger.
    PENDING_CACHE_CLEANUP = "pending_cache_cleanup"
    # Written by Setup when the user answers YES to its OneDrive warning: the
    # data folder they left. The next start moves Smart Citizen's own folders
    # out of it and deletes the value (#455, migrate_installer_data_move).
    PENDING_DATA_MOVE_FROM = "pending_data_move_from"
    # When True (default) the components Tag Builder annotation is woven
    # into the POTENTIAL BLUEPRINTS lists inside mission descriptions
    # (e.g. "[MIL-S1-A] Norfield"). Users who want clean mission body
    # text can turn it off here without affecting the inline tags on
    # the actual component names elsewhere. Issue #31 follow-up.
    TAG_ANNOTATE_MISSION_DESCS = "tag_builder/annotate_mission_descs"
    STATS_PREPEND = "stats_prepend"  # #153: stats block above the description
    STANDARDIZE_EARNABLE_SHIP_NAMES = "standardize_earnable_ship_names"
    # #331: appends " (RS ####)" to every mineable ore's own display name
    # (mineabletype_primary_<ore>), so Recco Battaglia's base resource
    # signature shows up everywhere the game renders that ore's name --
    # including the top-right mission tracker, which is what users actually
    # asked for. Default on, matching the established MISSION_FIELD_KEYS /
    # MISSION_TITLE_TAG_KEYS toggles -- the earlier attempt that pulled this
    # feature entirely was a call about bundling it into one all-or-nothing
    # toggle with the DETAILS breakdown, not about the ore-name annotation
    # being undesirable by default now that it's independently toggleable.
    # Independent of the "resource_signatures" Mission Detail Field above
    # (the DETAILS-body breakdown) -- see
    # scripts/generate_enhancements_ini.py's _build_mineable_rs_name_overrides
    # for the full history (shipped bundled with the breakdown, then pulled
    # for being too broad, now split into its own toggle).
    RS_ORE_NAME_ANNOTATIONS = "enhancements/rs_ore_name_annotations"
    # Whether the Enhancements tab's Generate goes on to apply to the game
    # once it is done (4.0.1). On by default.
    APPLY_WHEN_DONE = "enhancements/apply_when_done"
    OWNED_ITEMS = "owned_items"      # #157: blueprint items the user owns (JSON list of names)
    # #222: newest "Received Blueprint" log event a BP Scan has already
    # consumed, so a re-scan only imports genuinely new blueprints. Per-channel
    # (each SC channel has its own LogBackups), stored as an ISO-8601 string
    # under "{BLUEPRINT_LOG_WATERMARK}/{channel}".
    BLUEPRINT_LOG_WATERMARK = "blueprint_log_watermark"
    # #221: whether the Blueprints tracker's Available/Owned lists show each
    # item's Tag Builder tag (e.g. "Norfield [MIL-S1-A]") instead of the bare
    # name. Off by default — the bare name is the list's long-standing
    # display; this only affects the app's own list, never the in-game
    # mission text, which always shows the tag regardless of this setting.
    BLUEPRINT_SHOW_TAGS = "blueprints/show_tags"
    # #446: no setting for which channels "Scan Logs for Owned Blueprints"
    # reads (always LIVE, plus HOTFIX when present, never PTU/EPTU/TECH-PREVIEW,
    # see main_window._SCANNED_CHANNELS). A "blueprints/scan_other_channels"
    # value stored by #268 is no longer read.
    # #386: whether Smart Citizen runs "Scan Logs for Owned Blueprints"
    # automatically on every launch, instead of only on a manual button
    # click. Off by default -- opt-in, since it's an extra background log
    # read on every startup.
    BLUEPRINT_AUTO_SCAN_ON_STARTUP = "blueprints/auto_scan_on_startup"
    # #386 follow-up: whether a startup auto-scan that finds new blueprints
    # shows the manual scan's own summary popup, instead of just a status
    # bar message. Off by default -- the whole point of auto-scan is not
    # interrupting every launch; this is an opt-back-in for anyone who wants
    # the popup anyway. Only affects the "found something new" case; a
    # quiet run (nothing new) never pops anything either way.
    BLUEPRINT_AUTO_SCAN_SHOW_POPUP = "blueprints/auto_scan_show_popup"
    # 4.0.1, both for the card on the Blueprint Tracker tab and both this PC's
    # own (PROFILE_EXCLUDE_KEYS). When a scan last read the logs and how many
    # blueprints it added (JSON: [local ISO time, count]).
    BLUEPRINT_LAST_SCAN = "blueprints/last_scan"
    # Which [Owned] tags each channel's game file was last known to hold (JSON:
    # {channel: [path, size, mtime_ns, owned_items.tags_fingerprint]}). It
    # speaks only for a file that is still exactly that one.
    BLUEPRINT_TAGS_IN_GAME = "blueprints/tags_in_game"
    # #416: which of the starter blueprints every player owns
    # (blueprint_meta.DEFAULT_OWNED_BLUEPRINTS) have been added to the Owned
    # set, by loc key, and whether a log scan finished before the strings had
    # loaded and is waiting to add them (the names come from the loaded
    # strings). JSON: {"seeded": [loc keys], "pending": bool}. Unset or
    # unreadable means none added and nothing waiting. One-shot per item: a
    # starter the user moves back to Available stays there, and one declared
    # in a later release still reaches Owned on that user's next scan. It
    # describes the owned set, so in a settings backup it travels with
    # owned_items (see import_values): restoring an owned set from before 3.0
    # resets it, so the next scan adds the starters to that set.
    DEFAULT_BLUEPRINTS_SEED = "blueprints/default_owned_seed"
    # Smart Sync (#567): the folder the player picked (empty means off), this
    # PC's random machine id, this PC's ledger of owned changes (JSON, see
    # smart_sync.py) and the "updated" time this PC last wrote to its file.
    # All four are this PC's own, so they are in PROFILE_EXCLUDE_KEYS: a
    # settings backup restored on another PC must not bring this PC's id.
    SMART_SYNC_FOLDER = "smart_sync/folder"
    SMART_SYNC_MACHINE_ID = "smart_sync/machine_id"
    SMART_SYNC_LEDGER = "smart_sync/owned_ledger"
    SMART_SYNC_LAST_WRITTEN = "smart_sync/last_written"

    # Smart Citizen Overlay (SCO) switch names on the Overlay tab (3.0.0),
    # named once. A drawer section's switch is SCO_DRAWER_SECTION_PREFIX +
    # its sco_overlay.SECTION_ICONS name, and a watched-target alert's is
    # SCO_ALERT_PREFIX + its sco_overlay.ALERTS name (#523).
    SCO_SCAN_DECODER = "scan_decoder"
    SCO_ALERT_PREFIX = "alert_"
    SCO_DRAWER = "drawer"
    SCO_DRAWER_SECTION_PREFIX = "drawer_"
    SCO_LIVE_BLUEPRINT_WATCH = "live_blueprint_watch"
    # Show item names in the drawer's Crafting tab (Blueprints, Search and
    # Craft) with their Tag Builder tags (4.0.0). Not "drawer_"-prefixed:
    # it is no section.
    SCO_ITEM_TAGS = "item_tags"
    # Option name -> (key, default). On by default, matching how the overlay
    # behaved before the tab existed, except the alerts #523 added: the glow
    # (the one alert there was) and the flash are on, the rest off. The
    # drawer tabs new in 4.0.0 (Item Search, Commodity, Ship, Player, Info)
    # are off too, so a player turns on the ones they want; 3.0.1's tabs
    # stay on (Minerals, and Crafting, which now holds Blueprints and the
    # crafting order as sub-tabs). 3.0.1 never saved the new tabs' keys, so an upgrade
    # gets them off as well. Turning on Enable game telemetry turns on Ship,
    # Player and Info with it (OverlayTab).
    SCO_OPTION_SETTING = {
        SCO_SCAN_DECODER:         ("sco/scan_decoder", True),
        SCO_ALERT_PREFIX + "glow":   ("sco/alert_glow", True),
        SCO_ALERT_PREFIX + "flash":  ("sco/alert_flash", True),
        SCO_ALERT_PREFIX + "color":  ("sco/alert_color", False),
        SCO_ALERT_PREFIX + "bigger": ("sco/alert_bigger", False),
        SCO_ALERT_PREFIX + "sound":  ("sco/alert_sound", False),
        SCO_DRAWER:               ("sco/drawer", True),
        SCO_DRAWER_SECTION_PREFIX + "minerals":   ("sco/drawer_minerals", True),
        SCO_DRAWER_SECTION_PREFIX + "crafting":   ("sco/drawer_crafting", True),
        SCO_DRAWER_SECTION_PREFIX + "finder":     ("sco/drawer_finder", False),
        SCO_DRAWER_SECTION_PREFIX + "commodity":  ("sco/drawer_commodity", False),
        SCO_DRAWER_SECTION_PREFIX + "earnings":   ("sco/drawer_earnings", False),
        # The Layouts tab (#631) is no section and never detaches; its switch
        # starts on, as it was always shown before it had one (#646).
        SCO_DRAWER_SECTION_PREFIX + "layouts":    ("sco/drawer_layouts", True),
        # The Settings tab (5.0.0) is no section either.
        SCO_DRAWER_SECTION_PREFIX + "settings":   ("sco/drawer_settings", False),
        SCO_DRAWER_SECTION_PREFIX + "ship":       ("sco/drawer_ship", False),
        # The Controls tab (4.1.0) also needs SCO_GAME_CONTROLS, which turns
        # this one on with it.
        SCO_DRAWER_SECTION_PREFIX + "controls":   ("sco/drawer_controls", False),
        SCO_DRAWER_SECTION_PREFIX + "player":     ("sco/drawer_player", False),
        # The cockpit's pages (4.1.0, sco_cockpit.PAGES), in place of the three
        # above while SCO_ADVANCED_TELEMETRY is on. All of them until the player
        # switches one off.
        SCO_DRAWER_SECTION_PREFIX + "flight":     ("sco/drawer_flight", True),
        SCO_DRAWER_SECTION_PREFIX + "mining":     ("sco/drawer_mining", True),
        SCO_DRAWER_SECTION_PREFIX + "salvage":    ("sco/drawer_salvage", True),
        SCO_DRAWER_SECTION_PREFIX + "foot":       ("sco/drawer_foot", True),
        SCO_DRAWER_SECTION_PREFIX + "info":       ("sco/drawer_info", False),
        SCO_DRAWER_SECTION_PREFIX + "notes":      ("sco/drawer_notes", False),
        SCO_ITEM_TAGS:            ("sco/item_tags", True),
        SCO_LIVE_BLUEPRINT_WATCH: ("sco/live_blueprint_watch", True),
    }
    # Read the game's telemetry feed (#636): the Overlay tab's switch, off
    # by default. On, it adds three lines to the user.cfg of each installed
    # channel (user_cfg.set_telemetry_in_installed_channels) and the overlay
    # reads the feed while it runs. It changes files in this PC's game
    # folder, so it is this PC's own, in PROFILE_EXCLUDE_KEYS: Smart Sync
    # never turns it on elsewhere, and a backup only when the player says so
    # (one_pc_settings.py).
    SCO_READ_TELEMETRY = "sco/read_telemetry"
    # Enable tablet tabs on overlay (4.1.0): the drawer has the tablet view's
    # cockpit pages (src/gui/sco_cockpit.py) in place of its Ship, Controls and
    # Player tabs. Off by default, and nothing without SCO_READ_TELEMETRY.
    SCO_ADVANCED_TELEMETRY = "sco/advanced_telemetry"
    # Auto switch on those pages: the drawer goes to the one that fits what the
    # player does. On by default. A tablet keeps its own.
    SCO_FOLLOW_ME = "sco/follow_me"
    # The telemetry passphrase the player pasted on the Overlay tab, for when
    # Star Citizen 5.0 refuses the one in its profile. A key to this PC's
    # game, so never exported or synced.
    SCO_TELEMETRY_PASSPHRASE = "sco/telemetry_passphrase"
    # Show the overlay drawer's tabs on a tablet or phone on the same network
    # (#654): the Overlay tab's switch, off by default. It opens a port on
    # this PC, so it is this PC's own, as SCO_READ_TELEMETRY is.
    SCO_TABLET_VIEW = "sco/tablet_view"
    # Safe Citizen (5.0.0): its tab's switches, by key, with their defaults.
    SAFE_CITIZEN_ON = "safe_citizen/on"
    SAFE_CITIZEN_WATCH = "safe_citizen/watch_interdiction"
    SAFE_CITIZEN_TABLET_STEPS = "safe_citizen/tablet_steps"
    SAFE_CITIZEN_SCREEN_KEYS = "safe_citizen/screen_keys"
    SAFE_CITIZEN_ADVISOR = "safe_citizen/advisor"
    SAFE_CITIZEN_SWITCHES = {
        SAFE_CITIZEN_ON: True,
        SAFE_CITIZEN_WATCH: True,
        SAFE_CITIZEN_TABLET_STEPS: True,
        SAFE_CITIZEN_SCREEN_KEYS: True,
        SAFE_CITIZEN_ADVISOR: True,
    }
    SAFE_CITIZEN_ADVISOR_S = "safe_citizen/advisor_seconds"
    SAFE_CITIZEN_VOICE = "safe_citizen/voice"
    SAFE_CITIZEN_VOLUME = "safe_citizen/volume"
    # Each alert's own: "safe_citizen/alert/<id>/on", ".../repeat", ".../level".
    SAFE_CITIZEN_ALERT_PREFIX = "safe_citizen/alert/"
    SAFE_CITIZEN_SHIELD_STAGES = "safe_citizen/shield_stages"
    SAFE_CITIZEN_HULL_STAGES = "safe_citizen/hull_stages"
    # The box Safe Citizen reads the interdiction warning in, as text, "" for
    # the usual place (interdiction_warning.DEFAULT_WARNING_AREA). Like the
    # scan area it follows this PC's screen, so it is in PROFILE_EXCLUDE_KEYS.
    SAFE_CITIZEN_WARNING_AREA = "safe_citizen/warning_area"
    # Citizen Guard (5.0.0): signs that something other than the player uses
    # the game's telemetry service. Off until the player presses Turn on; each
    # row's own switch then starts on, so Turn on alone turns them all on.
    CITIZEN_GUARD_ON = "citizen_guard/on"
    CITIZEN_GUARD_EXPOSURE = "citizen_guard/exposure"
    CITIZEN_GUARD_CONNECTIONS = "citizen_guard/connections"
    CITIZEN_GUARD_KEY_CHECK = "citizen_guard/key_check"
    CITIZEN_GUARD_IMPOSSIBLE_DEATH = "citizen_guard/impossible_death"
    CITIZEN_GUARD_SAVE_CLIP = "citizen_guard/save_clip"
    CITIZEN_GUARD_SWITCHES = {
        CITIZEN_GUARD_ON: False,
        CITIZEN_GUARD_EXPOSURE: True,
        CITIZEN_GUARD_CONNECTIONS: True,
        CITIZEN_GUARD_KEY_CHECK: True,
        CITIZEN_GUARD_IMPOSSIBLE_DEATH: True,
        CITIZEN_GUARD_SAVE_CLIP: True,
    }
    CITIZEN_GUARD_CLIP_SECONDS = "citizen_guard/clip_seconds"
    CITIZEN_GUARD_CLIP_CHOICES = (15, 30, 60)
    CITIZEN_GUARD_CLIP_DEFAULT = 30
    CITIZEN_GUARD_CLIP_HOTKEY = "citizen_guard/clip_hotkey"
    CITIZEN_GUARD_CLIP_HOTKEY_DEFAULT = "Ctrl+Alt+C"
    # This PC's own, in PROFILE_EXCLUDE_KEYS: the one-time "I understand" box,
    # the programs the player trusted (paths on this PC), the game settings
    # last seen (for the tamper watch) and Keep it on for Actions.
    CITIZEN_GUARD_UNDERSTOOD = "citizen_guard/understood"
    CITIZEN_GUARD_TRUSTED = "citizen_guard/trusted"
    CITIZEN_GUARD_SEEN = "citizen_guard/seen_settings"
    CITIZEN_GUARD_ACTIONS_KEPT = "citizen_guard/actions_kept"

    # Enable game controls (4.1.0): the drawer's Controls tab, whose presses go
    # to the game (src/utils/game_controls.py). Off by default, and this PC's
    # own, in PROFILE_EXCLUDE_KEYS: Smart Sync never lets another PC send its
    # game anything, and a backup only when the player says so.
    SCO_GAME_CONTROLS = "sco/game_controls"
    # Enable game controls on the tablet view: on its pages too, for anyone on
    # the network. Off by default and this PC's own as well, and nothing without
    # SCO_GAME_CONTROLS.
    SCO_TABLET_CONTROLS = "sco/tablet_controls"
    # Where the SCO drawer sits: "<top|middle|bottom>_<left|center|right>",
    # every combination but the screen centre.
    SCO_DRAWER_POSITION = "sco/drawer_position"
    SCO_DRAWER_POSITIONS = (
        "top_left", "top_center", "top_right",
        "middle_left", "middle_right",
        "bottom_left", "bottom_center", "bottom_right",
    )
    SCO_DRAWER_POSITION_DEFAULT = "middle_right"
    # The key combination that opens and closes the SCO drawer from the game
    # (#523), as QKeySequence portable text ("Ctrl+Shift+O"); empty for none.
    SCO_DRAWER_HOTKEY = "sco/drawer_hotkey"
    # How big the signature label's text is (#523).
    SCO_LABEL_SIZE = "sco/label_size"
    SCO_LABEL_SIZES = ("small", "medium", "large", "extra_large")
    SCO_LABEL_SIZE_DEFAULT = "medium"
    # Where the scan decoder's result shows (#746): "hud", the label under
    # the signature, "tab", the drawer's Minerals tab, for a player who keeps
    # that one on another monitor, or "both".
    SCO_RESULT_PLACE = "sco/result_place"
    SCO_RESULT_PLACE_HUD = "hud"
    SCO_RESULT_PLACE_TAB = "tab"
    SCO_RESULT_PLACES = (SCO_RESULT_PLACE_HUD, SCO_RESULT_PLACE_TAB, "both")
    SCO_RESULT_PLACE_DEFAULT = SCO_RESULT_PLACE_HUD
    # The overlay's own theme (#715): one of sco_themes.THEME_CHOICES, Same
    # as app by default; Follow my ship (the maker of the ship the player
    # sits in, from the game telemetry); and the theme when not in a ship
    # (sco_themes.NOT_IN_SHIP_CHOICES, the overlay theme by default).
    SCO_THEME = "sco/theme"
    SCO_THEME_FOLLOW_SHIP = "sco/theme_follow_ship"
    SCO_THEME_NOT_IN_SHIP = "sco/theme_not_in_ship"
    # Scale tabs with window size when undocked (4.1.0): a drawer tab in a window
    # of its own, or on a tablet, grows to fill it (src/gui/sco_scale.py).
    SCO_SCALE_WITH_WINDOW = "sco/scale_with_window"
    # How solid the overlay panels' background is, in percent (#634): the
    # drawer and its detached tabs on the game's screen. Text, icons and outlines stay solid. 70 is close to the fixed
    # look before the slider (sco_overlay.DRAWER_ALPHA, 184 of 255).
    SCO_PANEL_OPACITY = "sco/panel_opacity"
    SCO_PANEL_OPACITY_MIN = 0
    SCO_PANEL_OPACITY_MAX = 100
    SCO_PANEL_OPACITY_STEP = 5
    SCO_PANEL_OPACITY_DEFAULT = 70
    # How large the docked drawer opens (5.0.0): its height in percent of the
    # screen's, and its panel's width in px before Windows' scaling. One at the
    # top or bottom center lies over the middle of the view, so it keeps a height
    # of its own.
    SCO_DRAWER_HEIGHT = "sco/drawer_height"
    SCO_DRAWER_HEIGHT_CENTER = "sco/drawer_height_center"
    SCO_DRAWER_HEIGHT_MIN, SCO_DRAWER_HEIGHT_MAX, SCO_DRAWER_HEIGHT_STEP = 25, 100, 5
    SCO_DRAWER_HEIGHT_DEFAULT, SCO_DRAWER_HEIGHT_CENTER_DEFAULT = 70, 50
    SCO_DRAWER_WIDTH = "sco/drawer_width"
    SCO_DRAWER_WIDTH_MIN, SCO_DRAWER_WIDTH_MAX, SCO_DRAWER_WIDTH_STEP = 280, 680, 20
    SCO_DRAWER_WIDTH_DEFAULT = 340
    # The least width each UI language's texts fit in, on every tab and in every
    # theme (tests/test_sco_drawer_size.py). One that is not here needs the width
    # the drawer comes with, which every language has to fit.
    SCO_DRAWER_LEAST_WIDTHS = {
        "english": 280, "chinese": 280, "chinese_traditional": 280, "korean": 280,
        "french": 300, "german": 300, "portuguese_br": 300, "turkish": 320, "russian": 320,
    }
    # Landscape (5.0.0, #780): a drawer docked along the top or the bottom, the
    # corners included, opens wide and low, each tab laid out for that
    # (src/gui/sco_landscape.py), at a height and a width of its own. It is off
    # until the player ticks it.
    SCO_LANDSCAPE, SCO_LANDSCAPE_DEFAULT = "sco/landscape", False
    SCO_LANDSCAPE_HEIGHT = "sco/landscape_height"
    SCO_LANDSCAPE_HEIGHT_MIN, SCO_LANDSCAPE_HEIGHT_DEFAULT = 10, 25
    SCO_LANDSCAPE_WIDTH = "sco/landscape_width"
    SCO_LANDSCAPE_WIDTH_MIN, SCO_LANDSCAPE_WIDTH_MAX = 720, 1800
    SCO_LANDSCAPE_WIDTH_DEFAULT = 960
    # What the "Play sound" alert plays: Smart Citizen's own chime
    # ("default"), a voice shipped in assets/sounds (sco_overlay.VOICE_ALERT_SOUNDS)
    # or a Windows sound (sco_overlay.WINDOWS_ALERT_SOUNDS).
    SCO_ALERT_SOUND = "sco/alert_sound_choice"
    SCO_ALERT_SOUNDS = ("default",
                        "voice_us_female", "voice_us_male", "voice_uk_female",
                        "voice_uk_male", "voice_aus_female", "voice_aus_male", "voice_ire_female",
                        "voice_ire_male", "voice_nigeria_female", "voice_nigeria_male",
                        "asterisk", "exclamation", "critical_stop",
                        "default_beep", "notification")
    SCO_ALERT_SOUND_DEFAULT = "default"
    # Ores ticked in the SCO drawer's Minerals section, and salvage (#523): a
    # decoded scan of one sets off the label's alerts. JSON list of
    # ORE_SIGNATURES keys and "salvage".
    SCO_WATCHED_MINERALS = "sco/watched_minerals"
    # The SCO drawer's crafting order (4.0.0): a JSON list of
    # crafting_order.OrderLine dicts. User data, like owned_items, so a
    # backup's "unset" never empties it (PROFILE_DEFAULT_EXCLUDE_KEYS).
    SCO_ORDER = "sco/order"
    # The SCO drawer's Notes (5.0.0): a JSON list, the newest first, of each note's text
    # and when its timer was started. User data too, in a backup but never in Smart Sync,
    # which keeps the newest whole list: a note written on another PC meanwhile would be
    # gone.
    SCO_NOTES = "sco/notes"
    # How the Order tab shows ore volumes: "cscu" (as in game) or "scu".
    SCO_ORDER_VOLUME = "sco/order_volume"
    SCO_ORDER_VOLUMES = ("cscu", "scu")
    SCO_ORDER_VOLUME_DEFAULT = "cscu"
    # How the Item Finder orders an item's shops (#652): "cheapest" (by
    # system, cheapest first) or "nearest" (by distance from the player).
    SCO_FINDER_SORT = "sco/finder_sort"
    SCO_FINDER_SORTS = ("cheapest", "nearest")
    SCO_FINDER_SORT_DEFAULT = "cheapest"
    # The Order tab's "Owned only" search filter (off: every blueprint).
    SCO_ORDER_OWNED_ONLY = "sco/order_owned_only"
    # The Order tab's quality sliders stop at each ore's tier qualities (on)
    # or take any quality (off, for ores mixed to a quality in between).
    SCO_ORDER_QUALITY_STEPS = "sco/order_quality_steps"
    # The SCO Commodity tab's choices (#630), one JSON object: the commodity
    # searched, where the player is, their ship and wallet, the hold switch,
    # the filters and the sort. User data, like the order.
    SCO_COMMODITY = "sco/commodity"
    # The SCO Minerals > Resolver sub-tab's choices (5.0.0), one JSON object: the
    # rock typed in, the gadget, the ship picked, whether active modules count
    # as on, and each ship's own loadout. User data, like the order.
    SCO_MINING = "sco/mining"
    # The Earnings tab (5.0.0): start a session at login, off by default, count
    # the missions finished, on, and show the net per hour, off. The session itself (JSON,
    # earnings.EarningsTracker.dump) is what this PC saw of one evening's play,
    # so it is in PROFILE_EXCLUDE_KEYS.
    SCO_EARNINGS_AUTO_START = "sco/earnings_auto_start"
    SCO_EARNINGS_MISSIONS = "sco/earnings_missions"
    SCO_EARNINGS_NET_PER_HOUR = "sco/earnings_net_per_hour"
    SCO_EARNINGS_SESSION = "sco/earnings_session"
    # The Battlestations account link (5.0.0): the app token, encrypted for this
    # Windows account (battlestations.protect), and the player's name there.
    # Both are this PC's own (PROFILE_EXCLUDE_KEYS, SMART_SYNC_LOCAL_KEYS): a
    # backup or Smart Sync never carries the token to another PC.
    BATTLESTATIONS_TOKEN = "battlestations/token"
    BATTLESTATIONS_NAME = "battlestations/name"
    # Detached drawer tabs (#631): which sections are out in windows of their
    # own and where (JSON, sco_layouts.DetachedTabs), the named layouts saved
    # from that (JSON list, sco_layouts.TabLayout), and the screen ("" for the
    # game's) and arrangement the Arrange buttons use. Rects and screen names
    # are this PC's, so all four are in PROFILE_EXCLUDE_KEYS: Smart Sync never
    # takes them to another PC, and a backup only when the player says so.
    SCO_DETACHED_TABS = "sco/detached_tabs"
    SCO_TAB_LAYOUTS = "sco/tab_layouts"
    SCO_ARRANGE_SCREEN = "sco/arrange_screen"
    SCO_ARRANGE_MODE = "sco/arrange_mode"
    SCO_ARRANGE_MODES = ("tile", "column")
    SCO_ARRANGE_MODE_DEFAULT = "tile"
    # The screen the drawer docks to (5.0.0, #680), as
    # window_placement.monitor_record in JSON, "" for the game's. A monitor is
    # this PC's too, so it is in PROFILE_EXCLUDE_KEYS.
    SCO_DRAWER_SCREEN = "sco/drawer_screen"
    # The box the player put round the scan number (4.0.1, sco_scan_area), as
    # text, "" for the usual place. It follows this PC's screen and the field
    # of view its game is set to, so it is in PROFILE_EXCLUDE_KEYS too.
    SCO_SCAN_AREA = "sco/scan_area"
    # What starts the overlay (4.0.1): the player, Smart Citizen opening, or
    # Star Citizen starting (which also stops it when the game closes).
    SCO_START_MODE = "sco/start_mode"
    SCO_START_MANUAL = "manual"
    SCO_START_WITH_APP = "app"
    SCO_START_WITH_GAME = "game"
    SCO_START_MODES = (SCO_START_MANUAL, SCO_START_WITH_APP, SCO_START_WITH_GAME)
    # The readings hidden on the drawer's Ship, Player and Info tabs (4.0.0):
    # sco_telemetry.reading_id()s, comma-separated. Empty shows everything,
    # so a reading added later shows until the player hides it.
    SCO_HIDDEN_READINGS = "sco/hidden_readings"

    # Set at Import Settings time so the NEXT launch can prompt "your imported
    # settings need enhancements regenerated + applied" once the app is fully
    # up (the import itself ends in a restart, so the freshly-imported
    # settings are what the pipeline reads). Cleared as soon as the prompt is
    # shown — one-shot, never lingers.
    POST_IMPORT_APPLY_PENDING = "post_import/apply_pending"

    # Keys that never travel in an Export Settings backup: the data-root and
    # cache overrides (pointing them at a drive that doesn't exist on the
    # target machine would strand every path derived from them), window
    # placement (QByteArray, monitor-specific), and legacy path keys. Keys
    # starting with "_" (one-shot migration markers) are excluded by rule in
    # is_profile_excluded_key, as are local (non-URL) data_sources/*/path
    # values. The same filter runs on export AND import — defense in depth
    # against hand-edited or older backup files.
    #
    # Some of them come back all the same, in a file of their own in the zip
    # and only once the player has said so (src/utils/one_pc_settings.py, #747).
    #
    # NOT excluded (deliberately): sc_install_root / game_install_path. The
    # Star Citizen folder is the single most tedious thing to re-pick, and
    # for the common restore (same PC, fresh portable unzip) it's already
    # correct. It's validated on import by reconcile_imported_install_path()
    # — kept when the folder really exists here, dropped in favour of
    # auto-detection when it doesn't — so a backup from another machine
    # can't strand the user on a dead path.
    PROFILE_EXCLUDE_KEYS = frozenset({
        "user_data_dir",
        "UserDataDir",
        "cache_dir",
        "pending_cache_cleanup",
        "pending_data_move_from",
        "window_geometry",
        "window_state",
        "window_screen",
        SCO_READ_TELEMETRY,
        SCO_TABLET_VIEW,
        SCO_GAME_CONTROLS,
        SCO_TABLET_CONTROLS,
        SCO_TELEMETRY_PASSPHRASE,
        SCO_DETACHED_TABS,
        SCO_TAB_LAYOUTS,
        SCO_ARRANGE_SCREEN,
        SCO_ARRANGE_MODE,
        SCO_DRAWER_SCREEN,
        SCO_SCAN_AREA,
        SAFE_CITIZEN_WARNING_AREA,
        SCO_EARNINGS_SESSION,
        CITIZEN_GUARD_UNDERSTOOD,
        CITIZEN_GUARD_TRUSTED,
        CITIZEN_GUARD_SEEN,
        CITIZEN_GUARD_ACTIONS_KEPT,
        BATTLESTATIONS_TOKEN,
        BATTLESTATIONS_NAME,
        # Column widths are machine-local for the same reason window geometry
        # is: they are measured against one screen. Exported and adopted
        # verbatim, a wide-monitor layout arrives on a laptop with columns
        # running off the edge. So an import asks first (one_pc_settings.py).
        "string_column_widths",
        "string_editor_split",
        "string_editor_name_width",
        "base_global_path",
        "vehicles_path",
        "last_overrides_path",
        BLUEPRINT_LAST_SCAN,
        BLUEPRINT_TAGS_IN_GAME,
        POST_IMPORT_APPLY_PENDING,
        SMART_SYNC_FOLDER,
        SMART_SYNC_MACHINE_ID,
        SMART_SYNC_LEDGER,
        SMART_SYNC_LAST_WRITTEN,
    })

    # Keys that have a default but are deliberately NOT materialised into a
    # backup by profile_default_values() (#383). These are per-machine state
    # or user *data*, not preferences, so writing their "unset" default into
    # every export would make an import destructive rather than restorative:
    #   - the install paths: an empty value clears a working path and forces
    #     re-detection, which can silently land on a different install (#370).
    #   - owned_items: the player's blueprint collection. Rebuilt by a log
    #     scan, but wiping it from a settings restore is real data loss.
    #   - the blueprint log watermark: scan position, per-channel, and
    #     resetting it only forces a slow full re-scan.
    #   - the test-plan keys: tester identity and per-run progress.
    #   - tutorial_completed_version and whats_new_seen_version: per-install
    #     first-run state.
    #   - tray_notice_shown: the same kind of state, for the one-time "still
    #     running" notice on the first trip to the tray.
    #   - the starter-blueprint seed marker (#416): it describes the owned
    #     set, so it is exported only when stored, the same way owned_items
    #     is, and import_values takes it from a backup only together with
    #     owned_items.
    # Keys already in PROFILE_EXCLUDE_KEYS never reach this stage at all.
    PROFILE_DEFAULT_EXCLUDE_KEYS = frozenset({
        "sc_install_root",
        "game_install_path",
        "owned_items",
        SCO_ORDER,
        SCO_NOTES,
        SCO_COMMODITY,
        SCO_MINING,
        DEFAULT_BLUEPRINTS_SEED,
        "tutorial_completed_version",
        WHATS_NEW_SEEN_VERSION,
        EULA_ACCEPTED_VERSION,
        TRAY_NOTICE_SHOWN,
        "test_plan/checks",
        "test_plan/tester_name",
        "test_plan/webhook_url",
        "test_plan/item_notes",
    })
    # Prefixes of the same, for per-channel keys whose full name is dynamic.
    PROFILE_DEFAULT_EXCLUDE_PREFIXES = ("blueprint_log_watermark",)

    # reconcile_imported_install_path() outcomes.
    INSTALL_PATH_RESTORED = "restored"     # backup's path is valid here
    INSTALL_PATH_REDETECTED = "redetected"  # backup's path was bad; found another
    INSTALL_PATH_NONE = "none"             # nothing resolved on this machine

    # Settings keys - Data sources (new)
    # Prefix: data_sources/{source_name}/
    DATA_SOURCES_PREFIX = "data_sources"
    MERGE_HIERARCHY = "merge_hierarchy"
    SOURCE_AUTO_UPDATE_PREFIX = "source_auto_update"

    # Available data sources
    SOURCE_GLOBAL = "global"
    SOURCE_CONTRACTS = "contracts"
    SOURCE_COMPONENTS = "components"
    SOURCE_SHIPS = "ships"
    SOURCE_COMMODITIES = "commodities"
    SOURCE_GEAR = "gear"
    SOURCE_USER = "user"
    AVAILABLE_SOURCES = [SOURCE_GLOBAL, SOURCE_USER]
    # Synthetic, runtime-only source that load_sources_from_settings() injects
    # when any enhancement category is enabled. Never a registry entry, so
    # deliberately not in AVAILABLE_SOURCES.
    SOURCE_ENHANCEMENTS = "enhancements"

    # Backend override hook — kept None by default so production stays on
    # QSettings (registry mode). PR-B in the standalone-build series sets
    # this to a JsonSettings instance during portable-mode startup. Tests
    # can also assign it to swap in a JsonSettings backed by a tmp_path
    # for hermetic settings testing without touching the real registry.
    _backend: object | None = None

    @staticmethod
    def settings():
        """Return the active settings backend.

        Defaults to a per-call QSettings(ORG_NAME, APP_NAME) — same
        behavior as before. When `_backend` is set (PR-B portable mode
        or test injection), returns that backend instead. Both paths
        expose the same minimal API: ``value(key, default, type=...)``,
        ``setValue(key, value)``, ``remove(key)``, ``sync()``.
        """
        if AppSettings._backend is not None:
            return AppSettings._backend
        return QSettings(AppSettings.ORG_NAME, AppSettings.APP_NAME)

    @staticmethod
    def get_enhancements_enabled() -> bool:
        """Check whether enhancements are enabled (default: True)."""
        return AppSettings.settings().value(AppSettings.ENHANCEMENTS_ENABLED, True, type=bool)

    @staticmethod
    def set_enhancements_enabled(enabled: bool) -> None:
        """Enable or disable enhancements."""
        AppSettings.settings().setValue(AppSettings.ENHANCEMENTS_ENABLED, enabled)

    @staticmethod
    def get_include_new_lines() -> bool:
        """Check whether discovered items (status 'New') are included in apply output."""
        return AppSettings.settings().value(AppSettings.INCLUDE_NEW_LINES, False, type=bool)

    @staticmethod
    def set_include_new_lines(enabled: bool) -> None:
        """Include or exclude discovered items from apply output."""
        AppSettings.settings().setValue(AppSettings.INCLUDE_NEW_LINES, enabled)

    @staticmethod
    def get_onedrive_warning_dismissed() -> bool:
        """Whether the user dismissed the OneDrive data-root warning (#172)."""
        return AppSettings.settings().value(
            AppSettings.ONEDRIVE_WARNING_DISMISSED, False, type=bool
        )

    @staticmethod
    def set_onedrive_warning_dismissed(dismissed: bool) -> None:
        """Persist 'don't warn me again' for the OneDrive data-root warning."""
        AppSettings.settings().setValue(
            AppSettings.ONEDRIVE_WARNING_DISMISSED, dismissed
        )

    @staticmethod
    def get_enhancement_category_enabled(key: str) -> bool:
        """Check if a specific enhancement category is enabled (default: True)."""
        return AppSettings.settings().value(
            f"enhancements/categories/{key}/enabled", True, type=bool)

    @staticmethod
    def set_enhancement_category_enabled(key: str, enabled: bool) -> None:
        """Enable or disable a specific enhancement category."""
        AppSettings.settings().setValue(
            f"enhancements/categories/{key}/enabled", enabled)

    @staticmethod
    def get_enabled_enhancement_categories() -> set[str]:
        """Return the set of enabled enhancement file keys (expanding grouped categories)."""
        result = set()
        for checkbox_key, file_keys in AppSettings.ENHANCEMENT_CATEGORY_FILES.items():
            if AppSettings.get_enhancement_category_enabled(checkbox_key):
                result.update(file_keys)
        return result

    @staticmethod
    def get_theme() -> str:
        """Get UI theme name ('light' or 'dark')."""
        from src.gui.theme import DEFAULT_THEME, AVAILABLE_THEMES
        value = AppSettings.settings().value(AppSettings.THEME, DEFAULT_THEME)
        return value if value in AVAILABLE_THEMES else DEFAULT_THEME

    @staticmethod
    def set_theme(theme: str) -> None:
        """Persist UI theme name."""
        AppSettings.settings().setValue(AppSettings.THEME, theme)

    @staticmethod
    def get_ui_mode() -> str:
        """Return the UI mode: 'simple' or 'advanced' (#180).

        Defaults to 'simple' for fresh installs (the installer may have
        already written the user's choice). Any unrecognized stored value
        coerces back to 'simple'.
        """
        value = AppSettings.settings().value(
            AppSettings.UI_MODE, AppSettings.UI_MODE_SIMPLE
        )
        return (
            value
            if value in (AppSettings.UI_MODE_SIMPLE, AppSettings.UI_MODE_ADVANCED)
            else AppSettings.UI_MODE_SIMPLE
        )

    @staticmethod
    def set_ui_mode(mode: str) -> None:
        """Persist the UI mode. Unknown values fall back to 'simple'."""
        if mode not in (AppSettings.UI_MODE_SIMPLE, AppSettings.UI_MODE_ADVANCED):
            mode = AppSettings.UI_MODE_SIMPLE
        AppSettings.settings().setValue(AppSettings.UI_MODE, mode)

    @staticmethod
    def get_font_size() -> str:
        """Return the UI font size: 'small', 'medium' (default) or 'large'.
        Any unrecognized stored value coerces back to 'medium'."""
        value = AppSettings.settings().value(
            AppSettings.FONT_SIZE, AppSettings.FONT_SIZE_MEDIUM
        )
        return value if value in AppSettings.FONT_SIZES else AppSettings.FONT_SIZE_MEDIUM

    @staticmethod
    def set_font_size(size: str) -> None:
        """Persist the UI font size. Unknown values fall back to 'medium'."""
        if size not in AppSettings.FONT_SIZES:
            size = AppSettings.FONT_SIZE_MEDIUM
        AppSettings.settings().setValue(AppSettings.FONT_SIZE, size)

    @staticmethod
    def get_selected_language() -> str:
        """Return the active language name (default: 'english')."""
        return AppSettings.settings().value(
            AppSettings.SELECTED_LANGUAGE, AppSettings.DEFAULT_LANGUAGE
        )

    @staticmethod
    def set_selected_language(language: str) -> None:
        """Persist the active language name."""
        AppSettings.settings().setValue(AppSettings.SELECTED_LANGUAGE, language)

    @staticmethod
    def get_sc_language_id(language: str | None = None) -> str:
        """Map our internal language folder name to the SC language identifier.

        Star Citizen uses identifiers like ``portuguese_(brazil)`` in both its
        Localization directory paths and ``g_language`` in user.cfg.  Our folder
        names (e.g. ``portuguese_br``) are shorter for filesystem convenience.
        Falls back to the raw name if no mapping entry exists.
        """
        if language is None:
            language = AppSettings.get_selected_language()
        return SC_LANGUAGE_IDS.get(language, language)

    @staticmethod
    def get_languages_dir() -> "Path":
        """Return the bundled languages/ directory (dev or PyInstaller-frozen)."""
        from src.utils.resource_path import get_resource_path
        return Path(get_resource_path("languages"))

    @staticmethod
    def get_available_languages() -> list:
        """Return sorted language names that are usable in the UI.

        A folder under languages/ is offered only if it ships a non-empty
        ui.json (at least one translated string); DEFAULT_LANGUAGE (English,
        the base) is always included. This hides stub languages whose ui.json
        exists but carries no translations: selecting one would render the
        whole UI in English and read as broken. The untranslated Spanish
        placeholder is the motivating case.
        """
        lang_dir = AppSettings.get_languages_dir()
        if not lang_dir.exists():
            return [AppSettings.DEFAULT_LANGUAGE]
        names = []
        for d in sorted(lang_dir.iterdir()):
            if not d.is_dir():
                continue
            if (d.name == AppSettings.DEFAULT_LANGUAGE
                    or AppSettings._ui_json_has_translations(d / "ui.json")):
                names.append(d.name)
        if AppSettings.DEFAULT_LANGUAGE not in names:
            names.append(AppSettings.DEFAULT_LANGUAGE)
        return sorted(names) if names else [AppSettings.DEFAULT_LANGUAGE]

    @staticmethod
    def _ui_json_has_translations(ui_json_path) -> bool:
        """True if *ui_json_path* exists and holds at least one translation
        string. The ``_comment`` metadata field is ignored at every level, so
        a stub file carrying only a comment counts as empty. Used to keep
        untranslated languages out of the selector."""
        import json
        try:
            if not ui_json_path.exists():
                return False
            with ui_json_path.open(encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return False

        def _leaf_count(node) -> int:
            if isinstance(node, dict):
                return sum(_leaf_count(v) for k, v in node.items() if k != "_comment")
            return 1

        return isinstance(data, dict) and _leaf_count(data) > 0

    @staticmethod
    def get_language_global_ini_path(language: str | None = None) -> "Path | None":
        """Return path to languages/<lang>/global.ini, or None if absent."""
        if language is None:
            language = AppSettings.get_selected_language()
        path = AppSettings.get_languages_dir() / language / "global.ini"
        return path if path.exists() else None

    @staticmethod
    def get_localized_doc_path(filename: str, language: "str | None" = None) -> "Path":
        """Resolve an in-app document (HELP.md / ABOUT.md / LEGAL.md) for *language*.

        Non-English languages may ship a translated copy at
        ``languages/<lang>/<filename>``; English (and any language without a
        translated copy) falls back to the bundled ``docs/<filename>``.
        """
        from src.utils.resource_path import get_resource_path
        if language is None:
            language = AppSettings.get_selected_language()
        if language != AppSettings.DEFAULT_LANGUAGE:
            candidate = AppSettings.get_languages_dir() / language / filename
            if candidate.exists():
                return candidate
        return Path(get_resource_path(f"docs/{filename}"))

    @staticmethod
    def get_language_languages_ini_path(language: str | None = None) -> "Path | None":
        """Return path to languages/<lang>/languages.ini, or None if absent."""
        if language is None:
            language = AppSettings.get_selected_language()
        path = AppSettings.get_languages_dir() / language / "languages.ini"
        return path if path.exists() else None

    @staticmethod
    def get_languages_ini_dest_path() -> "Path":
        """Return the game-side destination for languages.ini: {channel}/data/languages.ini."""
        channel_path = AppSettings.get_channel_install_path()
        if channel_path:
            return Path(channel_path) / "data" / "languages.ini"
        game_path = Path(AppSettings.get_game_install_path())
        if game_path.name.upper() in {c.upper() for c in AppSettings.AVAILABLE_CHANNELS}:
            return game_path / "data" / "languages.ini"
        return game_path / AppSettings.get_active_channel() / "data" / "languages.ini"

    @staticmethod
    def get_favorite_prefix() -> str:
        """Get the character prepended to favorited ship names (default '*')."""
        return AppSettings.settings().value(
            AppSettings.FAVORITE_PREFIX, AppSettings.DEFAULT_FAVORITE_PREFIX
        )

    @staticmethod
    def set_favorite_prefix(prefix: str) -> None:
        """Set the character prepended to favorited ship names."""
        AppSettings.settings().setValue(AppSettings.FAVORITE_PREFIX, prefix)

    # ── Test Plan panel (#144) ───────────────────────────────────────────────
    @staticmethod
    def get_test_plan_checks() -> set:
        """Return the tester's checked item keys, or empty if the plan changed.

        Stored with the plan hash it was saved against; when TEST_SECTIONS
        changes the hash no longer matches and the stale marks are dropped.
        """
        from src.utils.test_plan import plan_hash
        raw = AppSettings.settings().value(AppSettings.TEST_PLAN_CHECKS, "")
        if not raw:
            return set()
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return set()
        if data.get("hash") != plan_hash():
            return set()
        return set(data.get("checked", []))

    @staticmethod
    def set_test_plan_checks(checked) -> None:
        """Persist the tester's checked item keys against the current plan hash."""
        from src.utils.test_plan import plan_hash
        payload = json.dumps({"hash": plan_hash(), "checked": sorted(checked)})
        AppSettings.settings().setValue(AppSettings.TEST_PLAN_CHECKS, payload)

    @staticmethod
    def get_test_plan_item_notes() -> dict:
        """Return the tester's note per item key, or empty if the plan changed.

        Kept against the plan hash like the check-marks, so a note never ends
        up on a different item after TEST_SECTIONS changes.
        """
        from src.utils.test_plan import plan_hash
        raw = AppSettings.settings().value(AppSettings.TEST_PLAN_ITEM_NOTES, "")
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return {}
        if not isinstance(data, dict) or data.get("hash") != plan_hash():
            return {}
        notes = data.get("notes", {})
        if not isinstance(notes, dict):
            return {}
        return {str(k): str(v) for k, v in notes.items() if str(v).strip()}

    @staticmethod
    def set_test_plan_item_notes(notes: dict) -> None:
        """Persist the tester's per-item notes against the current plan hash."""
        from src.utils.test_plan import plan_hash
        kept = {k: v for k, v in notes.items() if v.strip()}
        payload = json.dumps({"hash": plan_hash(), "notes": kept}, sort_keys=True)
        AppSettings.settings().setValue(AppSettings.TEST_PLAN_ITEM_NOTES, payload)

    @staticmethod
    def get_tester_name() -> str:
        return AppSettings.settings().value(AppSettings.TEST_PLAN_TESTER, "")

    @staticmethod
    def set_tester_name(name: str) -> None:
        AppSettings.settings().setValue(AppSettings.TEST_PLAN_TESTER, name)

    @staticmethod
    def get_test_webhook_url() -> str:
        """Resolve the test-report Discord webhook: stored override, then env.

        Returns "" when neither is set; the panel disables Submit in that case
        and falls back to Copy Report. No webhook URL is ever bundled.
        """
        stored = AppSettings.settings().value(AppSettings.TEST_WEBHOOK_URL, "")
        return (stored or os.environ.get(AppSettings.TEST_WEBHOOK_ENV, "")).strip()

    @staticmethod
    def set_test_webhook_url(url: str) -> None:
        AppSettings.settings().setValue(AppSettings.TEST_WEBHOOK_URL, url)

    @staticmethod
    def get_rep_xp_label() -> str:
        """Label shown on single-tier mission XP lines (default 'Rep')."""
        return AppSettings.settings().value(AppSettings.REP_XP_LABEL, AppSettings.DEFAULT_REP_XP_LABEL)

    @staticmethod
    def set_rep_xp_label(label: str) -> None:
        AppSettings.settings().setValue(AppSettings.REP_XP_LABEL, label)

    @staticmethod
    def get_mission_headers() -> dict[str, str]:
        s = AppSettings.settings()
        d = AppSettings.MISSION_HEADER_DEFAULTS
        return {
            name: s.value(key, d[name])
            for name, key in AppSettings._MISSION_HEADER_SETTING.items()
        }

    @staticmethod
    def set_mission_header(key: str, value: str) -> None:
        setting = AppSettings._MISSION_HEADER_SETTING.get(key)
        if setting:
            AppSettings.settings().setValue(setting, value)

    @staticmethod
    def get_mission_header_em_tag() -> str:
        tag = AppSettings.settings().value(
            AppSettings.MISSION_HEADER_EM_TAG, AppSettings.DEFAULT_MISSION_HEADER_EM_TAG
        )
        # Coerce a stored EM1/EM2 (removed in 1.5.0; never rendered in-game)
        # back to the default so generated output never carries a dead tag.
        if tag not in AppSettings.MISSION_HEADER_EM_TAGS:
            return AppSettings.DEFAULT_MISSION_HEADER_EM_TAG
        return tag

    @staticmethod
    def set_mission_header_em_tag(tag: str) -> None:
        AppSettings.settings().setValue(AppSettings.MISSION_HEADER_EM_TAG, tag)

    @staticmethod
    def migrate_route_toggle_to_mission_titles() -> None:
        """One-time (2.1): carry the retired #166 ``route`` mission-detail toggle
        into the new mission_titles tag config. Only acts when the user had route
        explicitly OFF and hasn't configured the new tab yet — so a deliberate
        opt-out survives the move and nobody is silently flipped back on."""
        s = AppSettings.settings()
        marker = "mission_field/route_migrated"
        if s.value(marker, False, type=bool):
            return
        old = s.value("mission_field/route", None)
        was_off = old is not None and str(old).strip().lower() in ("false", "0")
        already = s.value("tag_builder/mission_titles/config", "", type=str)
        if was_off and not already:
            from src.utils.tag_builder import default_config
            cfg = default_config("mission_titles")
            for e in cfg.elements:
                if e.kind == "route":
                    e.enabled = False
            AppSettings.set_tag_config("mission_titles", cfg)
        s.setValue(marker, True)
        s.sync()

    @staticmethod
    def migrate_mission_titles_location_detail() -> None:
        """One-time (2.1.1, #200): flip a saved mission_titles config from the
        2.1.0-seeded ``location_detail: "name"`` to ``"address"``. The short
        ``|name`` modifier fails to resolve for some mission instances in-game
        (raw "Locationname" text in the title); ``|Address`` is what mission
        bodies themselves use and always resolves. 2.1.0 seeded "name" as the
        default, so a saved "name" was never a deliberate choice. Marker-gated:
        a user who picks Name afterward isn't re-flipped."""
        s = AppSettings.settings()
        marker = "tag_builder/mission_titles/location_detail_migrated"
        if s.value(marker, False, type=bool):
            return
        raw = s.value("tag_builder/mission_titles/config", "", type=str)
        if raw:
            try:
                from src.utils.tag_builder import TagConfig
                cfg = TagConfig.from_json(raw)
                if cfg.location_detail == "name":
                    cfg.location_detail = "address"
                    AppSettings.set_tag_config("mission_titles", cfg)
            except Exception:
                # Unreadable blob: leave it, get_tag_config already falls
                # back to the (now address-defaulted) default config.
                pass
        s.setValue(marker, True)
        s.sync()

    @staticmethod
    def get_mission_detail_fields() -> dict:
        """Return {field: enabled} for the mission DETAILS body fields (#121).

        Every field defaults to True, so an unconfigured user gets the full
        body exactly as before. Consumed by the enhancements generator at
        generation time (passed through the worker into its ctx).
        """
        s = AppSettings.settings()
        return {
            field: bool(s.value(reg_key, True, type=bool))
            for field, reg_key in AppSettings._MISSION_FIELD_SETTING.items()
        }

    @staticmethod
    def set_mission_detail_field(field: str, enabled: bool) -> None:
        """Persist one mission-detail field toggle. Unknown keys are ignored."""
        reg_key = AppSettings._MISSION_FIELD_SETTING.get(field)
        if reg_key:
            AppSettings.settings().setValue(reg_key, enabled)

    @staticmethod
    def get_ships_per_type() -> str:
        """How many ships a mission's Ship types lists per type (one of
        ``SHIPS_PER_TYPE_CHOICES``, ``"all"`` for every ship)."""
        return AppSettings._get_choice(AppSettings.SHIPS_PER_TYPE,
                                       AppSettings.SHIPS_PER_TYPE_CHOICES,
                                       AppSettings.SHIPS_PER_TYPE_DEFAULT)

    @staticmethod
    def set_ships_per_type(value: str) -> None:
        AppSettings._set_choice(AppSettings.SHIPS_PER_TYPE, str(value),
                                AppSettings.SHIPS_PER_TYPE_CHOICES,
                                AppSettings.SHIPS_PER_TYPE_DEFAULT)

    @staticmethod
    def get_mission_title_tags() -> dict:
        """Return {field: enabled} for the mission TITLE tags (2.2.0, "General
        Tags"): rep/xp, blueprint, ace, rs, rep_track, bp_complete. Independent of
        get_mission_detail_fields() — see MISSION_TITLE_TAG_KEYS. Every field
        defaults to True (matching prior, unsplit behaviour) except where
        overridden in _MISSION_TITLE_TAG_DEFAULTS (currently just
        "rep_track", off by default — see issue #161)."""
        s = AppSettings.settings()
        return {
            field: bool(s.value(
                reg_key, AppSettings._MISSION_TITLE_TAG_DEFAULTS.get(field, True), type=bool
            ))
            for field, reg_key in AppSettings._MISSION_TITLE_TAG_SETTING.items()
        }

    @staticmethod
    def set_mission_title_tag(field: str, enabled: bool) -> None:
        """Persist one mission-title-tag toggle. Unknown keys are ignored."""
        reg_key = AppSettings._MISSION_TITLE_TAG_SETTING.get(field)
        if reg_key:
            AppSettings.settings().setValue(reg_key, enabled)

    @staticmethod
    def get_mission_title_tag_default(field: str) -> bool:
        """The out-of-the-box value for one mission-title-tag field — True
        unless overridden in _MISSION_TITLE_TAG_DEFAULTS. Lets callers (e.g.
        the Enhancements tab's "Reset to defaults") restore the correct
        per-field default instead of assuming every tag defaults on."""
        return AppSettings._MISSION_TITLE_TAG_DEFAULTS.get(field, True)

    @staticmethod
    def migrate_title_tag_settings() -> None:
        """One-shot (2.2.0): the [BP]/[ACE] title tags used to share a
        toggle with mission-detail-body settings — "blueprint_tag" already
        controlled only the title (just lived in the wrong group);
        "ace" controlled BOTH a body line and the title tag together. The
        new independent "General Tags" toggles need a starting value that
        respects whatever the user had already chosen, so this copies the
        old blueprint_tag/ace values into the new keys once. Reading the old
        key with its own default (True) makes this a safe no-op for anyone
        who never touched those checkboxes — only an explicit prior "off"
        carries forward. After this runs, the two evolve independently."""
        s = AppSettings.settings()
        marker = "mission_title_tag/migrated"
        if s.value(marker, False, type=bool):
            return
        old_bp = s.value("mission_field/blueprint_tag", True, type=bool)
        old_ace = s.value("mission_field/ace", True, type=bool)
        s.setValue(AppSettings._MISSION_TITLE_TAG_SETTING["blueprint"], bool(old_bp))
        s.setValue(AppSettings._MISSION_TITLE_TAG_SETTING["ace"], bool(old_ace))
        s.setValue(marker, True)
        s.sync()

    @staticmethod
    def tag_config_key(category: str) -> str:
        """The settings key of *category*'s Tag Builder config."""
        return f"tag_builder/{category}/config"

    @staticmethod
    def get_tag_config(category: str):
        """Return the user's TagConfig for *category*, or the default if absent/bad.

        Stored as one JSON blob per category under tag_builder/{category}/config
        so the slash-key contract honored by JsonSettings (see test_json_settings)
        doesn't have to round-trip a nested dict.
        """
        # Deferred import — tag_builder lives in src.utils too, and importing it
        # at module load time would create a circular import for callers that
        # do `from src.utils.settings import AppSettings` very early.
        from src.utils.tag_builder import TagConfig, default_config
        raw = AppSettings.settings().value(AppSettings.tag_config_key(category), "", type=str)
        if not raw:
            return default_config(category)
        try:
            cfg = TagConfig.from_json(raw)
        except (ValueError, TypeError) as e:
            import logging
            logging.getLogger(__name__).warning(
                f"Stored tag config for '{category}' is malformed ({e}); falling back to defaults."
            )
            return default_config(category)
        AppSettings._migrate_tag_config_mapping(category, cfg)
        AppSettings._backfill_new_elements(category, cfg)
        # The Armor tab offers no "None (space only)" enclosing (#492, see
        # tag_builder.NO_NONE_ENCLOSING_CATEGORIES); a stored one, from a
        # hand-edited or imported config, reads as Square.
        from src.utils.tag_builder import NO_NONE_ENCLOSING_CATEGORIES
        if category in NO_NONE_ENCLOSING_CATEGORIES and cfg.enclosing == "none":
            cfg.enclosing = "square"
        # 1.5.0: commodities gained a second flag (Collection). A stored
        # single-element config used separator "none" (meaningless when there
        # was only one flag), which post-1.5.0 would mash the two flags into
        # "[CFCollection]". Upgrade that leftover to "pipe" ONCE (marker-gated)
        # so existing users don't regress — but never clamp again, so a user
        # can deliberately choose "none" and have it stick (#97 follow-up).
        if category == "commodities":
            marker = "tag_builder/commodities/sep_migrated"
            if not AppSettings.settings().value(marker, False, type=bool):
                if cfg.separator == "none":
                    cfg.separator = "pipe"
                    AppSettings.settings().setValue(
                        AppSettings.tag_config_key(category), cfg.to_json()
                    )
                AppSettings.settings().setValue(marker, True)
                AppSettings.settings().sync()
        return cfg

    @staticmethod
    def _migrate_tag_config_mapping(category: str, cfg) -> None:
        """Upgrade the mapping dict in *cfg* to the current key vocabulary.

        Early ship-weapon configs stored damage entries under the compact
        generator labels ("Phys", "Distort", "Bio") and a brief experiment
        also kept the long-form duplicates ("Physical", "Distortion",
        "Biochemical") side-by-side. The current mapping keys on the long
        form so users see real English in the variant editor. Rename in
        place when an old key is present without its new counterpart;
        drop the old key if a new-key row already exists.
        """
        if category != "ship_weapons":
            return
        renames = {
            "Phys":    "Physical",
            "Distort": "Distortion",
            "Bio":     "Biochemical",
        }
        mapping = cfg.class_mapping
        for old, new in renames.items():
            if old not in mapping:
                continue
            if new in mapping:
                # Both present — keep the user-friendly new entry and drop
                # the orphan old one.
                del mapping[old]
            else:
                mapping[new] = mapping.pop(old)

    @staticmethod
    def _backfill_new_elements(category: str, cfg) -> None:
        """Insert element kinds added in a newer version that the stored config
        doesn't have yet (e.g. ``type`` added to components in 1.4.2, ``usage``
        added to commodities in 2.1). New elements inherit the default config's
        enabled state (per-category, e.g. commodities' three elements are all
        disabled by default as of #325, while components/missiles/ship_weapons
        default their own elements enabled), and are inserted at their
        canonical position in ``CATEGORY_ELEMENT_KINDS`` (not appended) so an
        element added in the middle of the order — like ``usage`` between ``label`` and
        ``collection`` — renders in the right place for upgraded users too."""
        from src.utils.tag_builder import (
            CATEGORY_ELEMENT_KINDS, DEFAULT_TAG_CONFIGS, DEFAULT_KIND_MAPPINGS,
            ElementSpec,
        )
        expected_kinds = CATEGORY_ELEMENT_KINDS.get(category, ())
        existing_kinds = {e.kind for e in cfg.elements}
        defaults = DEFAULT_TAG_CONFIGS.get(category)
        for pos, kind in enumerate(expected_kinds):
            if kind not in existing_kinds:
                default_spec = None
                if defaults:
                    default_spec = next((e for e in defaults.elements if e.kind == kind), None)
                new_spec = ElementSpec(
                    kind=kind,
                    enabled=default_spec.enabled if default_spec else False,
                    style=default_spec.style if default_spec else "",
                )
                # Insert just after the last already-present element that
                # precedes `kind` in canonical order; falls back to `pos`.
                preceding = {k for k in expected_kinds[:pos]}
                insert_at = 0
                for i, el in enumerate(cfg.elements):
                    if el.kind in preceding:
                        insert_at = i + 1
                cfg.elements.insert(insert_at, new_spec)
            kind_mapping = DEFAULT_KIND_MAPPINGS.get(kind, {})
            for key, val in kind_mapping.items():
                if key not in cfg.class_mapping:
                    cfg.class_mapping[key] = val

    @staticmethod
    def set_tag_config(category: str, config) -> None:
        """Persist *config* (a TagConfig) for *category* as a JSON blob."""
        AppSettings.settings().setValue(
            AppSettings.tag_config_key(category), config.to_json()
        )

    @staticmethod
    def get_all_tag_configs() -> dict:
        """Return TagConfigs for every supported category (defaults fill in)."""
        from src.utils.tag_builder import CATEGORIES
        return {cat: AppSettings.get_tag_config(cat) for cat in CATEGORIES}

    @staticmethod
    def get_tag_annotate_mission_descs() -> bool:
        """Whether component tags, and armor weight tags while Armor > Weight
        is on (#492), are woven into POTENTIAL BLUEPRINTS lists inside
        mission descriptions. Default True (annotation enabled), preserving
        the v1.4.0 behavior. Issue #31 follow-up — when False, the BP-pool
        resolver skips the tag weave entirely and mission bodies render with
        bare names."""
        raw = AppSettings.settings().value(
            AppSettings.TAG_ANNOTATE_MISSION_DESCS, True, type=bool
        )
        # QSettings on registry mode round-trips True via the bool type
        # arg; JsonSettings stores the raw value and we may get None
        # for "never set", which falls through to True by intent.
        if raw is None:
            return True
        return bool(raw)

    @staticmethod
    def set_tag_annotate_mission_descs(enabled: bool) -> None:
        """Persist the mission-desc annotation toggle."""
        AppSettings.settings().setValue(
            AppSettings.TAG_ANNOTATE_MISSION_DESCS, bool(enabled)
        )
        AppSettings.settings().sync()

    @staticmethod
    def get_stats_prepend() -> bool:
        """#153: whether the generated stats block is placed ABOVE the prose
        description (True) instead of appended below it (False, default).
        Applies to ship and component/weapon descriptions; baked at generation
        time, so it takes effect on the next Generate Enhancements run."""
        return bool(AppSettings.settings().value(
            AppSettings.STATS_PREPEND, False, type=bool
        ))

    @staticmethod
    def set_stats_prepend(enabled: bool) -> None:
        """Persist the stats-above-description toggle (#153)."""
        AppSettings.settings().setValue(AppSettings.STATS_PREPEND, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_standardize_earnable_ship_names() -> bool:
        """Whether to apply standardized display names for earnable ships
        (PYX exec-hangar and WIK Wikelo variants). Off by default."""
        return bool(AppSettings.settings().value(
            AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES, False, type=bool
        ))

    @staticmethod
    def set_standardize_earnable_ship_names(enabled: bool) -> None:
        AppSettings.settings().setValue(
            AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES, bool(enabled)
        )
        AppSettings.settings().sync()

    @staticmethod
    def get_rs_ore_name_annotations() -> bool:
        """#331: whether mineable ore display names are annotated with their
        base Resource Signature value (" (RS ####)"). Default on -- see
        RS_ORE_NAME_ANNOTATIONS for why."""
        return bool(AppSettings.settings().value(
            AppSettings.RS_ORE_NAME_ANNOTATIONS, True, type=bool
        ))

    @staticmethod
    def set_rs_ore_name_annotations(enabled: bool) -> None:
        AppSettings.settings().setValue(
            AppSettings.RS_ORE_NAME_ANNOTATIONS, bool(enabled)
        )
        AppSettings.settings().sync()

    @staticmethod
    def get_apply_when_done() -> bool:
        """Whether the Enhancements tab's Generate applies to the game once it
        is done (default True)."""
        return bool(AppSettings.settings().value(AppSettings.APPLY_WHEN_DONE, True, type=bool))

    @staticmethod
    def set_apply_when_done(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.APPLY_WHEN_DONE, bool(enabled))

    @staticmethod
    def get_owned_items() -> set:
        """Return the set of owned blueprint item names (#157).

        Stored as a JSON list string so it round-trips identically through the
        registry (QSettings) and the portable JSON backend — a raw Python list
        in QSettings comes back as a QStringList and mangles single-item sets.
        """
        import json
        raw = AppSettings.settings().value(AppSettings.OWNED_ITEMS, "", type=str)
        if not raw:
            return set()
        try:
            return set(json.loads(raw))
        except (ValueError, TypeError):
            return set()

    @staticmethod
    def set_owned_items(names) -> None:
        """Persist the owned blueprint item-name set (#157).

        With Smart Sync on (#567), each name that changes is also stamped in
        this PC's sync ledger, so the change carries its real time to the
        other PCs. Every writer of the owned set comes through here; one that
        does not (Import Settings writes the key itself) is caught at the
        next sync, which records the same differences.
        """
        import json
        names = set(names)
        if AppSettings.get_smart_sync_folder():
            from src.utils import smart_sync
            AppSettings.set_smart_sync_ledger(
                smart_sync.record(AppSettings.get_smart_sync_ledger(), names)
            )
        AppSettings.settings().setValue(
            AppSettings.OWNED_ITEMS, json.dumps(sorted(names))
        )
        AppSettings.settings().sync()

    # -- Smart Sync (#567) -------------------------------------------------

    @staticmethod
    def get_smart_sync_folder() -> str:
        """The folder Smart Sync uses, or "" when it is off."""
        return AppSettings.settings().value(AppSettings.SMART_SYNC_FOLDER, "", type=str) or ""

    @staticmethod
    def set_smart_sync_folder(folder) -> None:
        """Turn Smart Sync on with *folder*, or off with None or "".

        Turning it on with no ledger yet shares what this PC owns as a
        baseline that any real change wins over; turning it on again later
        records what changed while it was off as changes made now.
        """
        from src.utils import smart_sync
        folder = str(folder) if folder else ""
        backend = AppSettings.settings()
        if folder:
            ledger = AppSettings.get_smart_sync_ledger()
            owned = AppSettings.get_owned_items()
            ledger = (smart_sync.record(ledger, owned) if ledger
                      else smart_sync.baseline(ledger, owned))
            AppSettings.set_smart_sync_ledger(ledger)
            backend.setValue(AppSettings.SMART_SYNC_FOLDER, folder)
        else:
            backend.remove(AppSettings.SMART_SYNC_FOLDER)
            # Off forgets the settings and user.ini ledgers, so turning it on
            # again joins afresh instead of reading every change made
            # meanwhile against an old "seen".
            try:
                AppSettings.get_smart_sync_state_path().unlink(missing_ok=True)
            except OSError as e:
                logger.warning("Smart Sync: could not remove its state file: %s", e)
        backend.sync()

    @staticmethod
    def get_smart_sync_machine_id() -> str:
        """This PC's random Smart Sync id, made the first time it is asked for."""
        backend = AppSettings.settings()
        machine_id = backend.value(AppSettings.SMART_SYNC_MACHINE_ID, "", type=str) or ""
        if not machine_id:
            from src.utils import smart_sync
            machine_id = smart_sync.new_machine_id()
            AppSettings.set_smart_sync_machine_id(machine_id)
        return machine_id

    @staticmethod
    def set_smart_sync_machine_id(machine_id: str) -> None:
        AppSettings.settings().setValue(AppSettings.SMART_SYNC_MACHINE_ID, machine_id)
        AppSettings.settings().sync()

    @staticmethod
    def get_smart_sync_ledger() -> dict:
        """This PC's Smart Sync ledger (see smart_sync.py); {} when unset or unreadable."""
        from src.utils import smart_sync
        raw = AppSettings.settings().value(AppSettings.SMART_SYNC_LEDGER, "", type=str)
        try:
            return smart_sync.clean_ledger(json.loads(raw)) if raw else {}
        except ValueError:
            return {}

    @staticmethod
    def set_smart_sync_ledger(ledger: dict) -> None:
        AppSettings.settings().setValue(
            AppSettings.SMART_SYNC_LEDGER, json.dumps(ledger, sort_keys=True)
        )
        AppSettings.settings().sync()

    @staticmethod
    def get_smart_sync_last_written() -> str:
        return AppSettings.settings().value(AppSettings.SMART_SYNC_LAST_WRITTEN, "", type=str) or ""

    @staticmethod
    def set_smart_sync_last_written(updated: str) -> None:
        AppSettings.settings().setValue(AppSettings.SMART_SYNC_LAST_WRITTEN, updated)
        AppSettings.settings().sync()

    # Settings and string edits (Smart Sync v2). Their ledgers and what this
    # PC last saw live in a state file beside the channel folders, not in the
    # registry: a user.ini ledger holds every override of every channel.
    SMART_SYNC_STATE_FILE = "smart-sync-state.json"
    SMART_SYNC_BACKUPS_SUBDIR = "smart-sync"
    SMART_SYNC_BACKUPS_KEEP = 5
    SMART_SYNC_BACKUP_PREFIX = "SmartCitizen-SmartSync-Backup-"
    # State file fields.
    SYNC_STATE_SETTINGS = "settings"
    SYNC_STATE_SETTINGS_SEEN = "settings_seen"
    SYNC_STATE_USER_INI = "user_ini"
    SYNC_STATE_USER_INI_SEEN = "user_ini_seen"

    # Settings a backup carries that stay on each PC all the same: where the
    # game is and which channel is open, the blueprint set (Smart Sync's own
    # owned ledger shares it) and its scan positions, per-install first-run
    # state, the merge sources (their paths are this PC's), the UI scale
    # (it suits one screen, as column widths do), the overlay's notes and the
    # tester keys.
    SMART_SYNC_LOCAL_KEYS = frozenset({
        SC_INSTALL_ROOT,
        GAME_INSTALL_PATH,
        ACTIVE_CHANNEL,
        "owned_items",
        DEFAULT_BLUEPRINTS_SEED,
        FONT_SIZE,
        ONEDRIVE_WARNING_DISMISSED,
        TUTORIAL_COMPLETED_VERSION,
        WHATS_NEW_SEEN_VERSION,
        EULA_ACCEPTED_VERSION,
        TRAY_NOTICE_SHOWN,
        MERGE_HIERARCHY,
        SCO_TELEMETRY_PASSPHRASE,
        BATTLESTATIONS_TOKEN,
        BATTLESTATIONS_NAME,
        SCO_NOTES,
    })
    SMART_SYNC_LOCAL_PREFIXES = (
        BLUEPRINT_LOG_WATERMARK,
        f"{DATA_SOURCES_PREFIX}/",
        f"{SOURCE_AUTO_UPDATE_PREFIX}/",
        "test_plan/",
        "smart_sync/",
    )

    @staticmethod
    def is_smart_sync_local_key(key: str) -> bool:
        """True for a setting Smart Sync never shares (it stays on this PC)."""
        return (key in AppSettings.SMART_SYNC_LOCAL_KEYS
                or key.startswith(AppSettings.SMART_SYNC_LOCAL_PREFIXES))

    @staticmethod
    def smart_sync_settings_values() -> dict:
        """The settings Smart Sync shares: what Export Settings saves, less
        :meth:`is_smart_sync_local_key`."""
        return {key: value for key, value in AppSettings.export_all_values().items()
                if not AppSettings.is_smart_sync_local_key(key)}

    @staticmethod
    def smart_sync_user_ini_values() -> dict:
        """``{channel: {key: value}}`` of every channel's user.ini, as Export
        Settings reads them (values not stripped: a space can matter, #100)."""
        from src.parser.ini_parser import parse_ini_text
        out = {}
        for channel, text in AppSettings.export_channel_overrides().items():
            values = parse_ini_text(text, strip_values=False)
            if values:
                out[channel] = values
        return out

    @staticmethod
    def get_smart_sync_state_path() -> Path:
        return AppSettings.get_user_data_dir() / AppSettings.SMART_SYNC_STATE_FILE

    @staticmethod
    def get_smart_sync_state() -> dict:
        """The settings and user.ini ledgers and what this PC last saw.

        {} when sync has never shared them on this PC (or the file is gone
        or unreadable): the next sync then joins with what the PC has.
        """
        from src.utils import smart_sync
        from src.utils.atomic_io import read_bytes_retrying
        path = AppSettings.get_smart_sync_state_path()
        try:
            data = json.loads(read_bytes_retrying(path).decode("utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, UnicodeDecodeError) as e:
            logger.warning("Smart Sync: could not read %s: %s", path, e)
            return {}
        if not isinstance(data, dict):
            return {}
        seen = data.get(AppSettings.SYNC_STATE_SETTINGS_SEEN)
        user_seen = data.get(AppSettings.SYNC_STATE_USER_INI_SEEN)
        if not isinstance(seen, dict) or not isinstance(user_seen, dict):
            return {}
        return {
            AppSettings.SYNC_STATE_SETTINGS:
                smart_sync.clean_value_ledger(data.get(AppSettings.SYNC_STATE_SETTINGS)),
            AppSettings.SYNC_STATE_SETTINGS_SEEN: seen,
            AppSettings.SYNC_STATE_USER_INI:
                smart_sync.clean_channel_ledgers(data.get(AppSettings.SYNC_STATE_USER_INI)),
            AppSettings.SYNC_STATE_USER_INI_SEEN: {
                ch: v for ch, v in user_seen.items()
                if isinstance(ch, str) and isinstance(v, dict)},
        }

    @staticmethod
    def set_smart_sync_state(state: dict) -> None:
        """Write the state file in one step. Raises OSError."""
        from src.utils.atomic_io import atomic_write_text
        path = AppSettings.get_smart_sync_state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps(state, sort_keys=True, ensure_ascii=False))

    @staticmethod
    def get_smart_sync_backups_dir() -> Path:
        return (AppSettings.get_user_data_dir() / "backups"
                / AppSettings.SMART_SYNC_BACKUPS_SUBDIR)

    @staticmethod
    def write_smart_sync_backup() -> Path:
        """Save an Export Settings zip before a sync changes anything here.

        Into ``{data folder}\\backups\\smart-sync``, keeping the newest
        :data:`SMART_SYNC_BACKUPS_KEEP`; Import Settings restores one. Raises
        OSError when it cannot be written, and the caller then changes
        nothing.
        """
        from datetime import datetime
        from src.utils import one_pc_settings
        from src.utils.build_mode import IS_PORTABLE
        from src.utils.crafting_order import export_saved_orders
        from src.utils.settings_profile import (
            SOURCE_MODE_PORTABLE, SOURCE_MODE_REGISTRY, write_profile_zip,
        )
        from src.utils.version import get_version
        folder = AppSettings.get_smart_sync_backups_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = folder / f"{AppSettings.SMART_SYNC_BACKUP_PREFIX}{stamp}.zip"
        write_profile_zip(
            path,
            settings=AppSettings.export_all_values(),
            overrides=AppSettings.export_channel_overrides(),
            one_pc=one_pc_settings.collect(),
            orders=export_saved_orders(AppSettings.get_sco_orders_dir()),
            app_version=get_version(),
            source_mode=SOURCE_MODE_PORTABLE if IS_PORTABLE else SOURCE_MODE_REGISTRY,
        )
        backups = sorted(folder.glob(f"{AppSettings.SMART_SYNC_BACKUP_PREFIX}*.zip"))
        for old in backups[:-AppSettings.SMART_SYNC_BACKUPS_KEEP]:
            try:
                old.unlink()
            except OSError as e:
                logger.warning("Smart Sync: could not remove old backup %s: %s", old, e)
        logger.info("Smart Sync: saved a backup before syncing: %s", path)
        return path

    @staticmethod
    def _same_setting(a, b) -> bool:
        """Equal, or equal as the registry hands them back ("true" for True)."""
        return a == b or str(a).lower() == str(b).lower()

    @staticmethod
    def apply_synced_settings_at_startup() -> int:
        """Take the settings other PCs changed, before anything reads them.

        Runs in ``main()`` before the language is loaded and the window is
        built, because settings from another PC apply at the next start
        (some, the language or the theme, are read only then). Changes this
        PC made since its last sync are recorded first, so they are not
        taken for old values. A backup is saved before anything changes; when
        it cannot be, nothing changes. Returns how many settings changed.
        """
        from src.utils import smart_sync
        if not AppSettings.get_smart_sync_folder():
            return 0
        state = AppSettings.get_smart_sync_state()
        if not state:
            return 0
        current = AppSettings.smart_sync_settings_values()
        ledger = smart_sync.record_values(
            state[AppSettings.SYNC_STATE_SETTINGS], current,
            state[AppSettings.SYNC_STATE_SETTINGS_SEEN])
        changes = {}
        removals = []
        for key, entry in ledger.items():
            if AppSettings.is_smart_sync_local_key(key) or AppSettings.is_profile_excluded_key(key):
                continue
            value = entry[smart_sync.VALUE]
            if value is None:
                if key in current:
                    removals.append(key)
            elif key not in current or not AppSettings._same_setting(value, current[key]):
                changes[key] = value
        if changes or removals:
            try:
                AppSettings.write_smart_sync_backup()
            except OSError as e:
                logger.warning("Smart Sync: no backup could be saved, so the settings "
                               "from other PCs were not applied: %s", e)
                return 0
            backend = AppSettings.settings()
            for key, value in changes.items():
                backend.setValue(key, value)
            for key in removals:
                backend.remove(key)
            backend.sync()
            logger.info("Smart Sync: applied %d setting(s) changed on other PCs: %s",
                        len(changes) + len(removals), ", ".join(sorted(changes) + removals))
        state[AppSettings.SYNC_STATE_SETTINGS] = ledger
        state[AppSettings.SYNC_STATE_SETTINGS_SEEN] = AppSettings.smart_sync_settings_values()
        try:
            AppSettings.set_smart_sync_state(state)
        except OSError as e:
            logger.warning("Smart Sync: could not save its state: %s", e)
        return len(changes) + len(removals)

    @staticmethod
    def get_blueprint_show_tags() -> bool:
        """Whether the Blueprints tracker shows each item's Tag Builder tag
        inline (e.g. "Norfield [MIL-S1-A]") instead of the bare name (#221).
        Default False. Purely a display toggle for the app's own Available/
        Owned lists — matching, filtering, and Owned tracking always use the
        bare, tag-free name regardless of this setting."""
        return bool(AppSettings.settings().value(
            AppSettings.BLUEPRINT_SHOW_TAGS, False, type=bool
        ))

    @staticmethod
    def set_blueprint_show_tags(enabled: bool) -> None:
        """Persist the Blueprints tracker's show-tags display toggle (#221)."""
        AppSettings.settings().setValue(
            AppSettings.BLUEPRINT_SHOW_TAGS, bool(enabled)
        )
        AppSettings.settings().sync()

    @staticmethod
    def toggle_owned_item(name: str) -> bool:
        """Add/remove *name* from the owned set; return the new owned state."""
        owned = AppSettings.get_owned_items()
        if name in owned:
            owned.discard(name)
            new_state = False
        else:
            owned.add(name)
            new_state = True
        AppSettings.set_owned_items(owned)
        return new_state

    @staticmethod
    def _blueprint_watermark_key(channel: "str | None" = None) -> str:
        """Per-channel storage key for the BP Scan watermark (#222).

        *channel* targets a specific channel's watermark without needing to
        flip ``active_channel`` (#268's multi-channel scan reads/writes
        LIVE's and HOTFIX's watermarks independently in the same pass, and
        switching active_channel mid-scan would trigger its own unrelated
        side effects). Defaults to the active channel, unchanged from before.
        """
        return (f"{AppSettings.BLUEPRINT_LOG_WATERMARK}/"
                f"{channel or AppSettings.get_active_channel()}")

    @staticmethod
    def get_blueprint_log_watermark(channel: "str | None" = None):
        """Return *channel*'s (default: active channel) BP Scan watermark, or
        ``None`` (#222).

        The watermark is the newest received-blueprint event a prior scan
        consumed. Returns a timezone-aware ``datetime`` (the stored ISO string
        carries the ``+00:00`` offset); ``None`` when unset or unparseable, in
        which case the scanner falls back to the March-2026 blueprint epoch.
        """
        from datetime import datetime
        raw = AppSettings.settings().value(
            AppSettings._blueprint_watermark_key(channel), "", type=str
        )
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None

    @staticmethod
    def set_blueprint_log_watermark(when, channel: "str | None" = None) -> None:
        """Persist *channel*'s (default: active channel) BP Scan watermark (#222).

        *when* is a ``datetime`` (the scanner emits timezone-aware UTC); stored
        as its ISO-8601 string so it round-trips through both settings backends.
        """
        AppSettings.settings().setValue(
            AppSettings._blueprint_watermark_key(channel), when.isoformat()
        )
        AppSettings.settings().sync()

    @staticmethod
    def get_blueprint_last_scan():
        """``(when, added)`` of the last scan that read the logs: its local time
        and how many blueprints it added (4.0.1). None before the first."""
        try:
            when, added = json.loads(AppSettings.settings().value(
                AppSettings.BLUEPRINT_LAST_SCAN, "", type=str))
            return datetime.datetime.fromisoformat(when), int(added)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def set_blueprint_last_scan(when, added: int) -> None:
        """Keep when the logs were last scanned, and what that added (4.0.1)."""
        AppSettings.settings().setValue(
            AppSettings.BLUEPRINT_LAST_SCAN, json.dumps([when.isoformat(), added]))
        AppSettings.settings().sync()

    @staticmethod
    def _tags_in_game() -> dict:
        try:
            kept = json.loads(AppSettings.settings().value(
                AppSettings.BLUEPRINT_TAGS_IN_GAME, "", type=str))
        except (TypeError, ValueError):
            return {}
        return kept if isinstance(kept, dict) else {}

    @staticmethod
    def get_tags_in_game(channel: str) -> list:
        """``[path, size, mtime_ns, fingerprint]`` as ``set_tags_in_game`` last
        kept it for *channel*, or ``[]`` (4.0.1)."""
        kept = AppSettings._tags_in_game().get(channel)
        return kept if isinstance(kept, list) else []

    @staticmethod
    def set_tags_in_game(channel: str, record: list) -> None:
        """Keep which [Owned] tags *channel*'s game file holds (4.0.1)."""
        AppSettings.settings().setValue(
            AppSettings.BLUEPRINT_TAGS_IN_GAME,
            json.dumps({**AppSettings._tags_in_game(), channel: record}))
        AppSettings.settings().sync()

    @staticmethod
    def get_auto_scan_blueprints_enabled() -> bool:
        """Whether Smart Citizen runs "Scan Logs for Owned Blueprints"
        automatically on every launch (#386). Default False -- opt-in."""
        return bool(AppSettings.settings().value(
            AppSettings.BLUEPRINT_AUTO_SCAN_ON_STARTUP, False, type=bool
        ))

    @staticmethod
    def set_auto_scan_blueprints_enabled(enabled: bool) -> None:
        """Persist the startup auto-scan checkbox state (#386)."""
        AppSettings.settings().setValue(
            AppSettings.BLUEPRINT_AUTO_SCAN_ON_STARTUP, bool(enabled)
        )
        AppSettings.settings().sync()

    @staticmethod
    def _get_choice(key: str, choices: tuple, default: str) -> str:
        """A setting that holds one of *choices*; anything else reads as *default*."""
        value = str(AppSettings.settings().value(key, default))
        return value if value in choices else default

    @staticmethod
    def _set_choice(key: str, value: str, choices: tuple, default: str) -> None:
        """Save one of *choices*; anything else saves *default*."""
        AppSettings.settings().setValue(key, value if value in choices else default)
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_drawer_position() -> str:
        """Where the SCO drawer sits (one of ``SCO_DRAWER_POSITIONS``)."""
        return AppSettings._get_choice(AppSettings.SCO_DRAWER_POSITION,
                                       AppSettings.SCO_DRAWER_POSITIONS,
                                       AppSettings.SCO_DRAWER_POSITION_DEFAULT)

    @staticmethod
    def set_sco_drawer_position(position: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_DRAWER_POSITION, position,
                                AppSettings.SCO_DRAWER_POSITIONS,
                                AppSettings.SCO_DRAWER_POSITION_DEFAULT)

    @staticmethod
    def get_sco_drawer_screen() -> str:
        """The screen the SCO drawer docks to (``sco_detach.monitor_text``),
        or "" (as it starts) for the screen the game is on. Kept while that
        screen is not connected, so the drawer goes back to it."""
        return str(AppSettings.settings().value(AppSettings.SCO_DRAWER_SCREEN, "") or "")

    @staticmethod
    def set_sco_drawer_screen(monitor: str) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_DRAWER_SCREEN, monitor or "")
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_drawer_hotkey() -> str:
        """The SCO drawer's hotkey as QKeySequence portable text, "" for none."""
        return str(AppSettings.settings().value(AppSettings.SCO_DRAWER_HOTKEY, "") or "")

    @staticmethod
    def set_sco_drawer_hotkey(sequence: str) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_DRAWER_HOTKEY, sequence or "")
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_label_size() -> str:
        """How big the SCO signature label's text is (one of ``SCO_LABEL_SIZES``)."""
        return AppSettings._get_choice(AppSettings.SCO_LABEL_SIZE, AppSettings.SCO_LABEL_SIZES,
                                       AppSettings.SCO_LABEL_SIZE_DEFAULT)

    @staticmethod
    def set_sco_label_size(size: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_LABEL_SIZE, size, AppSettings.SCO_LABEL_SIZES,
                                AppSettings.SCO_LABEL_SIZE_DEFAULT)

    @staticmethod
    def get_sco_result_place() -> str:
        """Where the scan decoder's result shows (one of ``SCO_RESULT_PLACES``)."""
        return AppSettings._get_choice(AppSettings.SCO_RESULT_PLACE, AppSettings.SCO_RESULT_PLACES,
                                       AppSettings.SCO_RESULT_PLACE_DEFAULT)

    @staticmethod
    def set_sco_result_place(place: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_RESULT_PLACE, place, AppSettings.SCO_RESULT_PLACES,
                                AppSettings.SCO_RESULT_PLACE_DEFAULT)

    @staticmethod
    def get_sco_theme() -> str:
        """The overlay theme picked on the Overlay tab (#715)."""
        return AppSettings._get_choice(AppSettings.SCO_THEME, sco_themes.THEME_CHOICES,
                                       sco_themes.THEME_DEFAULT)

    @staticmethod
    def set_sco_theme(theme: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_THEME, theme, sco_themes.THEME_CHOICES,
                                sco_themes.THEME_DEFAULT)

    @staticmethod
    def get_sco_theme_follow_ship() -> bool:
        """Follow my ship (#715): the overlay takes the theme of the ship's maker."""
        return AppSettings.settings().value(AppSettings.SCO_THEME_FOLLOW_SHIP, False, type=bool)

    @staticmethod
    def set_sco_theme_follow_ship(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_THEME_FOLLOW_SHIP, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_theme_not_in_ship() -> str:
        """Follow my ship's theme when not in a ship (#715)."""
        return AppSettings._get_choice(AppSettings.SCO_THEME_NOT_IN_SHIP,
                                       sco_themes.NOT_IN_SHIP_CHOICES,
                                       sco_themes.NOT_IN_SHIP_DEFAULT)

    @staticmethod
    def set_sco_theme_not_in_ship(theme: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_THEME_NOT_IN_SHIP, theme,
                                sco_themes.NOT_IN_SHIP_CHOICES, sco_themes.NOT_IN_SHIP_DEFAULT)

    @staticmethod
    def get_sco_scale_with_window() -> bool:
        """Scale tabs with window size when undocked: those tabs and the tablet
        view grow to fill their window."""
        return AppSettings.settings().value(AppSettings.SCO_SCALE_WITH_WINDOW, False, type=bool)

    @staticmethod
    def set_sco_scale_with_window(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_SCALE_WITH_WINDOW, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def clamp_sco_panel_opacity(value) -> int:
        """*value* as a panel opacity: a whole percent on a
        ``SCO_PANEL_OPACITY_STEP`` step within the slider's range; anything
        that is not a number reads as the default."""
        return AppSettings._on_a_step(
            value, AppSettings.SCO_PANEL_OPACITY_MIN, AppSettings.SCO_PANEL_OPACITY_MAX,
            AppSettings.SCO_PANEL_OPACITY_STEP, AppSettings.SCO_PANEL_OPACITY_DEFAULT)

    @staticmethod
    def _on_a_step(value, lowest: int, highest: int, step: int, default: int) -> int:
        """*value* on the nearest *step* from *lowest* to *highest*, as a slider
        has it; anything that is not a number reads as *default*."""
        try:
            steps = round((float(value) - lowest) / step)
        except (TypeError, ValueError, OverflowError):      # NaN and infinity too
            return default
        return max(lowest, min(highest, lowest + steps * step))

    @staticmethod
    def is_sco_drawer_centered(position: str) -> bool:
        """Whether a drawer docked at *position* (``SCO_DRAWER_POSITIONS``) is at
        the top or bottom center, where it has a height of its own."""
        return position.endswith("_center")

    @staticmethod
    def _sco_drawer_height_setting(position: str) -> tuple[str, int]:
        """Where the height of a drawer docked at *position* is kept, and what
        it is until the player sets one."""
        if AppSettings.is_sco_drawer_centered(position):
            return (AppSettings.SCO_DRAWER_HEIGHT_CENTER,
                    AppSettings.SCO_DRAWER_HEIGHT_CENTER_DEFAULT)
        return AppSettings.SCO_DRAWER_HEIGHT, AppSettings.SCO_DRAWER_HEIGHT_DEFAULT

    @staticmethod
    def get_sco_drawer_height_default(position: str) -> int:
        """How tall the SCO drawer opens at *position* until the player sets it."""
        return AppSettings._sco_drawer_height_setting(position)[1]

    @staticmethod
    def get_sco_drawer_height(position: str) -> int:
        """How tall the SCO drawer opens at *position* (``SCO_DRAWER_POSITIONS``),
        in percent of the screen's height."""
        key, default = AppSettings._sco_drawer_height_setting(position)
        return AppSettings._on_a_step(
            AppSettings.settings().value(key, default), AppSettings.SCO_DRAWER_HEIGHT_MIN,
            AppSettings.SCO_DRAWER_HEIGHT_MAX, AppSettings.SCO_DRAWER_HEIGHT_STEP, default)

    @staticmethod
    def set_sco_drawer_height(position: str, percent) -> None:
        key, default = AppSettings._sco_drawer_height_setting(position)
        AppSettings.settings().setValue(key, AppSettings._on_a_step(
            percent, AppSettings.SCO_DRAWER_HEIGHT_MIN, AppSettings.SCO_DRAWER_HEIGHT_MAX,
            AppSettings.SCO_DRAWER_HEIGHT_STEP, default))
        AppSettings.settings().sync()

    @staticmethod
    def _sco_drawer_width_kept(width) -> int:
        return AppSettings._on_a_step(
            width, AppSettings.SCO_DRAWER_WIDTH_MIN, AppSettings.SCO_DRAWER_WIDTH_MAX,
            AppSettings.SCO_DRAWER_WIDTH_STEP, AppSettings.SCO_DRAWER_WIDTH_DEFAULT)

    @staticmethod
    def get_sco_drawer_width() -> int:
        """How wide the player set the SCO drawer's panel, in px before Windows'
        scaling. ``sco_overlay.DrawerSize.saved`` is what the language allows."""
        return AppSettings._sco_drawer_width_kept(AppSettings.settings().value(
            AppSettings.SCO_DRAWER_WIDTH, AppSettings.SCO_DRAWER_WIDTH_DEFAULT))

    @staticmethod
    def set_sco_drawer_width(width) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_DRAWER_WIDTH,
                                        AppSettings._sco_drawer_width_kept(width))
        AppSettings.settings().sync()

    @staticmethod
    def can_sco_drawer_lie(position: str) -> bool:
        """Whether a drawer docked at *position* (``SCO_DRAWER_POSITIONS``) can
        open in landscape: anywhere along the top or the bottom, the corners
        included. In the middle of a side its tabs need more height."""
        return not position.startswith("middle_")

    @staticmethod
    def get_sco_landscape() -> bool:
        """Whether the SCO drawer opens wide and low wherever it can
        (``can_sco_drawer_lie``)."""
        return AppSettings.settings().value(
            AppSettings.SCO_LANDSCAPE, AppSettings.SCO_LANDSCAPE_DEFAULT, type=bool)

    @staticmethod
    def set_sco_landscape(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_LANDSCAPE, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def _sco_landscape_height_kept(percent) -> int:
        return AppSettings._on_a_step(
            percent, AppSettings.SCO_LANDSCAPE_HEIGHT_MIN, AppSettings.SCO_DRAWER_HEIGHT_MAX,
            AppSettings.SCO_DRAWER_HEIGHT_STEP, AppSettings.SCO_LANDSCAPE_HEIGHT_DEFAULT)

    @staticmethod
    def get_sco_landscape_height() -> int:
        """How tall the SCO drawer opens in landscape, in percent of the screen's
        height."""
        return AppSettings._sco_landscape_height_kept(AppSettings.settings().value(
            AppSettings.SCO_LANDSCAPE_HEIGHT, AppSettings.SCO_LANDSCAPE_HEIGHT_DEFAULT))

    @staticmethod
    def set_sco_landscape_height(percent) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_LANDSCAPE_HEIGHT,
                                        AppSettings._sco_landscape_height_kept(percent))
        AppSettings.settings().sync()

    @staticmethod
    def _sco_landscape_width_kept(width) -> int:
        return AppSettings._on_a_step(
            width, AppSettings.SCO_LANDSCAPE_WIDTH_MIN, AppSettings.SCO_LANDSCAPE_WIDTH_MAX,
            AppSettings.SCO_DRAWER_WIDTH_STEP, AppSettings.SCO_LANDSCAPE_WIDTH_DEFAULT)

    @staticmethod
    def get_sco_landscape_width() -> int:
        """How wide the SCO drawer opens in landscape, in px before Windows'
        scaling."""
        return AppSettings._sco_landscape_width_kept(AppSettings.settings().value(
            AppSettings.SCO_LANDSCAPE_WIDTH, AppSettings.SCO_LANDSCAPE_WIDTH_DEFAULT))

    @staticmethod
    def set_sco_landscape_width(width) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_LANDSCAPE_WIDTH,
                                        AppSettings._sco_landscape_width_kept(width))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_panel_opacity() -> int:
        """How solid the SCO panels' background is, in percent (#634)."""
        return AppSettings.clamp_sco_panel_opacity(AppSettings.settings().value(
            AppSettings.SCO_PANEL_OPACITY, AppSettings.SCO_PANEL_OPACITY_DEFAULT))

    @staticmethod
    def set_sco_panel_opacity(percent) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_PANEL_OPACITY,
                                        AppSettings.clamp_sco_panel_opacity(percent))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_alert_sound() -> str:
        """What the SCO "Play sound" alert plays (one of ``SCO_ALERT_SOUNDS``)."""
        return AppSettings._get_choice(AppSettings.SCO_ALERT_SOUND, AppSettings.SCO_ALERT_SOUNDS,
                                       AppSettings.SCO_ALERT_SOUND_DEFAULT)

    @staticmethod
    def set_sco_alert_sound(sound: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_ALERT_SOUND, sound, AppSettings.SCO_ALERT_SOUNDS,
                                AppSettings.SCO_ALERT_SOUND_DEFAULT)

    @staticmethod
    def get_sco_watched_minerals() -> set:
        """What sets off the SCO label's alerts when a scan finds it: ores
        (lowercase ``ORE_SIGNATURES`` keys), "roc" and "fps" for every ROC/GEO
        and hand mineral, and "salvage". JSON, like ``get_owned_items``."""
        import json
        raw = AppSettings.settings().value(AppSettings.SCO_WATCHED_MINERALS, "", type=str)
        try:
            return {str(name) for name in json.loads(raw)} if raw else set()
        except (ValueError, TypeError):
            return set()

    @staticmethod
    def set_sco_watched_minerals(names) -> None:
        import json
        AppSettings.settings().setValue(AppSettings.SCO_WATCHED_MINERALS, json.dumps(sorted(names)))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_order() -> list:
        """The SCO drawer's crafting order as stored: a list of line dicts
        (``crafting_order.OrderLine.to_dict``), [] when none or unreadable.
        ``crafting_order.load_order`` fits it to the blueprints there are."""
        import json
        raw = AppSettings.settings().value(AppSettings.SCO_ORDER, "", type=str)
        try:
            lines = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            return []
        return lines if isinstance(lines, list) else []

    @staticmethod
    def set_sco_order(lines) -> None:
        import json
        AppSettings.settings().setValue(AppSettings.SCO_ORDER, json.dumps(list(lines)))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_notes() -> list[dict]:
        """The SCO drawer's notes, the newest first, [] when none or unreadable. Each has
        its ``text``, and one with a timer when that was ``started`` (seconds since the
        epoch)."""
        import json
        raw = AppSettings.settings().value(AppSettings.SCO_NOTES, "", type=str)
        try:
            notes = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            return []
        kept = []
        for note in notes if isinstance(notes, list) else []:
            if isinstance(note, str):           # one from before notes had timers
                note = {"text": note}
            if not isinstance(note, dict) or not isinstance(note.get("text"), str):
                continue
            kept.append({"text": note["text"]})
            started = note.get("started")
            if isinstance(started, (int, float)) and 0 < started < 1e11:    # no NaN either
                kept[-1]["started"] = started
        return kept

    @staticmethod
    def set_sco_notes(notes: list[dict]) -> None:
        import json
        AppSettings.settings().setValue(AppSettings.SCO_NOTES, json.dumps(list(notes)))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_commodity() -> dict:
        """The SCO Commodity tab's saved choices (#630), {} when none or unreadable."""
        import json
        raw = AppSettings.settings().value(AppSettings.SCO_COMMODITY, "", type=str)
        try:
            state = json.loads(raw) if raw else {}
        except (ValueError, TypeError):
            return {}
        return state if isinstance(state, dict) else {}

    @staticmethod
    def set_sco_commodity(state: dict) -> None:
        import json
        AppSettings.settings().setValue(AppSettings.SCO_COMMODITY, json.dumps(dict(state)))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_earnings_auto_start() -> bool:
        """Whether the Earnings tab starts a session at login (off by default)."""
        return AppSettings.settings().value(
            AppSettings.SCO_EARNINGS_AUTO_START, False, type=bool)

    @staticmethod
    def set_sco_earnings_auto_start(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_EARNINGS_AUTO_START, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_earnings_missions() -> bool:
        """Whether the Earnings tab counts the missions finished (on by default)."""
        return AppSettings.settings().value(AppSettings.SCO_EARNINGS_MISSIONS, True, type=bool)

    @staticmethod
    def set_sco_earnings_missions(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_EARNINGS_MISSIONS, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_earnings_net_per_hour() -> bool:
        """Whether the Earnings tab shows the net per hour too (off by default)."""
        return AppSettings.settings().value(
            AppSettings.SCO_EARNINGS_NET_PER_HOUR, False, type=bool)

    @staticmethod
    def set_sco_earnings_net_per_hour(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_EARNINGS_NET_PER_HOUR, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_earnings_session() -> dict:
        """The Earnings tab's last session, {} when none or unreadable."""
        import json
        raw = AppSettings.settings().value(AppSettings.SCO_EARNINGS_SESSION, "", type=str)
        try:
            state = json.loads(raw) if raw else {}
        except (ValueError, TypeError):
            return {}
        return state if isinstance(state, dict) else {}

    @staticmethod
    def set_sco_earnings_session(state: dict) -> None:
        import json
        AppSettings.settings().setValue(
            AppSettings.SCO_EARNINGS_SESSION, json.dumps(dict(state)))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_mining() -> dict:
        """The SCO Resolver sub-tab's saved choices (5.0.0), {} when none or unreadable."""
        import json
        raw = AppSettings.settings().value(AppSettings.SCO_MINING, "", type=str)
        try:
            state = json.loads(raw) if raw else {}
        except (ValueError, TypeError):
            return {}
        return state if isinstance(state, dict) else {}

    @staticmethod
    def set_sco_mining(state: dict) -> None:
        import json
        AppSettings.settings().setValue(AppSettings.SCO_MINING, json.dumps(dict(state)))
        AppSettings.settings().sync()

    @staticmethod
    def get_battlestations_token() -> str:
        """The Battlestations app token (5.0.0), "" when not linked or when it
        cannot be read on this Windows account."""
        from src.utils.battlestations import unprotect
        stored = AppSettings.settings().value(AppSettings.BATTLESTATIONS_TOKEN, "", type=str)
        return unprotect(stored or "")

    @staticmethod
    def get_battlestations_name() -> str:
        """The player's Battlestations name, "" when not linked."""
        if not AppSettings.get_battlestations_token():
            return ""
        return AppSettings.settings().value(AppSettings.BATTLESTATIONS_NAME, "", type=str) or ""

    @staticmethod
    def set_battlestations_link(token: str, name: str = "") -> None:
        """Keep the link (*token* encrypted), or forget it with an empty token."""
        from src.utils.battlestations import protect
        settings = AppSettings.settings()
        if token:
            settings.setValue(AppSettings.BATTLESTATIONS_TOKEN, protect(token))
            settings.setValue(AppSettings.BATTLESTATIONS_NAME, name or "")
        else:
            settings.remove(AppSettings.BATTLESTATIONS_TOKEN)
            settings.remove(AppSettings.BATTLESTATIONS_NAME)
        settings.sync()

    @staticmethod
    def get_sco_detached_tabs() -> str:
        """The detached drawer tabs (#631) as saved JSON text, "" for none
        (``sco_layouts.parse_detached`` reads it)."""
        return str(AppSettings.settings().value(AppSettings.SCO_DETACHED_TABS, "", type=str) or "")

    @staticmethod
    def set_sco_detached_tabs(text: str) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_DETACHED_TABS, text or "")
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_tab_layouts() -> str:
        """The saved tab layouts (#631) as JSON text, "" for none
        (``sco_layouts.parse_layouts`` reads it)."""
        return str(AppSettings.settings().value(AppSettings.SCO_TAB_LAYOUTS, "", type=str) or "")

    @staticmethod
    def set_sco_tab_layouts(text: str) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_TAB_LAYOUTS, text or "")
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_scan_area() -> ScanArea:
        """Where the overlay's scan decoder looks, the usual place until the
        player sets one."""
        return parse_area(str(AppSettings.settings().value(AppSettings.SCO_SCAN_AREA, "", type=str)
                              or ""))

    @staticmethod
    def set_sco_scan_area(area: ScanArea) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_SCAN_AREA, dump_area(area))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_start_mode() -> str:
        """What starts the overlay (one of ``SCO_START_MODES``)."""
        return AppSettings._get_choice(AppSettings.SCO_START_MODE, AppSettings.SCO_START_MODES,
                                       AppSettings.SCO_START_MANUAL)

    @staticmethod
    def set_sco_start_mode(mode: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_START_MODE, mode, AppSettings.SCO_START_MODES,
                                AppSettings.SCO_START_MANUAL)

    @staticmethod
    def get_sco_hidden_readings() -> frozenset:
        """The readings hidden on the Ship, Player and Info tabs
        (``sco_telemetry.reading_id``s); empty when all show."""
        text = str(AppSettings.settings().value(AppSettings.SCO_HIDDEN_READINGS, "", type=str)
                   or "")
        return frozenset(part.strip() for part in text.split(",") if part.strip())

    @staticmethod
    def set_sco_hidden_readings(hidden) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_HIDDEN_READINGS,
                                        ",".join(sorted(set(hidden))))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_arrange_screen() -> str:
        """The screen the Arrange buttons use, by its Qt name, or "" (as it
        starts) for the screen the game is on."""
        return str(AppSettings.settings().value(AppSettings.SCO_ARRANGE_SCREEN, "") or "")

    @staticmethod
    def set_sco_arrange_screen(name: str) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_ARRANGE_SCREEN, name or "")
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_arrange_mode() -> str:
        """How the Overlay tab's Arrange places the detached tabs."""
        return AppSettings._get_choice(AppSettings.SCO_ARRANGE_MODE,
                                       AppSettings.SCO_ARRANGE_MODES,
                                       AppSettings.SCO_ARRANGE_MODE_DEFAULT)

    @staticmethod
    def set_sco_arrange_mode(mode: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_ARRANGE_MODE, mode,
                                AppSettings.SCO_ARRANGE_MODES,
                                AppSettings.SCO_ARRANGE_MODE_DEFAULT)

    @staticmethod
    def get_sco_order_volume() -> str:
        return AppSettings._get_choice(AppSettings.SCO_ORDER_VOLUME,
                                       AppSettings.SCO_ORDER_VOLUMES,
                                       AppSettings.SCO_ORDER_VOLUME_DEFAULT)

    @staticmethod
    def set_sco_order_volume(volume: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_ORDER_VOLUME, volume,
                                AppSettings.SCO_ORDER_VOLUMES,
                                AppSettings.SCO_ORDER_VOLUME_DEFAULT)

    @staticmethod
    def get_sco_finder_sort() -> str:
        return AppSettings._get_choice(AppSettings.SCO_FINDER_SORT,
                                       AppSettings.SCO_FINDER_SORTS,
                                       AppSettings.SCO_FINDER_SORT_DEFAULT)

    @staticmethod
    def set_sco_finder_sort(sort: str) -> None:
        AppSettings._set_choice(AppSettings.SCO_FINDER_SORT, sort,
                                AppSettings.SCO_FINDER_SORTS,
                                AppSettings.SCO_FINDER_SORT_DEFAULT)

    @staticmethod
    def get_sco_order_owned_only() -> bool:
        return AppSettings.settings().value(AppSettings.SCO_ORDER_OWNED_ONLY, False, type=bool)

    @staticmethod
    def set_sco_order_owned_only(owned_only: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_ORDER_OWNED_ONLY, bool(owned_only))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_order_quality_steps() -> bool:
        return AppSettings.settings().value(AppSettings.SCO_ORDER_QUALITY_STEPS, True, type=bool)

    @staticmethod
    def set_sco_order_quality_steps(stepped: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_ORDER_QUALITY_STEPS, bool(stepped))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_option(name: str) -> bool:
        """One of the Overlay tab's switches (``SCO_OPTION_SETTING``)."""
        key, default = AppSettings.SCO_OPTION_SETTING[name]
        return bool(AppSettings.settings().value(key, default, type=bool))

    @staticmethod
    def set_sco_option(name: str, enabled: bool) -> None:
        key, _default = AppSettings.SCO_OPTION_SETTING[name]
        AppSettings.settings().setValue(key, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_read_telemetry() -> bool:
        """Whether the overlay reads the game's telemetry feed (off until
        the player turns it on, #636)."""
        return AppSettings.settings().value(AppSettings.SCO_READ_TELEMETRY, False, type=bool)

    @staticmethod
    def set_sco_read_telemetry(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_READ_TELEMETRY, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_tablet_view() -> bool:
        """Whether the overlay serves its drawer's tabs to a tablet on this
        network while it runs (off until the player turns it on, #654)."""
        return AppSettings.settings().value(AppSettings.SCO_TABLET_VIEW, False, type=bool)

    @staticmethod
    def set_sco_tablet_view(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_TABLET_VIEW, bool(enabled))
        AppSettings.settings().sync()

    # -- Citizen Guard (5.0.0) --------------------------------------------------

    @staticmethod
    def get_citizen_guard_switch(key: str) -> bool:
        """One of ``CITIZEN_GUARD_SWITCHES``."""
        default = AppSettings.CITIZEN_GUARD_SWITCHES[key]
        return AppSettings.settings().value(key, default, type=bool)

    @staticmethod
    def set_citizen_guard_switch(key: str, on: bool) -> None:
        if key not in AppSettings.CITIZEN_GUARD_SWITCHES:
            raise KeyError(key)
        AppSettings.settings().setValue(key, bool(on))
        AppSettings.settings().sync()

    @staticmethod
    def citizen_guard_row_on(key: str) -> bool:
        """A row runs while Citizen Guard's feature, its Turn on and the
        row's own switch are all on."""
        return (AppSettings.get_feature_on(AppSettings.FEATURE_CITIZEN_GUARD)
                and AppSettings.get_citizen_guard_switch(AppSettings.CITIZEN_GUARD_ON)
                and AppSettings.get_citizen_guard_switch(key))

    @staticmethod
    def get_citizen_guard_clip_seconds() -> int:
        return AppSettings._get_int_choice(AppSettings.CITIZEN_GUARD_CLIP_SECONDS,
                                           AppSettings.CITIZEN_GUARD_CLIP_CHOICES,
                                           AppSettings.CITIZEN_GUARD_CLIP_DEFAULT)

    @staticmethod
    def set_citizen_guard_clip_seconds(seconds: int) -> None:
        AppSettings._set_int_choice(AppSettings.CITIZEN_GUARD_CLIP_SECONDS, seconds,
                                    AppSettings.CITIZEN_GUARD_CLIP_CHOICES,
                                    AppSettings.CITIZEN_GUARD_CLIP_DEFAULT)

    @staticmethod
    def get_citizen_guard_clip_hotkey() -> str:
        """The Save clip key, "" for none."""
        return str(AppSettings.settings().value(
            AppSettings.CITIZEN_GUARD_CLIP_HOTKEY,
            AppSettings.CITIZEN_GUARD_CLIP_HOTKEY_DEFAULT) or "")

    @staticmethod
    def set_citizen_guard_clip_hotkey(sequence: str) -> None:
        AppSettings.settings().setValue(AppSettings.CITIZEN_GUARD_CLIP_HOTKEY, sequence or "")
        AppSettings.settings().sync()

    @staticmethod
    def get_citizen_guard_understood() -> bool:
        return AppSettings.settings().value(AppSettings.CITIZEN_GUARD_UNDERSTOOD, False,
                                            type=bool)

    @staticmethod
    def set_citizen_guard_understood(on: bool = True) -> None:
        AppSettings.settings().setValue(AppSettings.CITIZEN_GUARD_UNDERSTOOD, bool(on))
        AppSettings.settings().sync()

    @staticmethod
    def _get_json(key: str, default):
        text = AppSettings.settings().value(key, "", type=str)
        try:
            value = json.loads(text) if text else default
        except (TypeError, ValueError):
            return default
        return value if isinstance(value, type(default)) else default

    @staticmethod
    def _set_json(key: str, value) -> None:
        AppSettings.settings().setValue(key, json.dumps(value, sort_keys=True))
        AppSettings.settings().sync()

    @staticmethod
    def get_citizen_guard_trusted() -> list:
        """The trusted programs, ``citizen_guard.Trusted`` each."""
        from src.utils.citizen_guard import Trusted
        return [Trusted(str(item.get("path", "")), str(item.get("signer", "")))
                for item in AppSettings._get_json(AppSettings.CITIZEN_GUARD_TRUSTED, [])
                if isinstance(item, dict) and item.get("path")]

    @staticmethod
    def set_citizen_guard_trusted(trusted) -> None:
        AppSettings._set_json(AppSettings.CITIZEN_GUARD_TRUSTED,
                              [{"path": item.path, "signer": item.signer} for item in trusted])

    @staticmethod
    def get_citizen_guard_seen() -> dict:
        """The game settings the tamper watch saw last, by channel."""
        return AppSettings._get_json(AppSettings.CITIZEN_GUARD_SEEN, {})

    @staticmethod
    def set_citizen_guard_seen(seen: dict) -> None:
        AppSettings._set_json(AppSettings.CITIZEN_GUARD_SEEN, seen)

    @staticmethod
    def get_citizen_guard_actions_kept() -> bool:
        return AppSettings.settings().value(AppSettings.CITIZEN_GUARD_ACTIONS_KEPT, False,
                                            type=bool)

    @staticmethod
    def set_citizen_guard_actions_kept(on: bool) -> None:
        AppSettings.settings().setValue(AppSettings.CITIZEN_GUARD_ACTIONS_KEPT, bool(on))
        AppSettings.settings().sync()

    @staticmethod
    def get_incidents_dir() -> Path:
        """``{user data}\\incidents``, not per channel; made on the first save."""
        return AppSettings.get_user_data_dir() / "incidents"

    # -- Safe Citizen (5.0.0) ---------------------------------------------------

    @staticmethod
    def get_safe_citizen_switch(key: str) -> bool:
        """One of ``SAFE_CITIZEN_SWITCHES``."""
        default = AppSettings.SAFE_CITIZEN_SWITCHES[key]
        return AppSettings.settings().value(key, default, type=bool)

    @staticmethod
    def set_safe_citizen_switch(key: str, on: bool) -> None:
        if key not in AppSettings.SAFE_CITIZEN_SWITCHES:
            raise KeyError(key)
        AppSettings.settings().setValue(key, bool(on))
        AppSettings.settings().sync()

    @staticmethod
    def _get_int_choice(key: str, choices: tuple, default: int) -> int:
        try:
            value = int(AppSettings.settings().value(key, default))
        except (TypeError, ValueError):
            return default
        return value if value in choices else default

    @staticmethod
    def _set_int_choice(key: str, value: int, choices: tuple, default: int) -> None:
        AppSettings.settings().setValue(key, int(value) if value in choices else default)
        AppSettings.settings().sync()

    @staticmethod
    def get_safe_citizen_advisor_seconds() -> int:
        """How long the combat advisor stays up (``safe_citizen.ADVISOR_CHOICES``)."""
        from src.utils import safe_citizen as sc
        return AppSettings._get_int_choice(AppSettings.SAFE_CITIZEN_ADVISOR_S,
                                           sc.ADVISOR_CHOICES, sc.ADVISOR_DEFAULT)

    @staticmethod
    def set_safe_citizen_advisor_seconds(seconds: int) -> None:
        from src.utils import safe_citizen as sc
        AppSettings._set_int_choice(AppSettings.SAFE_CITIZEN_ADVISOR_S, seconds,
                                    sc.ADVISOR_CHOICES, sc.ADVISOR_DEFAULT)

    @staticmethod
    def get_safe_citizen_voice() -> str:
        """The voice Safe Citizen speaks in (``safe_citizen.VOICE_CHOICES``)."""
        from src.utils import safe_citizen as sc
        return AppSettings._get_choice(AppSettings.SAFE_CITIZEN_VOICE, sc.VOICE_CHOICES,
                                       sc.VOICE_DEFAULT)

    @staticmethod
    def set_safe_citizen_voice(voice: str) -> None:
        from src.utils import safe_citizen as sc
        AppSettings._set_choice(AppSettings.SAFE_CITIZEN_VOICE, voice, sc.VOICE_CHOICES,
                                sc.VOICE_DEFAULT)

    @staticmethod
    def get_safe_citizen_volume() -> int:
        """How loud Safe Citizen's voice is, percent of the recording."""
        from src.utils import safe_citizen as sc
        return sc.clamp_volume(AppSettings.settings().value(AppSettings.SAFE_CITIZEN_VOLUME,
                                                            sc.VOLUME_DEFAULT))

    @staticmethod
    def set_safe_citizen_volume(percent: int) -> None:
        from src.utils import safe_citizen as sc
        AppSettings.settings().setValue(AppSettings.SAFE_CITIZEN_VOLUME, sc.clamp_volume(percent))

    @staticmethod
    def get_safe_citizen_alert_on(alert: str) -> bool:
        from src.utils import safe_citizen as sc
        return AppSettings.settings().value(f"{AppSettings.SAFE_CITIZEN_ALERT_PREFIX}{alert}/on",
                                            sc.ALERT_ON_DEFAULT[alert], type=bool)

    @staticmethod
    def set_safe_citizen_alert_on(alert: str, on: bool) -> None:
        AppSettings.settings().setValue(f"{AppSettings.SAFE_CITIZEN_ALERT_PREFIX}{alert}/on",
                                        bool(on))
        AppSettings.settings().sync()

    @staticmethod
    def get_safe_citizen_alert_repeat(alert: str) -> int:
        """Seconds of quiet between an alert's lines, 0 for once."""
        from src.utils import safe_citizen as sc
        return AppSettings._get_int_choice(
            f"{AppSettings.SAFE_CITIZEN_ALERT_PREFIX}{alert}/repeat", sc.REPEAT_CHOICES,
            sc.ALERT_REPEAT_DEFAULT[alert])

    @staticmethod
    def set_safe_citizen_alert_repeat(alert: str, seconds: int) -> None:
        from src.utils import safe_citizen as sc
        AppSettings._set_int_choice(f"{AppSettings.SAFE_CITIZEN_ALERT_PREFIX}{alert}/repeat",
                                    seconds, sc.REPEAT_CHOICES, sc.ALERT_REPEAT_DEFAULT[alert])

    @staticmethod
    def get_safe_citizen_alert_level(alert: str) -> int:
        """A "low" alert's level, percent (``safe_citizen.LEVEL_CHOICES``)."""
        from src.utils import safe_citizen as sc
        return AppSettings._get_int_choice(
            f"{AppSettings.SAFE_CITIZEN_ALERT_PREFIX}{alert}/level", sc.LEVEL_CHOICES,
            sc.LEVEL_DEFAULT[alert])

    @staticmethod
    def set_safe_citizen_alert_level(alert: str, percent: int) -> None:
        from src.utils import safe_citizen as sc
        AppSettings._set_int_choice(f"{AppSettings.SAFE_CITIZEN_ALERT_PREFIX}{alert}/level",
                                    percent, sc.LEVEL_CHOICES, sc.LEVEL_DEFAULT[alert])

    @staticmethod
    def get_safe_citizen_warning_area() -> ScanArea:
        """Where Safe Citizen reads the interdiction warning, the usual place
        until the player sets one."""
        from src.utils.interdiction_warning import DEFAULT_WARNING_AREA
        text = AppSettings.settings().value(AppSettings.SAFE_CITIZEN_WARNING_AREA, "", type=str)
        return parse_area(str(text or ""), DEFAULT_WARNING_AREA)

    @staticmethod
    def set_safe_citizen_warning_area(area: ScanArea) -> None:
        from src.utils.interdiction_warning import DEFAULT_WARNING_AREA
        AppSettings.settings().setValue(AppSettings.SAFE_CITIZEN_WARNING_AREA,
                                        dump_area(area, DEFAULT_WARNING_AREA))
        AppSettings.settings().sync()

    @staticmethod
    def _get_stages(key: str, allowed: tuple, default: tuple) -> frozenset:
        value = AppSettings.settings().value(key, ",".join(default))
        parts = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
        return frozenset(part.strip() for part in parts if part.strip() in allowed)

    @staticmethod
    def get_safe_citizen_shield_stages() -> frozenset:
        from src.utils import safe_citizen as sc
        return AppSettings._get_stages(AppSettings.SAFE_CITIZEN_SHIELD_STAGES, sc.SHIELD_STAGES,
                                       sc.SHIELD_STAGES_DEFAULT)

    @staticmethod
    def set_safe_citizen_shield_stages(stages) -> None:
        from src.utils import safe_citizen as sc
        AppSettings.settings().setValue(
            AppSettings.SAFE_CITIZEN_SHIELD_STAGES,
            ",".join(stage for stage in sc.SHIELD_STAGES if stage in stages))
        AppSettings.settings().sync()

    @staticmethod
    def get_safe_citizen_hull_stages() -> frozenset:
        from src.utils import safe_citizen as sc
        return AppSettings._get_stages(AppSettings.SAFE_CITIZEN_HULL_STAGES, sc.HULL_STAGES,
                                       sc.HULL_STAGES_DEFAULT)

    @staticmethod
    def set_safe_citizen_hull_stages(stages) -> None:
        from src.utils import safe_citizen as sc
        AppSettings.settings().setValue(
            AppSettings.SAFE_CITIZEN_HULL_STAGES,
            ",".join(stage for stage in sc.HULL_STAGES if stage in stages))
        AppSettings.settings().sync()

    @staticmethod
    def get_safe_citizen_alerts():
        """Every alert's settings, as ``safe_citizen.AlertWatch`` takes them."""
        from src.utils import safe_citizen as sc
        return sc.AlertSettings(
            on={alert: AppSettings.get_safe_citizen_alert_on(alert) for alert in sc.ALERT_IDS},
            repeat={alert: AppSettings.get_safe_citizen_alert_repeat(alert)
                    for alert in sc.ALERT_IDS},
            levels={alert: AppSettings.get_safe_citizen_alert_level(alert)
                    for alert in sc.LEVEL_DEFAULT},
            shield_stages=AppSettings.get_safe_citizen_shield_stages(),
            hull_stages=AppSettings.get_safe_citizen_hull_stages(),
        )

    @staticmethod
    def get_sco_advanced_telemetry() -> bool:
        """Whether the drawer has the cockpit's pages in place of Ship, Controls
        and Player (off until the player turns it on, 4.1.0). Only while the
        telemetry feed is read."""
        return AppSettings.settings().value(AppSettings.SCO_ADVANCED_TELEMETRY, False, type=bool)

    @staticmethod
    def set_sco_advanced_telemetry(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_ADVANCED_TELEMETRY, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_follow_me() -> bool:
        """Whether the drawer goes to the cockpit page that fits what the player
        does (on by default, 4.1.0)."""
        return AppSettings.settings().value(AppSettings.SCO_FOLLOW_ME, True, type=bool)

    @staticmethod
    def set_sco_follow_me(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_FOLLOW_ME, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_game_controls() -> bool:
        """Whether a press on one of the drawer's game controls goes to the game
        (off until the player turns it on, 4.1.0). It works through the
        telemetry feed, so only while that is read."""
        return AppSettings.settings().value(AppSettings.SCO_GAME_CONTROLS, False, type=bool)

    @staticmethod
    def set_sco_game_controls(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_GAME_CONTROLS, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_tablet_controls() -> bool:
        """Whether the tablet view has the game controls too (off until the
        player turns it on, 4.1.0), which also takes the switch for those."""
        return AppSettings.settings().value(AppSettings.SCO_TABLET_CONTROLS, False, type=bool)

    @staticmethod
    def set_sco_tablet_controls(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.SCO_TABLET_CONTROLS, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_sco_telemetry_passphrase() -> str:
        """The telemetry passphrase pasted on the Overlay tab, "" for none."""
        value = AppSettings.settings().value(AppSettings.SCO_TELEMETRY_PASSPHRASE, "", type=str)
        return (value or "").strip()

    @staticmethod
    def set_sco_telemetry_passphrase(passphrase: str) -> None:
        value = (passphrase or "").strip()
        if value:
            AppSettings.settings().setValue(AppSettings.SCO_TELEMETRY_PASSPHRASE, value)
        else:
            AppSettings.settings().remove(AppSettings.SCO_TELEMETRY_PASSPHRASE)
        AppSettings.settings().sync()

    @staticmethod
    def get_auto_scan_show_popup_enabled() -> bool:
        """Whether a startup auto-scan that finds new blueprints shows the
        manual scan's own summary popup (#386 follow-up). Default False."""
        return bool(AppSettings.settings().value(
            AppSettings.BLUEPRINT_AUTO_SCAN_SHOW_POPUP, False, type=bool
        ))

    @staticmethod
    def set_auto_scan_show_popup_enabled(enabled: bool) -> None:
        """Persist the auto-scan popup checkbox state (#386 follow-up)."""
        AppSettings.settings().setValue(
            AppSettings.BLUEPRINT_AUTO_SCAN_SHOW_POPUP, bool(enabled)
        )
        AppSettings.settings().sync()

    @staticmethod
    def _parse_default_blueprints_seed(raw) -> "tuple[frozenset, bool]":
        """``(seeded loc keys, pending)`` from a stored seed marker (#416).

        The one reader of the format, used by the getter and by
        import_values. Anything unreadable is ``(frozenset(), False)``, so a
        damaged value only means the starters are offered once more.
        """
        try:
            data = json.loads(raw) if isinstance(raw, str) and raw else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return frozenset(), False
        seeded = data.get("seeded")
        keys = (frozenset(k for k in seeded if isinstance(k, str))
                if isinstance(seeded, list) else frozenset())
        return keys, data.get("pending") is True

    @staticmethod
    def _encode_default_blueprints_seed(seeded, pending: bool) -> str:
        """The stored form of a seed marker (#416), stable for diffs."""
        return json.dumps({"seeded": sorted(seeded), "pending": bool(pending)})

    @staticmethod
    def get_default_blueprints_seed() -> "tuple[frozenset, bool]":
        """``(seeded, pending)`` for the starter blueprints (#416): the loc
        keys already added to the Owned set, and whether a log scan is
        waiting for the strings to load to add the rest."""
        return AppSettings._parse_default_blueprints_seed(
            AppSettings.settings().value(AppSettings.DEFAULT_BLUEPRINTS_SEED, "", type=str)
        )

    @staticmethod
    def set_default_blueprints_seed(seeded, pending: bool) -> None:
        """Persist the starter-blueprint seed marker (#416)."""
        AppSettings.settings().setValue(
            AppSettings.DEFAULT_BLUEPRINTS_SEED,
            AppSettings._encode_default_blueprints_seed(seeded, pending),
        )
        AppSettings.settings().sync()

    @staticmethod
    def get_tutorial_completed_version() -> str:
        """App version string that last completed the guided tour, or '' if never."""
        return AppSettings.settings().value(AppSettings.TUTORIAL_COMPLETED_VERSION, "")

    @staticmethod
    def set_tutorial_completed_version(version: str) -> None:
        """Record that the guided tour was completed for *version*."""
        AppSettings.settings().setValue(AppSettings.TUTORIAL_COMPLETED_VERSION, version)
        AppSettings.settings().sync()

    @staticmethod
    def get_eula_accepted_version() -> int:
        """EULA version this install accepted, or 0 if none. Setup writes it
        as a string, so any value that is not a whole number reads as 0."""
        value = AppSettings.settings().value(AppSettings.EULA_ACCEPTED_VERSION, 0)
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def set_eula_accepted_version(version: int) -> None:
        """Record that this install accepted EULA *version*."""
        AppSettings.settings().setValue(AppSettings.EULA_ACCEPTED_VERSION, int(version))
        AppSettings.settings().sync()

    @staticmethod
    def get_whats_new_seen_version() -> str:
        """App version whose What's New dialog was last shown, or '' if never."""
        return AppSettings.settings().value(AppSettings.WHATS_NEW_SEEN_VERSION, "")

    @staticmethod
    def set_whats_new_seen_version(version: str) -> None:
        """Record that the What's New dialog was shown for *version*."""
        AppSettings.settings().setValue(AppSettings.WHATS_NEW_SEEN_VERSION, version)
        AppSettings.settings().sync()

    @staticmethod
    def get_tutorial_disabled() -> bool:
        """When True, the tutorial never auto-launches (Config tab opt-out)."""
        return AppSettings.settings().value(AppSettings.TUTORIAL_DISABLED, False, type=bool)

    @staticmethod
    def set_tutorial_disabled(disabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.TUTORIAL_DISABLED, bool(disabled))
        AppSettings.settings().sync()

    @staticmethod
    def get_minimize_to_tray() -> bool:
        """When True, minimizing hides the window in the system tray instead
        of the taskbar (Config tab opt-in, src/gui/tray.py)."""
        return AppSettings.settings().value(AppSettings.MINIMIZE_TO_TRAY, False, type=bool)

    @staticmethod
    def set_minimize_to_tray(enabled: bool) -> None:
        AppSettings.settings().setValue(AppSettings.MINIMIZE_TO_TRAY, bool(enabled))
        AppSettings.settings().sync()

    @staticmethod
    def feature_key(name: str) -> str:
        """The settings key of one of ``FEATURES``."""
        if name not in AppSettings.FEATURES:
            raise KeyError(name)
        return AppSettings.FEATURE_KEY_PREFIX + name

    @staticmethod
    def get_feature_on(name: str) -> bool:
        """Whether the feature *name* (one of ``FEATURES``) is on. On until
        the player turns it off."""
        return AppSettings.settings().value(AppSettings.feature_key(name), True, type=bool)

    @staticmethod
    def set_feature_on(name: str, on: bool) -> None:
        AppSettings.settings().setValue(AppSettings.feature_key(name), bool(on))
        AppSettings.settings().sync()

    @staticmethod
    def get_features_on() -> dict:
        """{feature: on} for every one of ``FEATURES``."""
        return {name: AppSettings.get_feature_on(name) for name in AppSettings.FEATURES}

    @staticmethod
    def get_tray_notice_shown() -> bool:
        """Whether the one-time "still running" notice has been shown, so it
        comes on the first trip to the tray only (src/gui/tray.py)."""
        return AppSettings.settings().value(AppSettings.TRAY_NOTICE_SHOWN, False, type=bool)

    @staticmethod
    def set_tray_notice_shown(shown: bool) -> None:
        AppSettings.settings().setValue(AppSettings.TRAY_NOTICE_SHOWN, bool(shown))
        AppSettings.settings().sync()

    @staticmethod
    def get_base_global_path() -> str:
        """Get legacy base global path (for backward compatibility).

        This is deprecated. Use get_source_path(SOURCE_GLOBAL) instead.
        """
        return AppSettings.settings().value(AppSettings.BASE_GLOBAL_PATH, "")

    @staticmethod
    def set_base_global_path(path: str) -> None:
        """Set legacy base global path (for backward compatibility).

        This is deprecated. Use set_source_path(SOURCE_GLOBAL, path) instead.
        """
        AppSettings.settings().setValue(AppSettings.BASE_GLOBAL_PATH, path)

    @staticmethod
    def get_vehicles_path() -> str:
        """Get path to vehicles.ini."""
        return AppSettings.settings().value(AppSettings.VEHICLES_PATH, "")

    @staticmethod
    def set_vehicles_path(path: str) -> None:
        """Set path to vehicles.ini."""
        AppSettings.settings().setValue(AppSettings.VEHICLES_PATH, path)

    @staticmethod
    def get_last_overrides_path() -> str:
        """Get last directory used for overrides."""
        return AppSettings.settings().value(AppSettings.LAST_OVERRIDES_PATH, "")

    @staticmethod
    def set_last_overrides_path(path: str) -> None:
        """Set last directory used for overrides."""
        AppSettings.settings().setValue(AppSettings.LAST_OVERRIDES_PATH, path)

    @staticmethod
    def _read_legacy_installer_sc_directory() -> "str | None":
        """Return the raw ``sc_directory`` value the older installer flow
        wrote to the registry, or ``None`` if the key is absent/unreadable.

        Shared by `get_game_install_path()` and `get_sc_install_root()` —
        both used to carry their own copy of this same registry read
        (identical path + value name), each interpreting the raw value
        differently (one keeps a channel-suffixed path as-is, the other
        strips to the root). ``WindowsError`` is just an alias of `OSError`
        in Python 3, so catching the latter covers both.
        """
        try:
            reg_path = r'Software\Osiris DevWorks\SC Localization Editor'
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as registry_key:
                sc_directory, _ = winreg.QueryValueEx(registry_key, 'sc_directory')
            return sc_directory or None
        except OSError:
            return None

    @staticmethod
    def get_game_install_path() -> str:
        """Return the install path of the **active channel**.

        Post 0.9.3 this resolves as ``{sc_install_root}\\{active_channel}``.
        Kept under the old name so existing callers (which assume "the"
        game install path means the active channel) still work; there's no
        semantic change for pre-channel-aware code paths that always
        operated on LIVE.

        Falls back to the legacy ``GAME_INSTALL_PATH`` stored value, and
        then to the installer-written registry key, for users whose
        settings haven't been through :meth:`migrate_game_path_to_channel_layout`
        yet (should be a vanishingly small window — the migrator runs at
        ``main()`` startup).
        """
        root = AppSettings.settings().value(AppSettings.SC_INSTALL_ROOT, "")
        if root:
            return str(Path(root) / AppSettings.get_active_channel())

        # Legacy path stored under the old key.
        saved = AppSettings.settings().value(AppSettings.GAME_INSTALL_PATH, "")
        if saved:
            if _path_ends_in_channel(saved):
                # Ends with a channel name — trust it.
                return saved
            # Doesn't end with a channel name — might be a stale root.
            # Only trust it if it actually contains channel subdirs.
            if _is_valid_sc_root(saved):
                return saved

        # Installer-written registry key (older flow).
        sc_directory = AppSettings._read_legacy_installer_sc_directory()
        if sc_directory:
            if _path_ends_in_channel(sc_directory):
                AppSettings.settings().setValue(AppSettings.GAME_INSTALL_PATH, sc_directory)
                return sc_directory
            if _is_valid_sc_root(sc_directory):
                AppSettings.settings().setValue(AppSettings.GAME_INSTALL_PATH, sc_directory)
                return sc_directory

        root = _scan_common_sc_install_locations()
        if root:
            result = str(Path(root) / AppSettings.get_active_channel())
            # _scan_common_sc_install_locations only proves SOME channel
            # folder exists at this root (via _is_valid_sc_root) — not
            # necessarily the active one. Caching a path the active
            # channel doesn't actually have would just get discarded by
            # whatever reads it next, forcing a rescan anyway; skip the
            # write so a later channel switch (or the channel actually
            # appearing after an install) gets a fresh scan instead of a
            # stale miss.
            if Path(result).is_dir():
                AppSettings.settings().setValue(AppSettings.GAME_INSTALL_PATH, result)
            return result

        return ""

    @staticmethod
    def get_game_version() -> str:
        """Get Star Citizen game version from build_manifest.id.

        Returns:
            Version string (e.g., "4.7.176.58286") or empty string if not found/invalid
        """
        import json
        game_path = AppSettings.get_game_install_path()
        if not game_path:
            return ""

        manifest_path = Path(game_path) / "build_manifest.id"
        if not manifest_path.exists():
            return ""

        try:
            with open(manifest_path, 'r') as f:
                data = json.load(f)
                version = data.get("Data", {}).get("Version", "")
                return version
        except Exception as e:
            logger.debug(f"Could not read game version from {manifest_path}: {e}")
            return ""

    @staticmethod
    def set_game_install_path(path: str) -> None:
        """Set Star Citizen install path."""
        AppSettings.settings().setValue(AppSettings.GAME_INSTALL_PATH, path)

    @staticmethod
    def get_auto_write_enabled() -> bool:
        """Get auto-write to game enabled flag."""
        return AppSettings.settings().value(AppSettings.AUTO_WRITE_ENABLED, False, type=bool)

    @staticmethod
    def set_auto_write_enabled(enabled: bool) -> None:
        """Set auto-write to game enabled flag."""
        AppSettings.settings().setValue(AppSettings.AUTO_WRITE_ENABLED, enabled)

    @staticmethod
    def _encode_qbytes(value) -> str:
        """Encode a QByteArray / bytes as a base64 ASCII string.

        Window geometry/state come from QWidget.saveGeometry()/saveState() as
        QByteArray. QSettings stores those natively, but the portable backend
        (JsonSettings) json.dumps its store, and a QByteArray isn't
        JSON-serialisable — storing it raw crashed portable-mode close (#141).
        Base64 text round-trips through both backends.
        """
        if not value:
            return ""
        try:
            return base64.b64encode(bytes(value)).decode("ascii")
        except (TypeError, ValueError):
            return ""

    @staticmethod
    def _decode_qbytes(value) -> bytes:
        """Inverse of _encode_qbytes. Tolerates a legacy raw QByteArray / bytes
        value stored in the registry by builds before the base64 change, so
        existing registry installs keep their saved geometry on upgrade."""
        if not value:
            return b""
        if isinstance(value, str):
            try:
                return base64.b64decode(value.encode("ascii"))
            except (ValueError, TypeError):
                return b""
        try:
            return bytes(value)  # legacy QByteArray / bytes from the registry
        except (TypeError, ValueError):
            return b""

    @staticmethod
    def get_window_geometry() -> bytes:
        """Get saved window geometry."""
        return AppSettings._decode_qbytes(
            AppSettings.settings().value(AppSettings.WINDOW_GEOMETRY, "")
        )

    @staticmethod
    def set_window_geometry(geometry) -> None:
        """Save window geometry (stored as base64 text; see _encode_qbytes)."""
        AppSettings.settings().setValue(
            AppSettings.WINDOW_GEOMETRY, AppSettings._encode_qbytes(geometry)
        )

    @staticmethod
    def get_window_screen() -> str:
        """The saved monitor record (JSON text), or "" when none was saved."""
        value = AppSettings.settings().value(AppSettings.WINDOW_SCREEN, "")
        return value if isinstance(value, str) else ""

    @staticmethod
    def set_window_screen(record: str) -> None:
        """Save the monitor record the window was closed on."""
        AppSettings.settings().setValue(AppSettings.WINDOW_SCREEN, record)

    @staticmethod
    def get_window_state() -> bytes:
        """Get saved window state."""
        return AppSettings._decode_qbytes(
            AppSettings.settings().value(AppSettings.WINDOW_STATE, "")
        )

    @staticmethod
    def set_window_state(state) -> None:
        """Save window state (stored as base64 text; see _encode_qbytes)."""
        AppSettings.settings().setValue(
            AppSettings.WINDOW_STATE, AppSettings._encode_qbytes(state)
        )

    @staticmethod
    def reset_window_layout() -> None:
        """Forget every persisted size: window geometry, dock/toolbar layout,
        String Editor column widths and the width of its editor.

        Backs the "Reset Window Proportions" action. Removing the keys rather
        than writing defaults into them is deliberate — absence is what the
        rest of the code already treats as "never customised", so the window
        falls back to its mode-driven size and the table recomputes its
        column layout, exactly as on a fresh install. Touches nothing else:
        game paths, language, and localization data are unaffected.
        """
        settings = AppSettings.settings()
        for key in (AppSettings.WINDOW_GEOMETRY,
                    AppSettings.WINDOW_SCREEN,
                    AppSettings.WINDOW_STATE,
                    AppSettings.STRING_COLUMN_WIDTHS,
                    AppSettings.STRING_EDITOR_SPLIT,
                    AppSettings.STRING_NAME_WIDTH):
            settings.remove(key)
        settings.sync()

    @staticmethod
    def get_string_view() -> str:
        """Which of the String Editor's ``STRING_VIEWS`` shows."""
        return AppSettings._get_choice(AppSettings.STRING_VIEW, AppSettings.STRING_VIEWS,
                                       AppSettings.STRING_VIEW_LIST)

    @staticmethod
    def set_string_view(view: str) -> None:
        AppSettings._set_choice(AppSettings.STRING_VIEW, view, AppSettings.STRING_VIEWS,
                                AppSettings.STRING_VIEW_LIST)

    @staticmethod
    def get_string_column_widths() -> list[int]:
        """Return saved String Editor column widths, or [] if never set.

        An empty list means the user has never resized a column, and the
        table computes its default layout from the current window and data
        instead. That is what makes every fresh install open identically
        while still letting a user's own widths stick once they set them.
        """
        return AppSettings._get_sizes(AppSettings.STRING_COLUMN_WIDTHS)

    @staticmethod
    def set_string_column_widths(widths) -> None:
        """Persist String Editor column widths (list of pixel ints)."""
        AppSettings._set_sizes(AppSettings.STRING_COLUMN_WIDTHS, widths)

    @staticmethod
    def get_string_editor_split() -> list[int]:
        """How wide the String Editor's rows and its editor are beside each
        other, or [] while the user has not dragged the line between them."""
        return AppSettings._get_sizes(AppSettings.STRING_EDITOR_SPLIT)

    @staticmethod
    def set_string_editor_split(sizes) -> None:
        AppSettings._set_sizes(AppSettings.STRING_EDITOR_SPLIT, sizes)

    @staticmethod
    def get_string_name_width() -> int:
        """How wide the names are in the String Editor's list, 0 while the user
        has not dragged them."""
        return next(iter(AppSettings._get_sizes(AppSettings.STRING_NAME_WIDTH)), 0)

    @staticmethod
    def set_string_name_width(width: int) -> None:
        AppSettings._set_sizes(AppSettings.STRING_NAME_WIDTH, [width])

    @staticmethod
    def _get_sizes(key: str) -> list[int]:
        """A saved list of pixel sizes, [] if never set.

        Stored as a JSON list string for the same reason as get_owned_items:
        a raw Python list round-trips through the registry as a QStringList.
        Any non-int or malformed value degrades to [] rather than raising —
        a corrupt setting must never stop the table from being built.
        """
        return AppSettings.parse_sizes(AppSettings.settings().value(key, "", type=str))

    @staticmethod
    def parse_sizes(raw: str) -> list[int]:
        """The sizes in the text :meth:`_set_sizes` saves, [] for anything
        else, a size no screen has included. Never raises."""
        if not raw:
            return []
        try:
            sizes = json.loads(raw)
            sizes = [int(size) for size in sizes] if isinstance(sizes, list) else []
        except (ValueError, TypeError, OverflowError):
            return []
        return sizes if all(0 <= size <= LARGEST_PX for size in sizes) else []

    @staticmethod
    def _set_sizes(key: str, sizes) -> None:
        """Save a list of pixel sizes.

        Defensive for the same reason the getter is, and more so: this runs
        from closeEvent, so an unhandled coercion error here would surface
        while the window is shutting down. A layout that can't be stored is
        dropped, which just means its default is computed again next launch.
        """
        import json
        try:
            cleaned = [int(size) for size in sizes]
        except (TypeError, ValueError):
            logger.warning("Discarding unstorable sizes for %s: %r", key, sizes)
            return
        AppSettings.settings().setValue(key, json.dumps(cleaned))
        AppSettings.settings().sync()

    @staticmethod
    def get_source_path(source_name: str) -> str:
        """Get path/URL for a data source.

        Args:
            source_name: One of SOURCE_GLOBAL, SOURCE_CONTRACTS, SOURCE_COMPONENTS, SOURCE_SHIPS, SOURCE_USER

        Returns:
            Path or URL string, empty string if not set
        """
        key = f"{AppSettings.DATA_SOURCES_PREFIX}/{source_name}/path"
        return AppSettings.settings().value(key, "")

    @staticmethod
    def set_source_path(source_name: str, path: str) -> None:
        """Set path/URL for a data source.

        Args:
            source_name: One of SOURCE_GLOBAL, SOURCE_CONTRACTS, SOURCE_COMPONENTS, SOURCE_SHIPS, SOURCE_USER
            path: File path or URL
        """
        key = f"{AppSettings.DATA_SOURCES_PREFIX}/{source_name}/path"
        AppSettings.settings().setValue(key, path)

    @staticmethod
    def is_source_enabled(source_name: str) -> bool:
        """Check if a data source is enabled.

        Args:
            source_name: One of SOURCE_GLOBAL, SOURCE_CONTRACTS, SOURCE_COMPONENTS, SOURCE_SHIPS, SOURCE_USER

        Returns:
            True if enabled, False otherwise. Defaults to True for Global and User, False for others.
        """
        key = f"{AppSettings.DATA_SOURCES_PREFIX}/{source_name}/enabled"
        # Default: Global and User always enabled, others disabled
        default = source_name in [AppSettings.SOURCE_GLOBAL, AppSettings.SOURCE_USER]
        return AppSettings.settings().value(key, default, type=bool)

    @staticmethod
    def set_source_enabled(source_name: str, enabled: bool) -> None:
        """Enable or disable a data source.

        Args:
            source_name: One of SOURCE_GLOBAL, SOURCE_CONTRACTS, SOURCE_COMPONENTS, SOURCE_SHIPS, SOURCE_USER
            enabled: True to enable, False to disable
        """
        key = f"{AppSettings.DATA_SOURCES_PREFIX}/{source_name}/enabled"
        AppSettings.settings().setValue(key, enabled)

    @staticmethod
    def get_merge_hierarchy() -> list:
        """Get the merge hierarchy (ordered list of source names).

        Returns:
            List of source names in merge order, e.g. ["global", "user"]
        """
        default = [AppSettings.SOURCE_GLOBAL, AppSettings.SOURCE_USER]
        value = AppSettings.settings().value(AppSettings.MERGE_HIERARCHY, default)
        # Handle QVariant/list conversion
        if isinstance(value, str):
            # If stored as comma-separated string, split it
            return value.split(",") if value else default
        return value if value else default

    @staticmethod
    def set_merge_hierarchy(hierarchy: list) -> None:
        """Set the merge hierarchy (ordered list of source names).

        Args:
            hierarchy: List of source names in merge order
        """
        AppSettings.settings().setValue(AppSettings.MERGE_HIERARCHY, hierarchy)

    @staticmethod
    def get_source_auto_update(source_name: str) -> bool:
        """Check if auto-update is enabled for a source.

        Args:
            source_name: One of SOURCE_GLOBAL, SOURCE_CONTRACTS, SOURCE_COMPONENTS, SOURCE_SHIPS
            (SOURCE_USER does not support auto-update)

        Returns:
            True if auto-update enabled, False otherwise. Defaults to True.
        """
        if source_name == AppSettings.SOURCE_USER:
            return False  # User source never auto-updates
        key = f"{AppSettings.SOURCE_AUTO_UPDATE_PREFIX}/{source_name}"
        return AppSettings.settings().value(key, True, type=bool)

    @staticmethod
    def set_source_auto_update(source_name: str, enabled: bool) -> None:
        """Enable or disable auto-update for a source.

        Args:
            source_name: One of SOURCE_GLOBAL, SOURCE_CONTRACTS, SOURCE_COMPONENTS, SOURCE_SHIPS
            enabled: True to auto-update, False to disable
        """
        if source_name == AppSettings.SOURCE_USER:
            return  # Cannot change auto-update for User source
        key = f"{AppSettings.SOURCE_AUTO_UPDATE_PREFIX}/{source_name}"
        AppSettings.settings().setValue(key, enabled)

    # One-shot marker for migrate_remove_retired_url_sources(). Versioned
    # so the migration can pick up new retired source names in later
    # releases without being blocked by an earlier run's marker. Always bump
    # the version when expanding RETIRED_URL_SOURCE_NAMES — the prior marker
    # stays in the registry but is ignored.
    #
    # v3 (1.3.1): re-runs to prune orphan hierarchy entries that v2 left
    # behind. v2 correctly handled URL-backed and orphan-no-path entries
    # in the same pass, but users who had a stored local path at v2-run
    # time (later cleared, leaving an orphan hierarchy slot with no path)
    # didn't get re-cleaned. v3 re-runs the (idempotent) prune so those
    # tail-end orphans surface and get removed. Local-path overrides are
    # still preserved — the URL-vs-local guard inside the migrator is
    # unchanged.
    RETIRED_URL_SOURCES_PRUNED = "_retired_url_sources_pruned_v3"

    # Sources that were retired in 0.7.0 when the app moved to local Data.p4k
    # extraction + locally-generated *_enhancements.ini files. New installs
    # don't get them; existing installs with these sources still in their
    # registry get them pruned by migrate_remove_retired_url_sources().
    RETIRED_URL_SOURCE_NAMES = (
        SOURCE_CONTRACTS,
        SOURCE_COMPONENTS,
        SOURCE_SHIPS,
        SOURCE_COMMODITIES,
        SOURCE_GEAR,
    )

    @staticmethod
    def migrate_legacy_settings() -> None:
        """Initialize default sources for a fresh install.

        Despite the name, this is the "set defaults if no settings exist"
        function — it short-circuits if the global source has already been
        registered. It seeds only the two sources the app actually uses:

          * ``global`` — locally-cached ``base.ini`` from Data.p4k extraction
          * ``user``   — per-channel ``user.ini`` (created lazily on first edit)

        The ``enhancements`` source is dynamically injected by
        :func:`load_sources_from_settings` based on which enhancement
        categories the user has enabled — it doesn't need a registry entry.

        The 0.x defaults registered four extra URL-based sources
        (contracts/components/ships/commodities) pointing at a ``data/``
        folder that was retired in 0.7.0. Those are no longer registered for
        new installs, and existing installs are cleaned up by
        :func:`migrate_remove_retired_url_sources`.
        """
        settings = AppSettings.settings()

        # Idempotence: check the global source registration as the marker.
        # (Pre-1.0 the marker was the contracts source — that key may still
        # exist on upgraders but the dedicated retired-source migrator below
        # will remove it on the same launch.)
        if settings.value(f"{AppSettings.DATA_SOURCES_PREFIX}/{AppSettings.SOURCE_GLOBAL}/path"):
            return

        # Global: locally-cached base.ini, populated by P4K extraction.
        global_local_path = str(AppSettings.get_cache_dir() / 'base.ini')
        AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, global_local_path)
        AppSettings.set_source_enabled(AppSettings.SOURCE_GLOBAL, True)
        AppSettings.set_source_auto_update(AppSettings.SOURCE_GLOBAL, False)

        # User: per-channel user.ini.
        user_path = str(AppSettings.get_user_ini_path())
        AppSettings.set_source_path(AppSettings.SOURCE_USER, user_path)

        # Default hierarchy: global → user. The enhancements source is
        # auto-inserted between them at load time when its files exist.
        AppSettings.set_merge_hierarchy(
            [AppSettings.SOURCE_GLOBAL, AppSettings.SOURCE_USER]
        )

    @staticmethod
    def migrate_remove_retired_url_sources() -> bool:
        """One-shot prune of the four URL-based sources retired in 0.7.0.

        Pre-1.0 ``migrate_legacy_settings()`` registered ``contracts``,
        ``components``, ``ships``, and ``commodities`` pointing at a
        ``data/<name>.ini`` folder in the GitHub repo. That folder was
        retired in 0.7.0 when the app switched to local Data.p4k extraction
        + locally-generated ``*_enhancements.ini``, so those URLs have been
        404-ing silently for ~10 versions and produce zero-key rows in the
        Merge Preview.

        For each retired source name:
          * if its registered path is a URL (the original default state),
            delete the source's registry entries and remove it from the
            merge hierarchy;
          * if its path is a local file (rare — user manually re-pointed
            it at their own INI), leave it alone.

        Marker-gated via :data:`RETIRED_URL_SOURCES_PRUNED` so this runs
        exactly once per user.

        Returns:
            True if any source was actually removed, False if the migration
            had already run or there was nothing to clean up.
        """
        settings = AppSettings.settings()
        if settings.value(AppSettings.RETIRED_URL_SOURCES_PRUNED, False, type=bool):
            return False

        # First pass: figure out which retired sources to prune. A source is
        # eligible if EITHER its registry path is a URL (the original default
        # state) OR it's in the merge hierarchy with no path stored at all
        # (orphan hierarchy entry — happens when an even earlier version
        # added the name to the hierarchy without a per-source registration).
        # Sources with a local-file path are preserved (rare user override).
        prior_hierarchy = AppSettings.get_merge_hierarchy()
        in_hierarchy = set(prior_hierarchy)
        prune: list[str] = []
        for source_name in AppSettings.RETIRED_URL_SOURCE_NAMES:
            path = AppSettings.get_source_path(source_name)
            if path and not (path.startswith('http://') or path.startswith('https://')):
                logger.info(
                    f"Skipping retired-source prune for {source_name}: "
                    f"path is local ({path}), not a URL — preserving user override"
                )
                continue
            if not path and source_name not in in_hierarchy:
                # No path AND not in hierarchy — nothing to prune for this one.
                continue
            prune.append(source_name)

        for source_name in prune:
            # Nuke every key under data_sources/<name>/... (no-op if no path
            # was registered, which is fine — Qt's remove() on a missing key
            # is idempotent).
            settings.remove(f"{AppSettings.DATA_SOURCES_PREFIX}/{source_name}")

        if prune:
            new_hierarchy = [s for s in prior_hierarchy if s not in prune]
            if new_hierarchy != prior_hierarchy:
                AppSettings.set_merge_hierarchy(new_hierarchy)
            logger.info(
                f"Pruned retired URL-based sources: {prune} — "
                f"these defunct defaults from pre-0.7.0 produce no data and "
                f"have been removed from the merge hierarchy"
            )

        settings.setValue(AppSettings.RETIRED_URL_SOURCES_PRUNED, True)
        return bool(prune)

    @staticmethod
    def migrate_global_to_p4k_local() -> bool:
        """Migrate global source from any remote URL to local cached base.ini (v0.6.0+).

        For existing users whose Global source still points to MrKraken, BeltaKoda,
        or any other remote URL: switch to local cache path and disable auto-update
        so the file is managed by P4K extraction instead of remote download.

        Returns:
            True if migration was performed, False if already using local path.
        """
        current_path = AppSettings.get_source_path(AppSettings.SOURCE_GLOBAL)
        if current_path.startswith('http'):
            local_path = str(AppSettings.get_cache_dir() / 'base.ini')
            AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, local_path)
            AppSettings.set_source_auto_update(AppSettings.SOURCE_GLOBAL, False)
            logger.info("Migrated global source from remote URL to local P4K cache path")
            return True
        return False





    @staticmethod
    def _resolve_docs_base() -> Path:
        """Resolve the real Documents root (honors OneDrive redirection)."""
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
            )
            docs_path = Path(winreg.QueryValueEx(key, "Personal")[0])
            winreg.CloseKey(key)
        except (WindowsError, OSError):
            docs_path = Path.home() / "Documents"
        return docs_path

    # ── Registry appname migration (0.9.0 rebrand) ──────────────────────────
    # Rebrand moved the product name from "SC Localization Editor" to
    # "Smart Citizen" in 0.9.0. The Documents folder got renamed back then
    # (see migrate_docs_folder_rename). The registry node was left alone
    # to preserve existing users' settings, which meant fresh-eyes readers
    # kept seeing the old name under HKCU. The helpers below perform a
    # one-shot copy from the legacy node to the new node, then delete the
    # old subtree. A marker value (_MIGRATION_MARKER) short-circuits
    # subsequent runs so this is cheap on every startup.

    _MIGRATION_MARKER = "_migrated_from_legacy_appname"

    @staticmethod
    def migrate_registry_appname() -> None:
        r"""Copy HKCU\Software\<ORG>\SC Localization Editor → HKCU\Software\<ORG>\Smart Citizen.

        Must run **before** any ``AppSettings.settings()`` call — QSettings
        under the new APP_NAME would otherwise read from an empty node and
        silently lose every saved preference (themes, paths, favorites,
        window geometry, the USER_DATA_DIR override, etc.).

        Idempotent: a marker value written under the new node on first
        success prevents re-migration on every startup. Fresh installs
        (no legacy node present) stamp the marker directly so the check
        stays cheap.
        """
        org = AppSettings.ORG_NAME
        old_path = rf"SOFTWARE\{org}\{AppSettings._LEGACY_APP_NAME}"
        new_path = rf"SOFTWARE\{org}\{AppSettings.APP_NAME}"

        # Fast-path: marker already set → nothing to do.
        if AppSettings._reg_has_marker(new_path, AppSettings._MIGRATION_MARKER):
            return

        # No legacy node present — this is a fresh install (or an already-
        # cleaned-up migration where the marker was somehow lost). Stamp
        # the marker so future runs short-circuit.
        if not AppSettings._reg_key_exists(old_path):
            AppSettings._reg_write_marker(new_path, AppSettings._MIGRATION_MARKER)
            return

        logger.info(
            f"Migrating registry settings "
            f"HKCU\\{old_path}  →  HKCU\\{new_path}"
        )
        try:
            AppSettings._reg_copy_tree(old_path, new_path)
            AppSettings._reg_write_marker(new_path, AppSettings._MIGRATION_MARKER)
            AppSettings._reg_delete_tree(old_path)
            logger.info("Registry migration complete — legacy node removed")
        except OSError as e:
            # Leave the marker unset so we retry next launch. Log loudly
            # so any partial migration is visible in the Log tab.
            logger.error(f"Registry migration failed: {e}", exc_info=True)

    @staticmethod
    def _reg_key_exists(path: str) -> bool:
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ)
            winreg.CloseKey(k)
            return True
        except FileNotFoundError:
            return False

    @staticmethod
    def _reg_has_marker(path: str, marker: str) -> bool:
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ)
        except FileNotFoundError:
            return False
        try:
            winreg.QueryValueEx(k, marker)
            return True
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(k)

    @staticmethod
    def _reg_write_marker(path: str, marker: str) -> None:
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, path)
        try:
            winreg.SetValueEx(k, marker, 0, winreg.REG_SZ, "1")
        finally:
            winreg.CloseKey(k)

    @staticmethod
    def _reg_copy_tree(src_path: str, dst_path: str) -> None:
        """Recursive copy of every value and subkey from src to dst under HKCU.

        Preserves value types (REG_SZ / REG_DWORD / REG_BINARY / REG_MULTI_SZ
        / REG_EXPAND_SZ) by passing EnumValue's returned type directly to
        SetValueEx. Creates dst and its subtree as needed.
        """
        src = winreg.OpenKey(winreg.HKEY_CURRENT_USER, src_path, 0, winreg.KEY_READ)
        dst = winreg.CreateKey(winreg.HKEY_CURRENT_USER, dst_path)
        try:
            # Values at this level
            i = 0
            while True:
                try:
                    name, data, vtype = winreg.EnumValue(src, i)
                except OSError:
                    break
                # Skip the marker if it happens to exist on the source side
                # (shouldn't, but defensive against manual registry edits).
                if name != AppSettings._MIGRATION_MARKER:
                    winreg.SetValueEx(dst, name, 0, vtype, data)
                i += 1
            # Recurse into subkeys
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(src, i)
                except OSError:
                    break
                AppSettings._reg_copy_tree(
                    f"{src_path}\\{sub}", f"{dst_path}\\{sub}"
                )
                i += 1
        finally:
            winreg.CloseKey(src)
            winreg.CloseKey(dst)

    @staticmethod
    def _reg_delete_tree(path: str) -> None:
        """Depth-first delete of an HKCU subtree (winreg.DeleteKey refuses
        to remove a key that still has children, so we strip leaves first)."""
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS
            )
        except FileNotFoundError:
            return
        try:
            while True:
                try:
                    sub = winreg.EnumKey(key, 0)
                except OSError:
                    break
                AppSettings._reg_delete_tree(f"{path}\\{sub}")
        finally:
            winreg.CloseKey(key)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass

    @staticmethod
    def migrate_docs_folder_rename() -> None:
        r"""Rename legacy Documents\SC Localization Editor\ → Documents\Smart Citizen\.

        Safe to call on every startup — only acts when the old folder exists
        and the new one does not. The installer handles this on upgrade; this
        path covers dev runs and anyone who bypassed the installer.
        """
        docs = AppSettings._resolve_docs_base()
        old_dir = docs / "SC Localization Editor"
        new_dir = docs / "Smart Citizen"
        if old_dir.exists() and not new_dir.exists():
            try:
                old_dir.rename(new_dir)
                logger.info(f"Renamed data folder: {old_dir} → {new_dir}")
            except OSError as e:
                logger.warning(f"Could not rename data folder {old_dir}: {e}")

    @staticmethod
    def migrate_game_path_to_channel_layout() -> None:
        r"""One-shot migration to the 0.9.3 channel-aware layout.

        Two orthogonal bits of migration happen here; both are idempotent
        and short-circuited by a single marker (:data:`CHANNEL_LAYOUT_MIGRATED`)
        so every subsequent launch no-ops cheaply.

        **Registry side:** if ``GAME_INSTALL_PATH`` is set but ``SC_INSTALL_ROOT``
        isn't, split the stored path on a trailing ``\{CHANNEL}`` suffix and
        record the parent as ``SC_INSTALL_ROOT``. ``ACTIVE_CHANNEL`` is set
        to the stripped channel name (``LIVE`` when the stored path has no
        recognizable channel suffix — matches pre-0.9.3 behavior).

        **Filesystem side:** if ``Documents\Smart Citizen\`` contains the
        old flat layout (``base.ini`` / ``cache\`` / ``backups\`` / ``user.ini``)
        and no ``LIVE\`` (or other channel) subfolder exists, move those
        entries into a new ``LIVE\`` subfolder so every path helper starts
        resolving channel-scoped. Skips anything that looks like a channel
        directory, the migration marker, and the registry mirror files,
        leaving unrelated files untouched.

        Failures during the filesystem move are logged but not raised — the
        app degrades to "user re-runs Extract" at worst rather than
        crashing at startup.
        """
        settings = AppSettings.settings()
        if settings.value(AppSettings.CHANNEL_LAYOUT_MIGRATED, False, type=bool):
            return

        # --- Registry: split GAME_INSTALL_PATH into SC_INSTALL_ROOT + ACTIVE_CHANNEL
        if not settings.value(AppSettings.SC_INSTALL_ROOT, ""):
            legacy = settings.value(AppSettings.GAME_INSTALL_PATH, "")
            if legacy:
                legacy_path = Path(legacy)
                tail = legacy_path.name.upper()
                channels_upper = {c.upper(): c for c in AppSettings.AVAILABLE_CHANNELS}
                if tail in channels_upper:
                    settings.setValue(AppSettings.SC_INSTALL_ROOT, str(legacy_path.parent))
                    settings.setValue(AppSettings.ACTIVE_CHANNEL, channels_upper[tail])
                    logger.info(
                        f"Migrated GAME_INSTALL_PATH {legacy!r} → "
                        f"SC_INSTALL_ROOT={legacy_path.parent}, "
                        f"ACTIVE_CHANNEL={channels_upper[tail]}"
                    )
                else:
                    settings.setValue(AppSettings.SC_INSTALL_ROOT, legacy)
                    settings.setValue(AppSettings.ACTIVE_CHANNEL, AppSettings.DEFAULT_CHANNEL)
                    logger.info(
                        f"Migrated GAME_INSTALL_PATH {legacy!r} (no channel suffix) → "
                        f"SC_INSTALL_ROOT={legacy}, ACTIVE_CHANNEL={AppSettings.DEFAULT_CHANNEL}"
                    )

        if not settings.value(AppSettings.ACTIVE_CHANNEL, ""):
            settings.setValue(AppSettings.ACTIVE_CHANNEL, AppSettings.DEFAULT_CHANNEL)

        # --- Filesystem: move flat layout into a {active_channel}/ subfolder
        root = AppSettings.get_user_data_dir()
        channels_upper = {c.upper() for c in AppSettings.AVAILABLE_CHANNELS}

        # Whether a channel subfolder has any *real* content (files or nested
        # dirs) vs. just being an empty shell auto-created by a path helper's
        # ``mkdir(exist_ok=True)`` — the latter shouldn't block migration.
        def _has_content(p: Path) -> bool:
            try:
                for sub in p.rglob("*"):
                    if sub.is_file():
                        return True
            except OSError:
                return False
            return False

        populated_channel_dirs = [
            p for p in (root.iterdir() if root.exists() else [])
            if p.is_dir() and p.name.upper() in channels_upper and _has_content(p)
        ]

        if populated_channel_dirs:
            logger.info(
                f"Populated channel subfolders already present under {root}: "
                f"{[p.name for p in populated_channel_dirs]}; skipping filesystem migration"
            )
        else:
            target_channel = settings.value(AppSettings.ACTIVE_CHANNEL, AppSettings.DEFAULT_CHANNEL)
            target_dir = root / target_channel
            moved = []
            skipped = []
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
                for entry in list(root.iterdir()):
                    if entry == target_dir:
                        continue
                    # Skip anything that matches another channel name — either
                    # a populated sibling channel dir (bail above caught that)
                    # or an empty shell for a different channel (we leave
                    # alone; the current active channel is the only migration
                    # target).
                    if entry.is_dir() and entry.name.upper() in channels_upper:
                        skipped.append(entry.name)
                        continue
                    try:
                        # If the target already has an entry of the same name
                        # (e.g. empty ``LIVE\cache\`` auto-created by a path
                        # helper before the migrator ran), merge by moving
                        # the flat entry's contents into the existing target
                        # and then removing the now-empty flat dir.
                        dest = target_dir / entry.name
                        if dest.exists():
                            if entry.is_dir() and dest.is_dir():
                                for child in list(entry.iterdir()):
                                    try:
                                        child.rename(dest / child.name)
                                    except OSError as move_err:
                                        logger.warning(
                                            f"Could not merge {child} into {dest}: {move_err}"
                                        )
                                try:
                                    entry.rmdir()  # now empty
                                except OSError:
                                    pass
                                moved.append(f"{entry.name}/* → {dest}")
                                continue
                            # File-vs-file or mismatched-type collision —
                            # skip with a warning; user keeps both copies.
                            logger.warning(
                                f"Migration skipped {entry} — target {dest} already exists"
                            )
                            skipped.append(entry.name)
                            continue
                        entry.rename(dest)
                        moved.append(entry.name)
                    except OSError as move_err:
                        logger.warning(
                            f"Could not move {entry} into {target_dir}: {move_err}"
                        )
                if moved:
                    logger.info(
                        f"Migrated flat user-data layout into {target_dir}: "
                        f"moved {moved}"
                    )
                if skipped:
                    logger.debug(f"Skipped (already channel dirs or collisions): {skipped}")
            except OSError as e:
                logger.warning(f"Channel-layout filesystem migration failed: {e}")

        settings.setValue(AppSettings.CHANNEL_LAYOUT_MIGRATED, True)
        settings.sync()

    @staticmethod
    def _get_user_data_dir_override() -> str:
        """Return the configured user-data directory override, if any.

        Current builds store this as ``user_data_dir``. Some docs and manual
        support notes referred to ``UserDataDir``; migrate that alias lazily
        so users who followed those instructions don't fall back to Documents.
        """
        settings = AppSettings.settings()
        raw = settings.value(AppSettings.USER_DATA_DIR, "", type=str)
        if raw and str(raw).strip():
            return str(raw).strip()

        for alias in AppSettings.USER_DATA_DIR_ALIASES:
            raw_alias = settings.value(alias, "", type=str)
            if raw_alias and str(raw_alias).strip():
                value = str(raw_alias).strip()
                settings.setValue(AppSettings.USER_DATA_DIR, value)
                settings.sync()
                logger.info(
                    f"Migrated user data directory setting {alias} → "
                    f"{AppSettings.USER_DATA_DIR}: {value}"
                )
                return value

        return ""

    @staticmethod
    def get_user_data_dir_override() -> str:
        """Return the explicit user-data directory override, or ``""`` when unset."""
        return AppSettings._get_user_data_dir_override()

    @staticmethod
    def _get_cache_dir_override() -> str:
        """Return the configured DataForge cache-directory override, if any."""
        settings = AppSettings.settings()
        raw = settings.value(AppSettings.CACHE_DIR, "", type=str)
        return str(raw).strip() if raw and str(raw).strip() else ""

    @staticmethod
    def get_cache_dir_override() -> str:
        """Return the explicit DataForge cache directory override, or ``""`` when unset."""
        return AppSettings._get_cache_dir_override()

    @staticmethod
    def set_cache_dir(path: "str | Path | None") -> None:
        """Persist (or clear) the DataForge cache directory override.

        ``None`` or an empty string clears the override; subsequent
        :meth:`get_dataforge_cache_dir` calls fall back to the platform
        default (%LOCALAPPDATA% in registry mode, ``<exe-dir>/data/cache/``
        in portable mode).
        """
        settings = AppSettings.settings()
        if path is None or (isinstance(path, str) and not path.strip()):
            settings.remove(AppSettings.CACHE_DIR)
        else:
            settings.setValue(AppSettings.CACHE_DIR, str(path))
        settings.sync()

    @staticmethod
    def get_pending_cache_cleanup() -> str:
        """Return the path queued for deletion after the next successful P4K
        re-extraction, or ``""`` when no cleanup is pending."""
        settings = AppSettings.settings()
        raw = settings.value(AppSettings.PENDING_CACHE_CLEANUP, "", type=str)
        return str(raw).strip() if raw and str(raw).strip() else ""

    @staticmethod
    def set_pending_cache_cleanup(path: "str | Path | None") -> None:
        """Mark (or clear) a directory for deletion after re-extraction."""
        settings = AppSettings.settings()
        if path is None or (isinstance(path, str) and not path.strip()):
            settings.remove(AppSettings.PENDING_CACHE_CLEANUP)
        else:
            settings.setValue(AppSettings.PENDING_CACHE_CLEANUP, str(path))
        settings.sync()

    @staticmethod
    def migrate_installer_data_move():
        """Move the data out of the OneDrive folder the user left in Setup (#455).

        Setup's OneDrive warning offers a local folder, and a YES writes the
        folder the data was in to ``PENDING_DATA_MOVE_FROM``. This moves Smart
        Citizen's own folders from there into the data folder now in use
        (``user_ini_manager.move_owned_user_data``: merged, never overwriting)
        and returns its ``DataMoveResult`` for the window to report, or None
        when Setup asked for nothing. The value is deleted before the move,
        so it is tried once: what stays behind is reported, never retried.
        Runs before ``migrate_game_path_to_channel_layout`` and the DataForge
        cache migrator, so they see the moved data. Registry builds only:
        there is no Setup for a portable build.
        """
        settings = AppSettings.settings()
        old = str(settings.value(AppSettings.PENDING_DATA_MOVE_FROM, "", type=str) or "").strip()
        if not old:
            return None
        settings.remove(AppSettings.PENDING_DATA_MOVE_FROM)
        settings.sync()
        from src.utils.user_ini_manager import move_owned_user_data
        new = AppSettings.get_user_data_dir()
        logger.info(f"Setup asked to move the data from {old} to {new}")
        return move_owned_user_data(old, new)

    @staticmethod
    def get_user_data_dir() -> Path:
        r"""Get the user data directory.

        Portable mode (build_mode.IS_PORTABLE = True): always returns
        the ``data/`` directory next to the running binary. Registry
        override and Documents fallback are skipped — portability is
        the whole point. ``<exe-dir>/data/`` when frozen,
        ``<repo-root>/portable_data/`` when running from source.

        Registry mode (default) resolution order:
          1. Registry override ``USER_DATA_DIR`` — set by users who want the
             cache/user.ini off a OneDrive-synced Documents folder (extraction
             and rmtree are much slower under OneDrive's sync hooks).
          2. ``Documents\Smart Citizen\`` via the ``Personal`` shell-folder
             key, which honors OneDrive/folder redirection.
          3. ``~/Documents/Smart Citizen\`` as a last-ditch fallback.

        Returns:
            Path to the resolved directory (created if needed).
        """
        # Portable build: always next to the binary, no overrides.
        from src.utils import build_mode
        if build_mode.IS_PORTABLE:
            data_dir = AppSettings._portable_data_dir()
            data_dir.mkdir(parents=True, exist_ok=True)
            return data_dir

        override = AppSettings._get_user_data_dir_override()
        if override:
            override_path = Path(os.path.expandvars(override)).expanduser().resolve()
            try:
                override_path.mkdir(parents=True, exist_ok=True)
                return override_path
            except OSError as e:
                logger.warning(
                    f"USER_DATA_DIR override {override!r} not usable ({e}); "
                    f"falling back to Documents default"
                )
        data_dir = AppSettings.get_default_user_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    @staticmethod
    def get_default_user_data_dir() -> Path:
        """Return the data folder used when no override is set, whether or
        not one is set now, without making it: the one beside a portable's
        program, else ``Smart Citizen`` in Documents (step 2 and 3 of
        :meth:`get_user_data_dir`). The Config tab greys out a Reset that
        would lead to the folder already chosen, as it does for the cache
        with :meth:`get_default_dataforge_cache_base`.
        """
        from src.utils import build_mode
        if build_mode.IS_PORTABLE:
            return AppSettings._portable_data_dir()
        return AppSettings._resolve_docs_base() / "Smart Citizen"

    @staticmethod
    def _portable_data_dir() -> Path:
        """Resolve the portable-mode data root.

        Frozen (PyInstaller): ``<exe-dir>/data/`` — true portable, no
        machine state outside the .exe's folder. ``sys.executable``
        points at the bundled .exe, not the Python interpreter.

        Unfrozen (dev / tests): ``<repo-root>/portable_data/`` so a
        developer running ``python src/main.py`` with a monkeypatched
        IS_PORTABLE = True can exercise the portable code path without
        accidentally polluting Documents\\Smart Citizen.
        """
        import sys
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent / "data"
        # src/utils/settings.py → src/utils → src → repo root
        repo_root = Path(__file__).resolve().parent.parent.parent
        return repo_root / "portable_data"

    @staticmethod
    def setup_portable_backend_if_needed() -> None:
        """Wire the JSON settings backend on portable startup.

        Called from main.py once at startup, BEFORE any AppSettings
        accessor that depends on get_user_data_dir() (which the JSON
        backend file path is derived from). No-op in registry mode —
        the existing QSettings default keeps working.

        Idempotent: safe to call multiple times. Subsequent calls are
        a no-op once `_backend` is set.
        """
        from src.utils import build_mode
        if not build_mode.IS_PORTABLE:
            return
        if AppSettings._backend is not None:
            return
        from src.utils.json_settings import JsonSettings
        # Lives next to all the other portable data so the whole
        # standalone install is one folder the user can copy/move.
        config_path = AppSettings._portable_data_dir() / "config.json"
        AppSettings._backend = JsonSettings(config_path)
        logger.info("Portable mode active — settings backend: %s", config_path)

    @staticmethod
    def set_user_data_dir(path: "str | Path | None") -> None:
        r"""Override the user data directory. Pass ``None`` or an empty
        string to clear the override and revert to the Documents default.

        Writes to the Osiris DevWorks\Smart Citizen registry key (same scope
        as every other AppSettings value), so it survives reinstalls and is
        per-user.
        """
        settings = AppSettings.settings()
        if not path:
            settings.remove(AppSettings.USER_DATA_DIR)
            for alias in AppSettings.USER_DATA_DIR_ALIASES:
                settings.remove(alias)
        else:
            expanded = Path(os.path.expandvars(str(path))).expanduser().resolve()
            settings.setValue(AppSettings.USER_DATA_DIR, str(expanded))
            for alias in AppSettings.USER_DATA_DIR_ALIASES:
                settings.remove(alias)
        settings.sync()

    # ── Channel selection API ────────────────────────────────────────────────

    @staticmethod
    def get_active_channel() -> str:
        r"""Return the active Star Citizen channel (LIVE/PTU/EPTU/HOTFIX/TECH-PREVIEW).

        Falls back to :data:`DEFAULT_CHANNEL` when unset or unrecognized —
        safer than raising, since path helpers downstream depend on this and
        a bad value would break every subsequent call.
        """
        value = AppSettings.settings().value(AppSettings.ACTIVE_CHANNEL, AppSettings.DEFAULT_CHANNEL)
        if value in AppSettings.AVAILABLE_CHANNELS:
            return value
        logger.warning(
            f"Unknown active_channel {value!r}; defaulting to {AppSettings.DEFAULT_CHANNEL}"
        )
        return AppSettings.DEFAULT_CHANNEL

    @staticmethod
    def set_active_channel(channel: str) -> None:
        """Persist the active channel name. Must be a member of AVAILABLE_CHANNELS.

        Also syncs the legacy GAME_INSTALL_PATH key so any pre-migration
        caller still reads the correct channel-specific path without needing
        a manual sync at every call site.
        """
        if channel not in AppSettings.AVAILABLE_CHANNELS:
            raise ValueError(
                f"Unknown channel {channel!r}; expected one of {AppSettings.AVAILABLE_CHANNELS}"
            )
        AppSettings.settings().setValue(AppSettings.ACTIVE_CHANNEL, channel)
        AppSettings.settings().sync()
        # Sync legacy key so all callers stay current with no extra bookkeeping.
        AppSettings.set_game_install_path(AppSettings.get_channel_install_path())

    @staticmethod
    def get_sc_install_root() -> str:
        r"""Return the Star Citizen install root (parent of the channel folders).

        This is the directory containing ``LIVE\``, ``PTU\``, etc. Resolution
        order mirrors :meth:`get_game_install_path`:
          1. QSettings value for :data:`SC_INSTALL_ROOT`
          2. Derived from legacy ``GAME_INSTALL_PATH`` (strip trailing
             ``\LIVE`` if present)
          3. The old installer's registry key (``sc_directory``)
          4. Auto-detected (see :func:`_scan_common_sc_install_locations`):
             the RSI Launcher's own log, which names the install it
             maintains wherever the player put it, plus every local
             drive letter at a common RSI Launcher install path -- a
             default C:\\ install, a secondary drive kept in the same
             shape, or one nested under a personal "Games" folder, plus
             library folders one level below the top of each fixed
             drive. A root whose active channel is current wins, and a
             folder with no ``Data.p4k`` is never picked or saved.
             Persists the result once found. The scan runs again only when
             the saved root has stopped being valid (its drive is offline,
             or the game was moved), and what it finds then replaces the
             saved value.

        Returns an empty string when nothing resolves — the Config tab shows
        a placeholder in that case.
        """
        saved = AppSettings.settings().value(AppSettings.SC_INSTALL_ROOT, "")

        # Cross-check: the installer writes both game_install_path and
        # sc_install_root.  If the user reinstalled with a different SC
        # path, game_install_path is fresh but a stale sc_install_root
        # from a prior migration could survive (pre-1.4.2 installers
        # didn't write sc_install_root).  When the two disagree, derive
        # from game_install_path — it was written more recently.
        legacy = AppSettings.settings().value(AppSettings.GAME_INSTALL_PATH, "")
        if saved and legacy:
            legacy_path = Path(legacy)
            if _path_ends_in_channel(legacy):
                derived_root = str(legacy_path.parent)
                if os.path.normcase(derived_root) != os.path.normcase(saved):
                    logger.info(
                        f"SC_INSTALL_ROOT {saved!r} disagrees with "
                        f"GAME_INSTALL_PATH {legacy!r} — using derived root {derived_root!r}"
                    )
                    AppSettings.settings().setValue(AppSettings.SC_INSTALL_ROOT, derived_root)
                    return derived_root

        if saved and _is_valid_sc_root(saved):
            return saved

        # Derive from the legacy per-channel path if it's set.
        if legacy:
            legacy_path = Path(legacy)
            if _path_ends_in_channel(legacy):
                return str(legacy_path.parent)
            if _is_valid_sc_root(legacy):
                return legacy

        # Installer-written registry key (older flow) — same source
        # get_game_install_path() falls back to. Without this, a fresh
        # profile whose only trace of the install is this key sees
        # get_game_install_path() (and thus extraction) resolve correctly
        # while the Config tab, which reads only this method, stayed blank
        # until some other code path happened to call get_game_install_path()
        # first and persist GAME_INSTALL_PATH as a side effect.
        sc_directory = AppSettings._read_legacy_installer_sc_directory()
        if sc_directory:
            root = None
            if _path_ends_in_channel(sc_directory):
                root = str(Path(sc_directory).parent)
            elif _is_valid_sc_root(sc_directory):
                root = sc_directory
            if root:
                AppSettings.settings().setValue(AppSettings.SC_INSTALL_ROOT, root)
                return root

        root = _scan_common_sc_install_locations()
        if root:
            AppSettings.settings().setValue(AppSettings.SC_INSTALL_ROOT, root)
            return root
        return ""

    @staticmethod
    def set_sc_install_root(path: str) -> None:
        """Persist the SC install root. Callers should pass the directory
        that contains ``LIVE\\``, ``PTU\\``, etc., not a specific channel.

        Also syncs the legacy GAME_INSTALL_PATH key so all callers stay
        consistent without manual bookkeeping at each call site.
        """
        AppSettings.settings().setValue(AppSettings.SC_INSTALL_ROOT, path)
        # Compose the active-channel path from the value we were just handed,
        # NOT via get_channel_install_path()/get_sc_install_root(). That getter
        # runs a cross-check against the still-stale GAME_INSTALL_PATH and, when
        # the user switches install locations (e.g. C: default → D:), reverts
        # SC_INSTALL_ROOT back to the old root before we get a chance to refresh
        # the legacy key — silently discarding the path the user just picked.
        channel_path = (
            str(Path(path) / AppSettings.get_active_channel()) if path else ""
        )
        AppSettings.set_game_install_path(channel_path)

    @staticmethod
    def get_available_channels() -> list[str]:
        """Return channels for which ``{root}\\{channel}\\Data.p4k`` exists.

        Used by the Config tab to grey-out channel combo entries the user
        can't actually switch to. When the root isn't configured yet we
        return all channels so the combo isn't empty — the user can still
        pick one before the path is set.

        A channel whose Data.p4k can't be checked counts as missing rather
        than crashing the app (#595): Windows raises WinError 448 when an
        elevated process follows a link a normal user made, e.g. a PTU folder
        linked to LIVE, and ``Path.exists()`` lets that error through.
        """
        root = AppSettings.get_sc_install_root()
        if not root:
            return list(AppSettings.AVAILABLE_CHANNELS)
        root_path = Path(root)
        return [
            channel for channel in AppSettings.AVAILABLE_CHANNELS
            if _p4k_exists(root_path / channel / "Data.p4k")
        ]

    @staticmethod
    def get_channel_install_path() -> str:
        r"""Return ``{sc_install_root}\{active_channel}``.

        This is the "game install path" for whichever channel is currently
        active — equivalent to what :meth:`get_game_install_path` returned
        before the channel layout landed.
        """
        root = AppSettings.get_sc_install_root()
        if not root:
            return ""
        return str(Path(root) / AppSettings.get_active_channel())

    @staticmethod
    def get_saved_channel_install_path() -> str:
        """The active channel's folder under the saved install root, or ""
        when none is saved. Unlike :meth:`get_channel_install_path` it checks
        nothing and never looks for the game on the drives, so something that
        asks every few seconds can use it."""
        root = AppSettings.settings().value(AppSettings.SC_INSTALL_ROOT, "")
        return str(Path(root) / AppSettings.get_active_channel()) if root else ""

    @staticmethod
    def get_channel_data_dir() -> Path:
        r"""Return ``{user_data_dir}\{active_channel}\`` (created if needed).

        All per-channel user data (cache, backups, user.ini, DataForge
        extraction) lives under this. :meth:`get_user_data_dir` stays the
        root holding every channel's subfolder.
        """
        channel_dir = AppSettings.get_user_data_dir() / AppSettings.get_active_channel()
        channel_dir.mkdir(parents=True, exist_ok=True)
        return channel_dir

    # ── Channel-scoped cache/backup/user.ini paths ──────────────────────────
    # These all used to nest directly under get_user_data_dir(); now they
    # nest under the active channel's subfolder. That makes every downstream
    # caller channel-aware automatically.

    @staticmethod
    def _channel_cache_dir(channel: str) -> Path:
        r"""``…\{channel}\cache\`` for *channel*, named without making it.
        The one place the channel's cache folder is spelled out, for
        :meth:`get_cache_dir` and :meth:`get_cached_base_ini_paths`."""
        return AppSettings.get_user_data_dir() / channel / "cache"

    @staticmethod
    def get_cache_dir() -> Path:
        r"""Get the active channel's cache directory (``…\{channel}\cache\``)."""
        cache_dir = AppSettings._channel_cache_dir(AppSettings.get_active_channel())
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    @staticmethod
    def _base_ini_in(cache_dir: Path, language: str) -> Path:
        r"""Where the cache folder *cache_dir* keeps *language*'s base.ini:
        ``base.ini`` at its top for English, ``lang\{language}\base.ini``
        for the others. Names the file only, nothing is read or made. The
        one place the layout is spelled out, for :meth:`get_base_ini_path`
        and :meth:`get_cached_base_ini_paths`."""
        if language == AppSettings.DEFAULT_LANGUAGE:
            return cache_dir / "base.ini"
        return cache_dir / "lang" / language / "base.ini"

    @staticmethod
    def get_base_ini_path(language: "str | None" = None) -> Path:
        r"""Path to the base.ini for *language* (default: the selected language).

        English uses the P4K-extracted base.ini at the channel cache root
        (``…\{channel}\cache\base.ini``). Other languages use a downloaded
        global.ini cached per-language at ``…\{channel}\cache\lang\{language}\
        base.ini`` so switching back to a previously-used language reuses the
        cached copy instead of re-downloading. The parent directory is created
        on demand for non-English languages.
        """
        if language is None:
            language = AppSettings.get_selected_language()
        path = AppSettings._base_ini_in(AppSettings.get_cache_dir(), language)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def get_base_ini_leaf(language: "str | None" = None, channel: "str | None" = None) -> Path:
        r"""The base.ini :meth:`get_base_ini_path` names for *language*, in
        *channel*'s cache, without making the channel, cache or language
        folder (#564). Both default to the selected language and the active
        channel. For a read that must leave the disk alone, as
        :meth:`get_dataforge_cache_leaf` is for the DataForge cache: a
        blueprint scan reads LIVE's and HOTFIX's files whichever channel is
        active, and must not make folders for a channel nobody selected.
        """
        if language is None:
            language = AppSettings.get_selected_language()
        if channel is None:
            channel = AppSettings.get_active_channel()
        cache_dir = AppSettings.get_user_data_dir() / channel / "cache"
        if language == AppSettings.DEFAULT_LANGUAGE:
            return cache_dir / "base.ini"
        return cache_dir / "lang" / language / "base.ini"

    @staticmethod
    def get_global_source_base_ini(language: "str | None" = None) -> Path:
        r"""The base.ini the ``global`` merge source reads for *language*
        (default: the selected language): its own base.ini when the active
        channel's cache has it, otherwise the English one (#502).

        A language whose file has not been fetched for this channel or data
        folder yet reads English until a language switch, Map Language File,
        a start, a switch to that channel or folder or a generation fetches
        it (#757). Startup, a channel switch, a data-folder change and
        a successful global.ini extraction all point the source here; all
        but startup used to point every language at the English base.ini,
        so the table, and the next Apply, turned English.
        """
        if language is None:
            language = AppSettings.get_selected_language()
        own = AppSettings.get_base_ini_path(language)
        if language != AppSettings.DEFAULT_LANGUAGE and not own.exists():
            return AppSettings.get_base_ini_path(AppSettings.DEFAULT_LANGUAGE)
        return own

    @staticmethod
    def get_cached_base_ini_paths() -> "list[tuple[str, str, Path]]":
        r"""``(channel, language, base.ini)`` for every base.ini cached for
        any channel, in any language the app ships (#569): the files
        :meth:`get_base_ini_path` names, found by looking, so it makes no
        folder, unlike that getter. In channel order, then language order.

        Every channel, not only the active one, because the Blueprint
        Tracker's Owned set is shared by all of them: a name saved while
        another channel was loaded in another language can be traced
        through that channel's file. The languages are the app's own
        (:meth:`_shipped_languages`), offered in the selector or not, so a
        language the selector has since hidden is still found, while a
        folder of another name in the cache (a backup such as
        ``spanish.bak``) is no language. A channel whose cache Windows
        refuses or cannot reach is skipped with a WARNING (on Python 3.11,
        which the release builds use, ``Path.is_file`` raises
        ``PermissionError`` rather than answering False), so this raises
        only when the data folder itself cannot be had.
        """
        languages = AppSettings._shipped_languages()
        found: "list[tuple[str, str, Path]]" = []
        for channel in AppSettings.AVAILABLE_CHANNELS:
            cache_dir = AppSettings._channel_cache_dir(channel)
            try:
                for language in languages:
                    path = AppSettings._base_ini_in(cache_dir, language)
                    if path.is_file():
                        found.append((channel, language, path))
            except OSError as e:
                logger.warning(f"Could not look for cached base.ini files in {cache_dir}: {e}")
        return found

    @staticmethod
    def _shipped_languages() -> list:
        """Every language the app ships a folder for in ``languages/``,
        sorted, English always among them: the ones the selector offers and
        the ones it hides (a stub ``ui.json``,
        :meth:`get_available_languages`). Reads the folder's names only."""
        try:
            names = sorted(p.name for p in AppSettings.get_languages_dir().iterdir() if p.is_dir())
        except OSError:
            names = []
        if AppSettings.DEFAULT_LANGUAGE not in names:
            names.append(AppSettings.DEFAULT_LANGUAGE)
        return names

    @staticmethod
    def sync_global_source_path(context: str) -> None:
        """Point a file-backed ``global`` source at
        :meth:`get_global_source_base_ini`; a URL source (a custom remote
        one) is left alone. Run at every start and after a channel switch or
        a data-folder change, because the loader reads the stored path, not
        the channel-aware helpers. *context* goes in the log line."""
        stored = AppSettings.get_source_path(AppSettings.SOURCE_GLOBAL)
        if stored.startswith(("http://", "https://")):
            return
        canonical = str(AppSettings.get_global_source_base_ini())
        if stored != canonical:
            AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, canonical)
            logger.info(f"Re-synced {AppSettings.SOURCE_GLOBAL} source path {context}: "
                        f"{stored or '(unset)'} → {canonical}")

    @staticmethod
    def get_enhancements_dir(language: "str | None" = None) -> Path:
        r"""Directory holding *language*'s generated ``*_enhancements.ini`` files.

        Enhancements always live next to the base.ini they were generated
        from, so this is just ``get_base_ini_path(language).parent``: the
        channel cache root for English (``…\{channel}\cache\``), and the
        per-language subdir for everything else (``…\cache\lang\{language}\``).
        Routing every enhancement read/write through here is what makes a
        non-English language show its own prose with the English stat blocks
        (#30, Approach 1) instead of the English enhancements bleeding through.
        """
        return AppSettings.get_base_ini_path(language).parent

    # Marker file stamped into a language's enhancement dir recording which
    # DataForge build its enhancements were generated against. Regeneration is
    # forced when this is missing or stale (see get_/set_enhancements_stamp).
    # A generation empties it before the generator's main() runs and writes it
    # once main() has returned, so a run cut off or failed in between reads as
    # stale too (invalidate_enhancements_stamp).
    # Both stamps are written in one step (atomic_io), so a cut-off write
    # never leaves half a key, and read with a short retry, because a reader
    # that opens one during the swap gets PermissionError for a moment and
    # would read it as missing.
    ENHANCEMENTS_STAMP_NAME = ".dataforge_stamp"

    @staticmethod
    def get_enhancements_stamp(language: "str | None" = None) -> str:
        """Return the DataForge build key recorded for *language*'s enhancements,
        or '' when no stamp has been written yet."""
        stamp = AppSettings.get_enhancements_dir(language) / AppSettings.ENHANCEMENTS_STAMP_NAME
        try:
            return read_bytes_retrying(stamp).decode("utf-8").strip()
        except (OSError, ValueError):
            # ValueError: a corrupt stamp raises UnicodeDecodeError (#251
            # bug class) — treat it like a missing stamp, not a crash.
            return ""

    @staticmethod
    def set_enhancements_stamp(key: str, language: "str | None" = None, *,
                               folder: "Path | None" = None) -> None:
        """Record *key* (a DataForge build fingerprint) for *language*'s
        enhancements, so a later switch can tell fresh from stale.

        *folder* overrides ``get_enhancements_dir(language)``: the generator
        passes the folder it captured when its run started, so a channel,
        data-folder or language change during a hidden run can't stamp a set
        that run never wrote."""
        if folder is None:
            folder = AppSettings.get_enhancements_dir(language)
        AppSettings._write_stamp(folder, AppSettings.ENHANCEMENTS_STAMP_NAME, key)

    @staticmethod
    def _write_stamp(folder: Path, name: str, value: str) -> None:
        """Write one stamp file in *folder* in a single step. Shared by both
        stamp setters and :meth:`invalidate_enhancements_stamp`. An OSError
        is only logged: a stamp that could not be written reads as missing,
        which is the safe answer (the set reads as out of date)."""
        stamp = Path(folder) / name
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(stamp, value)
        except OSError as e:
            logger.warning(f"Could not write {name} in {folder}: {e}")

    @staticmethod
    def enhancements_built_from_current_dataforge(language: "str | None" = None) -> bool:
        """True when *language*'s enhancements were generated from the current
        DataForge build: their ``.dataforge_stamp`` is set and matches
        :meth:`get_dataforge_build_key`.

        The one definition of "current", shared by the startup check, the
        Generate button and the language switch. An empty stamp means a run
        was cut off or failed after it started (see
        :meth:`invalidate_enhancements_stamp`), or nothing was ever generated.

        A set whose Missions file has no [BP Complete] mission record beside it
        is not current either (:meth:`_mission_record_missing`).
        """
        stamp = AppSettings.get_enhancements_stamp(language)
        if not stamp or stamp != AppSettings.enhancements_stamp_value(
                AppSettings.get_dataforge_build_key(), language):
            return False
        return not AppSettings._mission_record_missing(language)

    @staticmethod
    def enhancements_stamp_value(build_key: str, language: "str | None" = None) -> str:
        """The ``.dataforge_stamp`` text for a set generated from *build_key*
        in *language*.

        A language with a table of translated generated text (#579,
        ``languages/<language>/enhancements.json``) adds ``|text=`` and the
        table's fingerprint, so an update that changes the table makes that
        language's set read as out of date and the app offers to generate it
        again. English has no table, so its stamp is the plain build key, as
        before."""
        from src.utils.enhancement_text import table_fingerprint
        if language is None:
            language = AppSettings.get_selected_language()
        text = table_fingerprint(language)
        return f"{build_key}|text={text}" if text else build_key

    @staticmethod
    def _mission_record_missing(language: "str | None" = None) -> bool:
        """True when Missions is generated for *language* but the [BP Complete]
        mission record (``blueprint_meta.MISSION_BLUEPRINT_DESCS_FILE``) is not
        beside it.

        Only a generation writes the record, and a set generated before the
        record existed still carries a stamp that matches the DataForge build,
        so without this the app called it current: the startup check stayed
        quiet, Generate stayed grey, and no title got the tag until a game
        patch. Counting it as out of date makes the app offer that one
        generation. It never starts one itself."""
        missions = AppSettings.ENHANCEMENT_FILE_MISSIONS
        if missions not in AppSettings.get_enabled_enhancement_categories():
            return False
        from src.utils.blueprint_meta import MISSION_BLUEPRINT_DESCS_FILE
        folder = AppSettings.get_enhancements_dir(language)
        try:
            return ((folder / AppSettings.ENHANCEMENTS_FILES[missions]).is_file()
                    and not (folder / MISSION_BLUEPRINT_DESCS_FILE).is_file())
        except OSError:
            return False

    @staticmethod
    def invalidate_enhancements_stamp(folder: Path) -> None:
        """Empty the ``.dataforge_stamp`` in *folder*, which holds a set whose
        generation is starting.

        The set in *folder* is in progress from here on, so a run cut off or
        failed before it writes its stamp reads as out of date, and the next
        start offers to generate it again. The tag-config stamp is left alone:
        the Enhancements tab already sees when the live config differs from
        it. Like the setters, an OSError is only logged."""
        AppSettings._write_stamp(folder, AppSettings.ENHANCEMENTS_STAMP_NAME, "")

    # Marker file stamped into a language's enhancement dir recording which
    # Tag Builder config its enhancements were generated against. Sibling of
    # ENHANCEMENTS_STAMP_NAME: that one tracks the DataForge *build*, this one
    # tracks the *tag config*, so the Enhancements tab can do a real
    # per-channel freshness check on switch instead of always lighting up.
    TAG_CONFIG_STAMP_NAME = ".tag_config_stamp"

    @staticmethod
    def get_tag_config_stamp(language: "str | None" = None) -> str:
        """Return the Tag Builder config fingerprint recorded for *language*'s
        enhancements, or '' when no stamp has been written yet."""
        stamp = AppSettings.get_enhancements_dir(language) / AppSettings.TAG_CONFIG_STAMP_NAME
        try:
            return read_bytes_retrying(stamp).decode("utf-8").strip()
        except (OSError, ValueError):
            # ValueError: a corrupt stamp raises UnicodeDecodeError (#251
            # bug class) — treat it like a missing stamp, not a crash.
            return ""

    @staticmethod
    def set_tag_config_stamp(key: str, language: "str | None" = None, *,
                             folder: "Path | None" = None) -> None:
        """Record *key* (a Tag Builder config fingerprint) for *language*'s
        enhancements, so a later channel switch can tell whether the current
        Tag Builder config still matches what these INIs were generated with.
        *folder* overrides ``get_enhancements_dir(language)``, as for
        :meth:`set_enhancements_stamp`."""
        if folder is None:
            folder = AppSettings.get_enhancements_dir(language)
        AppSettings._write_stamp(folder, AppSettings.TAG_CONFIG_STAMP_NAME, key)

    @staticmethod
    def get_current_tag_config_fingerprint() -> str:
        """Fingerprint of the Tag Builder config as it stands in settings right
        now — compare against get_tag_config_stamp() to decide whether a
        channel's generated INIs already carry the current tags."""
        from src.utils.tag_builder import tag_config_fingerprint
        return tag_config_fingerprint(
            AppSettings.get_all_tag_configs(),
            AppSettings.get_tag_annotate_mission_descs(),
        )

    # What a set was generated with, beside its two stamps: every setting that
    # shapes its text, by its settings key, so the Enhancements tab can name
    # the ones changed since, after a restart too. JSON. A set generated
    # before 4.0.1 has none.
    GENERATED_WITH_NAME = ".generated_with"

    @staticmethod
    def generation_settings() -> dict:
        """Every setting that shapes the text a generation writes, by its
        settings key, as saved now. Not the categories, which decide which
        files are written, nor the [BP Complete] title tag, which is woven in
        on load."""
        return {
            AppSettings.STATS_PREPEND: AppSettings.get_stats_prepend(),
            AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES:
                AppSettings.get_standardize_earnable_ship_names(),
            AppSettings.RS_ORE_NAME_ANNOTATIONS: AppSettings.get_rs_ore_name_annotations(),
            AppSettings.TAG_ANNOTATE_MISSION_DESCS: AppSettings.get_tag_annotate_mission_descs(),
            AppSettings.SHIPS_PER_TYPE: AppSettings.get_ships_per_type(),
            AppSettings.REP_XP_LABEL: AppSettings.get_rep_xp_label(),
            AppSettings.MISSION_HEADER_EM_TAG: AppSettings.get_mission_header_em_tag(),
            **{AppSettings._MISSION_HEADER_SETTING[name]: text
               for name, text in AppSettings.get_mission_headers().items()},
            **{AppSettings._MISSION_FIELD_SETTING[field]: on
               for field, on in AppSettings.get_mission_detail_fields().items()},
            **{AppSettings._MISSION_TITLE_TAG_SETTING[tag]: on
               for tag, on in AppSettings.get_mission_title_tags().items()
               if tag != AppSettings.MISSION_TITLE_TAG_BP_COMPLETE},
            **{AppSettings.tag_config_key(category): config.to_json()
               for category, config in AppSettings.get_all_tag_configs().items()},
        }

    @staticmethod
    def get_generated_with(language: "str | None" = None) -> dict:
        """The :meth:`generation_settings` *language*'s enhancements were
        generated with, or {} when nothing says."""
        record = AppSettings.get_enhancements_dir(language) / AppSettings.GENERATED_WITH_NAME
        try:
            settings = json.loads(read_bytes_retrying(record).decode("utf-8"))
        except (OSError, ValueError):
            return {}
        return settings if isinstance(settings, dict) else {}

    @staticmethod
    def set_generated_with(settings: dict, language: "str | None" = None, *,
                           folder: "Path | None" = None) -> None:
        """Record what a run was handed, *folder* as for
        :meth:`set_enhancements_stamp`."""
        if folder is None:
            folder = AppSettings.get_enhancements_dir(language)
        AppSettings._write_stamp(folder, AppSettings.GENERATED_WITH_NAME,
                                 json.dumps(settings, ensure_ascii=False, sort_keys=True))

    @staticmethod
    def get_language_source_override(language: str) -> str:
        """User-set override URL for *language*'s base.ini, or '' if unset."""
        raw = AppSettings.settings().value(
            f"{AppSettings.LANG_SOURCE_OVERRIDE_PREFIX}/{language}", "", type=str
        )
        return str(raw or "")

    @staticmethod
    def set_language_source_override(language: str, url: str) -> None:
        """Persist (or clear, when *url* is empty) the override URL for *language*."""
        key = f"{AppSettings.LANG_SOURCE_OVERRIDE_PREFIX}/{language}"
        if url:
            AppSettings.settings().setValue(key, url)
        else:
            AppSettings.settings().remove(key)

    @staticmethod
    def get_language_base_url(language: str) -> str:
        """Resolve the global.ini source for *language*: a URL to download,
        or a local file path to copy (#367 — a language whose community
        source can't be redistributed, e.g. Korean, ships with no bundled
        URL and relies entirely on a user-supplied local path here).

        User override (Map Language File dialog) wins over the bundled
        ``languages/sources.json`` map. Returns '' when nothing is mapped
        (e.g. English, which uses the local P4K extraction, or a language
        with no source yet).
        """
        override = AppSettings.get_language_source_override(language)
        if override:
            return override
        return _bundled_language_sources().get(language, "")

    @staticmethod
    def get_user_ini_path() -> Path:
        r"""Get the active channel's ``user.ini`` path.

        Each channel has its own user.ini — PTU and LIVE can have entirely
        different loc-key sets, so sharing edits across channels would
        require merging logic we don't want to maintain.

        Migrates from ``overrides.ini`` → ``user.ini`` on first call if
        needed, within the active channel's folder.
        """
        data_dir = AppSettings.get_channel_data_dir()
        user_ini = data_dir / "user.ini"
        old_overrides = data_dir / "overrides.ini"

        if old_overrides.exists() and not user_ini.exists():
            try:
                old_overrides.rename(user_ini)
                logger.info(f"Migrated {old_overrides} → {user_ini}")
            except OSError as e:
                logger.warning(f"Failed to migrate overrides.ini → user.ini: {e}")
                return old_overrides

        return user_ini

    @staticmethod
    def get_backups_dir() -> Path:
        r"""Get the active channel's backups directory (``…\{channel}\backups\``).

        Backups are per-channel because each channel's global.ini has its
        own stock baseline — restoring a LIVE backup into PTU would mix
        stock strings from different game builds.
        """
        backups_dir = AppSettings.get_channel_data_dir() / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        return backups_dir

    @staticmethod
    def get_sco_orders_dir() -> Path:
        r"""Where the SCO Order tab's saved orders go
        (``{user_data_dir}\orders\<name>.json``). Not per channel: an
        order is the same on every channel. Not created here; saving makes
        it."""
        from src.utils.crafting_order import SAVED_ORDERS_FOLDER
        return AppSettings.get_user_data_dir() / SAVED_ORDERS_FOLDER

    @staticmethod
    def get_logs_dir() -> Path:
        r"""Get the logs directory (``{user_data_dir}\logs\``).

        Crash dumps and manual log exports both land here. NOT per-channel:
        a crash can fire before the channel context is established (e.g.
        during startup migrators), so the path is rooted at the
        user-data dir directly. Created lazily so a fresh install doesn't
        carry an empty ``logs/`` until the first crash or export.
        """
        logs_dir = AppSettings.get_user_data_dir() / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        return logs_dir

    @staticmethod
    def get_sco_samples_dir() -> Path:
        r"""Where the Smart Citizen Overlay keeps the readout crops it saves
        for retraining its digit reader (``{logs_dir}\sco_samples\``), only
        when ``sco_overlay.SAVE_SAMPLES_ENV`` is set."""
        return AppSettings.get_logs_dir() / "sco_samples"

    @staticmethod
    def migrate_dataforge_cache_to_local() -> None:
        r"""One-shot move of the DataForge XML cache out of the user-data tree.

        Pre-1.0 the DataForge cache lived inside get_cache_dir() (Documents\…),
        putting ~1.2 GB of extracted XMLs into the OneDrive sync tree. Moving it
        out eliminates per-file OneDrive / Defender / Indexer hooks during
        extraction and keeps large build-artefact files out of cloud sync.

        The destination is resolved through :meth:`get_dataforge_cache_dir`, so
        a ``CACHE_DIR`` override set from the Config tab is honoured. Targeting
        ``AppData\Local`` unconditionally used to drag the cache back out of a
        user-chosen folder on the next launch, silently undoing that setting.

        With an override, queue the old tree for cleanup after a successful
        re-extraction at the configured location instead of copying it before
        a window exists. Only the no-override Documents-to-LocalAppData path
        moves the cache, staging cross-volume copies before publishing them.

        Idempotent: no-ops when the old path is absent or already the resolved
        destination. Without an override, a stamped destination means the old
        directory can be cleaned up and the migration is considered complete.
        """
        import shutil

        old_dir = AppSettings.get_cache_dir() / "dataforge"
        if not old_dir.exists():
            return

        # Resolved after the early return: the getter creates the directory it
        # returns, and a launch with nothing to migrate shouldn't leave an empty
        # cache tree behind as a side effect. It can also raise when an override
        # points at absent removable/network storage — that must not abort
        # startup, since this runs before any window exists.
        try:
            new_dir = AppSettings.get_dataforge_cache_dir()
        except OSError as e:
            logger.warning(
                f"DataForge cache destination unavailable ({e}); skipping migration"
            )
            return

        try:
            if old_dir.resolve() == new_dir.resolve():
                return
        except OSError:
            # Can't prove the two differ; skipping costs one deferred migration,
            # while continuing could rmtree what turns out to be the only copy.
            return

        if AppSettings.get_cache_dir_override():
            AppSettings.set_pending_cache_cleanup(old_dir)
            logger.info(
                f"DataForge cache override active at {new_dir}; queued old cache "
                f"for cleanup after successful re-extraction: {old_dir}"
            )
            return

        from src.utils.pak_extractor import P4K_MTIME_STAMP
        if (new_dir / P4K_MTIME_STAMP).exists():
            logger.info(
                f"DataForge cache already at new location; removing old copy at {old_dir}"
            )
            try:
                shutil.rmtree(old_dir, ignore_errors=True)
            except Exception as e:
                logger.warning(f"Could not remove old DataForge cache at {old_dir}: {e}")
            return

        # get_dataforge_cache_dir() creates the destination; shutil.move would
        # then nest the source inside it. Drop the empty placeholder so the move
        # is a plain rename, and bail out if it holds unstamped data.
        if new_dir.exists():
            try:
                new_dir.rmdir()
            except OSError as e:
                logger.warning(
                    f"DataForge cache destination {new_dir} is unusable ({e}); "
                    f"leaving old copy at {old_dir}"
                )
                return

        # Documents can be on a different drive from LocalAppData; shutil
        # implements that move as a non-atomic copytree + rmtree. Stage it under a
        # name the freshness check never accepts so an interrupted copy cannot
        # leave a stamped-but-partial cache at new_dir — the next launch would
        # trust that stamp and delete the intact source for it.
        staging = new_dir.parent / f"{new_dir.name}.migrating"
        logger.info(f"Migrating DataForge cache: {old_dir} → {new_dir}")
        try:
            new_dir.parent.mkdir(parents=True, exist_ok=True)
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            shutil.move(str(old_dir), str(staging))
            staging.rename(new_dir)
            logger.info("DataForge cache migration complete")
        except Exception as e:
            logger.warning(
                f"DataForge cache migration failed ({e}); "
                "cache will be re-extracted on next use"
            )
            # Only discard the staged copy while the source is still intact;
            # past that point staging may hold the only copy of the cache.
            if old_dir.exists():
                shutil.rmtree(staging, ignore_errors=True)
            elif staging.exists():
                logger.warning(
                    f"Partially migrated DataForge cache left at {staging}"
                )

    @staticmethod
    def migrate_data_to_documents() -> None:
        """Copy user data files from old AppData location to new Documents location.

        Safe to call on every startup — skips files that already exist at the
        destination. Handles the upgrade path for users on previous versions.
        """
        import shutil

        old_base = Path(
            os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
        ) / "Osiris DevWorks" / "SC Localization Editor"
        old_cache = old_base / "cache"

        new_base  = AppSettings.get_user_data_dir()
        new_cache = AppSettings.get_cache_dir()

        # Migrate overrides.ini
        old_overrides = old_base / "overrides.ini"
        new_overrides = new_base / "overrides.ini"
        if old_overrides.exists() and not new_overrides.exists():
            try:
                shutil.copy2(old_overrides, new_overrides)
                logger.info("Migrated overrides.ini to Documents")
            except Exception as e:
                logger.warning(f"Could not migrate overrides.ini: {e}")

        # Migrate cache files
        if old_cache.exists():
            for ini_file in old_cache.glob("*.ini"):
                dest = new_cache / ini_file.name
                if not dest.exists():
                    try:
                        shutil.copy2(ini_file, dest)
                        logger.info(f"Migrated {ini_file.name} to Documents cache")
                    except Exception as e:
                        logger.warning(f"Could not migrate {ini_file.name}: {e}")

        # Migrate backup files from old AppData location
        old_backups = old_base / "backups"
        if old_backups.exists():
            new_backups = AppSettings.get_backups_dir()
            for bak_file in old_backups.glob("global.ini.bak_*"):
                dest = new_backups / bak_file.name
                if not dest.exists():
                    try:
                        shutil.copy2(bak_file, dest)
                        logger.info(f"Migrated {bak_file.name} to Documents backups")
                    except Exception as e:
                        logger.warning(f"Could not migrate {bak_file.name}: {e}")

    @staticmethod
    def get_unp4k_exe_path() -> Path:
        """Resolve bundled unp4k.exe — works both frozen (PyInstaller) and in dev."""
        import sys
        if getattr(sys, 'frozen', False):
            base = Path(sys._MEIPASS)
        else:
            # src/utils/settings.py → src/utils → src → project root
            base = Path(__file__).parent.parent.parent
        return base / 'assets' / 'unp4k' / 'unp4k.exe'

    @staticmethod
    def get_unforge_exe_path() -> Path:
        """Resolve bundled unforge.exe — works both frozen (PyInstaller) and in dev."""
        import sys
        if getattr(sys, 'frozen', False):
            base = Path(sys._MEIPASS)
        else:
            base = Path(__file__).parent.parent.parent
        return base / 'assets' / 'unp4k' / 'unforge.exe'

    @staticmethod
    def get_dataforge_cache_base() -> Path:
        """Return the *base* directory for DataForge caches (without the
        active-channel suffix). The full per-channel cache path lives at
        ``{base}/{channel}/cache/dataforge/`` — see
        :meth:`get_dataforge_cache_dir` for the resolved leaf.

        Resolution order (registry mode):
          1. ``CACHE_DIR`` registry override — set by users splitting the
             DataForge cache off the user-data dir (e.g. fast SSD for the
             cache, OneDrive Documents for user.ini).
          2. ``%LOCALAPPDATA%\\Smart Citizen\\`` — the pre-1.4.1 default,
             preserved so unchanged installs see no path movement.

        Portable mode:
          1. ``CACHE_DIR`` override if set (portable users may want the
             1.2 GB cache off a slow USB stick).
          2. ``<exe-dir>/data/cache/`` — sits next to all other portable
             data so a USB-stick install is one fully self-contained folder.
        """
        override = AppSettings._get_cache_dir_override()
        if override:
            return Path(os.path.expandvars(override)).expanduser().resolve()
        return AppSettings.get_default_dataforge_cache_base()

    @staticmethod
    def get_default_dataforge_cache_base() -> Path:
        """Return the DataForge cache base used when no ``CACHE_DIR``
        override is set (step 2 of :meth:`get_dataforge_cache_base`), whether
        or not one is set now. The Config tab names it when a reset to it, or
        a cleared field, fails because its cache folder cannot be made (#494).
        """
        from src.utils import build_mode
        if build_mode.IS_PORTABLE:
            return AppSettings._portable_data_dir() / "cache"
        return Path(
            os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        ) / "Smart Citizen"

    @staticmethod
    def get_dataforge_cache_leaf(channel: "str | None" = None) -> Path:
        """Return *channel*'s DataForge cache folder without creating it.

        *channel* defaults to the active one. :meth:`get_dataforge_cache_dir`
        is this plus the ``mkdir``; use this one for a check that must leave
        the disk alone, such as the guard on a queued old-cache cleanup (#486),
        and for every check that only reads the cache (its status, freshness
        and build key, #494). A folder Windows refuses to create, or one on a
        drive that is gone, then reads as a cache not extracted yet instead of
        raising, which kept Smart Citizen from opening.
        """
        if channel is None:
            channel = AppSettings.get_active_channel()
        return AppSettings.get_dataforge_cache_base() / channel / "cache" / "dataforge"

    @staticmethod
    def get_dataforge_cache_dir() -> Path:
        """Return the directory where DataForge entity XMLs are cached after unforge.

        Defaults to ``%LOCALAPPDATA%\\Smart Citizen\\{channel}\\cache\\dataforge\\``
        — never OneDrive-synced, eliminating per-file sync hooks during
        extraction of the ~1.2 GB / ~31k-file XML tree. A user can override
        the base via the Config tab (Smart Citizen Data → DataForge Cache
        Folder); see :meth:`get_dataforge_cache_base` for the resolution
        order. Channel nesting is preserved across all variants so each
        SC channel stays isolated.

        Creates the folder, and raises OSError when it cannot (#494), so only
        code about to write the cache calls this; a check that only reads
        uses :meth:`get_dataforge_cache_leaf`.
        """
        cache_dir = AppSettings.get_dataforge_cache_leaf()
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    @staticmethod
    def get_dataforge_build_key(forge_dir: "Path | None" = None) -> str:
        r"""Return a fingerprint for the current DataForge extraction.

        Reads the ``.p4k_mtime`` stamp pak_extractor writes, falling back to
        the records-dir mtime. Mirrors ``_dataforge_cache_key(forge_dir)`` in
        ``scripts/generate_enhancements_ini.py`` so a per-language enhancement
        stamp can be compared against the build its files were generated from
        (see :meth:`get_enhancements_stamp`). *forge_dir* defaults to
        :meth:`get_dataforge_cache_leaf`; the generator passes the cache folder
        its run started with. Returns 'unknown' when no DataForge cache exists
        yet, including a cache folder that cannot be made (#494): this only
        reads, so it never creates the folder.
        """
        from src.utils.pak_extractor import DATAFORGE_RECORDS_SUBPATH, P4K_MTIME_STAMP
        if forge_dir is None:
            forge_dir = AppSettings.get_dataforge_cache_leaf()
        forge_dir = Path(forge_dir)
        stamp = forge_dir / P4K_MTIME_STAMP
        try:
            text = stamp.read_text(encoding="utf-8").strip()
            if text:
                return text
        except (OSError, ValueError):
            # ValueError: a corrupt stamp raises UnicodeDecodeError (#251
            # bug class) — fall through to the records-dir heuristic.
            pass
        records = forge_dir / DATAFORGE_RECORDS_SUBPATH
        try:
            if records.exists():
                return f"mtime:{int(records.stat().st_mtime)}"
        except OSError:
            pass
        return "unknown"

    @staticmethod
    def get_p4k_path() -> Path:
        """Return path to Data.p4k for the active channel.

        Resolves via :meth:`get_channel_install_path` which already nests the
        channel under the SC install root. Falls back to the legacy
        single-channel logic (where ``get_game_install_path()`` may have
        returned either the root or the channel dir) for users whose
        migration hasn't run yet — harmless on migrated installs since the
        active-channel branch wins above.
        """
        channel_path = AppSettings.get_channel_install_path()
        if channel_path:
            return Path(channel_path) / "Data.p4k"

        game_path = Path(AppSettings.get_game_install_path())
        if game_path.name.upper() in {c.upper() for c in AppSettings.AVAILABLE_CHANNELS}:
            return game_path / "Data.p4k"
        return game_path / AppSettings.get_active_channel() / "Data.p4k"

    @staticmethod
    def get_global_ini_path(language: str | None = None) -> Path:
        r"""Return the active channel's applied ``global.ini`` location.

        Equivalent to ``{sc_install_root}\{active_channel}\data\Localization\{language}\global.ini``
        — the file "Apply to Game" writes and "Clear Localization" deletes.
        The language directory defaults to :meth:`get_selected_language`, or
        pass *language* to resolve another language's apply path (e.g. to
        check a mapped source against it before switching to that language).
        Callers should use this instead of reconstructing the path from
        :meth:`get_game_install_path`, which the pre-0.9.3 code did with
        scattered ``if name == "LIVE"`` branches that don't cover the new
        channels.
        """
        channel_path = AppSettings.get_channel_install_path()
        if channel_path:
            return AppSettings.get_applied_global_ini(channel_path, language)

        game_path = Path(AppSettings.get_game_install_path())
        if game_path.name.upper() in {c.upper() for c in AppSettings.AVAILABLE_CHANNELS}:
            return AppSettings.get_applied_global_ini(game_path, language)
        return AppSettings.get_applied_global_ini(
            game_path / AppSettings.get_active_channel(), language)

    @staticmethod
    def get_applied_global_ini(channel_dir, language: str | None = None) -> Path:
        r"""The applied ``global.ini`` in the channel install folder
        *channel_dir*: ``{channel_dir}\data\Localization\{sc_language_id}\global.ini``,
        for *language* (default: the selected one). :meth:`get_global_ini_path`
        gives it for the active channel; a blueprint scan asks for the channel
        it reads (#564). Names the file only, nothing is read or made.
        """
        sc_lang = AppSettings.get_sc_language_id(language)
        return Path(channel_dir) / "data" / "Localization" / sc_lang / "global.ini"

    @staticmethod
    def is_local_source_same_as_apply_target(local_path: str, language: str) -> bool:
        """True if *local_path* (a Map Language File local path, not a URL)
        resolves to the exact file "Apply to Game" writes for *language*.

        Guards the Map Language File dialog's save (#409 follow-up): a
        language whose community translation can't be redistributed (e.g.
        Korean) is typically installed by its own community patcher at
        exactly this path, so it's an easy path for a user to pick. Accepting
        it would feed Smart Citizen's own merged output back in as the
        "source" on the next apply, double-stacking every enhancement.
        """
        target = AppSettings.get_global_ini_path(language)
        return os.path.normcase(os.path.abspath(local_path)) == os.path.normcase(str(target))

    @staticmethod
    def ensure_user_ini_file() -> None:
        """Ensure user.ini exists, creating empty file if needed."""
        user_ini_path = AppSettings.get_user_ini_path()

        user_ini_path.parent.mkdir(parents=True, exist_ok=True)

        if not user_ini_path.exists():
            try:
                user_ini_path.touch()
                logger.info(f"Created empty user.ini: {user_ini_path}")
            except Exception as e:
                logger.error(f"Failed to create user.ini: {e}")

    # ── Export / Import Settings (settings backup) ───────────────────────
    # Backend-agnostic snapshot + restore of every stored setting, powering
    # the Config tab's Export Settings / Import Settings buttons. The zip
    # layout and validation live in src/utils/settings_profile.py; these
    # methods own the backend enumeration and the machine-key filter.

    @staticmethod
    def is_profile_excluded_key(key: str, value=None) -> bool:
        """True when *key* must not travel in a settings backup.

        Three rules:
          1. Exact members of :data:`PROFILE_EXCLUDE_KEYS` (machine-local
             paths, window placement, legacy path keys).
          2. Keys starting with ``_`` — one-shot migration markers; a fresh
             target profile should run its own (idempotent) migrators.
          3. ``data_sources/*/path`` values that are NOT URLs — post-1.0 the
             ``global`` source path points at the local cached base.ini,
             which is meaningless on another machine (the app re-derives it
             on load). URL-mapped custom sources survive: they're part of
             the user's setup and work anywhere.
        """
        if key in AppSettings.PROFILE_EXCLUDE_KEYS:
            return True
        if key.startswith("_"):
            return True
        if (
            key.startswith(f"{AppSettings.DATA_SOURCES_PREFIX}/")
            and key.endswith("/path")
        ):
            text = str(value) if value is not None else ""
            if not text.lower().startswith(("http://", "https://")):
                return True
        return False

    @staticmethod
    def profile_default_values() -> dict:
        """Every preference's default value, for materialising into a backup.

        A setting is only written to the backend when the user changes it, so
        anything still at its default has no key to enumerate. That made a
        backup silently partial (#383): restoring it could not put a
        preference *back* to its default, because the backup never said what
        the default was. Importing one therefore left every
        since-changed-from-default setting untouched — the Mission Labels
        case the issue was reported against, but equally theme, UI mode, the
        favourites prefix, and every checkbox.

        Built as a function rather than a class constant for two reasons:
        some keys (``merge_hierarchy``) are defined further down the class
        body, and the theme default lives in ``src.gui.theme``, which must
        stay a deferred import here. Not cached — it is built once per
        export, and a cache would go stale under tests that patch defaults.

        ``PROFILE_DEFAULT_EXCLUDE_KEYS`` documents what is deliberately left
        out and why. ``tests/test_settings_profile_defaults.py`` locks this
        map against the getters so a newly added setting can't quietly go
        missing from backups the way these did.
        """
        from src.gui.theme import DEFAULT_THEME
        from src.utils.tag_builder import DEFAULT_TAG_CONFIGS

        defaults: dict = {
            AppSettings.THEME: DEFAULT_THEME,
            AppSettings.UI_MODE: AppSettings.UI_MODE_SIMPLE,
            AppSettings.STRING_VIEW: AppSettings.STRING_VIEW_LIST,
            AppSettings.FONT_SIZE: AppSettings.FONT_SIZE_MEDIUM,
            AppSettings.ACTIVE_CHANNEL: AppSettings.DEFAULT_CHANNEL,
            AppSettings.SELECTED_LANGUAGE: AppSettings.DEFAULT_LANGUAGE,
            AppSettings.MERGE_HIERARCHY: list(AppSettings.AVAILABLE_SOURCES),
            AppSettings.FAVORITE_PREFIX: AppSettings.DEFAULT_FAVORITE_PREFIX,
            AppSettings.REP_XP_LABEL: AppSettings.DEFAULT_REP_XP_LABEL,
            AppSettings.MISSION_HEADER_EM_TAG: AppSettings.DEFAULT_MISSION_HEADER_EM_TAG,
            AppSettings.ENHANCEMENTS_ENABLED: True,
            AppSettings.INCLUDE_NEW_LINES: False,
            AppSettings.STATS_PREPEND: False,
            AppSettings.AUTO_WRITE_ENABLED: False,
            AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES: False,
            AppSettings.RS_ORE_NAME_ANNOTATIONS: True,
            AppSettings.APPLY_WHEN_DONE: True,
            AppSettings.ONEDRIVE_WARNING_DISMISSED: False,
            AppSettings.TUTORIAL_DISABLED: False,
            AppSettings.MINIMIZE_TO_TRAY: False,
            **{AppSettings.FEATURE_KEY_PREFIX + name: True for name in AppSettings.FEATURES},
            AppSettings.BLUEPRINT_SHOW_TAGS: False,
            AppSettings.BLUEPRINT_AUTO_SCAN_ON_STARTUP: False,
            AppSettings.BLUEPRINT_AUTO_SCAN_SHOW_POPUP: False,
            AppSettings.TAG_ANNOTATE_MISSION_DESCS: True,
            AppSettings.SCO_DRAWER_POSITION: AppSettings.SCO_DRAWER_POSITION_DEFAULT,
            AppSettings.SCO_DRAWER_HOTKEY: "",
            AppSettings.SCO_LABEL_SIZE: AppSettings.SCO_LABEL_SIZE_DEFAULT,
            AppSettings.SCO_RESULT_PLACE: AppSettings.SCO_RESULT_PLACE_DEFAULT,
            AppSettings.SCO_THEME: sco_themes.THEME_DEFAULT,
            AppSettings.SCO_THEME_FOLLOW_SHIP: False,
            AppSettings.SCO_THEME_NOT_IN_SHIP: sco_themes.NOT_IN_SHIP_DEFAULT,
            AppSettings.SCO_SCALE_WITH_WINDOW: False,
            AppSettings.SCO_ADVANCED_TELEMETRY: False,
            AppSettings.SCO_FOLLOW_ME: True,
            AppSettings.SCO_EARNINGS_AUTO_START: False,
            AppSettings.SCO_EARNINGS_MISSIONS: True,
            AppSettings.SCO_EARNINGS_NET_PER_HOUR: False,
            AppSettings.SCO_PANEL_OPACITY: AppSettings.SCO_PANEL_OPACITY_DEFAULT,
            AppSettings.SCO_DRAWER_HEIGHT: AppSettings.SCO_DRAWER_HEIGHT_DEFAULT,
            AppSettings.SCO_DRAWER_HEIGHT_CENTER: AppSettings.SCO_DRAWER_HEIGHT_CENTER_DEFAULT,
            AppSettings.SCO_DRAWER_WIDTH: AppSettings.SCO_DRAWER_WIDTH_DEFAULT,
            AppSettings.SCO_LANDSCAPE: AppSettings.SCO_LANDSCAPE_DEFAULT,
            AppSettings.SCO_LANDSCAPE_HEIGHT: AppSettings.SCO_LANDSCAPE_HEIGHT_DEFAULT,
            AppSettings.SCO_LANDSCAPE_WIDTH: AppSettings.SCO_LANDSCAPE_WIDTH_DEFAULT,
            AppSettings.SHIPS_PER_TYPE: AppSettings.SHIPS_PER_TYPE_DEFAULT,
            AppSettings.SCO_ALERT_SOUND: AppSettings.SCO_ALERT_SOUND_DEFAULT,
            AppSettings.SCO_WATCHED_MINERALS: "[]",
            AppSettings.SCO_ORDER_VOLUME: AppSettings.SCO_ORDER_VOLUME_DEFAULT,
            AppSettings.SCO_FINDER_SORT: AppSettings.SCO_FINDER_SORT_DEFAULT,
            AppSettings.SCO_ORDER_OWNED_ONLY: False,
            AppSettings.SCO_ORDER_QUALITY_STEPS: True,
            AppSettings.SCO_HIDDEN_READINGS: "",
            AppSettings.SCO_START_MODE: AppSettings.SCO_START_MANUAL,
        }
        # Composed from the same maps the getters read, so these can't drift.
        defaults.update({
            key: AppSettings.MISSION_HEADER_DEFAULTS[name]
            for name, key in AppSettings._MISSION_HEADER_SETTING.items()
        })
        defaults.update({
            key: True for key in AppSettings._MISSION_FIELD_SETTING.values()
        })
        defaults.update({
            key: default for key, default in AppSettings.SCO_OPTION_SETTING.values()
        })
        defaults.update({
            key: AppSettings._MISSION_TITLE_TAG_DEFAULTS.get(name, True)
            for name, key in AppSettings._MISSION_TITLE_TAG_SETTING.items()
        })
        from src.utils import safe_citizen as sc
        defaults.update(AppSettings.SAFE_CITIZEN_SWITCHES)
        defaults.update(AppSettings.CITIZEN_GUARD_SWITCHES)
        defaults[AppSettings.CITIZEN_GUARD_CLIP_SECONDS] = AppSettings.CITIZEN_GUARD_CLIP_DEFAULT
        defaults[AppSettings.CITIZEN_GUARD_CLIP_HOTKEY] = \
            AppSettings.CITIZEN_GUARD_CLIP_HOTKEY_DEFAULT
        defaults[AppSettings.SAFE_CITIZEN_ADVISOR_S] = sc.ADVISOR_DEFAULT
        defaults[AppSettings.SAFE_CITIZEN_VOICE] = sc.VOICE_DEFAULT
        defaults[AppSettings.SAFE_CITIZEN_VOLUME] = sc.VOLUME_DEFAULT
        defaults[AppSettings.SAFE_CITIZEN_SHIELD_STAGES] = ",".join(sc.SHIELD_STAGES_DEFAULT)
        defaults[AppSettings.SAFE_CITIZEN_HULL_STAGES] = ",".join(sc.HULL_STAGES_DEFAULT)
        prefix = AppSettings.SAFE_CITIZEN_ALERT_PREFIX
        defaults.update({f"{prefix}{alert}/on": on for alert, on in sc.ALERT_ON_DEFAULT.items()})
        defaults.update({f"{prefix}{alert}/repeat": repeat
                         for alert, repeat in sc.ALERT_REPEAT_DEFAULT.items()})
        defaults.update({f"{prefix}{alert}/level": level
                         for alert, level in sc.LEVEL_DEFAULT.items()})
        defaults.update({
            f"enhancements/categories/{cat}/enabled": True
            for cat in AppSettings.ENHANCEMENT_LABELS
        })
        # "" is the stored form of "use DEFAULT_TAG_CONFIGS", so materialising
        # it is what lets an import reset a customised Tag Builder back to
        # stock rather than leaving the customisation in place.
        defaults.update({
            AppSettings.tag_config_key(cat): "" for cat in DEFAULT_TAG_CONFIGS
        })
        return defaults

    @staticmethod
    def is_profile_default_materialised(key: str, value=None) -> bool:
        """True when *key*'s default belongs in a backup (see #383).

        *value* is threaded through to is_profile_excluded_key's own
        data_sources/*/path URL check, the same way export_all_values does
        for a real stored value — without it, that check sees no value and
        can't tell a URL-mapped default from a local one, so it falls back
        to treating any such key as non-URL (excluded). No default in
        profile_default_values() has that shape today, so this is currently
        a no-op in practice; passing it costs nothing and keeps the two
        exclusion checks answering the same question the same way if one
        ever does.
        """
        if key in AppSettings.PROFILE_DEFAULT_EXCLUDE_KEYS:
            return False
        if key.startswith(AppSettings.PROFILE_DEFAULT_EXCLUDE_PREFIXES):
            return False
        return not AppSettings.is_profile_excluded_key(key, value)

    @staticmethod
    def export_all_values() -> dict:
        """Snapshot every setting for a backup, defaults included.

        Works against either backend: ``QSettings.allKeys()`` (registry
        build) or ``JsonSettings.keys()`` (portable build / tests). Values
        that JSON can't serialise (e.g. a stray QByteArray) are skipped with
        a warning rather than poisoning the whole export — the known binary
        keys (window geometry/state) are already excluded by the filter.

        Defaults are laid down first and stored values written over them
        (#383), so the result describes the user's whole configuration
        rather than only the parts that happen to differ from stock. That is
        what makes an import able to restore a setting *to* its default.
        """
        backend = AppSettings.settings()
        if hasattr(backend, "allKeys"):
            keys = list(backend.allKeys())
        else:
            keys = backend.keys()

        out: dict = {
            key: value
            for key, value in AppSettings.profile_default_values().items()
            if AppSettings.is_profile_default_materialised(key, value)
        }
        for key in keys:
            value = backend.value(key)
            if AppSettings.is_profile_excluded_key(key, value):
                continue
            try:
                json.dumps(value)
            except (TypeError, ValueError):
                logger.warning(
                    "Export Settings: skipping non-serialisable value for key "
                    "%r (%s)", key, type(value).__name__,
                )
                continue
            out[key] = value
        return out

    @staticmethod
    def import_values(values: dict) -> int:
        """Write backup values into the live backend. Returns keys applied.

        Runs the same machine-specific filter as export (a hand-edited or
        pre-filter backup can't smuggle in a stale install path), writes
        everything else verbatim, and syncs once at the end. Existing keys
        not present in *values* are left untouched — an import layers the
        backup over the current profile rather than wiping it, so local
        state like the SC install path survives a same-machine restore.

        One exception to "only the keys the backup holds" (#416): the
        starter-blueprint seed marker describes the owned set, so it follows
        ``owned_items``. A backup that carries an owned set brings its marker
        too, and one from before 3.0 (no marker) resets it, so the next scan
        adds the starters to the restored set instead of leaving them out for
        good. A backup with no owned set leaves both alone, so it can't undo
        the one-shot and bring back a starter the user moved out of Owned.

        With Smart Sync on (#567) the backup's owned set is added to the
        current one rather than replacing it, and recorded in the ledger as
        it is added: replacing it would read as this PC moving every newer
        blueprint back to Available, and the next sync would take them off
        every other PC too.
        """
        backend = AppSettings.settings()
        applied = 0
        for key, value in values.items():
            if not isinstance(key, str) or not key:
                continue
            if key == AppSettings.DEFAULT_BLUEPRINTS_SEED:
                continue  # follows owned_items, below
            if key == AppSettings.OWNED_ITEMS and AppSettings.get_smart_sync_folder():
                try:
                    imported = set(json.loads(value)) if value else set()
                except (ValueError, TypeError):
                    imported = set()
                AppSettings.set_owned_items(AppSettings.get_owned_items() | imported)
                applied += 1
                continue
            if AppSettings.is_profile_excluded_key(key, value):
                continue
            backend.setValue(key, value)
            applied += 1
        if AppSettings.OWNED_ITEMS in values:
            seeded, pending = AppSettings._parse_default_blueprints_seed(
                values.get(AppSettings.DEFAULT_BLUEPRINTS_SEED, "")
            )
            backend.setValue(
                AppSettings.DEFAULT_BLUEPRINTS_SEED,
                AppSettings._encode_default_blueprints_seed(seeded, pending),
            )
            applied += 1
        backend.sync()
        logger.info("Import Settings: applied %d settings keys", applied)
        return applied

    @staticmethod
    def reconcile_imported_install_path() -> str:
        """Validate a just-imported Star Citizen path against this machine.

        The backup carries ``sc_install_root`` so the common restore (same
        PC, fresh portable unzip) doesn't make the user re-pick their game
        folder. But a backup from *another* machine can name a path that
        doesn't exist here, so the imported value is only trusted when
        :func:`_is_valid_sc_root` still recognises it as a real install.

        When it doesn't, both path keys are cleared so
        :meth:`get_sc_install_root` runs its normal detection chain instead
        of leaving the user pinned to a dead path.

        Returns one of :data:`INSTALL_PATH_RESTORED`,
        :data:`INSTALL_PATH_REDETECTED`, or :data:`INSTALL_PATH_NONE`.
        """
        imported = AppSettings.settings().value(AppSettings.SC_INSTALL_ROOT, "")

        if imported and _is_valid_sc_root(imported):
            # Re-persist through the setter so game_install_path is derived
            # from the active channel and can't disagree with the root.
            AppSettings.set_sc_install_root(imported)
            logger.info(f"Import Settings: restored SC install path {imported!r}")
            return AppSettings.INSTALL_PATH_RESTORED

        if imported:
            logger.info(
                f"Import Settings: backup's SC install path {imported!r} is not "
                f"valid on this machine — falling back to auto-detection"
            )
        settings = AppSettings.settings()
        settings.remove(AppSettings.SC_INSTALL_ROOT)
        settings.remove(AppSettings.GAME_INSTALL_PATH)

        detected = AppSettings.get_sc_install_root()
        if detected:
            logger.info(f"Import Settings: auto-detected SC install {detected!r}")
            return AppSettings.INSTALL_PATH_REDETECTED
        return AppSettings.INSTALL_PATH_NONE

    @staticmethod
    def get_post_import_apply_pending() -> bool:
        """Whether imported settings are still waiting for their first
        regenerate + apply (checked once per launch, then cleared)."""
        return AppSettings.settings().value(
            AppSettings.POST_IMPORT_APPLY_PENDING, False, type=bool
        )

    @staticmethod
    def set_post_import_apply_pending(pending: bool) -> None:
        """Set or clear the post-import "enhancements need applying" flag."""
        if pending:
            AppSettings.settings().setValue(
                AppSettings.POST_IMPORT_APPLY_PENDING, True
            )
        else:
            AppSettings.settings().remove(AppSettings.POST_IMPORT_APPLY_PENDING)

    @staticmethod
    def get_channel_user_ini_path(channel: str) -> Path:
        r"""Return ``{user_data_dir}\{channel}\user.ini`` for any channel.

        Unlike :meth:`get_user_ini_path` this doesn't run the legacy
        ``overrides.ini`` migration and doesn't depend on the *active*
        channel — Export/Import Settings walks every channel, not just the
        current one.
        """
        return AppSettings.get_user_data_dir() / channel / "user.ini"

    @staticmethod
    def export_channel_overrides() -> dict:
        """Collect ``{channel: user.ini text}`` for every channel with one.

        Reads ``user.ini`` (or the legacy ``overrides.ini`` when only that
        exists) from each known channel dir. Empty files are skipped — no
        point carrying zero-byte overrides in a backup.
        """
        overrides: dict = {}
        for channel in AppSettings.AVAILABLE_CHANNELS:
            path = AppSettings.get_channel_user_ini_path(channel)
            if not path.exists():
                legacy = path.parent / "overrides.ini"
                if legacy.exists():
                    path = legacy
                else:
                    continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError as e:
                logger.warning(
                    "Export Settings: could not read %s: %s", path, e
                )
                continue
            if text.strip():
                overrides[channel] = text
        return overrides
