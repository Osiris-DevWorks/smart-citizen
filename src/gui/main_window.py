"""Main window for Smart Citizen."""
import functools
import logging
import os
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import (
    Qt, QTimer, pyqtSlot, QModelIndex, QPoint, QPropertyAnimation, QEasingCurve, QRect, QSize,
    QEvent, QFileSystemWatcher,
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton,
    QFileDialog, QMessageBox, QTabWidget,
    QHeaderView, QFrame,
    QAbstractItemView, QMenu, QProgressDialog, QTextBrowser,
    QTableView, QStackedLayout, QStackedWidget, QSplitter, QGraphicsOpacityEffect,
    QDockWidget, QInputDialog, QScrollArea, QStyle,
    QSizePolicy,
)
from PyQt6.QtGui import QColor, QFont, QCursor, QPixmap, QIcon, QPalette, QScreen
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices

from src.gui.blueprint_tracker_tab import BlueprintTrackerTab, _relabel_details_button
from src.gui.coach_mark import CoachMarkStep, TutorialTour
from src.gui.combo_box import NoScrollComboBox
from src.gui.config_tab import ConfigTab
from src.gui.error_dialog import ErrorDialogHandler, _ErrorDialogEmitter
from src.gui.enhancements_tab import EnhancementsTab
from src.gui.filter_header import FilterHeaderView
from src.gui.log_tab import LogTab
from src.gui.global_hotkey import give_focus_back
from src.gui.overlay_tab import OverlayStatus, OverlayTab, hotkey_problem_text
from src.gui.sco_telemetry import STATUS_LIVE
from src.gui.simple_mode_widget import SimpleModeWidget
from src.gui.tray import TrayController
from src.gui.markdown_renderer import markdown_to_html as _md_to_html
from src.gui.string_editor_panel import StringEditorPanel, StringView
from src.gui.string_filter_bar import StringFilterBar
from src.gui.string_list import (
    LIST_DESCRIPTION, LIST_NAME, LIST_ORDER, LIST_STAR, SORT_BEST, SORT_KEY, SORT_NAME,
    StringListModel, StringListView, entry_text,
)
from src.gui.string_preview import preview_html, ship_list_html
from src.gui.string_table_model import (
    StringTableModel, COL_CATEGORY, COL_KEY, COL_DEFAULT, COL_CURRENT,
    COL_STAR, COL_ORDER, COL_CUSTOM, COL_STATUS, COL_OWNED,
    category_label, status_label, widest_text,
)
from src.gui.wrap_layout import WrapLayout
from src.gui.theme import (
    BRAND_FONT_FAMILY, blend, get_button_color, get_button_text_color,
    get_tagline_color, get_title_color, is_light,
)
from src.gui.workers import (
    AnimatedProgressDialog,
    AppliedStateWorker,
    BlueprintLogScanWorker,
    DataForgeExtractWorker,
    EnhancementsGeneratorWorker,
    FileLoaderWorker,
    LanguageBaseDownloadWorker,
    LanguageNameTablesRead,
    LiveBlueprintLogWorker,
    OrderSpinBoxDelegate,
    P4kExtractWorker,
    SelectAllDelegate,
    SmartSyncWorker,
    StaleWorkingFolderSweepWorker,
    StartupSyncWorker,
    WorkingFolderDeleteWorker,
)
from src.merger.ini_merger import merge_sources_by_hierarchy
from src.models.string_model import (
    CATEGORY_MISSIONS, CATEGORY_SHIPS, StringEntry, is_favoritable_ship,
)
from src.parser.ini_parser import (
    load_source_files, load_sources_from_settings, parse_ini_file, parse_ini_text,
    status_without_override, strip_unwritten_new_keys,
)
# Lives in the parser module so the Config tab's Apply Preview counts the same way (#443).
from src.parser.ini_parser import count_enhancement_categories as _count_enhancement_categories
from src.parser.ini_parser import UnreadUserIni
from src.gui.update_dialog import UpdateDialog
from src.gui.subreddit_link import SubredditLink
from src.gui.whats_new_dialog import WhatsNewDialog, open_donation_page
from src.utils.app_updater import AppUpdateCheckWorker, AppUpdateDownloadWorker
from src.utils.applied_file_validator import validate_applied_file as _validate_applied_file_impl
from src.utils.build_mode import IS_PORTABLE
from src.utils.entry_filter import ALL_CATEGORIES, STATUSES, Matches, filter_strings
from src.utils.install_scanner import channel_dirs
from src.utils.karolinger import (
    KAROLINGER_GUIDES_URL,
    video_url,
    with_guides_url,
)
from src.utils.perf import timed
from src.utils import window_placement
from src.utils.release_notes import bundled_release_notes, local_images, split_banner
from src.utils.resource_path import get_resource_path
from src.utils.owned_items import tags_fingerprint
from src.utils.pak_extractor import base_ini_is_fresh, linked_cache_folder_error, windows_reason
from src.utils.read_only import clear_read_only
from src.utils.settings import (
    AppSettings,
    CACHE_FOLDER_REFUSED,
    CACHE_FOLDER_UNREACHABLE,
    SC_LANGUAGE_IDS,
    cache_folder_failure,
)
from src.utils.i18n import tr
from src.utils.ship_sort_prefix import set_order, set_ship_name, split_ship_name
from src.utils.string_groups import (
    LINE_BREAK as _LOC_LINE_BREAK, PART_DESCRIPTION, PART_NAME, group_strings, search_words,
)
from src.utils.version import get_base_version, get_version
from src.utils.win_paths import win_plain_path

logger = logging.getLogger(__name__)

import re as _re_mod

# Trailing "[Edited with Smart Citizen vX.Y.Z]" tag (with the literal-\n
# leading separators the loc-string format uses for line breaks). Stripped
# from prior values before re-stamping so successive applies don't
# accumulate tags and a version bump rolls the stamp forward cleanly.
# _LOC_LINE_BREAK_PATTERN is the line break as a regex, for this pattern and
# the two below that strip a line along with the line breaks before it.
_LOC_LINE_BREAK_PATTERN = _re_mod.escape(_LOC_LINE_BREAK)
_JOURNAL_STAMP_RE = _re_mod.compile(
    "(?:" + _LOC_LINE_BREAK_PATTERN + r")*\[Edited with Smart Citizen v[^\]]+\]\s*$"
)

# Title-like journal keys we should NOT stamp — the stamp belongs at the
# end of journal body content, not in titles, short titles, sub-headings,
# or the "From:" sender line. ",P" is CIG's parallel-form suffix and
# should match alongside the bare key. Match is case-insensitive on the
# suffix so ``_Title``, ``_title``, and ``_TITLE`` all skip.
_JOURNAL_TITLE_KEY_RE = _re_mod.compile(
    r"_(?:title|shorttitle|subtitle|subheading|from)(?:,P)?$",
    _re_mod.IGNORECASE,
)

# Frontend version chip (main-menu watermark). CIG ships a key called
# ``Frontend_PU_Version`` whose value the main menu renders verbatim.
# We append a literal "\nLocalizations Enhanced with Smart Citizen vX.Y.Z" so
# users (and their screenshots / support tickets) can see at a glance that
# the localization has been customized, on its own second line rather than
# crowding the build-info line — same literal-\n line-break convention the
# journal stamp uses (see _JOURNAL_STAMP_RE above). Idempotency works the
# same way as the journal stamp: ``_FRONTEND_VERSION_STAMP_RE`` strips any
# prior watermark before re-appending the current one, so successive
# applies and version bumps don't accumulate suffixes. The regex is
# intentionally permissive — it matches the current "\n"-separated form as
# well as the original " | "-separated form (pre-2.3.0 installs already
# have that on disk) and the two legacy phrasings ("Enhanced by", "Enhanced
# with <3 by"), with or without a leading ``v`` on the version, so every
# on-disk watermark generation rolls forward cleanly on the next apply.
_FRONTEND_VERSION_KEY = "Frontend_PU_Version"
_FRONTEND_VERSION_STAMP_RE = _re_mod.compile(
    r"\s*(?:\|\s*|(?:" + _LOC_LINE_BREAK_PATTERN + r")+\s*)"
    r"(?:Localizations Enhanced (?:with|by)|Enhanced with <3 by)\s+Smart Citizen\s+v?[^\s|]+\s*$"
)

# Main-menu Play button reminder. A game patch leaves the applied global.ini
# in place, but that file has none of the keys the patch added, and the game
# shows those as raw @key names until Smart Citizen is run again. The Play
# button takes its label from the same file, so a second line on it is still
# there the first time the game starts after a patch. It uses the watermark's
# literal-\n line break and its idempotency: _PLAY_BUTTON_REMINDER_RE strips
# an earlier reminder, on a line of its own, before the current one is added,
# so applies don't stack it. If the wording changes, make the regex strip the
# old wording too, as _FRONTEND_VERSION_STAMP_RE does for the watermark's old
# phrasings.
_PLAY_BUTTON_KEY = "Frontend_play_star_citizen"
_PLAY_BUTTON_REMINDER = "Run Smart Citizen after every patch"
_PLAY_BUTTON_REMINDER_RE = _re_mod.compile(
    r"(?:^|\s*(?:" + _LOC_LINE_BREAK_PATTERN + r")+)\s*"
    + _re_mod.escape(_PLAY_BUTTON_REMINDER) + r"\s*$"
)


# The game draws the Play button's lines left-aligned and in capitals, so
# _centre_menu_lines pushes each shorter line right with no-break spaces (as
# wide as a space, and never trimmed or collapsed as a plain space can be)
# until it sits centred under the widest. The widths are the advances, in
# 1/20480 em, of the font the button is drawn in, read from Data.p4k. Most
# language slots draw it in Blender Pro Medium (Data/UI/fonts/Shared/
# fonts_en.swf) with no letter spacing. The four slots whose own
# Data/Localization/<slot>/UI/fonts/Shared/FontConfig.xml maps that font to
# Noto Sans SC, TC, JP or KR draw it in Noto Sans, and all four have the same
# space, no-break space, Latin and Cyrillic advances, so Russian, which
# borrows the Korean slot, is measured in it too. A character with no advance
# here counts as an average capital and an accented capital as its letter,
# while in Noto Sans a wide East Asian character is a full em and a Hangul
# syllable 0.92 em, as their glyphs are. The English label needs 19 spaces
# (19.3). A screenshot of the 4.10 menu agreed with Blender Pro's widths:
# under an earlier, longer wording it measured 25.9 spaces, where they give 26.0.
@dataclass(frozen=True)
class _MenuFont:
    """A font the Play button is drawn in, by its advances in 1/20480 em."""

    advances: dict  # the space and the capitals
    other: int  # any other character: the average capital
    wide: int = 0  # a wide East Asian character, in a font that draws them
    hangul: int = 0  # a Hangul syllable


_BLENDER_PRO_MEDIUM = _MenuFont(
    advances={
        " ": 4760,
        "A": 11600, "B": 11360, "C": 11080, "D": 11540, "E": 10460, "F": 10020,
        "G": 12120, "H": 11580, "I": 4560, "J": 9560, "K": 10700, "L": 9720,
        "M": 13720, "N": 11700, "O": 11860, "P": 11020, "Q": 11880, "R": 11780,
        "S": 11680, "T": 10320, "U": 11340, "V": 11080, "W": 15040, "X": 10520,
        "Y": 10240, "Z": 10260,
    },
    other=11030,
)
_NOTO_SANS = _MenuFont(
    advances={
        " ": 4580,
        "A": 12440, "B": 13460, "C": 13060, "D": 14060, "E": 12040, "F": 11300,
        "G": 14120, "H": 14900, "I": 6000, "J": 10980, "K": 13240, "L": 11120,
        "M": 16620, "N": 14780, "O": 15200, "P": 12940, "Q": 15200, "R": 13020,
        "S": 12220, "T": 12260, "U": 14760, "V": 11780, "W": 17980, "X": 11740,
        "Y": 10880, "Z": 12340,
        # The Cyrillic capitals U+0410 to U+042F, by code point, since they
        # look the same as Latin ones as text.
        **dict(zip((chr(code) for code in range(0x410, 0x430)), (
            12440, 13280, 13460, 11400, 14580, 12040, 18400, 12680, 15020, 15020, 13280,
            14420, 16620, 14900, 15200, 14740, 12940, 13060, 12260, 11760, 16740, 11740,
            14680, 13660, 19780, 19980, 16460, 18240, 13280, 13060, 20760, 13320,
        ))),
    },
    other=13020,
    wide=20480,
    hangul=18840,
)
_NOTO_SANS_SLOTS = frozenset(
    SC_LANGUAGE_IDS[language]
    for language in ("chinese", "chinese_traditional", "japanese", "korean")
)
_MENU_PAD = "\u00a0"

# #268, #446: "Scan Logs for Owned Blueprints" reads LIVE, and HOTFIX when it is
# present. HOTFIX is a same-account emergency-patch channel on the same server
# as LIVE, so the two share one account/blueprint progression and a blueprint
# earned on one shows up in the other's logs too. PTU/EPTU/TECH-PREVIEW are
# separate test servers with their own progression, wiped more often, so they
# are NEVER scanned, whichever channel is selected in Config. This tuple is the
# only list the scan can draw from: _channels_to_scan builds the queue from it
# and _start_next_blueprint_scan refuses anything that is not in it.
_SCANNED_CHANNELS = (AppSettings.CHANNEL_LIVE, AppSettings.CHANNEL_HOTFIX)

# How long a failed Battlestations ask waits before it is asked again (5.0.0).
BS_RETRY_S = 60.0

# What MainWindow._stop_workers_for_close logs for a worker still running
# past its bound, by the attribute that holds it. The extractions' text is the
# default. Module level, so a MagicMock self in the tests cannot stand in for
# it.
_CLOSE_STILL_RUNNING_DEFAULT = (
    "An extraction was still cleaning up when Smart Citizen closed; the next "
    "extraction removes what is left"
)
_CLOSE_STILL_RUNNING_WARNINGS = {
    "_enhancements_worker": (
        "Enhancement generation was still stopping when Smart Citizen closed. "
        "Its files are each whole, and the next start offers to generate again"
    ),
}


def _matches_applied_output(stock_dict: dict, merged_dict: dict, applied_dict: dict) -> bool:
    """True if *applied_dict* already holds what a real apply would write.

    Pure/Qt-free (#387) so it's directly testable -- see
    test_apply_already_applied.py. _compute_already_applied resolves the
    three dicts this takes.

    ``merge_ini_files`` (the actual writer) writes every key of its
    structure-preservation source file (the stock base.ini), with the stock
    value where *merged_dict* doesn't override it, and adds the keys
    *merged_dict* has that ``stock_dict`` lacks (the New strings
    ``_merge_for_apply`` left in). So every stock key is compared, and the
    added keys must be the same on both sides: a file applied with Include
    discovered items on no longer matches once it is off, because a new apply
    would take those strings out again.
    """
    for key, stock_value in stock_dict.items():
        if applied_dict.get(key) != merged_dict.get(key, stock_value):
            return False
    added = {key: value for key, value in merged_dict.items() if key not in stock_dict}
    return added == {key: value for key, value in applied_dict.items() if key not in stock_dict}


def _user_cfg_language_matches(selected_language: str, actual_g_language: str | None) -> bool:
    """True if user.cfg's actual g_language already matches what
    *selected_language* should resolve to (#398 review).

    Pure/Qt-free so it's directly testable: no file I/O, just the
    SC_LANGUAGE_IDS resolution and a case-insensitive compare (user.cfg's own
    parser is case-insensitive on the value, per ensure_user_cfg_language).
    See _compute_already_applied for why content matching alone isn't enough.
    """
    expected = SC_LANGUAGE_IDS.get(selected_language, selected_language)
    return (actual_g_language or "").lower() == (expected or "").lower()


def _drop_none_entries(entries: list) -> list:
    """Strip stray ``None`` items out of a freshly loaded entries list (#389).

    Runs once where entries are first received, so every consumer
    (``_restore_pending_user_edits``, ``_string_categories``, the table
    model) sees a clean list. It can't undo the native heap corruption behind
    #389, only stop a corrupted list from also crashing the UI thread.

    Anything index-aligned with *entries* (the loader's ``sort_keys``) goes
    stale when this drops an item, so a caller holding one must rebuild it.
    """
    clean = [e for e in entries if e is not None]
    dropped = len(entries) - len(clean)
    if dropped:
        logger.warning(
            "Dropped %d None entr%s from a freshly loaded list (#389)",
            dropped, "y" if dropped == 1 else "ies",
        )
    return clean


def _overrides_of(entries: list) -> dict:
    """{key: custom_value} for every entry that has one."""
    return {e.key: e.custom_value for e in entries if e.custom_value}


def _channels_to_scan(present_channels) -> list:
    """Which channels a "Scan Logs for Owned Blueprints" run covers (#446).

    LIVE, then HOTFIX, each only when it is in *present_channels* (the channel
    names that exist under the install root). Never anything else: PTU, EPTU
    and TECH-PREVIEW are separate test servers that are wiped more often, so
    they are left out whatever *present_channels* holds and whichever channel
    is selected in Config. Pure/Qt-free so it's directly testable -- see
    test_blueprint_scan_channels.py.
    """
    present = set(present_channels)
    return [channel for channel in _SCANNED_CHANNELS if channel in present]


def _is_dir_safe(path) -> bool:
    """Path.is_dir() that treats an unreadable or offline location as "not
    there". Python 3.11 (what the shipped exe runs) re-raises errors such as
    access denied or a disconnected network drive from Path.is_dir(), which
    would escape a Qt slot as a crash dialog."""
    try:
        return Path(path).is_dir()
    except OSError:
        return False


def _scan_queue_for_root(root) -> list:
    """The channels a scan would cover under the install root *root*: LIVE and
    HOTFIX, whichever of the two has a folder there (#446). Empty when *root*
    is unset, unreadable or offline, or neither folder exists (channel_dirs
    swallows the OSError Path.is_dir() can raise). The only place the scan
    looks at the disk to choose channels, so the manual button and the startup
    auto-scan cannot disagree."""
    if not root:
        return []
    present = {folder.name for folder in channel_dirs(Path(root))}
    return _channels_to_scan(present)


# The last "data folder could not be reached" line _blueprint_notification_files
# logged at WARNING. The same line again (the run's next channel, the next
# scan, the overlay's start) goes to DEBUG, so one failure is one WARNING, and
# a data folder that answers again clears it, so a later failure warns again.
_data_folder_warning = ""


def _blueprint_notification_files(channel: str, channel_dir) -> tuple:
    """The loc files a read of *channel*'s logs takes the "Received
    Blueprint" notification's text from, besides the English text it always
    looks for (#564). The game logs the notification in the language it
    shows, so these are that channel's own files, whichever channel is
    active: its base.ini for the selected language as the table reads it
    (the English one until the language's own is fetched), and the
    global.ini applied to the game in its install folder *channel_dir*, which
    holds what the game shows (an override once applied, or another tool's
    file).

    Named on the main thread without making any folder (one check sees
    whether the language's own file is there), and read on the worker's,
    since each can be about 11 MB. When the data folder cannot be reached
    only the applied file is named: the read is of the install's logs and
    must not fail on the data folder. That is one WARNING for as long as the
    same failure lasts (``_data_folder_warning``)."""
    global _data_folder_warning
    language = AppSettings.get_selected_language()
    files = []
    try:
        base_ini = AppSettings.get_base_ini_leaf(language, channel)
        if language != AppSettings.DEFAULT_LANGUAGE and not base_ini.exists():
            # What the table reads until the language's own file is fetched
            # (AppSettings.get_global_source_base_ini, #502).
            base_ini = AppSettings.get_base_ini_leaf(AppSettings.DEFAULT_LANGUAGE, channel)
        files.append(base_ini)
        _data_folder_warning = ""
    except OSError as exc:
        message = (f"Blueprint log read: the data folder could not be reached ({exc}), so "
                   f"the notification's text comes from the game's applied global.ini alone")
        logger.log(logging.DEBUG if message == _data_folder_warning else logging.WARNING,
                   message)
        _data_folder_warning = message
    files.append(AppSettings.get_applied_global_ini(channel_dir, language))
    return tuple(files)


def _sco_cache_file(name: str, holds: str) -> Path | None:
    """Where the overlay keeps its file *name* (*holds*, for the log) in the
    active channel's cache folder, or None where Windows refuses that folder:
    the overlay can start before anything was ever written to the data folder
    (#627). What needs it goes without, and is tried again later."""
    try:
        return AppSettings.get_cache_dir() / name
    except OSError as e:
        logger.warning(f"SCO: no cache folder for {holds}: {e}")
        return None


def _normalized_folder(path) -> str:
    """*path* as text two folders can be compared by (#486): absolute, without
    the ``\\\\?\\`` long-path prefix, one kind of separator, no trailing
    separator and, on Windows, one case. Text only, nothing is read or made."""
    return os.path.normcase(os.path.abspath(win_plain_path(path)))


def _resolved_folder(path) -> str:
    """:func:`_normalized_folder` with links followed (#486): a junction, a
    symlink, a subst drive or an 8.3 short name becomes the folder it stands
    for. Non-strict, so a folder that does not exist yet resolves through the
    part of it that does. Reads the disk, makes nothing."""
    return os.path.normcase(os.path.realpath(win_plain_path(path)))


def _folders_overlap(a: str, b: str) -> bool:
    """True when folder text *a* is *b*, sits inside it or holds it."""
    # join(x, "") ends x with one separator, so a sibling whose name only
    # starts like the other folder's (dataforge-old) is not inside it.
    return (a == b
            or a.startswith(os.path.join(b, ""))
            or b.startswith(os.path.join(a, "")))


def _cache_folder_overlapping(queued) -> Path | None:
    """The DataForge cache folder that *queued* is, sits inside or contains, or
    None when it overlaps none of them (#486).

    Every channel's cache folder under the current cache location counts,
    not only the active channel's: each is the cache in use for its channel.
    Built with ``get_dataforge_cache_leaf``, which creates nothing, unlike
    ``get_dataforge_cache_dir``. Two folders overlap when their normalized
    text does or, failing that, their resolved paths do: the cache location
    is not always stored resolved (an override is, the registry-mode default
    is not), so the same folder reached through a junction, a symlink, a
    subst drive or an 8.3 short name can be spelled two ways.
    """
    target = _normalized_folder(queued)
    resolved = _resolved_folder(queued)
    for channel in AppSettings.AVAILABLE_CHANNELS:
        leaf = AppSettings.get_dataforge_cache_leaf(channel)
        if (_folders_overlap(target, _normalized_folder(leaf))
                or _folders_overlap(resolved, _resolved_folder(leaf))):
            return leaf
    return None


def _stamp_frontend_version(merged: dict) -> dict:
    """Append the Smart Citizen watermark to Frontend_PU_Version in place, on
    its own line (a literal "\\n" — see the module comment above this
    function's constants for why).

    Skips entirely if the key is not present in *merged* — we don't
    fabricate the key when stock doesn't have it. Mutates and returns
    *merged* so the call site reads symmetrically with the journal stamp.
    """
    if _FRONTEND_VERSION_KEY not in merged:
        return merged
    from src.utils.version import get_version
    base = _FRONTEND_VERSION_STAMP_RE.sub("", merged[_FRONTEND_VERSION_KEY]).rstrip()
    merged[_FRONTEND_VERSION_KEY] = (
        f"{base}{_LOC_LINE_BREAK}Localizations Enhanced with Smart Citizen v{get_version()}"
    )
    return merged


def _menu_text_width(text: str, font: _MenuFont = _BLENDER_PRO_MEDIUM) -> int:
    """Estimated width of *text* on the main menu, in 1/20480 em of *font*."""
    width = 0
    for ch in text.upper():
        if ch.isspace():
            width += font.advances[" "]
            continue
        letter = unicodedata.normalize("NFD", ch)[0]  # an accented capital as its letter
        if letter in font.advances:
            width += font.advances[letter]
        elif font.wide and unicodedata.east_asian_width(ch) in ("W", "F"):
            hangul = unicodedata.name(ch, "").startswith("HANGUL SYLLABLE")
            width += font.hangul if hangul else font.wide
        else:
            width += font.other
    return width


def _centre_menu_lines(lines: list[str], font: _MenuFont = _BLENDER_PRO_MEDIUM) -> list[str]:
    """Pad the start of each line with no-break spaces so it sits centred
    under the widest in *font*, since the game left-aligns the Play button's
    lines."""
    widths = [_menu_text_width(line, font) for line in lines]
    widest = max(widths)
    space = font.advances[" "]
    return [_MENU_PAD * round((widest - width) / (2 * space)) + line
            for line, width in zip(lines, widths)]


def _add_play_button_reminder(merged: dict, sc_language_id: str = "") -> dict:
    """Add the Play button reminder to Frontend_play_star_citizen in place, on
    its own line (_LOC_LINE_BREAK, as the watermark uses), with every line
    centred by _centre_menu_lines in the font the game draws the button in
    for *sc_language_id* (the language slot the file is written to, as
    SC_LANGUAGE_IDS names it). A blank label leaves the reminder as the
    button's only line, with no empty line above it.

    Skips if the key is not in *merged*, as _stamp_frontend_version does, so
    the key is never added. Mutates and returns *merged*.
    """
    if _PLAY_BUTTON_KEY not in merged:
        return merged
    label = _PLAY_BUTTON_REMINDER_RE.sub("", merged[_PLAY_BUTTON_KEY])
    lines = [line.strip() for line in label.split(_LOC_LINE_BREAK)]
    if not any(lines):
        lines = []
    font = _NOTO_SANS if sc_language_id in _NOTO_SANS_SLOTS else _BLENDER_PRO_MEDIUM
    merged[_PLAY_BUTTON_KEY] = _LOC_LINE_BREAK.join(
        _centre_menu_lines(lines + [_PLAY_BUTTON_REMINDER], font)
    )
    return merged


def _stamp_journal_entries(merged: dict, stock: dict | None = None) -> dict:
    """Append a Smart Citizen version stamp to Journal entries SC produced or modified.

    A Journal entry counts as "modified by Smart Citizen" if its merged
    value differs from the stock CIG value, or if it's a key SC added that
    doesn't exist in stock at all. That covers both user-edited journals
    AND auto-generated enhancements (Mining Compendium etc.) while leaving
    untouched stock CIG entries alone.

    *stock* is the stock-only key→value dict (typically the parsed base.ini).
    Passing None disables the stock comparison and stamps every Journal key
    in *merged* — kept as a fallback for callers that don't have stock.

    Idempotent: re-applying with no edits produces byte-identical output.
    The trailing stamp regex strips a prior version's tag before appending
    the current one, so version bumps roll the stamp forward cleanly.
    """
    from src.utils.version import get_version
    version = get_version()
    new_stamp = f"{_LOC_LINE_BREAK * 2}[Edited with Smart Citizen v{version}]"
    stock = stock or {}
    out: dict = {}
    for key, value in merged.items():
        if StringEntry.extract_category(key) != "Journal":
            out[key] = value
            continue
        # Title-like keys (Title / ShortTitle / SubTitle / SubHeading /
        # From) belong to the journal's header chrome, not its body —
        # stamping them would put the version tag in the entry title,
        # which the user explicitly does not want.
        if _JOURNAL_TITLE_KEY_RE.search(key):
            out[key] = value
            continue
        # Strip any prior stamp from the merged value before deciding
        # whether SC modified it — otherwise an already-stamped value from
        # a previous apply would compare unequal to stock and re-stamp,
        # which is benign but wasteful.
        unstamped = _JOURNAL_STAMP_RE.sub("", value).rstrip()
        if stock and stock.get(key, _SENTINEL_MISSING) == unstamped:
            # Stock-equivalent content; SC didn't produce or modify it.
            out[key] = unstamped
            continue
        out[key] = unstamped + new_stamp
    return out


# Sentinel used for "key not in stock" so we can distinguish that from
# "stock has empty string for this key" — the empty-string case is a
# legitimate stock value that should still match an empty merged value.
_SENTINEL_MISSING = object()


@dataclass(frozen=True)
class _ApplyMergeInputs:
    """The window and settings state the Apply merge reads, captured as plain
    data on the main thread so one merge implementation serves both
    apply_to_game and the background already-applied check (#398 review)."""

    user_overrides: dict       # key -> custom_value, for entries the user edited
    include_new: bool          # the Config tab's "Include discovered items"
    owned: set
    enclosings: tuple
    bp_header: "str | None"
    # The game's language slot the file is written to (SC_LANGUAGE_IDS), which
    # picks the font the Play button reminder is centred in. No default, so a
    # place that builds these inputs without it fails instead of centring
    # every language in Blender Pro.
    sc_language_id: str
    # The [BP Complete] mission record ({title key: desc keys}), empty while
    # the General Tags switch is off. The merge works out which titles are
    # complete from the strings it writes (blueprint_meta.complete_titles_in_strings).
    bp_complete_record: dict = field(default_factory=dict)
    # The Features switches (5.0.0). Localization Enhancements off leaves the
    # generated text out of the file, and String Editor off leaves the
    # player's own edits out until it is back on; user.ini keeps them.
    game_text: bool = True
    string_edits: bool = True


def _merge_for_apply(sources_dict: dict, hierarchy: list, inputs: _ApplyMergeInputs) -> dict:
    """Build the merged dict apply_to_game() writes, without writing it.

    Shared by apply_to_game and the already-applied check (#387) so the two
    can never compute different content for the same loaded state. A key in it
    that base.ini lacks is one the writer adds to the file. Mutates
    *sources_dict* in place (taking out the New strings that are not
    written), matching apply_to_game's own behavior; sources_dict["global"]
    is never touched, so the caller's later reads of it are unaffected.
    """
    stock_dict = sources_dict.get(AppSettings.SOURCE_GLOBAL, {})

    # A part switched off writes nothing of its own (the Features switches).
    # Taken out of sources_dict too, so the counts read from it afterwards
    # say what was written.
    left_out = set()
    if not inputs.game_text:
        left_out.add(AppSettings.SOURCE_ENHANCEMENTS)
    if not inputs.string_edits:
        left_out.add(AppSettings.SOURCE_USER)
    for name in left_out:
        sources_dict.pop(name, None)
    hierarchy = [name for name in hierarchy if name not in left_out]
    overrides = inputs.user_overrides if inputs.string_edits else {}

    # Leave out the New strings (status "New", not in base.ini) that are not
    # written: the discovered items while "Include discovered items" is off.
    # Before the merge, so they reach neither a variant of the same item
    # (sync_key_variants) nor the counts read from sources_dict afterwards.
    new_keys = strip_unwritten_new_keys(sources_dict, overrides, inputs.include_new)
    user_overrides = {
        k: v for k, v in overrides.items() if k in stock_dict or k in new_keys
    }

    # Merge all sources in hierarchy order, with user edits on top
    merged_dict = merge_sources_by_hierarchy(sources_dict, hierarchy, user_overrides)

    # Which missions get [BP Complete], from these strings rather than the last
    # load's: Simple mode applies straight after a generation, before the
    # reload. Before the [Owned] weave, so the bullets are read as written.
    bp_complete_titles: frozenset = frozenset()
    if inputs.owned and inputs.bp_complete_record:
        from src.utils.blueprint_meta import complete_titles_in_strings
        bp_complete_titles = complete_titles_in_strings(
            merged_dict, inputs.bp_complete_record, inputs.owned,
            enclosings=inputs.enclosings,
            default_values=sources_dict.get(AppSettings.SOURCE_GLOBAL, {}),
            bp_header=inputs.bp_header,
        )

    # #157: weave [Owned] into blueprint lists so the tag reaches the
    # applied game file (apply re-loads sources from disk, where the
    # live owned overlay isn't baked in). Idempotent.
    if inputs.owned:
        from src.utils.blueprint_meta import item_names_written
        from src.utils.owned_items import apply_owned_to_value
        # From these strings too, for the reason above.
        _written = item_names_written(merged_dict, stock_dict, inputs.enclosings)
        for _k, _v in list(merged_dict.items()):
            _nv = apply_owned_to_value(
                _v, inputs.owned, enclosings=inputs.enclosings, bp_header=inputs.bp_header,
                written=_written,
            )
            if _nv != _v:
                merged_dict[_k] = _nv

    # [BP Complete] on the complete titles, for the same reason. Also strips
    # one an override carries for a mission no longer complete, as the weave
    # above does [Owned]. Idempotent.
    from src.utils.owned_items import apply_bp_complete_to_title, has_bp_complete_tag
    for _k, _v in list(merged_dict.items()):
        _complete = _k in bp_complete_titles
        if _complete or has_bp_complete_tag(_v):
            merged_dict[_k] = apply_bp_complete_to_title(_v, _complete)

    # Stamp Journal entries Smart Citizen produced or modified —
    # both user-edited journals AND auto-generated journal
    # enhancements (Mining Compendium etc.) qualify; stock CIG
    # content is left alone. Comparison is against the stock
    # base.ini values from sources_dict["global"], so any merged
    # value that diverges from stock gets the stamp. Purely
    # write-time and idempotent across re-applies.
    merged_dict = _stamp_journal_entries(merged_dict, stock_dict)

    # Add the Play button reminder to run Smart Citizen after every patch,
    # centred in the font of the language slot the file is written to.
    # Idempotent across re-applies, and skipped if stock doesn't ship the key.
    _add_play_button_reminder(merged_dict, inputs.sc_language_id)

    # Stamp the main-menu version chip so the game shows that
    # Smart Citizen is active. Idempotent across re-applies and
    # version bumps; skipped if stock doesn't ship the key.
    return _stamp_frontend_version(merged_dict)


def _enhancement_summary_block(categories, bp_complete_count: "int | None" = None) -> str:
    """The Apply success box's enhancements lines: one per category, biggest
    first. *bp_complete_count*, the titles carrying [BP Complete] in the file
    just written, goes on its own line under Missions; None (the General Tags
    switch off) leaves that line out."""
    if not categories:
        return "  Smart Citizen enhancements: 0"
    lines = []
    for cat, count in categories.most_common():
        lines.append(f"    {cat}: {count:,}")
        if cat == CATEGORY_MISSIONS and bp_complete_count is not None:
            lines.append("      " + tr("apply.bp_complete_count", count=f"{bp_complete_count:,}"))
    total = sum(categories.values())
    return f"  Smart Citizen enhancements ({total:,} total):\n" + "\n".join(lines)


@dataclass(frozen=True)
class _AppliedStateSnapshot:
    """Everything _compute_already_applied needs, captured on the main thread
    so the worker never reads live widget, entry or settings state."""

    merge_inputs: _ApplyMergeInputs
    target_path: Path          # the game's applied global.ini
    channel_path: str          # where user.cfg lives
    selected_language: str


def _compute_already_applied(snapshot: _AppliedStateSnapshot, should_stop=lambda: False) -> bool:
    """True if what's loaded already matches the game's global.ini on disk
    (#387): lets the Apply button read green when nothing has changed since
    the last apply. Resolves the dicts _matches_applied_output needs and
    delegates the comparison to it (see that function for how the keys
    base.ini lacks are compared).

    Runs on AppliedStateWorker. *should_stop* is polled between the
    expensive steps so a superseded check gives up early; stopping returns
    False like every other doubt (no applied file yet, no stock base.ini
    loaded, a mismatch): wrongly reporting green would hide a real pending
    change, so every uncertain outcome reads as "not applied".

    Also requires user.cfg's actual g_language to match the selected language
    (#398 review). File content alone isn't enough: switching language in the
    UI never touches user.cfg (ensure_user_cfg_language only runs at window
    init and apply time), so switching back to a language applied earlier
    reads as "already applied" on content while the game still points at
    another language. Only Apply fixes that, so it must stay reachable.
    """
    if not snapshot.target_path.exists():
        return False
    sources_dict, hierarchy, _mrk = load_sources_from_settings()
    # Apply saves user.ini from the loaded entries before it reloads the
    # sources, so the user source it merges is exactly the snapshot's
    # overrides. The copy on disk can still hold an override the user has
    # since cleared, which would make a pending change read as applied.
    sources_dict.pop(AppSettings.SOURCE_USER, None)
    stock_dict = sources_dict.get(AppSettings.SOURCE_GLOBAL, {})
    if not stock_dict or should_stop():
        return False

    merged_dict = _merge_for_apply(sources_dict, hierarchy, snapshot.merge_inputs)
    if should_stop():
        return False

    # strip_values=False: the writer puts every merged value in verbatim, and a
    # user override can start or end with a space (a space favourite prefix,
    # #100). Stripping the applied side made such an override compare unequal
    # after every real apply, so the button stayed red.
    applied_dict = parse_ini_file(snapshot.target_path, strip_values=False)
    if should_stop() or not _matches_applied_output(stock_dict, merged_dict, applied_dict):
        return False

    from src.utils.user_cfg import get_user_cfg_language

    return _user_cfg_language_matches(
        snapshot.selected_language, get_user_cfg_language(snapshot.channel_path),
    )


def _blueprint_scan_since(force_rescan: bool, watermark):
    """The effective watermark a "Scan Logs for Owned Blueprints" run should
    pass to the scanner (#308).

    A forced rescan (the Blueprint Tracker's "Rescan all logs" checkbox)
    ignores any saved watermark and re-walks every log back to the
    scanner's own March-2026 epoch floor -- for the rare case a user's
    owned set drifted (e.g. an accidental unown) and a normal incremental
    scan won't recover the missing blueprint. Pure/Qt-free so it's
    directly testable -- see test_blueprint_force_rescan.py.
    """
    return None if force_rescan else watermark


def _journal_stamp_for_entry(entry) -> str | None:
    """Return the rendered stamp text for *entry*'s preview, or None.

    Mirrors the apply-time stamp policy at the entry level: an entry
    qualifies for a stamp if it's a Journal entry whose key is body
    content (not a title/header field) and that's either user-edited
    (non-empty ``custom_value``) or enhancement-sourced. Stock CIG
    entries with no user touch, and any title-like key, return None.
    """
    if entry.category != "Journal":
        return None
    if _JOURNAL_TITLE_KEY_RE.search(entry.key):
        return None
    if not (entry.custom_value or entry.source_file == AppSettings.SOURCE_ENHANCEMENTS):
        return None
    from src.utils.version import get_version
    return f"[Edited with Smart Citizen v{get_version()}]"


# Pixels the String Editor's table scrolls horizontally per wheel notch /
# arrow-button click. See the setSingleStep call in create_strings_tab for
# why Qt's own value (derived from column widths) is too coarse.
HORIZONTAL_SCROLL_STEP = 24


# The answers _ask_stop_or_background gives.
_ANSWER_STOP = "stop"
_ANSWER_BACKGROUND = "background"
_ANSWER_CANCEL = "cancel"


def _ask_stop_or_background(parent, title: str, body: str) -> str:
    """The question Esc or the X on a running job's progress dialog asks
    (#471, #483): Stop, Run in Background or Cancel, with Cancel the default
    and what Esc picks. Returns _ANSWER_STOP, _ANSWER_BACKGROUND or
    _ANSWER_CANCEL. The DataForge extraction and enhancement generation ask
    it, each with its own title and body."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(body)
    stop_btn = box.addButton(
        tr("extract.dataforge_stop_btn"), QMessageBox.ButtonRole.DestructiveRole
    )
    background_btn = box.addButton(
        tr("extract.dataforge_background_btn"), QMessageBox.ButtonRole.AcceptRole
    )
    cancel_btn = box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(cancel_btn)
    box.setEscapeButton(cancel_btn)
    box.exec()
    clicked = box.clickedButton()
    if clicked is stop_btn:
        return _ANSWER_STOP
    if clicked is background_btn:
        return _ANSWER_BACKGROUND
    return _ANSWER_CANCEL


# What _base_ini_to_extract finds.
_BASE_INI_MISSING, _BASE_INI_OUTDATED = "missing", "outdated"


def _base_ini_to_extract() -> "str | None":
    """Whether global.ini has to be extracted from Data.p4k: _BASE_INI_MISSING
    or _BASE_INI_OUTDATED, or None when base.ini is up to date or there is
    nothing to extract it with (unp4k not bundled yet, game path not set)."""
    p4k_path = AppSettings.get_p4k_path()
    base_ini = AppSettings.get_cache_dir() / "base.ini"
    if not AppSettings.get_unp4k_exe_path().exists() or not p4k_path.exists():
        return None
    if not base_ini.exists():
        return _BASE_INI_MISSING
    # Data.p4k's size says whether the game changed, not its modified
    # time, which the launcher's file check moves on a game launch (#522,
    # the rule #209 gave the DataForge cache).
    return None if base_ini_is_fresh(p4k_path, base_ini) else _BASE_INI_OUTDATED


def _ends_its_run_on_an_error(method):
    """For the steps of a run that no worker is behind: an error nobody expected
    there still ends the run. Left waiting (_after_base_ini) it counted as a job
    for good, with the Simple page busy and all it depends on locked until a
    restart. A job that is running ends the run itself."""
    @functools.wraps(method)
    def step(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception:
            self._after_base_ini = None
            if not self._job_running():
                self._end_simple_run()
            raise
    return step


class MainWindow(QMainWindow):
    """Main application window."""

    def __init__(self, installer_data_move=None):
        super().__init__()
        # #455: what the data move Setup asked for did, reported once at startup
        # (_report_installer_data_move).
        self._installer_data_move = installer_data_move
        self.setWindowTitle(tr("window.title", version=get_version()))
        # Position only; the size is set after the UI is built — restored from
        # saved geometry, or sized to the compact content hint on first run
        # (#180 follow-up: open as small as the layout allows). See
        # restore_window_state().
        self.move(100, 100)

        # Set window icon (taskbar + window title bar + favicon)
        icon_path = get_resource_path(os.path.join("assets", "logo.ico"))
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        # Data
        self.entries: list[StringEntry] = []
        self.filtered_row_indices: list[int] = []
        self.default_values: dict = {}  # Store default values from cached base source
        # The user.ini a load could not read, while the table holds no edit
        # read from it: nothing is saved over it (#700).
        self._user_ini_unread: Optional[UnreadUserIni] = None
        # What user.ini held at the table's last load or save, and the user
        # source it was read from, so a reload restores only the edits not in
        # it (_snapshot_pending_user_edits, #531).
        self._saved_overrides: dict[str, str] = {}
        self._saved_overrides_source: Optional[str] = None
        # Runs out once the user stops making edits: they are saved then.
        self._edits_timer = QTimer(self)
        self._edits_timer.setSingleShot(True)
        self._edits_timer.setInterval(self._EDITS_PAUSE_MS)
        self._edits_timer.timeout.connect(self._save_edits)
        self._edits_backed_up = False   # user.ini as it was before them is among the snapshots

        # File loader worker
        self._loader_worker: Optional[FileLoaderWorker] = None

        # Startup sync worker
        self._startup_sync_worker: Optional[StartupSyncWorker] = None

        # Per-language base.ini download worker (#30)
        self._lang_dl_worker: Optional[LanguageBaseDownloadWorker] = None
        # The startup check for a newer community translation (#579)
        self._lang_check_worker: Optional[LanguageBaseDownloadWorker] = None
        # The dialog of what waits for that check's file, None while nothing
        # does, and whether it is a run, which cannot go on without the file
        # (see _fetch_language_first).
        self._language_progress: Optional[AnimatedProgressDialog] = None
        self._language_needed = False

        # P4K extraction worker and progress dialog
        self._p4k_worker: Optional[P4kExtractWorker] = None
        self._p4k_progress: Optional[QProgressDialog] = None

        # Enhancements generation worker
        self._enhancements_worker: Optional[EnhancementsGeneratorWorker] = None
        self._enhancements_progress_dialog: Optional[AnimatedProgressDialog] = None

        # Apply-to-game dirty tracking (same grey-until-changed pattern as
        # Generate Enhancements / Apply Owned Tags).
        # Starts True (clickable) as the pre-load default -- nothing is
        # loaded yet to compare against. After every load,
        # _refresh_apply_dirty_after_reload (#387) starts a background check
        # that turns the button green when the loaded state already matches
        # the game's global.ini, so a launch with nothing to do doesn't stay
        # red. Any doubt in that check still falls back to this same
        # conservative True -- wrongly greying out the app's one write-to-disk
        # action would be a much worse failure than an occasional redundant
        # enabled state. See _mark_apply_dirty.
        self._apply_dirty = True

        # Background already-applied check (AppliedStateWorker). One runs at a
        # time. _applied_check_token changes whenever something makes an
        # in-flight result untrustworthy (a new reload, an edit, Apply's write,
        # a successful apply, the game file changing outside Apply), so a
        # stale verdict is dropped instead of overwriting newer state. A reload
        # that lands mid-check sets _applied_check_rerun_pending instead of
        # starting a second thread.
        self._applied_state_worker: Optional[AppliedStateWorker] = None
        self._applied_check_token = 0
        self._applied_check_rerun_pending = False
        # One-shot: the next reload only refreshes a state that was just
        # applied cleanly (Simple mode applies, then reloads), so it must not
        # flash the button red while the background check re-confirms it.
        self._reload_follows_clean_apply = False

        # Tracks whether *this session* has produced a genuine unapplied
        # change, as opposed to _apply_dirty's conservative "we can't verify
        # at boot" default above. Used only to decide whether closeEvent
        # should warn about unapplied changes — _initial_load_done gates it
        # so the very first (startup) load doesn't itself count as a
        # user-made change; see _mark_apply_dirty and _on_loading_finished.
        self._initial_load_done = False
        self._session_has_unapplied_edit = False

        # DataForge extraction worker and progress dialog. The dialog is set
        # here, not only when an extraction starts: Run in Background or Stop
        # on a generation's dialog reads it (_dismiss_progress_dialog), and
        # Regenerate runs a generation with no extraction before it.
        self._forge_worker: Optional[DataForgeExtractWorker] = None
        self._forge_progress_dialog: Optional[AnimatedProgressDialog] = None
        # Threads deleting a finished extraction's working folder, or
        # sweeping the ones a crash left, in the background (#522).
        # Closing waits for them, and so does a new DataForge extraction.
        self._working_folder_deleters: list[WorkingFolderDeleteWorker] = []
        # The startup sweep of leftover working folders runs once a session.
        self._startup_sweep_done = False
        # Set by closeEvent once every prompt that could call the close off
        # has been answered (#471). From then on nothing new may start or
        # prompt: Qt still delivers signals it had already queued after
        # closeEvent returns (a loader or a stopped extraction finishing), and
        # those must not start an extraction or a generation on an app that
        # is exiting, which would bring back the orphaned unforge.exe this
        # flag exists to prevent.
        self._close_committed = False
        # A tab asked for before the window is first shown, which showEvent
        # then opens: the error box can open (and offer Show Log) while the
        # window is still being built. See _open_tab.
        self._tab_to_open: Optional[int] = None

        # #180: when True, the Simple-mode one-button flow is running and the
        # enhancements-generation-finished slot should continue into
        # apply_to_game. Cleared on completion or any failure.
        self._simple_run_active = False
        # The same for a run the Enhancements tab's Generate started (4.0.1),
        # which goes on while that tab's "Apply to game when done" is ticked.
        self._tab_run_active = False

        # Import Settings: True while closing for the post-import restart, so
        # closeEvent neither nags about unapplied edits nor autosaves the
        # in-memory user.ini over the files the import just wrote.
        self._suppress_user_ini_autosave = False
        # Set by an Import Settings that brought the String Editor's columns
        # back, so that the close does not save this window's over them.
        self._keep_saved_widths = False

        # #157: item names (normalized) that appear in any POTENTIAL BLUEPRINTS
        # list — the rows eligible for the Owned star. Recomputed on each load.
        self._bp_item_names: set[str] = set()
        # How each loaded item's name is written, tag included, with the name.
        self._item_names_written: dict[str, str] = {}
        # #372: every real item/vehicle name this install currently knows
        # about, not just ones eligible for the Owned star above — see
        # blueprint_meta.known_item_names' docstring. What foreign-editor
        # name recovery anchors against; _bp_item_names is too narrow for
        # that (an item merely rotated out of every mission's current reward
        # pool would misread as unmatched and could be resolved into an
        # unrelated shorter owned item).
        self._known_item_names: set[str] = set()
        # #570: items' short labels that are no item's own name and no
        # blueprint the tracker offers, which an older #372 repair could save
        # in the owned set. _repair_foreign_owned_names drops them on load.
        self._short_label_names: set[str] = set()
        # #569: each item's loc key (lower-cased) to its name in the loaded
        # strings, built with _known_item_names. An owned name saved in
        # another language is renamed through it.
        self._item_names_by_key: dict[str, str] = {}
        # #569: the other languages' item names, read from one cached
        # base.ini per language by each load (never on the GUI thread, see
        # workers.read_language_name_tables) and kept for the session, each
        # file read again only once it changes:
        # {path: ((size, mtime_ns), {name: loc keys})}.
        self._language_name_tables: dict = {}
        # #157 follow-up: per-blueprint-item metadata (mission names + ship
        # component type/class/size/grade) for the Blueprints shuttle filters.
        # Built once per load (pure function of the loaded strings), so
        # owned-toggles only re-partition rather than rescan ~87k entries.
        self._blueprint_meta: dict = {}
        # [BP Complete] title tag: each blueprint description's item names,
        # built with _blueprint_meta, and the generator's record of each
        # blueprint mission's descriptions (blueprint_meta.
        # MISSION_BLUEPRINT_DESCS_FILE), read again only once the file
        # changes (_mission_bp_descs_key: its path and stat).
        self._bp_names_by_desc: dict = {}
        # Every blueprint some loaded mission lists, so the ones an [Owned]
        # tag shows on in the game (4.0.1, _owned_and_listed).
        self._bp_listed_names: frozenset = frozenset()
        # Each loaded item's live name, its Tag Builder tag included, by its
        # bare name, for the SCO drawer's Show Tag Builder tags (4.0.0).
        self._item_tagged_names: dict = {}
        self._mission_bp_descs: dict = {}
        self._mission_bp_descs_key = None
        # Title key -> the [BP] / [BP?] tag (or "") its [BP Complete] took the
        # place of, so _recompute_owned can put it back. A reload brings fresh
        # values without the tag, so an entry left from before is never read.
        self._bp_tags_under_complete: dict = {}

        # The answer to the generate-enhancements question this session: None
        # until it is asked, then True (Generate) or False (Skip). Recorded
        # as False before the dialog opens (see _check_enhancements_freshness).
        self._enhancements_prompt_answer: bool | None = None
        # Flag to defer enhancements checking until after file loading completes (avoid I/O contention)
        self._check_enhancements_after_loading = False
        # What the caller of _check_p4k_freshness does when the extraction is
        # declined. It left its reload to the extraction, so the finished
        # slot runs this if the run stops or fails instead (#471).
        self._after_unfinished_p4k_extraction = None
        # The run that waits for the strings to load, after the global.ini
        # extraction it needed first when it found no base.ini to read: what
        # goes on then, or None (see _extract_base_ini_first).
        self._after_base_ini = None
        # True while that run goes on, so that it does not wait a second time.
        self._going_on_after_base_ini = False
        # The size of the Data.p4k the user said No to extracting global.ini
        # from. A run then uses the outdated base.ini there is, until the game
        # is patched again.
        self._base_ini_kept_for: int | None = None
        # Simple mode's Apply question is open, and what startup, which has
        # boxes of its own, goes on with after the answer, or None.
        self._apply_question_open = False
        self._after_apply_question = None
        # The same for enhancement generation: what a language switch that
        # left its reload to the regeneration does when the run fails. Set by
        # _run_enhancements_generation for the run it starts.
        self._after_unfinished_generation = None
        # While the global.ini error box is open, the finished slot parks
        # that follow-up here for the error slot to run once it closes.
        self._p4k_error_box_open = False
        self._p4k_follow_up_after_error = None

        # Status bar state (composed message) - tracks sync status per source
        self._source_status: dict[str, str] = {}  # source_name -> status_string

        # Progress dialogs
        self._startup_progress: Optional[AnimatedProgressDialog] = None
        self._loading_progress: Optional[QProgressDialog] = None

        # App self-update check
        self._update_check_worker: Optional[AppUpdateCheckWorker] = None
        self._latest_release_url: Optional[str] = None
        # #211: True while the rest of startup (source sync, extraction
        # prompts, OneDrive warning) waits on the update check to resolve.
        self._startup_gate_pending = False
        self._update_download_worker: Optional[AppUpdateDownloadWorker] = None
        self._update_download_progress: Optional[AnimatedProgressDialog] = None

        # Build UI
        self.setup_ui()
        # Experiment: Qt otherwise derives the window's minimum size from the
        # toolbar/filter row's natural (unshrinkable) width, which is what
        # was blocking manual narrowing below that point. Overriding it here
        # lets the user resize down to whatever they like during a session;
        # the QScrollArea wrapping in setup_ui() means shrinking below the
        # content's natural size scrolls it rather than squeezing/clipping it.
        self.setMinimumSize(0, 0)
        self.restore_window_state()

        # Minimize to tray (the Config tab's tick box) and the second start
        # that brings a copy in the tray back (src/gui/tray.py). Built after
        # setup_ui, which sets the window icon the tray icon shows.
        self._tray = TrayController(self)
        self._tray.set_enabled(AppSettings.get_minimize_to_tray())
        self.config_tab.minimize_to_tray_changed.connect(self._tray.set_enabled)

        # Ensure cache directory exists
        AppSettings.get_cache_dir()

        # Startup tasks (source sync + app-update check) are NOT kicked off
        # here on purpose. They get scheduled by _maybe_start_first_run_tutorial
        # so that, on a first-run launch where the guided tour is about to
        # appear, their modal prompts (P4K extraction, "new version available",
        # enhancements pipeline) don't pop over the coach-mark overlay and
        # break the tour. See _start_post_tutorial_tasks.

        # Ensure user.cfg has language setting
        from src.utils.user_cfg import ensure_user_cfg_language
        ensure_user_cfg_language()

        logger.info("MainWindow initialized")

    def setup_ui(self):
        """Build user interface."""
        central_widget = QWidget()
        # Experiment: route the content through a QScrollArea instead of
        # setting it as the central widget directly. setWidgetResizable(True)
        # still lets central_widget expand to fill the window when there's
        # room, but once the window shrinks below central_widget's natural
        # minimum size, scrollbars appear for the overflow instead of the
        # toolbar/table getting visually squeezed. Removing it is not an
        # option: without it the window hard-floors around 666px wide and
        # can't be dragged smaller, which is this branch's whole point.
        #
        # This is now a last-resort *chrome* scroller. No tab page contributes
        # a width floor any more (an explicit per-page minimumWidth, once set
        # from a tab-change handler, used to), so what's left is the window's
        # own furniture -- the main toolbar and the Log tab's toolbar row. It
        # therefore only engages below a ~682px window, and when it does it
        # engages identically on all 8 tabs, so scrollbar placement stays
        # consistent even in that regime. Each tab contains its own content
        # overflow internally, which is what keeps every tab's bars in the
        # same pixel row.
        scroll_area = QScrollArea()
        scroll_area.setWidget(central_widget)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.setCentralWidget(scroll_area)
        # Kept for _size_window_for_mode: the scroll area's own
        # minimumSizeHint() is a small generic value unrelated to its
        # child's real content, so the mode-driven default-size calculation
        # needs a direct reference to the wrapped widget instead.
        self._content_widget = central_widget
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # Title bar — branded font (Hyperspace Race Expanded Bold)
        self.title_label = QLabel(tr("branding.title"))
        title_font = QFont(BRAND_FONT_FAMILY)
        title_font.setPointSize(22)
        self.title_label.setFont(title_font)
        main_layout.addWidget(self.title_label)

        self.tagline_label = QLabel(tr("branding.tagline"))
        main_layout.addWidget(self.tagline_label)
        self._apply_branding_styles()

        # Fixed height on both. A QLabel defaults to a Preferred vertical
        # policy, so it will absorb spare height if the widget below it ever
        # stops doing so, and these two are the ones a user notices: on a
        # maximised window they grew from their 35px/15px hints to 343px
        # each, leaving the title stranded above a wide gap. Neither should
        # ever be taller than its own text.
        for label in (self.title_label, self.tagline_label):
            label.setSizePolicy(label.sizePolicy().horizontalPolicy(),
                                QSizePolicy.Policy.Fixed)

        toolbar_layout = self.create_toolbar()

        # Wrapped in a container so Simple mode (#180) can hide the whole
        # advanced toolbar as a unit (a layout can't be hidden).
        self.toolbar_container = QWidget()
        self.toolbar_container.setLayout(toolbar_layout)
        main_layout.addWidget(self.toolbar_container)

        # Each tab is built here, and added to the tab bar in one block below.
        self.tabs = QTabWidget()
        strings_tab = self.create_strings_tab()

        # Config tab
        self.config_tab = ConfigTab()
        self.config_tab.merge_requested.connect(self.perform_merge_and_reload)
        self.config_tab.p4k_extract_requested.connect(self._run_p4k_extraction)
        self.config_tab.import_ini_requested.connect(self._handle_import_ini)
        self.config_tab.reset_user_ini_requested.connect(self._handle_reset_user_ini)
        self.config_tab.restore_user_ini_requested.connect(self._handle_restore_user_ini)
        self.config_tab.channel_changed.connect(self._on_channel_changed)
        self.config_tab.language_changed.connect(self._on_language_changed)
        self.config_tab.language_source_changed.connect(self._apply_language_base_source)
        self.config_tab.check_updates_requested.connect(self._on_check_updates_clicked)
        self.config_tab.data_dir_changed.connect(self._on_data_dir_changed)
        self.config_tab.cache_dir_changed.connect(self._on_cache_dir_changed)
        self.config_tab.include_new_changed.connect(self._on_include_new_changed)
        self.config_tab.export_settings_requested.connect(self._handle_export_settings)
        self.config_tab.import_settings_requested.connect(self._handle_import_settings)
        self.config_tab.smart_sync_folder_changed.connect(self._on_smart_sync_folder_changed)

        # Enhancements tab
        self.enhancements_tab = EnhancementsTab()
        self.enhancements_tab.merge_requested.connect(self.perform_merge_and_reload)
        self.enhancements_tab.enhancements_pipeline_requested.connect(self._run_generate_from_tab)
        self.enhancements_tab.apply_requested.connect(self.apply_to_game)
        self.enhancements_tab.favorite_prefix_changed.connect(self._on_favorite_prefix_changed)
        self.enhancements_tab.category_ticks_changed.connect(self._on_category_ticks_changed)
        self.enhancements_tab.bp_complete_tag_changed.connect(self._recompute_owned)
        self.config_tab.preview_starting.connect(
            self.enhancements_tab.apply_pending_category_changes
        )

        # Blueprint Tracker tab (#222: split out of the Enhancements tab)
        self.blueprint_tracker_tab = BlueprintTrackerTab()
        # #569: Import Owned Blueprints renames names saved in another
        # language, as the load does with the Owned set.
        self.blueprint_tracker_tab.set_name_renamer(self._rename_imported_names)
        self.blueprint_tracker_tab.owned_items_changed.connect(self._recompute_owned)
        self.blueprint_tracker_tab.apply_owned_requested.connect(self._on_apply_owned_tags_clicked)
        self.blueprint_tracker_tab.scan_logs_requested.connect(self._run_blueprint_log_scan)
        self.blueprint_tracker_tab.generate_requested.connect(self._generate_blueprint_list)
        self._bp_log_scan_worker = None
        self._bp_log_scan_progress = None
        self._init_smart_sync()
        # Overlay tab (3.0.0): start/stop and options for the Smart Citizen
        # Overlay. Its start button drives the toolbar's Overlay button, so
        # both go through _toggle_sco_overlay.
        self.overlay_tab = OverlayTab()
        self.overlay_tab.overlay_toggled.connect(lambda on: self.sco_btn.setChecked(on))
        self.overlay_tab.options_changed.connect(self._apply_sco_options)
        self.overlay_tab.panel_opacity_changed.connect(self._apply_sco_panel_opacity)
        self.overlay_tab.drawer_size_changed.connect(self._apply_sco_drawer_size)
        self.overlay_tab.status_wanted.connect(self._show_sco_status)
        self.overlay_tab.start_mode_changed.connect(self._sync_game_watch)
        self.overlay_tab.scan_area_requested.connect(self._set_sco_scan_area)
        self.overlay_tab.scan_area_reset_requested.connect(self._reset_sco_scan_area)
        self.overlay_tab.sample_requested.connect(self._toggle_sco_sample)
        self.overlay_tab.own_window_requested.connect(self._set_sco_own_window)
        self.overlay_tab.watched_changed.connect(self._on_sco_watched_picked)
        # Enable game telemetry (#636): the user.cfg lines and the reader.
        self.overlay_tab.read_telemetry_toggled.connect(self._on_read_telemetry_toggled)
        self.overlay_tab.readings_changed.connect(self._set_sco_hidden_readings)
        self.overlay_tab.fill_wanted.connect(self._fill_picture_drawer)
        self.overlay_tab.telemetry_passphrase_changed.connect(self._restart_telemetry_reader)
        # Tablet view (#654): the drawer's tabs served to this network.
        self.overlay_tab.tablet_view_toggled.connect(lambda _on: self._sync_tablet_view())
        self._tablet_view = None
        # The drawer's detached tabs and their saved layouts (#631).
        self.overlay_tab.layout_use_requested.connect(self._use_sco_layout)
        self.overlay_tab.layout_save_requested.connect(self._save_sco_layout)
        self.overlay_tab.layout_arrange_requested.connect(self._arrange_sco_tabs)
        self.overlay_tab.layouts_put_back_requested.connect(self._put_sco_tabs_back)
        self.overlay_tab.layouts_edited.connect(self._on_sco_layouts_edited)
        self._build_safe_citizen()
        self._build_citizen_guard()
        # Smart Citizen Overlay (SCO): windows built on first start; the live
        # Game.log watcher runs only while the overlay is on.
        self._sco_overlay = None
        self._sco_decoder_stopped = False   # the reader gave up (decoder_failed)
        self._scan_area_picker = None       # open while the scan area is set
        # The window that gets the focus once it closes, when the drawer's
        # Settings tab opened it, or None for this one.
        self._scan_area_from: int | None = None
        # Auto start: With Star Citizen (4.0.1), and whether that is what started
        # the overlay now running.
        self._game_watch = None
        self._sco_started_by_game = False
        self._borderless_read = (None, None)
        # Set while the live watch waits for the first load of strings (#627).
        self._sco_log_waits_for_strings = False
        self._sco_log_worker = None
        # The game telemetry reader (#636, workers.GameTelemetryWorker): runs
        # while the overlay runs with the Overlay tab's Enable game telemetry
        # switch on, feeding the drawer's Ship, Player and Info tabs.
        self._telemetry_worker = None
        self._ending_readers: set = set()       # told to stop, and still running
        self._telemetry_status = "off"
        self._telemetry_snapshot = None
        self._telemetry_cfg_failed: list = []
        self._telemetry_commodity = (None, None, None)
        # The drawer's Earnings tab (5.0.0): what the player made this session.
        from src.gui.sco_earnings import EarningsKeeper
        self._earnings = EarningsKeeper(
            self, log_path=self._live_game_log,
            item_name=lambda key: self.default_values.get(key, ""))
        # The Item Finder's shop data load (UEX, 4.0.0), and the data and
        # error it last gave, kept for a drawer built after it finished.
        self._uex_shop_worker = None
        self._uex_shops = None
        self._uex_shops_error = ""
        self._uex_shops_tried_at = None   # time.monotonic() of the last load
        # The SCO Commodity tab (#630): its prices, as the shops above, and
        # the terminal distances it asks for, one worker at a time.
        self._uex_commodity_worker = None
        self._uex_commodities = None
        self._uex_commodities_error = ""
        self._uex_commodities_tried_at = None
        self._uex_distance_worker = None
        self._uex_distances_wanted: set = set()
        # The Battlestations account link (5.0.0): the link, loadout and
        # unlink workers (one of each at a time), Battlestations' answer for
        # each hull asked about this session, and the hull waiting its turn.
        self.overlay_tab.battlestations_link_requested.connect(self._link_battlestations)
        self.overlay_tab.battlestations_cancel_requested.connect(self._cancel_battlestations_link)
        self.overlay_tab.battlestations_unlink_requested.connect(self._unlink_battlestations)
        self._bs_link_worker = None
        self._bs_loadout_worker = None
        self._bs_unlink_worker = None
        self._bs_answers: dict = {}
        self._bs_failed: dict = {}      # hull -> when its last ask failed
        self._bs_pending = ""
        # The Info tab's Executive Hangar timer: the timing read from
        # exec.xyxyll.com (None: not loaded yet, the tab counts from the
        # built-in values), one worker at a time.
        self._hangar_worker = None
        self._hangar_timing = None
        self._hangar_tried_at = None      # time.monotonic() of the last load
        # (base.ini, crafting index) paths and mtimes last fed to the drawer.
        self._sco_catalog_key = None
        # #268/#308: multi-channel scan state. _bp_scan_queue holds channels
        # not yet started (the current one is popped off before its worker
        # starts); _bp_scan_channel is whichever channel the in-flight
        # worker is scanning; _bp_scan_new_names accumulates every channel's
        # newly-discovered names so only one combined summary/owned-set
        # write happens once the whole queue drains; _bp_scan_force_rescan
        # is the "Rescan all logs" checkbox state, read once per run.
        self._bp_scan_queue = []
        self._bp_scan_channel = None
        self._bp_scan_new_names = set()
        self._bp_scan_force_rescan = False
        # Whether this run read any channel's logs (4.0.1): one that failed on
        # all of them was no scan, so the tab keeps the last one's time.
        self._bp_scan_read = False
        # #386: True for a run kicked off by the startup auto-scan rather
        # than a manual button click -- read only in _finish_blueprint_scan_
        # queue to swap the completion popups for a status bar message, so a
        # launch with new blueprints doesn't interrupt with a modal dialog.
        self._bp_scan_silent = False
        # The scan's last progress text in the status bar, which the run's
        # end takes down again while it is still showing (#527,
        # _show_blueprint_scan_status, _finish_blueprint_scan_queue).
        self._bp_scan_status = ""
        # #416: starter blueprints a load added for a deferred seed, waiting
        # to be reported once the load and anything it set off is over (see
        # _flush_deferred_starter_report).
        self._deferred_starter_report: list = []
        # #483: startup questions a running job put off, asked again once the
        # load that ends it is over (see _flush_asks_after_the_job).
        self._asks_after_the_job: list = []

        self.log_tab = LogTab()

        # The tab bar, left to right. Advanced opens on the first tab (see
        # _apply_ui_mode), so the Overlay tab comes first. About, FAQ and Legal
        # are not tabs: the More menu opens each as a side panel (show_document).
        self._overlay_tab_index = self.tabs.addTab(self.overlay_tab, tr("tabs.overlay"))
        self._safe_citizen_tab_index = self.tabs.addTab(
            self.safe_citizen_tab, tr("tabs.safe_citizen"))
        self._citizen_guard_tab_index = self.tabs.addTab(
            self.citizen_guard_tab, tr("tabs.citizen_guard"))
        self._enhancements_tab_index = self.tabs.addTab(
            self.enhancements_tab, tr("tabs.enhancements")
        )
        self._blueprint_tracker_tab_index = self.tabs.addTab(
            self.blueprint_tracker_tab, tr("tabs.blueprint_tracker")
        )
        self._strings_tab_index = self.tabs.addTab(strings_tab, tr("tabs.string_editor"))
        self._config_tab_index = self.tabs.addTab(self.config_tab, tr("tabs.config"))
        self._log_tab_index = self.tabs.addTab(self.log_tab, tr("tabs.log"))

        # Error-dialog handler: surfaces ERROR/CRITICAL log records as a
        # modal QMessageBox so users see failures without having to open
        # the Log tab. State below is consumed by _show_error_dialog —
        # it implements a per-cooldown-window suppression so a burst of
        # errors (e.g. 50 parse failures during DataForge extraction)
        # doesn't open 50 dialogs.
        self._error_dialog_showing = False
        self._last_error_dialog_time = 0.0
        self._suppressed_error_count = 0
        # Run once the open error dialog closes: a failed language-switch
        # regeneration parks its reload here, rather than opening the
        # loading dialog on top of the error (_on_enhancements_generation_
        # finished).
        self._after_error_dialog = None
        self._error_dialog_emitter = _ErrorDialogEmitter()
        self._error_dialog_handler = ErrorDialogHandler(self._error_dialog_emitter)
        self._error_dialog_emitter.error_emitted.connect(self._show_error_dialog)
        logging.getLogger().addHandler(self._error_dialog_handler)

        # #180: Simple/Advanced view switch. The tabbed UI (Advanced) and the
        # one-button Simple page are siblings in the content layout, swapped
        # by visibility, so switching is a show/hide rather than a teardown
        # and both keep their stretch=1 placement.
        self.simple_page = SimpleModeWidget()
        self.simple_page.generate_and_apply_requested.connect(self._run_simple_apply)
        self.simple_page.switch_to_advanced_requested.connect(
            lambda: self._apply_ui_mode(AppSettings.UI_MODE_ADVANCED)
        )
        # Start/Stop Overlay on the Simple page drives the toolbar's Overlay
        # button, as the Overlay tab's does, so it goes through
        # _toggle_sco_overlay too.
        self.simple_page.overlay_toggled.connect(lambda on: self.sco_btn.setChecked(on))
        # Siblings swapped by visibility, deliberately not a QStackedWidget: a
        # stack reports its *tallest* page, so with Simple showing it would go
        # on reserving height for the Advanced tabs (323px against the 214 the
        # Simple page needs), leaving dead space between the buttons and the
        # footer. A hidden widget's layout item is empty, so the page that
        # isn't showing costs nothing and the one that is takes the stretch
        # and centres itself.
        main_layout.addWidget(self.tabs, 1)          # Advanced
        main_layout.addWidget(self.simple_page, 1)   # Simple

        # Footer
        footer_layout = self.create_footer()
        main_layout.addLayout(footer_layout)

        # Help side-panel. Created eagerly so restoreState can persist its state.
        self._ensure_help_dock()
        self.help_dock.hide()

        # About, FAQ and Legal — same eager-create rationale as the help dock.
        self._document_docks: dict[str, QDockWidget] = {}
        self.about_browser, self.faq_browser, self.legal_browser = (
            self._add_document_panel(name) for name in self._DOCUMENTS)
        self._render_about_html()
        self._render_faq_html()
        self._render_legal_html()

        # The String Editor's popped-out editor — same eager-create rationale
        # as the help dock: restoreState only remembers docks that exist with
        # a stable objectName at restore time. Hidden: it opens in its tab.
        self._ensure_editor_dock()
        self.editor_dock.hide()

        # App-version indicator sits immediately next to the SC-version
        # text in the status bar message area. Added BEFORE the channel
        # indicator so it lands leftmost in the permanent-widget zone
        # (QStatusBar lays these out left-to-right in addition order, with
        # the first-added sitting closest to the message text).
        self._ensure_app_version_indicator()

        # Channel indicator on the right side of the status bar. Installed
        # now so it's visible before any source loading kicks off — users
        # who launch into an empty cache still see which channel they're on.
        self._ensure_channel_indicator()

        # #180: apply the saved Simple/Advanced view last, once every widget
        # the toggle touches exists.
        self._apply_ui_mode(AppSettings.get_ui_mode())
        # The Features switches (5.0.0): what is off has no tab and no work.
        self.config_tab.feature_toggled.connect(self._on_feature_toggled)
        self.simple_page.feature_toggled.connect(self._on_feature_toggled)
        self._apply_features()

    def _apply_ui_mode(self, mode: str) -> None:
        """Switch between the Simple and Advanced views and persist the choice (#180).

        Simple shows the one-button page and hides the advanced toolbar +
        preview; Advanced restores the full tabbed UI, on its first tab (a
        jump to another picks it after this, see _open_tab). Safe to call
        before or after the window is shown.
        """
        if mode not in (AppSettings.UI_MODE_SIMPLE, AppSettings.UI_MODE_ADVANCED):
            mode = AppSettings.UI_MODE_SIMPLE

        simple = mode == AppSettings.UI_MODE_SIMPLE
        if not simple:
            self.tabs.setCurrentIndex(self._first_shown_tab())
        # Plain visibility, which is the whole mechanism: the hidden page's
        # layout item is empty, so it contributes nothing to the window's
        # size hint and the visible one takes the stretch and centres itself.
        self.simple_page.setVisible(simple)
        self.tabs.setVisible(not simple)
        self.toolbar_container.setVisible(not simple)
        if simple:
            self._hide_tab_docks()
        AppSettings.set_ui_mode(mode)
        # Resize to suit the new view on a live switch. At startup the window
        # isn't shown yet (isVisible() is False) — showEvent applies the
        # initial size once instead. isVisible() also lets the unit-test stub
        # exercise the swap without the sizing helper.
        if self.isVisible():
            self._size_window_for_mode(mode)

    def _first_shown_tab(self) -> int:
        """The leftmost tab the Features switches leave on the tab bar."""
        for index in range(self.tabs.count()):
            if self.tabs.isTabVisible(index):
                return index
        return self._config_tab_index

    def _feature_tabs(self) -> tuple:
        """Each Features switch with the tab it hides."""
        return ((AppSettings.FEATURE_OVERLAY, self._overlay_tab_index),
                (AppSettings.FEATURE_SAFE_CITIZEN, self._safe_citizen_tab_index),
                (AppSettings.FEATURE_CITIZEN_GUARD, self._citizen_guard_tab_index),
                (AppSettings.FEATURE_ENHANCEMENTS, self._enhancements_tab_index),
                (AppSettings.FEATURE_BLUEPRINT_TRACKER, self._blueprint_tracker_tab_index),
                (AppSettings.FEATURE_STRING_EDITOR, self._strings_tab_index))

    def _apply_features(self) -> None:
        """Show only what the Features switches leave on: their tabs, the
        Overlay's start buttons, and Apply while there is something of the
        player's to write. What is off stops; nothing it saved is touched."""
        from src.gui.features_box import apply_shown
        features = AppSettings.get_features_on()
        for name, index in self._feature_tabs():
            self.tabs.setTabVisible(index, features[name])
        if not self.tabs.isTabVisible(self.tabs.currentIndex()):
            self.tabs.setCurrentIndex(self._first_shown_tab())
        self.config_tab.features_box.show_features(features)
        self.simple_page.show_features(features)
        overlay = features[AppSettings.FEATURE_OVERLAY]
        self.sco_btn.setVisible(overlay)
        if not overlay and self.sco_btn.isChecked():
            self.sco_btn.setChecked(False)          # stops it
        if self._game_watch is not None:            # startup begins it
            self._sync_game_watch()
        self.apply_btn.setVisible(apply_shown(features))
        if not features[AppSettings.FEATURE_STRING_EDITOR]:
            self.editor_dock.hide()

    def _on_feature_toggled(self, name: str, on: bool) -> None:
        """A Features switch the player changed (already saved)."""
        logger.info(f"Feature {name} turned {'on' if on else 'off'}")
        self._apply_features()
        if name == AppSettings.FEATURE_SAFE_CITIZEN:
            self._on_safe_citizen_changed()
        elif name == AppSettings.FEATURE_CITIZEN_GUARD:
            self._on_citizen_guard_changed()
        elif name in (AppSettings.FEATURE_ENHANCEMENTS, AppSettings.FEATURE_STRING_EDITOR,
                      AppSettings.FEATURE_BLUEPRINT_TRACKER):
            # What Apply writes changed: the game file may be behind now, or
            # match again.
            self._maybe_refresh_apply_dirty()

    def _hide_tab_docks(self) -> None:
        """Close the side panels that go with the tabs. About, FAQ and Legal, as
        their own tabs did: the More menu that opens and closes them is hidden
        with the tabs. And the String Editor's editor, whose rows are in one."""
        for dock in (*self._document_docks.values(), self.editor_dock):
            dock.hide()

    def _open_tab(self, index: int) -> None:
        """Show a tab, whatever hides it: the taskbar, the tray (Minimize to
        Tray) or Simple mode, whose page stands in for the tabs."""
        if self._close_committed:
            return  # a window that is closing stays closed
        if not getattr(self, "_initial_size_applied", False):
            self._tab_to_open = index  # not on screen yet: showEvent opens it
            return
        if self.isMinimized() or not self.isVisible():
            self._tray.restore()
        if self.tabs.isHidden():
            self._apply_ui_mode(AppSettings.UI_MODE_ADVANCED)
        self.tabs.setCurrentIndex(index)

    def _size_window_for_mode(self, mode: str) -> None:
        """Size the window to suit the active view (#180 follow-up).

        Advanced always opens maximized (the full table wants the room);
        Simple shrinks to the smallest size that still fits its one-button
        page — the hidden Advanced page is set to Ignored in _apply_ui_mode so
        it no longer inflates the stacked-widget hint. Called once at first
        show and on every live mode switch, so the size tracks the mode rather
        than whatever the window was last left at.

        Advanced sizes the window *before* maximizing rather than just
        calling showMaximized(). Windows records whatever geometry the
        window last had while un-maximized as the rectangle restore-down
        returns to (WINDOWPLACEMENT.rcNormalPosition), and with the
        QScrollArea-wrapped central widget (see setup_ui) that startup
        geometry is a tiny ~576x405 — so maximizing straight from it left
        restore-down natively giving back a uselessly small window
        (verified via GetWindowPlacement: 592x444 before this, 1648x916
        after). Setting a real normal size first fixes it at the source,
        and Windows then tracks any size the user picks while windowed on
        its own.
        """
        if mode == AppSettings.UI_MODE_ADVANCED:
            if not self.isMaximized() and not self.isFullScreen():
                # Centred on the screen it is sized for, so the moment before
                # the maximize lands does not reach across onto the next
                # monitor, and the maximize lands on this one.
                rect = QRect(QPoint(0, 0), self._default_advanced_windowed_size())
                rect.moveCenter(self._target_screen().availableGeometry().center())
                self.setGeometry(rect)
            self.showMaximized()
        elif self.isMaximized() or self.isFullScreen():
            # showNormal() restores the prior (maximized) geometry on the next
            # event-loop tick, so a synchronous resize here would be clobbered.
            # Shrink after that restore lands; guarded so a quick switch back
            # to Advanced isn't shrunk out from under us.
            self.showNormal()
            QTimer.singleShot(0, lambda: self._shrink_to_fit_if_simple())
        else:
            # First show / already-normal window: no pending restore to race.
            self.resize(self._window_size_for_content(self._simple_content_size()))

    def _shrink_to_fit_if_simple(self) -> None:
        """Resize to the size that fits the Simple page, if still in Simple
        mode. Deferred from _size_window_for_mode after an un-maximize so the
        async geometry restore doesn't clobber the shrink."""
        if AppSettings.get_ui_mode() == AppSettings.UI_MODE_SIMPLE:
            self.resize(self._window_size_for_content(self._simple_content_size()))

    def _simple_content_size(self) -> QSize:
        """The content size Simple mode's window has to accommodate.

        The height can't come from minimumSizeHint. Simple's layout is
        height-for-width — a word-wrapped label needs a second line at this
        window's width — so its real requirement (measured: 461px) is well
        above the width-unconstrained minimum (352px). Sizing the window to
        that minimum gave a 376px viewport for 461px of content, which is why
        Simple opened with a vertical scrollbar over a page that visibly had
        room to spare.

        Width still comes from the minimum: Simple's page is happy narrow,
        and taking its preferred width would open a needlessly wide window.
        The height is then asked for *at that width*, which is the whole
        point of height-for-width and can't be read off a plain sizeHint.
        """
        content = self._content_widget
        width = content.minimumSizeHint().width()
        height = max(content.sizeHint().height(),
                     content.minimumSizeHint().height())
        layout = content.layout()
        if layout is not None and layout.hasHeightForWidth():
            height = max(height, layout.heightForWidth(width))
        return QSize(width, height)

    def _window_size_for_content(self, content_size: QSize) -> QSize:
        """Translate a target size for self._content_widget into a full
        window resize() argument.

        Needed because self._content_widget is wrapped in a QScrollArea (see
        setup_ui -- lets a manual shrink below content size scroll instead of
        squeezing widgets), so the window's own minimumSizeHint() no longer
        reflects the content directly. QScrollArea.sizeHint() doesn't work
        either as a substitute -- verified it's capped/unreliable once the
        wrapped content is larger than a small default (real app content
        came back ~576x405 regardless of the actual ~1100x700+ layout size).
        Chrome (status bar / margins outside the scroll area) is instead
        measured from actual current widget geometry, which stays accurate
        at any content size since it reflects real layout, not a hint.

        Padded by two scrollbar extents in each dimension. Landing exactly on
        content_size leaves zero slack, so if either dimension is a pixel
        short the scroll area reserves space for that scrollbar, which then
        steals from the *other* dimension's viewport too and can trigger a
        second, otherwise-unwanted scrollbar. One extent of padding wasn't
        enough on its own either: pinning the width right at its minimum
        can make a wrapped label need a little *more* height than the
        width-unconstrained minimumSizeHint() measurement predicted (a
        height-for-width feedback effect), reproduced eating exactly the
        first extent's worth of slack. A second extent's headroom is a
        deliberately generous margin against that, at the cost of a few
        pixels of window size nobody will notice.
        """
        # A side panel hidden just now (Legal, say, see _apply_ui_mode) has not
        # given its room back to the central widget yet, and would be taken
        # for chrome.
        self.layout().activate()
        central = self.centralWidget()
        chrome_w = self.width() - central.width()
        chrome_h = self.height() - central.height()
        pad = 2 * central.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
        return QSize(
            content_size.width() + chrome_w + pad,
            content_size.height() + chrome_h + pad,
        )

    def create_toolbar(self) -> QVBoxLayout:
        """Create toolbar with buttons."""
        layout = QVBoxLayout()

        # Button row
        button_layout = QHBoxLayout()

        # Green when up to date, red when a change needs applying — color
        # itself is set by _set_apply_btn_dirty below.
        self.apply_btn = QPushButton(tr("toolbar.apply_btn"))
        self.apply_btn.clicked.connect(self.apply_to_game)
        button_layout.addWidget(self.apply_btn)
        self._set_apply_btn_dirty(self._apply_dirty)

        # Karolinger's video guide (4.1.2), in the app's language.
        self.video_btn = QPushButton(tr("toolbar.video_btn"))
        self.video_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {get_button_text_color()}; font-weight: bold; padding: 6px;")
        self.video_btn.setToolTip(tr("toolbar.video_tooltip"))
        self.video_btn.clicked.connect(self.open_video_guide)

        self.help_btn = QPushButton(tr("toolbar.help_btn"))
        self.help_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {get_button_text_color()}; font-weight: bold; padding: 6px;")
        self.help_btn.setCheckable(True)
        self.help_btn.setToolTip(tr("toolbar.help_tooltip"))
        self.help_btn.clicked.connect(self.show_help)

        self.tutorial_btn = QPushButton(tr("toolbar.tutorial_btn"))
        self.tutorial_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {get_button_text_color()}; font-weight: bold; padding: 6px;")
        self.tutorial_btn.setToolTip(tr("toolbar.tutorial_tooltip"))
        self.tutorial_btn.clicked.connect(self._start_tutorial)

        # Smart Citizen Overlay (SCO): toggles the over-the-game windows and
        # the live Game.log blueprint watcher.
        self.sco_btn = QPushButton(tr("overlay.start_btn"))
        self.sco_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {get_button_text_color()}; font-weight: bold; padding: 6px;")
        self.sco_btn.setCheckable(True)
        self.sco_btn.setToolTip(tr("toolbar.sco_tooltip"))
        self.sco_btn.toggled.connect(self._toggle_sco_overlay)
        button_layout.addWidget(self.sco_btn)

        # More: overflow menu for the less-frequent actions (rollback, cleanup,
        # import/export, open folder). Keeps the row focused on the core
        # edit-and-commit workflow. Issue #128. The QActions are kept as
        # attributes so retranslate_ui() can relabel them on a language swap.
        more_menu = QMenu(self)
        self._action_restore_backup = more_menu.addAction(
            tr("toolbar.restore_backup_btn"), self.restore_backup
        )
        self._action_restore_backup.setToolTip(tr("toolbar.restore_backup_tooltip"))
        more_menu.addSeparator()
        self._action_clear_loc = more_menu.addAction(tr("toolbar.menu_clear_localization"), self.clear_localization)
        self._action_clear_cache = more_menu.addAction(tr("toolbar.menu_clear_cache"), self.clear_cache)
        more_menu.addSeparator()
        self._action_import_ini = more_menu.addAction(tr("toolbar.menu_import_ini"), self._handle_import_ini)
        self._action_export_ini = more_menu.addAction(tr("toolbar.menu_export_ini"), self.export_locpack)
        # #565: the rows the table shows, out to a CSV and back.
        self._action_import_csv = more_menu.addAction(
            tr("toolbar.menu_import_csv"), self._handle_import_csv
        )
        self._action_import_csv.setToolTip(tr("toolbar.import_csv_tooltip"))
        self._action_export_csv = more_menu.addAction(
            tr("toolbar.menu_export_csv"), self._export_csv
        )
        self._action_export_csv.setToolTip(tr("toolbar.export_csv_tooltip"))
        more_menu.addSeparator()
        self._action_open_loc_dir = more_menu.addAction(
            tr("toolbar.open_loc_dir_btn"), self.open_localization_dir
        )
        more_menu.addSeparator()
        self._action_test_plan = more_menu.addAction(
            tr("toolbar.menu_test_plan"), self.show_test_plan
        )
        self._action_test_plan.setToolTip(tr("toolbar.test_plan_tooltip"))
        more_menu.addSeparator()
        # Escape hatch for the persisted layout: window geometry and column
        # widths now survive across launches, so a user who drags a column to
        # a sliver (or leaves the window somewhere awkward) needs a way back
        # that doesn't involve editing settings by hand.
        self._action_reset_proportions = more_menu.addAction(
            tr("toolbar.menu_reset_window_proportions"),
            self._reset_window_proportions,
        )
        self._action_reset_proportions.setToolTip(
            tr("toolbar.reset_window_proportions_tooltip")
        )
        more_menu.addSeparator()
        # #180: jump to the simplified one-button view. Lives in the toolbar
        # (Advanced-only); the way back is the Simple page's own button.
        self._action_switch_to_simple = more_menu.addAction(
            tr("toolbar.menu_switch_to_simple"),
            lambda: self._apply_ui_mode(AppSettings.UI_MODE_SIMPLE),
        )
        self._action_switch_to_simple.setToolTip(tr("toolbar.switch_to_simple_tooltip"))
        more_menu.addSeparator()
        # This version's What's New, at any time (4.1.0). Greyed out in a
        # build with no notes bundled.
        self._action_whats_new = more_menu.addAction(
            tr("dialogs.whats_new_title"), self.show_whats_new
        )
        self._action_whats_new.setToolTip(tr("toolbar.whats_new_tooltip"))
        self._action_whats_new.setEnabled(
            bool(bundled_release_notes(get_base_version())))
        # Tabs before 4.0.1: read once in a while, so they left the tab bar.
        self._document_actions = {
            name: more_menu.addAction(
                tr(f"tabs.{name}"), lambda _checked=False, n=name: self.show_document(n))
            for name in self._DOCUMENTS
        }

        self.more_btn = QPushButton(tr("toolbar.more_btn"))
        self.more_btn.setStyleSheet(f"background-color: {get_button_color('clear')}; color: {get_button_text_color()}; font-weight: bold; padding: 6px;")
        self.more_btn.setToolTip(tr("toolbar.more_tooltip"))
        self.more_btn.setMenu(more_menu)
        button_layout.addWidget(self.more_btn)

        button_layout.addStretch()

        # Video, Tutorial and Help sit apart at the right end, away from
        # the buttons that do things (Apply, the overlay, More).
        button_layout.addWidget(self.video_btn)
        button_layout.addWidget(self.tutorial_btn)
        button_layout.addWidget(self.help_btn)

        layout.addLayout(button_layout)

        return layout

    def create_footer(self) -> QGridLayout:
        """Create the footer: Osiris DevWorks and Discord on the left, the
        PayPal button centred, Karolinger Guides and the subreddit on the right."""
        footer_layout = QGridLayout()
        footer_layout.setContentsMargins(8, 8, 8, 0)
        footer_layout.setHorizontalSpacing(10)
        left_cluster = QHBoxLayout()
        left_cluster.setContentsMargins(0, 0, 0, 0)
        left_cluster.setSpacing(self._FOOTER_ITEM_SPACING)

        # Osiris DevWorks logo (left side). Built as a stacked pair so the
        # Eye of Horus glyph can pulse-glow while a background worker is
        # running. Base pixmap is the full logo; `osiris-eye-glow.png` is a
        # same-size pre-rendered overlay with the eye + a baked-in gold halo
        # stacked on top. We animate the overlay's QGraphicsOpacityEffect
        # between 0 and 1 — opacity interpolation on a static sprite is
        # exact float math and never re-renders, so no sub-pixel jitter
        # (the earlier QGraphicsDropShadowEffect-on-the-fly approach had
        # the shadow kernel rebuilt every frame and read as visibly shaky).
        osiris_image_path = get_resource_path(os.path.join("assets", "osiris-devworks.png"))
        osiris_glow_path  = get_resource_path(os.path.join("assets", "osiris-eye-glow.png"))

        if os.path.exists(osiris_image_path) and os.path.exists(osiris_glow_path):
            self.osiris_button = QWidget()
            stack = QStackedLayout(self.osiris_button)
            stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
            stack.setContentsMargins(0, 0, 0, 0)

            base_label = QLabel()
            base_pixmap = QPixmap(osiris_image_path)
            if base_pixmap.height() > 40:
                base_pixmap = base_pixmap.scaledToHeight(40, Qt.TransformationMode.SmoothTransformation)
            base_label.setPixmap(base_pixmap)

            self._eye_label = QLabel()
            glow_pixmap = QPixmap(osiris_glow_path)
            if glow_pixmap.height() > 40:
                glow_pixmap = glow_pixmap.scaledToHeight(40, Qt.TransformationMode.SmoothTransformation)
            self._eye_label.setPixmap(glow_pixmap)

            self._eye_glow = QGraphicsOpacityEffect(self._eye_label)
            self._eye_glow.setOpacity(0.0)
            self._eye_label.setGraphicsEffect(self._eye_glow)

            self._eye_pulse = QPropertyAnimation(self._eye_glow, b"opacity", self)
            self._eye_pulse.setDuration(1800)
            self._eye_pulse.setKeyValueAt(0.0, 0.0)
            self._eye_pulse.setKeyValueAt(0.5, 1.0)
            self._eye_pulse.setKeyValueAt(1.0, 0.0)
            self._eye_pulse.setEasingCurve(QEasingCurve.Type.InOutSine)
            self._eye_pulse.setLoopCount(-1)

            # Separate one-shot animation used when work ends mid-pulse —
            # eases the current opacity down to 0 instead of snapping off.
            self._eye_fadeout = QPropertyAnimation(self._eye_glow, b"opacity", self)
            self._eye_fadeout.setEasingCurve(QEasingCurve.Type.InOutSine)
            self._eye_fadeout.setEndValue(0.0)

            stack.addWidget(base_label)
            stack.addWidget(self._eye_label)

            # Pin to the scaled logo's natural size — opacity animation
            # doesn't expand the paint rect the way drop-shadow did, so no
            # extra padding is needed.
            self.osiris_button.setFixedSize(base_pixmap.size())

            self.osiris_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.osiris_button.setToolTip(tr("toolbar.osiris_github_tooltip"))
            self.osiris_button.mousePressEvent = self.open_osiris_github
            left_cluster.addWidget(self.osiris_button)

            # Poll every 300ms and toggle the pulse to match worker state.
            # Cheaper than wiring into every worker start/finish slot and
            # robust to every extraction/generation/load entrypoint.
            self._eye_pulse_monitor = QTimer(self)
            self._eye_pulse_monitor.setInterval(300)
            self._eye_pulse_monitor.timeout.connect(self._update_eye_pulse)
            self._eye_pulse_monitor.start()
        else:
            # Fallback to styled text button
            self.osiris_button = QLabel("Osiris DevWorks")
            self.osiris_button.setStyleSheet("""
                QLabel {
                    background-color: #1a1f2e;
                    color: #c9a961;
                    padding: 8px 16px;
                    border-radius: 4px;
                    font-size: 12px;
                    font-weight: bold;
                }
                QLabel:hover {
                    background-color: #242938;
                }
            """)
            self._eye_pulse = None
            self._eye_glow = None
            self._eye_fadeout = None
            self.osiris_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.osiris_button.setToolTip(tr("toolbar.osiris_github_tooltip"))
            self.osiris_button.mousePressEvent = self.open_osiris_github
            left_cluster.addWidget(self.osiris_button)

        # Feedback button — sits immediately to the right of the Osiris logo.
        # Image link to the dedicated Smart Citizen channel in the Osiris
        # DevWorks Discord; falls back to a styled text label if the asset
        # is missing.
        left_cluster.addSpacing(10)
        self.feedback_label = QLabel()
        discord_pixmap = self._footer_pixmap("discord.png")
        if discord_pixmap is not None:
            self.feedback_label.setPixmap(discord_pixmap)
        else:
            self.feedback_label.setText(tr("toolbar.feedback_fallback_text"))
            self.feedback_label.setStyleSheet("font-size: 12px;")
        self.feedback_label.setToolTip(tr("toolbar.feedback_tooltip"))
        self.feedback_label.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.feedback_label.mousePressEvent = self.open_feedback_link
        left_cluster.addWidget(self.feedback_label)

        left_cluster.addStretch()

        # PayPal button, centred in the footer.
        self.paypal_button = QLabel()
        paypal_pixmap = self._footer_pixmap("paypal.png")
        if paypal_pixmap is not None:
            self.paypal_button.setPixmap(paypal_pixmap)
        else:
            # Fallback to styled text button
            self.paypal_button.setText(tr("toolbar.paypal_fallback_text"))
            self.paypal_button.setStyleSheet("""
                QLabel {
                    background-color: #0070ba;
                    color: white;
                    padding: 8px 16px;
                    border-radius: 4px;
                    font-size: 12px;
                    font-weight: bold;
                }
                QLabel:hover {
                    background-color: #005ea6;
                }
            """)

        self.paypal_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.paypal_button.mousePressEvent = self.open_paypal_donation

        # Karolinger Guides logo (#602) and r/LowSodiumStarCitizen (#637) sit
        # together at the right end. Each opens its own link.
        right_cluster = QHBoxLayout()
        right_cluster.setContentsMargins(0, 0, 0, 0)
        right_cluster.setSpacing(self._FOOTER_ITEM_SPACING)
        right_cluster.addStretch()
        self.karolinger_label = QLabel()
        karolinger_pixmap = self._footer_pixmap("karolinger-guides.png")
        if karolinger_pixmap is not None:
            self.karolinger_label.setPixmap(karolinger_pixmap)
        else:
            self.karolinger_label.setText(tr("toolbar.karolinger_fallback_text"))
            self.karolinger_label.setStyleSheet("font-size: 12px;")
        self.karolinger_label.setToolTip(tr("toolbar.karolinger_tooltip"))
        self.karolinger_label.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.karolinger_label.mousePressEvent = self.open_karolinger_guides
        right_cluster.addWidget(self.karolinger_label)

        # The subreddit block: the community badge in the footer gold, with the
        # subreddit's name over a one-line tagline. The whole block is one link.
        right_cluster.addSpacing(10)
        self.subreddit_link = SubredditLink(
            self._footer_pixmap("lowsodium-community.png"),
            tr("toolbar.subreddit_tagline"),
            tr("toolbar.subreddit_tooltip"),
        )
        right_cluster.addWidget(self.subreddit_link)

        # Three columns: the left and right clusters get equal stretch, so the
        # PayPal button in the middle column sits at the footer's centre.
        footer_layout.addLayout(left_cluster, 0, 0)
        footer_layout.addWidget(self.paypal_button, 0, 1)
        footer_layout.addLayout(right_cluster, 0, 2)
        footer_layout.setColumnStretch(0, 1)
        footer_layout.setColumnStretch(2, 1)

        return footer_layout

    # Footer images are scaled to the Osiris logo's height.
    _FOOTER_IMAGE_HEIGHT = 40
    # Gap between items in a footer cluster: what the footer had as one row.
    _FOOTER_ITEM_SPACING = 8

    @classmethod
    def _footer_pixmap(cls, filename: str) -> "QPixmap | None":
        """Load ``assets/<filename>`` for the footer, at most
        _FOOTER_IMAGE_HEIGHT tall, or None when the file is missing (the
        caller then shows its fallback text)."""
        path = get_resource_path(os.path.join("assets", filename))
        if not os.path.exists(path):
            return None
        pixmap = QPixmap(path)
        if pixmap.height() > cls._FOOTER_IMAGE_HEIGHT:
            pixmap = pixmap.scaledToHeight(
                cls._FOOTER_IMAGE_HEIGHT, Qt.TransformationMode.SmoothTransformation)
        return pixmap

    def open_karolinger_guides(self, event):
        """Open the Smart Citizen guides on Karolinger Guides (#602)."""
        QDesktopServices.openUrl(QUrl(KAROLINGER_GUIDES_URL))

    def open_video_guide(self):
        """Open Karolinger's video guide in the app's language (4.1.2)."""
        QDesktopServices.openUrl(QUrl(video_url(AppSettings.get_selected_language())))

    def open_osiris_github(self, event):
        """Open the Osiris DevWorks GitHub organization in browser."""
        QDesktopServices.openUrl(QUrl("https://github.com/Osiris-DevWorks"))

    def open_feedback_link(self, event):
        """Open the dedicated Smart Citizen feedback channel in browser."""
        feedback_url = "https://discord.com/channels/1438175448420057323/1472394204347895890"
        QDesktopServices.openUrl(QUrl(feedback_url))

    def open_paypal_donation(self, event):
        """Open PayPal donation link in browser."""
        open_donation_page()

    # ── App self-update ─────────────────────────────────────────────────────

    # The startup check runs on every launch (#211) — one unauthenticated API
    # call per launch, far under GitHub's 60-req/hr cap. The former 6-hour
    # throttle was removed when the check became the gate for the rest of
    # startup.
    #
    # Closing does not wait for the check or a download (#662). Neither has
    # the window as its Qt parent: the window deletes its children as it goes,
    # and Qt aborts the process (exit code 0xC0000409) when a QThread is
    # deleted while it runs. Held by an attribute alone, as every other worker
    # is, one still running ends with the process. Qt can still deliver its
    # answer once the window has closed, so the slots below drop it then
    # (_close_committed): it would open a box with no window, run the rest of
    # startup or start the installer.

    def _on_check_updates_clicked(self) -> None:
        """Handle the Config tab's 'Check for Updates' button."""
        self._run_app_update_check(force_dialog=True)

    def _run_app_update_check(self, force_dialog: bool) -> None:
        """Spawn a single ``AppUpdateCheckWorker`` — no-op if one is running."""
        if self._update_check_worker is not None:
            logger.debug("Update check already in flight; ignoring new request")
            return

        worker = AppUpdateCheckWorker()   # no parent, see above
        self._update_check_worker = worker
        self._force_update_dialog = force_dialog

        worker.update_available.connect(self._on_update_available)
        worker.up_to_date.connect(self._on_update_up_to_date)
        worker.check_error.connect(self._on_update_check_error)
        worker.finished.connect(self._on_update_check_finished)

        self.config_tab.set_check_updates_enabled(False)
        self.config_tab.set_update_status(tr("status_bar.update_checking"))
        worker.start()

    @pyqtSlot(str, str, str, str, int)
    def _on_update_available(self, latest: str, url: str, body: str,
                             asset_url: str, asset_size: int) -> None:
        if self._close_committed:
            return
        current = get_version()
        self._latest_release_url = url
        self._update_check_state = ("available", latest)
        self._app_version_indicator.setStyleSheet(
            "font-size: 11px; padding: 0 8px; color: #c9a961; font-weight: bold;"
        )
        self._app_version_indicator.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._app_version_indicator.setToolTip(tr("status_bar.open_release_page_tooltip", version=latest))
        self._refresh_update_indicator_texts()

        if self._apply_question_open:
            # Not on top of a question the user is reading, as startup's boxes.
            self._after_apply_question = lambda: self._offer_update_after_apply(
                latest, url, body, asset_url, asset_size)
            return

        # Auto-update needs an installer asset on the release and a registry
        # build — the portable variant has no installer to run, so it keeps
        # the link-only prompt (#211).
        can_auto_update = bool(asset_url) and not IS_PORTABLE

        dlg = UpdateDialog(
            self,
            latest=latest,
            current=current,
            notes_html=self.markdown_to_html(body.strip()),
            can_auto_update=can_auto_update,
        )
        dlg.exec()

        if dlg.choice == UpdateDialog.CHOICE_UPDATE and self._closing_would_wait():
            # The installer relaunches the app while this one may still be
            # finishing the job, or deleting a working folder (#483). Check
            # for Updates is locked while a job runs; this covers a check
            # that was already under way, and the delete, which locks nothing.
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
        elif dlg.choice == UpdateDialog.CHOICE_UPDATE:
            # Gate stays closed: the app exits to install. On download or
            # launch failure the handlers reopen it so startup continues.
            self._start_update_download(latest, url, asset_url, asset_size)
            return
        if dlg.choice == UpdateDialog.CHOICE_OPEN_PAGE:
            QDesktopServices.openUrl(QUrl(url))
        # Whether declined or sent to the release page, the app keeps
        # running — open the startup gate.
        self._continue_startup_after_update_gate()

    def _offer_update_after_apply(self, *update) -> None:
        """The update box that waited for the Apply question's answer. After a
        Yes it waits for the run too, since Update now is refused while a job
        runs, and startup goes on meanwhile."""
        if self._job_running():
            self._ask_after_the_job(lambda: self._on_update_available(*update))
            self._continue_startup_after_update_gate()
        else:
            self._on_update_available(*update)

    def _start_update_download(self, latest: str, url: str, asset_url: str,
                               asset_size: int) -> None:
        """Download the release installer with progress, then install (#211)."""
        label = tr("dialogs.update_download_label", latest=latest)
        self._update_download_progress = AnimatedProgressDialog(
            label, parent=self, title=tr("dialogs.update_download_title")
        )
        self._latest_release_url = url

        worker = AppUpdateDownloadWorker(asset_url, asset_size)
        self._update_download_worker = worker
        worker.progress_pct.connect(
            lambda done, total, msg: (
                self._update_download_progress.set_progress(
                    done, total, f"{label}\n{msg}"
                )
                if self._update_download_progress is not None
                else None
            )
        )
        worker.download_finished.connect(self._on_update_download_finished)
        worker.download_error.connect(self._on_update_download_error)
        worker.finished.connect(self._on_update_download_worker_done)
        worker.start()

    @pyqtSlot(str)
    def _on_update_download_finished(self, installer_path: str) -> None:
        if self._close_committed:
            return
        self._close_update_download_progress()
        self._launch_installer_and_quit(installer_path)

    @pyqtSlot(str)
    def _on_update_download_error(self, message: str) -> None:
        if self._close_committed:
            return
        self._close_update_download_progress()
        logger.error(f"Update download failed: {message}")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("dialogs.update_download_failed_title"))
        box.setText(tr("dialogs.update_download_failed_body", message=message))
        page_btn = box.addButton(
            tr("dialogs.update_open_release"), QMessageBox.ButtonRole.AcceptRole
        )
        box.addButton(tr("dialogs.update_later"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is page_btn and self._latest_release_url:
            QDesktopServices.openUrl(QUrl(self._latest_release_url))
        # The update didn't happen — let startup proceed normally.
        self._continue_startup_after_update_gate()

    @pyqtSlot()
    def _on_update_download_worker_done(self) -> None:
        self._reap_worker(self._update_download_worker)
        self._update_download_worker = None

    def _close_update_download_progress(self) -> None:
        if self._update_download_progress is not None:
            self._update_download_progress.close()
            self._update_download_progress = None

    def _launch_installer_and_quit(self, installer_path: str) -> None:
        """Spawn the silent installer and exit so file locks release (#211).

        ShellExecuteW honors the installer's admin manifest, so this call is
        what raises the UAC prompt — and it returns only after the user
        answers it. A declined prompt (or any launch failure) returns <= 32,
        in which case the app keeps running and startup proceeds normally.

        Installer switches: /SILENT /NORESTART run the upgrade with just a
        progress bar. /SUPPRESSMSGBOXES makes installer.iss take the default
        answer of each SuppressibleMsgBox, e.g. Yes (upgrade in place) for
        the "previous version found" box. It has no effect on a plain
        MsgBox, so installer.iss keeps those off the silent path; the
        missing-uninstaller error is the one it shows on purpose.
        /AUTOUPDATE=1 tells installer.iss to relaunch Smart Citizen when the
        install finishes (the normal postinstall Run entry is skipifsilent).
        """
        import ctypes

        args = "/SILENT /NORESTART /SUPPRESSMSGBOXES /AUTOUPDATE=1"
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "open", installer_path, args, None, 1
        )
        if ret <= 32:
            logger.error(
                f"Update installer launch failed or was declined "
                f"(ShellExecuteW returned {ret}) for {installer_path}"
            )
            QMessageBox.warning(
                self,
                tr("dialogs.update_launch_failed_title"),
                tr("dialogs.update_launch_failed_body", path=installer_path),
            )
            self._continue_startup_after_update_gate()
            return

        logger.info(f"Update installer launched ({installer_path}); exiting to install")
        self.close()

    @pyqtSlot(str)
    def _on_update_up_to_date(self, current: str) -> None:
        if self._close_committed:
            return
        self._latest_release_url = None
        self._update_check_state = ("up_to_date", current)
        self._app_version_indicator.setStyleSheet("font-size: 11px; padding: 0 8px;")
        self._app_version_indicator.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        self._app_version_indicator.setToolTip("")
        self._refresh_update_indicator_texts()
        if getattr(self, "_force_update_dialog", False):
            QMessageBox.information(
                self,
                tr("dialogs.up_to_date_title"),
                tr("dialogs.up_to_date_body", current=current),
            )
        self._continue_startup_after_update_gate()

    @pyqtSlot(str)
    def _on_update_check_error(self, message: str) -> None:
        if self._close_committed:
            return
        self._latest_release_url = None
        self._update_check_state = ("failed", None)
        self._app_version_indicator.setStyleSheet("font-size: 11px; padding: 0 8px;")
        self._app_version_indicator.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        self._app_version_indicator.setToolTip(message)
        self._refresh_update_indicator_texts()
        logger.warning(f"App update check error: {message}")
        if getattr(self, "_force_update_dialog", False):
            QMessageBox.warning(
                self,
                tr("dialogs.update_check_failed_title"),
                tr("dialogs.update_check_failed_body", message=message),
            )
        self._continue_startup_after_update_gate()

    def _reap_worker(self, worker) -> None:
        """Standard QThread cleanup (quit + wait + deleteLater) for a
        finished worker. See the threading model in root CLAUDE.md."""
        if worker is not None:
            worker.quit()
            worker.wait()
            worker.deleteLater()

    @pyqtSlot()
    def _on_update_check_finished(self) -> None:
        self._reap_worker(self._update_check_worker)
        self._update_check_worker = None
        self._force_update_dialog = False
        self.config_tab.set_check_updates_enabled(True)

    def _on_version_label_clicked(self, _event) -> None:
        """Footer version label click — opens the release page when available."""
        if self._latest_release_url:
            QDesktopServices.openUrl(QUrl(self._latest_release_url))

    def create_strings_tab(self) -> QWidget:
        """Create the String Editor tab: the filters across the top, then the
        strings with the editor beside them. The strings show as a list, a
        ship, an item or a mission on each row, or as the full table, a string
        on each (4.0.1)."""
        # The string in the editor, as an index into self.entries and as the
        # key that finds it again after a reload, and which of a row's strings
        # was last picked there.
        self._editing: Optional[int] = None
        self._editing_key = ""
        self._picked_part = PART_NAME
        self._typing = False            # the change being made comes from the editor's text box
        self._picking = False           # a row is being picked by us, not by the user
        self._row_menu: Optional[QMenu] = None      # the right-click menu while it is open
        self._ship_names: list = []     # the entries that are the name of a ship
        self._shown_strings = 0         # how many strings the filters let through
        # Runs out once the user stops making edits: they are saved then, and
        # counted on the filters.
        self._edits_timer = QTimer(self)
        self._edits_timer.setSingleShot(True)
        self._edits_timer.setInterval(self._EDITS_PAUSE_MS)
        self._edits_timer.timeout.connect(self._on_edits_pause)
        self._edits_backed_up = False   # user.ini as it was before them is among the snapshots
        self._edited_states: dict = {}  # the state each edited string was counted with
        self._counts_are_old = False

        widget = QWidget()
        layout = QVBoxLayout(widget)
        # Zero margins so the table's own scrollbars land flush against the
        # tab's edges, in the same pixel row as Config / Enhancements /
        # Blueprint Tracker, whose scroll areas sit in a zero-margin outer
        # layout. Qt's default 9px page margins are what used to inset this
        # tab's bars and make them look misplaced next to the others. The
        # inset is re-applied per-row below so only the table goes flush.
        layout.setContentsMargins(0, 0, 0, 0)
        # The other tabs' background, which the scroll area each sits in gives
        # them (theme.host_in_scroll_area).
        widget.setAutoFillBackground(True)

        self.string_filters = StringFilterBar()
        self.string_filters.changed.connect(self.apply_filters)
        self.string_filters.clear_requested.connect(self.clear_filters)
        self.string_filters.view_picked.connect(self._on_string_view_picked)
        self.string_filters.group_sort_requested.connect(self._on_grouped_sort)
        # The page itself is zero-margin (so the table can go flush to the tab
        # edges), so the filters get their inset here.
        filters = QVBoxLayout()
        filters.setContentsMargins(9, 9, 9, 0)
        filters.addWidget(self.string_filters)
        layout.addLayout(filters)

        # Model
        self._model = StringTableModel(self)
        # Single chokepoint for instant sync: every code path that mutates an
        # entry (inline edit, favorite toggle, the editor, reset-to-original,
        # …) ends up emitting entry_changed on the model. Subscribing here
        # means the list and the editor both track those edits live without
        # each mutator having to know which other surfaces to nudge.
        self._model.entry_changed.connect(self._on_entry_changed)

        # Table view
        self.table = QTableView()
        self.table.setModel(self._model)

        # Per-column filter header
        column_names = [
            tr("strings_tab.col_category"),
            tr("strings_tab.col_key"),
            tr("strings_tab.col_default_value"),
            tr("strings_tab.col_current_value"),
            tr("strings_tab.col_star"),
            tr("strings_tab.col_order"),
            tr("strings_tab.col_custom_value"),
            tr("strings_tab.col_status"),
        ]
        # Skip text-filter boxes on the non-text columns: category, ★,
        # order (a spin box), and status.
        self.filter_header = FilterHeaderView(
            column_names, self.table,
            skip_columns={COL_CATEGORY, COL_STAR, COL_ORDER, COL_STATUS},
        )
        self.table.setHorizontalHeader(self.filter_header)
        self.filter_header.filter_changed.connect(self.apply_filters)

        # Table settings
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        # After the sort itself, which setSortingEnabled connected.
        self.filter_header.sortIndicatorChanged.connect(
            lambda _column, _order: self._pick_editing_row())
        # Smooth horizontal scrolling. Qt's default ScrollPerItem moves a whole
        # column per step, which with wide value columns is a huge jump --
        # measured 300px per step, the scrollbar offering only 7 positions
        # across 1734px of content. Per-pixel makes the drag continuous and
        # also keeps the header's filter boxes tracking their columns
        # smoothly, since they follow the same offset. Vertical stays
        # per-item: a step there is one row, which is what a table should do.
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        # Per-pixel fixes dragging the bar, but the wheel and the arrow
        # buttons move by singleStep, which Qt derives from the column widths
        # (measured 241px) -- still a lurch per notch. A fixed small step
        # scrolls smoothly; Qt multiplies it by the system's wheel-scroll-lines
        # setting, so a notch lands around 70px. Verified this survives the
        # updateGeometries passes from window resizes, column resizes and
        # scrollTo, rather than being recomputed back.
        self.table.horizontalScrollBar().setSingleStep(HORIZONTAL_SCROLL_STEP)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(
            lambda position: self.show_context_menu(self.table, position))

        # Hide row numbers
        self.table.verticalHeader().setVisible(False)

        # Column-width state. _user_resized_columns is the handover flag: until
        # the user drags (or double-click-fits) a column, the default layout
        # is recomputed on every table resize so it tracks the window exactly
        # as the old Stretch/ResizeToContents modes did. The suppress flag
        # stops our own sizing being mistaken for a user drag, since
        # QHeaderView emits sectionResized either way.
        header = self.filter_header
        self._user_resized_columns = False
        self._suppress_column_capture = False
        header.sectionResized.connect(self._on_column_resized)
        self._apply_default_column_layout()
        # Recompute that default layout whenever the table changes width.
        # Without this the columns would keep whatever widths they had when
        # the layout was last computed -- which at startup is while the window
        # is still Simple-mode sized (measured: a 639px viewport giving 78px
        # columns), leaving them stuck tiny after switching to Advanced.
        self.table.viewport().installEventFilter(self)

        # Set custom delegates: Custom Value text editor + Sort Order spin box.
        # Parent each to the table so Qt's object tree owns them: the view does
        # not take ownership, and PyQt's per-method keep-reference holds only the
        # last delegate, so a second unparented setItemDelegateForColumn would
        # let the first (Custom Value) delegate be garbage-collected.
        self._custom_value_delegate = SelectAllDelegate(self.table)
        self.table.setItemDelegateForColumn(COL_CUSTOM, self._custom_value_delegate)
        self.table.setItemDelegateForColumn(COL_ORDER, OrderSpinBoxDelegate(self.table))
        # Star column click handling
        self.table.clicked.connect(self._on_cell_clicked)
        # Double-click: copy Current Value → Custom Value and open for edit
        self.table.doubleClicked.connect(self._on_cell_double_clicked)

        # No frame: the three scroll-area tabs are already NoFrame, and the
        # 1px border is the last thing that would offset this tab's bars
        # from theirs.
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        # Hook selection after the model is attached so selectionModel() exists.
        self.table.selectionModel().currentRowChanged.connect(self._on_table_row_changed)

        # The two views in the order of AppSettings.STRING_VIEWS. Each has the
        # same strings, filters and editor.
        self._string_views = QStackedWidget()
        self._string_views.addWidget(self._create_string_list())
        self._string_views.addWidget(self.table)
        rows = QWidget()
        rows_layout = QVBoxLayout(rows)
        rows_layout.setContentsMargins(0, 0, 0, 0)
        rows_layout.addLayout(self._create_string_line())
        rows_layout.addWidget(self._string_views, 1)

        self.string_editor = StringEditorPanel()
        self.string_editor.text_edited.connect(self._on_editor_text)
        self.string_editor.reset_requested.connect(self._reset_in_editor)
        self.string_editor.part_picked.connect(self._on_editor_part_picked)
        self.string_editor.favorite_toggled.connect(lambda: self.toggle_favorite(self._editing))
        self.string_editor.order_picked.connect(self._on_editor_order_picked)
        self.string_editor.copy_key_requested.connect(lambda: self.copy_key(self._editing))
        self.string_editor.pop_out_requested.connect(self.pop_out_editor)
        # Where it stands in the tab. While it is popped out this is hidden,
        # and the strings have the width.
        self._editor_place = QWidget()
        place = QVBoxLayout(self._editor_place)
        place.setContentsMargins(0, 0, 9, 9)
        place.addWidget(self.string_editor)

        self._string_split = QSplitter(Qt.Orientation.Horizontal)
        self._string_split.setChildrenCollapsible(False)
        self._string_split.setHandleWidth(10)
        self._string_split.addWidget(rows)
        self._string_split.addWidget(self._editor_place)
        for i, share in enumerate(self._STRING_SPLIT):
            self._string_split.setStretchFactor(i, share // 10)
        self._user_string_split: list = AppSettings.get_string_editor_split()
        self._string_split.setSizes(self._user_string_split or self._STRING_SPLIT)
        self._string_split.splitterMoved.connect(self._on_string_split_moved)
        layout.addWidget(self._string_split, 1)
        self._inset_strings(beside_editor=True)

        self._show_string_view(AppSettings.get_string_view())
        self._show_loaded_strings()
        return widget

    # How the strings and the editor share the tab until the user drags the
    # line between them, in pixels that Qt scales to the width there is. Less
    # than the two need at the least would count for nothing.
    _STRING_SPLIT = [650, 350]

    def _inset_strings(self, beside_editor: bool) -> None:
        """The margins of the list and of the line above it. On the right there
        are none beside the editor: the gap to that is the one to drag."""
        right = 0 if beside_editor else 9
        self._list_box.setContentsMargins(9, 0, right, 9)
        self._string_line.setContentsMargins(9, 2, right, 2)

    def _create_string_list(self) -> QWidget:
        """The list, with the page's inset around it. It has no horizontal bar
        that would have to stand on the tab's own edge, as the table's does."""
        self._list_model = StringListModel(self)
        self.string_list = StringListView(self._list_model)
        self.string_list.set_name_width(AppSettings.get_string_name_width())
        self.string_list.selectionModel().currentRowChanged.connect(self._on_list_row_changed)
        self.string_list.pressed.connect(self._on_list_cell_pressed)
        self.string_list.clicked.connect(self._on_list_cell_clicked)
        # Enter, or a double-click.
        self.string_list.activated.connect(self._on_list_cell_activated)
        self.string_list.customContextMenuRequested.connect(
            lambda position: self.show_context_menu(self.string_list, position))
        self.string_list.horizontalHeader().sortIndicatorChanged.connect(
            self._on_list_heading_picked)
        page = QWidget()
        self._list_box = QVBoxLayout(page)
        self._list_box.addWidget(self.string_list)
        return page

    def _create_string_line(self) -> QHBoxLayout:
        """The line above the strings: how many show, the list's order (the
        table's headings are its own) and Copy Filtered."""
        # ABOVE the table, not below it. Anything below the view stops that
        # view's horizontal scrollbar reaching the tab's bottom edge, which is
        # what put this tab's bar on a different line from every other tab's.
        # Word-wrapped so a long "Showing N of M" (or a long translation of
        # it) can't become a width floor on the page the way the old
        # fixed-width label could.
        self.table_status_label = QLabel()
        self.table_status_label.setWordWrap(True)
        self._sort_label = QLabel()
        self.string_sort = NoScrollComboBox()
        # As wide as its longest word in any language, not in the first it showed.
        self.string_sort.setSizeAdjustPolicy(
            NoScrollComboBox.SizeAdjustPolicy.AdjustToContents)
        for how in self._SORT_LABELS:
            self.string_sort.addItem("", userData=how)
        self.string_sort.activated.connect(self._on_string_sort_picked)
        self._sort_box = QWidget()
        sort = QHBoxLayout(self._sort_box)
        sort.setContentsMargins(0, 0, 0, 0)
        sort.addWidget(self._sort_label)
        sort.addWidget(self.string_sort)
        self.copy_filtered_btn = QPushButton()
        self.copy_filtered_btn.clicked.connect(self.copy_filtered_to_clipboard)
        # These go on two lines for the same reason.
        right = QWidget()
        wrap = WrapLayout(right)
        for part in (self._sort_box, self.copy_filtered_btn):
            wrap.addWidget(part)
        self._string_line = line = QHBoxLayout()
        line.addWidget(self.table_status_label, 1)
        line.addWidget(right)
        self._retranslate_string_line()
        return line

    _SORT_LABELS = {SORT_BEST: "strings_tab.sort_best", SORT_NAME: "strings_tab.sort_name",
                    SORT_KEY: "strings_tab.col_key"}

    def _retranslate_string_line(self) -> None:
        """The texts of the line above the strings."""
        self._sort_label.setText(tr("strings_tab.sort_label"))
        for i, key in enumerate(self._SORT_LABELS.values()):
            self.string_sort.setItemText(i, tr(key))
        self._name_picked_heading()
        self.copy_filtered_btn.setText(tr("filters.copy_filtered_btn"))
        self.copy_filtered_btn.setToolTip(tr("filters.copy_filtered_tooltip"))

    # The pre-Interactive sizing modes. Kept as data because
    # _apply_default_column_layout replays them to recompute the default
    # layout: it is Qt's own algorithm, so the result is identical to how
    # the table sized itself before columns became user-resizable.
    @staticmethod
    def _default_column_modes() -> dict:
        rtc = QHeaderView.ResizeMode.ResizeToContents
        stretch = QHeaderView.ResizeMode.Stretch
        return {
            COL_CATEGORY: rtc,
            COL_KEY: stretch,
            COL_DEFAULT: stretch,
            COL_CURRENT: stretch,
            COL_STAR: rtc,
            COL_ORDER: rtc,
            COL_CUSTOM: stretch,
            COL_STATUS: rtc,
            COL_OWNED: rtc,
        }

    def _on_column_resized(self, logical_index: int, old: int, new: int) -> None:
        """Note that the user has taken ownership of the column layout.

        QHeaderView emits sectionResized for programmatic changes too, so our
        own sizing passes set _suppress_column_capture first. Only an
        unsuppressed signal means a real drag or a divider double-click, and
        that is what stops the default layout being recomputed from then on.
        """
        if self._suppress_column_capture:
            return
        self._user_resized_columns = True

    def _apply_default_column_layout(self) -> None:
        """Size the columns the way the table always used to, then hand them
        back to the user as draggable Interactive sections.

        Every column ends up Interactive, because that is the only mode Qt
        lets the user drag and the only one it auto-fits on a divider
        double-click (verified: a 150px column snapped to 727px, exactly
        sizeHintForColumn). But Interactive alone has no opinion about width,
        so the old auto modes are replayed first and their result captured --
        Qt's own algorithm, so the default is identical to before, at whatever
        width the table currently is. Switching the modes back preserves those
        computed widths without needing an event-loop turn (verified).

        Runs on every table resize until the user takes over, so the default
        keeps tracking the window like Stretch did. A saved layout wins
        outright; a saved layout whose length no longer matches the column
        count (a column added or removed in a later build) is ignored rather
        than applied piecemeal.
        """
        header = getattr(self, "filter_header", None)
        if header is None or self._user_resized_columns:
            return
        count = header.count()
        if not count:
            return

        saved = AppSettings.get_string_column_widths()
        adopting_saved = len(saved) == count and all(w > 0 for w in saved)
        widths = saved if adopting_saved else self._default_column_widths()

        self._suppress_column_capture = True
        try:
            # Interactive permanently, never toggled back. An earlier version
            # flipped the sections into the auto modes on each resize and
            # captured the result a tick later; that left them non-draggable
            # between resizes, so a drag landing in that window was silently
            # discarded. Computing the widths outright keeps them draggable
            # at all times.
            for i in range(count):
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
            for i, w in enumerate(widths):
                header.resizeSection(i, w)
        finally:
            self._suppress_column_capture = False

        if adopting_saved:
            # Their layout from a previous session: stop recomputing, exactly
            # as if they had just dragged it.
            self._user_resized_columns = True

    def _reset_window_proportions(self) -> None:
        """Put every persisted size back to how a fresh install looks.

        Covers what this app remembers about layout: the window's own
        geometry, the dock/toolbar arrangement, and the String Editor's column
        widths and editor. Deliberately does not touch anything else -- game
        paths, language, owned blueprints and localization data are all left
        alone, and the confirmation text says so.
        """
        if QMessageBox.question(
            self,
            tr("dialogs.reset_proportions_title"),
            tr("dialogs.reset_proportions_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return

        AppSettings.reset_window_layout()

        # Docks/toolbars back to the as-built arrangement captured before the
        # saved state was ever applied (see restore_window_state).
        default_state = getattr(self, "_default_window_state", None)
        if default_state:
            self.restoreState(default_state)

        # Columns: clearing the handover flag is what lets the default layout
        # be recomputed again, and keeps it tracking the window afterwards.
        self._user_resized_columns = False
        self._apply_default_column_layout()
        # The editor back in its tab, at its own width.
        self._place_editor_panel()
        self._user_string_split = []
        self._string_split.setSizes(self._STRING_SPLIT)
        self.string_list.set_name_width(0)

        # Window: with the saved geometry gone, fall back to the mode-driven
        # default (Advanced maximizes, Simple shrinks to fit). Clearing the
        # restored flag keeps a later showEvent consistent with that.
        self._geometry_restored = False
        self._size_window_for_mode(AppSettings.get_ui_mode())

        logger.info("Window proportions reset to defaults")
        self.statusBar().showMessage(tr("status_bar.window_proportions_reset"), 5000)

    def _default_column_widths(self) -> list[int]:
        """The widths the old Stretch/ResizeToContents modes would produce.

        Verified against Qt's own output at four viewport widths (1886, 1200,
        900, 628 -- exact match at every one):

        * a ResizeToContents column takes its hint (_section_size_hints);
        * the Stretch columns split whatever is left in equal shares, with
          the leftover remainder handed one pixel at a time to the first of
          them. Stretch notably does NOT floor at sectionSizeHint -- at a
          628px viewport Qt shrinks those columns to 76px, well under their
          111px hint -- so this must not clamp them there either.

        Computed rather than measured because Qt defers the real section
        layout: reading sectionSize() straight after setting a mode returns
        the previous layout, which left the columns summing to 1598 in an
        1886px viewport and never catching up.
        """
        header = self.filter_header
        table = getattr(self, "table", None)
        if table is None:
            return []
        count = header.count()
        modes = self._default_column_modes()
        # A list, not a set: the leftover pixels go to the first stretch
        # columns in order, which is what matches Qt's own distribution.
        stretch = [i for i in range(count)
                   if modes.get(i) == QHeaderView.ResizeMode.Stretch]
        widths = self._section_size_hints(header, count)
        if not stretch:
            return widths

        floor = header.minimumSectionSize()
        fixed = sum(widths[i] for i in range(count) if i not in stretch)
        remaining = max(0, table.viewport().width() - fixed)
        base, extra = divmod(remaining, len(stretch))
        for rank, col in enumerate(stretch):
            widths[col] = max(floor, base + (1 if rank < extra else 0))
        return widths

    def _section_size_hints(self, header, count: int) -> list[int]:
        """How wide each column wants to be, cached between data loads.

        _default_column_widths runs from the viewport's resize event, and the
        categories are looked up among every string, so uncached this would
        repeat that on every frame of a window drag.

        The hints only move when the data, the font or the translations do,
        never when the window is dragged, so the cache is dropped at those
        points (see _invalidate_section_size_hints) rather than per resize.
        """
        cache = getattr(self, "_section_hint_cache", None)
        if cache is not None and len(cache) == count:
            return list(cache)
        hints = [header.sectionSizeHint(i) for i in range(count)]
        # That is the heading's width. These two columns hold words from a
        # short list, so they are made wide enough for the longest of them,
        # wherever in the table it is ("Unmodified" was always cut off). Each
        # category's label is looked up once: a lookup for every string took
        # about 70 ms with 90,000 strings.
        for column, words in (
                (COL_CATEGORY, {category_label(c) for c in {e.category for e in self.entries}}),
                (COL_STATUS, {status_label(status) for status in STATUSES})):
            hints[column] = max(hints[column], widest_text(self.table, words))
        self._section_hint_cache = hints
        return list(hints)

    def _invalidate_section_size_hints(self) -> None:
        """Drop the cached column hints after anything that changes them."""
        self._section_hint_cache = None

    def changeEvent(self, event) -> None:
        """Drop the cached column hints when the font or style changes.

        sectionSizeHint measures rendered text, so it moves with the
        application font and with any style that changes metrics. Without
        this the cache would only be dropped on a data load or a language
        change, leaving the fixed-width columns sized from stale hints until
        the next reload.
        """
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange,
                            QEvent.Type.ApplicationFontChange):
            self._invalidate_section_size_hints()

    def eventFilter(self, obj, event):
        """Re-fit the default column layout when the table changes width.

        The table's viewport is the only thing watched here. Once the user
        has resized a column, _apply_default_column_layout returns early and
        this becomes a no-op for the rest of the session.
        """
        if (event.type() == QEvent.Type.Resize
                and getattr(self, "table", None) is not None
                and obj is self.table.viewport()):
            self._apply_default_column_layout()
        return super().eventFilter(obj, event)

    # The documents the More menu opens as side panels, in its order. Each is
    # called by its ``tabs.<name>`` text, since all three were tabs until 4.0.1.
    _DOCUMENTS = ("about", "faq", "legal")

    def _add_document_panel(self, name: str) -> QTextBrowser:
        """Build the closed side panel of one of _DOCUMENTS and return the
        browser in it, which its _render_*_html fills."""
        dock = self._new_side_dock(tr(f"tabs.{name}"), f"{name}Dock")
        browser = QTextBrowser(dock)
        browser.setOpenExternalLinks(True)
        dock.setWidget(browser)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        dock.hide()
        self._document_docks[name] = dock
        return browser

    def show_document(self, name: str) -> None:
        """Toggle one of _DOCUMENTS (the toolbar's More menu). They take turns
        in one place, as their tabs did, so one that opens docked closes the
        one that is, and takes over its height beside any other panel. One
        pulled out into a window of its own is left out of that."""
        dock = self._document_docks[name]
        column, heights = [], []
        if not dock.isVisible() and not dock.isFloating():
            for other in self._document_docks.values():
                if other.isVisible() and not other.isFloating():
                    if self.dockWidgetArea(other) == self.dockWidgetArea(dock):
                        heights = [d.height() for d in self._docks_beside(other)]
                        column = [dock if d is other else d for d in self._docks_beside(other)]
                    other.hide()
        self._toggle_text_dock(dock)
        if column:
            self.resizeDocks(column, heights, Qt.Orientation.Vertical)

    def _render_about_html(self):
        """(Re)render the About panel's HTML using the current palette. Also
        force the browser's palette to match so its chrome (viewport bg,
        scrollbars) tracks the theme — widget-local palette can otherwise
        lag behind QApplication.setPalette."""
        from PyQt6.QtWidgets import QApplication
        self.about_browser.setPalette(QApplication.palette())
        try:
            about_path = AppSettings.get_localized_doc_path("ABOUT.md")
            with open(about_path, 'r', encoding='utf-8') as f:
                about_content = f.read()
            about_content = about_content.replace(
                "# Smart Citizen",
                f"# Smart Citizen v{get_version()}"
            )
            self.about_browser.setHtml(self.markdown_to_html(about_content))
        except Exception as e:
            logger.error(f"Error loading ABOUT.md: {e}", exc_info=True)
            self.about_browser.setHtml(
                f"<h1>{tr('tabs.about')}</h1><p>{tr('tabs.about_load_failed')}</p>"
                f"<p style='color: gray;'>{str(e)}</p>"
            )

    # Cooldown window (seconds) between consecutive error dialogs. Within
    # this window, additional errors are silently counted and surfaced as
    # "(+N errors suppressed — see Log tab)" in the body of the next
    # dialog to fire. 5 s is a balance between "user notices each error"
    # and "burst of 50 parse failures during extraction doesn't open 50
    # dialogs".
    _ERROR_DIALOG_COOLDOWN_SEC = 5.0

    @pyqtSlot(str, str)
    def _show_error_dialog(self, message: str, traceback_text: str) -> None:
        """Show a modal error dialog for an ``ERROR``-or-above log record.

        Slot for ``ErrorDialogHandler``'s ``error_emitted`` signal. Always
        invoked on the main thread (signals from worker threads queue
        across the thread boundary, which is the whole point of the
        emitter pattern).

        Spam protection: a dialog is shown at most once per
        ``_ERROR_DIALOG_COOLDOWN_SEC`` window. Errors arriving while a
        dialog is open, or during the cooldown window after one closes,
        increment a counter; the next eligible dialog prepends a
        "(+N suppressed)" line so the suppressed errors aren't silently
        lost — they're still in the Log tab regardless.
        """
        import time

        # Guard 1: a dialog is currently on-screen. Count and bail.
        if self._error_dialog_showing:
            self._suppressed_error_count += 1
            return

        # Guard 2: still inside the cooldown window after the previous
        # dialog closed. Count and bail.
        elapsed = time.monotonic() - self._last_error_dialog_time
        if elapsed < self._ERROR_DIALOG_COOLDOWN_SEC:
            self._suppressed_error_count += 1
            return

        self._error_dialog_showing = True
        try:
            if self._suppressed_error_count > 0:
                suffix = tr(
                    "dialogs.suppressed_errors_suffix",
                    count=self._suppressed_error_count,
                    plural="s" if self._suppressed_error_count != 1 else "",
                )
                body = message + suffix
                self._suppressed_error_count = 0
            else:
                body = message

            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Critical)
            box.setWindowTitle(tr("dialogs.crash_error_title"))
            box.setText(body)
            if traceback_text:
                box.setDetailedText(traceback_text)
            show_log_btn = box.addButton(tr("dialogs.show_log_btn"), QMessageBox.ButtonRole.ActionRole)
            box.addButton(tr("dialogs.dismiss_btn"), QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if box.clickedButton() is show_log_btn:
                self._open_tab(self._log_tab_index)
                self.log_tab.show_error(message)
        finally:
            self._error_dialog_showing = False
            self._last_error_dialog_time = time.monotonic()
            # Parked while this dialog was open (see _after_error_dialog in
            # __init__). Closing (#471): nothing new may start.
            follow_up = self._after_error_dialog
            self._after_error_dialog = None
            if follow_up is not None and not self._close_committed:
                follow_up()

    def _render_faq_html(self):
        """(Re)render the FAQ panel's HTML (#152). Mirrors _render_legal_html
        (sans badge); force the browser palette to track the theme for live
        theme swaps."""
        from PyQt6.QtWidgets import QApplication
        self.faq_browser.setPalette(QApplication.palette())
        try:
            faq_path = AppSettings.get_localized_doc_path("FAQ.md")
            with open(faq_path, 'r', encoding='utf-8') as f:
                faq_content = f.read()
            self.faq_browser.setHtml(self.markdown_to_html(faq_content))
        except Exception as e:
            logger.error(f"Error loading FAQ.md: {e}", exc_info=True)
            self.faq_browser.setHtml(
                f"<h1>{tr('tabs.faq')}</h1><p>{tr('tabs.faq_load_failed')}</p>"
                f"<p style='color: gray;'>{str(e)}</p>"
            )

    def _render_legal_html(self):
        """(Re)render the Legal panel's HTML. Mirrors _render_about_html — force
        the browser palette to track the current theme so the viewport
        background and scrollbar chrome update on live theme swap.

        Also splices the CIG-compliant "Made by the Community" badge in
        right before the closing ``</body>`` so it sits as a footer
        beneath the legal text. Splicing the ``<img>`` post-conversion
        (rather than embedding it in LEGAL.md) avoids the markdown
        renderer wrapping it in a ``<p>`` and lets the absolute file
        path resolve through ``get_resource_path`` so the frozen build
        finds it under ``_MEIPASS\\assets\\``.
        """
        from PyQt6.QtWidgets import QApplication
        self.legal_browser.setPalette(QApplication.palette())
        try:
            legal_path = AppSettings.get_localized_doc_path("LEGAL.md")
            with open(legal_path, 'r', encoding='utf-8') as f:
                legal_content = f.read()
            html = self.markdown_to_html(legal_content)

            # File-URL the bundled CIG badge so QTextBrowser can load it.
            # Forward slashes only — Qt's URL parser chokes on backslashes
            # even on Windows.
            badge_path = str(get_resource_path("assets/sc-community.png"))
            badge_url = "file:///" + badge_path.replace("\\", "/")
            badge_html = (
                f'<div style="text-align: center; margin: 30px 0 10px 0;">'
                f'<img src="{badge_url}" alt="Made by the Community" width="200" />'
                f'</div>'
            )
            # Inject the badge immediately before </body> so it sits as
            # a footer beneath the legal text. The renderer always emits
            # a literal "</body>" so a plain string replace is safe.
            html = html.replace("</body>", badge_html + "</body>", 1)

            self.legal_browser.setHtml(html)
        except Exception as e:
            logger.error(f"Error loading LEGAL.md: {e}", exc_info=True)
            self.legal_browser.setHtml(
                f"<h1>{tr('tabs.legal')}</h1><p>{tr('tabs.legal_load_failed')}</p>"
                f"<p style='color: gray;'>{str(e)}</p>"
            )

    @pyqtSlot()
    def _set_toolbar_enabled(self, enabled: bool):
        """Toggle toolbar button enabled states."""
        self.apply_btn.setEnabled(enabled)
        # restore/clear/import/export and open-loc-dir now live under More, so
        # disabling the one button gates all of them during operations.
        self.more_btn.setEnabled(enabled)

    @timed
    def load_default_values(self):
        """Load default values from cached base source in AppData."""
        from src.parser.ini_parser import parse_ini_file

        cache_file = AppSettings.get_cache_dir() / "base.ini"

        if cache_file.exists():
            try:
                # Parse cached base.ini and convert to dict for lookup
                parsed = parse_ini_file(cache_file)
                self.default_values = {key: value for key, value in parsed.items()}
                logger.info(f"Loaded {len(self.default_values)} default values from cache")
            except Exception as e:
                logger.warning(f"Failed to load default values from {cache_file}: {e}")
        else:
            logger.debug(f"Cache file not found: {cache_file}. Default values will be empty until sources are downloaded.")

    def _show_apply_state_on_tab(self) -> None:
        """The Enhancements tab's bar offers Apply Enhancements while this
        button is red, but says nothing of it while nothing is loaded or the
        check after a load is still finding out: the red is then only the safe
        default, which the bar would name as a change."""
        check = self._applied_state_worker
        finding_out = not self.entries or (
            check is not None and (self._applied_check_rerun_pending
                                   or check.token == self._applied_check_token))
        self.enhancements_tab.set_apply_due(None if finding_out else self._apply_dirty)

    def _set_apply_btn_dirty(self, dirty: bool) -> None:
        """Single chokepoint for the Apply button's enabled state, tooltip and
        color (and the Simple-mode page's own Apply button) so they can't
        drift apart. Red (needs_apply) means a change is waiting to be
        applied; green (apply) means the game already matches what's loaded.
        The :disabled selector is set explicitly so Qt's greyed-out look
        doesn't wash out the color, which is the real signal. Tooltips are
        resolved via tr() on each call so they follow the active language."""
        self._apply_dirty = dirty
        self.apply_btn.setEnabled(dirty)
        self.apply_btn.setToolTip(
            tr("toolbar.apply_enabled_tooltip") if dirty else tr("toolbar.apply_disabled_tooltip")
        )
        color = get_button_color("needs_apply" if dirty else "apply")
        text = get_button_text_color()
        self.apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {color}; color: {text}; "
            f"font-weight: bold; padding: 6px; }}"
            f"QPushButton:disabled {{ background-color: {color}; color: {text}; }}"
        )
        # Not there yet either at the first call (below): its bar says nothing
        # of it until it is told.
        if hasattr(self, "enhancements_tab"):
            self._show_apply_state_on_tab()
        # simple_page doesn't exist yet when create_toolbar() makes the first
        # call, and it starts dirty too, so skipping that call loses nothing.
        if hasattr(self, "simple_page"):
            self.simple_page.set_apply_dirty(dirty)
            self._show_tags_in_game()
        if getattr(self, "_sco_overlay", None) is not None:
            self._push_sco_info()

    # -- the [Owned] tags and the game's file (4.0.1) -------------------------
    #
    # The Blueprint Tracker's card says whether the [Owned] tags are in the
    # game. A change of the Owned set is in the table at once, but reaches the
    # game only with Apply Enhancements, and the Apply button is red for any
    # other change too. So what the game's file holds is kept whenever the
    # file is known to match what is loaded, and compared with what is owned.
    # Of any other file it says nothing: an older version applied it, or
    # another tool wrote it, and the tags may or may not be there.

    def _owned_and_listed(self) -> frozenset:
        """The owned blueprints a loaded mission lists, the ones whose tag
        shows in the game. A starter no mission gives has no tag anywhere."""
        return self._bp_listed_names & AppSettings.get_owned_items()

    @staticmethod
    def _game_file_now() -> list:
        """``[path, size, mtime_ns]`` of the active channel's game file, or
        ``[]`` when it is not there."""
        try:
            path = AppSettings.get_global_ini_path()
            st = os.stat(path)
        except (OSError, TypeError, ValueError):
            return []
        return [str(path), st.st_size, st.st_mtime_ns]

    def _keep_tags_in_game(self) -> None:
        """The game's file holds exactly what is loaded: keep its tags."""
        file_now = self._game_file_now()
        if file_now:
            AppSettings.set_tags_in_game(
                AppSettings.get_active_channel(),
                file_now + [tags_fingerprint(self._owned_and_listed())])

    def _tags_in_game(self) -> "bool | None":
        """Whether the game's file holds the [Owned] tags of the Owned set as it
        is now. None with nothing to say: no strings loaded, no tag to show, or
        a file nobody has matched with what is loaded."""
        if not self.entries:
            return None
        tagged, file_now = self._owned_and_listed(), self._game_file_now()
        if not file_now:
            return False if tagged else None
        *kept_file, kept_tags = AppSettings.get_tags_in_game(
            AppSettings.get_active_channel()) or [None]
        if kept_file != file_now:
            return None
        same = kept_tags == tags_fingerprint(tagged)
        return None if same and not tagged else same

    def _show_tags_in_game(self) -> None:
        self.blueprint_tracker_tab.set_tags_in_game(self._tags_in_game())

    def _mark_apply_dirty(self, *_args):
        """Something that Apply to Game would pick up changed — light the
        button back up. Wired to: any table edit (via the model's
        entry_changed chokepoint), every entries reload (covers Generate
        Enhancements / language+channel
        switches / import / restore, which all funnel through a reload), and
        the Owned-tag re-weave (which doesn't reload but does change what
        Apply would write)."""
        self._invalidate_applied_check()
        self._set_apply_btn_dirty(True)
        if self._initial_load_done:
            self._session_has_unapplied_edit = True

    def _mark_game_file_changed(self) -> None:
        """The game's global.ini changed outside Apply (Clear Localization
        deleted it, or Restore Backup replaced it): drop any verdict about the
        old file and show the button red.

        It also clears the close reminder. The user chose to leave the game
        without what is loaded, so closing must not offer Apply Now (the
        default button) over the revert; the red button still says an apply
        is due. Clearing rather than keeping the flag is deliberate: a reload
        sets it provisionally until the check answers, and a revert drops that
        answer, so a kept flag could be a placeholder nobody would clear.
        Restore Backup reloads after this, so it clears the flag again."""
        self._invalidate_applied_check()
        self._set_apply_btn_dirty(True)
        self._session_has_unapplied_edit = False

    def _mark_applied(self) -> None:
        """Apply to Game just wrote the loaded state: the button goes clean,
        and anything an in-flight already-applied check is working from is
        now stale. A category tick still pending stays to be written: a
        running job (#483) kept Apply from saving it (#532). A tick on alone
        leaves the button to Generate (_ticks_light_apply), while closing
        still offers Apply Now."""
        self._invalidate_applied_check()
        self._keep_tags_in_game()
        pending = self.enhancements_tab.has_pending_category_changes()
        self._set_apply_btn_dirty(self._ticks_light_apply())
        self._session_has_unapplied_edit = pending

    def _apply_merge_inputs(self) -> _ApplyMergeInputs:
        """Capture, on the main thread, what _merge_for_apply reads from the
        window and settings. One pass over the entries; the result is plain
        data, so it can also be handed to a worker thread."""
        features = AppSettings.get_features_on()
        # With the Blueprint Tracker off its [Owned] and [BP Complete] tags
        # stay out of the file; the Owned set is kept.
        owned = (AppSettings.get_owned_items()
                 if features[AppSettings.FEATURE_BLUEPRINT_TRACKER] else set())
        enclosings: tuple = ()
        if owned:
            from src.utils.owned_items import enclosings_from_tag_configs
            enclosings = enclosings_from_tag_configs(AppSettings.get_all_tag_configs())
        # Read again only if the file changed: Simple mode applies straight
        # after the generation that wrote it, before the reload that would.
        self._read_mission_bp_descs()
        return _ApplyMergeInputs(
            user_overrides=_overrides_of(self.entries),
            include_new=AppSettings.get_include_new_lines(),
            owned=owned,
            enclosings=enclosings,
            bp_header=self._bp_header(),
            sc_language_id=AppSettings.get_sc_language_id(),
            bp_complete_record=self._bp_complete_record(owned),
            game_text=features[AppSettings.FEATURE_ENHANCEMENTS],
            string_edits=features[AppSettings.FEATURE_STRING_EDITOR],
        )

    def _build_apply_merged_dict(self, sources_dict: dict, hierarchy: list) -> dict:
        """The merged dict apply_to_game() writes, built from the live window state."""
        return _merge_for_apply(sources_dict, hierarchy, self._apply_merge_inputs())

    def _refresh_apply_dirty_after_reload(self) -> None:
        """Start re-verifying, in the background, whether Apply is needed
        (#387, #397). Runs after every reload, not just the first: Simple mode
        applies and then reloads, and a reload on its own must not leave the
        button red over state that was just applied. A failed restore, a
        cancelled close prompt, an Apply Now that stopped before it touched
        the button, a log scan that added blueprints (#416) and a change of
        Include discovered items call it too, since each can leave the button
        without a current verdict. The verdict lands in
        _on_applied_state_ready.

        One check runs at a time. A reload that arrives mid-check interrupts
        it and queues a rerun, which snapshots the newer state when it starts.
        """
        self._invalidate_applied_check()
        if self._applied_state_worker is not None:
            self._applied_state_worker.requestInterruption()
            self._applied_check_rerun_pending = True
            return
        self._launch_applied_state_check()

    def _maybe_refresh_apply_dirty(self) -> None:
        """Hand Apply's verdict to the background check after a change that
        needs no reload but can leave Apply red over a game file that already
        matches: a log scan that added blueprints, a Smart Sync, category ticks
        put back and Apply Owned Tags. Not while closing (the check is a thread
        closeEvent would no longer wait for), and not while nothing is loaded
        or a load is running: that load runs its own check after its own
        re-weave."""
        if (not self._close_committed and self.entries
                and self._loader_worker is None):
            self._refresh_apply_dirty_after_reload()

    def _invalidate_applied_check(self) -> None:
        """Make any in-flight already-applied result untrustworthy. An edit,
        Apply's write, a successful apply, the game file changing outside
        Apply, or a newer reload changed the answer after the check's snapshot
        was taken. The caller then sets the button itself, or leaves it to the
        outcome that follows (Apply's write) or to a fresh check, so a late
        verdict must not overwrite it."""
        self._applied_check_token += 1

    def _launch_applied_state_check(self) -> None:
        self._applied_check_rerun_pending = False
        try:
            snapshot = _AppliedStateSnapshot(
                merge_inputs=self._apply_merge_inputs(),
                target_path=AppSettings.get_global_ini_path(),
                channel_path=AppSettings.get_game_install_path(),
                selected_language=AppSettings.get_selected_language(),
            )
        except Exception as e:
            # Same conservative fallback as any other doubt: stay red.
            logger.debug(f"Could not start the already-applied check: {e}")
            self._set_apply_btn_dirty(True)
            return
        worker = AppliedStateWorker(_compute_already_applied, snapshot, self._applied_check_token)
        worker.finished.connect(lambda ok, w=worker: self._on_applied_state_ready(w, ok))
        self._applied_state_worker = worker
        worker.start()
        self._show_apply_state_on_tab()

    def _on_applied_state_ready(self, worker, already_applied: bool) -> None:
        worker.quit()
        worker.wait()
        worker.deleteLater()  # deferred, so reading worker.token below is still safe
        if self._applied_state_worker is not worker:
            return  # already handled (e.g. settled on close); a late delivery is a no-op
        self._applied_state_worker = None
        if self._applied_check_rerun_pending:
            self._launch_applied_state_check()
            return
        if worker.token != self._applied_check_token:
            return
        self._apply_applied_state_verdict(already_applied)

    def _apply_applied_state_verdict(self, already_applied: bool) -> None:
        if already_applied:
            self._keep_tags_in_game()
        # The check merges the saved category set, so it cannot see a tick
        # still pending on the Enhancements tab. Apply saves and writes an
        # untick (#532), also beside a tick on, while a tick on alone is
        # Generate's (_ticks_light_apply). Either way closing still offers
        # Apply Now.
        if already_applied and self._ticks_light_apply():
            already_applied = False
        self._set_apply_btn_dirty(not already_applied)
        if already_applied and not self.enhancements_tab.has_pending_category_changes():
            self._session_has_unapplied_edit = False

    def _ticks_light_apply(self) -> bool:
        """Whether a category tick pending on the Enhancements tab is Apply
        Enhancements' to settle: an untick, whose files Apply sets aside, also
        beside a category ticked on. A tick on alone is Generate's, as the
        tab's card says, since the files Apply would put back may be missing
        or from an older run. Apply lit beside it put them in the game and
        left the card asking for Generate (found in testing), and Apply left
        green beside an untick called a game file current that still held the
        unticked category's text (found in review)."""
        return self.enhancements_tab.has_pending_unticks()

    def _on_category_ticks_changed(self, pending: bool) -> None:
        """A category tick changed on the Enhancements tab (#532). Apply
        Enhancements saves pending ticks first, so a pending untick is a
        change it would write: the button goes red, and closing offers Apply
        Now unless a revert of the game file has cleared that reminder since.
        A category ticked on, with no untick beside it, is Generate's next
        step on the tab's card (_ticks_light_apply), so it leaves the button
        to the background check, while closing still offers Apply Now. Closing
        without Generate or Apply Enhancements drops a pending tick, so the
        next start shows the saved set. Ticks put back to the saved set leave
        nothing new, so the check settles the button again. As after a
        blueprint scan, not while closing (the check is a thread closeEvent
        would no longer wait for), and not while nothing is loaded or a load
        is running, which checks after its own reload."""
        if pending and self._ticks_light_apply():
            self._mark_apply_dirty()
            return
        if pending and self._initial_load_done:
            self._session_has_unapplied_edit = True
        self._maybe_refresh_apply_dirty()

    def _on_include_new_changed(self) -> None:
        """Include discovered items was ticked or unticked on the Config tab.
        Apply would write another file, so the button goes red at once (a
        green one is disabled), and the background check turns it green again
        where nothing differs: no discovered item in what is loaded, or the
        box put back to what was applied. With nothing loaded there is
        nothing to apply yet, and the load that comes runs its own check."""
        if self.entries:
            self._mark_apply_dirty()
            self._refresh_apply_dirty_after_reload()

    def _settle_applied_state_check(self, timeout_ms: int = 10000) -> None:
        """Let an in-flight already-applied check finish, and apply its verdict,
        before the window closes. The thread has to be gone before the process
        exits, and the verdict decides whether the unapplied-changes warning
        shows: a reload sets that flag provisionally, so closing right after a
        clean apply would otherwise warn about changes that don't exist."""
        worker = self._applied_state_worker
        if worker is None:
            return
        worker.quit()
        if not worker.wait(timeout_ms):
            worker.requestInterruption()
            if not worker.wait(timeout_ms):
                return  # still running; keep the reference so Qt doesn't destroy a live thread
            self._applied_state_worker = None
            return  # interrupted, so its verdict is unknown and must not be applied
        self._applied_state_worker = None
        if worker.token == self._applied_check_token:
            self._apply_applied_state_verdict(worker.result)

    @pyqtSlot()
    @timed
    def apply_to_game(self) -> bool:
        """Apply merged sources + user edits to game installation and backup existing file.

        Returns True only when the game file was written and validated, so a
        caller can tell a real apply from a cancelled or failed one."""
        if not self.entries:
            QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_file_loaded"))
            return False

        if not AppSettings.get_game_install_path():
            QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_game_path"))
            return False

        if isinstance(self._user_ini_unread, UnreadUserIni):
            # Saving the table would write over the edits the load could not
            # read, and the game would get none of them (#700).
            logger.warning(f"Not applying: the load could not read {self._user_ini_unread.path}")
            self._tell_user_ini_unread()
            return False

        # Save user.ini FIRST, before touching the game file. Pre-1.4.1 the
        # save ran AFTER the game write succeeded; an OS-level write failure
        # (Controlled Folder Access on the game-folder portable install, a
        # locked file, a quarantined path) left the game with the new
        # favourites but user.ini empty — the user's edits were lost on the
        # next launch even though the in-game state looked correct. Bailing
        # here on save failure keeps the game file untouched so a retry can
        # land both halves consistently.
        try:
            from src.utils.user_ini_manager import save_user_ini
            user_ini_path = AppSettings.get_user_ini_path()
            user_count = save_user_ini(self.entries, user_ini_path)
        except Exception as e:
            logger.exception(f"Failed to save user.ini before applying to game: {e}")
            QMessageBox.critical(
                self, tr("apply.cannot_save_edits_title"),
                tr("apply.cannot_save_edits_body",
                   path=user_ini_path, error_type=type(e).__name__, error=e),
            )
            return False
        # What save_user_ini wrote, so the next reload counts none of it as
        # unsaved (#531).
        self._remember_saved_overrides(self.entries)
        self._edits_backed_up = False
        # Smart Sync shares the saved edits with the other PCs.
        self._schedule_smart_sync()

        # Category ticks not yet saved count (#532): saved and the table
        # reloaded, so the merge below and
        # the table both use them. The reload is synchronous and reads the
        # user.ini just saved from the table.
        self.enhancements_tab.apply_pending_category_changes()

        target_path = AppSettings.get_global_ini_path()

        try:
            import shutil
            from datetime import datetime

            target_path.parent.mkdir(parents=True, exist_ok=True)

            backup_path = None  # Tracks the backup created this apply (used for restore on validation failure)

            # Backup existing file if it exists
            if target_path.exists():
                backup_dir = AppSettings.get_backups_dir()

                # Find all existing backups
                backup_files = sorted(
                    backup_dir.glob("global.ini.bak_*"),
                    key=lambda f: f.stat().st_mtime
                )

                # Delete oldest backup if we already have 5
                if len(backup_files) >= 5:
                    oldest_backup = backup_files[0]
                    # copy2 carried a read-only global.ini's flag into it.
                    clear_read_only(oldest_backup)
                    oldest_backup.unlink()
                    logger.info(f"Deleted oldest backup: {oldest_backup.name}")

                # Create new backup
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_path = backup_dir / f"global.ini.bak_{timestamp}"
                shutil.copy2(target_path, backup_path)
                # copy2 copies the read-only flag too, which would later stop
                # the rotation above deleting this backup.
                clear_read_only(backup_path)
                logger.info(f"Backed up existing file to {backup_path}")

            # Re-load all sources fresh, so Apply uses the latest source
            # versions and user edits rather than anything stale in memory.
            sources_dict, hierarchy, enhancements_key_categories = load_sources_from_settings()

            # Warn if any active sources are missing (only check sources actually in AVAILABLE_SOURCES)
            active_source_names = set(AppSettings.AVAILABLE_SOURCES)
            active_source_names.add(AppSettings.SOURCE_ENHANCEMENTS)
            missing_sources = [
                name for name in hierarchy
                if name in active_source_names
                and name != AppSettings.SOURCE_USER and name != AppSettings.SOURCE_ENHANCEMENTS
                and name not in sources_dict
                and AppSettings.is_source_enabled(name)
            ]
            if missing_sources:
                names = ", ".join(missing_sources)
                reply = QMessageBox.warning(
                    self, tr("dialogs.missing_sources_title"),
                    tr("dialogs.missing_sources_body", names=names),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return False

            # Build final merged dict (#387: the same _merge_for_apply the
            # already-applied check uses, so it can never compute different
            # content than a real apply would).
            merged_dict = self._build_apply_merged_dict(sources_dict, hierarchy)

            # Get a base file to use for structure preservation
            # Use the first source file from hierarchy
            base_file = None
            for source_name in hierarchy:
                source_path = AppSettings.get_source_path(source_name)
                # Check if it's a URL (remote source) - use cache
                if source_path and (source_path.startswith('http://') or source_path.startswith('https://')):
                    # Map source name to cache file
                    cache_mapping = {
                        AppSettings.SOURCE_GLOBAL:      "base.ini",
                    }
                    if source_name in cache_mapping:
                        cache_file = AppSettings.get_cache_dir() / cache_mapping[source_name]
                        if cache_file.exists():
                            base_file = cache_file
                            break
                # Otherwise check if it's a local file that exists
                elif source_path and Path(source_path).exists():
                    base_file = source_path
                    break

            if not base_file:
                raise FileNotFoundError("No base file found. Configure sources and download them first.")

            # Use merger to preserve original file structure. Any check verdict
            # still in flight describes the file this replaces, and a dialog
            # below can deliver it, so drop it before writing.
            from src.merger.ini_merger import merge_ini_files
            self._invalidate_applied_check()
            # Windows will not open a read-only file for writing, and some
            # guides tell players to mark global.ini read-only.
            clear_read_only(target_path)
            merge_ini_files(str(base_file), merged_dict, str(target_path))

            # Validate written file against stock base. Pass the already-parsed
            # base.ini key set so validation skips a redundant 87k-line parse.
            # sources_dict["global"] holds the parsed base.ini from
            # load_sources_from_settings() above; fall back to on-disk read if
            # the global source wasn't loaded (e.g. missing cache).
            stock_keys_hint = (
                set(sources_dict["global"].keys())
                if AppSettings.SOURCE_GLOBAL in sources_dict
                else None
            )
            # The New strings the merge left in: the user's own texts, and the
            # discovered items when "Include discovered items" is on.
            added_keys = set(merged_dict) - (stock_keys_hint or set())
            if added_keys:
                logger.info(f"Added {len(added_keys)} strings that base.ini does not have")
            validation_msg = self._validate_applied_file(
                target_path, stock_keys=stock_keys_hint, added_keys=added_keys)

            if validation_msg:
                # Delete the bad file and restore the backup we just made
                try:
                    target_path.unlink()
                    logger.warning(f"Deleted invalid output file: {target_path}")
                except Exception as del_err:
                    logger.error(f"Could not delete invalid file: {del_err}")

                if backup_path and backup_path.exists():
                    try:
                        shutil.copy2(backup_path, target_path)
                        logger.info(f"Restored backup: {backup_path.name}")
                        restore_note = f"\n\nThe previous file has been restored from backup:\n{backup_path.name}"
                    except Exception as restore_err:
                        logger.error(f"Could not restore backup: {restore_err}")
                        restore_note = "\n\nCould not restore backup — game will use vanilla text."
                else:
                    restore_note = "\n\nNo backup was available to restore."

                self._mark_apply_dirty()  # the game file is not what was loaded
                self.statusBar().showMessage(tr("dialogs.apply_failed_status"))
                QMessageBox.critical(
                    self, tr("dialogs.validation_failed_title"),
                    tr("dialogs.validation_failed_body", msg=validation_msg, restore_note=restore_note),
                )
                return False

            # user.ini was already saved at the top of apply_to_game (before
            # the game-side writes). Reach for the count here purely for the
            # success-dialog summary — the save itself is locked in by now.

            # Count enhancement entries, broken down by category, for the
            # success-dialog summary. Sorted descending by count so the
            # dialog leads with the biggest buckets (typically Missions /
            # Ship Items). "SCLE" was the legacy app name (SC Localization
            # Editor); the label now matches the rebrand to "Smart Citizen".
            enhancement_categories = _count_enhancement_categories(
                sources_dict, enhancements_key_categories
            )
            enhancement_count = sum(enhancement_categories.values())

            # Copy languages.ini to {channel}/data/languages.ini if available
            import shutil as _shutil
            lang_ini_src = AppSettings.get_language_languages_ini_path()
            if lang_ini_src is not None:
                lang_ini_dest = AppSettings.get_languages_ini_dest_path()
                lang_ini_dest.parent.mkdir(parents=True, exist_ok=True)
                _shutil.copy2(lang_ini_src, lang_ini_dest)
                logger.info(f"Copied languages.ini to {lang_ini_dest}")
            else:
                logger.debug(
                    f"No languages.ini found for language "
                    f"'{AppSettings.get_selected_language()}'; skipping copy"
                )

            # Ensure user.cfg has the selected language
            from src.utils.user_cfg import ensure_user_cfg_language
            ensure_user_cfg_language()

            logger.info(f"Applied to game: {target_path}")
            self.statusBar().showMessage(
                tr("dialogs.apply_status", user_count=user_count, enhancement_count=enhancement_count)
            )
            # How many missions the file marks [BP Complete], shown while the
            # General Tags switch is on.
            bp_complete_count = None
            if AppSettings.get_mission_title_tags()[AppSettings.MISSION_TITLE_TAG_BP_COMPLETE]:
                from src.utils.owned_items import has_bp_complete_tag
                bp_complete_count = sum(1 for v in merged_dict.values() if has_bp_complete_tag(v))
                logger.info(f"[BP Complete]: {bp_complete_count} missions marked complete")
            enhancement_block = _enhancement_summary_block(
                enhancement_categories, bp_complete_count)
            # Mark before the success box, as Clear Localization does: its
            # event loop can deliver a change made after the merge above (a
            # blueprint scan finishing, #416), which marks Apply red. Marking
            # afterwards painted that green and dropped its check.
            self._mark_applied()
            QMessageBox.information(
                self, tr("dialogs.success_title"),
                tr("apply.applied_body", target_path=target_path, user_count=f"{user_count:,}",
                   enhancement_block=enhancement_block),
            )
            return True
        except PermissionError as e:
            # Windows refused the game folder: the game holds the file open,
            # the app is not allowed to write under Program Files, or
            # Controlled folder access or an antivirus blocked it. All of them
            # read "[Errno 13] Permission denied", so say what to try.
            self._mark_apply_dirty()
            logger.warning(f"Windows refused writing to the game folder: {e}")
            self._show_game_folder_refused(Path(e.filename) if e.filename else target_path)
            return False
        except Exception as e:
            # Mark first: the dialog's event loop can deliver a queued verdict.
            self._mark_apply_dirty()
            QMessageBox.critical(self, tr("dialogs.error_title"), tr("apply.failed_body", error=e))
            logger.error(f"Error applying to game: {e}")
            return False

    def _show_game_folder_refused(self, path: Path) -> None:
        """Explain an Apply that Windows refused with a permission error.

        A running game is the common case and has its own one-line fix, so
        it is asked about first (tasklist, only on this failure path)."""
        from src.utils.shader_cache import is_star_citizen_running
        if is_star_citizen_running():
            body = tr("apply.refused_game_running_body", path=path)
        else:
            body = tr("apply.refused_body", path=path)
        self.statusBar().showMessage(tr("dialogs.apply_failed_status"))
        QMessageBox.critical(self, tr("apply.refused_title"), body)

    def _validate_applied_file(
        self,
        written_path: Path,
        stock_keys: set[str] | None = None,
        added_keys: set[str] | None = None,
    ) -> str:
        """Thin Qt-side wrapper around src.utils.applied_file_validator.

        Resolves the cache directory from AppSettings and forwards to the
        pure-Python implementation. Kept as an instance method so existing
        call sites (apply_to_game) don't change.
        """
        return _validate_applied_file_impl(
            written_path,
            AppSettings.get_cache_dir(),
            stock_keys=stock_keys,
            added_keys=added_keys,
        )

    @pyqtSlot()
    def clear_localization(self):
        """Delete global.ini from the active channel's localization directory, reverting to vanilla text."""
        if not AppSettings.get_game_install_path():
            QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_game_path"))
            return

        global_ini = AppSettings.get_global_ini_path()
        loc_dir = global_ini.parent

        if not global_ini.exists():
            QMessageBox.information(self, tr("dialogs.nothing_to_clear_title"),
                tr("dialogs.nothing_to_clear_body"))
            return

        reply = QMessageBox.question(
            self, tr("dialogs.clear_localization_title"),
            tr("dialogs.clear_localization_body", loc_dir=loc_dir),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            # A file that is already gone (deleted outside the app while the
            # confirmation was open) is as cleared as one we delete.
            clear_read_only(global_ini)
            global_ini.unlink(missing_ok=True)
            self._mark_game_file_changed()
            logger.info(f"Deleted {global_ini}")
            self.statusBar().showMessage(tr("dialogs.clear_localization_status"))
            QMessageBox.information(self, tr("dialogs.clear_localization_done_title"),
                tr("dialogs.clear_localization_done_body"))
        except Exception as e:
            QMessageBox.critical(self, tr("dialogs.error_title"), tr("dialogs.failed_to_delete_global_ini", error=e))
            logger.error(f"Error clearing localization: {e}")

    @pyqtSlot()
    def clear_cache(self):
        """More > Clear Cache: delete the active channel's cached base.ini and
        enhancement INIs and, when the user agrees, the DataForge cache in use.

        The DataForge cache is the active channel's cache folder wherever it
        is (the default, the portable build's or a cache folder override),
        named without creating it (#494) and offered only when it holds a
        cache: its freshness stamp or its records. It used to be looked for
        in the data folder's cache folder, where it lived before 1.x, so the
        real cache was never offered (#479); a leftover there is the queued
        old-cache cleanup's to remove. A cache folder on a drive or share
        that is not there is named in the summary, and the rest still
        clears. Nothing is cleared while an extraction or a generation runs,
        because they write into these folders: the status bar says why.
        Failures are listed in the summary and logged at WARNING, since an
        ERROR record would open a second box on top of it.
        """
        from PyQt6.QtWidgets import QApplication
        from src.utils.pak_extractor import (
            DATAFORGE_LIBS_SUBPATH, P4K_MTIME_STAMP, robust_rmtree,
        )

        if self._job_running():
            self.statusBar().showMessage(tr("dialogs.clear_cache_busy"))
            return

        cache_dir = AppSettings.get_cache_dir()
        cached_files = sorted(list(cache_dir.glob("*.ini")) + list(cache_dir.glob("*.txt")))

        forge_dir = AppSettings.get_dataforge_cache_leaf()
        has_dataforge = ((forge_dir / P4K_MTIME_STAMP).exists()
                         or (forge_dir / DATAFORGE_LIBS_SUBPATH).exists())
        unreachable = ""
        if not has_dataforge and not os.path.exists(forge_dir.anchor):
            logger.warning(f"Clear Cache could not reach the DataForge cache folder {forge_dir}")
            unreachable = tr("dialogs.clear_cache_dataforge_unreachable", folder=str(forge_dir))

        if not cached_files and not has_dataforge:
            body = tr("dialogs.cache_empty_body")
            if unreachable:
                body += "\n\n" + unreachable
            QMessageBox.information(self, tr("dialogs.cache_empty_title"), body)
            return

        if cached_files:
            reply = QMessageBox.question(
                self, tr("dialogs.clear_cache_title"),
                tr("dialogs.clear_cache_files_body",
                   files="\n".join(f"  {f.name}" for f in cached_files)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        deleted, failed = 0, []
        if cached_files:
            progress = AnimatedProgressDialog(tr("dialogs.clear_cache_progress_files"), parent=self,
                                              title=tr("dialogs.clear_cache_progress_title"))
            for f in cached_files:
                try:
                    progress.setLabelText(tr("dialogs.clear_cache_progress_file", name=f.name))
                    QApplication.processEvents()  # Keep dialog responsive
                    f.unlink()
                    deleted += 1
                except OSError as e:
                    failed.append(f"{f.name}: {e}")
                    logger.warning(f"Clear Cache could not delete {f}: {e}")
            progress.close()

        if has_dataforge:
            reply = QMessageBox.question(
                self, tr("dialogs.dataforge_cache_title"),
                tr("dialogs.clear_cache_dataforge_body", folder=str(forge_dir)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                progress = AnimatedProgressDialog(tr("dialogs.clear_cache_progress_dataforge"),
                                                  parent=self,
                                                  title=tr("dialogs.clear_cache_progress_title"))
                QApplication.processEvents()
                try:
                    # Retries with backoff, clears read-only bits and outlasts
                    # the OneDrive, Defender and indexer locks that often
                    # refuse the first try. A link is reported, never deleted
                    # through (#491).
                    robust_rmtree(forge_dir)
                    deleted += 1
                    logger.info(f"Deleted the DataForge cache {forge_dir}")
                except OSError as e:
                    failed.append(f"{forge_dir}: {e}")
                    logger.warning(
                        f"Clear Cache could not delete the DataForge cache {forge_dir}: {e}")
                progress.close()
            elif not cached_files:
                # No to the only question changes nothing, just as No to
                # the file question: nothing was deleted, so the table and
                # the tabs stay as they are.
                return

        self.config_tab._refresh_p4k_status()
        # The Enhancements tab must not stay green over what was just deleted.
        self.enhancements_tab.refresh_enhancements_status()
        self.entries = []
        self._model.set_data_source([], {}, AppSettings.get_favorite_prefix())
        self._show_loaded_strings()

        msg = tr("dialogs.cache_cleared_body", count=deleted)
        if failed:
            msg += "\n\n" + tr("dialogs.cache_cleared_failed", failures="\n".join(failed))
        if unreachable:
            msg += "\n\n" + unreachable
        QMessageBox.information(self, tr("dialogs.cache_cleared_title"), msg)

        # Re-sync all remote sources so they're available for the next Apply.
        # The sync completion will also prompt for p4k extraction if base.ini is missing.
        if self._startup_sync_worker is None:
            self._start_startup_sync()

    @pyqtSlot()
    def open_localization_dir(self):
        """Open the active channel's localization directory in Windows Explorer."""
        if not AppSettings.get_game_install_path():
            QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_game_path"))
            return

        loc_dir = AppSettings.get_global_ini_path().parent

        if not loc_dir.exists():
            QMessageBox.warning(
                self, tr("dialogs.dir_not_found_title"),
                f"Localization directory not found:\n{loc_dir}\n\n"
                "Check your game install path in the Config tab."
            )
            return

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(loc_dir)))

    @pyqtSlot()
    def export_locpack(self):
        """Package the currently-applied global.ini into a shareable zip.

        Reads the already-written game file rather than re-merging in
        memory — keeps the export aligned with what the user has actually
        validated in-game, and makes "Export" a no-side-effect action
        (no implicit re-apply, no surprises).
        """
        from src.utils.locpack_exporter import default_locpack_filename, write_locpack_zip

        if not AppSettings.get_game_install_path():
            QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_game_path"))
            return

        global_ini = AppSettings.get_global_ini_path()
        if not global_ini.exists():
            QMessageBox.information(
                self, tr("dialogs.nothing_to_export_title"),
                tr("dialogs.nothing_to_export_body"),
            )
            return

        channel = AppSettings.get_active_channel()
        default_name = default_locpack_filename(channel)
        # Suggest the user's Downloads folder as the default save location —
        # most natural place for a "share this file" output.
        downloads_dir = Path.home() / "Downloads"
        if not downloads_dir.exists():
            downloads_dir = Path.home()
        default_path = str(downloads_dir / default_name)

        out_path_str, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialogs.export_loc_pack_title"),
            default_path,
            "Zip files (*.zip);;All files (*)",
        )
        if not out_path_str:
            return  # user cancelled

        out_path = Path(out_path_str)
        try:
            source_size = write_locpack_zip(global_ini, out_path)
        except Exception as e:
            logger.exception("Loc-pack export failed")
            QMessageBox.critical(
                self, tr("dialogs.export_failed_title"),
                tr("dialogs.export_failed_body", error=e),
            )
            return

        zip_size = out_path.stat().st_size
        QMessageBox.information(
            self, tr("dialogs.export_complete_title"),
            tr("dialogs.export_complete_body",
               out_path=out_path, channel=channel,
               source_size=source_size, zip_size=zip_size),
        )

    @pyqtSlot()
    @timed
    def _snapshot_pending_user_edits(self) -> dict:
        """Return {key: custom_value} for in-memory edits that may not be on disk.

        Reload paths (Config-tab save, Generate Enhancements completion, etc.)
        rebuild self.entries from disk sources — which means custom_value comes
        only from user.ini. Edits the user made but hasn't yet Applied live
        only in memory; without snapshotting them here they'd be silently
        wiped by the reload.

        An edit is a value that differs from what user.ini held at the last
        load or save (``_saved_overrides``), a cleared override ("") included
        (#531). Taking every non-empty value brought an override the user
        had reset back from the old user.ini, and the table's old values beat
        the file Restore user.ini or Import INI had just written. A reload
        that reads another user.ini (a channel switch or a data-folder change)
        still takes every non-empty override, so they follow the user there,
        but not a clear: an override reset and not yet applied comes back from
        that user.ini, after a Move of the data folder or a switch to another
        channel and back, until the reset is applied.
        """
        if self._saved_overrides_source != AppSettings.get_source_path(AppSettings.SOURCE_USER):
            return _overrides_of(self.entries)
        saved = self._saved_overrides
        return {
            e.key: e.custom_value
            for e in self.entries
            if e.custom_value != saved.get(e.key, "")
        }

    def _record_reloaded_overrides(self, entries: list, pending: dict, unread=None) -> dict:
        """Record what a reload read from user.ini, the overrides in its fresh
        *entries* before the restore, and return the edits to restore over
        them: *pending*, from _snapshot_pending_user_edits.

        A load that could not read user.ini at all (*unread*, its path and
        Windows' reason, #700) records nothing. When the table has not read
        or saved that file before (the first load, a channel switch), it holds
        none of the file's edits, so nothing is saved over it until a load has
        read it (``_user_ini_unread``), and the user is told once the load is
        over. When it has, the load is not trusted either, as below.

        A reload that read no override at all from the user.ini the record
        says held some is not trusted (#531). That file could not be read
        (another program held it, a share dropped for a moment), and taking
        it as empty would drop every saved override from the table, and from
        user.ini at the next Apply or close. Every override in the table is
        restored instead, as before, and the record is kept.

        A reload also starts a new stretch of edits: the first save after it
        keeps user.ini as it was among the snapshots (``_save_edits``).
        """
        self._edits_backed_up = False
        source = AppSettings.get_source_path(AppSettings.SOURCE_USER)
        read = _overrides_of(entries)
        if unread is not None and self._saved_overrides_source != source:
            if self._user_ini_unread is None or self._user_ini_unread.path != unread.path:
                # Not inside the load, which may open boxes of its own.
                self._ask_after_the_job(self._tell_user_ini_unread)
            self._user_ini_unread = unread
            logger.warning(
                f"The table holds no edit read from {source}: nothing is saved "
                f"over it until a load reads it")
            return _overrides_of(self.entries)
        if not read and self._saved_overrides_source == source and (
                self._saved_overrides or unread is not None):
            logger.warning(
                f"The reload read no overrides from {source}, which held "
                f"{len(self._saved_overrides)} at the last load or save: "
                f"keeping the table's")
            return _overrides_of(self.entries)
        self._saved_overrides = read
        self._saved_overrides_source = source
        self._user_ini_unread = None
        return pending

    def _remember_saved_overrides(self, entries: list) -> None:
        """Record what save_user_ini just wrote from *entries*, the overrides
        that differ from their original, as what user.ini now holds (see
        ``_snapshot_pending_user_edits``)."""
        self._remember_user_ini({e.key: e.custom_value for e in entries if e.is_modified})

    def _remember_user_ini(self, overrides: dict) -> None:
        """Record *overrides*, ``{key: value}``, as what user.ini now holds."""
        self._saved_overrides = overrides
        self._saved_overrides_source = AppSettings.get_source_path(AppSettings.SOURCE_USER)

    def _take_replaced_user_ini(self, written: dict) -> None:
        """Put *written*, the overrides of a user.ini replaced outside the
        table (Restore user.ini, Import Settings with Restart Later), into the
        table before the reload that follows (#531). Its values win over
        unapplied changes to the keys it holds, an override the user had not
        changed goes with the file it came from, and other unapplied changes
        stay. What was written is recorded, so a file with no override for
        the table is not taken for one the reload could not read. A reload
        that fails then leaves the table as the new file says, so the next
        Apply or close saves that and not the old overrides."""
        unsaved = self._snapshot_pending_user_edits()
        for entry in self.entries:
            if entry.key in written:
                entry.custom_value = written[entry.key]
            elif entry.key not in unsaved:
                entry.custom_value = ""
        # The table holds what that user.ini holds now (#700).
        self._user_ini_unread = None
        self._remember_saved_overrides([e for e in self.entries if e.key in written])

    def _tell_user_ini_unread(self) -> None:
        """Say that a load could not read user.ini, and that nothing is saved
        to it or applied to the game until a load can (#700): once the load
        that met it is over, and again at Apply."""
        unread = self._user_ini_unread
        if not isinstance(unread, UnreadUserIni):
            return
        QMessageBox.warning(
            self, tr("dialogs.user_ini_unread_title"),
            tr("dialogs.user_ini_unread_body", path=unread.path, reason=unread.reason))

    def _restore_pending_user_edits(self, entries: list, snapshot: dict, global_keys) -> int:
        """Re-apply *snapshot* on top of freshly-loaded *entries*.

        A restored value is Modified when it differs from the new original
        and Unmodified otherwise. A restored clear ("") gets the status a
        load gives the row with no override (``status_without_override``),
        from *global_keys*, the keys of the freshly loaded `global` source.
        Returns the count actually restored.
        """
        if not snapshot:
            return 0
        restored = 0
        for e in entries:
            pending = snapshot.get(e.key)
            if pending is None or pending == e.custom_value:
                continue
            e.custom_value = pending
            if pending:
                e.status = "Modified" if pending != e.original_value else "Unmodified"
            else:
                e.status = status_without_override(e, global_keys)
            restored += 1
        return restored

    @pyqtSlot(str, str)
    def _on_favorite_prefix_changed(self, old_prefix: str, new_prefix: str):
        """Re-prefix in-memory favourites after the sort prefix changed (#140).

        ``_apply_favorite_prefix`` already migrated ``user.ini`` on disk, but
        ``perform_merge_and_reload`` restores the in-memory edits user.ini
        does not have yet over the freshly-loaded entries (#531). Without
        re-prefixing memory here, such an edit keeps the old prefix and, where
        user.ini has the key, clobbers the migrated value straight back.
        Re-prefix in memory first so the snapshot carries the new prefix.
        Mirrors the user.ini migration's ``startswith`` rule.
        """
        if old_prefix and old_prefix != new_prefix:
            for e in self.entries:
                if e.custom_value.startswith(old_prefix):
                    e.custom_value = new_prefix + e.custom_value[len(old_prefix):]
        self.perform_merge_and_reload()

    def perform_merge_and_reload(self):
        """Perform merge of configured sources and reload table.

        Called when user saves configuration in Config tab. Loads all configured
        sources, merges them in hierarchy order, and updates the table display.
        """
        pending_edits = self._snapshot_pending_user_edits()
        # #569: the other languages' item names are read on a thread of their
        # own while this reload reads and merges the sources here, and taken
        # just before the rebuild renames the Owned set through them.
        language_tables = LanguageNameTablesRead(self._language_name_tables)
        try:
            # Load all configured sources
            unread = []
            sources_dict, hierarchy, enhancements_key_categories = load_sources_from_settings(
                unread=unread)

            if not sources_dict or not hierarchy:
                QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_sources_body"))
                return

            self.statusBar().showMessage(tr("dialogs.merging_sources"))

            try:
                # Load synchronously in main thread
                logger.info("Merging configured sources...")
                entries = load_source_files(sources_dict, hierarchy, enhancements_key_categories=enhancements_key_categories)
                entries = _drop_none_entries(entries)
                logger.info(f"Merge complete: {len(entries)} entries")
                # Before the restore, while the entries hold only user.ini's values.
                pending_edits = self._record_reloaded_overrides(
                    entries, pending_edits, unread[0] if unread else None)
                restored = self._restore_pending_user_edits(
                    entries, pending_edits, sources_dict.get(AppSettings.SOURCE_GLOBAL, {}))
                if restored:
                    logger.info(f"Restored {restored} in-memory user edits not yet persisted to user.ini")
                self.entries = entries
                self.default_values = dict(sources_dict.get("global", {}))
                self._model.set_data_source(
                    self.entries,
                    self.default_values,
                    AppSettings.get_favorite_prefix(),
                )
                self._show_loaded_strings()
                # #569, before the rebuild's rename
                self._language_name_tables = language_tables.result()
                self._rebuild_blueprint_metadata()  # #157 follow-up: filter data
                self._recompute_owned()  # #157
                # Same as an async reload: _recompute_owned marked it red, and
                # only the background check can say it's already applied.
                self._refresh_apply_dirty_after_reload()

                # Update status bar with entry counts and per-source status
                self._update_status_bar()
                self._queue_deferred_starter_report()  # #416: last but one, see its docstring
                self._queue_asks_after_the_job()  # #483: last too, the same reason
            except Exception as e:
                logger.exception(f"Error during merge: {e}")
                QMessageBox.critical(self, tr("dialogs.error_title"), tr("dialogs.failed_to_merge_sources", error=e))
                self.statusBar().showMessage(tr("dialogs.merge_failed"))

        except Exception as e:
            logger.exception(f"Error in perform_merge_and_reload: {e}")
            QMessageBox.critical(self, tr("dialogs.error_title"), tr("dialogs.failed_to_load_sources", error=e))

    # ── INI Import ────────────────────────────────────────────────────────────

    @pyqtSlot()
    def _apply_branding_styles(self):
        """Apply per-theme colors to the title + tagline header labels."""
        self.title_label.setStyleSheet(f"color: {get_title_color()};")
        self.tagline_label.setStyleSheet(
            f"font-size: 11px; letter-spacing: 2px; color: {get_tagline_color()};"
        )

    def _render_document_browsers(self):
        """Re-render the Help, About, FAQ and Legal panels.

        Each bakes the palette's colors into its HTML and reads its
        per-language doc (get_localized_doc_path), but is otherwise rendered
        only when it is built. A theme swap (refresh_action_buttons) and a
        language switch (retranslate_ui) both re-render all four from here:
        each used to keep its own list, and the language switch's had no Help
        panel, which then kept its startup language until a restart.
        """
        if hasattr(self, "about_browser"):
            self._render_about_html()
        if hasattr(self, "help_browser"):
            self._render_help_html()
        if hasattr(self, "legal_browser"):
            self._render_legal_html()
        if hasattr(self, "faq_browser"):
            self._render_faq_html()

    def refresh_action_buttons(self):
        """Re-apply theme-dependent stylesheets on the toolbar action buttons
        and re-render the Help, About, FAQ and Legal panels (whose
        palette-derived colors are baked in at render time). Called after a
        live theme swap.
        """
        self._apply_branding_styles()
        base = "font-weight: bold; padding: 6px;"
        text = get_button_text_color()
        self._set_apply_btn_dirty(self._apply_dirty)  # re-picks green/red for the new theme
        self.more_btn.setStyleSheet(f"background-color: {get_button_color('clear')}; color: {text}; {base}")
        self.video_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {text}; {base}")
        self.help_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {text}; {base}")
        self.tutorial_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {text}; {base}")
        self.sco_btn.setStyleSheet(f"background-color: {get_button_color('open')}; color: {text}; {base}")
        if hasattr(self, "overlay_tab"):
            self.overlay_tab.refresh_styles()
        if hasattr(self, "safe_citizen_tab"):
            self.safe_citizen_tab.refresh_styles()
        if hasattr(self, "citizen_guard_tab"):
            self.citizen_guard_tab.refresh_styles()
        if hasattr(self, "log_tab"):
            self.log_tab.refresh_styles()
        if hasattr(self, "blueprint_tracker_tab"):
            self.blueprint_tracker_tab.refresh_styles()
        if hasattr(self, "config_tab"):
            self.config_tab.refresh_styles()
        if hasattr(self, "simple_page"):
            self.simple_page.refresh_styles()
        if hasattr(self, "enhancements_tab"):
            self.enhancements_tab.refresh_styles()
        self._render_document_browsers()
        self.string_filters.refresh_styles()
        self.string_editor.refresh_styles()
        self._show_editing()

    def _handle_reset_user_ini(self):
        """Confirm + delete the active channel's user.ini, preserving a backup.

        Flow:
          1. Resolve the channel-scoped user.ini path. If absent, surface
             "nothing to reset" and return.
          2. Show a destructive-action confirmation dialog (default = No)
             listing the path, file size, and what the backup will be named.
          3. Rename user.ini → user.ini.bak-YYYYMMDD-HHMMSS via
             user_ini_manager.reset_user_ini. On OSError (locked file,
             permissions), surface the error and bail without changing
             in-memory state.
          4. Clear ``custom_value`` on every in-memory entry so the
             close-time autosave guard doesn't see them as modifications
             and re-write the file we just removed. The async reload that
             follows replaces self.entries wholesale, but the window
             between delete and reload completion is a real one where
             closeEvent could fire and undo the reset.
          5. Kick off a full FileLoaderWorker reload via
             _show_loading_progress so the table reflects stock values
             with the user-override layer gone.
        """
        from src.utils.user_ini_manager import reset_user_ini

        user_ini_path = AppSettings.get_user_ini_path()
        channel = AppSettings.get_active_channel()

        # An empty user.ini holds no override either, so there is nothing to
        # reset, and nothing a snapshot could bring back (#531). Reset used
        # to set it aside anyway and report a reset Restore could not undo.
        try:
            nothing_to_reset = user_ini_path.stat().st_size == 0
        except FileNotFoundError:
            nothing_to_reset = True
        except OSError:
            nothing_to_reset = False
        if nothing_to_reset:
            QMessageBox.information(
                self,
                tr("dialogs.nothing_to_reset_title"),
                tr("dialogs.nothing_to_reset_body", channel=channel, path=user_ini_path),
            )
            return

        try:
            size_kb = user_ini_path.stat().st_size / 1024
            size_str = f"{size_kb:.1f} KB"
        except OSError:
            size_str = "unknown size"

        reply = QMessageBox.warning(
            self,
            tr("dialogs.reset_user_ini_title"),
            f"This will remove every custom string override for the "
            f"{channel} channel.\n\n"
            f"File: {user_ini_path}\n"
            f"Size: {size_str}\n\n"
            f"A timestamped backup will be saved next to the original "
            f"(user.ini.bak-YYYYMMDD-HHMMSS) so you can restore by renaming it "
            f"back to user.ini.\n\n"
            f"This does NOT touch the game's global.ini — to revert what "
            f"the game sees in-game, run Apply Enhancements after the reset, or "
            f"use Restore Backup.\n\n"
            f"Proceed?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            backup_path = reset_user_ini(user_ini_path, backup=True)
        except OSError as e:
            logger.exception(f"Failed to reset user.ini at {user_ini_path}")
            QMessageBox.critical(
                self,
                tr("dialogs.reset_failed_title"),
                tr("dialogs.reset_failed_body", error=e),
            )
            return

        # In-memory wipe before the async reload — see step 4 docstring.
        for entry in self.entries:
            if entry.custom_value:
                entry.custom_value = ""
        # user.ini holds nothing now, by the user's choice, so the reload's
        # empty read is not a file it could not read (#531). With the old
        # file still recorded, a later Restore user.ini, or the backup renamed
        # back, came back blank. The table holds what it holds (#700).
        self._user_ini_unread = None
        self._remember_saved_overrides([])

        self._show_loading_progress(
            f"Reloading {channel} after user.ini reset..."
        )

        backup_note = tr("user_ini_reset.backup_note", path=backup_path) if backup_path else ""
        self.statusBar().showMessage(
            tr("status_bar.user_ini_reset", channel=channel), 5000
        )
        QMessageBox.information(
            self,
            tr("user_ini_reset.complete_title"),
            tr("user_ini_reset.complete_body", channel=channel, backup_note=backup_note),
        )

    def _handle_restore_user_ini(self):
        """Let the user restore user.ini from an automatic snapshot (#172).

        Lists the rotating snapshots (newest first), lets the user pick one,
        confirms, restores it (snapshotting the current file first so the
        restore is itself reversible), and reloads the table. The reset-button
        siblings (user.ini.bak-*) are intentionally not listed here — those are
        restored by renaming, as the Reset dialog explains.
        """
        from src.utils.user_ini_manager import (
            list_user_ini_backups,
            restore_user_ini_backup,
        )

        user_ini_path = AppSettings.get_user_ini_path()
        channel = AppSettings.get_active_channel()
        backups = list_user_ini_backups(user_ini_path)

        if not backups:
            QMessageBox.information(
                self,
                tr("restore_user_ini.no_snapshots_title"),
                tr("restore_user_ini.no_snapshots_body", channel=channel),
            )
            return

        # Build "YYYY-MM-DD HH:MM:SS — N lines, M KB" labels mapped to paths.
        from datetime import datetime as _dt

        labels = []
        for b in backups:
            try:
                st = b.stat()
                when = _dt.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                lines = b.read_text(encoding="utf-8", errors="replace").count("\n")
                size_kb = st.st_size / 1024
                labels.append(tr("restore_user_ini.snapshot_label", when=when, lines=lines, size_kb=f"{size_kb:.1f}"))
            except OSError:
                labels.append(b.name)

        choice, ok = QInputDialog.getItem(
            self,
            tr("restore_user_ini.picker_title"),
            tr("restore_user_ini.picker_label", channel=channel),
            labels,
            0,
            False,
        )
        if not ok:
            return
        chosen = backups[labels.index(choice)]
        # Read before the restore, whose own snapshot of the current file can
        # rotate the picked one out, and from the snapshot itself rather than
        # a second read of the user.ini it is copied over.
        restored = parse_ini_file(chosen, strip_values=False)

        try:
            restore_user_ini_backup(chosen, user_ini_path)
        except OSError as e:
            logger.exception(f"Failed to restore user.ini from {chosen}")
            QMessageBox.critical(
                self, tr("restore_user_ini.restore_failed_title"),
                tr("restore_user_ini.restore_failed_body", error_type=type(e).__name__, error=e),
            )
            return

        # The snapshot replaced user.ini, so the table takes it before the
        # reload, and wins over changes not yet applied to the keys it holds
        # (#531).
        self._take_replaced_user_ini(restored)
        self._show_loading_progress(tr("progress.reloading_after_user_ini_restore", channel=channel))
        self.statusBar().showMessage(tr("status_bar.user_ini_restored", channel=channel), 5000)
        QMessageBox.information(
            self, tr("restore_user_ini.restored_title"),
            tr("restore_user_ini.restored_body", channel=channel, name=chosen.name),
        )

    def _handle_export_settings(self):
        """Export Settings: snapshot settings + per-channel user.ini into a zip.

        The zip is a few KB — preferences and string overrides only, never
        the regenerable cache. Works identically in registry and portable
        builds (AppSettings.export_all_values is backend-agnostic). What
        belongs to one PC goes in a file of its own, for Import Settings to
        ask about, and the overlay's saved crafting orders go along (#747).
        """
        from src.utils import one_pc_settings
        from src.utils.crafting_order import export_saved_orders
        from src.utils.settings_profile import (
            SOURCE_MODE_PORTABLE,
            SOURCE_MODE_REGISTRY,
            default_backup_filename,
            write_profile_zip,
        )

        # Flush on-screen Tag Builder edits first — same "what you see is
        # what you save" rule Generate Enhancements follows (#215). Tag
        # configs only reach settings via Generate Enhancements, so
        # without this a user who tweaked tags and went straight to Export
        # would back up their *previous* config.
        self.enhancements_tab.flush_pending_tag_edits()

        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("settings_backup.export_dialog_title"),
            default_backup_filename(),
            tr("settings_backup.zip_filter"),
        )
        if not path:
            return

        # And pending category ticks (#532), saved and reloaded once there is
        # a backup to write them to: a cancelled export leaves them pending.
        self.enhancements_tab.apply_pending_category_changes()
        # And the String Editor's columns as they stand, which are otherwise
        # saved as the window closes.
        self._save_string_widths()
        settings_values = AppSettings.export_all_values()
        overrides = AppSettings.export_channel_overrides()

        try:
            write_profile_zip(
                path,
                settings=settings_values,
                overrides=overrides,
                one_pc=one_pc_settings.collect(),
                orders=export_saved_orders(AppSettings.get_sco_orders_dir()),
                app_version=get_version(),
                source_mode=SOURCE_MODE_PORTABLE if IS_PORTABLE else SOURCE_MODE_REGISTRY,
            )
        except OSError as e:
            logger.exception(f"Export Settings failed writing {path}")
            QMessageBox.critical(
                self,
                tr("settings_backup.export_failed_title"),
                tr("settings_backup.export_failed_body",
                   error_type=type(e).__name__, error=e),
            )
            return

        self.statusBar().showMessage(tr("status_bar.settings_exported"), 5000)
        QMessageBox.information(
            self,
            tr("settings_backup.export_done_title"),
            tr("settings_backup.export_done_body",
               path=path,
               n_settings=len(settings_values),
               channels=", ".join(sorted(overrides)) or tr("settings_backup.no_channels")),
        )

    def _handle_import_settings(self):
        """Import Settings: restore a backup zip, then restart to load it.

        Flow: pick zip → validate → confirm → snapshot current user.ini files
        (rotating backups, so the import is reversible) → write overrides +
        settings → re-detect the SC install (machine paths never travel in a
        backup) → set the post-import flag so the NEXT launch offers to
        regenerate + apply enhancements → offer restart.

        Not while a job runs (#483), or while a finished run's working folder
        is still being deleted in the background: the restart starts the new
        copy before this one closes, and both would write the same files. The
        button is locked while a job runs, but not for a delete, so this is
        the net behind it.

        Restart Later keeps this window, so its table takes the user.ini the
        import wrote for its channel. An import that switched channel (every
        backup carries one) offers only Restart Now (#531), and so does one
        that brought back what belongs to one PC (#747): this window still
        shows those switches as they were, and its drawer and String Editor
        would save their own places over the ones that came back.
        """
        from src.utils import one_pc_settings
        from src.utils.crafting_order import import_saved_orders, usable_orders
        from src.utils.settings_profile import InvalidProfileError, read_profile_zip
        from src.utils.user_cfg import set_telemetry_in_installed_channels
        from src.utils.user_ini_manager import backup_user_ini, write_user_ini_text

        if self._closing_would_wait():
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("settings_backup.import_dialog_title"),
            "",
            tr("settings_backup.zip_filter"),
        )
        if not path:
            return

        try:
            profile = read_profile_zip(path)
        except InvalidProfileError as e:
            QMessageBox.critical(
                self,
                tr("settings_backup.import_invalid_title"),
                tr("settings_backup.import_invalid_body", error=e),
            )
            return

        made_with = profile.app_version or "?"
        when = profile.exported_at.replace("T", " ") if profile.exported_at else "?"
        channels = ", ".join(sorted(profile.overrides)) or tr("settings_backup.no_channels")
        one_pc = one_pc_settings.checked(profile.one_pc)
        orders = usable_orders(profile.orders)
        picked = self._confirm_import(
            tr("settings_backup.import_confirm_body",
               version=made_with, when=when,
               n_settings=len(profile.settings), channels=channels),
            one_pc, len(orders))
        if picked is None:
            return

        # This window's channel and its user.ini, which the import can switch
        # and replace (see Restart Later below). *imported* is what it writes
        # there, parsed from the backup's text rather than read back.
        window_channel = AppSettings.get_active_channel()
        user_ini_path = AppSettings.get_user_ini_path()
        imported = None

        # Write per-channel overrides, snapshotting any existing user.ini
        # into the channel's rotating backups first (#172 machinery) so an
        # accidental import is recoverable.
        try:
            data_root = Path(os.path.abspath(AppSettings.get_user_data_dir()))
            for channel, text in profile.overrides.items():
                target = AppSettings.get_channel_user_ini_path(channel)
                # Belt-and-braces containment check against the untrusted
                # channel name from the zip (read_profile_zip screens it
                # first). Normalize before comparing: a lexical check on an
                # unresolved "...\\Smart Citizen\\..\\user.ini" would pass.
                resolved = Path(os.path.abspath(target))
                if data_root not in resolved.parents:
                    logger.warning(
                        "Import Settings: refusing override outside the data "
                        "root (channel %r -> %s)", channel, resolved,
                    )
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    backup_user_ini(target)
                write_user_ini_text(target, text)  # in one step (#531)
                if target == user_ini_path:
                    imported = parse_ini_text(text, strip_values=False)
                logger.info(f"Import Settings: wrote {target}")
        except OSError as e:
            logger.exception("Import Settings failed writing overrides")
            QMessageBox.critical(
                self,
                tr("settings_backup.import_failed_title"),
                tr("settings_backup.import_failed_body",
                   error_type=type(e).__name__, error=e),
            )
            return

        applied = AppSettings.import_values(profile.settings)
        logger.info(
            f"Import Settings: {applied} settings applied, "
            f"{len(profile.overrides)} channel override(s) from {path}"
        )
        # This session's columns first, as the close would save them: only the
        # ones the backup has take their place.
        self._save_string_widths()
        brought_back = one_pc_settings.bring_back(one_pc, picked)
        if orders:
            saved = import_saved_orders(AppSettings.get_sco_orders_dir(), orders)
            logger.info(f"Import Settings: {len(saved)} of {len(orders)} saved orders added")

        # Resync widgets that cache settings at construction. Without this the
        # Tag Builder pages still hold the pre-import config, and the next
        # Generate Enhancements / Export Settings would
        # write that stale state back over what we just imported — which is
        # exactly how imported tag configs were getting lost.
        self.enhancements_tab.reload_tag_builder_from_settings()
        self.enhancements_tab.revert_category_checkboxes()
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.load_saved()

        # The backup carries the SC install path so a same-PC restore keeps
        # it, but it's only trusted if the folder actually exists here —
        # otherwise this clears it and falls back to auto-detection.
        outcome = AppSettings.reconcile_imported_install_path()
        resolved_root = AppSettings.get_sc_install_root()
        if one_pc_settings.TELEMETRY in brought_back:
            # As its switch does, once it is known where the game is. The
            # overlay's start puts back what could not be written here.
            set_telemetry_in_installed_channels(True)
        if one_pc_settings.LAYOUT in brought_back:
            self._keep_saved_widths = True

        # Next launch prompts to regenerate + apply enhancements against the
        # imported settings (fresh cache, imported tag configs and overrides).
        AppSettings.set_post_import_apply_pending(True)

        if outcome == AppSettings.INSTALL_PATH_RESTORED:
            body = tr("settings_backup.import_done_body_restored",
                      applied=applied, channels=channels, root=resolved_root)
        elif outcome == AppSettings.INSTALL_PATH_REDETECTED:
            body = tr("settings_backup.import_done_body_detected",
                      applied=applied, channels=channels, root=resolved_root)
        else:
            body = tr("settings_backup.import_done_body_no_install",
                      applied=applied, channels=channels)

        # Every backup carries its active channel, so an import made on
        # another channel switches channel under this window, which loaded
        # its own. Carrying on, the next close or Apply saved this table into
        # the new channel's user.ini, over the import or that channel's own
        # overrides (#531), so only a restart is offered then.
        channel_switched = AppSettings.get_active_channel() != window_channel
        must_restart = channel_switched or bool(brought_back)

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("settings_backup.import_done_title"))
        box.setText(body)
        restart_btn = box.addButton(
            tr("settings_backup.restart_now_btn"), QMessageBox.ButtonRole.AcceptRole
        )
        if not must_restart:
            box.addButton(
                tr("settings_backup.restart_later_btn"), QMessageBox.ButtonRole.RejectRole
            )
        box.setDefaultButton(restart_btn)
        box.exec()

        if must_restart or box.clickedButton() is restart_btn:
            self._relaunch_app()
            return

        # Restart Later keeps this window, and its table still held the
        # overrides from before the import, so the next close or Apply saved
        # them over the user.ini just imported (#531). The table takes the
        # imported file instead, as it takes a restored snapshot.
        if imported is not None:
            self._take_replaced_user_ini(imported)
            self._show_loading_progress(tr("import_flow.reload_status"))

    def _confirm_import(self, body: str, one_pc: dict, orders: int) -> "list[str] | None":
        """Ask whether to import a backup, and which groups of what belongs to
        one PC to bring back (#747). None for no import. A backup with neither
        those nor saved orders gets the box it always had."""
        if one_pc or orders:
            from src.gui.import_settings_dialog import ImportSettingsDialog
            dialog = ImportSettingsDialog(body, one_pc, orders, self)
            return dialog.picked() if dialog.exec() else None
        reply = QMessageBox.question(
            self,
            tr("settings_backup.import_confirm_title"),
            body,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return [] if reply == QMessageBox.StandardButton.Yes else None

    def _relaunch_app(self) -> None:
        """Restart Smart Citizen: spawn a detached copy, then close this one.

        Used by Import Settings so the freshly-imported settings are what the
        new process reads at startup. The suppress flag keeps closeEvent
        from autosaving stale in-memory state over the imported files.
        """
        from PyQt6.QtCore import QProcess

        self._suppress_user_ini_autosave = True

        program, args, workdir = self._relaunch_command()
        if not QProcess.startDetached(program, args, workdir):
            logger.error(f"Relaunch failed for {program} {args}")
            QMessageBox.warning(
                self,
                tr("settings_backup.relaunch_failed_title"),
                tr("settings_backup.relaunch_failed_body"),
            )
            # Fall through to close anyway — the user relaunches by hand and
            # still gets the imported state + post-import prompt.
        self.close()

    @staticmethod
    def _relaunch_command() -> tuple[str, list[str], str]:
        """Program, arguments and working folder that start this app again."""
        if getattr(sys, "frozen", False):
            program, args = sys.executable, []
        else:
            program, args = sys.executable, [os.path.abspath(sys.argv[0])]
        return program, args, str(Path(program).resolve().parent)

    def restart_app(self) -> None:
        """Close normally, then start a fresh copy.

        Unlike ``_relaunch_app`` this keeps the usual close: user.ini is
        autosaved and the unapplied-changes prompt still shows. The new copy
        starts only once the close goes through, so cancelling that prompt
        leaves this window open with no second one beside it. Used for
        settings Qt reads only at startup (the font size).
        """
        from PyQt6.QtCore import QProcess

        if not self.close():
            return
        program, args, workdir = self._relaunch_command()
        if not QProcess.startDetached(program, args, workdir):
            logger.error(f"Restart failed for {program} {args}")
            QMessageBox.warning(
                None,
                tr("config.font_size_restart_failed_title"),
                tr("config.font_size_restart_failed_body"),
            )

    def _maybe_prompt_post_import_apply(self) -> None:
        """Offer to regenerate + apply enhancements after importing settings.

        Runs once per import: the flag Import Settings left behind is cleared
        the moment it's read, so declining just leaves the normal manual
        Apply Enhancements path. Reuses the Simple-mode continuation
        (#180) — generate, then apply_to_game — regardless of UI mode.

        Put off while a job runs (#483), with the flag kept, and asked again
        after it: the startup sync just before it can start a global.ini
        extraction, and the pipeline would refuse an Apply Now then. An
        Apply Now answered after a job started under the open question is
        put off the same way, so the choice is never lost.

        It is the start's enhancements question too (#657): the imported
        settings say which categories to build, and Apply Now builds them.
        Its answer stands for _check_enhancements_freshness's for the rest of
        the session, Later as a Skip and Apply Now as a Generate, and that
        check asks nothing while this question is still to come. The string
        load starts just before this question and finished inside its event
        loop, and the check opened its category question on top of it.
        """
        if not AppSettings.get_post_import_apply_pending():
            return
        if self._job_running():
            self._ask_after_the_job(self._maybe_prompt_post_import_apply)
            return
        AppSettings.set_post_import_apply_pending(False)

        if not AppSettings.get_game_install_path():
            QMessageBox.information(
                self,
                tr("settings_backup.post_import_no_install_title"),
                tr("settings_backup.post_import_no_install_body"),
            )
            self._open_tab(self._config_tab_index)
            return

        # Recorded before the box opens (#657): its event loop delivers the
        # startup load, and the check that load runs must ask nothing.
        self._enhancements_prompt_answer = False

        # Named buttons rather than stock Yes/No: "Apply Now" / "Later" says
        # what each choice does without the body having to end in a question,
        # and "Later" reads as a real option rather than a refusal (declining
        # is fine — the Apply Enhancements button does the same thing).
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("settings_backup.post_import_apply_title"))
        box.setText(tr("settings_backup.post_import_apply_body"))
        apply_btn = box.addButton(
            tr("settings_backup.post_import_apply_now_btn"),
            QMessageBox.ButtonRole.AcceptRole,
        )
        box.addButton(
            tr("settings_backup.post_import_apply_later_btn"),
            QMessageBox.ButtonRole.RejectRole,
        )
        box.setDefaultButton(apply_btn)
        box.exec()
        if box.clickedButton() is not apply_btn:
            return

        if self._job_running():
            # One job at a time (#483). The startup sync runs while the
            # question is open and can start an extraction; the pipeline
            # would refuse then and leave the Simple page busy for good.
            # The question comes back once the job is over.
            AppSettings.set_post_import_apply_pending(True)
            self._ask_after_the_job(self._maybe_prompt_post_import_apply)
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
            return
        self._enhancements_prompt_answer = True    # a Generate (#657)
        self._simple_run_active = True
        self._refresh_job_lock()
        self._run_enhancements_pipeline()

    def _handle_import_ini(self):
        """Handle Import INI button: get source, validate, resolve conflicts, merge."""
        from src.parser.ini_parser import parse_ini_file
        import tempfile
        import urllib.request

        # Step 1: Get source path/URL from user
        source = self._get_import_source()
        if not source:
            return

        temp_file = None
        try:
            # Step 2: Resolve to local file
            if source.startswith('http://') or source.startswith('https://'):
                # Auto-convert GitHub web URLs to raw URLs
                if source.startswith('https://github.com/'):
                    source = source.replace('https://github.com/', 'https://raw.githubusercontent.com/')
                    source = source.replace('/blob/', '/')

                self.statusBar().showMessage(tr("status_bar.downloading_ini"))
                try:
                    temp_file = tempfile.NamedTemporaryFile(suffix='.ini', delete=False)
                    temp_file.close()
                    urllib.request.urlretrieve(source, temp_file.name)
                    resolved_path = temp_file.name
                except Exception as e:
                    QMessageBox.critical(
                        self, tr("import_flow.download_error_title"),
                        tr("import_flow.download_error_body", source=source, error=e),
                    )
                    return
            else:
                resolved_path = source
                if not Path(resolved_path).exists():
                    QMessageBox.warning(self, tr("dialogs.file_not_found_title"), tr("dialogs.file_not_found_body", path=resolved_path))
                    return

            # Step 3: Parse imported file
            imported = parse_ini_file(resolved_path)
            if not imported:
                QMessageBox.warning(self, tr("dialogs.empty_file_title"), tr("dialogs.empty_file_body"))
                return

            self._import_override_values(imported)

        except Exception as e:
            logger.exception(f"Import failed: {e}")
            QMessageBox.critical(
                self, tr("import_flow.error_title"), tr("import_flow.error_body", error=e)
            )
        finally:
            if temp_file:
                try:
                    Path(temp_file.name).unlink(missing_ok=True)
                except Exception:
                    pass

    def _import_override_values(self, imported: dict) -> None:
        """Add imported values to user.ini, asking about conflicts (#565).

        Shared by Import INI and Import CSV. A value that is empty or the same
        as the row's Default or Current text is skipped
        (``strings_csv.plan_override_import``), so a full exported global.ini
        or CSV only adds what was really changed, and an enhanced row keeps
        updating after a game patch.
        """
        from PyQt6.QtWidgets import QDialog
        from src.parser.ini_parser import parse_ini_file
        from src.utils.strings_csv import plan_override_import
        from src.utils.user_ini_manager import save_user_ini_dict

        if not self.default_values:
            QMessageBox.warning(
                self, tr("import_flow.no_base_data_title"),
                tr("import_flow.no_base_data_body"),
            )
            return

        # strip_values=False so leading-space favourite prefixes round-trip
        # verbatim (issue #100).
        user_ini_path = AppSettings.get_user_ini_path()
        current_user = (
            parse_ini_file(user_ini_path, strip_values=False) if user_ini_path.exists() else {}
        )
        current_values = {entry.key: entry.original_value for entry in self.entries}
        plan = plan_override_import(imported, self.default_values, current_values, current_user)

        if plan.unknown == len(imported):
            QMessageBox.warning(
                self, tr("import_flow.no_valid_keys_title"),
                tr("import_flow.no_valid_keys_body", count=len(imported)),
            )
            return

        skipped_line = ("\n" + tr("import_flow.unchanged_skipped", count=plan.unchanged)
                        if plan.unchanged else "")
        if not plan.has_work:
            QMessageBox.information(
                self, tr("import_flow.nothing_to_import_title"),
                tr("import_flow.nothing_to_import_body") + skipped_line,
            )
            return

        if not plan.conflicts:
            reply = QMessageBox.question(
                self, tr("import_flow.confirm_title"),
                tr("import_flow.confirm_body", new_count=len(plan.auto_add),
                   excluded_count=plan.unknown) + skipped_line,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                return
            resolutions = {}
        else:
            from src.gui.import_dialog import ImportConflictDialog
            dialog = ImportConflictDialog(plan.conflicts, len(plan.auto_add), plan.unknown, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            resolutions = dialog.get_resolutions()

        final = dict(current_user)
        final.update(plan.auto_add)
        final.update(resolutions)
        save_user_ini_dict(final, user_ini_path)

        # The table takes the values the import changed first, so the reload
        # keeps them rather than an unapplied change to the same key, such as
        # a Reset to Original (#531). A conflict kept as it is (Keep Current)
        # changed nothing, so the table's own change of that key stays.
        changed = {key: value for key, value in {**plan.auto_add, **resolutions}.items()
                   if current_user.get(key) != value}
        for entry in self.entries:
            if entry.key in changed:
                entry.custom_value = changed[entry.key]
        self._show_loading_progress(tr("import_flow.reload_status"))

        QMessageBox.information(
            self, tr("import_flow.complete_title"),
            tr("import_flow.complete_body", added=len(plan.auto_add),
               resolved=len(resolutions), excluded=plan.unknown) + skipped_line,
        )

    def _handle_import_csv(self):
        """More > Import CSV: read Key and Custom Value back from a CSV (#565)."""
        import csv
        from src.utils.strings_csv import CsvColumnsMissing, read_strings_csv

        path, _ = QFileDialog.getOpenFileName(
            self, tr("import_flow.select_csv_file_title"), "", tr("import_flow.csv_file_filter"))
        if not path:
            return
        try:
            imported = read_strings_csv(path)
        except CsvColumnsMissing:
            QMessageBox.warning(
                self, tr("import_flow.csv_columns_missing_title"),
                tr("import_flow.csv_columns_missing_body"),
            )
            return
        except (OSError, csv.Error) as e:
            logger.warning("Import CSV could not read %s: %s", path, e)
            QMessageBox.critical(
                self, tr("import_flow.error_title"), tr("import_flow.error_body", error=e)
            )
            return
        if not imported:
            QMessageBox.warning(self, tr("dialogs.empty_file_title"), tr("dialogs.empty_file_body"))
            return
        try:
            self._import_override_values(imported)
        except Exception as e:
            logger.exception(f"Import failed: {e}")
            QMessageBox.critical(
                self, tr("import_flow.error_title"), tr("import_flow.error_body", error=e)
            )

    def _export_csv(self):
        """More > Export CSV: the rows the table shows, in its order (#565)."""
        from src.utils.strings_csv import CsvRow, default_csv_filename, write_strings_csv

        rows = []
        for entry_idx in self._shown_entry_indices():
            entry = self.entries[entry_idx]
            rows.append(CsvRow(
                key=entry.key,
                category=entry.category,
                default_value=self.default_values.get(entry.key, ""),
                current_value=entry.original_value,
                custom_value=entry.custom_value,
                status=entry.status,
            ))
        if not rows:
            QMessageBox.information(
                self, tr("dialogs.export_csv_title"), tr("dialogs.export_csv_empty_body"))
            return

        downloads_dir = Path.home() / "Downloads"
        if not downloads_dir.exists():
            downloads_dir = Path.home()
        default_path = str(downloads_dir / default_csv_filename(AppSettings.get_active_channel()))
        out_path_str, _ = QFileDialog.getSaveFileName(
            self, tr("dialogs.export_csv_title"), default_path, tr("import_flow.csv_file_filter"))
        if not out_path_str:
            return
        try:
            count = write_strings_csv(out_path_str, rows)
        except OSError as e:
            logger.warning("Export CSV could not write %s: %s", out_path_str, e)
            QMessageBox.critical(
                self, tr("dialogs.export_failed_title"),
                tr("dialogs.export_csv_failed_body", error=e),
            )
            return
        QMessageBox.information(
            self, tr("dialogs.export_complete_title"),
            tr("dialogs.export_csv_done_body", count=count, path=out_path_str),
        )

    def _get_import_source(self) -> str | None:
        """Show dialog to get a file path or URL for import."""
        from PyQt6.QtWidgets import (
            QDialog, QVBoxLayout, QHBoxLayout, QLineEdit,
            QPushButton, QLabel, QDialogButtonBox, QFileDialog
        )

        dialog = QDialog(self)
        dialog.setWindowTitle(tr("import_flow.source_dialog_title"))
        dialog.setMinimumWidth(500)
        layout = QVBoxLayout(dialog)

        layout.addWidget(QLabel(tr("import_flow.source_dialog_label")))

        input_row = QHBoxLayout()
        line_edit = QLineEdit()
        line_edit.setPlaceholderText(tr("import_flow.source_dialog_placeholder"))
        input_row.addWidget(line_edit)

        browse_btn = QPushButton(tr("import_flow.browse_btn"))
        browse_btn.setToolTip(tr("dialogs.browse_ini_tooltip"))
        def browse():
            path, _ = QFileDialog.getOpenFileName(
                dialog, tr("import_flow.select_ini_file_title"), "", tr("import_flow.ini_file_filter"))
            if path:
                line_edit.setText(path)
        browse_btn.clicked.connect(browse)
        input_row.addWidget(browse_btn)
        layout.addLayout(input_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() == QDialog.DialogCode.Accepted and line_edit.text().strip():
            return line_edit.text().strip()
        return None

    @pyqtSlot()
    def restore_backup(self):
        """Restore a backup file as the current global.ini."""
        game_path = AppSettings.get_game_install_path()
        if not game_path:
            QMessageBox.warning(self, tr("dialogs.warning_title"), tr("dialogs.no_game_path"))
            return

        backup_dir = AppSettings.get_backups_dir()

        # Open file dialog to select backup
        backup_file, _ = QFileDialog.getOpenFileName(
            self,
            tr("restore_backup.select_file_title"),
            str(backup_dir),
            tr("restore_backup.file_filter"),
        )

        if not backup_file:
            return

        try:
            import shutil

            target_path = AppSettings.get_global_ini_path()
            backup_file_path = Path(backup_file)

            # Restore the backup. Marked only once the copy succeeded, as Clear
            # Localization marks only after its delete: a failed restore is no
            # revert, so it must not clear the close reminder. The except
            # branch below covers a copy that fails part-way.
            clear_read_only(target_path)
            shutil.copy2(str(backup_file_path), str(target_path))
            self._mark_game_file_changed()

            # Refresh the table from configured sources. The restore writes the
            # game's global.ini (merged output); the editor view is source-backed
            # (base.ini + user.ini + enhancements), so reload from settings rather
            # than parsing the restored output file as if it were a source.
            # The reload's _recompute_owned calls _mark_apply_dirty, which sets
            # the close reminder again. Clear it, as _mark_game_file_changed
            # did: the user picked this file on purpose.
            self.perform_merge_and_reload()
            self._session_has_unapplied_edit = False

            logger.info(f"Restored backup from {backup_file} to {target_path}")
            QMessageBox.information(
                self, tr("dialogs.success_title"),
                tr("restore_backup.success_body", name=backup_file_path.name),
            )
        except Exception as e:
            # The copy may have failed part-way and changed the file, or not
            # touched it at all. Re-check before the dialog: that drops any
            # verdict about the old file (the dialog runs the event loop) and
            # reads what is on disk now.
            self._refresh_apply_dirty_after_reload()
            QMessageBox.critical(
                self, tr("dialogs.error_title"),
                tr("restore_backup.error_body", error=e),
            )
            logger.error(f"Error restoring backup: {e}")

    def _new_side_dock(self, title: str, object_name: str) -> QDockWidget:
        """A panel for either side of the window that the user can close, move
        and float, not docked yet. saveState keeps its place under
        ``object_name``, so never rename one."""
        dock = QDockWidget(title, self)
        dock.setObjectName(object_name)
        dock.setAllowedAreas(
            Qt.DockWidgetArea.RightDockWidgetArea
            | Qt.DockWidgetArea.LeftDockWidgetArea
        )
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        return dock

    @pyqtSlot()
    def _ensure_help_dock(self) -> QDockWidget:
        """Create the side-docked Help panel on first use and return it."""
        if getattr(self, "help_dock", None) is not None:
            return self.help_dock

        dock = self._new_side_dock(tr("toolbar.help_btn"), "helpDock")

        self.help_browser = QTextBrowser(dock)
        self.help_browser.setOpenExternalLinks(True)
        dock.setWidget(self.help_browser)

        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.help_dock = dock

        dock.visibilityChanged.connect(self._on_help_dock_visibility_changed)
        self._render_help_html()
        return dock

    def _on_help_dock_visibility_changed(self, visible: bool):
        """Keep the toolbar Help button's checked state in sync with the dock."""
        if hasattr(self, "help_btn"):
            was_blocked = self.help_btn.blockSignals(True)
            try:
                self.help_btn.setChecked(visible)
            finally:
                self.help_btn.blockSignals(was_blocked)

    # Below this a text dock is too cramped to read a HELP.md paragraph or a
    # wrapped Test Plan item, so opening one at less than this is a bug in
    # itself (#349). Also the trigger point for _widen_dock_for_reading: a
    # dock already wider than this was sized deliberately, so leave it alone.
    _READABLE_DOCK_WIDTH = 380

    def _widen_dock_for_reading(self, dock) -> None:
        """Give a text dock a readable width when it opens too narrow (#349).

        Only ever widens, and only from below _READABLE_DOCK_WIDTH, so a
        width the user dragged (or one restoreState brought back) survives.
        Qt clamps the request to whatever the central widget's minimum
        actually allows, so this can't force the window wider — it just
        stops the dock opening at the sliver Qt defaults to.
        """
        try:
            if dock.width() >= self._READABLE_DOCK_WIDTH:
                return
            # A bit over a third of the window reads well side by side with
            # the table without swallowing it.
            target = max(self._READABLE_DOCK_WIDTH, int(self.width() * 0.36))
            self.resizeDocks([dock], [target], Qt.Orientation.Horizontal)
        except Exception:
            # Cosmetic only — never let a sizing hiccup block the panel.
            logger.debug("Could not widen dock %s", dock.objectName(), exc_info=True)

    # The same for height: Qt opens a dock that joins others on its side at
    # about 167px, a few lines of text. A taller one was sized deliberately.
    _READABLE_DOCK_HEIGHT = 200

    def _share_height_for_reading(self, dock: QDockWidget) -> None:
        """Give the docks on *dock*'s side an equal height when it opens beside
        them too short to read. Heights the user dragged come back with it, so
        those are left alone."""
        if dock.isFloating() or dock.height() >= self._READABLE_DOCK_HEIGHT:
            return
        column = self._docks_beside(dock)
        if len(column) > 1:
            self.resizeDocks(column, [self.height() // len(column)] * len(column),
                             Qt.Orientation.Vertical)

    def _docks_beside(self, dock: QDockWidget) -> list:
        """The docks that show on *dock*'s side of the window, itself too."""
        area = self.dockWidgetArea(dock)
        return [d for d in self.findChildren(QDockWidget) if d.isVisible()
                and not d.isFloating() and self.dockWidgetArea(d) == area]

    def _toggle_text_dock(self, dock: QDockWidget) -> None:
        """Close a text panel that is open, or open it at a readable width."""
        if dock.isVisible():
            dock.hide()
        else:
            dock.show()
            dock.raise_()
            self._widen_dock_for_reading(dock)
            self._share_height_for_reading(dock)

    def show_help(self):
        """Toggle the Help side-panel."""
        self._toggle_text_dock(self._ensure_help_dock())

    def _render_help_html(self):
        """(Re)render the Help panel's HTML using the current palette.

        Mirrors _render_about_html — forces the browser's palette to the app
        palette so its viewport/scrollbar chrome tracks theme swaps, then
        reloads HELP.md (bundled via SmartCitizen.spec). Falls back to a
        short stub if the file is missing so a misconfigured build still
        shows something usable instead of a blank panel.
        """
        if not hasattr(self, "help_browser"):
            return
        from PyQt6.QtWidgets import QApplication
        self.help_browser.setPalette(QApplication.palette())
        try:
            help_path = AppSettings.get_localized_doc_path("HELP.md")
            with open(help_path, "r", encoding="utf-8") as f:
                help_markdown = with_guides_url(
                    f.read(), AppSettings.get_selected_language())
            self.help_browser.setHtml(self.markdown_to_html(help_markdown))
        except Exception as e:
            logger.error(f"Error loading HELP.md: {e}", exc_info=True)
            self.help_browser.setHtml(
                "<h1>Help</h1><p>Help content could not be loaded. "
                "See More > About or the project README for usage details.</p>"
            )

    # ── Side-docked Test Plan (#144) ─────────────────────────────────────────

    def _ensure_test_plan_dock(self) -> QDockWidget:
        """Create the side-docked tester Test Plan on first use and return it."""
        if getattr(self, "test_plan_dock", None) is not None:
            return self.test_plan_dock

        from src.gui.test_plan_panel import TestPlanPanel

        dock = self._new_side_dock(tr("toolbar.menu_test_plan"), "testPlanDock")
        self.test_plan_panel = TestPlanPanel(dock)
        dock.setWidget(self.test_plan_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.test_plan_dock = dock
        return dock

    def show_test_plan(self):
        """Toggle the Test Plan side-panel."""
        self._toggle_text_dock(self._ensure_test_plan_dock())

    # ── The String Editor's editor, popped out ───────────────────────────────

    def _ensure_editor_dock(self) -> QDockWidget:
        """Create the panel the editor pops out to on first use and return it.

        A QDockWidget, so users can keep it in a window of its own, drag it to
        either side of this one, resize it freely, or close it via the
        title-bar X, which puts the editor back in its tab. State persists
        across sessions through saveState/restoreState, which keys docks by
        objectName.
        """
        if getattr(self, "editor_dock", None) is not None:
            return self.editor_dock
        dock = self._new_side_dock(tr("strings_tab.editor_dock_title"), "editorDock")
        holder = QWidget(dock)
        QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
        dock.setWidget(holder)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.editor_dock = dock
        # Once Qt is done with showing or hiding it.
        dock.visibilityChanged.connect(
            lambda _visible: QTimer.singleShot(0, self._place_editor_panel))
        return dock

    def _place_editor_panel(self) -> None:
        """Put the one editor there is where it belongs: in its own panel while
        that is open, otherwise in the tab. Open is not the same as on screen,
        which a minimized window's panels are not."""
        popped_out = not self.editor_dock.isHidden()
        holder = self.editor_dock.widget() if popped_out else self._editor_place
        if self.string_editor.parentWidget() is holder:
            return
        holder.layout().addWidget(self.string_editor)
        self.string_editor.set_popped_out(popped_out)
        self.string_editor.show()
        self._editor_place.setVisible(not popped_out)
        self._inset_strings(beside_editor=not popped_out)

    def pop_out_editor(self) -> None:
        """Give the editor a window of its own, where it stands now or where
        that window last was."""
        dock = self.editor_dock
        if not dock.isFloating():
            place = QRect(self.string_editor.mapToGlobal(QPoint(0, 0)), self.string_editor.size())
            dock.setFloating(True)
            dock.setGeometry(place)
        dock.show()
        self._place_editor_panel()

    def _on_string_split_moved(self, _position: int, _index: int) -> None:
        """The user has dragged the line between the strings and the editor."""
        self._user_string_split = self._string_split.sizes()

    def _save_string_widths(self) -> None:
        """Keep what the user has dragged on the String Editor tab for the next
        start. Only that: what they never touched goes on fitting itself to the
        window. Writing it all the same would freeze whatever this session's
        window width happened to produce, so a user who never touched a column
        would stop getting a layout fitted to their current screen."""
        if self._keep_saved_widths:
            return
        if getattr(self, "_user_resized_columns", False) and hasattr(self, "filter_header"):
            AppSettings.set_string_column_widths(
                [self.filter_header.sectionSize(i)
                 for i in range(self.filter_header.count())]
            )
        if self._user_string_split:
            AppSettings.set_string_editor_split(self._user_string_split)
        if self.string_list.name_width():
            AppSettings.set_string_name_width(self.string_list.name_width())

    # ── Guided tour (coach-marks) ─────────────────────────────────────────────

    def _tutorial_step_wiring(self) -> dict[str, dict]:
        """Map each tutorial step id to its widget-targeting logic.

        Kept in code — not in JSON — because target and pre_action are
        closures over `self`/QWidget references that can't be serialized.
        The user-editable copy (title / description / order / inclusion)
        lives in ``assets/tutorial.json`` and is keyed by these ids.

        Each value is a dict with:
            target:     Callable[[], QWidget | None]
            pre_action: Optional[Callable[[], None]]
            link_url:   optional link shown under the description, its
                        text from the step's ``link_text`` in the JSON
        """
        def _switch_to(tab_index: int):
            def _action():
                if hasattr(self, "tabs"):
                    # A tab a Features switch hides is never shown.
                    self.tabs.setCurrentIndex(
                        tab_index if self.tabs.isTabVisible(tab_index)
                        else self._first_shown_tab())
            return _action

        def _open_section(name: str):
            """The Enhancements tab with one part of its settings in view."""
            def _action():
                _switch_to(enh_tab)()
                self.enhancements_tab.show_section(getattr(self.enhancements_tab, name))
            return _action

        overlay_tab = getattr(self, "_overlay_tab_index", 0)
        enh_tab = getattr(self, "_enhancements_tab_index", 1)
        bp_tab = getattr(self, "_blueprint_tracker_tab_index", 2)
        config_tab = getattr(self, "_config_tab_index", 3)
        strings_tab = getattr(self, "_strings_tab_index", 4)

        def _string_list():
            _switch_to(strings_tab)()
            self._show_list_for_tour()

        def _in_this_window(widget):
            """*widget*, or nothing while it is in a window of its own, where
            the tour does not draw."""
            return widget if widget.window() is self else None

        return {
            "welcome":               {"target": lambda: None,                                                  "pre_action": None},
            "extract":               {"target": lambda: self.config_tab.extract_step_target(),                 "pre_action": _switch_to(config_tab)},
            "edit":                  {"target": lambda: self._string_views,                                    "pre_action": _string_list},
            "filter_row":            {"target": lambda: self.string_filters,                                   "pre_action": _string_list},
            "editor":                {"target": lambda: _in_this_window(self.string_editor),                   "pre_action": _string_list},
            "preview":               {"target": lambda: _in_this_window(self.string_editor.preview),           "pre_action": _string_list},
            "apply":                 {"target": lambda: self.apply_btn,                                        "pre_action": None},
            # The whole bar, whose button is not always Generate Enhancements
            "enhancements":          {"target": lambda: self.enhancements_tab._bar,                            "pre_action": _switch_to(enh_tab)},
            # Enhancements tab section deep-dive
            "enh_categories":        {"target": lambda: self.enhancements_tab._enhancements_group,             "pre_action": _open_section("_enhancements_group")},
            "enh_favorites":         {"target": lambda: self.enhancements_tab._favorites_group,                "pre_action": _open_section("_favorites_group")},
            "enh_mission_labels":    {"target": lambda: self.enhancements_tab.mission_labels_group,            "pre_action": _open_section("mission_labels_group")},
            "enh_tag_builder":       {"target": lambda: self.enhancements_tab._tag_builder_group,              "pre_action": _open_section("_tag_builder_group")},
            "blueprint_tracker":     {"target": lambda: self.blueprint_tracker_tab.tour_target(),              "pre_action": _switch_to(bp_tab)},
            "overlay":               {"target": lambda: self.overlay_tab._start_btn,                           "pre_action": _switch_to(overlay_tab)},
            # Config tab section deep-dive
            "cfg_appearance":        {"target": lambda: self.config_tab._appearance_group,                     "pre_action": _switch_to(config_tab)},
            "cfg_sc_install":        {"target": lambda: self.config_tab._loc_group,                            "pre_action": _switch_to(config_tab)},
            "cfg_data_folder":       {"target": lambda: self.config_tab._data_group,                           "pre_action": _switch_to(config_tab)},
            "cfg_p4k_extraction":    {"target": lambda: self.config_tab._p4k_group,                            "pre_action": _switch_to(config_tab)},
            "cfg_tools":             {"target": lambda: self.config_tab._tools_group,                          "pre_action": _switch_to(config_tab)},
            "cfg_backup":            {"target": lambda: self.config_tab._backup_group,                         "pre_action": _switch_to(config_tab)},
            "cfg_sc_tools":          {"target": lambda: self.config_tab._sc_tools_group,                       "pre_action": _switch_to(config_tab)},
            "help":                  {"target": lambda: self.help_btn,                                         "pre_action": _switch_to(strings_tab)},
            # Karolinger Guides (#602): the footer logo, with a link to
            # Karolinger's video guide in the app's language (4.1.2).
            "guides":                {"target": lambda: self.karolinger_label,                                 "pre_action": None,
                                      "link_url": video_url(AppSettings.get_selected_language())},
        }

    # The tour's steps about a part that a Features switch turns off. A step
    # id that starts with one of the "*" ones counts too.
    _TOUR_FEATURE_STEPS = {
        AppSettings.FEATURE_STRING_EDITOR: ("edit", "filter_row", "editor", "preview"),
        AppSettings.FEATURE_ENHANCEMENTS: ("enhancements", "enh_*"),
        AppSettings.FEATURE_BLUEPRINT_TRACKER: ("blueprint_tracker",),
        AppSettings.FEATURE_OVERLAY: ("overlay",),
    }

    def _tour_step_switched_off(self, step_id: str) -> bool:
        """Whether the tour leaves *step_id* out: it is about a part that a
        Features switch turned off, or it is Apply's while that is hidden."""
        from src.gui.features_box import apply_shown
        features = AppSettings.get_features_on()
        if step_id == "apply":
            return not apply_shown(features)
        for name, steps in self._TOUR_FEATURE_STEPS.items():
            if features[name]:
                continue
            for step in steps:
                if step_id == step or (step.endswith("*") and step_id.startswith(step[:-1])):
                    return True
        return False

    def _build_tutorial_steps(self) -> list[CoachMarkStep]:
        """Assemble the tour by combining ``assets/tutorial.json`` (content)
        with ``_tutorial_step_wiring()`` (targets).

        Order and inclusion are driven by the JSON — reorder or remove entries
        there to change the tour without touching code. Entries whose ``id``
        has no matching wiring are skipped with a warning (so a typo in the
        JSON surfaces in the Log Tab rather than crashing the tour).
        """
        import json

        wiring = self._tutorial_step_wiring()

        try:
            tutorial_path = Path(get_resource_path("assets/tutorial.json"))
            with tutorial_path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"Could not load assets/tutorial.json: {e} — tour disabled")
            return []

        raw_steps = payload.get("steps", [])
        steps: list[CoachMarkStep] = []
        for raw in raw_steps:
            step_id = raw.get("id")
            if not step_id:
                logger.warning(f"Tutorial step missing 'id'; skipped: {raw!r}")
                continue
            if self._tour_step_switched_off(step_id):
                continue        # about a part the Features switches turned off
            w = wiring.get(step_id)
            if w is None:
                logger.warning(
                    f"Tutorial step id {step_id!r} has no wiring entry in "
                    f"_tutorial_step_wiring(); skipped"
                )
                continue
            if not raw.get("title") or not raw.get("description"):
                logger.warning(f"Tutorial step {step_id!r} missing title/description; skipped")
                continue
            # Language overlay (#30): a translation may carry this step's copy
            # under tutorial.<id>.title / .description / .link_text in its
            # ui.json. tr() returns the bare key on a miss, so absent keys keep
            # the English copy from this file (English ui.json has no tutorial
            # section).
            text = {}
            for field in ("title", "description", "link_text"):
                key = f"tutorial.{step_id}.{field}"
                translated = tr(key)
                text[field] = translated if translated != key else raw.get(field, "")
            steps.append(CoachMarkStep(
                target=w["target"],
                title=text["title"],
                description=text["description"],
                pre_action=w.get("pre_action"),
                preferred_side=raw.get("preferred_side", "auto"),
                link_url=w.get("link_url", ""),
                link_text=text["link_text"],
            ))

        return steps

    def _start_tutorial(self) -> None:
        """Launch the guided tour. Safe to call repeatedly; a running tour is ignored."""
        if getattr(self, "_tutorial_tour", None) is not None and self._tutorial_tour.is_running():
            return
        try:
            self._tutorial_tour = TutorialTour(self, self._build_tutorial_steps())
            self._tutorial_tour.finished.connect(self._on_tutorial_finished)
            self._tutorial_tour.start()
        except Exception:
            # Don't let a broken tour strand the deferred startup tasks —
            # users without sources synced / update checks would never see
            # P4K prompts or the new-version notice.
            logger.exception("Tutorial failed to launch; running deferred startup tasks anyway")
            self._tutorial_tour = None
            self._start_post_tutorial_tasks()

    def _on_tutorial_finished(self, completed: bool) -> None:
        """Record either Finish or Skip as "tutorial seen for this version"
        so we don't auto-replay on every install/version bump.

        Prior behavior only persisted on Finish, on the theory that a user
        who hit Skip by accident would still get the tour next launch.
        Community feedback was the opposite: power users who deliberately
        skip get re-prompted on every release, which is more annoying than
        the accidental-skip protection is worth. The Tutorial button on
        the toolbar is always available to replay on demand, so persisting
        Skip costs nothing for the rare accidental case.
        """
        AppSettings.set_tutorial_completed_version(get_base_version())
        self._tutorial_tour = None
        if self._string_view != AppSettings.get_string_view():
            self._change_string_view(AppSettings.get_string_view())     # see _show_list_for_tour
        # Now that the user is past (or has skipped) the tour, fire the
        # deferred startup tasks. Their modal prompts would otherwise pop
        # over the coach-mark overlay and break first-run.
        self._start_post_tutorial_tasks()

    def _start_post_tutorial_tasks(self) -> None:
        """Fire the deferred startup tasks once, app-update check first (#211).

        Held back until the guided tour finishes so its modal prompts (P4K
        extraction, app-update dialog, enhancements pipeline) don't pop over
        the coach-mark overlay during first-run. Idempotent — safe to call
        from multiple paths (no-tutorial branch, tour-finished, tour-skipped).

        The update check gates everything else: source sync (and the P4K /
        DataForge extraction prompts behind it) plus the OneDrive warning wait
        in _continue_startup_after_update_gate until the check resolves. An
        accepted update exits the app to install — starting an extraction that
        exit would interrupt helps nobody.
        """
        if getattr(self, "_post_tutorial_tasks_started", False):
            return
        self._post_tutorial_tasks_started = True
        self._startup_gate_pending = True
        self._run_app_update_check(force_dialog=False)

    def _continue_startup_after_update_gate(self) -> None:
        """Run the gated startup tasks once the update check resolves (#211).

        Called from every terminal outcome of the startup update check: up to
        date, check failed, or update offered but not installed. Guarded by
        the pending flag, so a later manual Config-tab check landing on the
        same handlers can't restart the sequence, and by _close_committed:
        the update box can still be open when the app closes (the tray
        menu's Quit), and nothing may start after that.
        """
        if self._close_committed or not getattr(self, "_startup_gate_pending", False):
            return
        if self._apply_question_open:
            # Not on top of a question the user is reading. Its Yes extracts
            # what startup would ask about. _run_simple_apply comes back here.
            self._after_apply_question = self._continue_startup_after_update_gate
            return
        self._startup_gate_pending = False
        # First, so a DataForge extraction the startup prompts start waits
        # for it rather than sweeping beside it.
        self._sweep_stale_working_folders_at_startup()
        self._maybe_show_whats_new()
        self._start_startup_sync()
        self._start_smart_sync()
        self._report_installer_data_move()
        self._maybe_warn_onedrive_data_dir()
        self._maybe_prompt_post_import_apply()
        self._maybe_auto_scan_blueprints()
        self._start_sco_by_itself()
        self._check_language_translation_at_startup()
        # Safe Citizen (5.0.0) listens to the game telemetry without the overlay.
        self._sync_telemetry_reader()

    def _maybe_show_whats_new(self) -> None:
        """Show this version's release notes once, after an install or update.

        Runs after the update check, so an update taken there shows the new
        version's notes on its own first launch, not this one's. A build with
        no notes bundled shows nothing and records nothing, so the release
        build that has them still shows them.
        """
        # By release, not build: every RC of a release and its final build
        # show the notes once between them.
        current = get_base_version()
        if AppSettings.get_whats_new_seen_version() == current:
            return
        if not self.show_whats_new():
            return
        AppSettings.set_whats_new_seen_version(current)

    def show_whats_new(self) -> bool:
        """Show this version's release notes (More > What's New, and once
        after an install or update). False when no notes are bundled."""
        current = get_base_version()
        notes = bundled_release_notes(current)
        if not notes:
            return False
        banner, notes = split_banner(notes)
        WhatsNewDialog(self, version=current,
                       notes_html=self.markdown_to_html(local_images(notes)),
                       banner=banner).exec()
        return True

    def _maybe_auto_scan_blueprints(self) -> None:
        """Run "Scan Logs for Owned Blueprints" on startup if opted in (#386).

        Reuses the exact channel-queue/worker pipeline the manual "Scan Logs"
        button drives (_start_next_blueprint_scan onward) -- the only
        difference is _bp_scan_silent, which _finish_blueprint_scan_queue
        checks to swap the completion popups for a status bar message. A
        launch is not the place for a modal dialog every single time,
        especially once the owned set is mostly caught up and most runs find
        nothing new.

        Silently does nothing (no warning dialog, unlike the manual scan)
        when the setting is off or there is no LIVE or HOTFIX folder to scan
        yet -- a fresh profile with no game configured shouldn't see an
        install-path warning it never asked for on every launch. Covers the
        same channels as the manual scan (LIVE, plus HOTFIX when present,
        never a test channel) and, like it, ignores the channel selected in
        Config (#446).
        """
        if not AppSettings.get_auto_scan_blueprints_enabled():
            return
        if not AppSettings.get_feature_on(AppSettings.FEATURE_BLUEPRINT_TRACKER):
            return
        if self._bp_log_scan_worker is not None:
            return  # a scan is already running somehow; don't queue a second

        queue = _scan_queue_for_root(AppSettings.get_sc_install_root())
        if not queue:
            logger.info("BP auto-scan: skipped, no LIVE or HOTFIX folder found in the install path")
            return

        self._bp_scan_queue = queue
        self._bp_scan_new_names = set()
        # Always a normal incremental scan -- "Rescan all logs" is a
        # deliberate one-shot the user ticks before a manual click, not
        # something an unattended startup run should ever force.
        self._bp_scan_force_rescan = False
        self._bp_scan_silent = True
        self.blueprint_tracker_tab.set_scan_logs_enabled(False)
        self._start_next_blueprint_scan()

    def _report_installer_data_move(self) -> None:
        """Say what the move Setup asked for did (#455), once.

        A YES on Setup's OneDrive warning moved Smart Citizen's own folders out
        of the OneDrive folder before this window was built
        (``AppSettings.migrate_installer_data_move``). Everything moved: a
        status bar note. Something stayed (a file already in the new folder,
        which was kept, or one that could not be moved): a box naming both
        folders, because the user may want what is left. Nothing to move: the
        log only.
        """
        result, self._installer_data_move = self._installer_data_move, None
        if result is None or (not result.moved and not result.left):
            return
        old, new = os.path.normpath(str(result.old_root)), os.path.normpath(str(result.new_root))
        if result.left:
            QMessageBox.warning(
                self,
                tr("onedrive.installer_move_left_title"),
                tr("onedrive.installer_move_left_body", old=old, new=new,
                   moved=result.moved, left=len(result.left)),
            )
            return
        self.statusBar().showMessage(
            tr("onedrive.installer_move_done", new=new, count=result.moved)
        )

    def _maybe_warn_onedrive_data_dir(self) -> None:
        """Warn once when the data root is inside a OneDrive-managed folder (#172).

        OneDrive can sync and dehydrate/empty files under its tree, which has
        emptied user.ini. The default data root resolves Documents via the shell
        Personal folder, so on a OneDrive-redirected machine the per-user data
        lands inside OneDrive. Offers a one-click move to a local folder and a
        'don't warn again' opt-out.

        Put off while a job runs (#483), and asked again after it: the startup
        sync just before it can start a global.ini extraction, and the move
        would change the data folder under it. A job that starts while the
        box is open puts a Move off the same way, without keeping its
        'don't warn again', so the warning comes back to be answered.
        """
        if AppSettings.get_onedrive_warning_dismissed():
            return
        from src.utils.onedrive import is_onedrive_path, suggest_local_data_dir

        data_dir = AppSettings.get_user_data_dir()
        if not is_onedrive_path(data_dir):
            return
        if self._job_running():
            self._ask_after_the_job(self._maybe_warn_onedrive_data_dir)
            return

        local = suggest_local_data_dir()
        from PyQt6.QtWidgets import QCheckBox

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("onedrive.warning_title"))
        box.setText(tr("onedrive.warning_body", data_dir=data_dir, local=local))
        move_btn = box.addButton(tr("onedrive.move_btn"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("onedrive.keep_here_btn"), QMessageBox.ButtonRole.RejectRole)
        # Made with the box as its parent, so it lives as long as the box.
        # Qt's box keeps only a plain pointer to it, and PyQt6's setCheckBox
        # leaves it with Python, which deleted it as this method returned. The
        # box stays on as the window's hidden child, and a theme change then
        # laid it out again from freed memory (#718).
        dont_warn = QCheckBox(tr("onedrive.dont_warn_again"), box)
        box.setCheckBox(dont_warn)
        box.exec()

        move = box.clickedButton() is move_btn
        if move and self._job_running():
            self._ask_after_the_job(self._maybe_warn_onedrive_data_dir)
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
            return

        if dont_warn.isChecked():
            AppSettings.set_onedrive_warning_dismissed(True)

        if move:
            # Route through the Config tab's validated save + migrate + reload.
            self.config_tab.change_data_dir_to(str(local))

    def _maybe_start_first_run_tutorial(self) -> None:
        """Auto-start the tour on first launch of a version whose tour wasn't seen.

        Matching on version (not a boolean) means we can re-trigger the tour
        in a future release if we add meaningful steps worth showing again.
        Hooked from showEvent so widgets have geometry; a short QTimer delay
        lets the restore-window-state pass finish before we compute spotlight
        rectangles.

        Also responsible for kicking off the deferred startup tasks (source
        sync + app-update check). On a first-run launch the tour starts and
        those tasks are held back until ``_on_tutorial_finished``; otherwise
        they fire here on the next event-loop tick.
        """
        if getattr(self, "_tutorial_first_run_checked", False):
            return
        self._tutorial_first_run_checked = True
        # #180: the guided tour spotlights the tabs and toolbar, which are
        # hidden in Simple mode (the default for new installs). Skip it there —
        # Simple mode is self-explanatory (one button), and the tour is one
        # click away from the toolbar once the user switches to Advanced. Still
        # fire the deferred startup tasks so first-run source sync / update /
        # OneDrive checks aren't lost.
        if AppSettings.get_ui_mode() == AppSettings.UI_MODE_SIMPLE:
            QTimer.singleShot(0, self._start_post_tutorial_tasks)
            return
        if AppSettings.get_tutorial_disabled():
            QTimer.singleShot(0, self._start_post_tutorial_tasks)
            return
        last_seen = AppSettings.get_tutorial_completed_version()
        current = get_base_version()
        if last_seen == current:
            QTimer.singleShot(0, self._start_post_tutorial_tasks)
            return
        QTimer.singleShot(400, self._start_tutorial)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Apply the mode-driven window size once, on first show: Advanced opens
        # maximized, Simple opens compact. Deferred to here (not __init__) so
        # showMaximized/showNormal act on a window that is actually visible —
        # doing it pre-show is unreliable. Guarded so it runs a single time.
        if not getattr(self, "_initial_size_applied", False):
            self._initial_size_applied = True
            # Skipped when restore_window_state() brought back a real saved
            # geometry — the user's own size/position wins over the
            # mode-driven default. Without this guard the default would
            # immediately maximize (Advanced) or shrink (Simple) over it and
            # persisting geometry would have no visible effect.
            if not getattr(self, "_geometry_restored", False):
                self._size_window_for_mode(AppSettings.get_ui_mode())
            if self._tab_to_open is not None:
                self._open_tab(self._tab_to_open)
        self._maybe_start_first_run_tutorial()

    def _default_advanced_windowed_size(self) -> QSize:
        """The windowed size Advanced mode is given before it maximizes --
        a generous fraction of the screen, which then becomes what
        restore-down returns to (see _size_window_for_mode). Advanced's
        content (the full table, many columns) needs real room to be
        usable, unlike Simple's minimal three-button page -- so unlike
        Simple's shrink-to-minimumSizeHint default, this is sized off the
        screen instead of the content's bare minimum."""
        available = self._target_screen().availableGeometry()
        return QSize(int(available.width() * 0.85), int(available.height() * 0.85))

    def _target_screen(self):
        """The screen the window is on, or the primary one before it has one."""
        from PyQt6.QtWidgets import QApplication
        return self.screen() or QApplication.primaryScreen()

    def keyPressEvent(self, event):
        """Handle keyboard shortcuts."""
        if event.key() == Qt.Key.Key_C and event.modifiers() == Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier:
            # Ctrl+Shift+C: Copy filtered rows
            self.copy_filtered_to_clipboard()
        else:
            super().keyPressEvent(event)

    def _update_eye_pulse(self) -> None:
        """Toggle the Osiris eye glow animation to mirror worker activity.

        Polled by `_eye_pulse_monitor` instead of wiring into every worker
        lifecycle slot — polling is cheaper than touching every entrypoint
        and guarantees we can't forget to stop the pulse on an error path.
        When work ends mid-pulse we ease the current opacity down to 0
        instead of snapping it off.
        """
        if self._eye_pulse is None or self._eye_glow is None:
            return
        running = self._has_long_running_worker()
        pulse_on   = self._eye_pulse.state()   == QPropertyAnimation.State.Running
        fadeout_on = self._eye_fadeout.state() == QPropertyAnimation.State.Running

        if running:
            # Starting up or resuming — cancel any in-flight fade-out and
            # rejoin the pulse loop.
            if fadeout_on:
                self._eye_fadeout.stop()
            if not pulse_on:
                self._eye_pulse.start()
        elif pulse_on:
            # Work just ended — stop the loop, then ease from wherever we
            # are right now down to 0. Duration scales with remaining
            # opacity so a near-dark eye fades quickly and a bright one
            # takes the full ~600ms.
            current = self._eye_glow.opacity()
            self._eye_pulse.stop()
            self._eye_fadeout.stop()
            self._eye_fadeout.setStartValue(current)
            self._eye_fadeout.setDuration(int(100 + 500 * current))
            self._eye_fadeout.start()

    def _has_long_running_worker(self) -> bool:
        """True while an extract/generate/load worker is running. Status-bar
        refreshes that would otherwise fall back to 'Ready' are suppressed
        during that window so in-progress messages aren't clobbered mid-run.
        """
        workers = (
            self._enhancements_worker,
            self._forge_worker,
            self._p4k_worker,
            self._loader_worker,
            self._startup_sync_worker,
        )
        return any(w is not None and w.isRunning() for w in workers)

    def _ensure_channel_indicator(self) -> None:
        """Install a permanent right-side status-bar widget showing the active channel.

        Lazily created on first call so it survives statusBar().showMessage()
        churn (transient messages on the left don't displace permanent
        widgets). The label's text is refreshed by :meth:`_refresh_channel_indicator`
        whenever the channel changes.
        """
        if getattr(self, "_channel_indicator", None) is not None:
            return
        from PyQt6.QtWidgets import QLabel as _QLabel
        self._channel_indicator = _QLabel()
        self._channel_indicator.setStyleSheet("font-size: 11px; font-weight: bold; padding: 0 8px;")
        self.statusBar().addPermanentWidget(self._channel_indicator)
        self._refresh_channel_indicator()

    def _ensure_app_version_indicator(self) -> None:
        """Install a permanent status-bar widget for the app version + update state.

        Sits immediately next to the SC version text (added before the
        channel indicator so it lands leftmost in the permanent zone). Text
        starts as plain ``v{version}`` and is suffixed with the check result
        ("up to date" / "update available" / "check failed") once the
        app-update worker reports back. Becomes clickable when an update is
        available — the click opens the release page.
        """
        if getattr(self, "_app_version_indicator", None) is not None:
            return
        from PyQt6.QtWidgets import QLabel as _QLabel
        self._app_version_indicator = _QLabel(f"v{get_version()}")
        self._app_version_indicator.setStyleSheet("font-size: 11px; padding: 0 8px;")
        self._app_version_indicator.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        self._app_version_indicator.mousePressEvent = self._on_version_label_clicked
        self.statusBar().addPermanentWidget(self._app_version_indicator)

    def _refresh_update_indicator_texts(self) -> None:
        """Render the version indicator + Config-tab update status in the
        current UI language from the last update-check state.

        The check slots set ``_update_check_state`` and delegate text here so
        a language switch can re-render via retranslate_ui() — pre-fix the
        labels kept whatever language was active when the check ran (#30).
        """
        label = getattr(self, "_app_version_indicator", None)
        if label is None:
            return
        current = get_version()
        state, version = getattr(self, "_update_check_state", (None, None))
        if state == "available":
            label.setText(tr("status_bar.update_indicator_available", current=current))
            label.setToolTip(tr("status_bar.open_release_page_tooltip", version=version))
            self.config_tab.set_update_status(tr("status_bar.update_available", version=version))
        elif state == "up_to_date":
            label.setText(tr("status_bar.update_indicator_up_to_date", current=current))
            self.config_tab.set_update_status(tr("status_bar.update_up_to_date", version=version))
        elif state == "failed":
            label.setText(tr("status_bar.update_indicator_failed", current=current))
            self.config_tab.set_update_status(tr("status_bar.update_check_failed"))
        else:
            # No check has completed yet — plain version, no status text.
            label.setText(f"v{current}")

    def _refresh_channel_indicator(self) -> None:
        """Update the status-bar channel label to reflect AppSettings.get_active_channel()."""
        if getattr(self, "_channel_indicator", None) is None:
            return
        self._channel_indicator.setText(tr("status_bar.channel_indicator", channel=AppSettings.get_active_channel()))

    def _sync_canonical_source_paths(self, context: str) -> None:
        """Mirror canonical file-backed source paths into QSettings.

        The ``global`` source goes to the selected language's base.ini, as at
        startup (``AppSettings.sync_global_source_path``). It used to go to
        the English base.ini whatever the language, so a channel switch or a
        data-folder change turned the table, and the next Apply, English
        (#502)."""
        AppSettings.sync_global_source_path(context)
        stored = AppSettings.get_source_path(AppSettings.SOURCE_USER)
        canonical = str(AppSettings.get_user_ini_path())
        if stored.startswith(("http://", "https://")):
            return
        if stored != canonical:
            AppSettings.set_source_path(AppSettings.SOURCE_USER, canonical)
            logger.info(
                f"Re-synced {AppSettings.SOURCE_USER} source path {context}: "
                f"{stored or '(unset)'} → {canonical}"
            )

    @pyqtSlot(str)
    def _on_channel_changed(self, channel: str) -> None:
        """Handle a channel switch from the Config tab.

        Re-runs the merge + reload against the new channel's data: the
        path helpers are already channel-aware, so calling
        :meth:`perform_merge_and_reload` picks up the new cache, user.ini,
        and enhancement INIs automatically. Also refreshes the status-bar
        indicator, the Config tab's P4K status dot, and the Enhancements
        tab's DataForge freshness label so the user sees an immediate
        consistent view across the whole UI.
        """
        logger.info(f"MainWindow reacting to channel change → {channel}")

        # Re-point the stored file-path sources at the new channel's folders.
        # The path helpers themselves (get_cache_dir, get_user_ini_path) are
        # already channel-aware and resolve per-call — but the loader reads
        # the stored path from the registry, so we have to mirror the
        # new values into those entries the same way main() does on startup.
        # Skip any source currently set to a URL to preserve custom remote
        # configs.
        self._sync_canonical_source_paths(f"for channel {channel}")

        # A running overlay's live Game.log watch follows the new channel
        # (or stops, off LIVE and HOTFIX) without closing its windows.
        self._stop_sco_log_watcher()
        self._apply_sco_options()
        self._earnings.change_channel()

        self._refresh_channel_indicator()
        self.config_tab._refresh_p4k_status()
        if hasattr(self, "enhancements_tab"):
            # How this channel's DataForge cache stands.
            self.enhancements_tab.refresh_enhancements_status()
            # #273: the Generate Enhancements button's enabled state
            # (_enhancements_dirty) is normally only nudged by discrete UI
            # events (a checkbox toggle, clicking Generate), never
            # recomputed wholesale — left alone here, it kept reflecting
            # whatever it was for the PREVIOUS channel. If that channel
            # ended clean (nothing to do) but the new one genuinely needs
            # (re)generation, the button stayed disabled and clicks did
            # nothing until the user happened to retoggle some checkbox.
            self.enhancements_tab.refresh_enhancements_dirty_state()
            # And for its tags. Tag configs are global but the
            # generated INIs are per-channel; generation now stamps each
            # channel with a fingerprint of the tag config it was built from
            # (.tag_config_stamp), so this does a real check — light the button
            # only when the new channel's stamp is missing or differs from the
            # live Tag Builder config, matching the Generate Enhancements
            # freshness check above rather than always lighting it.
            self.enhancements_tab.refresh_tag_builder_dirty_state()
        if hasattr(self, "blueprint_tracker_tab"):
            # #273 follow-up: and for Apply Owned Tags. The reload's own
            # re-weave keeps the in-memory table right, but the button was
            # left grey ("no changes") after a switch, so the user couldn't
            # force a re-weave for the new channel. Only the button's own
            # click clears this flag, so it survives the reload below.
            #
            # Deliberately NOT given the same real-freshness treatment as
            # Save Tag Changes above: a prior attempt at that (mark_owned_
            # clean() here, matching #296's scan-path fix) made the button
            # stay grey on every switch, which took away the user's ability
            # to force-reapply owned tags on a freshly-switched channel — an
            # affordance they want to keep regardless of whether the reload
            # already did the weave.
            self.blueprint_tracker_tab.mark_owned_dirty()

        # Forget this session's answer to the generate-enhancements question
        # so the category-selection dialog fires again for this channel's
        # (potentially different) set of missing or out-of-date enhancement
        # files. Without this reset, _check_enhancements_freshness would act
        # on the prior channel's answer: an earlier Generate silently runs
        # _run_enhancements_pipeline with the prior session's selections
        # (e.g. after switching to a freshly-extracted PTU where all
        # enhancement INIs are missing, the user sees enhancements regenerate
        # with no confirmation), and an earlier Skip never asks at all.
        # Each channel deserves its own "which enhancements?" prompt.
        self._enhancements_prompt_answer = None

        self._fetch_language_then(lambda: self._extract_or_reload(
            lambda: self._reload_after_channel_switch(channel),
            tr("status_bar.channel_switched_extracting", channel=channel)))

    def _extract_or_reload(self, reload, extracting: str) -> None:
        """What a channel switch and a data-folder change go on with once the
        selected language's file is seen to (#757).

        If the channel has never been extracted, base.ini won't exist and
        perform_merge_and_reload() would fail silently with an empty result.
        So this runs the freshness prompt the startup path uses, "Extract
        from Data.p4k now?" when base.ini is missing or stale. An extraction
        that started reloads by itself when it finishes, with *extracting*
        in the status bar meanwhile. Otherwise *reload* does."""
        if self._check_p4k_freshness(if_unfinished=reload):
            self.statusBar().showMessage(extracting)
            return
        reload()

    def _reload_after_channel_switch(self, channel: str) -> None:
        """The rest of a channel switch, once no global.ini extraction is
        pending (none was needed, it was declined, or it stopped or failed)."""
        # Check whether the channel's DataForge cache is stale relative to
        # its p4k and offer to re-extract if so (background — doesn't block
        # reload).
        self._maybe_prompt_dataforge_refresh()

        self.statusBar().showMessage(tr("status_bar.channel_switched_reloading", channel=channel))
        self.perform_merge_and_reload()

    def retranslate_ui(self) -> None:
        """Re-apply tr() to every text-bearing widget after a language switch."""
        self.setWindowTitle(tr("window.title", version=get_version()))
        self.title_label.setText(tr("branding.title"))
        self.tagline_label.setText(tr("branding.tagline"))
        # The tray icon's menu, and its tooltip, the window title just set.
        self._tray.retranslate_ui()

        # Tab bar
        self.tabs.setTabText(self._overlay_tab_index, tr("tabs.overlay"))
        self.tabs.setTabText(self._safe_citizen_tab_index, tr("tabs.safe_citizen"))
        self.tabs.setTabText(self._citizen_guard_tab_index, tr("tabs.citizen_guard"))
        self.tabs.setTabText(self._enhancements_tab_index, tr("tabs.enhancements"))
        self.tabs.setTabText(self._blueprint_tracker_tab_index, tr("tabs.blueprint_tracker"))
        self.tabs.setTabText(self._config_tab_index, tr("tabs.config"))
        self.tabs.setTabText(self._strings_tab_index, tr("tabs.string_editor"))
        self.tabs.setTabText(self._log_tab_index, tr("tabs.log"))

        # Toolbar buttons
        self.apply_btn.setText(tr("toolbar.apply_btn"))
        self._set_apply_btn_dirty(self._apply_dirty)
        self.video_btn.setText(tr("toolbar.video_btn"))
        self.video_btn.setToolTip(tr("toolbar.video_tooltip"))
        self.help_btn.setText(tr("toolbar.help_btn"))
        self.help_btn.setToolTip(tr("toolbar.help_tooltip"))
        self.tutorial_btn.setText(tr("toolbar.tutorial_btn"))
        self.tutorial_btn.setToolTip(tr("toolbar.tutorial_tooltip"))
        self._sync_sco_btn_text()
        self.sco_btn.setToolTip(tr("toolbar.sco_tooltip"))
        self.more_btn.setText(tr("toolbar.more_btn"))
        self.more_btn.setToolTip(tr("toolbar.more_tooltip"))

        # More-menu actions
        self._action_restore_backup.setText(tr("toolbar.restore_backup_btn"))
        self._action_restore_backup.setToolTip(tr("toolbar.restore_backup_tooltip"))
        self._action_clear_loc.setText(tr("toolbar.menu_clear_localization"))
        self._action_clear_cache.setText(tr("toolbar.menu_clear_cache"))
        self._action_import_ini.setText(tr("toolbar.menu_import_ini"))
        self._action_export_ini.setText(tr("toolbar.menu_export_ini"))
        self._action_import_csv.setText(tr("toolbar.menu_import_csv"))
        self._action_import_csv.setToolTip(tr("toolbar.import_csv_tooltip"))
        self._action_export_csv.setText(tr("toolbar.menu_export_csv"))
        self._action_export_csv.setToolTip(tr("toolbar.export_csv_tooltip"))
        self._action_open_loc_dir.setText(tr("toolbar.open_loc_dir_btn"))
        self._action_test_plan.setText(tr("toolbar.menu_test_plan"))
        self._action_test_plan.setToolTip(tr("toolbar.test_plan_tooltip"))
        self._action_switch_to_simple.setText(tr("toolbar.menu_switch_to_simple"))
        self._action_switch_to_simple.setToolTip(tr("toolbar.switch_to_simple_tooltip"))
        self._action_reset_proportions.setText(tr("toolbar.menu_reset_window_proportions"))
        self._action_reset_proportions.setToolTip(
            tr("toolbar.reset_window_proportions_tooltip")
        )
        self._action_whats_new.setText(tr("dialogs.whats_new_title"))
        self._action_whats_new.setToolTip(tr("toolbar.whats_new_tooltip"))
        for name, action in self._document_actions.items():
            action.setText(tr(f"tabs.{name}"))

        # Footer
        self.osiris_button.setToolTip(tr("toolbar.osiris_github_tooltip"))
        self.feedback_label.setToolTip(tr("toolbar.feedback_tooltip"))
        self.karolinger_label.setToolTip(tr("toolbar.karolinger_tooltip"))
        self.subreddit_link.retranslate(
            tr("toolbar.subreddit_tagline"), tr("toolbar.subreddit_tooltip"))

        # Simple-mode page (#180)
        self.simple_page.retranslate_ui()
        # Column header labels changed length, so their content hints did too.
        self._invalidate_section_size_hints()

        # The String Editor's filters and the line above its strings
        self.string_filters.retranslate_ui()
        self._retranslate_string_line()

        # Table column headers and filter placeholder text
        new_column_names = [
            tr("strings_tab.col_category"),
            tr("strings_tab.col_key"),
            tr("strings_tab.col_default_value"),
            tr("strings_tab.col_current_value"),
            tr("strings_tab.col_star"),
            tr("strings_tab.col_order"),
            tr("strings_tab.col_custom_value"),
            tr("strings_tab.col_status"),
            tr("strings_tab.col_owned"),
        ]
        self.filter_header.update_column_names(new_column_names)
        self._model.retranslate()

        self._list_model.retranslate()
        self.string_list.fit_columns(self._string_categories())
        self._show_string_count()
        self.string_editor.retranslate_ui()
        self._show_editing()        # its preview was made before the switch
        self.editor_dock.setWindowTitle(tr("strings_tab.editor_dock_title"))

        # Side-docked Test Plan (built lazily on first use — skip if never opened)
        if getattr(self, "test_plan_dock", None) is not None:
            self.test_plan_dock.setWindowTitle(tr("toolbar.menu_test_plan"))
            self.test_plan_panel.retranslate_ui()

        # Footer donation fallback text (only set when the image asset failed
        # to load — leave pixmap-backed buttons alone).
        if self.feedback_label.pixmap() is None or self.feedback_label.pixmap().isNull():
            self.feedback_label.setText(tr("toolbar.feedback_fallback_text"))
        if self.karolinger_label.pixmap() is None or self.karolinger_label.pixmap().isNull():
            self.karolinger_label.setText(tr("toolbar.karolinger_fallback_text"))
        if self.paypal_button.pixmap() is None or self.paypal_button.pixmap().isNull():
            self.paypal_button.setText(tr("toolbar.paypal_fallback_text"))

        # Cascade to child tabs
        self.config_tab.retranslate_ui()
        self.enhancements_tab.retranslate_ui()
        self.blueprint_tracker_tab.retranslate_ui()
        self.overlay_tab.retranslate_ui()
        self.safe_citizen_tab.retranslate_ui()
        self.citizen_guard_tab.retranslate_ui()
        if self._sco_overlay is not None:
            from src.gui.sco_overlay import DrawerSize
            self._sco_overlay.drawer.retranslate_ui()
            self._apply_sco_drawer_size(DrawerSize.saved())     # as narrow as it gets now

        # The Help, About, FAQ and Legal panels — loaded from a per-language
        # doc file (get_localized_doc_path) but only rendered at creation time
        # and on theme swap (refresh_action_buttons), never on a language
        # switch. Without this, switching language mid-session left them
        # showing whatever language was active at startup until the app was
        # restarted (#314 for About, FAQ and Legal, #540 for the Help panel,
        # which was missed when those were fixed). A panel's title is set only
        # when it is built, so each is set again here.
        self._render_document_browsers()
        if getattr(self, "help_dock", None) is not None:
            self.help_dock.setWindowTitle(tr("toolbar.help_btn"))
        for name, dock in self._document_docks.items():
            dock.setWindowTitle(tr(f"tabs.{name}"))

        # Status-bar version indicator + Config-tab update status hold the
        # last update-check result; re-render them in the new language
        # (after the cascade so this write wins).
        self._refresh_update_indicator_texts()
        self._refresh_channel_indicator()
        self.log_tab.retranslate_ui()

    @pyqtSlot(str)
    def _on_language_changed(self, language: str) -> None:
        """Handle a language switch from the Config tab."""
        if self._loader_worker is not None and self._loader_worker.isRunning():
            logger.info("Language switch: cancelling in-flight FileLoaderWorker")
            try:
                self._loader_worker.finished.disconnect(self._on_loading_finished)
                self._loader_worker.error.disconnect(self._on_loading_error)
            except (TypeError, RuntimeError):
                pass
            self._loader_worker.quit()
            self._loader_worker.wait(5000)
            self._loader_worker = None
            if self._loading_progress is not None:
                self._loading_progress.close()
                self._loading_progress = None
        from src.utils import i18n
        i18n.set_language(language)
        logger.info(f"MainWindow reacting to language change → {language}")
        self.retranslate_ui()
        self.statusBar().showMessage(tr("dialogs.language_changed_status", language=language))
        # #363: both freshness buttons are per-language — enhancement INIs
        # live in the language's own dir (get_enhancements_dir) and the tag
        # config stamp sits beside them — but neither was recomputed here, so
        # a switch left them showing the *previous* language's verdict. That
        # is the same fault #273/#292 fixed for a channel switch, which
        # _on_channel_changed handles with this identical pair of calls;
        # language switching had simply never been wired up to match.
        if hasattr(self, "enhancements_tab"):
            self.enhancements_tab.refresh_enhancements_dirty_state()
            self.enhancements_tab.refresh_tag_builder_dirty_state()
        # Point the `global` base source at this language's base.ini (English
        # = the P4K extraction; other languages = a downloaded global.ini),
        # downloading it first if needed, then reload. See #30.
        self._apply_language_base_source(language)

    def _apply_language_base_source(self, language: str) -> None:
        """Repoint the `global` merge source at *language*'s base.ini, then
        reload. English uses the local P4K base.ini. Other languages use a
        per-language source; if one is mapped we fetch it (a URL is
        downloaded, freshness-checked; a local path is copied — see #367),
        otherwise we fall back to any cached copy or to English.
        """
        english_base = AppSettings.get_base_ini_path(AppSettings.DEFAULT_LANGUAGE)

        if language == AppSettings.DEFAULT_LANGUAGE:
            AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(english_base))
            # English honors its stamp on a switch like every other
            # language: a re-extraction made while another language was
            # selected regenerated only that language, so English can be
            # left on an older build. With no English base.ini there is
            # nothing to generate against, so it just loads.
            if english_base.exists():
                self._reload_with_language_enhancements(language)
            else:
                self._show_loading_progress(tr("dialogs.merging_sources"))
            return

        dest = AppSettings.get_base_ini_path(language)
        source = AppSettings.get_language_base_url(language)

        if not source:
            # No source mapped for this language. Use a cached copy if we have
            # one, otherwise fall back to the English base so the table still
            # loads.
            if dest.exists():
                AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(dest))
                self._reload_with_language_enhancements(language)
            else:
                logger.warning(f"No base.ini source mapped for {language!r}; using English base.")
                AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(english_base))
                self.statusBar().showMessage(
                    tr("dialogs.language_no_url", language=language)
                )
                self._show_loading_progress(tr("dialogs.merging_sources"))
            return

        # Have a source — fetch it (download if a URL, copy if a local path)
        # on a worker, then repoint.
        dialog = self._language_fetch_dialog(language, source)
        self._lang_dl_worker = LanguageBaseDownloadWorker(source, dest)
        self._refresh_job_lock()
        self._lang_dl_worker.finished.connect(
            lambda ok, lang=language, d=dest, dlg=dialog: self._on_language_base_ready(lang, d, dlg, ok)
        )
        self._lang_dl_worker.start()

    def _language_fetch_dialog(self, language: str, source: str) -> AnimatedProgressDialog:
        is_url = source.startswith(("http://", "https://"))
        return AnimatedProgressDialog(
            tr("dialogs.language_downloading" if is_url else "dialogs.language_copying",
               language=language),
            parent=self, title=tr("dialogs.app_title"),
        )

    def _language_file_missing(self) -> bool:
        """Whether the selected language has no base.ini of its own yet for
        the channel and the data folder in use. English's comes from
        Data.p4k, which _base_ini_to_extract looks after."""
        language = AppSettings.get_selected_language()
        return (language != AppSettings.DEFAULT_LANGUAGE
                and not AppSettings.get_base_ini_leaf(language).exists())

    def _fetch_language_then(self, go_on) -> None:
        """Call *go_on*, once the selected language's file is fetched where
        there is none (#757). Without it the table turned English on a channel
        the language was never downloaded for, until the next start."""
        if not (self._language_file_missing()
                and self._fetch_language_first(go_on, needed=False)):
            go_on()

    def _fetch_language_first(self, go_on, needed: bool = True) -> bool:
        """Fetch the selected language's base.ini, which is missing here
        (_language_file_missing), and call *go_on* after it (#757). A language
        switch fetches it for the channel in use alone, and a start for the
        one it starts on.

        *needed* is for a run. Generation reads that file, so without it the
        run ends here, in one box, and not in "base.ini not found" after the
        whole DataForge extraction. With it the strings load before *go_on*,
        as after _extract_base_ini_first. A channel switch and a data-folder
        change go on either way, in English where the file cannot be had.

        The waiting is a job (_after_base_ini), and the fetch is startup's
        check, which may be running already. Returns True if it waits."""
        if self._close_committed:
            return False
        language = AppSettings.get_selected_language()
        source = AppSettings.get_language_base_url(language)
        if not source:
            if needed:
                self._end_run_without_language("status_bar.enhancement_generation_failed")
                self._warn_about_language("dialogs.language_no_url", language)
            return False
        if self._lang_check_worker is None:
            self._start_language_check(language, source)
        self._after_base_ini, self._language_needed = go_on, needed
        self._language_progress = self._language_fetch_dialog(language, source)
        self._language_progress.set_close_guard(self._stop_waiting_for_language)
        self._refresh_job_lock()
        return True

    def _end_language_wait(self):
        """Close its dialog and let go of the lock. Returns what waited, or
        None when an error has ended that run meanwhile."""
        self._language_progress.close()
        self._language_progress = None
        go_on, self._after_base_ini = self._after_base_ini, None
        self._refresh_job_lock()
        return go_on

    def _stop_waiting_for_language(self) -> bool:
        """Esc or the title-bar X on the dialog of _fetch_language_first. A run
        ends, and a switch goes on in English. The download itself cannot be
        stopped, so it goes on as startup's check does, and the table gets the
        file once it is there. Always lets the dialog close."""
        go_on = self._end_language_wait()
        if self._language_needed:
            self._end_run_without_language("status_bar.enhancement_generation_stopped")
        elif go_on is not None:
            # It has questions of its own, so not until this dialog has gone.
            QTimer.singleShot(0, go_on)
        return True

    def _end_run_without_language(self, status: str) -> None:
        """End a run that needs the language's file, with Generate lit for
        another try and *status* in the status bar."""
        self._end_dataforge_run()
        self.enhancements_tab.set_operation_idle(success=False)
        self.statusBar().showMessage(tr(status))

    def _warn_about_language(self, key: str, language: str) -> None:
        QMessageBox.warning(self, tr("dialogs.app_title"), tr(key, language=language))

    def _go_on_after_language(self, language: str, go_on) -> None:
        """The fetch that *go_on* waited for is over."""
        if self._language_file_missing():
            if self._language_needed:
                self._end_run_without_language("status_bar.enhancement_generation_failed")
            self._warn_about_language("dialogs.language_download_failed", language)
            if not self._language_needed and not self._close_committed:
                go_on()
            return
        AppSettings.sync_global_source_path(f"for {language}")
        if self._language_needed:
            self._after_base_ini = go_on
            self._refresh_job_lock()
            self._show_loading_progress(tr("dialogs.merging_sources"))
        else:
            go_on()

    def _start_language_check(self, language: str, source: str) -> None:
        """Fetch *language*'s base.ini in the background, for the channel in
        use. _on_language_translation_checked takes it from there."""
        dest = AppSettings.get_base_ini_leaf(language)
        worker = LanguageBaseDownloadWorker(source, dest)
        worker.finished.connect(
            lambda ok, w=worker, lang=language, d=dest:
            self._on_language_translation_checked(w, lang, d, ok)
        )
        self._lang_check_worker = worker
        logger.info(f"Checking for a newer {language!r} translation")
        worker.start()

    def _check_language_translation_at_startup(self) -> None:
        """Fetch the selected language's community translation again, once a
        start, in the background (#579).

        A language switch downloads it, but nothing else did, so after a game
        patch the table kept the old translation until the user switched
        language and back. Only a URL source is checked: the request is
        conditional, so an unchanged file costs one round trip and changes
        nothing. A file the user mapped by hand (Map Language File) is left
        alone, as it only changes when they change it. A new file is acted
        on in _on_language_translation_checked."""
        language = AppSettings.get_selected_language()
        if language == AppSettings.DEFAULT_LANGUAGE or self._close_committed:
            return
        if self._lang_check_worker is not None or self._lang_dl_worker is not None:
            return
        source = AppSettings.get_language_base_url(language)
        if not source.startswith(("http://", "https://")):
            return
        self._start_language_check(language, source)

    @_ends_its_run_on_an_error
    def _on_language_translation_checked(self, worker, language: str, dest, ok: bool) -> None:
        """A new translation makes the language's enhancements out of date
        (their descriptions are its text), so its stamp is emptied and the
        reload goes through _reload_with_language_enhancements, as a language
        switch does: it generates them again first when there is a DataForge
        cache. Put off while a load, a job, a Simple run or a modal box is
        going (_ask_after_the_job), and dropped when the language changed
        meanwhile, since that switch fetched its own. So is one for a channel
        or a data folder the user has left (#757): it put that channel's
        strings on the new one. Its set is out of date all the same.

        What waits for the file (_fetch_language_first) goes on from here, and
        has it fetched for the channel in use after a check for another one. A
        file that is missing and could not be had is told about, since English
        takes its place."""
        if worker is not self._lang_check_worker:
            return
        worker.quit()
        worker.wait()
        self._lang_check_worker = None
        if self._close_committed:
            return

        def in_use() -> bool:
            return (AppSettings.get_selected_language() == language
                    and AppSettings.get_base_ini_leaf(language) == Path(dest))

        changed = ok and worker.changed and Path(dest).exists()
        if changed and AppSettings.get_selected_language() == language:
            AppSettings.invalidate_enhancements_stamp(Path(dest).parent)

        if self._language_progress is not None:
            if self._language_file_missing() and not in_use():
                selected = AppSettings.get_selected_language()
                self._start_language_check(selected, AppSettings.get_language_base_url(selected))
                return
            go_on = self._end_language_wait()
            if go_on is not None:
                self._go_on_after_language(AppSettings.get_selected_language(), go_on)
                return

        if not ok:
            def say_so():
                if in_use() and self._language_file_missing():
                    self._warn_about_language("dialogs.language_download_failed", language)

            if in_use() and self._language_file_missing():
                self._ask_after_the_job(say_so)
                QTimer.singleShot(0, self._flush_asks_after_the_job)
            return
        if not changed or not in_use():
            return
        logger.info(f"A newer {language!r} translation was downloaded; reloading with it")
        if hasattr(self, "enhancements_tab"):
            self.enhancements_tab.refresh_enhancements_dirty_state()

        def reload_with_it():
            if self._close_committed or not in_use():
                return
            if self._loader_worker is not None or self._job_running() or self._simple_run_active:
                self._ask_after_the_job(reload_with_it)
                return
            AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(dest))
            self.statusBar().showMessage(tr("dialogs.language_updated_status", language=language))
            self._reload_with_language_enhancements(language)

        self._ask_after_the_job(reload_with_it)
        QTimer.singleShot(0, self._flush_asks_after_the_job)

    def _on_language_base_ready(self, language: str, dest, dialog, ok: bool) -> None:
        """Finish a language switch once its base.ini fetch (download or
        local copy) settled."""
        if dialog is not None:
            dialog.close()
        if self._lang_dl_worker is not None:
            self._lang_dl_worker.quit()
            self._lang_dl_worker.wait()
            self._lang_dl_worker = None
            self._refresh_job_lock()

        if dest.exists():
            # Fetched fresh, or a usable cached copy is already present.
            AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(dest))
            self._reload_with_language_enhancements(language)
        else:
            # Fetch failed and nothing cached — fall back to English so the
            # app stays usable, and tell the user.
            logger.warning(f"{language!r} base.ini unavailable; falling back to English base.")
            AppSettings.set_source_path(
                AppSettings.SOURCE_GLOBAL,
                str(AppSettings.get_base_ini_path(AppSettings.DEFAULT_LANGUAGE)),
            )
            self._warn_about_language("dialogs.language_download_failed", language)
            self._show_loading_progress(tr("dialogs.merging_sources"))

    def _language_enhancements_fresh(self, language: str) -> bool:
        """True if *language*'s enhancement files are present and were built
        against the current DataForge extraction
        (AppSettings.enhancements_built_from_current_dataforge, the same test
        as the startup check). A set whose last run was cut off or failed has
        an empty stamp, so it reads as stale.

        Stale (or absent) means the generator must re-run before the reload so
        the table shows this language's prose with up-to-date English stat
        blocks. With no enhancement categories enabled there is nothing to
        generate, so the answer is trivially fresh.
        """
        enabled = AppSettings.get_enabled_enhancement_categories()
        if not enabled:
            return True
        if not AppSettings.enhancements_built_from_current_dataforge(language):
            return False
        enh_dir = AppSettings.get_enhancements_dir(language)
        for label in enabled:
            filename = AppSettings.ENHANCEMENTS_FILES.get(label)
            if filename and not (enh_dir / filename).exists():
                return False
        return True

    def _reload_with_language_enhancements(self, language: str) -> None:
        """Reload after a language switch, regenerating that language's
        enhancements first when they are missing or stale.

        Fresh (or nothing to generate) → reload straight away. Stale and a
        DataForge cache is present → run the generator for this language; its
        finished handler triggers the reload, and a run that fails reloads
        too (_after_unfinished_generation), so the table shows the language
        picked with the stats it has. A generation that cannot start (one is
        already running) reloads straight away as well (degraded): nothing
        else would reload this switch. Stale but no DataForge cache → reload
        the language prose alone (degraded, no stat blocks) since stats can't
        be generated without an extraction.
        """
        def reload_language():
            self._show_loading_progress(tr("dialogs.merging_sources"))

        if self._language_enhancements_fresh(language):
            reload_language()
            return
        if self._p4k_worker is not None or self._forge_worker is not None:
            # An extraction is rewriting what generation reads (#483). The
            # language selector is locked while it runs, so this is the net:
            # load the prose now. A DataForge run's own generation reads the
            # selected language when it starts, so it generates this one.
            logger.info(f"An extraction is running; loading {language!r} with the "
                        "enhancements it has")
            reload_language()
            return

        from src.utils.pak_extractor import DATAFORGE_RECORDS_SUBPATH
        # Only reads, so it creates no cache folder (#494).
        records = AppSettings.get_dataforge_cache_leaf() / DATAFORGE_RECORDS_SUBPATH
        if not records.exists():
            logger.warning(
                f"{language!r} enhancements are stale/missing but no DataForge "
                "cache is present; loading language prose without stat overlays."
            )
            reload_language()
            return

        logger.info(f"Regenerating enhancements for {language!r} against its base.ini")
        # Cleared at launch, as _run_enhancements_pipeline does (#292). The
        # switch lit Generate for the stale set (_on_language_changed), so a
        # run that then succeeds would leave it red over a current set. A
        # failure relights it. When a generation is already running and the
        # start is refused, that run's end re-reads the set from disk
        # (set_operation_idle), so the button is right then too.
        self.enhancements_tab.mark_enhancements_clean()
        if self._run_enhancements_generation(language=language,
                                             if_unfinished=reload_language):
            self.statusBar().showMessage(
                tr("dialogs.language_generating_enhancements", language=language)
            )
            return
        if self._close_committed:
            return  # closing (#471): nothing new may start
        logger.info(
            f"A generation is already running; loading {language!r} with the "
            "enhancements it has"
        )
        reload_language()

    @pyqtSlot(str)
    def _on_data_dir_changed(self, data_dir: str) -> None:
        """Reload the app against a newly selected Smart Citizen data folder."""
        logger.info(f"MainWindow reacting to data folder change → {data_dir}")

        AppSettings.ensure_user_ini_file()
        self._sync_canonical_source_paths(f"for data folder {data_dir}")
        self.config_tab._refresh_p4k_status()
        if hasattr(self, "enhancements_tab"):
            # As for a channel switch: the new folder has a set of its own,
            # with what it was generated with.
            self.enhancements_tab.refresh_enhancements_status()
            self.enhancements_tab.refresh_enhancements_dirty_state()
            self.enhancements_tab.refresh_tag_builder_dirty_state()

        self._enhancements_prompt_answer = None

        self._fetch_language_then(lambda: self._extract_or_reload(
            lambda: self._reload_after_data_dir_change(data_dir),
            tr("status_bar.data_folder_changed_extracting", data_dir=data_dir)))

    def _reload_after_data_dir_change(self, data_dir: str) -> None:
        """The rest of a data-folder change, once no global.ini extraction is
        pending (none was needed, it was declined, or it stopped or failed)."""
        self._maybe_prompt_dataforge_refresh()
        self.statusBar().showMessage(
            tr("status_bar.data_folder_changed_reloading", data_dir=data_dir)
        )
        self.perform_merge_and_reload()

    @pyqtSlot(str)
    def _on_cache_dir_changed(self, new_cache_leaf: str) -> None:
        """Kick off a DataForge re-extraction against the new cache location.

        Config tab handles the user prompt + persists the override + queues
        the old cache for cleanup (via ``PENDING_CACHE_CLEANUP``). Our job is
        just to trigger the re-extract; ``_on_dataforge_extract_finished``
        drains the cleanup queue on success.
        """
        logger.info(f"MainWindow reacting to cache folder change → {new_cache_leaf}")
        self.statusBar().showMessage(
            tr("status_bar.cache_folder_changed")
        )
        self._run_dataforge_extraction()

    def _cleanup_pending_old_cache(self) -> None:
        """Remove the orphaned old cache directory queued by the Config tab.

        Called from ``_on_dataforge_extract_finished`` after a successful
        re-extract. No-op when nothing is queued. A queued folder that is,
        holds or sits inside a cache in use, or that cannot be compared with
        one, is never deleted, only dropped from the queue (#486). Failure
        to delete is logged but doesn't surface as an error — the user can
        always remove the orphan manually, and partial cleanup is preferable
        to blocking the post-extract reload flow.

        A folder that is not in use also has the working folders a crash or
        a kill left beside it swept, in the background, whether it is still
        there or not (#522).
        """
        queued = AppSettings.get_pending_cache_cleanup()
        if not queued:
            return
        old_path = Path(queued)
        # Clear the setting first — even if rmtree fails partway, we don't
        # want to retry it on every subsequent extraction and stomp on a
        # half-deleted tree.
        AppSettings.set_pending_cache_cleanup(None)
        # #486: a cache-folder change that failed and was then switched back
        # leaves the cache in use queued, and the delete would take it.
        try:
            in_use = _cache_folder_overlapping(old_path)
        except (OSError, ValueError) as e:
            # Non-strict realpath still raises on an error it does not
            # expect. Keep what could not be checked rather than risk the
            # cache in use, and don't stop the post-extract flow.
            logger.warning(
                f"Skipped the queued cache cleanup of {old_path}: could not "
                f"compare it with the DataForge cache in use ({e}). Delete it "
                "manually if it is an old cache you no longer need."
            )
            return
        if in_use is not None:
            logger.info(
                f"Skipped the queued cache cleanup of {old_path}: it is, holds "
                f"or sits inside the DataForge cache in use at {in_use}"
            )
            return
        # A working folder a crash or a kill left beside the old cache folder
        # (#522: with the old cache set aside in it, it lives on
        # while enhancements are generated). The extractions sweep only
        # beside the cache folder in use, so nothing else ever would.
        self._sweep_working_folders_in_background(old_path.parent)
        if not old_path.exists():
            logger.info(f"Queued cache cleanup target already absent: {old_path}")
            return
        try:
            # robust_rmtree (not a raw shutil.rmtree) so this survives both
            # transient Windows locks and a deep old cache path past the
            # 260-char MAX_PATH (long-path-wraps internally — see
            # win_paths.win_long_path).
            from src.utils.pak_extractor import robust_rmtree
            robust_rmtree(old_path)
            logger.info(f"Removed old DataForge cache at {old_path}")
        except Exception as e:
            logger.warning(
                f"Could not remove old DataForge cache at {old_path}: {e}. "
                "Delete it manually if you want to reclaim the disk space."
            )

    def _update_status_bar(self):
        """Compose sync status from all configured sources plus entry counts and game version.

        Shows per-source sync status in hierarchy order, then entry count, override count, and game version.
        Example: "Global: 4.7.0-LIVE ✓  |  Contracts: ✓  |  Ships: ✓  |  82,934 entries | 5 overrides | SC v4.7.176"
        """
        # Build status message from all configured sources in hierarchy order
        hierarchy = AppSettings.get_merge_hierarchy()
        parts = []

        for source_name in hierarchy:
            if source_name in self._source_status:
                parts.append(self._source_status[source_name])

        # Add entry and override counts if data is loaded
        if self.entries:
            modified_count = sum(1 for e in self.entries if e.status in ("Modified", "New"))
            entry_info = tr("status_bar.entry_count", count=f"{len(self.entries):,}")
            if modified_count:
                entry_info += tr("status_bar.override_count_suffix", count=modified_count)
            parts.append(entry_info)

        # Add game version + channel suffix. Reading build_manifest.id goes
        # through get_game_install_path(), which is channel-aware post-0.9.3
        # — so when the user switches channels this already re-reads from
        # the new channel's manifest file. We tag the version with the
        # channel name (e.g. "SC v4.7.176-PTU") so the status bar version
        # is unambiguous even before the right-side channel indicator lands
        # in the user's eye.
        game_version = AppSettings.get_game_version()
        active_channel = AppSettings.get_active_channel()
        if game_version:
            version_parts = game_version.split(".")
            short_version = ".".join(version_parts[:3]) if len(version_parts) >= 3 else game_version
            parts.append(f"SC v{short_version}-{active_channel}")
        elif AppSettings.get_channel_install_path():
            # Channel selected but no manifest (folder missing / not installed);
            # surface the channel name so the user can see which one is active
            # and why the version's blank.
            parts.append(tr("status_bar.manifest_missing", channel=active_channel))

        if parts:
            self.statusBar().showMessage("  |  ".join(parts))
        elif not self._has_long_running_worker():
            # Don't overwrite a progress message with "Ready" while a worker
            # is still running — the user reads the empty state as "done".
            self.statusBar().showMessage(tr("progress.ready"))

    def _set_source_status(self, source_name: str, status: str) -> None:
        """Set sync status for a specific source and update status bar.

        Args:
            source_name: Name of the source (e.g., "global", "contracts")
            status: Status string to display (e.g., "Global: 4.7.0-LIVE ✓")
        """
        self._source_status[source_name] = status
        self._update_status_bar()

    def _start_startup_sync(self):
        """Start async sync of all enabled remote sources, then load files when done.

        If no remote sources need syncing, skip directly to loading.
        """
        # Check if any sources actually need syncing (remote URL + auto-update enabled)
        has_remote_sync = any(
            AppSettings.is_source_enabled(name)
            and AppSettings.get_source_auto_update(name)
            and AppSettings.get_source_path(name).startswith("http")
            for name in AppSettings.AVAILABLE_SOURCES
        )

        if not has_remote_sync:
            # Nothing to sync — go straight to loading
            self._on_startup_sync_finished()
            return

        self.statusBar().showMessage(tr("status_bar.starting_up"))
        self._startup_progress = AnimatedProgressDialog(
            tr("progress.syncing_sources"), parent=self, title=tr("progress.starting_up_title")
        )
        self._startup_sync_worker = StartupSyncWorker()
        self._startup_sync_worker.source_starting.connect(self._on_startup_source_starting)
        self._startup_sync_worker.source_synced.connect(self._on_startup_source_synced)
        self._startup_sync_worker.source_error.connect(self._on_startup_source_error)
        self._startup_sync_worker.finished.connect(self._on_startup_sync_finished)
        self._startup_sync_worker.start()

    @pyqtSlot(str)
    def _on_startup_source_starting(self, source_name: str):
        self.statusBar().showMessage(tr("status_bar.syncing_source", source_name=source_name))
        if self._startup_progress is not None:
            self._startup_progress.setLabelText(tr("status_bar.syncing_source", source_name=source_name))

    @pyqtSlot(str, bool)
    def _on_startup_source_synced(self, source_name: str, updated: bool):
        action = "updated" if updated else "up to date"
        logger.info(f"Startup sync: {source_name} {action}")
        label = tr("status_bar.source_updated") if updated else "✓"
        self._set_source_status(source_name, f"{source_name.title()}: {label}")

    @pyqtSlot(str, str)
    def _on_startup_source_error(self, source_name: str, message: str):
        logger.warning(f"Startup sync error ({source_name}): {message}")
        self._set_source_status(source_name, f"{source_name.title()}: ⚠ {tr('status_bar.source_offline')}")

    @pyqtSlot()
    def _on_startup_sync_finished(self):
        """Sync complete — clean up worker, check p4k freshness, then load sources."""
        if self._startup_sync_worker:
            self._startup_sync_worker.quit()
            self._startup_sync_worker.wait()
            self._startup_sync_worker = None

        # Close the startup progress dialog before any modal prompts (P4K, enhancements)
        if self._startup_progress is not None:
            self._startup_progress.close()
            self._startup_progress = None

        # If there's no SC path and no cached base.ini, guide the user
        # to the Config tab rather than loading (which would just error).
        base_ini = AppSettings.get_cache_dir() / "base.ini"
        if not base_ini.exists() and not AppSettings.get_sc_install_root():
            QMessageBox.information(
                self,
                tr("extract.path_required_title"),
                tr("extract.path_required_body"),
            )
            # Switch to Config tab so the user lands in the right place.
            self._open_tab(self._config_tab_index)
            return

        # Prompt user to extract from p4k if base.ini is missing or outdated.
        # If P4K extraction was started, don't load files yet: the P4K
        # extraction finished handler will do the loading, or carry on as
        # below if the run stops or fails (#471).
        if self._check_p4k_freshness(if_unfinished=self._finish_startup_load):
            return
        self._finish_startup_load()

    def _finish_startup_load(self) -> None:
        """Startup's last step, once no global.ini extraction is pending."""
        # User declined the extraction prompt (or it didn't fire, e.g. unp4k
        # missing, or the extraction stopped or failed) and there's still no
        # cached base.ini. Loading sources now would just fail with "file
        # not found" — skip it instead of surfacing error popups for a state
        # the user just chose to leave.
        if not (AppSettings.get_cache_dir() / "base.ini").exists():
            self.statusBar().showMessage(tr("status_bar.no_strings_loaded"))
            return

        # Base.ini is fine. Separately check the DataForge XML cache, which
        # has its own freshness stamp (`.p4k_mtime`) and can be stale even
        # when base.ini is current — e.g. the last DataForge extract was
        # against an older Data.p4k, or the user patched the game since.
        # Prompt but don't defer file loading: stale DataForge only affects
        # enhancement regeneration, not the base strings in the table.
        self._maybe_prompt_dataforge_refresh()

        # Don't check enhancements during startup - defer until after file loading completes
        # to avoid concurrent I/O contention between file loader and enhancements generator
        self._check_enhancements_after_loading = True

        if self._after_base_ini is not None and self._loader_worker is not None:
            return  # a run that waits for the strings is loading them already

        # Show progress dialog during file loading
        self._show_loading_progress()

    def _check_p4k_freshness(self, if_unfinished=None) -> bool:
        """Prompt to extract from Data.p4k if base.ini is missing or outdated.

        *if_unfinished* is what the caller does when the extraction is
        declined. A caller that leaves its reload to the extraction passes
        it, and the finished slot runs it if the run stops or fails (#471),
        so the strings still load (or the new channel's do).

        Returns:
            True if P4K extraction was started (caller should defer file loading),
            or is running already: a click on Apply Enhancements, Generate or
            Extract can come before startup gets here, and a Yes to the
            question would be refused then.
            False if no extraction is needed or user declined.
        """
        if self._p4k_worker is not None:
            self._after_unfinished_p4k_extraction = if_unfinished
            return True
        if self._after_base_ini is not None:
            return False  # a run loads its strings: it has just seen to base.ini

        self._base_ini_kept_for = None
        found = _base_ini_to_extract()
        if found is None:
            return False

        if found == _BASE_INI_MISSING:
            msg = tr("extract.p4k_prompt_base_missing")
        else:
            msg = tr("extract.p4k_prompt_p4k_newer")

        reply = QMessageBox.question(
            self, tr("extract.p4k_prompt_title"), msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            if not self._run_p4k_extraction():
                return False  # one is already running (#471): carry on as if declined
            self._after_unfinished_p4k_extraction = if_unfinished
            return True
        try:
            self._base_ini_kept_for = AppSettings.get_p4k_path().stat().st_size
        except OSError:
            pass    # gone meanwhile: nothing to extract from either
        return False

    def _maybe_prompt_dataforge_refresh(self) -> None:
        """Prompt to re-extract DataForge if its cache is stale vs. Data.p4k.

        Called once base.ini is current: by startup, a channel switch and a
        data-folder change when no global.ini extraction was needed or it
        was declined, stopped or failed, and by ``_on_p4k_extract_finished``
        after one of them had it extracted successfully (#478).
        A stale DataForge cache doesn't block the base-string workflow — the
        table loads fine — but it means the next enhancements regeneration
        will run against old entity data, so stats/missions/blueprints will
        drift from what the current game build actually ships. Users who
        notice the passive ``DataForge: cache outdated`` label on the
        Enhancements tab want to act on it; surfacing a Yes/No dialog on
        startup consolidates the prompt into the same flow as the base.ini
        prompt above.

        Silent no-op when the cache is fresh, when unp4k or Data.p4k is
        missing (no signal to act on), when a DataForge or enhancements
        worker is already running (don't stack prompts), when a run waits for
        base.ini (it extracts an outdated cache itself), or when the cache
        has neither a stamp file nor extracted content yet (that's the "never
        extracted" case — the existing ``_check_enhancements_freshness``
        prompt handles it via a category-selection dialog after the first
        load). Content with no stamp is an extraction cut off between the
        wipe and the stamps (a crash, or a close that outlasted its wait,
        #471): that cache is unusable, so it gets this prompt too rather than
        passing for "never extracted" while the old enhancement INIs keep
        ``_check_enhancements_freshness`` quiet.

        Does NOT defer file loading — unlike the base.ini case, loading
        the table doesn't depend on DataForge. The extract runs in the
        background and chains into enhancements generation on completion.
        """
        from src.utils.pak_extractor import (
            DATAFORGE_LIBS_SUBPATH, P4K_MTIME_STAMP, dataforge_cache_is_fresh,
        )

        if (self._forge_worker is not None or self._enhancements_worker is not None
                or self._after_base_ini is not None or self._close_committed):
            return
        p4k_path = AppSettings.get_p4k_path()
        unp4k_exe = AppSettings.get_unp4k_exe_path()
        unforge_exe = AppSettings.get_unforge_exe_path()
        if not p4k_path.exists() or not unp4k_exe.exists() or not unforge_exe.exists():
            return
        # Only reads, so it creates no cache folder (#494).
        forge_dir = AppSettings.get_dataforge_cache_leaf()
        if (not (forge_dir / P4K_MTIME_STAMP).exists()
                and not (forge_dir / DATAFORGE_LIBS_SUBPATH).exists()):
            # Never extracted — handled later by _check_enhancements_freshness,
            # which shows a richer category-selection dialog.
            return
        if dataforge_cache_is_fresh(p4k_path, forge_dir):
            return

        reply = QMessageBox.question(
            self, tr("extract.dataforge_outdated_title"),
            tr("extract.dataforge_outdated_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._run_dataforge_extraction()

    @staticmethod
    def _out_of_date_build_key() -> str:
        """The current DataForge build key when the selected language's
        enhancements were not built from it and the DataForge cache is fresh,
        else ''.

        Fresh only: an outdated cache is the dataforge_outdated question's
        (_maybe_prompt_dataforge_refresh), so this one stays quiet rather than
        stack on a declined one. That gate also keeps it quiet for a cut-off
        extraction (key ``mtime:...``) and a cache never extracted (key
        ``unknown``). The gate is freshness, never "the folder exists". It
        reads the cache folder without creating it (#494); the OSError catch
        covers a cache folder override on a drive that is offline.
        """
        from src.utils.pak_extractor import dataforge_cache_is_fresh
        try:
            if AppSettings.enhancements_built_from_current_dataforge():
                return ""
            forge_dir = AppSettings.get_dataforge_cache_leaf()
            if not dataforge_cache_is_fresh(AppSettings.get_p4k_path(), forge_dir):
                return ""
            return AppSettings.get_dataforge_build_key(forge_dir)
        except OSError as e:
            logger.warning(f"Could not check whether enhancements are out of date: {e}")
            return ""

    def _check_enhancements_freshness(self):
        """If enabled enhancement files are missing or out of date, prompt to
        generate them.

        Shows a category selection dialog on startup. If called again after P4K
        extraction and we already prompted, runs generation with saved selections.

        Both paths below are per-language (#363). base.ini and the generated
        INIs live under cache/lang/{language} for everything except English,
        which alone collapses onto the channel root, so reading the root here
        answered for English no matter which language was selected: a user on
        German with English generated was never prompted to generate the
        German set that did not exist.

        Out of date means every enabled file is there but the selected
        language's ``.dataforge_stamp`` does not match the current DataForge
        build: its last generation was cut off or failed (the worker empties
        the stamp before the generator runs and writes it after), or it was
        made from older game data. Only a fresh DataForge cache asks this (see
        _out_of_date_build_key), and the dialog then says "out of date"
        instead of counting missing categories. Either way the enabled
        categories leave out any the Enhancements tab has unticked and not
        saved (#532).

        The answer holds for the rest of the session (_enhancements_prompt_
        answer, reset on a channel or data-folder change): Skip is never
        turned into a run by a later call, such as the one after a global.ini
        extraction, and the question comes back at the next start until the
        set is generated. It is recorded before the dialog opens, because the
        dialog's event loop can deliver another load whose call must start
        nothing.

        After Import Settings the post-import question
        (_maybe_prompt_post_import_apply) is the start's question instead
        (#657): the imported settings say which categories to build, and it
        offers to build them. Nothing is asked while Import Settings' flag is
        set, so while that question is still to come (a box before it at
        startup, a job that put it off, or the session an import with Restart
        Later was made in), and its answer is the session's answer.
        """
        if self._close_committed:
            return  # closing (#471): nothing new may start
        if not AppSettings.get_base_ini_path().exists():
            return
        if self._job_running():
            # One job at a time (#483): its Generate would be refused. A
            # global.ini extraction's reload asks again when it ends.
            return
        if AppSettings.get_post_import_apply_pending():
            # The post-import question is still to come and asks about the
            # imported set (#657).
            return

        # Only check enabled categories, less any the Enhancements tab has
        # unticked and not saved (#532). The question ticks what it offers,
        # so its Generate built a category the user had just unticked. Left
        # out, the run's own save turns it off with its files.
        enh_dir = AppSettings.get_enhancements_dir()
        unticked = self.enhancements_tab.pending_unticked_file_keys()
        enabled = {key for key in AppSettings.get_enabled_enhancement_categories()
                   if key not in unticked}
        missing = [key for key in enabled
                   if not (enh_dir / AppSettings.ENHANCEMENTS_FILES[key]).exists()]
        stale_key = self._out_of_date_build_key() if enabled and not missing else ""
        if not missing and not stale_key:
            return

        p4k_path = AppSettings.get_p4k_path()
        if not p4k_path.exists():
            return

        if self._enhancements_prompt_answer is not None:
            # Asked this session. Generate runs again with the saved
            # selections after a later global.ini extraction; Skip holds.
            if self._enhancements_prompt_answer:
                self._run_enhancements_pipeline()
            return

        if stale_key:
            logger.info(
                f"Enhancements were not generated from DataForge build {stale_key}: "
                "asking whether to generate them"
            )
        # Recorded before the dialog opens. Its event loop can deliver another
        # load, and a nested call must start nothing.
        self._enhancements_prompt_answer = False
        selected = self._show_enhancement_category_dialog(
            missing or sorted(enabled), out_of_date=bool(stale_key))
        self._enhancements_prompt_answer = bool(selected)
        if selected:
            self._run_enhancements_pipeline()

    def _show_enhancement_category_dialog(self, file_keys: list[str],
                                          out_of_date: bool = False) -> set[str] | None:
        """Show a dialog letting the user select which enhancement categories to generate.

        Args:
            file_keys: The enabled file keys to offer: the missing ones, or
                every enabled one when the set is out of date, less any
                category the Enhancements tab has unticked and not saved.
            out_of_date: The set is out of date rather than missing files.
                The body then says so, with no count, and the offered
                categories are ticked without the "(missing)" suffix.

        Returns:
            Set of selected category keys, or None if user clicked Skip.
        """
        from PyQt6.QtWidgets import (
            QDialog, QVBoxLayout, QLabel, QCheckBox,
            QPushButton, QHBoxLayout
        )

        # Collapse the offered file list down to the set of category checkboxes
        # the user will actually see. The dialog is category-shaped, not
        # file-shaped — reporting the file count here confuses users because a
        # single category (e.g. ship_items) maps to multiple files.
        offered_file_keys = set(file_keys)
        offered_checkbox_keys = set()
        for checkbox_key, category_file_keys in AppSettings.ENHANCEMENT_CATEGORY_FILES.items():
            if any(fk in offered_file_keys for fk in category_file_keys):
                offered_checkbox_keys.add(checkbox_key)

        dialog = QDialog(self)
        dialog.setWindowTitle(tr("extract.generate_dialog_title"))
        dialog.setMinimumWidth(400)
        layout = QVBoxLayout(dialog)

        if out_of_date:
            # No count and no noun: the noun keys say "missing" in several
            # languages.
            body = tr("extract.outdated_categories_body")
        else:
            n = len(offered_checkbox_keys)
            noun = tr("extract.category_singular") if n == 1 else tr("extract.category_plural")
            body = tr("extract.missing_categories_body", count=n, noun=noun)
        layout.addWidget(QLabel(body))

        layout.addSpacing(8)

        checkboxes: dict[str, QCheckBox] = {}
        for key, label in AppSettings.ENHANCEMENT_LABELS.items():
            cb = QCheckBox(label)
            if key in offered_checkbox_keys:
                cb.setChecked(True)
                if not out_of_date:
                    cb.setText(tr("extract.missing_category_label", label=label))
            else:
                cb.setChecked(False)
            checkboxes[key] = cb
            layout.addWidget(cb)

        layout.addSpacing(8)

        info = QLabel(tr("extract.dataforge_auto_extract_note"))
        info.setProperty("role", "secondary")
        info.setStyleSheet("font-size: 11px;")
        info.setWordWrap(True)
        layout.addWidget(info)

        layout.addSpacing(8)

        button_row = QHBoxLayout()
        generate_btn = QPushButton(tr("extract.generate_btn"))
        generate_btn.setDefault(True)
        generate_btn.setToolTip(tr("dialogs.generate_now_tooltip"))
        skip_btn = QPushButton(tr("extract.skip_btn"))
        skip_btn.setToolTip(tr("dialogs.skip_generate_tooltip"))

        generate_btn.clicked.connect(dialog.accept)
        skip_btn.clicked.connect(dialog.reject)

        button_row.addStretch()
        button_row.addWidget(skip_btn)
        button_row.addWidget(generate_btn)
        layout.addLayout(button_row)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            # Only save state for the offered categories — don't touch the
            # persisted state of categories that already have their files.
            # Unticking an offered one disables it.
            for key, cb in checkboxes.items():
                if key in offered_checkbox_keys:
                    AppSettings.set_enhancement_category_enabled(key, cb.isChecked())
            # Refresh the offered checkboxes on the Enhancements tab to match.
            # A tick pending on another category stays (#532), and the
            # generation that follows saves it.
            self.enhancements_tab.revert_category_checkboxes(offered_checkbox_keys)
            self.enhancements_tab.refresh_enhancements_status()
            return AppSettings.get_enabled_enhancement_categories()

        return None

    def _show_loading_progress(self, message: str = "Loading localization strings...") -> None:
        """Show an animated progress dialog while loading files in a worker thread.

        Uses FileLoaderWorker to load files asynchronously so the progress dialog
        can animate properly. Shares the same progress dialog implementation as P4K extraction.

        Args:
            message: Status message to display in the progress dialog
        """
        # Guard against overlapping loads — clean up any prior worker first
        if self._loader_worker is not None:
            logger.warning("Previous FileLoaderWorker still exists — cleaning up before starting new load")
            try:
                self._loader_worker.finished.disconnect(self._on_loading_finished)
                self._loader_worker.error.disconnect(self._on_loading_error)
            except (TypeError, RuntimeError):
                pass  # signals already disconnected
            if self._loader_worker.isRunning():
                self._loader_worker.quit()
                self._loader_worker.wait(5000)  # 5s timeout to avoid deadlock
            self._loader_worker = None
        if self._loading_progress is not None:
            self._loading_progress.close()
            self._loading_progress = None

        # Load sources in background worker thread. It also reads the other
        # languages' item names for the Owned set's rename (#569), reusing
        # the tables already read this session.
        self._loader_worker = FileLoaderWorker(language_tables=self._language_name_tables)

        # Create reusable animated progress dialog
        self._loading_progress = AnimatedProgressDialog(message, parent=self, title="Loading")

        # Connect worker signals to progress dialog label updates
        self._loader_worker.finished.connect(self._on_loading_finished)
        self._loader_worker.error.connect(self._on_loading_error)
        self._loader_worker.progress.connect(self._loading_progress.setLabelText)
        self._loader_worker.progress_pct.connect(self._loading_progress.set_progress)
        self._loader_worker.start()

    @pyqtSlot(list, dict, list, object, object)
    @timed
    @_ends_its_run_on_an_error
    def _on_loading_finished(
        self, entries: list, default_values: dict, sort_keys: list,
        language_tables: "dict | None" = None, unread_user_ini=None,
    ):
        """Handle file loading completion.

        Args:
            entries: Merged StringEntry list.
            default_values: Global source key→value dict (for the Default Value column).
            sort_keys: Pre-computed grouped sort keys (one per entry).
            language_tables: The other languages' item name tables the worker
                read (#569), or None to keep the window's.
            unread_user_ini: The user.ini the worker could not read, with
                Windows' reason, or None (#700).
        """
        # Close modal progress dialog and clean up worker FIRST so the modal
        # event loop exits before heavy synchronous UI work.
        if self._loading_progress is not None:
            self._loading_progress.close()
            self._loading_progress = None
        if self._loader_worker is not None:
            self._loader_worker.quit()
            self._loader_worker.wait()
            self._loader_worker = None

        clean_entries = _drop_none_entries(entries)
        # The worker built sort_keys with one key per original entry. If any
        # entry was dropped it no longer lines up, so let the model recompute it.
        model_sort_keys = sort_keys if len(clean_entries) == len(entries) else None
        entries = clean_entries

        # Preserve in-memory edits the user hasn't Applied yet — Generate
        # Enhancements (and other reload paths) hit this slot with freshly
        # loaded entries whose custom_value comes only from user.ini, so
        # any un-saved edits would be silently dropped without this.
        pending_edits = self._snapshot_pending_user_edits()
        pending_edits = self._record_reloaded_overrides(entries, pending_edits, unread_user_ini)
        restored = self._restore_pending_user_edits(entries, pending_edits, default_values or {})
        if restored:
            logger.info(f"Restored {restored} in-memory user edits not yet persisted to user.ini")

        self.default_values = default_values
        self.entries = entries
        if not entries and default_values is not None:
            # Sources were configured but produced no entries — most likely the
            # base.ini hasn't been extracted yet (fresh install) or source files
            # are missing on disk. Surface this so the user isn't left with a
            # silently blank table and no indication of why.
            logger.warning("Load completed with 0 entries — source files may be missing; try extracting from Data.p4k")
            self.statusBar().showMessage(tr("status_bar.no_strings_loaded"))

        # Push data into the model — the view renders only visible rows, so this is instant
        self._model.set_data_source(
            self.entries,
            self.default_values,
            AppSettings.get_favorite_prefix(),
            sort_keys=model_sort_keys,
        )
        self._show_loaded_strings()
        if language_tables is not None:
            # Before the rebuild, whose Owned-set repair renames through them.
            self._language_name_tables = language_tables
        self._rebuild_blueprint_metadata()  # #157 follow-up: filter data
        self._recompute_owned()  # #157: weave [Owned] tags + populate Owned stars
        if self._reload_follows_clean_apply:
            # This reload only refreshes state that was just applied cleanly,
            # but _recompute_owned marks every reload dirty. Undo that before
            # control returns to the event loop, so the button never paints
            # red while the background check below re-confirms it.
            self._reload_follows_clean_apply = False
            self._set_apply_btn_dirty(False)

        # Update status bar with entry counts and per-source status
        self._update_status_bar()

        # If enhancements check was deferred during startup, do it now (after file loading completes)
        # This avoids concurrent I/O contention between file loader and enhancements generator
        check = self._check_enhancements_after_loading
        self._check_enhancements_after_loading = False
        if self._after_base_ini is not None and not self._waits_for_a_file():
            # The run that waited for these strings goes on, and generates
            # what the check would ask about. Unlocked first: its generation
            # saves the category ticks, which the lock keeps from being saved.
            go_on, self._after_base_ini = self._after_base_ini, None
            self._refresh_job_lock()
            self._going_on_after_base_ini = True
            try:
                go_on()
            finally:
                self._going_on_after_base_ini = False
        elif check and self._apply_question_open:
            # Not on top of that question. After a Yes there is a run, and
            # nothing to ask. Startup, if it waits there, asks this itself.
            if self._after_apply_question is None:
                self._after_apply_question = self._check_enhancements_freshness
        elif check:
            self._check_enhancements_freshness()

        self._refresh_apply_dirty_after_reload()

        # From here on, dirty-marking reflects a real in-session change —
        # see _mark_apply_dirty / _session_has_unapplied_edit.
        self._initial_load_done = True
        self._queue_deferred_starter_report()  # #416: last but one, see its docstring
        self._queue_asks_after_the_job()  # #483: last too, the same reason

    def _waits_for_a_file(self) -> bool:
        """Whether _after_base_ini waits for global.ini or the language's file.
        A load that ends meanwhile is not the one it goes on after."""
        return self._p4k_worker is not None or self._language_progress is not None

    @pyqtSlot(str)
    def _on_loading_error(self, error_msg: str):
        """Handle file loading error."""
        self._reload_follows_clean_apply = False  # the reload it was waiting for failed
        self._loading_progress.close()
        self._loading_progress = None
        if self._after_base_ini is not None and not self._waits_for_a_file():
            # A run waited for these strings: with none there is nothing to
            # apply, so it ends here.
            self._after_base_ini = None
            self._end_simple_run()
        QMessageBox.critical(self, tr("dialogs.error_title"), tr("dialogs.failed_to_load_sources", error=error_msg))
        if self._loader_worker:
            self._loader_worker.quit()
            self._loader_worker.wait()
            self._loader_worker = None

    def _run_simple_apply(self):
        """Simple-mode one-button flow (#180): generate enhancements, then apply.

        Reuses the existing async pipeline (extract → generate) and the
        existing ``apply_to_game`` (backup / validate / rollback). Sets a flag
        so ``_on_enhancements_generation_finished`` continues into the apply
        once generation completes; this adds one continuation, not a parallel
        pipeline.
        """
        if self._job_running():
            return  # already running (the page shows busy meanwhile, #483)

        # Applying needs the game folder, but Config (where it's set) is hidden
        # in Simple mode — so guide the user to Advanced rather than no-op.
        if not AppSettings.get_game_install_path():
            QMessageBox.information(
                self, tr("simple_mode.set_game_folder_title"),
                tr("simple_mode.set_game_folder_body"),
            )
            self._open_tab(self._config_tab_index)
            return

        self._apply_question_open = True
        try:
            reply = QMessageBox.question(
                self, tr("simple_mode.apply_enhancements_confirm_title"),
                tr("simple_mode.apply_enhancements_confirm_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
        finally:
            self._apply_question_open = False
        try:
            if reply == QMessageBox.StandardButton.Yes:
                self._simple_run_active = True
                self._refresh_job_lock()
                self._run_enhancements_pipeline()
        finally:
            startup, self._after_apply_question = self._after_apply_question, None
            if startup is not None:
                startup()

    def _generate_blueprint_list(self) -> None:
        """Generate Enhancements on the Blueprint Tracker, shown while it has no
        list (4.0.1): the Enhancements tab's own, with what the list is made
        of ticked there, the missions and their Blueprints line. Without
        either the run would end on the same empty tab."""
        tab = self.enhancements_tab
        for box in (tab._enhancements_checkboxes["missions"],
                    tab._mission_field_checkboxes["blueprints"]):
            box.setChecked(True)
        tab._on_generate_enhancements_clicked()

    @_ends_its_run_on_an_error
    def _run_enhancements_pipeline(self):
        """Entry point for every Generate Enhancements trigger — manual
        click, the simple-mode run button, and the
        automated freshness check — so it's the single place those clear the
        button's dirty flag (#292). Only the click handler used to clear it,
        which left the button stuck red after a successful *automated* run
        since that path calls straight in here. A language switch's own
        regeneration skips this pipeline and clears it itself
        (_reload_with_language_enhancements). Extract global.ini when there
        is no base.ini yet or an outdated one, fetch the selected language's
        file when there is none, load the strings when there are none,
        extract DataForge if needed, then generate enhancements.
        Returns whether a run started."""
        if self._job_running():
            # One job at a time (#483). Generate is
            # greyed out during a DataForge run or a generation; this says why
            # if a click still arrives (Generate while a global.ini extraction
            # is stopping).
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
            return False

        if self._extract_base_ini_first(self._run_enhancements_pipeline):
            return True
        if self._language_file_missing():
            return self._fetch_language_first(self._run_enhancements_pipeline)
        if self._load_strings_first(self._run_enhancements_pipeline):
            return True

        self.enhancements_tab.mark_enhancements_clean()

        from src.utils.pak_extractor import dataforge_cache_is_fresh
        # Only reads (#494): a cache folder that is not there is not fresh,
        # and the extraction below is what creates it.
        forge_dir = AppSettings.get_dataforge_cache_leaf()
        p4k_path  = AppSettings.get_p4k_path()

        if dataforge_cache_is_fresh(p4k_path, forge_dir):
            return self._run_enhancements_generation()
        return self._run_dataforge_extraction()

    def _extract_base_ini_first(self, go_on) -> bool:
        """Extract global.ini for a run that needs base.ini and finds none, or
        finds one from before a game patch.

        Generation reads base.ini, and a DataForge extraction ends in one. On
        a brand new start Apply Enhancements can be clicked before startup has
        asked to extract it, and a No to that question or Clear Cache leaves
        none either: the run then went through the whole DataForge extraction
        only to fail with "base.ini not found". Right after a game patch the
        same click put the strings from before it into the game. *go_on* is
        called once the extracted strings have loaded (_on_loading_finished),
        since Apply has nothing to write without them. An extraction that is
        stopped or fails ends the run (_on_p4k_extract_finished).

        After a No to startup's question about an outdated base.ini the run
        uses the one there is, as it always has, until the next patch
        (_base_ini_kept_for).

        Returns True if the extraction started. With no Data.p4k to extract
        from, or a data folder that is gone, it does not, and the run goes on
        and says so as before. Nor does it for a run that goes on after one:
        a base.ini that still reads as outdated is not extracted twice.
        """
        if self._going_on_after_base_ini:
            return False
        try:
            found = _base_ini_to_extract()
            if found is None:
                return False
            if (found == _BASE_INI_OUTDATED
                    and self._base_ini_kept_for == AppSettings.get_p4k_path().stat().st_size):
                return False
        except OSError as e:
            logger.warning(f"Could not tell whether global.ini has to be extracted: {e}")
            return False
        if not self._run_p4k_extraction():
            return False
        self._after_base_ini = go_on
        return True

    def _load_strings_first(self, go_on) -> bool:
        """Load the strings for a run that starts before startup has, since
        apply_to_game writes nothing without them. What's New holds startup
        up for as long as it is read, and the run ended behind it in "Please
        load a file first". *go_on* is called as after an extraction. Returns
        True if the run waits for a load: not when there is no base.ini to
        load, nor twice for a load that brought nothing."""
        if self.entries or self._going_on_after_base_ini or self._close_committed:
            return False
        try:
            if not AppSettings.get_global_source_base_ini().exists():
                return False
        except OSError as e:
            logger.warning(f"Could not look for the strings to load: {e}")
            return False
        self._after_base_ini = go_on
        self._refresh_job_lock()
        if self._loader_worker is None:
            self._show_loading_progress()
        return True

    def _run_generate_from_tab(self) -> None:
        """The Enhancements tab's Generate, which goes on to apply to the game
        once the run is done, as the Simple page's button does, while the
        tab's box for that is ticked (asked then, as it can change during the
        run). Only for a run this starts: one already going keeps its own
        end."""
        if self._run_enhancements_pipeline():
            self._tab_run_active = True

    def _run_enhancements_generation(self, categories: set[str] | None = None,
                                     language: str | None = None,
                                     if_unfinished=None, background: bool = False) -> bool:
        """Launch EnhancementsGeneratorWorker in the background with animated progress dialog.

        *language* selects which language's base.ini to generate against
        (None = the currently selected language). Resolved here on the main
        thread and handed to the worker as a concrete value so a mid-run
        language switch can't change what the worker is generating.

        *if_unfinished* is what the caller does when the run fails, as for
        _check_p4k_freshness: a language switch leaves its reload to this
        run, and the finished slot runs it after a failure too. A run that
        saved pending category ticks and was given none reloads the table
        after a failure instead (#532).

        *background* follows a DataForge extraction the user sent to the
        background (#483): no progress dialog, the status bar reports.

        Returns True if a run started.
        """
        if self._close_committed:
            return False  # closing (#471): nothing new may start
        if self._enhancements_worker is not None:
            # Defensive: if extraction handed off but a stale enhancements
            # worker is somehow still around, don't orphan the forge dialog.
            stale = getattr(self, "_forge_progress_dialog", None)
            if stale is not None:
                stale.close()
                self._forge_progress_dialog = None
            return False  # already running
        if self._p4k_worker is not None or self._forge_worker is not None:
            # One job at a time (#483): an extraction rewrites the base.ini or
            # the cache the generator reads. The extraction's own end chains
            # generation or the caller's reload.
            return False

        # Use enabled categories from settings if none specified, after
        # saving the ticks on screen that differ from them (#532). A
        # successful run reloads the table, so this does not, and a failed
        # one reloads it here unless its caller already does (a language
        # switch's if_unfinished). Saved, the set no longer matches the game,
        # and an already-applied check that read the old set must not turn
        # Apply green during the run.
        if categories is None:
            if self.enhancements_tab.apply_pending_category_changes(reload=False):
                self._mark_apply_dirty()
                # This run builds the ticks it saved, so one that turned a
                # category on leaves Generate clean.
                self.enhancements_tab.mark_enhancements_clean()
                if if_unfinished is None:
                    if_unfinished = self.perform_merge_and_reload
            categories = AppSettings.get_enabled_enhancement_categories()
        if language is None:
            language = AppSettings.get_selected_language()

        # Tag-builder config (issue #31): read once here on the main thread
        # and hand the worker a plain dict, so the generator's worker
        # thread/subprocess never touches a live QSettings handle. Same
        # rule for the mission-desc annotation toggle.
        tag_configs = AppSettings.get_all_tag_configs()
        annotate_mission_descs = AppSettings.get_tag_annotate_mission_descs()

        worker = EnhancementsGeneratorWorker(
            categories=categories, tag_configs=tag_configs,
            annotate_mission_descs=annotate_mission_descs,
            rep_xp_label=AppSettings.get_rep_xp_label(),
            mission_headers=AppSettings.get_mission_headers(),
            mission_header_em_tag=AppSettings.get_mission_header_em_tag(),
            mission_detail_fields=AppSettings.get_mission_detail_fields(),
            ships_per_type=AppSettings.get_ships_per_type(),
            mission_title_tags=AppSettings.get_mission_title_tags(),
            stats_prepend=AppSettings.get_stats_prepend(),
            standardize_earnable_ship_names=AppSettings.get_standardize_earnable_ship_names(),
            rs_ore_name_annotations=AppSettings.get_rs_ore_name_annotations(),
            generated_with=AppSettings.generation_settings(),
            language=language,
        )
        self._enhancements_worker = worker
        self._refresh_job_lock()
        # Every run sets it, so one left by an earlier run never carries over.
        self._after_unfinished_generation = if_unfinished
        self.enhancements_tab.set_operation_running(
            tr("enhancements.generating_enhancements_tooltip"),
            tr("progress.generating_enhancements_title"))
        self.statusBar().showMessage(tr("status_bar.generating_enhancements_background"))

        enhancements_label = tr("progress.enhancements_label")

        # Reuse the DataForge extraction dialog if it's still open — keeps
        # the progress UI continuous through the extraction → enhancements
        # chain so the user doesn't see a "where did the progress bar go?"
        # gap between the extraction finishing and a fresh dialog opening.
        # Falls back to a new dialog when called standalone (e.g. from
        # the Enhancements tab's Generate button).
        existing = getattr(self, "_forge_progress_dialog", None)
        if background:
            # The extraction was sent to the background (#483) and its dialog
            # is gone: the status bar reports, as it did for the extraction.
            if existing is not None:
                existing.close()
                self._forge_progress_dialog = None
            self._enhancements_progress_dialog = None
        elif existing is not None:
            self._enhancements_progress_dialog = existing
            self._forge_progress_dialog = None
            # The extraction is over, so Esc or X now asks about the
            # generation instead (#483).
            existing.set_close_guard(lambda w=worker: self._confirm_stop_generation(w))
            existing.setWindowTitle(tr("progress.generating_enhancements_title"))
            # Reset bar to indeterminate (0,0) with the new label so the
            # extraction phase's last bar and label don't sit on screen
            # until the first enhancement progress emit lands.
            existing.set_progress(0, 0, enhancements_label)
        else:
            self._enhancements_progress_dialog = AnimatedProgressDialog(
                enhancements_label,
                parent=self,
                title=tr("progress.generating_enhancements_title"),
            )
            # Esc or X asks Stop, Run in Background or Cancel (#483): a plain
            # hide came back as soon as more progress arrived.
            self._enhancements_progress_dialog.set_close_guard(
                lambda w=worker: self._confirm_stop_generation(w))

        # The progress connections stay bound methods, which
        # _detach_progress_dialog can disconnect. The tab's bar keeps its own
        # when the dialog goes to the background (#483).
        worker.progress.connect(self.statusBar().showMessage)
        worker.progress.connect(self.enhancements_tab.show_progress_text)
        worker.progress_pct.connect(self.enhancements_tab.show_progress)
        if self._enhancements_progress_dialog is not None:
            worker.progress.connect(self._enhancements_progress_dialog.setLabelText)
            worker.progress_pct.connect(self._enhancements_progress_dialog.set_progress)
        # Bound to this worker, as the DataForge slots are (#471), so a worker
        # that is no longer the current one is told apart.
        worker.error.connect(
            lambda message, w=worker: self._on_enhancements_generation_error(message, w)
        )
        worker.finished.connect(
            lambda success, w=worker: self._on_enhancements_generation_finished(success, w)
        )
        worker.start()
        return True

    def _end_simple_run(self):
        """End the Simple-mode one-button flow: clear the active flag and let
        the Simple page leave its busy state. Idempotent — safe to call when no
        Simple run is in progress (both are already idle). The page stays
        busy while a job still runs (#483): a Stop answered after the run had
        finished ends the Simple run while generation carries on. A run the
        Enhancements tab started ends the same way."""
        self._simple_run_active = self._tab_run_active = False
        self._refresh_job_lock()

    def _end_dataforge_run(self):
        """End a DataForge run that goes no further (failed, stopped, or its
        settings changed): end any Simple run and close the progress dialog,
        which generation would otherwise have taken over."""
        self._end_simple_run()
        self._close_forge_dialog()

    def _close_forge_dialog(self) -> None:
        if getattr(self, "_forge_progress_dialog", None) is not None:
            self._forge_progress_dialog.close()
            self._forge_progress_dialog = None

    def _on_enhancements_generation_error(self, message: str, worker):
        if worker is not self._enhancements_worker or self._close_committed:
            # Released, or the window is closing. logger.error would fire the
            # global ErrorDialogHandler on a window that is going away.
            logger.warning(f"Enhancements generation error while closing: {message}")
            return
        logger.error(f"Enhancements generation error: {message}")
        # #180: abandon any in-flight Simple-mode flow so it doesn't apply.
        self._end_simple_run()
        # Close progress dialog on error
        if self._enhancements_progress_dialog is not None:
            self._enhancements_progress_dialog.close()
            self._enhancements_progress_dialog = None

    def _on_enhancements_generation_finished(self, success: bool, worker):
        worker.quit()
        worker.wait()
        # As _on_dataforge_extract_finished does: frees the thread and the
        # lambda reference cycle the slot connections hold.
        worker.deleteLater()
        if worker is not self._enhancements_worker:
            return  # released: nothing may chain on
        self._enhancements_worker = None
        self._refresh_job_lock()
        if_unfinished = self._after_unfinished_generation
        self._after_unfinished_generation = None

        # Close progress dialog
        if self._enhancements_progress_dialog is not None:
            self._enhancements_progress_dialog.close()
            self._enhancements_progress_dialog = None

        if self._close_committed:
            # Finished after closeEvent accepted: Qt still delivers a queued
            # finished then. Neither apply to the game (Simple mode) nor start
            # a loader thread with a modal dialog during exit.
            self._end_simple_run()
            return

        # A success also re-reads the set from disk, so a .dataforge_stamp
        # that could not be written keeps Generate lit (set_operation_idle).
        self.enhancements_tab.set_operation_idle(success)
        self.enhancements_tab.refresh_enhancements_status()
        # #363: and the same for the tags, which set_operation_idle doesn't
        # cover. Their stamp is only written on success, so after a failed run
        # they are still behind, and after a good one they match it.
        self.enhancements_tab.refresh_tag_builder_dirty_state()

        if success:
            # #180: Simple-mode one-button flow continues into apply here, and
            # so does a run the Enhancements tab started, while its box says so.
            # apply_to_game is synchronous and re-loads sources from disk, so
            # the just-written enhancement INIs are picked up; the table reload
            # below keeps the (hidden) Advanced view consistent afterward.
            if self._simple_run_active or (
                    self._tab_run_active and AppSettings.get_apply_when_done()):
                self._end_simple_run()
                self.statusBar().showMessage(tr("status_bar.enhancements_generated_applying"))
                applied = self.apply_to_game()
                # Only a real apply makes the reload below a refresh of applied
                # state (see _on_loading_finished). A button that was already
                # green says nothing about whether this apply worked.
                self._reload_follows_clean_apply = applied is True
            else:
                # Releases a Simple page left busy by a stop that came too
                # late to stop anything (#471). No-op otherwise.
                self._end_simple_run()
                self.statusBar().showMessage(tr("status_bar.enhancements_generated_reloading"))
            self._show_loading_progress(tr("progress.reloading_with_enhancements"))
        else:
            self._end_simple_run()
            # A Stop from its dialog (#483) is not a failure.
            stopped = getattr(worker, "stopped", False) is True
            self.statusBar().showMessage(tr(
                "status_bar.enhancement_generation_stopped" if stopped
                else "status_bar.enhancement_generation_failed"))
            if if_unfinished is not None:
                # A language switch left its reload to this run: load the
                # language picked anyway, with the stats it has. Or the run
                # saved pending category ticks (#532): bring the table to
                # them. The run's error dialog is usually still open (this
                # slot runs inside its event loop), so the reload waits for
                # it to close rather than opening the loading dialog on top
                # of it.
                if self._error_dialog_showing:
                    self._after_error_dialog = if_unfinished
                else:
                    if_unfinished()

    def _run_dataforge_extraction(self):
        """Launch DataForgeExtractWorker in the background (non-blocking).

        Returns True if a run started.
        """
        if self._forge_worker is not None or self._close_committed:
            return False
        if self._job_running():
            # One job at a time (#483): the extraction wipes the cache a
            # running generation reads, as _run_enhancements_pipeline and
            # _maybe_prompt_dataforge_refresh already knew.
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
            return False
        if self._extract_base_ini_first(self._run_dataforge_extraction):
            # It ends in a generation, also after a cache folder change.
            return True

        p4k_path    = AppSettings.get_p4k_path()
        unp4k_exe   = AppSettings.get_unp4k_exe_path()
        unforge_exe = AppSettings.get_unforge_exe_path()
        # Creates the cache folder, because it is about to write the cache;
        # every status check only reads it (#494).
        # Windows can refuse the folder (its permissions, Controlled folder
        # access), its drive can be gone or not ready, or Windows can reject
        # it for another reason. Say which in one box before any worker or
        # dialog exists, read the same way as the Config tab reads it, and
        # leave the Simple page and the Generate button as a failed
        # extraction leaves them.
        message = None
        try:
            # A cache folder that is a link is refused before the getter
            # (#491): the extraction would delete nothing through it, and a
            # link whose target is gone fails the getter with Windows' "file
            # already exists", which says nothing about the link.
            linked = linked_cache_folder_error(AppSettings.get_dataforge_cache_leaf())
            if linked is not None:
                message = str(linked)
            else:
                forge_dir = AppSettings.get_dataforge_cache_dir()
        except OSError as e:
            folder = os.path.normpath(str(AppSettings.get_dataforge_cache_base()))
            logger.warning(f"Could not create the DataForge cache folder in {folder}: {e}")
            failure = cache_folder_failure(e)
            if failure == CACHE_FOLDER_REFUSED:
                message = (tr("extract.cache_folder_refused", folder=folder) + "\n\n"
                           + tr("extract.folder_refused_fix_cache"))
            elif failure == CACHE_FOLDER_UNREACHABLE:
                message = tr("extract.cache_folder_unreachable", folder=folder)
            else:
                message = tr("extract.cache_folder_unusable", folder=folder,
                             reason=windows_reason(e))
        if message is not None:
            self._end_simple_run()
            self.enhancements_tab.set_operation_idle(success=False)
            self.statusBar().showMessage(tr("extract.dataforge_extraction_failed"))
            QMessageBox.warning(self, tr("extract.dataforge_extraction_error_title"), message)
            return False

        # The run waits on its own thread for any background delete of an
        # earlier run's working folder, or sweep of leftover ones, still
        # going (#522): its sweep would skip that folder and its
        # free-space check count it as used.
        worker = DataForgeExtractWorker(
            p4k_path, unp4k_exe, unforge_exe, forge_dir,
            wait_for=[d.done for d in self._working_folder_deleters],
            channel=AppSettings.get_active_channel(),
            cache_base=AppSettings.get_dataforge_cache_base())
        self._forge_worker = worker
        self._refresh_job_lock()
        self.enhancements_tab.set_operation_running(
            tr("enhancements.extracting_dataforge_tooltip"),
            tr("extract.dataforge_extraction_title"))
        self.statusBar().showMessage(tr("extract.dataforge_extracting_background"))

        self._forge_progress_dialog = AnimatedProgressDialog(
            tr("extract.dataforge_extracting_label"),
            parent=self,
            title=tr("extract.dataforge_extraction_title"),
        )
        # Esc or the title-bar X used to hide the dialog while the extraction
        # carried on unseen, and closing the window after that orphaned
        # unforge.exe. Now they ask whether to stop it (#471).
        self._forge_progress_dialog.set_close_guard(
            lambda w=worker: self._confirm_stop_dataforge_extraction(w)
        )

        worker.progress.connect(self.statusBar().showMessage)
        worker.progress.connect(self.enhancements_tab.show_progress_text)
        worker.progress_pct.connect(self.enhancements_tab.show_progress)
        worker.progress.connect(self._forge_progress_dialog.setLabelText)
        worker.progress_pct.connect(self._forge_progress_dialog.set_progress)
        # Bound to this worker, as _launch_applied_state_check does, so a
        # worker a close stopped and released is told apart from the current
        # one (#471).
        worker.error.connect(lambda message, w=worker: self._on_dataforge_extract_error(message, w))
        worker.finished.connect(
            lambda success, w=worker: self._on_dataforge_extract_finished(success, w)
        )
        worker.start()
        return True

    def _confirm_stop_dataforge_extraction(self, worker) -> bool:
        """Esc or the title-bar X on the DataForge progress dialog (#471).

        Asks what to do with the running extraction: Stop, Run in Background
        (#483), or Cancel to keep the dialog. Returns True to let the dialog
        close, False to keep it open. Run in Background dismisses the dialog
        for good and the status bar reports; the generation that follows runs
        without a dialog too. The window is then usable while the run goes
        on, so what the run depends on (the channel, the language, the game,
        data and cache folders) is locked until it ends (_refresh_job_lock).
        Once the extraction is over (or already stopping) the dialog just
        closes as it always did. The same dialog lives on into enhancement
        generation, which then asks its own question (_confirm_stop_generation).
        """
        def _still_running() -> bool:
            return (worker is self._forge_worker and worker.isRunning()
                    and not worker.isInterruptionRequested())

        if not _still_running():
            return True
        dialog = self._forge_progress_dialog
        answer = _ask_stop_or_background(dialog or self, tr("extract.dataforge_running_title"),
                                         tr("extract.dataforge_running_body"))
        if answer == _ANSWER_BACKGROUND:
            return self._send_dataforge_run_to_background(worker, dialog, _still_running())
        if answer != _ANSWER_STOP:
            return False   # Cancel: keep the dialog
        if not _still_running():
            # It finished (or failed) while the question was open, and its
            # own slot has already moved on: a success hands the dialog to
            # enhancement generation. The user said stop, so that generation
            # stops too (#483), and a Simple-mode run must not go on to apply
            # anything to the game.
            generation = self._enhancements_worker
            if (dialog is not None and generation is not None
                    and self._enhancements_progress_dialog is dialog):
                self._stop_generation_from_dialog(generation, dialog)
            self._end_simple_run()
            return True
        # Nothing may be applied after a stop, but the Simple page stays busy
        # until the stop has finished (the finished slot ends the run), so its
        # button never looks ready while a click would be turned away.
        self._simple_run_active = self._tab_run_active = False
        self._dismiss_progress_dialog(worker, dialog)
        logger.info("DataForge extraction: stop requested from the progress dialog")
        worker.requestInterruption()
        self.statusBar().showMessage(tr("extract.dataforge_stopping"))
        return True

    def _send_dataforge_run_to_background(self, worker, dialog, still_running: bool) -> bool:
        """Run in Background, from the DataForge dialog's question (#483).

        Dismisses the dialog for good (a hidden QProgressDialog shows itself
        again while progress keeps arriving, so it gets no more of it) and
        marks the run, so the generation that follows runs without a dialog
        too. If the run finished while the question was open, generation has
        already taken the same dialog over: it is detached from generation
        instead, so the answer still holds. Always lets the dialog close.
        """
        if still_running:
            worker.in_background = True
            self._dismiss_progress_dialog(worker, dialog)
            logger.info("DataForge extraction: carrying on in the background")
            self.statusBar().showMessage(tr("extract.dataforge_extracting_background"))
            return True
        generation = self._enhancements_worker
        if (dialog is not None and generation is not None
                and self._enhancements_progress_dialog is dialog):
            self._send_generation_to_background(generation, dialog)
        return True

    def _send_generation_to_background(self, worker, dialog) -> bool:
        """Run in Background for enhancement generation (#483): its dialog
        goes for good, detached as Stop does, and the status bar reports, as
        the worker's progress already reaches it. Always lets the dialog
        close."""
        self._dismiss_progress_dialog(worker, dialog)
        logger.info("Enhancement generation: carrying on in the background")
        self.statusBar().showMessage(tr("status_bar.generating_enhancements_background"))
        return True

    def _stop_generation_from_dialog(self, worker, dialog) -> None:
        """Stop enhancement generation from its progress dialog (#483). It
        ends at its next job boundary, never during its writes, and the
        finished slot says it stopped. Nothing is applied after a stop, while
        the job lock keeps the Simple page busy until the stop has finished.
        The dialog goes for good, as for the DataForge Stop."""
        self._simple_run_active = self._tab_run_active = False
        self._dismiss_progress_dialog(worker, dialog)
        logger.info("Enhancement generation: stop requested from the progress dialog")
        worker.requestInterruption()
        self.statusBar().showMessage(tr("extract.generation_stopping"))

    def _confirm_stop_generation(self, worker) -> bool:
        """Esc or the title-bar X on the enhancement generation dialog (#483).

        Asks what to do with the running generation, as the DataForge dialog
        does: Stop, Run in Background, or Cancel to keep the dialog. Returns
        True to let the dialog close, False to keep it open. It used to just
        hide the dialog, which showed itself again as soon as more progress
        arrived. Once the generation is over (or already stopping) the dialog
        just closes.
        """
        def _still_running() -> bool:
            return (worker is self._enhancements_worker and worker.isRunning()
                    and not worker.isInterruptionRequested())

        if not _still_running():
            return True
        dialog = self._enhancements_progress_dialog
        answer = _ask_stop_or_background(dialog or self, tr("extract.generation_running_title"),
                                         tr("extract.generation_running_body"))
        if answer == _ANSWER_CANCEL:
            return False   # Cancel: keep the dialog
        if not _still_running():
            return True    # it finished while the question was open
        if answer == _ANSWER_BACKGROUND:
            return self._send_generation_to_background(worker, dialog)
        self._stop_generation_from_dialog(worker, dialog)
        return True

    @staticmethod
    def _detach_progress_dialog(worker, dialog) -> None:
        """Stop *worker*'s progress from reaching *dialog* (#471).

        A hidden QProgressDialog shows itself again while progress keeps
        arriving (measured: within a second, after Esc as well as the X), so
        a dialog that was dismissed, or is being hidden for a close, must get
        no more of it. The worker's status-bar connection stays.

        A plain hide() (what Esc does) is also undone by the dialog's own
        show timer when the dialog is under 4 s old (measured: back 3.5 s
        after an Esc at 0.5 s). Callers that keep the dialog dismiss it with
        cancel() as well, which stops that timer; the X already cancels.
        """
        for signal, slot in ((worker.progress, dialog.setLabelText),
                             (worker.progress_pct, dialog.set_progress)):
            try:
                signal.disconnect(slot)
            except TypeError:
                pass  # not connected, e.g. already detached

    def _dismiss_progress_dialog(self, worker, dialog) -> None:
        """Dismiss a job's progress dialog for good after a Stop or a Run in
        Background from its question (#471, #483): detached from *worker*
        (see _detach_progress_dialog), no longer held by the window, and
        deleted once the close it answers is done. Nothing for no dialog."""
        if dialog is None:
            return
        self._detach_progress_dialog(worker, dialog)
        if self._forge_progress_dialog is dialog:
            self._forge_progress_dialog = None
        if self._enhancements_progress_dialog is dialog:
            self._enhancements_progress_dialog = None
        dialog.deleteLater()

    def _on_dataforge_extract_error(self, message: str, worker):
        if worker is not self._forge_worker or self._close_committed:
            # Stopped by a close (#471). logger.error would fire the global
            # ErrorDialogHandler, and the box below would open, both on a
            # window that is going away.
            logger.warning(f"DataForge extraction error while closing: {message}")
            return
        # WARNING, not ERROR (#482). The worker already logged an unexpected
        # failure at ERROR, which opens the global error dialog, and an
        # anticipated one (a locked Data.p4k, an unforge timeout, a full
        # drive, a refused working folder) carries its own message, shown in
        # the box below. ERROR here opened a second box, or a stray
        # "(+1 suppressed)".
        logger.warning(f"DataForge extraction error: {message}")
        # #180: abandon any in-flight Simple-mode flow so it doesn't apply.
        self._end_dataforge_run()
        QMessageBox.warning(
            self, tr("extract.dataforge_extraction_error_title"),
            tr("extract.dataforge_extraction_error_body", message=message),
        )

    def _on_dataforge_extract_finished(self, success: bool, worker):
        worker.quit()
        worker.wait()
        # The working folder a successful run kept (#522), taken
        # once the thread is done.
        working_folder = worker.take_working_folder()
        # As _on_applied_state_ready does: frees the thread and the lambda
        # reference cycle the slot connections hold.
        worker.deleteLater()
        if working_folder is not None and (worker is not self._forge_worker
                                           or self._close_committed):
            # A run that succeeded after closing stopped waiting for it
            # (closing takes the folder of a run it waited for): nobody
            # deletes the folder now, so its marker is let go and the next
            # extraction's sweep removes it, as after a crash.
            working_folder.release()
            working_folder = None
        if worker is not self._forge_worker:
            return  # stopped and released by closeEvent (#471): nothing may chain on
        self._forge_worker = None
        self._refresh_job_lock()
        self.enhancements_tab.refresh_forge_status()

        if self._close_committed:
            # Still running when closeEvent stopped waiting, and finished
            # since (#471). Neither drain the queued old-cache cleanup (a
            # GUI-thread delete) nor chain into generation (a new thread
            # during exit).
            self._end_simple_run()
            return

        if working_folder is not None:
            # Deleted while enhancements are generated, not before (#522).
            # Started first, so the queued cleanup below runs
            # beside it; the two never share a folder.
            self._delete_working_folder_in_background(working_folder)

        if success and not self._dataforge_run_matches_settings(worker):
            # The cache folder or the channel changed while the run went on
            # (#483). The lock keeps the Config tab from doing that, so this
            # is the net behind it: the queued cleanup could name the folder
            # this run just filled, and generation would read a cache the run
            # never wrote. Generate stays lit for the settings now in force.
            logger.warning(
                f"DataForge extraction finished into {worker.cache_dir} for "
                f"{worker.channel or 'the channel it started on'}, but the settings "
                "changed while it ran: the old-cache cleanup and generation are skipped"
            )
            self._end_dataforge_run()
            self.enhancements_tab.set_operation_idle(success=False)
            self.statusBar().showMessage(tr("extract.dataforge_settings_changed"))
            return

        if success:
            # Drain any cache-dir-change cleanup queued by the Config tab.
            # The user picked "Re-extract and delete old" earlier; now that
            # the new location has a populated cache, the orphan can go.
            self._cleanup_pending_old_cache()
            # Hand the progress dialog off to the enhancements phase rather
            # than closing it here. Closing + re-opening leaves a visible
            # gap between the extraction finishing and the new dialog
            # appearing — long enough for users to wonder what the app is
            # doing. _run_enhancements_generation reuses the existing
            # dialog window if one is present, so the title/label change
            # is the only thing the user sees. A run sent to the background
            # has no dialog, and its generation runs without one (#483).
            self.statusBar().showMessage(tr("extract.dataforge_extracted_generating"))
            if self._language_file_missing():
                # The pipeline looks for it before the extraction, but a new
                # cache folder and the question about an outdated one start
                # this without it (#757). The cache is kept either way.
                self._close_forge_dialog()
                background = worker.in_background
                self._fetch_language_first(
                    lambda: self._run_enhancements_generation(background=background))
                return
            self._run_enhancements_generation(background=worker.in_background)
        else:
            # #180: extraction failed (or was stopped), so the Simple-mode
            # flow can't continue.
            self._end_dataforge_run()
            self.enhancements_tab.set_operation_idle(success=False)
            if getattr(worker, "stopped", False):
                # The user stopped it from the progress dialog (#471). Not
                # worker.isInterruptionRequested(): the thread has finished by
                # now (the wait above), and QThread reports no interruption
                # for a finished thread.
                self.statusBar().showMessage(tr("extract.dataforge_stopped"))
            else:
                self.statusBar().showMessage(tr("extract.dataforge_extraction_failed"))

    def _dataforge_run_matches_settings(self, worker) -> bool:
        """Whether a finished DataForge run wrote the cache folder the settings
        name now (#483): the same channel and the same cache base, which
        together make the folder. Compared without making any folder, in
        Windows' own case-insensitive way."""
        def plain(path) -> str:
            return os.path.normcase(os.path.normpath(str(path)))

        if worker.channel != AppSettings.get_active_channel():
            return False
        return plain(worker.cache_base) == plain(AppSettings.get_dataforge_cache_base())

    def _run_p4k_extraction(self):
        """Launch P4kExtractWorker with a progress dialog; reload sources on success.

        Returns True if a run started.
        """
        if self._p4k_worker is not None or self._close_committed:
            # One at a time: closing stops only the worker this attribute
            # holds, and one stopped from its dialog takes a moment to end
            # (#471). Closing: nothing new may start.
            return False
        if self._job_running():
            # One job at a time (#483): a DataForge run or a generation is
            # going. The caller carries on as if the extraction was declined.
            self.statusBar().showMessage(tr("extract.locked_while_job_runs"))
            return False
        p4k_path = AppSettings.get_p4k_path()
        output_path = AppSettings.get_cache_dir() / 'base.ini'
        unp4k_exe = AppSettings.get_unp4k_exe_path()
        # unp4k works beside the DataForge cache, on the drive the user picked
        # for heavy data, not in %TEMP% (#471). get_dataforge_cache_dir()
        # creates the folder, so a cache drive that is offline raises here:
        # work in %TEMP% then, as before, rather than not extracting at all.
        try:
            scratch_near = AppSettings.get_dataforge_cache_dir()
        except OSError as e:
            logger.warning(f"DataForge cache folder unavailable ({e}); "
                           "global.ini extraction works in %TEMP%")
            scratch_near = None

        worker = P4kExtractWorker(p4k_path, output_path, unp4k_exe, scratch_near=scratch_near)
        self._p4k_worker = worker
        self._refresh_job_lock()
        self._p4k_progress = AnimatedProgressDialog(
            tr("extract.p4k_extracting_label"),
            parent=self,
            title=tr("extract.p4k_extraction_title")
        )

        worker.progress.connect(self._p4k_progress.setLabelText)
        worker.progress_pct.connect(self._p4k_progress.set_progress)
        # Esc or the X stops the run (#471). It used to hide the dialog while
        # unp4k carried on unseen, and Extract then started a second run
        # that closing could not stop.
        self._p4k_progress.set_close_guard(
            lambda w=worker: self._stop_p4k_extraction_from_dialog(w)
        )
        # Bound to this worker for the same reason as the DataForge slots
        # (#471): closing stops and releases it, and Qt may still deliver
        # what it had queued.
        worker.error.connect(lambda err, w=worker: self._on_p4k_extract_error(err, w))
        worker.finished.connect(lambda success, w=worker: self._on_p4k_extract_finished(success, w))
        worker.start()
        return True

    def _stop_p4k_extraction_from_dialog(self, worker) -> bool:
        """Esc or the title-bar X on the global.ini progress dialog (#471).

        Stops the extraction rather than asking: it is a short job that
        writes base.ini only at its very end, so a stop leaves the old one as
        it was. Always lets the dialog close.
        """
        if (worker is not self._p4k_worker or not worker.isRunning()
                or worker.isInterruptionRequested()):
            return True   # over or already stopping: just close
        logger.info("global.ini extraction: stop requested from the progress dialog")
        # A run that waits for it stops too, even when this comes too late to
        # stop the extraction. The finished slot ends it.
        self._after_base_ini = None
        if self._p4k_progress is not None:
            # Dismissed for good while the stop winds down: see
            # _detach_progress_dialog. The finished slot closes it.
            self._detach_progress_dialog(worker, self._p4k_progress)
            self._p4k_progress.cancel()
        worker.requestInterruption()
        self.statusBar().showMessage(tr("extract.p4k_stopping"))
        return True

    def _on_p4k_extract_error(self, message: str, worker):
        if worker is not self._p4k_worker or self._close_committed:
            logger.warning(f"P4K extraction error while closing: {message}")
            return
        # The worker emits finished right after error, so the finished slot
        # usually runs inside this box's own event loop. It leaves the
        # caller's follow-up (a reload, maybe a prompt) for after the box
        # closes rather than stacking it on top (#471).
        self._p4k_error_box_open = True
        try:
            QMessageBox.warning(self, tr("extract.extraction_error_title"), message)
        finally:
            self._p4k_error_box_open = False
        follow_up = self._p4k_follow_up_after_error
        self._p4k_follow_up_after_error = None
        if follow_up is not None and not self._close_committed:
            follow_up()

    @_ends_its_run_on_an_error
    def _on_p4k_extract_finished(self, success: bool, worker):
        """Handle P4K extraction completion."""
        worker.quit()
        worker.wait()
        worker.deleteLater()
        if worker is not self._p4k_worker:
            return  # stopped and released by closeEvent (#471)
        if self._p4k_progress is not None:
            self._p4k_progress.close()
            self._p4k_progress = None
        self._p4k_worker = None
        if not success:
            if self._after_base_ini == self._run_dataforge_extraction:
                # A new cache folder: say that it is not filled after all.
                self.statusBar().showMessage(tr("extract.dataforge_extraction_failed"))
            self._after_base_ini = None
        if self._after_base_ini is None:
            # Stopped or failed, a run that waited for it goes no further.
            self._end_simple_run()
        self._refresh_job_lock()
        if_unfinished = self._after_unfinished_p4k_extraction
        self._after_unfinished_p4k_extraction = None

        if self._close_committed:
            return  # finished during the close (#471): don't reload an exiting app

        if success:
            # Lock Global source to the local cache path with auto-update off,
            # so future startups don't overwrite the extracted file from a remote URL.
            # The selected language's own base.ini when it has one (#502):
            # this run refreshed only the English one, and pointing every
            # language at that turned the table, and the next Apply, English.
            local_path = str(AppSettings.get_global_source_base_ini())
            AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, local_path)
            AppSettings.set_source_auto_update(AppSettings.SOURCE_GLOBAL, False)
            # Refresh the config tab P4K status
            self.config_tab._refresh_p4k_status()

            # A fresh base.ini can change item names/descriptions (e.g. CIG
            # adding flavor text in a patch) without touching the DataForge
            # XML cache our dirty-check keys off — so a stale cached
            # enhancement entry for a changed item would otherwise never
            # prompt a re-run even after re-extracting global.ini.
            self.enhancements_tab.mark_enhancements_dirty()

            # Defer enhancements check until after file loading completes (avoid I/O contention)
            self._check_enhancements_after_loading = True

            # Startup, a channel switch or a data-folder change left its
            # reload to this run. Each asks about an outdated DataForge cache
            # before it reloads, and dropping the follow-up dropped that
            # question too, until the next launch (#478). A Yes runs the
            # DataForge extraction beside the reload, as at startup. The
            # Config tab's Extract button starts a run with no follow-up and
            # asks nothing, unless startup came meanwhile and left it its own.
            if if_unfinished is not None:
                self._maybe_prompt_dataforge_refresh()

            # Show progress dialog while reloading with extracted data
            self._show_loading_progress(tr("progress.reloading_with_extracted_base"))
        else:
            # A new cache folder that waited for it is still empty, and the
            # Enhancements tab last read the old one.
            self.enhancements_tab.refresh_forge_status()
            if getattr(worker, "stopped", False):
                # Stopped from its dialog (#471): base.ini is as it was.
                self.statusBar().showMessage(tr("extract.p4k_stopped"))
            if if_unfinished is not None:
                # Startup, a channel switch or a data-folder change left its
                # reload to this run: carry on as if it had been declined,
                # rather than leaving no strings (or the old channel's).
                if self._p4k_error_box_open:
                    self._p4k_follow_up_after_error = if_unfinished
                else:
                    if_unfinished()

    def _delete_working_folder_in_background(self, working_folder) -> None:
        """Delete a finished DataForge extraction's working folder on a
        thread of its own (#522), which generation no longer waits
        for: on a re-extract beside the cache the ~31,000 files of the old
        cache set aside there (and ~31,000 more that an unforge without
        --exclude-file wrote and the cache does not keep), and all of
        unforge's files when the work was in %TEMP%, where the kept ones are
        copied. With unforge's whole tree that took some 14 s on the PC this
        was measured on and far longer on a slow disk.
        Started here on the GUI thread, after the extraction's thread is
        done (see WorkingFolderDeleteWorker for #389), and waited for by
        closing (_stop_workers_for_close) and by a DataForge extraction
        started meanwhile (_run_dataforge_extraction). Clear Cache and the
        queued old-cache cleanup need not wait: it deletes only the working
        folder, and they never touch one."""
        deleter = WorkingFolderDeleteWorker(working_folder)
        self._working_folder_deleters.append(deleter)
        deleter.finished.connect(lambda d=deleter: self._on_working_folder_deleted(d))
        deleter.start()

    def _sweep_working_folders_in_background(self, parent) -> None:
        """Sweep the DataForge working folders a crash or a kill left in
        *parent* on a thread of its own (#522), never the GUI
        thread: such a folder can hold an old cache of about 31,000 files.
        The sweep leaves a folder whose marker is still held. It first waits
        for the background deletes already running, and is kept with them
        in _working_folder_deleters, so closing and a new DataForge
        extraction wait for it too: it never runs beside that extraction's
        own sweep."""
        sweeper = StaleWorkingFolderSweepWorker(
            parent, after=[d.done for d in self._working_folder_deleters])
        self._working_folder_deleters.append(sweeper)
        sweeper.finished.connect(lambda d=sweeper: self._on_working_folder_deleted(d))
        sweeper.start()

    def _sweep_stale_working_folders_at_startup(self) -> None:
        """Once a session, sweep the DataForge working folders a crash or a
        kill left beside the active cache folder (#522).

        A successful run's working folder, with the old cache set aside in
        it, now lives on while enhancements are generated, and a crash
        during its background delete left it until the next DataForge
        extraction beside the same cache folder, which with a fresh cache
        only a game patch brings. Skipped while an extraction runs: it
        sweeps there itself. Reads the cache folder without creating it
        (#494); a folder that is not there has nothing to sweep, and one
        that cannot even be named is logged and skipped, never in the way
        of startup."""
        if self._startup_sweep_done:
            return
        self._startup_sweep_done = True
        if self._forge_worker is not None or self._close_committed:
            return
        try:
            parent = AppSettings.get_dataforge_cache_leaf().parent
        except (OSError, ValueError) as e:
            logger.warning(f"Skipped the startup sweep of leftover DataForge working "
                           f"folders: {e}")
            return
        self._sweep_working_folders_in_background(parent)

    def _on_working_folder_deleted(self, deleter) -> None:
        deleter.quit()
        deleter.wait()
        if deleter in self._working_folder_deleters:
            self._working_folder_deleters.remove(deleter)
        deleter.deleteLater()

    # The workers closeEvent stops, each with the attribute that holds its
    # progress dialog: the two extractions (#471) and enhancement generation,
    # which stops at its next job boundary and never during its writes.
    _WORKERS_STOPPED_ON_CLOSE = (
        ("_p4k_worker", "_p4k_progress"),
        ("_forge_worker", "_forge_progress_dialog"),
        ("_enhancements_worker", "_enhancements_progress_dialog"),
    )

    # The workers that ask a website for something the overlay shows, which
    # closing waits for only a moment (_wait_for_web_workers).
    _WEB_WORKERS = (
        "_uex_shop_worker", "_uex_commodity_worker", "_uex_distance_worker",
        "_hangar_worker", "_bs_link_worker", "_bs_loadout_worker", "_bs_unlink_worker",
    )

    def _job_running(self) -> bool:
        """True while any job closing stops is running: a global.ini or
        DataForge extraction, or enhancement generation (#483). One job runs
        at a time, and each depends on the channel, the language and the data
        and cache folders it started with. So does a run that waits for its
        strings to load (_after_base_ini), and a language switch that fetches
        its file: Generate would fetch it a second time beside it, and a
        channel switch get the strings of the channel before (#757)."""
        return self._after_base_ini is not None or self._lang_dl_worker is not None or any(
            getattr(self, worker_attr, None) is not None
            for worker_attr, _dialog_attr in self._WORKERS_STOPPED_ON_CLOSE)

    def _closing_would_wait(self) -> bool:
        """True while a job runs (#483) or a finished DataForge run's working
        folder is still being deleted in the background (#522).
        Import Settings and an update's install start the new copy before
        this one closes, and closing waits for such a delete with the window
        hidden (_stop_workers_for_close), so they wait for it as they do for
        a job. _job_running stays as it is: a new DataForge run waits for a
        delete on its own thread (wait_for), and a generation is meant to run
        beside one."""
        return self._job_running() or bool(self._working_folder_deleters)

    def _refresh_job_lock(self) -> None:
        """Lock what a running job depends on, or unlock it once none runs
        (#483).

        With Run in Background, and with a generation whose dialog was
        hidden, the window is usable while a job runs. Changing the channel,
        the language, the game, data or cache folder, the category set or
        the tags, or importing settings or installing an update then would
        pull those out from under it. So they are locked, with the reason
        shown, while any job runs, whether its dialog is shown or not. The
        Simple page shows busy for the same time. Called wherever a job's
        worker is set or cleared, and when a Simple run starts or ends.
        """
        running = self._job_running()
        reason = tr("extract.locked_while_job_runs") if running else ""
        self.config_tab.set_data_locations_locked(running, reason)
        self.enhancements_tab.set_changes_locked(running, reason)
        self.blueprint_tracker_tab.set_generate_locked(reason)
        self.simple_page.set_busy(self._simple_run_active or running, reason)

    def _request_stops_for_close(self) -> None:
        """Ask every running extraction (#471), and enhancement generation,
        to stop. Returns at once: an extraction's tool dies within a quarter
        of a second, and the worker then deletes its working folder in the
        background. Generation stops at its next job boundary. An update's
        download is asked too, so that it deletes its .part file if its next
        chunk comes in before the process ends, but nothing waits for it."""
        for worker_attr, _dialog_attr in self._WORKERS_STOPPED_ON_CLOSE:
            worker = getattr(self, worker_attr, None)
            if worker is not None:
                worker.requestInterruption()
        if self._update_download_worker is not None:
            self._update_download_worker.requestInterruption()
        for worker_attr in self._WEB_WORKERS:
            worker = getattr(self, worker_attr)
            if worker is not None:
                worker.requestInterruption()

    def _wait_for_web_workers(self, timeout_ms: int = 2_000) -> None:
        """Give the workers that ask a website a moment to end, with the
        window hidden. They are asked to stop already
        (_request_stops_for_close) and send no further request, so the wait
        is for a file being saved. One whose site has not answered by then
        ends with the process, as any worker without a Qt parent does (#662).
        Waiting for the answers kept the window on the screen for 20 seconds
        (#801)."""
        running = [worker for worker in (getattr(self, attr) for attr in self._WEB_WORKERS)
                   if worker is not None and worker.isRunning()]
        if not running:
            return
        self.hide()
        deadline = time.monotonic() + timeout_ms / 1000
        for worker in running:
            if not worker.wait(max(0, int((deadline - time.monotonic()) * 1000))):
                logger.info(f"{type(worker).__name__} still waited for its site when "
                            "Smart Citizen closed")

    def _stop_workers_for_close(self, timeout_ms: int = 180_000) -> None:
        """Stop a running global.ini or DataForge extraction (#471), or
        enhancement generation, before the window closes.

        closeEvent has normally asked already (_request_stops_for_close,
        ahead of the loader wait), so unp4k or unforge died within a quarter
        of a second and the worker is deleting its working folder: up to
        ~31,000 files for DataForge (~62,000 from an unforge without
        --exclude-file), which takes a while on a slow disk.
        Generation ends at its next job boundary, or finishes its writes if
        it had begun them. The window is hidden first so it can't sit there
        showing as Not Responding meanwhile. Called last in closeEvent, after
        the window state is saved, so the hide cannot change what saveState
        and saveGeometry record.

        Bounded like _settle_applied_state_check, by one deadline shared by
        every worker. Past it a worker's reference is kept so Qt doesn't
        destroy a live thread: the next extraction sweeps what its folder
        still holds, and a generation cut off there leaves each INI whole,
        with its stamp empty once main() had begun, so the next start offers
        to generate again. Within
        it the reference is released, and the identity check in the worker's
        slots ignores the finished and error deliveries Qt may still have
        queued.

        The background deletes of finished extractions' working folders
        (#522) are waited for too, within the same deadline, with a
        DataForge run's own folder when it finished before its finished slot
        ran. Each holds its folder's marker, so past the deadline another
        window's sweep still leaves it alone until the process ends, and
        the next extraction's sweep removes what is left. A sweep of the
        working folders a crash left (_sweep_working_folders_in_background)
        is in the same list, but it is asked to stop first: it ends at once
        while it still waits for a delete, and otherwise finishes the folder
        in hand within the same deadline and leaves the rest for a later
        sweep.
        """
        import time

        stopping = []
        for worker_attr, dialog_attr in self._WORKERS_STOPPED_ON_CLOSE:
            worker = getattr(self, worker_attr, None)
            if worker is None:
                continue
            worker.requestInterruption()
            dialog = getattr(self, dialog_attr, None)
            if dialog is not None:
                # Dismissed for good while the wait below runs: see
                # _detach_progress_dialog.
                self._detach_progress_dialog(worker, dialog)
                dialog.cancel()
                setattr(self, dialog_attr, None)
            stopping.append((worker_attr, worker))

        if any(worker.isRunning() for _attr, worker in stopping):
            logger.info(
                "Closing during an extraction or enhancement generation: "
                "stopping it"
            )
            self.hide()
        deadline = time.monotonic() + timeout_ms / 1000
        for worker_attr, worker in stopping:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if worker.isRunning() and not worker.wait(remaining_ms):
                logger.warning(_CLOSE_STILL_RUNNING_WARNINGS.get(
                    worker_attr, _CLOSE_STILL_RUNNING_DEFAULT))
                continue  # keep the reference so Qt doesn't destroy a live thread
            setattr(self, worker_attr, None)
            if worker_attr == "_forge_worker":
                # Only a DataForge run keeps its working folder (#522):
                # one that succeeded just before the close.
                working_folder = worker.take_working_folder()
                if working_folder is not None:
                    self._delete_working_folder_in_background(working_folder)

        deleting = [d for d in self._working_folder_deleters if d.isRunning()]
        if deleting:
            logger.info("Closing while an extraction's working folder is deleted: "
                        "waiting for it")
            self.hide()
        for deleter in deleting:
            # Only a sweep of leftovers stops here, before its next folder
            # (#522): the folder in hand is finished. A working
            # folder's own delete has no stop and finishes, or its marker
            # stays held for the next sweep.
            deleter.requestInterruption()
        for deleter in deleting:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if deleter.isRunning() and not deleter.wait(remaining_ms):
                logger.warning(
                    "An extraction's working folder was still being deleted when "
                    "Smart Citizen closed; the next extraction removes what is left"
                )
                continue  # keep the reference so Qt doesn't destroy a live thread
            self._working_folder_deleters.remove(deleter)

        # The startup translation check (#579): a conditional download with
        # a 60 s timeout, so it ends on its own; Qt must not destroy it live.
        checker = self._lang_check_worker
        if checker is not None and checker.isRunning():
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if not checker.wait(remaining_ms):
                logger.warning("The translation check was still running when Smart Citizen closed")
                return
        self._lang_check_worker = None

    def closeEvent(self, event):
        """Save state and overrides, and stop a running extraction (#471)
        or enhancement generation, before closing."""
        self._finish_open_cell()
        # Let a running already-applied check finish first: its verdict feeds
        # the unapplied-changes warning below, and the thread must be gone
        # before exit.
        self._settle_applied_state_check()

        # Warn if something changed this session that Apply Enhancements
        # hasn't picked up yet (the button is still showing red) — e.g. the
        # user generated enhancements but never followed up with Apply
        # Enhancements. Gated on _session_has_unapplied_edit rather than
        # _apply_dirty directly since the latter also starts True at launch
        # (see its comment) — that boot-time uncertainty shouldn't nag a user
        # who hasn't touched anything this session.
        if self._session_has_unapplied_edit and not self._suppress_user_ini_autosave:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(tr("dialogs.unapplied_changes_title"))
            box.setText(tr("dialogs.unapplied_changes_body"))
            apply_btn = box.addButton(
                tr("dialogs.unapplied_changes_apply_now"), QMessageBox.ButtonRole.AcceptRole
            )
            box.addButton(
                tr("dialogs.unapplied_changes_exit"), QMessageBox.ButtonRole.DestructiveRole
            )
            cancel_btn = box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(apply_btn)
            box.exec()
            clicked = box.clickedButton()

            if clicked is cancel_btn:
                event.ignore()
                # Settling may have dropped a verdict or a queued rerun to
                # close quickly. The window stays, so re-check the button.
                self._refresh_apply_dirty_after_reload()
                return
            if clicked is apply_btn:
                # Apply, then stay open, so the user sees the button turn
                # green (or stay red) and closes when they're ready.
                token = self._applied_check_token
                if not self.apply_to_game() and self._applied_check_token == token:
                    # The apply stopped before it touched the button (a
                    # declined prompt, a failed user.ini save), so as with
                    # Cancel it needs the check settling may have dropped. A
                    # failed write or validation already marked it red.
                    self._refresh_apply_dirty_after_reload()
                event.ignore()
                return
            # exit_btn: fall through to the normal close sequence below,
            # exiting without applying. The prompt ran its own event loop, so
            # a check may have started while it was open (a blueprint scan
            # that finished, #416). Settle again so no thread outlives the
            # window.
            self._settle_applied_state_check()

        # Auto-save overrides if there are unsaved edits. Skipped when closing
        # for a post-import restart — the in-memory entries reflect the OLD
        # user.ini and would clobber the files Import Settings just wrote —
        # and while the table holds no edit read from user.ini (#700).
        if (
            self.entries
            and not self._suppress_user_ini_autosave
            and not isinstance(self._user_ini_unread, UnreadUserIni)
            and not (self._loader_worker and self._loader_worker.isRunning())
        ):
            try:
                from src.utils.user_ini_manager import save_user_ini
                user_ini_path = AppSettings.get_user_ini_path()
                if self._may_autosave(user_ini_path):
                    save_user_ini(self.entries, user_ini_path)
            except Exception as e:
                logger.error(f"Failed to auto-save overrides on exit: {e}")

        # Detach log handler before widgets are destroyed
        self.log_tab.remove_handler()

        # Smart Sync (#567): push an Owned change still waiting for its sync,
        # and let a sync in flight finish.
        self._finish_smart_sync_for_close()

        # Smart Citizen Overlay: close its windows and the live log watcher,
        # and let a capture still with the reader finish (a read takes well
        # under a second) so its pool thread is gone before the overlay is.
        # Nothing may start it again from here.
        if self._game_watch is not None:
            self._game_watch.set_watching(False)
        if self._scan_area_picker is not None:
            self._scan_area_picker.cancel()
        if getattr(self, "_warning_area_picker", None) is not None:
            self._warning_area_picker.cancel()
        self._stop_sco_overlay()
        if self._sco_overlay is not None:
            self._sco_overlay.wait_for_reader(2000)
        # The telemetry reader ends within a moment of its call's cancel.
        self._stop_telemetry_reader(wait=True)
        if getattr(self, "_safe_citizen", None) is not None:
            self._safe_citizen.shut_down()
        if getattr(self, "_citizen_guard", None) is not None:
            self._citizen_guard.shut_down()
            self._guard_alert.close_alert()
        # The web workers (_WEB_WORKERS) are asked to stop with the rest
        # below and waited for only a moment (#801). The Battlestations link
        # worker's wait for the browser ends on its own cancel.
        if self._bs_link_worker is not None:
            self._bs_link_worker.cancel()

        # Clean up workers. The close is committed from here: every prompt
        # that could call it off has been answered, so nothing new may start
        # (#471, see _close_committed). A running extraction is asked to stop
        # now, ahead of the unbounded loader wait below, so its tool dies at
        # once; _stop_workers_for_close waits for it last.
        self._close_committed = True
        # The tray icon goes now, so a click on it cannot bring the window
        # back while the close waits for the workers with it hidden.
        self._tray.shut_down()
        self._request_stops_for_close()
        if self._loader_worker:
            self._loader_worker.quit()
            self._loader_worker.wait()

        AppSettings.set_window_state(self.saveState())
        # Geometry too, so the window reopens where and how the user left it.
        # saveGeometry() encodes the maximized/fullscreen flag alongside the
        # normal-state rectangle, so restoreGeometry() brings back both, and a
        # window left maximized doesn't reopen as a restored-down rectangle.
        AppSettings.set_window_geometry(self.saveGeometry())
        # And the monitor it is on, by what the monitor is: saveGeometry()
        # names it only by its place in Qt's screen list, which Windows can
        # reorder at the next start (see restore_window_state).
        screen = self.screen()
        if isinstance(screen, QScreen):
            AppSettings.set_window_screen(
                window_placement.encode_record(window_placement.screen_record(screen)))

        self._save_string_widths()

        # Last, once the window's state is saved: this hides the window while
        # a stopped extraction removes its working folder (#471).
        self._stop_workers_for_close()
        self._wait_for_web_workers()
        event.accept()

    # -- The String Editor: its strings, its filters and its editor ----------

    def _string_categories(self) -> set:
        """The categories the filters offer: the standard ones, even if no
        entries exist for them yet, plus any others found in the entries."""
        return {CATEGORY_SHIPS, "Ship Items", CATEGORY_MISSIONS, "Commodities", "Other",
                *(e.category for e in self.entries)}

    @timed
    def _show_loaded_strings(self) -> None:
        """Show the strings just loaded, in self.entries and the table's model,
        with the filters as they are. What was in the editor stays there, found
        again by its key. An open menu goes: its row may be another string's
        now."""
        if self._row_menu is not None:
            self._row_menu.close()
        self._read_mission_bp_descs()       # which title a description goes under
        self._list_model.set_source(
            self.entries,
            group_strings(self.entries, self._model.sort_keys, self._mission_bp_descs),
            AppSettings.get_favorite_prefix())
        self._ship_names = [i for i, e in enumerate(self.entries) if is_favoritable_ship(e)]
        self._edits_backed_up = False
        self._edited_states = {}
        self._show_in_editor(next(
            (i for i, e in enumerate(self.entries) if e.key == self._editing_key), None))
        categories = self._string_categories()
        self.string_filters.set_categories(categories)
        self.string_list.fit_columns(categories)
        self.apply_filters()
        self._pick_editing_row(in_view=True)
        # Re-fit the table's default layout now that there are real strings to
        # measure. No-op once the user has taken the columns over.
        self._invalidate_section_size_hints()
        QTimer.singleShot(0, self._apply_default_column_layout)

    def _filter_strings(self, filters) -> Matches:
        """The rows of the view that shows that pass *filters*."""
        in_list = self._string_view == AppSettings.STRING_VIEW_LIST
        return filter_strings(
            self.entries, self.default_values, filters, AppSettings.get_favorite_prefix(),
            self._bp_header(), self._list_model.groups if in_list else None)

    @pyqtSlot()
    @timed
    def apply_filters(self):
        """Show the strings that pass the filters in the view that shows, and
        on each filter how many rows it holds."""
        filters = self.string_filters.filters(self.filter_header.get_filter_texts())
        found = self._filter_strings(filters)
        if self._string_view == AppSettings.STRING_VIEW_LIST:
            self._list_model.set_rows(found.shown, search_words(filters.text))
            everything = filters.category == ALL_CATEGORIES
            self.string_list.show_columns(
                ships=(everything or filters.category == CATEGORY_SHIPS)
                and found.categories[CATEGORY_SHIPS] > 0,
                category=everything)
        else:
            self._model.set_filtered_indices(found.shown)
        self.string_filters.set_counts(found if self.entries else None)
        self._counts_are_old = False
        self._shown_strings = found.strings
        self._show_string_count()
        if self._editing_row() is None:
            self._show_in_editor(None)      # its row is gone, and so is it
        self._pick_editing_row()

    def _show_woven_texts(self) -> None:
        """Texts were changed in place (the [Owned] and [BP Complete] tags): show
        them in the list and the editor too. The table's model has been reset
        for it, which lost the row that was picked there."""
        self._list_model.notify_texts_changed()
        self._show_editing()
        if self._string_view == AppSettings.STRING_VIEW_TABLE:
            self._pick_editing_row(in_view=True)

    def _show_string_count(self) -> None:
        self.table_status_label.setText(
            tr("strings_tab.showing_count", shown=self._shown_strings, total=len(self.entries))
            if self.entries else tr("strings_tab.no_data"))

    def _shown_entry_indices(self) -> list:
        """Every string on the rows that show, in their order, as indices into
        self.entries. Copy Filtered and Export CSV take these."""
        if self._string_view == AppSettings.STRING_VIEW_LIST:
            return self._list_model.shown_entries()
        return [self._entry_index_for_row(row) for row in range(self._model.rowCount())]

    def _on_string_view_picked(self, view: str) -> None:
        AppSettings.set_string_view(view)
        self._change_string_view(view)

    def _change_string_view(self, view: str) -> None:
        """Show *view* in place of the other, with the same string picked."""
        self._show_string_view(view)
        self.apply_filters()
        self._pick_editing_row(in_view=True)

    def _show_list_for_tour(self) -> None:
        """Show what the tour's steps on this tab are about: the list, with a
        row picked that has a name and a description. The user's own view comes
        back when the tour ends."""
        if self._string_view != AppSettings.STRING_VIEW_LIST:
            self._change_string_view(AppSettings.STRING_VIEW_LIST)
        if self._editing is None:
            row = next((row for row in range(self._list_model.rowCount())
                        if len(self._list_model.group_at(row).parts()) > 1), 0)
            self.string_list.setCurrentIndex(self._list_model.index(row, LIST_NAME))

    def _show_string_view(self, view: str) -> None:
        """Show the list or the full table, with the filters it has. The list's
        order shows with the list."""
        self._string_view = view
        self.string_filters.set_view(view)
        self._string_views.setCurrentIndex(AppSettings.STRING_VIEWS.index(view))
        self._sort_box.setVisible(view == AppSettings.STRING_VIEW_LIST)

    def _on_string_sort_picked(self, _index: int) -> None:
        """An order picked above the list takes the place of a heading's."""
        self.string_sort.setMinimumContentsLength(0)
        self.string_list.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self._list_model.sort_by(self.string_sort.currentData())
        self._pick_editing_row()

    def _on_list_heading_picked(self, column: int, order: Qt.SortOrder) -> None:
        """A heading's order takes the place of the one picked above the list,
        whose box then names the heading."""
        if column < 0:
            return      # _on_string_sort_picked's own
        self._list_model.sort(column, order)
        self._name_picked_heading()
        self._pick_editing_row()

    def _name_picked_heading(self) -> None:
        column = self.string_list.horizontalHeader().sortIndicatorSection()
        if 0 <= column < self._list_model.columnCount():
            heading = self._list_model.headerData(column, Qt.Orientation.Horizontal)
            self.string_sort.setPlaceholderText(heading)
            self.string_sort.setCurrentIndex(-1)
            # The box does not count this one for its width.
            width = self.string_sort.fontMetrics().horizontalAdvance
            self.string_sort.setMinimumContentsLength(1 + width(heading) // width("X"))

    # -- which row is picked, and what that puts in the editor --

    def _string_rows_view(self) -> QTableView:
        """The view that shows."""
        return (self.string_list if self._string_view == AppSettings.STRING_VIEW_LIST
                else self.table)

    def _editing_row(self) -> Optional[int]:
        """The row of the string in the editor in the view that shows."""
        if self._editing is None:
            return None
        if self._string_view == AppSettings.STRING_VIEW_LIST:
            return self._list_model.row_of_entry(self._editing)
        return self._model.source_row_for_entry_index(self._editing)

    def _pick_editing_row(self, in_view: bool = False) -> None:
        """Pick the row of the string in the editor, now that the rows are in
        another order or others show. They start at the top, where a search
        has its best matches, or where that row is *in_view*."""
        view, row = self._string_rows_view(), self._editing_row()
        column = LIST_NAME if view is self.string_list else COL_KEY
        self._picking = True
        try:
            if row is None:
                view.clearSelection()
                view.setCurrentIndex(QModelIndex())
            else:
                view.setCurrentIndex(view.model().index(row, column))
        finally:
            self._picking = False
        if in_view and row is not None:
            view.scrollTo(view.currentIndex())
        else:
            view.scrollToTop()

    def _on_table_row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        """Another row of the table is picked: its string goes in the editor."""
        if not self._picking:
            self._show_in_editor(
                self._entry_index_for_row(current.row()) if current.isValid() else None)

    def _on_list_row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        """Another row of the list is picked: of its strings, the part last
        picked goes in the editor, or the description when the words searched
        for are only found in that."""
        if self._picking:
            return
        group = self._list_model.group_at(current.row()) if current.isValid() else None
        if group is None:
            self._show_in_editor(None)
            return
        part = (PART_DESCRIPTION if self._list_model.found_in_description(group)
                else self._picked_part)
        self._show_in_editor(dict(group.parts()).get(part, group.main()))

    def _on_list_cell_pressed(self, index: QModelIndex) -> None:
        """A press on a row's name or its description is on that string."""
        if index.column() in (LIST_NAME, LIST_DESCRIPTION):
            self._on_editor_part_picked(self._list_model.part_for_cell(index))

    def _show_in_editor(self, entry_idx: Optional[int]) -> None:
        """Put a string in the editor, or nothing."""
        self._editing = entry_idx
        self._editing_key = "" if entry_idx is None else self.entries[entry_idx].key
        self._show_editing()

    def _show_editing(self) -> None:
        """Show the string in the editor as it is now."""
        view = None if self._editing is None else self._string_view_of(self._editing)
        if self._typing:
            self.string_editor.update_string(view)
        else:
            self.string_editor.show_string(view)

    def _string_view_of(self, entry_idx: int) -> StringView:
        """What the editor shows of a string."""
        entry, prefix = self.entries[entry_idx], AppSettings.get_favorite_prefix()
        group = self._list_model.group_of_entry(entry_idx)
        favorite, order, _name = split_ship_name(entry.custom_value, prefix)
        ship = is_favoritable_ship(entry)
        return StringView(
            title=self._list_model.name_of_entry(entry_idx),
            category=entry.category,
            key=entry.key,
            text=entry_text(entry, prefix),
            default=self.default_values.get(entry.key, ""),
            status=entry.status,
            edited=bool(entry.custom_value),
            part=next(part for part, i in group.parts() if i == entry_idx),
            parts=tuple(part for part, _i in group.parts()),
            favorite=favorite if ship else None,
            order=order if ship else "",
            preview=self._preview_of(entry_idx, group),
        )

    def _preview_of(self, entry_idx: int, group) -> str:
        """How a string reads in game: a ship's name in the ship list, a
        description under its title, anything else as it is."""
        def shown(e):
            return e.custom_value or e.original_value

        entry = self.entries[entry_idx]
        if is_favoritable_ship(entry):
            return self._ship_list_preview(entry_idx)
        title_idx, title = group.name if group.name is not None else group.title, ""
        if not (title_idx is None or group.description is None or entry_idx == group.short):
            entry, title = self.entries[group.description], shown(self.entries[title_idx])
        return preview_html(shown(entry), title, _journal_stamp_for_entry(entry),
                            light=is_light(self.palette()))

    def _ship_list_preview(self, entry_idx: int) -> str:
        """The top of the in-game ship list, which goes by name: the ships with
        a star or a number, and this one among them."""
        prefix, names = AppSettings.get_favorite_prefix(), []
        for i in self._ship_names:
            entry = self.entries[i]
            favorite, order, _name = split_ship_name(entry.custom_value, prefix)
            if favorite or order or i == entry_idx:
                names.append(((entry.custom_value or entry.original_value), i))
        names.sort(key=lambda name: name[0].lower())
        palette = self.palette()
        back = palette.color(QPalette.ColorRole.AlternateBase)
        accent = QColor(get_title_color())
        return ship_list_html([name for name, _i in names],
                              next(at for at, (_name, i) in enumerate(names) if i == entry_idx),
                              accent.name(), back.name(), blend(back, accent, .25))

    # -- a change to a string --

    def _set_custom_value(self, entry_idx: int, value: str) -> None:
        """Make *value* the user's own text for a string, "" for none."""
        entry = self.entries[entry_idx]
        if value == entry.custom_value:
            return
        entry.custom_value = value
        # Without one, the row reads as a load would show it (#531).
        entry.status = "Modified" if value else status_without_override(entry, self.default_values)
        # Notify the model — the views, the editor and the rest follow.
        self._model.notify_entry_changed(entry_idx)

    def _on_entry_changed(self, entry_idx: int) -> None:
        """What follows every change to a string, wherever it was made: a cell,
        a star, the editor, or another PC's edit that Smart Sync brought."""
        self._list_model.notify_entry_changed(entry_idx)
        self._show_editing()
        self._mark_apply_dirty()
        # More typing in the same string leaves it in the same filters.
        entry = self.entries[entry_idx]
        state = entry.status, entry.custom_value.startswith(AppSettings.get_favorite_prefix())
        if self._edited_states.get(entry_idx) != state:
            self._edited_states[entry_idx] = state
            self._counts_are_old = True
        self._edits_timer.start()

    def _on_editor_text(self, text: str) -> None:
        """The editor's text box now holds *text*. The text that is there
        without one of the user's own is none of their own, and a ship keeps
        its star and its number, which the box leaves out."""
        entry = self.entries[self._editing]
        if is_favoritable_ship(entry):
            value = set_ship_name(entry.custom_value, entry.original_value,
                                  AppSettings.get_favorite_prefix(), text)
        else:
            value = "" if text == entry.original_value else text
        self._typing = True
        try:
            self._set_custom_value(self._editing, value)
        finally:
            self._typing = False

    def _reset_in_editor(self) -> None:
        """Reset to Original in the editor: the text first, through its box, so
        Undo there brings it back, then whatever else there is."""
        self.string_editor.replace_text(self.entries[self._editing].original_value)
        self.reset_to_original(self._editing)

    def _on_editor_part_picked(self, part: str) -> None:
        """Another of the row's strings goes in the editor: its name, its short
        name or its description."""
        self._picked_part = part
        group = self._list_model.group_of_entry(self._editing)
        self._show_in_editor(dict(group.parts())[part])
        if self._string_view == AppSettings.STRING_VIEW_TABLE:
            self._pick_editing_row(in_view=True)        # a row of its own

    def _on_editor_order_picked(self, order: str) -> None:
        entry = self.entries[self._editing]
        self._set_custom_value(self._editing, set_order(
            entry.custom_value, entry.original_value, AppSettings.get_favorite_prefix(), order))

    # How long after the last edit the user is taken to have stopped: a pause
    # in the typing, not every key.
    _EDITS_PAUSE_MS = 1500

    def _on_edits_pause(self) -> None:
        """The filters' counts follow the edits, and so does user.ini. The rows
        stay as they are until a filter is changed: an edit must not take its
        own row away."""
        if self._counts_are_old and not self._close_committed:
            self._counts_are_old = False
            self.string_filters.set_counts(self._filter_strings(
                self.string_filters.filters(self.filter_header.get_filter_texts())))
        self._save_edits()

    def _save_edits(self) -> None:
        """Write the edits to user.ini once the user has stopped making them, so
        a crash loses none. Only Apply and a normal close wrote them before.

        Later instead while a load runs or a box is open, which may be about to
        read or replace user.ini. Not at all when the table was read from
        another user.ini than the one in use (a channel switch on its way),
        holds nothing that is not saved, or may not have been able to read the
        file (``_may_autosave``). user.ini as it was before them is
        kept as a snapshot once for each load or Apply: one for every pause
        would soon push the older ones out.
        """
        if self._close_committed or self._suppress_user_ini_autosave:
            return
        if self._loader_worker is not None or QApplication.activeModalWidget() is not None:
            self._edits_timer.start()
            return
        if (self._saved_overrides_source != AppSettings.get_source_path(AppSettings.SOURCE_USER)
                or not self._snapshot_pending_user_edits()):
            return
        from src.utils.user_ini_manager import save_user_ini
        path = AppSettings.get_user_ini_path()
        if not self._may_autosave(path):
            return
        try:
            save_user_ini(self.entries, path, backup=not self._edits_backed_up)
        except Exception:
            return      # save_user_ini has logged it, and Apply and closing try again
        self._edits_backed_up = True
        self._remember_saved_overrides(self.entries)

    def _may_autosave(self, path: Path) -> bool:
        """Whether the edits may be written to *path*, user.ini, without the
        user asking: after a pause in them, or at close.

        ``should_autosave_user_ini`` never empties a file that holds some,
        since a table with none may be one that could not read them (1.3.0).
        Where the record (#531) says the table did read them from that file,
        and something in it was changed since, the user cleared them.
        """
        from src.utils.user_ini_manager import should_autosave_user_ini
        if (self._saved_overrides and Path(self._saved_overrides_source) == path
                and self._snapshot_pending_user_edits()):
            return True
        return should_autosave_user_ini(self.entries, path)

    def _entry_index_for_row(self, row: int) -> int:
        """Map a visual table row to an index into self.entries."""
        return self._model.entry_index_for_row(row)

    @pyqtSlot()
    def _on_grouped_sort(self):
        """Apply grouped sort by Key column."""
        self._model.set_grouped_sort(True)
        self._model.sort(COL_KEY, Qt.SortOrder.AscendingOrder)
        self._pick_editing_row()

    @pyqtSlot()
    def clear_filters(self):
        """Clear all filters."""
        self.filter_header.clear_all()
        self.string_filters.clear()

    @pyqtSlot()
    def copy_filtered_to_clipboard(self):
        """Copy all visible filtered rows to clipboard (tab-separated)."""
        lines = []
        lines.append("Key\tOriginal Value\tCurrent Value\tCustom Value\tStatus")

        for entry_idx in self._shown_entry_indices():
            entry = self.entries[entry_idx]
            lines.append("\t".join((
                entry.key, self.default_values.get(entry.key, ""), entry.original_value,
                entry.custom_value, entry.status)))

        if len(lines) <= 1:
            QMessageBox.information(self, tr("dialogs.copy_filtered_title"), tr("dialogs.copy_filtered_empty"))
            return

        text_to_copy = "\n".join(lines)
        try:
            import pyperclip
            pyperclip.copy(text_to_copy)
            QMessageBox.information(self, tr("dialogs.copy_filtered_title"), tr("dialogs.copy_filtered_done", count=len(lines) - 1))
        except Exception as e:
            QMessageBox.warning(self, tr("dialogs.copy_error_title"), tr("dialogs.copy_error_body", error=e))

    def show_context_menu(self, view: QTableView, position):
        """Show right-click context menu on a row of the list or the table."""
        index = view.indexAt(position)
        if not index.isValid():
            return
        if view is self.string_list:
            entry_idx = self._list_model.entry_for_cell(index)
            name_idx = self._list_model.group_at(index.row()).main()
            text = self._list_model.whole_text(index)

            def edit():
                self.edit_string(entry_idx)
        else:
            entry_idx = name_idx = self._entry_index_for_row(index.row())
            text = index.data(Qt.ItemDataRole.DisplayRole)

            def edit():
                self.edit_cell(index.row())

        # What a row can be a favorite by is its name.
        entry = self.entries[name_idx]
        prefix = AppSettings.get_favorite_prefix()
        is_favorite = entry.custom_value.startswith(prefix)

        menu = QMenu(self)
        menu.addAction(tr("strings_tab.context_copy_cell"), lambda: self.copy_cell(text))
        menu.addAction(tr("strings_tab.context_copy_key"), lambda: self.copy_key(entry_idx))
        menu.addSeparator()
        menu.addAction(tr("strings_tab.context_edit"), edit)
        menu.addAction(tr("strings_tab.context_reset_to_original"), lambda: self.reset_to_original(entry_idx))
        menu.addSeparator()
        menu.addAction(tr("strings_tab.context_copy_all_filtered"), lambda: self.copy_filtered_to_clipboard())

        if is_favoritable_ship(entry):
            menu.addSeparator()
            if is_favorite:
                menu.addAction(tr("strings_tab.context_remove_favorite"), lambda: self.toggle_favorite(name_idx))
            else:
                menu.addAction(tr("strings_tab.context_add_favorite"), lambda: self.toggle_favorite(name_idx))
        elif prefix and is_favorite:
            # Pre-#329 builds let any Ships row be favorited, so a stranded
            # prefix can sit on a row that is no longer favoritable (still
            # applied to the game text). Keep a removal path for those rows;
            # adding stays name-row only.
            menu.addSeparator()
            menu.addAction(tr("strings_tab.context_remove_favorite"), lambda: self.toggle_favorite(name_idx))

        # indexAt's position, and the signal's, is in the view's viewport,
        # which starts below the headings.
        self._row_menu = menu
        menu.exec(view.viewport().mapToGlobal(position))
        self._row_menu = None

    def edit_cell(self, row: int):
        """Edit custom value cell."""
        self.table.edit(self._model.index(row, COL_CUSTOM))

    def _finish_open_cell(self) -> None:
        """Take what is in a cell of the full table that is still open, as a click
        anywhere else does."""
        if self.table.state() == QAbstractItemView.State.EditingState:
            self.table.setFocus()

    def edit_string(self, entry_idx: int):
        """Go on to the editor with a string."""
        self._show_in_editor(entry_idx)
        self._focus_in_editor(self.string_editor.text)

    def _focus_in_editor(self, box: QWidget) -> None:
        """Put the keyboard in one of the editor's boxes, wherever it is."""
        self.string_editor.window().activateWindow()
        box.setFocus()

    def reset_to_original(self, entry_idx: int):
        """Reset custom value to original."""
        self._set_custom_value(entry_idx, "")

    def copy_cell(self, text: str):
        """Copy a cell's text to clipboard."""
        if text:
            import pyperclip
            try:
                pyperclip.copy(text)
            except Exception:
                pass

    def copy_key(self, entry_idx: int):
        """Copy key to clipboard."""
        if entry_idx >= len(self.entries):
            return
        import pyperclip
        key = self.entries[entry_idx].key
        try:
            pyperclip.copy(key)
            self.statusBar().showMessage(tr("strings_tab.copied_key", loc_key=key))
        except ImportError:
            self.statusBar().showMessage(tr("strings_tab.pyperclip_missing"))

    @pyqtSlot(QModelIndex)
    def _on_list_cell_clicked(self, index: QModelIndex):
        """A click on a ship's star makes it a favorite, or no longer one. One
        on its number goes on to the editor's box for that."""
        if index.column() == LIST_STAR:
            self.toggle_favorite(self._list_model.group_at(index.row()).main())
        elif index.column() == LIST_ORDER:
            self._edit_ship_number(index)

    @pyqtSlot(QModelIndex)
    def _on_list_cell_activated(self, index: QModelIndex):
        """A double-click on a row, or Enter, goes on to the editor with the
        string that is there."""
        if index.column() == LIST_STAR or self._editing is None:
            return
        if index.column() != LIST_ORDER or not self._edit_ship_number(index):
            self.edit_string(self._editing)

    def _edit_ship_number(self, index: QModelIndex) -> bool:
        """Go on to the editor's box for the number of the ship on a row.
        Nothing else has one, and this is then False."""
        if not is_favoritable_ship(self.entries[self._list_model.group_at(index.row()).main()]):
            return False
        self._on_editor_part_picked(PART_NAME)
        self._focus_in_editor(self.string_editor.order_box)
        self.string_editor.order_box.selectAll()
        return True

    @pyqtSlot(QModelIndex)
    def _on_cell_clicked(self, proxy_index: QModelIndex):
        """Handle cell clicks — COL_STAR toggles favorite (Ships).

        The Owned column (COL_OWNED) is a read-only indicator: ownership is now
        managed by the Blueprint Tracker tab, not by clicking the star here.
        """
        if proxy_index.column() == COL_STAR:
            entry_idx = self._entry_index_for_row(proxy_index.row())
            if is_favoritable_ship(self.entries[entry_idx]):
                self.toggle_favorite(entry_idx)

    @pyqtSlot(QModelIndex)
    def _on_cell_double_clicked(self, proxy_index: QModelIndex):
        """Double-click on Current Value copies it to Custom Value and opens
        the Custom Value cell for editing with the cursor at the start."""
        if proxy_index.column() != COL_CURRENT:
            return
        entry_idx = self._entry_index_for_row(proxy_index.row())
        if entry_idx >= len(self.entries):
            return
        entry = self.entries[entry_idx]
        current_value = entry.original_value or ""
        if not current_value:
            return
        entry.custom_value = current_value
        entry.status = "Modified"
        self._model.notify_entry_changed(entry_idx)
        # Open the Custom Value editor with cursor at the beginning
        self._custom_value_delegate.set_cursor_at_start(True)
        custom_index = self._model.index(proxy_index.row(), COL_CUSTOM)
        self.table.setCurrentIndex(custom_index)
        self.table.edit(custom_index)

    def _bp_header(self) -> "str | None":
        """The user's configured "blueprints" mission header, or None when it
        has never been renamed (#353).

        Every matcher that has to recognise a blueprint section needs this, and
        all of them must agree: the metadata scan, the owned re-weave, the
        String Editor's BP filter, and the Apply-to-Game write path. Reading it
        through one accessor is what keeps a fifth caller from being added with
        a different key by mistake.

        Read fresh on every call rather than cached. The header is editable in
        the Enhancements tab mid-session, so a cached copy would need
        invalidating from that edit, and a stale one means the tracker quietly
        stops matching the text the generator is now writing. The read is a
        settings lookup on paths that already do far more work than that.
        """
        return AppSettings.get_mission_headers().get("blueprints")

    def _rebuild_blueprint_metadata(self):
        """#157 follow-up: scan loaded strings once to build the blueprint-item
        metadata (eligible names + per-item mission/type/class/size/grade) the
        Blueprints shuttle filters on. Pure function of the loaded strings, so
        it runs on load — not on every owned-toggle (that path re-partitions
        the cached result)."""
        from src.utils.blueprint_meta import build_blueprint_metadata, item_name_sets
        from src.utils.owned_items import enclosings_from_tag_configs
        tag_configs = AppSettings.get_all_tag_configs()
        enclosings = enclosings_from_tag_configs(tag_configs)
        bp_header = self._bp_header()
        self._bp_names_by_desc = {}
        self._item_tagged_names = {}
        self._item_names_written = {}
        # First: the record also names the missions of a blueprint whose
        # mission the keys alone do not give away.
        self._read_mission_bp_descs()
        self._blueprint_meta = build_blueprint_metadata(
            self.entries, enclosings=enclosings,
            default_values=self.default_values, bp_header=bp_header,
            names_by_desc=self._bp_names_by_desc,
            tagged_names=self._item_tagged_names,
            title_descs=self._mission_bp_descs,
            written_names=self._item_names_written,
            component_tag=tag_configs.get("components"),
        )
        self._bp_listed_names = frozenset().union(*self._bp_names_by_desc.values())
        self._bp_item_names = set(self._blueprint_meta)
        # Deliberately broader than _bp_item_names -- every real item name
        # this install knows about, not just ones currently offered as a
        # mission reward. See known_item_names' and repair_foreign_owned_
        # names' docstrings for why recovery must anchor on this wider set.
        self._known_item_names, short_labels, self._item_names_by_key = item_name_sets(
            self.entries, enclosings=enclosings,
            default_values=self.default_values,
        )
        # #638: the tracker's names are real item names too, and not all in
        # the loaded language (mission rewards stay English on every
        # language). Without them a French load read an owned "A03 Sniper
        # Rifle" as unknown, and the #372 recovery could fold it into a
        # shorter French name it happens to end with.
        self._known_item_names |= self._bp_item_names
        # #570: a label's text that the Blueprint Tracker offers as a
        # blueprint stays, since the user can mark that owned.
        self._short_label_names = short_labels - self._bp_item_names
        if hasattr(self, "blueprint_tracker_tab"):
            self.blueprint_tracker_tab.set_known_item_names(
                self._known_item_names, self._can_tell_unknown_names(),
                self._item_names_written)
        self._repair_foreign_owned_names()
        # #416: a scan that finished before any strings had loaded left the
        # starter blueprints pending. Strings are loaded now, so name them.
        _seeded, pending = AppSettings.get_default_blueprints_seed()
        if pending:
            added = self._seed_default_owned_blueprints()
            if added:
                # That scan's own report went out before these existed, so
                # they are reported later, once the load is over (see
                # _queue_deferred_starter_report).
                self._deferred_starter_report = sorted(
                    set(self._deferred_starter_report) | added
                )

    def _queue_deferred_starter_report(self) -> None:
        """Queue the report for starters a load added (#416). The last step
        but one of both load paths: anything earlier can still open a modal
        dialog (the enhancement categories prompt, for one) whose event loop
        would run a call queued sooner, putting the report on top of it. Only
        _queue_asks_after_the_job (#483) follows, and its flush waits while
        any modal box, this report's included, is open."""
        if self._deferred_starter_report:
            QTimer.singleShot(0, self._flush_deferred_starter_report)

    def _flush_deferred_starter_report(self) -> None:
        """Report starters a load added for a deferred seed (#416), the way a
        silent auto-scan does (that is almost always the scan that deferred
        them). Waits while a long job runs, since its status text or dialog
        would bury the message: an extraction, an enhancements generation, a
        Simple-mode run or another load. Each of those normally ends in a
        reload, whose own last steps queue this again. After one that failed
        or was stopped, the report waits for the next load (the starters are
        already in Owned, only the notice waits). Never while closing."""
        names = self._deferred_starter_report
        if not names or self._close_committed:
            return
        if (self._loader_worker is not None or self._enhancements_worker is not None
                or self._forge_worker is not None or self._p4k_worker is not None
                or self._simple_run_active):
            return
        self._deferred_starter_report = []
        self._report_blueprints_added(names, silent=True)

    def _ask_after_the_job(self, ask) -> None:
        """Put off a startup question a running job would make unsafe (#483):
        the OneDrive warning's Move would pull the data folder out from under
        it, and the post-import Apply Now would be refused. *ask* is called
        again, once, after the load that ends the job (each normally ends in
        one, see _flush_deferred_starter_report), and asks again itself if a
        job runs by then."""
        if ask not in self._asks_after_the_job:
            self._asks_after_the_job.append(ask)

    # How often a put-off question looks again while a modal box is open.
    _ASK_AFTER_MODAL_RETRY_MS = 250

    def _queue_asks_after_the_job(self) -> None:
        """Queue the questions a job put off. The last step of both load
        paths, right after _queue_deferred_starter_report and for its reason.
        That report can itself open a box, so the flush also waits while any
        modal box is open."""
        if self._asks_after_the_job:
            QTimer.singleShot(0, self._flush_asks_after_the_job)

    def _flush_asks_after_the_job(self) -> None:
        """Ask the questions a job put off, once nothing that could start or
        hold one is going: an extraction, a generation, a Simple-mode run or
        a load. Never while closing. After a job that failed or was stopped
        they wait for the next load; each is asked at the next start anyway,
        since the OneDrive warning comes at every start until it is answered
        and the post-import flag is kept until then.

        While a modal box is open it looks again shortly instead: a question
        asked then opened on top of it, inside its event loop. That was the
        new-blueprints summary the load's report can open, or closeEvent's
        unapplied-changes prompt before the close is final, where an Apply
        Now would start a run the exit then stopped, losing the offer."""
        if not self._asks_after_the_job or self._close_committed:
            return
        if self._loader_worker is not None or self._job_running() or self._simple_run_active:
            return
        if QApplication.activeModalWidget() is not None:
            QTimer.singleShot(self._ASK_AFTER_MODAL_RETRY_MS, self._flush_asks_after_the_job)
            return
        asks, self._asks_after_the_job = self._asks_after_the_job, []
        while asks and self._update_download_worker is None:
            asks.pop(0)()
        # Update now was the answer to one: the app closes for it, and an
        # answer to the rest would be lost. They wait for the next load, or
        # the next start.
        self._asks_after_the_job = asks + self._asks_after_the_job

    def _seed_default_owned_blueprints(self) -> set:
        """Add the starter blueprints to the Owned set, once (#416).

        Every player owns ``blueprint_meta.DEFAULT_OWNED_BLUEPRINTS`` from
        their first fabricator, but the game never logs receiving them and no
        mission offers them, so no scan can find them. Called when a log scan
        finishes (``_finish_blueprint_scan_queue``), so they arrive with the
        player's first scan, and from ``_rebuild_blueprint_metadata`` while a
        seed is pending.

        One-shot per item, recorded by loc key: a starter the user moves back
        to Available stays there, and a starter declared in a later release
        still reaches Owned on that user's next scan. The names come from the
        loaded strings (the selected language and the game's own wording), so
        a scan that finishes before any strings have loaded (the startup
        auto-scan can) only marks the seed pending, and the next metadata
        rebuild finishes it.

        Returns the names it added to the Owned set: empty when every starter
        was already recorded, the seed is still pending, or the new ones were
        already owned. Never raises, since it runs at the end of a scan and
        inside a load, and a failure here must break neither. A failed seed
        records nothing, so the next scan tries again.
        """
        try:
            from src.utils.blueprint_meta import (
                DEFAULT_OWNED_BLUEPRINTS, default_owned_blueprints,
            )

            seeded, pending = AppSettings.get_default_blueprints_seed()
            new_keys = {key for key, _ in DEFAULT_OWNED_BLUEPRINTS} - seeded
            if not new_keys:
                return set()
            if not self.entries:
                if not pending:
                    AppSettings.set_default_blueprints_seed(seeded, pending=True)
                    logger.info(
                        "Starter blueprints: no strings loaded yet, adding them "
                        "once they load (#416)"
                    )
                return set()

            from src.utils.owned_items import enclosings_from_tag_configs

            enclosings = enclosings_from_tag_configs(AppSettings.get_all_tag_configs())
            names = {
                nm for key, nm in default_owned_blueprints(
                    self.entries, enclosings=enclosings,
                    default_values=self.default_values,
                )
                if key in new_keys
            }
            owned = AppSettings.get_owned_items()
            added = names - owned
            if added:
                AppSettings.set_owned_items(owned | added)
            # Every new key is recorded, including one whose name came out the
            # same as another starter's and so had no name of its own to add.
            AppSettings.set_default_blueprints_seed(seeded | new_keys, pending=False)
            logger.info(
                f"Starter blueprints: added {len(added)} of {len(names)} to the "
                f"Owned list (#416)"
            )
            return added
        except Exception:
            logger.exception("Starter blueprints: could not add them to the Owned list (#416)")
            return set()

    def _repair_foreign_owned_names(self) -> None:
        """Clean up the owned set's names on every load: names another editor
        left (#372), items' short labels (#570) and names saved in another
        language (#569).

        The scan-time fix only helps the next scan. A user who already imported
        foreign-formatted names has them sitting in the owned set, and
        re-scanning re-reads the same old logs, so nothing they can do from the
        UI clears it -- the reporter deleted every Smart Citizen folder and
        reinstalled, and the broken names came straight back.

        Runs after the catalogue is rebuilt, since that is what recovery
        anchors on -- ``_known_item_names``, not ``_bp_item_names``: see
        ``owned_items.repair_foreign_owned_names``'s docstring for why the
        narrower Blueprint Tracker set caused this same step to silently
        delete real owned items that had simply rotated out of every
        mission's current reward pool. Writes only when something actually
        changed, so the normal case costs one set comparison and no settings
        write. An unrecoverable name is left exactly as-is rather than
        dropped: it may be a real item this install simply cannot see right
        now, and silently deleting a user's owned marks is worse than
        leaving one unmatched.

        The one name it drops without a match is an item's short label
        (#570, ``self._short_label_names``): before #570 the catalogue held
        the labels, so this repair, a scan or an import could save an old
        logged name as one (an armour set's name on its own), and a label is
        no item anyone owns. That runs first, before the #372 repair.

        Then a name saved in another language is renamed through its loc key
        (#569, ``owned_items.rename_across_languages``) to the name the
        Blueprint Tracker lists for its item, or else to its name in the
        loaded strings (#638: mission rewards keep their English names on
        every language, so the tracker's name wins), which is how a language
        switch renames the Owned set: the load after the switch runs this.
        It comes before the #372 repair, which would otherwise read an old
        language's name as decorated and could fold it into a shorter item
        whose name it happens to end with. The label drop keeps a label's
        text that another language uses as an item's own name, for this
        rename: the Spanish file keeps the S-38's short label as "S-38
        Pistol", the pistol's English name.

        Wrapped defensively: by the time this runs, ``self.entries`` has
        already loaded successfully, so a failure in this ancillary cleanup
        step must never surface as a load/merge failure to the caller -- it
        should log and leave the owned set untouched instead.
        """
        catalogue = self._known_item_names
        if not catalogue:
            return
        try:
            from src.utils.owned_items import drop_short_labels, repair_foreign_owned_names

            owned = AppSettings.get_owned_items()
            # A label's text another language uses as an item's own name is
            # kept for the rename below (#569, drop_short_labels), and while
            # a language's file went unread, every label waits for a load
            # that reads it.
            complete = self._language_tables_complete()
            kept, dropped = drop_short_labels(
                owned, self._short_label_names,
                self._other_language_item_keys() if complete else None,
            )
            if not complete and owned & self._short_label_names:
                logger.info(
                    "Owned set: short labels kept for a later load, since another "
                    "language's base.ini was not read (#569, #570)"
                )
            kept, moved = self._rename_from_other_languages(kept, "Owned set")
            repaired, renamed = repair_foreign_owned_names(kept, catalogue)
            if not dropped and not moved and not renamed:
                return
            for nm in sorted(dropped):
                logger.info(
                    f"Owned set: dropped {nm!r}, an item's short label that an earlier "
                    f"name repair saved (#570)"
                )
            for nm, real in renamed.items():
                if real is not None:
                    logger.info(
                        f"Owned set: repaired {nm!r} -> {real!r} (left by another "
                        f"localization editor, #372)"
                    )
                else:
                    logger.info(
                        f"Owned set: dropped {nm!r} as an already-owned duplicate (#372)"
                    )
            AppSettings.set_owned_items(repaired)
            logger.info(
                f"Owned set: {len(owned)} entries repaired to {len(repaired)} (#372, #569, #570)"
            )
        except Exception:
            logger.exception(
                "Owned-set repair failed (#372, #569, #570); leaving owned set untouched"
            )

    def _can_tell_unknown_names(self) -> bool:
        """Whether an owned name that is no loaded item's is one no item has:
        not on a test channel, whose items are not the ones the logs are about
        (#446), nor while another language's file went unread (#569), whose
        name it may be."""
        return (AppSettings.get_active_channel() in _SCANNED_CHANNELS
                and self._language_tables_complete())

    def _is_unknown_name(self, name: str) -> bool:
        """Whether no item has the owned *name*, as far as can be told."""
        return (bool(self._known_item_names) and name not in self._known_item_names
                and self._can_tell_unknown_names())

    def _other_item_names(self) -> list:
        """Every other name an item may have been logged under, each mapped to
        its loc keys, for ``owned_items.rename_across_languages``: the other
        languages' (``_other_language_item_keys``), the ones the game has
        changed since (``blueprint_meta.RENAMED_ITEMS``), the ones Round
        brackets were cut off and the player's own from the String Editor."""
        from src.utils.blueprint_meta import (
            custom_item_keys, former_item_keys, misread_item_keys,
        )
        from src.utils.owned_items import enclosings_from_tag_configs
        enclosings = enclosings_from_tag_configs(AppSettings.get_all_tag_configs())
        return [*self._other_language_item_keys(), former_item_keys(),
                misread_item_keys(self._item_names_by_key, getattr(self, "_bp_item_names", ())),
                custom_item_keys(self.entries, enclosings)]

    def _other_language_item_keys(self) -> list:
        """The other languages' item names, each mapped to its loc keys
        (``blueprint_meta.item_keys_by_name``), which
        ``owned_items.rename_across_languages`` traces an owned name back
        through (#569): one cached base.ini per language but the loaded one
        (``blueprint_meta.other_language_files``), as the last load read
        them into ``_language_name_tables``.

        Reads no file. The async load reads them on its worker's thread
        (``FileLoaderWorker``) and a synchronous reload on a thread of their
        own (``workers.LanguageNameTablesRead``), each only once a session
        per file unless the file changes, so neither a load, a scan, an
        import nor the overlay's live watch reads one on the GUI thread.
        """
        return [table for _stamp, table in self._language_name_tables.values()]

    def _language_tables_complete(self) -> bool:
        """True when the last load read every other language's file it chose
        (#569). A file it could not read, or a failure that left unknown which
        files to read, has an entry with no stamp: whether an owned short
        label is that language's item name is then unknown, so the #570 label
        drop waits for a load that reads it (a Spanish load would otherwise
        drop "S-38 Pistol", the pistol's English name, whenever the English
        file was held by another program at the session's first load)."""
        return all(stamp is not None for stamp, _table in self._language_name_tables.values())

    def _rename_from_other_languages(self, names, what: str) -> "tuple[set, dict]":
        """*names*, each one an item had in another language, before the game
        changed it or in the player's own edits (``_other_item_names``),
        renamed through its loc key to the name the Blueprint Tracker lists
        for its item, or else to its name in the
        loaded strings (#569, #638, ``owned_items.rename_across_languages``):
        mission rewards keep their English names on every language, so the
        tracker's name wins. Each rename is logged at INFO under *what*.
        Returns ``(names, {old: new})``. Shared by the load's Owned-set
        repair, a scan's log names and Import Owned Blueprints, so all three
        rename alike."""
        from src.utils.owned_items import rename_across_languages

        result, renamed = rename_across_languages(
            set(names), self._known_item_names, self._other_item_names(),
            self._item_names_by_key, getattr(self, "_bp_item_names", ()),
        )
        for nm, new in renamed.items():
            logger.info(
                f"{what}: renamed {nm!r} -> {new!r}, its name in the tracker or the "
                f"loaded language (#569, #638)"
            )
        return result, renamed

    def _rename_imported_names(self, names) -> "tuple[set, dict]":
        """Import Owned Blueprints' names, renamed as a load renames the Owned
        set (#569), so a list exported while another language was loaded
        matches the loaded language's blueprints. Returns ``(names, {old:
        new})``: the tab lists a name it still cannot match as the file
        spells it. Handed to the Blueprint Tracker tab, which cannot see the
        loaded strings."""
        return self._rename_from_other_languages(names, "Import Owned Blueprints")

    def _read_mission_bp_descs(self) -> None:
        """Read the generator's record of each blueprint mission's
        descriptions (blueprint_meta.MISSION_BLUEPRINT_DESCS_FILE) for the
        [BP Complete] title tag, from the folder the loaded enhancements come
        from, named without making it. A small file (a few hundred titles),
        read again only when its size or modified time changed since the
        last load. Missing until the first generation that writes it, which
        leaves every title without the tag.

        Only reads. A missing or old record is never filled in from here by
        starting a generation or reading DataForge: this runs on every load,
        and the record is right again after the user's next generation (see
        MISSION_BLUEPRINT_DESCS_FILE for why the generator owns it)."""
        from src.utils.blueprint_meta import (
            MISSION_BLUEPRINT_DESCS_FILE, read_mission_blueprint_descs,
        )
        path = AppSettings.get_base_ini_leaf().parent / MISSION_BLUEPRINT_DESCS_FILE
        try:
            st = path.stat()
            key = (str(path), st.st_size, st.st_mtime_ns)
        except OSError:
            key = (str(path), None, None)
        if key == self._mission_bp_descs_key:
            return
        self._mission_bp_descs_key = key
        self._mission_bp_descs = read_mission_blueprint_descs(path) if key[1] is not None else {}
        if self._mission_bp_descs:
            logger.info(
                f"[BP Complete]: {len(self._mission_bp_descs)} blueprint missions from {path}"
            )
        else:
            logger.info(f"[BP Complete]: no mission record at {path} until the next generation")

    def _bp_complete_record(self, owned) -> dict:
        """The generator's mission record (_read_mission_bp_descs) while the
        General Tags switch is on and something is owned, else empty: with
        nothing to check, neither the table nor Apply scans for the tag."""
        if not owned or not self._mission_bp_descs:
            return {}
        if not AppSettings.get_mission_title_tags()[AppSettings.MISSION_TITLE_TAG_BP_COMPLETE]:
            return {}
        return self._mission_bp_descs

    def _bp_complete_titles(self, owned) -> frozenset:
        """Title keys the table tags [BP Complete]: missions whose every
        blueprint is in *owned*, while the General Tags switch is on. Built
        from the last load's strings (_rebuild_blueprint_metadata). A set
        check over a few hundred titles, cheap enough for every Owned change,
        which is why it works from the generator's record and never from
        DataForge. Apply works the titles out again from the strings it
        writes (_merge_for_apply), which match these once the load is current."""
        record = self._bp_complete_record(owned)
        if not record:
            return frozenset()
        from src.utils.owned_items import complete_mission_titles
        return complete_mission_titles(record, self._bp_names_by_desc, owned)

    def _recompute_owned(self):
        """#157: weave/strip [Owned] tags on blueprint-list bullets to match the
        owned set and refresh the table. Called after every load and on every
        Owned change; the transform is idempotent so repeated runs never double
        the tag. The eligible-name set + filter metadata are built separately by
        `_rebuild_blueprint_metadata` (cached, not rescanned here). Weaves the
        [BP Complete] title tag the same way (`_bp_complete_titles`)."""
        self._finish_open_cell()        # the table starts afresh below, which closes it
        from src.utils.owned_items import (
            BP_TITLE_TAG, apply_bp_complete_to_title, apply_owned_to_value, bp_title_tag,
            enclosings_from_tag_configs, has_bp_complete_tag,
        )
        enclosings = enclosings_from_tag_configs(AppSettings.get_all_tag_configs())
        bp_header = self._bp_header()
        owned = AppSettings.get_owned_items()
        complete = self._bp_complete_titles(owned)
        under = self._bp_tags_under_complete
        for e in self.entries:
            new_val = apply_owned_to_value(
                e.original_value, owned, enclosings=enclosings, bp_header=bp_header,
                written=self._item_names_written)
            # [BP Complete] in place of the [BP] / [BP?] tag on the title of a
            # mission whose every blueprint is owned, and that tag back once
            # one is not (or the switch is off). The value is edited in place,
            # so the tag it replaced is remembered to be put back.
            if e.key in complete or has_bp_complete_tag(new_val):
                new_val = apply_bp_complete_to_title(
                    new_val, False, under.get(e.key, BP_TITLE_TAG))
                if e.key in complete:
                    under[e.key] = bp_title_tag(new_val)
                    new_val = apply_bp_complete_to_title(new_val, True)
                else:
                    under.pop(e.key, None)
            if new_val != e.original_value:
                e.original_value = new_val
        self._model.set_owned_state(self._bp_item_names, owned, enclosings=enclosings)
        self._show_woven_texts()
        # Feed the blueprint metadata to the Blueprint Tracker tab (it can't
        # see the loaded strings the data is derived from).
        if hasattr(self, "blueprint_tracker_tab"):
            self.blueprint_tracker_tab.set_blueprint_items(self._blueprint_meta)
        sco = getattr(self, "_sco_overlay", None)  # may run before __init__ sets it
        if sco is not None:
            sco.drawer.set_tagged_names(self._item_tagged_names)
            sco.drawer.set_items(self._blueprint_meta, owned)
            self._refresh_sco_catalog()
        if hasattr(self, "overlay_tab"):
            self.overlay_tab.refill_picture()
        # Called after every reload (category/tag/enhancements apply, channel
        # and language switches, import, restore) and every Owned-set change
        # — in every case Apply to Game's output could now differ.
        self._mark_apply_dirty()
        # Every Owned change ends here, so this is where Smart Sync pushes it
        # (#567). A sync that changes nothing writes nothing.
        self._schedule_smart_sync()
        # A live watch that waited for strings (#627) starts with the load
        # that brings them, last, so nothing it raises cuts the load short.
        if getattr(self, "_sco_log_waits_for_strings", False) and self._known_item_names:
            self._start_sco_log_watcher()

    # -- Smart Sync (#567) ----------------------------------------------------
    #
    # Owned blueprints shared through a folder the player's cloud app syncs
    # (see src/utils/smart_sync.py). Pulled at startup and whenever another
    # PC's file changes there, pushed a moment after every Owned change and
    # at close. The read, merge and write run on SmartSyncWorker; the owned
    # set, the ledger and the seed marker are written here, on the GUI
    # thread, as every other owned-set writer does.

    # How long after an Owned change, or a change in the sync folder, the
    # sync starts: a scan or a click on several items is one sync, and so is
    # a cloud client writing a file in several steps.
    _SMART_SYNC_DELAY_MS = 3000
    # How long closing waits for a sync in flight.
    _SMART_SYNC_CLOSE_WAIT_MS = 10000

    def _init_smart_sync(self) -> None:
        self._smart_sync_worker = None
        self._smart_sync_again = False
        self._smart_sync_timer = QTimer(self)
        self._smart_sync_timer.setSingleShot(True)
        self._smart_sync_timer.setInterval(self._SMART_SYNC_DELAY_MS)
        self._smart_sync_timer.timeout.connect(self._start_smart_sync)
        self._smart_sync_watcher = QFileSystemWatcher(self)
        self._smart_sync_watcher.directoryChanged.connect(self._schedule_smart_sync)
        self._smart_sync_watcher.fileChanged.connect(self._schedule_smart_sync)
        self._watch_smart_sync_folder()

    def _watch_smart_sync_folder(self) -> None:
        """Watch the sync folder and its files, so another PC's change is
        pulled while the app runs. Only what exists can be watched, so this
        runs again after every sync (the first one makes the folder)."""
        from src.utils import smart_sync
        watcher = self._smart_sync_watcher
        watched = watcher.directories() + watcher.files()
        if watched:
            watcher.removePaths(watched)
        folder = AppSettings.get_smart_sync_folder()
        if not folder:
            return
        sync_dir = smart_sync.sync_dir(folder)
        try:
            if not sync_dir.is_dir():
                return
            paths = [str(sync_dir)] + [
                str(p) for p in sync_dir.glob(
                    f"{smart_sync.MACHINE_FILE_PREFIX}*{smart_sync.MACHINE_FILE_SUFFIX}")
            ]
        except OSError as e:
            logger.info("Smart Sync: cannot watch %s: %s", sync_dir, e)
            return
        watcher.addPaths(paths)

    def _schedule_smart_sync(self, *_args) -> None:
        """Sync in a moment, once things have settled (restarts the wait)."""
        timer = getattr(self, "_smart_sync_timer", None)  # _recompute_owned can run first
        if timer is None or self._close_committed or not AppSettings.get_smart_sync_folder():
            return
        timer.start()

    def _smart_sync_inputs(self):
        """This PC's side of a sync, captured on the GUI thread: the ledger
        brought in line with the owned set (which catches a writer that went
        round set_owned_items, such as Import Settings), the seed marker, the
        machine id and the last time this PC wrote its file, then the
        settings and user.ini ledgers with this PC's changes since its last
        sync recorded (or, the first time, what it has, to join with).

        Returns ``(args, extra, changed)``: SmartSyncWorker's arguments, its
        keyword arguments and whether anything here changed since the last
        sync, which the close-time push asks.
        """
        from src.utils import smart_sync
        before = AppSettings.get_smart_sync_ledger()
        ledger = smart_sync.record(before, AppSettings.get_owned_items())
        AppSettings.set_smart_sync_ledger(ledger)
        changed = ledger != before
        seeded, _pending = AppSettings.get_default_blueprints_seed()
        args = (AppSettings.get_smart_sync_folder(), AppSettings.get_smart_sync_machine_id(),
                ledger, seeded, AppSettings.get_smart_sync_last_written())

        settings_now = AppSettings.smart_sync_settings_values()
        user_now = AppSettings.smart_sync_user_ini_values()
        state = AppSettings.get_smart_sync_state()
        if not state:
            return args, {"baseline_settings": settings_now,
                          "baseline_user_ini": user_now}, True
        settings_ledger = smart_sync.record_values(
            state[AppSettings.SYNC_STATE_SETTINGS], settings_now,
            state[AppSettings.SYNC_STATE_SETTINGS_SEEN])
        user_ledgers = {}
        old_user = state[AppSettings.SYNC_STATE_USER_INI]
        user_seen = state[AppSettings.SYNC_STATE_USER_INI_SEEN]
        for channel in set(old_user) | set(user_now) | set(user_seen):
            channel_ledger = smart_sync.record_values(
                old_user.get(channel, {}), user_now.get(channel, {}),
                user_seen.get(channel, {}), new_keys_are_changes=True)
            if channel_ledger:
                user_ledgers[channel] = channel_ledger
        changed = (changed or settings_ledger != state[AppSettings.SYNC_STATE_SETTINGS]
                   or user_ledgers != old_user)
        state = {
            AppSettings.SYNC_STATE_SETTINGS: settings_ledger,
            AppSettings.SYNC_STATE_SETTINGS_SEEN: settings_now,
            AppSettings.SYNC_STATE_USER_INI: user_ledgers,
            AppSettings.SYNC_STATE_USER_INI_SEEN: user_now,
        }
        try:
            AppSettings.set_smart_sync_state(state)
        except OSError as e:
            logger.warning("Smart Sync: could not save its state: %s", e)
        return args, {"settings": settings_ledger, "user_ini": user_ledgers}, changed

    def _start_smart_sync(self) -> None:
        """Start a sync now, or right after the one running."""
        if self._close_committed or not AppSettings.get_smart_sync_folder():
            return
        self._smart_sync_timer.stop()
        if self._smart_sync_worker is not None:
            self._smart_sync_again = True
            return
        args, extra, _changed = self._smart_sync_inputs()
        worker = SmartSyncWorker(*args, **extra)
        worker.error.connect(self._on_smart_sync_error)
        worker.finished.connect(
            lambda result, w=worker: self._on_smart_sync_finished(w, result))
        self._smart_sync_worker = worker
        worker.start()

    def _on_smart_sync_error(self, message: str) -> None:
        self.config_tab.set_smart_sync_status("failed", error=message)
        self.statusBar().showMessage(tr("status_bar.smart_sync_failed", error=message))

    def _on_smart_sync_finished(self, worker, result) -> None:
        if worker is not self._smart_sync_worker:
            return
        worker.quit()
        worker.wait()
        self._smart_sync_worker = None
        if result is not None:
            self._take_smart_sync_result(result)
        if self._smart_sync_again and not self._close_committed:
            self._smart_sync_again = False
            self._start_smart_sync()

    def _take_smart_sync_result(self, result) -> None:
        """Make the merged ledger this PC's, and the owned set what it says.

        An Owned change made while the sync ran is newer than anything the
        sync read, so the ledger as it is now is merged in once more and
        wins where it differs; the next sync pushes it.
        """
        from datetime import datetime
        from src.utils import smart_sync
        if result.id_changed:
            AppSettings.set_smart_sync_machine_id(result.machine_id)
        if result.updated:
            AppSettings.set_smart_sync_last_written(result.updated)
        ledger = smart_sync.merge([result.ledger, AppSettings.get_smart_sync_ledger()])
        if not self._take_synced_edits(result, ledger):
            return
        AppSettings.set_smart_sync_ledger(ledger)

        seeded, pending = AppSettings.get_default_blueprints_seed()
        if not result.seeded <= seeded:
            AppSettings.set_default_blueprints_seed(seeded | result.seeded, pending)

        self.config_tab.set_smart_sync_status(
            "ok", time=datetime.now().strftime("%H:%M"), count=result.other_machines)
        self._watch_smart_sync_folder()

        owned = AppSettings.get_owned_items()
        synced = smart_sync.owned_from_ledger(ledger)
        if synced == owned:
            return
        changed = len(synced ^ owned)
        logger.info("Smart Sync: %d blueprint(s) gained, %d moved back to Available, "
                    "from other PCs", len(synced - owned), len(owned - synced))
        AppSettings.set_owned_items(synced)
        self._recompute_owned()
        self.statusBar().showMessage(tr("status_bar.smart_sync_updated", count=changed))
        # As after a log scan: let the background check say whether the game
        # file needs another Apply, rather than leaving it red for a change
        # (a starter blueprint) that no mission list shows.
        self._maybe_refresh_apply_dirty()

    def _take_synced_edits(self, result, ledger) -> bool:
        """Back up, then write the string edits other PCs made, and note the
        settings that wait for the next start.

        Every change a sync makes here comes after a backup (Export
        Settings' zip, in the data folder's backups\\smart-sync): when none
        can be saved, nothing is taken, the status says why, and the next
        sync tries again. Returns whether the caller may go on and take the
        owned set too.
        """
        from src.utils import smart_sync
        from src.utils.user_ini_manager import save_user_ini_dict
        state = AppSettings.get_smart_sync_state()
        settings_now = AppSettings.smart_sync_settings_values()
        user_now = AppSettings.smart_sync_user_ini_values()
        local_settings, local_user = {}, {}
        if state:
            # A change made here while the sync ran is newer than anything
            # it read, so it is recorded now and wins where it differs.
            local_settings = smart_sync.record_values(
                state[AppSettings.SYNC_STATE_SETTINGS], settings_now,
                state[AppSettings.SYNC_STATE_SETTINGS_SEEN])
            seen = state[AppSettings.SYNC_STATE_USER_INI_SEEN]
            old_user = state[AppSettings.SYNC_STATE_USER_INI]
            for channel in set(old_user) | set(user_now) | set(seen):
                local_user[channel] = smart_sync.record_values(
                    old_user.get(channel, {}), user_now.get(channel, {}),
                    seen.get(channel, {}), new_keys_are_changes=True)
        settings_ledger = smart_sync.merge_values([result.settings, local_settings])
        user_ledgers = smart_sync.merge_channels([result.user_ini, local_user])
        user_ledgers = {ch: led for ch, led in user_ledgers.items() if led}
        user_changes = {}
        for channel, channel_ledger in user_ledgers.items():
            have = user_now.get(channel, {})
            wanted = {key: have[key] for key in have
                      if channel_ledger.get(key, {}).get(smart_sync.VALUE, have[key]) is not None}
            wanted.update(smart_sync.values_from_ledger(channel_ledger))
            if wanted != have:
                user_changes[channel] = (have, wanted)
        owned_changed = smart_sync.owned_from_ledger(ledger) != AppSettings.get_owned_items()

        if user_changes or owned_changed:
            try:
                AppSettings.write_smart_sync_backup()
            except OSError as e:
                logger.warning("Smart Sync: no backup could be saved, so nothing "
                               "from the other PCs was taken: %s", e)
                self.config_tab.set_smart_sync_status("failed", error=str(e))
                self.statusBar().showMessage(tr("status_bar.smart_sync_no_backup", error=e))
                return False

        user_seen = dict(user_now)
        active = AppSettings.get_active_channel()
        for channel, (have, wanted) in user_changes.items():
            try:
                save_user_ini_dict(wanted, AppSettings.get_channel_user_ini_path(channel))
            except Exception as e:
                logger.warning("Smart Sync: could not write %s's user.ini: %s", channel, e)
                continue
            user_seen[channel] = wanted
            logger.info("Smart Sync: %d string edit(s) in %s from other PCs",
                        len(set(have.items()) ^ set(wanted.items())), channel)
            if channel == active:
                self._take_synced_user_ini(have, wanted)

        state = {
            AppSettings.SYNC_STATE_SETTINGS: settings_ledger,
            AppSettings.SYNC_STATE_SETTINGS_SEEN: settings_now,
            AppSettings.SYNC_STATE_USER_INI: user_ledgers,
            AppSettings.SYNC_STATE_USER_INI_SEEN: user_seen,
        }
        try:
            AppSettings.set_smart_sync_state(state)
        except OSError as e:
            logger.warning("Smart Sync: could not save its state: %s", e)

        waiting = [
            key for key, entry in settings_ledger.items()
            if not AppSettings.is_smart_sync_local_key(key)
            and not AppSettings.is_profile_excluded_key(key)
            and (entry[smart_sync.VALUE] is None and key in settings_now
                 or entry[smart_sync.VALUE] is not None
                 and not AppSettings._same_setting(entry[smart_sync.VALUE],
                                                    settings_now.get(key)))
        ]
        if waiting:
            logger.info("Smart Sync: %d setting(s) from other PCs apply at the next "
                        "start: %s", len(waiting), ", ".join(sorted(waiting)))
            self.statusBar().showMessage(
                tr("status_bar.smart_sync_settings_waiting", count=len(waiting)))
        return True

    def _take_synced_user_ini(self, have: dict, wanted: dict) -> None:
        """Put the active channel's synced edits into the table, key by key.

        Only the keys another PC changed are touched, so an edit not yet
        applied here to another string stays; one to the same string loses
        to the newer edit. *wanted* is all that user.ini now holds, and is
        recorded as that (#531): recording only what changed made every other
        override here count as unsaved. Apply lights up, since the game file
        does not have it yet.
        """
        if isinstance(self._user_ini_unread, UnreadUserIni):
            # The table holds none of user.ini's other edits, so these wait
            # in the file for the load that reads it (#700).
            return
        changed = {key for key in set(have) | set(wanted) if have.get(key) != wanted.get(key)}
        if not changed or not self.entries:
            return
        self._remember_user_ini(wanted)
        touched = False
        for idx, entry in enumerate(self.entries):
            if entry.key not in changed:
                continue
            entry.custom_value = wanted.get(entry.key, "")
            if entry.custom_value:
                entry.status = ("Modified" if entry.custom_value != entry.original_value
                                else "Unmodified")
            else:
                entry.status = status_without_override(entry, self.default_values)
            touched = True
            self._model.notify_entry_changed(idx)
        if touched:
            self._mark_apply_dirty()

    def _on_smart_sync_folder_changed(self, folder: str) -> None:
        self._watch_smart_sync_folder()
        if folder:
            self._start_smart_sync()
        else:
            self._smart_sync_timer.stop()

    def _finish_smart_sync_for_close(self) -> None:
        """At close: let a sync in flight finish (bounded), then push an
        Owned change still waiting for its sync. The push runs here, on the
        GUI thread, because nothing is left to run it later; it writes one
        small file, and a folder it cannot use only logs a warning."""
        worker = self._smart_sync_worker
        if worker is not None:
            if worker.wait(self._SMART_SYNC_CLOSE_WAIT_MS):
                self._smart_sync_worker = None
            else:
                # Keep the reference (Qt aborts on a running QThread being
                # destroyed) and skip the push: the worker owns the file.
                logger.warning("Smart Sync: a sync was still running at close")
                return
        pending = self._smart_sync_timer.isActive() or self._smart_sync_again
        self._smart_sync_timer.stop()
        self._smart_sync_again = False
        if not AppSettings.get_smart_sync_folder():
            return
        from src.utils import smart_sync
        # A setting changed or an edit saved since the last sync counts as
        # pending too: nothing else triggers a sync for them.
        args, extra, changed = self._smart_sync_inputs()
        if not pending and not changed:
            return
        folder, machine_id, ledger, seeded, last_written = args
        try:
            result = smart_sync.sync(folder, machine_id, ledger, seeded,
                                     last_written=last_written, **extra)
        except Exception as e:
            logger.warning("Smart Sync: could not push at close: %s", e)
            return
        if result.id_changed:
            AppSettings.set_smart_sync_machine_id(result.machine_id)
        if result.updated:
            AppSettings.set_smart_sync_last_written(result.updated)

    # -- Smart Citizen Overlay (SCO) ------------------------------------------

    def _toggle_sco_overlay(self, checked: bool):
        """Start or stop the overlay windows and the live Game.log watcher.

        Starts with or without generated enhancements (#627): the scan
        decoder, Minerals, the Item Finder and the Game.log watch need none,
        and a drawer section with no data says what to generate. A later
        load fills a running drawer (``_recompute_owned``).
        """
        if not checked:
            self._stop_sco_overlay()
            return
        if not AppSettings.get_feature_on(AppSettings.FEATURE_OVERLAY):
            # Switched off on the Features box: nothing starts it.
            self.sco_btn.blockSignals(True)
            self.sco_btn.setChecked(False)
            self.sco_btn.blockSignals(False)
            self._mirror_sco_running(False)
            return
        self._ready_sco_overlay()
        self._sco_overlay.start()
        self._apply_sco_options()
        self._mirror_sco_running(True)
        self._sync_tablet_view()

    def _ready_sco_overlay(self):
        """Build the overlay on its first use and hand it what it shows, for a
        start and for the Overlay tab's sample."""
        if self._sco_overlay is None:
            from src.gui.sco_overlay import ScoOverlay
            self._sco_overlay = ScoOverlay(self)
            self._sco_overlay.owned_toggled.connect(self._on_sco_owned_toggled)
            self._sco_overlay.scan_decoder_toggled.connect(self._on_sco_scan_decoder_toggled)
            self._sco_overlay.watched_changed.connect(self._on_sco_watched_ticked)
            self._sco_overlay.decoder_failed.connect(self._on_sco_decoder_failed)
            self._sco_overlay.hotkey_problem.connect(self._on_sco_hotkey_problem)
            self._sco_overlay.sample_left.connect(self.overlay_tab.set_sample_left)
            drawer = self._sco_overlay.drawer
            drawer.commodity_refresh_requested.connect(self._refresh_sco_commodities)
            drawer.commodity_distances_wanted.connect(self._want_sco_distances)
            drawer.finder_distances_wanted.connect(self._want_sco_distances)
            drawer.hangar_sync_wanted.connect(self._refresh_sco_hangar)
            drawer.readings_changed.connect(self._set_sco_hidden_readings)
            drawer.break_section.ship_shown.connect(self._want_battlestations_loadout)
            self._sco_overlay.control_pressed.connect(self._press_game_control)
            drawer.settings_page_made.connect(self._connect_sco_settings_page)
            self._earnings.attach(drawer.earnings)
            # The tabs left detached last time come back out where they were
            # (#631), shown once the overlay starts.
            drawer.set_detached_state(self._saved_sco_detached_tabs())
            drawer.layouts_changed.connect(self.overlay_tab.refresh_layouts)
            # Built while the scan area is being set: it waits for that too.
            self._sco_overlay.set_paused(self._scan_area_picker is not None)
        self._sco_overlay.drawer.set_tagged_names(self._item_tagged_names)
        self._sco_overlay.drawer.set_items(self._blueprint_meta, AppSettings.get_owned_items())
        self._sco_overlay.set_watched_minerals(AppSettings.get_sco_watched_minerals())
        self._refresh_sco_catalog()

    def _fill_picture_drawer(self, drawer):
        """What the Preview picture's drawer lists: all that the overlay's own does, with
        the prices that one has fetched so far. It gets no crafting index, with which it
        would load the player's crafting order, and save it."""
        from src.utils.mining_catalog import CraftingIndex, read_compendium
        drawer.set_tagged_names(self._item_tagged_names)
        drawer.set_items(self._blueprint_meta, AppSettings.get_owned_items())
        drawer.set_catalog(read_compendium(
            AppSettings.get_base_ini_leaf(AppSettings.DEFAULT_LANGUAGE)), CraftingIndex())
        drawer.set_shop_data(self._uex_shops, self._uex_shops_error)
        drawer.commodity.set_data(self._uex_commodities, self._uex_commodities_error)
        self._push_sco_info(drawer)

    def _refresh_sco_catalog(self):
        """Feed the drawer's Minerals and Crafting searches.

        The compendium comes from the English base.ini: its location names
        are what the star-system lookup knows. The crafting index is the
        selected language's, falling back to English: its material names are
        that language's (the generator fills them from the selected loc), and
        a compendium mineral still finds its material through the English
        internal key (CraftingIndex.material_key_for). Both files are re-read
        only when one of them changed since the last feed.

        Both are named without making a folder (``get_base_ini_leaf``, #564):
        the overlay can start before anything was extracted (#627), and a
        read must neither make the cache folders nor raise where Windows
        refuses them. A missing file reads as empty.
        """
        from src.utils.mining_break import read_mining_parts
        from src.utils.mining_catalog import (
            CRAFTING_INDEX_FILE, load_crafting_index, read_compendium,
        )
        base_ini = AppSettings.get_base_ini_leaf(AppSettings.DEFAULT_LANGUAGE)
        index = AppSettings.get_base_ini_leaf().parent / CRAFTING_INDEX_FILE
        if not os.path.isfile(index):  # never raises, unlike Path.exists on 3.11
            index = base_ini.parent / CRAFTING_INDEX_FILE

        def stamp(path):
            try:
                return (str(path), path.stat().st_mtime_ns)
            except OSError:
                return (str(path), None)

        # The Resolver sub-tab's mining parts (5.0.0): their numbers from the
        # English descriptions, their names from the selected language's.
        names_ini = AppSettings.get_base_ini_leaf()
        key = (stamp(base_ini), stamp(index), stamp(names_ini))
        if key == self._sco_catalog_key:
            return
        self._sco_catalog_key = key
        minerals, crafting = read_compendium(base_ini), load_crafting_index(index)
        logger.info(f"SCO drawer: {len(minerals)} minerals from {base_ini}, "
                    f"{len(crafting.materials)} crafting materials from {index}")
        self._sco_overlay.drawer.set_catalog(minerals, crafting)
        parts = read_mining_parts(base_ini, names_ini)
        logger.info(f"SCO drawer: {len(parts.lasers)} mining lasers, "
                    f"{len(parts.modules)} modules, {len(parts.gadgets)} gadgets")
        self._sco_overlay.drawer.set_mining_parts(parts)
        self._show_battlestations_loadouts()
        self._want_battlestations_loadout(self._sco_overlay.drawer.break_section.shown_hull())

    # -- the drawer's detached tabs and their layouts (#631) ------------------
    # With the overlay built, its drawer does the work and saves; before the
    # first start only the saved settings change, and the drawer reads them
    # when it is built.

    def _sco_drawer(self):
        overlay = getattr(self, "_sco_overlay", None)
        return overlay.drawer if overlay is not None else None

    @staticmethod
    def _saved_sco_detached_tabs():
        from src.gui.sco_overlay import SECTION_ICONS
        from src.utils.sco_layouts import parse_detached
        return parse_detached(AppSettings.get_sco_detached_tabs(), set(SECTION_ICONS))

    @staticmethod
    def _save_sco_detached_tabs(state):
        from src.utils.sco_layouts import dump_detached
        AppSettings.set_sco_detached_tabs(dump_detached(state))

    def _use_sco_layout(self, name: str):
        from src.utils.sco_layouts import find_layout, parse_layouts
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.use_layout(name)
        else:
            from src.gui.sco_overlay import SECTION_ICONS
            layout = find_layout(
                parse_layouts(AppSettings.get_sco_tab_layouts(), set(SECTION_ICONS)), name)
            if layout is not None:
                self._save_sco_detached_tabs(layout.state)
        self.overlay_tab.refresh_layouts()

    def _save_sco_layout(self, name: str):
        from src.gui.sco_overlay import SECTION_ICONS
        from src.utils.sco_layouts import TabLayout, dump_layouts, parse_layouts, with_layout
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.save_layout(name)
        else:
            layouts = parse_layouts(AppSettings.get_sco_tab_layouts(), set(SECTION_ICONS))
            layouts = with_layout(layouts, TabLayout(name, self._saved_sco_detached_tabs()))
            AppSettings.set_sco_tab_layouts(dump_layouts(layouts))
        self.overlay_tab.refresh_layouts()

    def _arrange_sco_tabs(self, mode: str, screen_key: str):
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.arrange(mode, screen_key)
        else:
            from src.gui.sco_detach import arranged_state, picked_screen
            from src.gui.sco_overlay import SECTION_ICONS, drawer_edge, switched_on
            state, on = self._saved_sco_detached_tabs(), switched_on()
            names = [name for name in SECTION_ICONS if name in state.tabs
                     and on[AppSettings.SCO_DRAWER_SECTION_PREFIX + name]]
            if names:
                self._save_sco_detached_tabs(arranged_state(
                    names, mode, screen_key, None,
                    drawer_edge(AppSettings.get_sco_drawer_position()), state,
                    picked_screen(AppSettings.get_sco_drawer_screen(), None)))
        self.overlay_tab.refresh_layouts()

    def _put_sco_tabs_back(self):
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.attach_all()
        else:
            from src.utils.sco_layouts import DetachedTabs
            self._save_sco_detached_tabs(DetachedTabs())
        self.overlay_tab.refresh_layouts()

    def _set_sco_own_window(self, name: str, own: bool):
        """The Overlay tab's Docked / Undocked, for the drawer tab *name*."""
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.set_own_window(name, own)
        else:
            from src.gui.game_screen import game_screen
            from src.gui.sco_detach import new_window_rect, picked_screen
            from src.gui.sco_overlay import drawer_edge
            from src.utils.sco_layouts import ARRANGE_FREE
            state = self._saved_sco_detached_tabs()
            if own and name not in state.tabs:
                screen = picked_screen(AppSettings.get_sco_drawer_screen(), game_screen())
                rect = new_window_rect(len(state.tabs), screen,
                                       drawer_edge(AppSettings.get_sco_drawer_position()))
                state.tabs[name] = rect.getRect()
            elif not own:
                state.tabs.pop(name, None)
            state.arrangement = ARRANGE_FREE
            self._save_sco_detached_tabs(state)
        self.overlay_tab.refresh_layouts()

    def _on_sco_layouts_edited(self):
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.refresh_layouts()

    def _stop_sco_overlay(self):
        self._sco_started_by_game = False
        self._stop_sco_log_watcher()
        self._earnings.set_on(False)
        if self._sco_overlay is not None:
            self._sco_overlay.stop()
        self._sync_telemetry_reader()
        self._sync_tablet_view()
        self._mirror_sco_running(False)

    # -- Safe Citizen (5.0.0) ---------------------------------------------------

    def _build_safe_citizen(self):
        """The Safe Citizen tab and what it runs: the voice alerts and the
        interdiction escape (``src/gui/safe_citizen.py``)."""
        from src.gui.safe_citizen import SafeCitizen
        from src.gui.safe_citizen_tab import SafeCitizenTab
        self.safe_citizen_tab = SafeCitizenTab()
        self._safe_citizen = SafeCitizen(
            passphrases=self._telemetry_passphrases, channel_dir=self._safe_citizen_channel_dir,
            screen=self._safe_citizen_screen, colors=self._safe_citizen_colors, parent=self)
        self._safe_citizen.status_changed.connect(self.safe_citizen_tab.set_status)
        self.safe_citizen_tab.changed.connect(self._on_safe_citizen_changed)
        self.safe_citizen_tab.test_alert_requested.connect(self._safe_citizen.test_alert)
        self.safe_citizen_tab.voice_test_requested.connect(self._safe_citizen.voice_test)
        self.safe_citizen_tab.warning_area_requested.connect(self._set_warning_area)
        self._safe_citizen.reader_checked.connect(
            lambda ok: self.safe_citizen_tab.set_reader_missing(not ok))
        self._warning_area_picker = None

    def _set_warning_area(self):
        """The Safe Citizen tab's Set area: the box over the screen Star
        Citizen is on, round the interdiction warning (as Set scan area)."""
        if self._warning_area_picker is not None:
            self._warning_area_picker.begin()
            return
        from src.gui.game_screen import game_screen, running_game_screen
        from src.gui.interdiction_watch import WarningAreaPicker
        screen = game_screen()
        if screen is None:
            return
        self._warning_area_picker = WarningAreaPicker(
            screen, AppSettings.get_safe_citizen_warning_area(), self._safe_citizen.ocr,
            self._safe_citizen.warnings)
        self._warning_area_picker.saved.connect(self._save_warning_area)
        self._warning_area_picker.closed.connect(self._on_warning_area_closed)
        if running_game_screen() == self.screen():
            self.lower()
        self._warning_area_picker.begin()

    @staticmethod
    def _save_warning_area(area):
        logger.info("Safe Citizen: warning area set to %s", area)
        AppSettings.set_safe_citizen_warning_area(area)

    def _on_warning_area_closed(self):
        self._warning_area_picker.deleteLater()
        self._warning_area_picker = None
        if not self._close_committed:
            self.raise_()
            self.activateWindow()

    def _on_safe_citizen_changed(self):
        self._safe_citizen.reload_settings()
        self._citizen_guard.reload_settings()      # the voice is Safe Citizen's
        self._sync_telemetry_reader()
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.refresh_settings_page()

    # -- Citizen Guard (5.0.0) --------------------------------------------------

    def _build_citizen_guard(self):
        """The Citizen Guard tab and what it runs (``src/gui/citizen_guard.py``):
        the watch on the game's telemetry settings and what connects to it,
        the key check, the impossible death and the evidence it keeps."""
        from src.gui.citizen_guard import CitizenGuard
        from src.gui.citizen_guard_tab import CitizenGuardTab
        from src.gui.citizen_guard_windows import GuardAlert
        self._citizen_guard = CitizenGuard(actions_in_use=self._smart_citizen_uses_actions,
                                           parent=self)
        self._guard_alert = GuardAlert()
        self._citizen_guard.alert.connect(self._show_guard_alert)
        self.citizen_guard_tab = CitizenGuardTab(self._citizen_guard)
        self.citizen_guard_tab.changed.connect(self._on_citizen_guard_changed)

    def _on_citizen_guard_changed(self):
        self._citizen_guard.reload_settings()
        self._sync_telemetry_reader()

    @staticmethod
    def _smart_citizen_uses_actions() -> bool:
        """Smart Citizen's own buttons need Game Telemetry Actions: the
        Controls tab, the tablet's controls, or Safe Citizen's tablet steps
        with the tablet view."""
        if AppSettings.get_sco_game_controls() or AppSettings.get_sco_tablet_controls():
            return True
        return (AppSettings.get_feature_on(AppSettings.FEATURE_SAFE_CITIZEN)
                and AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON)
                and AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_TABLET_STEPS)
                and AppSettings.get_sco_tablet_view())

    def _show_guard_alert(self, look: str, title: str, lines: list):
        if self._close_committed:
            return
        from src.gui.game_screen import game_screen
        self._guard_alert.show_alert(look, title, lines, game_screen())

    @staticmethod
    def _safe_citizen_channel_dir():
        """The active channel's install folder, where the game keeps the
        player's key bindings; None while no game folder is set."""
        root = AppSettings.get_sc_install_root()
        return Path(root) / AppSettings.get_active_channel() if root else None

    @staticmethod
    def _safe_citizen_screen():
        from src.gui.game_screen import game_screen
        return game_screen()

    def _safe_citizen_colors(self):
        """The overlay's colours as it shows them now, or its theme's while
        it is not running."""
        overlay = getattr(self, "_sco_overlay", None)
        if overlay is not None:
            return overlay.drawer.colors
        from src.gui.sco_overlay import OverlayColors
        return OverlayColors.for_theme(AppSettings.get_sco_theme())

    def _sync_tablet_view(self):
        """Serve the drawer's tabs to a tablet (#654) only while the overlay
        runs with the Overlay tab's Tablet view on, and show on that tab
        where."""
        overlay = getattr(self, "_sco_overlay", None)
        wanted = (overlay is not None and overlay.is_running()
                  and AppSettings.get_sco_tablet_view())
        view = getattr(self, "_tablet_view", None)
        box = self.overlay_tab.tablet_box
        if not wanted:
            if view is not None and view.running:
                view.stop()
            box.set_serving()
            return
        if view is None:
            from src.gui.sco_tablet import TabletView
            view = self._tablet_view = TabletView(overlay.drawer, self)
            safe = getattr(self, "_safe_citizen", None)
            if safe is not None:
                safe.set_tablet_view(view)
            view.watching_changed.connect(
                lambda count: self.overlay_tab.tablet_box.set_serving(view.address(), count))
        if view.running:
            return
        try:
            address = view.start()
        except OSError as error:
            logger.warning(f"Tablet view: could not start: {error}")
            box.set_serving(error=str(error))
            return
        logger.info(f"Tablet view: serving the drawer's tabs at {address}")
        box.set_serving(address, view.watching())

    def _mirror_sco_running(self, running: bool):
        """Show the overlay's state on the Overlay tab, the Simple page's start
        button and the words of the toolbar's (which is the one that toggled)."""
        if hasattr(self, "sco_btn"):
            self._sync_sco_btn_text()
        overlay_tab = getattr(self, "overlay_tab", None)  # closeEvent may run first
        if overlay_tab is not None:
            overlay_tab.set_running(running)
        simple_page = getattr(self, "simple_page", None)
        if simple_page is not None:
            simple_page.set_overlay_running(running)

    def _sync_sco_btn_text(self):
        self.sco_btn.setText(tr("overlay.stop_btn" if self.sco_btn.isChecked()
                                else "overlay.start_btn"))

    def _apply_sco_options(self):
        """Push the Overlay tab's switches to a running overlay."""
        if self._sco_overlay is None:
            return
        from src.gui.sco_overlay import DrawerSize, switched_on
        self._sco_decoder_stopped = False   # this sets a stopped one going again
        self._sco_overlay.set_options(switched_on())
        self._sco_overlay.drawer.set_controls_allowed(
            AppSettings.get_sco_game_controls(), AppSettings.get_sco_tablet_controls())
        self._apply_sco_drawer_size(DrawerSize.saved())
        self._sco_overlay.drawer.set_position(AppSettings.get_sco_drawer_position())
        self._sco_overlay.drawer.set_own_screen(AppSettings.get_sco_drawer_screen())
        self._sco_overlay.set_scan_area(AppSettings.get_sco_scan_area())
        self._sco_overlay.set_label_size(AppSettings.get_sco_label_size())
        self._sco_overlay.set_result_place(AppSettings.get_sco_result_place())
        self._sco_overlay.set_theme(AppSettings.get_sco_theme(),
                                    AppSettings.get_sco_theme_follow_ship(),
                                    AppSettings.get_sco_theme_not_in_ship())
        self._sco_overlay.set_scale_with_window(AppSettings.get_sco_scale_with_window())
        self._sco_overlay.set_alert_sound(AppSettings.get_sco_alert_sound())
        self._sco_overlay.set_drawer_hotkey(AppSettings.get_sco_drawer_hotkey())
        self._apply_sco_panel_opacity(AppSettings.get_sco_panel_opacity())
        self._sco_overlay.drawer.set_hidden_readings(AppSettings.get_sco_hidden_readings())
        self._sco_overlay.drawer.refresh_settings_page()
        if not self._sco_overlay.is_running():
            return
        self._earnings.set_on(AppSettings.get_sco_option(AppSettings.SCO_DRAWER)
                              and AppSettings.get_sco_option(
                                  AppSettings.SCO_DRAWER_SECTION_PREFIX + "earnings"))
        self._sync_telemetry_reader()
        self._push_sco_info()
        self._refresh_sco_shops()
        self._refresh_sco_commodities()
        self._refresh_sco_hangar()
        if AppSettings.get_sco_option(AppSettings.SCO_LIVE_BLUEPRINT_WATCH):
            if self._sco_log_worker is None:
                self._start_sco_log_watcher()
        else:
            self._stop_sco_log_watcher()

    def _connect_sco_settings_page(self, page):
        """The drawer's Settings tab: the same settings as the Overlay and
        Safe Citizen tabs', which follow it."""
        page.changed.connect(self._on_sco_settings_changed)
        page.opacity_moved.connect(self._apply_sco_panel_opacity)
        # A slider goes with the other tab's as that is dragged, not only once it is let go.
        tab = self.overlay_tab
        page.opacity_moved.connect(tab.show_opacity)
        tab.panel_opacity_changed.connect(page.show_opacity)
        page.size_controls.moved.connect(lambda: tab.size_controls.follow(page.size_controls))
        tab.size_controls.moved.connect(lambda: page.size_controls.follow(tab.size_controls))
        page.safe_citizen_changed.connect(self._on_sco_safe_citizen_changed)
        page.voice_test_requested.connect(self._safe_citizen.voice_test)
        page.scan_area_requested.connect(self._set_sco_scan_area_from_drawer)
        page.scan_area_reset_requested.connect(self._reset_sco_scan_area)

    def _on_sco_settings_changed(self):
        """The drawer's Settings tab saved a change: the Overlay tab shows it
        too, and the overlay takes it."""
        self.overlay_tab.refresh_settings()
        self._apply_sco_options()

    def _on_sco_safe_citizen_changed(self):
        """The same, for one of Safe Citizen's settings there."""
        self.safe_citizen_tab.refresh_settings()
        self._on_safe_citizen_changed()

    # -- starting by itself (4.0.1) --------------------------------------------

    def _start_sco_by_itself(self):
        """At startup, the Overlay tab's Auto start: With Smart Citizen starts
        the overlay now, and With Star Citizen begins to watch for the game.
        Neither once the app is closing: a startup box shown before this can
        still be open when the tray menu's Quit closes the window."""
        if self._close_committed:
            return
        if AppSettings.get_sco_start_mode() == AppSettings.SCO_START_WITH_APP:
            self.sco_btn.setChecked(True)
        self._sync_game_watch()

    def _sync_game_watch(self):
        """Watch for Star Citizen while Auto start is on With Star Citizen. A
        game already running counts as starting."""
        wanted = (AppSettings.get_sco_start_mode() == AppSettings.SCO_START_WITH_GAME
                  and AppSettings.get_feature_on(AppSettings.FEATURE_OVERLAY)
                  and not self._close_committed)
        if self._game_watch is None:
            if not wanted:
                return
            from src.gui.sco_autostart import GameWatch
            self._game_watch = GameWatch(parent=self)
            self._game_watch.started.connect(self._on_star_citizen_started)
            self._game_watch.closed.connect(self._on_star_citizen_closed)
        self._game_watch.set_watching(wanted)

    def _on_star_citizen_started(self):
        if not self.sco_btn.isChecked():
            logger.info("SCO: Star Citizen started, so the overlay does")
            self.sco_btn.setChecked(True)
            self._sco_started_by_game = True

    def _on_star_citizen_closed(self):
        """Stop the overlay the game started. One the player started, or
        stopped and started again, is theirs."""
        if self._sco_started_by_game:
            logger.info("SCO: Star Citizen closed, so the overlay stops")
            self.sco_btn.setChecked(False)

    # -- how the game stands, for the Overlay tab's card (4.0.1) ---------------

    def _show_sco_status(self):
        """Tell the Overlay tab which screen Star Citizen is on and whether its
        window mode lets the overlay show. Asked every few seconds while the
        tab shows, so it does nothing slow."""
        from src.gui.game_screen import running_game_screen
        from PyQt6.QtGui import QGuiApplication

        from src.gui.screen_grab import hdr_status
        screen = running_game_screen()
        # The screen the readers grab: the game's, else the primary one (#770).
        grabbed = screen if screen is not None else QGuiApplication.primaryScreen()
        self.overlay_tab.set_status(OverlayStatus(
            screen.name() if screen is not None else None, self._game_is_borderless(),
            self._sco_decoder_stopped, hdr_status(grabbed).value))

    def _game_is_borderless(self) -> Optional[bool]:
        """The window mode the active channel's game saved, read again only
        when the game has written its profile since. None when not known."""
        from src.utils.game_profile import PROFILE_ATTRIBUTES, is_borderless
        folder = AppSettings.get_saved_channel_install_path()
        try:
            key = (folder, (Path(folder) / PROFILE_ATTRIBUTES).stat().st_mtime_ns)
        except OSError:
            return None
        if self._borderless_read[0] != key:
            self._borderless_read = (key, is_borderless(folder))
        return self._borderless_read[1]

    def _on_sco_decoder_failed(self):
        self._sco_decoder_stopped = True
        self.statusBar().showMessage(tr("sco.decoder_stopped"))
        self._show_sco_status()

    # -- the scan area and the sample (4.0.1) ----------------------------------

    def _set_sco_scan_area(self):
        """Set scan area: open the box over the screen Star Citizen is on. The
        overlay's own windows go meanwhile, and so does this one when it
        covers the game."""
        self._scan_area_from = None
        if self._scan_area_picker is not None:
            self._scan_area_picker.begin()
            return
        if not self._make_scan_area_picker():
            return
        if self._sco_overlay is not None:
            self._sco_overlay.set_paused(True)
        from src.gui.game_screen import running_game_screen
        if running_game_screen() == self.screen():
            self.lower()
        self._scan_area_picker.begin()

    def _set_sco_scan_area_from_drawer(self):
        """Set scan area on the drawer's Settings tab, pressed in game: this
        window stays where it is, and the game gets the focus back that the
        press took from it once the box closes. The box opens before the
        drawer goes: the other way round Windows hands the focus to the game
        in between, which takes hold of the pointer."""
        if self._scan_area_picker is not None or not self._make_scan_area_picker():
            return
        self._scan_area_from = self._sco_overlay.window_behind_drawer()
        self._scan_area_picker.begin()
        self._sco_overlay.set_paused(True)

    def _make_scan_area_picker(self) -> bool:
        """The box for the screen Star Citizen is on, not shown yet. False
        with no screen at all."""
        from src.gui.game_screen import game_screen
        from src.gui.sco_scan_area import ScanAreaPicker
        screen = game_screen()
        if screen is None:
            return False
        self._scan_area_picker = ScanAreaPicker(
            screen, AppSettings.get_sco_scan_area(), AppSettings.get_sco_label_size())
        self._scan_area_picker.saved.connect(self._save_sco_scan_area)
        self._scan_area_picker.closed.connect(self._on_scan_area_closed)
        return True

    def _save_sco_scan_area(self, area):
        logger.info("SCO: scan area set to %s", area)
        AppSettings.set_sco_scan_area(area)
        if self._sco_overlay is not None:
            self._sco_overlay.set_scan_area(area)
            self._sco_overlay.drawer.refresh_settings_page()
        if self._scan_area_from is None:
            self.overlay_tab.refresh_picture()
        else:
            self.overlay_tab.refresh_picture_soon()     # the game waits for its focus

    def _reset_sco_scan_area(self):
        """Reset scan area: back to the usual spot at once, and the box with it
        if that is open on another screen."""
        from src.utils.sco_scan_area import DEFAULT_AREA
        if self._scan_area_picker is not None:
            self._scan_area_picker.reset()
        self._save_sco_scan_area(DEFAULT_AREA)

    def _on_scan_area_closed(self):
        self._scan_area_picker.deleteLater()
        self._scan_area_picker = None
        before, self._scan_area_from = self._scan_area_from, None
        if self._sco_overlay is not None:
            self._sco_overlay.set_paused(False)
        if before is not None:
            give_focus_back(before)
        elif not self._close_committed:
            self.raise_()
            self.activateWindow()

    def _toggle_sco_sample(self):
        """Preview Overlay: what the overlay looks like as it is set now,
        whether or not it or the game runs. Pressed again, it goes."""
        overlay = self._sco_overlay
        if overlay is not None and overlay.showing_sample():
            overlay.hide_sample()
            return
        self._ready_sco_overlay()
        self._apply_sco_options()
        self._sco_overlay.show_sample()

    # -- the minerals to watch, on the Overlay tab and in the drawer -----------

    def _on_sco_watched_picked(self, ores):
        if self._sco_overlay is not None:
            self._sco_overlay.set_watched_minerals(ores)

    def _on_sco_watched_ticked(self, ores):
        AppSettings.set_sco_watched_minerals(ores)
        self.overlay_tab.set_watched(ores)

    def _set_sco_hidden_readings(self, hidden):
        """A gear on the Ship, Player or Info tab, or the Overlay tab's
        Select readings, changed which readings show: save it, and the other
        one follows."""
        AppSettings.set_sco_hidden_readings(hidden)
        self.overlay_tab.set_hidden_readings(hidden)
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.set_hidden_readings(hidden)

    def _apply_sco_panel_opacity(self, percent: int):
        """The Overlay tab's Transparency (#634), live while its slider
        moves: the drawer with its detached tabs."""
        from src.gui.sco_overlay import panel_alpha
        alpha = panel_alpha(percent)
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.set_panel_alpha(alpha)

    def _apply_sco_drawer_size(self, size):
        """The Overlay tab's Overlay height and Overlay width, live while one
        of its sliders moves (a ``sco_overlay.DrawerSize``)."""
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.set_open_size(size)

    def _refresh_sco_shops(self):
        """Load the Item Finder's shop data when the finder is shown and
        none is loaded or it is over UEX's 12 hours old. The worker reads the
        cache and asks UEX off the GUI thread (``uex_shops.load_shop_data``)."""
        import time

        from src.utils.uex_shops import MAX_AGE_S, SHOP_CACHE_FILE, UEX_RETRY_S
        drawer = self._sco_overlay.drawer
        drawer.set_shop_data(self._uex_shops, self._uex_shops_error)
        if self._uex_shop_worker is not None or self._close_committed:
            return
        if not (AppSettings.get_sco_option(AppSettings.SCO_DRAWER) and AppSettings.get_sco_option(
                AppSettings.SCO_DRAWER_SECTION_PREFIX + "finder")):
            return
        shops = self._uex_shops
        if shops is not None and 0 <= time.time() - shops.fetched_at < MAX_AGE_S:
            return
        # Offline, every option change would ask UEX again: wait a while.
        tried = self._uex_shops_tried_at
        if tried is not None and time.monotonic() - tried < UEX_RETRY_S:
            return
        self._uex_shops_tried_at = time.monotonic()
        cache_file = _sco_cache_file(SHOP_CACHE_FILE, "the shop list")
        if cache_file is None:
            return
        from src.gui.workers import UexShopDataWorker
        self._uex_shop_worker = UexShopDataWorker(cache_file)
        self._uex_shop_worker.finished.connect(self._on_uex_shops_loaded)
        self._uex_shop_worker.start()

    def _on_uex_shops_loaded(self, shops, error: str):
        self._reap_worker(self._uex_shop_worker)
        self._uex_shop_worker = None
        if shops is not None:
            self._uex_shops = shops
        self._uex_shops_error = error
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.set_shop_data(self._uex_shops, error)
            self._push_sco_info()

    def _refresh_sco_commodities(self, force: bool = False):
        """Load the Commodity tab's prices when the tab is shown and none are
        loaded or they are over an hour old, or now when *force* (its Refresh
        button). As the Item Finder's, off the GUI thread
        (``uex_commodities.load_commodity_data``)."""
        import time

        from src.utils.uex_commodities import COMMODITY_CACHE_FILE, MAX_AGE_S
        from src.utils.uex_shops import UEX_RETRY_S
        if self._sco_overlay is None:
            return
        section = self._sco_overlay.drawer.commodity
        if section.data is not self._uex_commodities:
            section.set_data(self._uex_commodities, self._uex_commodities_error)
        if not self._sco_overlay.is_running():
            return      # the tab shows in Preview Overlay too, which fetches nothing
        if self._uex_commodity_worker is not None or self._close_committed:
            return
        if not (AppSettings.get_sco_option(AppSettings.SCO_DRAWER) and AppSettings.get_sco_option(
                AppSettings.SCO_DRAWER_SECTION_PREFIX + "commodity")):
            return
        self._want_sco_distances(())            # those a preview asked for
        if not force:
            data = self._uex_commodities
            if data is not None and 0 <= time.time() - data.fetched_at < MAX_AGE_S:
                return
            tried = self._uex_commodities_tried_at
            if tried is not None and time.monotonic() - tried < UEX_RETRY_S:
                return
        self._uex_commodities_tried_at = time.monotonic()
        cache_file = _sco_cache_file(COMMODITY_CACHE_FILE, "the prices")
        if cache_file is None:
            return
        from src.gui.workers import UexCommodityDataWorker
        self._uex_commodity_worker = UexCommodityDataWorker(cache_file, force=force)
        self._uex_commodity_worker.finished.connect(self._on_uex_commodities_loaded)
        self._uex_commodity_worker.start()

    def _on_uex_commodities_loaded(self, data, error: str):
        self._reap_worker(self._uex_commodity_worker)
        self._uex_commodity_worker = None
        if data is not None:
            self._uex_commodities = data
        self._uex_commodities_error = error
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.commodity.set_data(self._uex_commodities, error)
            self._push_sco_info()

    def _refresh_sco_hangar(self):
        """Read the Executive Hangar timing from exec.xyxyll.com when the
        Info tab is shown and none is loaded or it is over
        ``exec_hangar.MAX_AGE_S`` old. The worker reads the cache and the site
        off the GUI thread (``exec_hangar.load_timing``) and falls back to the
        cache, then the built-in values."""
        import time

        from src.utils.exec_hangar import HANGAR_CACHE_FILE, MAX_AGE_S, RETRY_S
        if self._sco_overlay is None:
            return
        if self._hangar_timing is not None:
            self._sco_overlay.drawer.info.set_hangar_timing(self._hangar_timing)
        if not self._sco_overlay.is_running():
            return                      # as the prices: not for Preview Overlay
        if self._hangar_worker is not None or self._close_committed:
            return
        if not (AppSettings.get_sco_option(AppSettings.SCO_DRAWER) and AppSettings.get_sco_option(
                AppSettings.SCO_DRAWER_SECTION_PREFIX + "info")):
            return
        timing = self._hangar_timing
        if timing is not None and not timing.built_in \
                and 0 <= time.time() - timing.fetched_at < MAX_AGE_S:
            return
        tried = self._hangar_tried_at
        if tried is not None and time.monotonic() - tried < RETRY_S:
            return
        self._hangar_tried_at = time.monotonic()
        from src.gui.workers import ExecHangarTimingWorker
        self._hangar_worker = ExecHangarTimingWorker(       # with no cache, the site alone
            _sco_cache_file(HANGAR_CACHE_FILE, "the hangar timer"))
        self._hangar_worker.finished.connect(self._on_hangar_timing_loaded)
        self._hangar_worker.start()

    def _on_hangar_timing_loaded(self, timing, error: str):
        self._reap_worker(self._hangar_worker)
        self._hangar_worker = None
        self._hangar_timing = timing
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.info.set_hangar_timing(timing)

    # -- the Battlestations account link (5.0.0) -------------------------------

    def _link_battlestations(self):
        """Link account: the browser opens Battlestations, and the worker
        waits for it to come back with the code."""
        if self._bs_link_worker is not None or self._close_committed:
            return
        from src.gui.workers import BattlestationsLinkWorker
        self._bs_link_worker = BattlestationsLinkWorker()
        self._bs_link_worker.url_ready.connect(
            lambda url: QDesktopServices.openUrl(QUrl(url)))
        self._bs_link_worker.finished.connect(self._on_battlestations_linked)
        self.overlay_tab.set_battlestations(self.overlay_tab.BS_WAITING)
        self._bs_link_worker.start()

    def _cancel_battlestations_link(self):
        if self._bs_link_worker is not None:
            self._bs_link_worker.cancel()

    def _on_battlestations_linked(self, secret: str, name: str, failure: str):
        self._reap_worker(self._bs_link_worker)
        self._bs_link_worker = None
        tab = self.overlay_tab
        if not secret:
            tab.set_battlestations(tab.BS_UNLINKED,
                                   failure="" if failure == "cancelled" else failure)
            return
        AppSettings.set_battlestations_link(secret, name)
        tab.set_battlestations(tab.BS_LINKED, name)
        self._bs_answers = {}
        drawer = self._sco_drawer()
        if drawer is not None:
            self._want_battlestations_loadout(drawer.break_section.shown_hull())

    def _unlink_battlestations(self, failure: str = ""):
        """Unlink: forget the token here at once, and tell Battlestations."""
        secret = AppSettings.get_battlestations_token()
        AppSettings.set_battlestations_link("")
        self._bs_answers = {}
        self._bs_pending = ""
        self.overlay_tab.set_battlestations(self.overlay_tab.BS_UNLINKED, failure=failure)
        drawer = self._sco_drawer()
        if drawer is not None:
            drawer.break_section.clear_battlestations()
        if secret and not failure and self._bs_unlink_worker is None \
                and not self._close_committed:
            from src.gui.workers import BattlestationsUnlinkWorker
            self._bs_unlink_worker = BattlestationsUnlinkWorker(secret)
            self._bs_unlink_worker.finished.connect(self._on_battlestations_unlinked)
            self._bs_unlink_worker.start()

    def _on_battlestations_unlinked(self):
        self._reap_worker(self._bs_unlink_worker)
        self._bs_unlink_worker = None

    def _want_battlestations_loadout(self, hull: str, for_ship_tab: bool = False):
        """Ask Battlestations once a session for *hull*'s readout: the
        loadout the player saved for it while linked, else its stock fit.
        The Resolver asks only while linked; the Ship tab (5.0.0) asks for
        the hull flown either way, as stock needs no account."""
        from src.utils.mining_break import ship_for
        if not hull or hull in self._bs_answers or self._close_committed:
            return
        # Telemetry asks five times a second: after a failure, wait a minute.
        if time.monotonic() - self._bs_failed.get(hull, -BS_RETRY_S) < BS_RETRY_S:
            return
        secret = AppSettings.get_battlestations_token()
        if not for_ship_tab and (not secret or ship_for(hull) is None):
            return
        if self._bs_loadout_worker is not None:
            self._bs_pending = hull
            return
        from src.gui.workers import BattlestationsLoadoutWorker
        self._bs_loadout_worker = BattlestationsLoadoutWorker(hull, secret)
        self._bs_loadout_worker.finished.connect(self._on_battlestations_loadout)
        self._bs_loadout_worker.start()

    def _on_battlestations_loadout(self, hull: str, answer, state: str):
        self._reap_worker(self._bs_loadout_worker)
        self._bs_loadout_worker = None
        if state == "unlinked":
            self._unlink_battlestations(failure="unlinked")
            return
        if state == "failed":
            self._bs_failed[hull] = time.monotonic()
        if state == "ok":              # a failure is asked again a minute later
            self._bs_answers[hull] = answer
            self._show_battlestations_loadouts()
        pending, self._bs_pending = self._bs_pending, ""
        if pending and pending != hull:
            self._want_battlestations_loadout(pending)

    def _show_battlestations_loadouts(self):
        """Hand the Resolver each saved loadout, fitted to the parts it has
        (while linked), and the Ship tab the readout of the hull flown."""
        from src.utils.battlestations import mining_loadout
        drawer = self._sco_drawer()
        if drawer is None:
            return
        if AppSettings.get_battlestations_token():
            section = drawer.break_section
            for hull, answer in self._bs_answers.items():
                section.set_battlestations_loadout(hull, mining_loadout(answer, section.parts()))
        self._show_ship_loadout(drawer)

    def _show_ship_loadout(self, drawer):
        """The Ship tab's Loadout group: Battlestations' readout of the hull
        flown, asked for the first time it is flown, while the tab is on."""
        from src.utils.battlestations import ship_loadout
        snapshot = self._telemetry_snapshot
        ship = snapshot.ship if snapshot is not None else None
        hull = (ship.class_name or "") if ship is not None \
            and self._telemetry_status == STATUS_LIVE else ""
        if hull and self._sco_overlay is not None and self._sco_overlay.is_running() \
                and AppSettings.get_sco_option(AppSettings.SCO_DRAWER) \
                and AppSettings.get_sco_option(AppSettings.SCO_DRAWER_SECTION_PREFIX + "ship"):
            self._want_battlestations_loadout(hull, for_ship_tab=True)
        drawer.ship.set_loadout(ship_loadout(self._bs_answers.get(hull)) if hull else None)

    def _want_sco_distances(self, pairs):
        """The Commodity tab, or the Item Finder's Nearest sort (#652), needs
        these terminal distances: ask UEX for them
        on one worker, queueing what comes in while it runs. What comes in
        while the overlay does not run (Preview Overlay shows the tab too)
        waits for its start (``_refresh_sco_commodities``)."""
        self._uex_distances_wanted |= set(pairs)
        if self._uex_distance_worker is not None or self._close_committed \
                or not self._uex_distances_wanted \
                or self._sco_overlay is None or not self._sco_overlay.is_running():
            return
        from src.gui.workers import UexDistanceWorker
        from src.utils.uex_commodities import DISTANCE_CACHE_FILE
        cache_file = _sco_cache_file(DISTANCE_CACHE_FILE, "the distances")
        if cache_file is None:
            return                      # they wait for the next ask
        pairs, self._uex_distances_wanted = self._uex_distances_wanted, set()
        self._uex_distance_worker = UexDistanceWorker(cache_file, pairs)
        self._uex_distance_worker.finished.connect(self._on_uex_distances_loaded)
        self._uex_distance_worker.start()

    def _on_uex_distances_loaded(self, known, pairs, error: str):
        self._reap_worker(self._uex_distance_worker)
        self._uex_distance_worker = None
        if self._sco_overlay is not None:
            drawer = self._sco_overlay.drawer
            section = drawer.commodity
            missing = {p for p in pairs if p not in known}
            if missing and not error:
                # Left for the next batch: a later render asks again. After
                # a failure they wait for the tab's Refresh (the finder's:
                # the next start), so an offline PC is not asked in a loop.
                section.distances_failed(missing)
                drawer.finder_distances_failed(missing)
            if known:
                section.set_distances(known)
                drawer.set_finder_distances(known)
        if not error:
            self._want_sco_distances(())

    def _stop_sco_log_watcher(self):
        self._sco_log_waits_for_strings = False
        if self._sco_log_worker is not None:
            self._sco_log_worker.requestInterruption()
            self._reap_worker(self._sco_log_worker)
            self._sco_log_worker = None

    @staticmethod
    def _live_game_log() -> Optional[Path]:
        """The active channel's Game.log, for the Earnings tab: any channel's,
        since nothing it reads there outlives the session."""
        from src.utils.blueprint_log_scanner import LIVE_LOG_NAME
        folder = AppSettings.get_channel_install_path()
        return Path(folder) / LIVE_LOG_NAME if folder and _is_dir_safe(folder) else None

    def _start_sco_log_watcher(self):
        """Watch the active channel's Game.log for blueprints earned mid-session.

        Only LIVE and HOTFIX, like the Scan (#446): the owned set is shared,
        so a blueprint earned on a test server must not be marked owned.
        Skipped quietly for other channels and without a valid install path:
        the drawer still works, it just won't pick up new blueprints on its
        own. ``_on_channel_changed`` restarts it for the new channel. A
        language switch does not: the running game keeps the language it was
        started in, so the watch keeps the notification texts it started
        with (#564).

        It waits for loaded strings (#627, the overlay can start before any
        are): the names a log holds are matched to items (#372) and renamed
        across languages (#569) through them. ``_recompute_owned`` starts it
        with the first load. It misses nothing meanwhile, since it reads the
        current Game.log from the Scan's watermark whenever it starts.
        """
        from src.utils.blueprint_log_scanner import LIVE_LOG_NAME
        if not getattr(self, "_known_item_names", None):
            if not getattr(self, "_sco_log_waits_for_strings", False):
                logger.info("SCO: live blueprint watch waits for strings to load")
            self._sco_log_waits_for_strings = True
            return
        self._sco_log_waits_for_strings = False
        channel = AppSettings.get_active_channel()
        if channel not in _SCANNED_CHANNELS:
            logger.info(f"SCO: live blueprint watch off on {channel} (LIVE and HOTFIX only)")
            return
        channel_path = AppSettings.get_channel_install_path()
        if not channel_path or not _is_dir_safe(channel_path):
            logger.warning("SCO: no valid channel install path; live blueprint watch off")
            return
        since = AppSettings.get_blueprint_log_watermark(channel=channel)
        self._sco_log_worker = LiveBlueprintLogWorker(
            Path(channel_path) / LIVE_LOG_NAME, since,
            _blueprint_notification_files(channel, channel_path))
        self._sco_log_worker.blueprints_found.connect(self._on_sco_blueprints_found)
        self._sco_log_worker.start()

    def _on_sco_blueprints_found(self, raw_names, newest):
        """Fold blueprints the live watcher saw into the owned set.

        The persisted watermark is left to the Scan: the watcher reads only
        the current Game.log, so advancing the mark here would make the next
        Scan skip sessions rotated into logbackups since it last ran. The
        watcher's own ``since`` already stops it counting an event twice.
        """
        owned = AppSettings.get_owned_items()
        new_names = sorted(self._owned_names_from_log(raw_names) - owned)
        if not new_names:
            return
        logger.info(f"SCO: {len(new_names)} new blueprint(s) from Game.log: {new_names}")
        AppSettings.set_owned_items(owned | set(new_names))
        self._recompute_owned()
        if self._sco_overlay is not None:
            self._sco_overlay.drawer.notify_new(new_names)

    def _on_sco_hotkey_problem(self, problem: str):
        """The drawer hotkey could not be held (#523): say so on the Overlay
        tab, and in the status bar, since the player may be in game."""
        self.overlay_tab.set_hotkey_problem(problem)
        if problem:
            self.statusBar().showMessage(hotkey_problem_text(problem))

    def _on_sco_scan_decoder_toggled(self, on: bool):
        """The drawer's scan decoder switch: same setting as the Overlay tab's."""
        AppSettings.set_sco_option(AppSettings.SCO_SCAN_DECODER, on)
        self.overlay_tab.set_option(AppSettings.SCO_SCAN_DECODER, on)
        self._apply_sco_options()

    # -- game telemetry (#636) -------------------------------------------------

    def _on_read_telemetry_toggled(self, on: bool):
        """The Overlay tab's Enable game telemetry switch (already saved): add
        or take out the user.cfg lines in every installed channel, then start
        or stop the reader."""
        from src.utils.user_cfg import set_telemetry_in_installed_channels
        self._telemetry_cfg_failed = set_telemetry_in_installed_channels(on)
        # Without it Enable tablet tabs on overlay brings nothing: the drawer is back to
        # Ship, Controls and Player.
        self._apply_sco_options()
        self._sync_telemetry_reader()

    def _telemetry_wanted(self) -> bool:
        """While the overlay runs, or Safe Citizen is on, with the Overlay
        tab's Enable game telemetry switch on."""
        overlay = getattr(self, "_sco_overlay", None)   # closeEvent may run first
        running = overlay is not None and overlay.is_running()
        safe = (AppSettings.get_feature_on(AppSettings.FEATURE_SAFE_CITIZEN)
                and AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON))
        guard = getattr(self, "_citizen_guard", None)
        guarding = guard is not None and guard.on and guard.wants_telemetry
        return ((running or safe or guarding) and AppSettings.get_sco_read_telemetry()
                and not self._close_committed)

    def _sync_telemetry_reader(self):
        """Run the reader while the overlay runs with the switch on, and stop
        it otherwise. Run on the overlay's start (through
        ``_apply_sco_options``), its stop and every change of the switch."""
        if not hasattr(self, "overlay_tab"):
            return
        if self._telemetry_wanted():
            if self._telemetry_worker is None:
                from src.utils.user_cfg import set_telemetry_in_installed_channels
                # The lines may have gone (a game update, another tool): put
                # them back. A file that already has them is not written.
                self._telemetry_cfg_failed = set_telemetry_in_installed_channels(True)
                from src.gui.workers import GameTelemetryWorker
                worker = GameTelemetryWorker(passphrases=self._telemetry_passphrases,
                                             actions_off=self._game_actions_off,
                                             allowed=AppSettings.get_sco_game_controls)
                worker.passphrase_source.connect(
                    lambda source, w=worker: self._on_telemetry_passphrase_source(w, source))
                worker.status_changed.connect(
                    lambda status, w=worker: self._on_telemetry_status(w, status))
                worker.state_changed.connect(
                    lambda snapshot, w=worker: self._on_telemetry_state(w, snapshot))
                worker.control_answered.connect(
                    lambda *answer, w=worker: self._on_game_control_answered(w, *answer))
                worker.finished.connect(lambda w=worker: self._on_telemetry_reader_done(w))
                self._telemetry_worker = worker
                self._telemetry_status = "waiting"
                worker.start()
        else:
            self._stop_telemetry_reader()
            self._telemetry_status = "off"
            self._telemetry_snapshot = None
        self._show_telemetry()

    @staticmethod
    def _telemetry_passphrases() -> list:
        """The telemetry passphrases to offer Star Citizen 5.0, asked by the
        reader (on its thread) before each connection: each installed
        channel's game profile, the open channel first, then the one pasted
        on the Overlay tab."""
        from src.utils.sc_telemetry import PASTED_SOURCE, profile_passphrases
        found = profile_passphrases(AppSettings.get_sc_install_root(),
                                    AppSettings.get_active_channel())
        pasted = AppSettings.get_sco_telemetry_passphrase()
        if pasted and all(pasted != phrase for _source, phrase in found):
            found.append((PASTED_SOURCE, pasted))
        return found

    def _on_telemetry_passphrase_source(self, worker, source: str):
        if worker is self._telemetry_worker:
            self.overlay_tab.set_passphrase_source(source)

    def _restart_telemetry_reader(self):
        """A new passphrase was pasted: connect again with it now rather
        than at the reader's next retry."""
        self._stop_telemetry_reader()
        self._sync_telemetry_reader()

    def _stop_telemetry_reader(self, wait: bool = False):
        worker = getattr(self, "_telemetry_worker", None)
        if worker is None:
            return
        self._telemetry_worker = None
        # Held until its thread has ended (_on_telemetry_reader_done). Once its run()
        # has returned only its own connections would, in a circle that Python's
        # collector breaks, and Qt ends the app when that happens before it has wound
        # the thread up.
        self._ending_readers.add(worker)
        worker.stop()
        if wait:
            worker.wait(5000)

    def _on_telemetry_status(self, worker, status: str):
        if worker is not self._telemetry_worker:
            return
        self._telemetry_status = status
        self._show_telemetry()

    def _on_telemetry_state(self, worker, snapshot):
        if worker is not self._telemetry_worker:
            return
        self._telemetry_snapshot = snapshot
        self._show_telemetry()

    # -- game controls (4.1.0) -------------------------------------------------

    def _press_game_control(self, control: str, choice: str):
        """A press on the drawer's Controls tab, made there or on a tablet:
        the one place that has anything sent to the game. It asks for Enable
        game controls itself, not only the tab for whether it shows."""
        worker = self._telemetry_worker
        if worker is None or not AppSettings.get_sco_game_controls():
            self._on_game_control_answered(worker, control, choice, False, False)
            return
        worker.press_control(control, choice)

    def _on_game_control_answered(self, worker, control: str, choice: str, took: bool,
                                  off: bool):
        drawer = self._sco_drawer()
        if worker is self._telemetry_worker and drawer is not None:
            drawer.controls.answered(control, choice, took, off)

    @staticmethod
    def _game_actions_off(source: str) -> bool:
        """Whether Star Citizen's own Game Telemetry Actions option is off,
        asked by the reader (on a thread of its own) for a press it is not
        sure the game took: as the profile of the channel whose passphrase
        the game took has it, or the open channel's for a pasted one."""
        from src.utils.game_controls import actions_off
        from src.utils.sc_telemetry import PASTED_SOURCE
        root = AppSettings.get_sc_install_root()
        if not root:
            return False
        channel = source if source not in ("", PASTED_SOURCE) else AppSettings.get_active_channel()
        return actions_off(Path(root) / channel)

    def _on_telemetry_reader_done(self, worker):
        """A reader ended: reaped here, on the GUI thread. One that ended on
        its own (no grpcio) keeps its status for the tabs."""
        worker.wait()
        worker.deleteLater()
        self._ending_readers.discard(worker)
        if worker is self._telemetry_worker:
            self._telemetry_worker = None

    def _show_telemetry(self):
        """Hand the reader's status and state to the drawer's tabs, the
        Commodity tab's Ship and Wallet, and the Overlay tab's status line."""
        status, snapshot = self._telemetry_status, self._telemetry_snapshot
        self.overlay_tab.set_telemetry_status(status, self._telemetry_cfg_failed)
        safe = getattr(self, "_safe_citizen", None)
        if safe is not None:
            safe.set_telemetry(status, snapshot)
        self._earnings.set_telemetry(status, snapshot)
        guard = getattr(self, "_citizen_guard", None)
        if guard is not None:
            guard.set_telemetry(status, snapshot)
        drawer = self._sco_drawer()
        if drawer is None:
            return
        drawer.set_telemetry(status, snapshot)
        ship = snapshot.ship if snapshot is not None else None
        if self._sco_overlay is not None:
            # Follow my ship (#715): the maker of the ship sat in, while live.
            live = status == STATUS_LIVE and ship is not None
            self._sco_overlay.set_vehicle(ship.class_name if live else "")
        self._show_ship_loadout(drawer)
        player = snapshot.player if snapshot is not None else None
        here = self._telemetry_terminal(player.location if player is not None else ())
        commodity = (here,
                     (ship.name or None) if ship is not None else None,
                     player.wallet if player is not None else None)
        # Five times a second: the routes are worked out again only when the
        # place, the ship or the wallet changed.
        if commodity != self._telemetry_commodity:
            self._telemetry_commodity = commodity
            drawer.commodity.set_telemetry(here=commodity[0], ship=commodity[1],
                                           wallet=commodity[2])

    def _telemetry_terminal(self, location) -> Optional[str]:
        """The Commodity tab's Location from the game's: the UEX
        terminal there, or None. Worked out again only when the location or
        the price data changed (frames come five times a second)."""
        data = self._uex_commodities
        key = (tuple(location or ()), id(data))
        cached = getattr(self, "_telemetry_terminal_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1]
        terminal = data.terminal_at(location) if data is not None and location else None
        label = terminal.label() if terminal is not None else None
        self._telemetry_terminal_cache = (key, label)
        return label

    def _push_sco_info(self, drawer=None):
        """Smart Citizen's own state for the drawer's Info tab: the channel,
        the language, whether the game has the strings applied, and when the
        UEX data was fetched and the enhancements generated. *drawer* is the
        overlay's own unless given."""
        drawer = drawer or self._sco_drawer()
        if drawer is None:
            return
        loaded = bool(getattr(self, "entries", None))
        drawer.info.set_app_state(AppSettings.get_active_channel(),
                                  AppSettings.get_selected_language(),
                                  (not self._apply_dirty) if loaded else None)
        stamp = AppSettings.get_base_ini_leaf().parent / AppSettings.ENHANCEMENTS_STAMP_NAME
        try:
            generated = stamp.stat().st_mtime if stamp.stat().st_size else None
        except OSError:
            generated = None
        prices = self._uex_commodities.fetched_at if self._uex_commodities is not None else None
        shops = self._uex_shops.fetched_at if self._uex_shops is not None else None
        drawer.info.set_data_ages(prices, shops, generated)

    def _on_sco_owned_toggled(self, name: str, owned_now: bool):
        """The drawer's checkbox: same owned set the Blueprint Tracker edits."""
        owned = AppSettings.get_owned_items()
        if owned_now:
            owned.add(name)
        else:
            owned.discard(name)
        AppSettings.set_owned_items(owned)
        self._recompute_owned()

    def _on_apply_owned_tags_clicked(self):
        """Manual "Apply Owned Tags" button: force a re-weave on demand
        instead of relying on it happening as a side effect of moving an
        item between the Available/Owned lists or a log scan. Apply
        Enhancements leaves the button lit, so a click often comes right
        after it: the re-weave marks Apply dirty, and only the background
        check can say the game file already holds every tag."""
        self._recompute_owned()
        self._maybe_refresh_apply_dirty()
        self.statusBar().showMessage(tr("blueprint_tracker.owned_tags_refreshed"))

    def _run_blueprint_log_scan(self):
        """Scan SC logs for received-blueprint events and fold them into the
        owned set. Launched by the Blueprint Tracker tab's "BP Scan" button;
        runs in a background worker with a progress dialog.

        Reads Game.log + logbackups/*.log for "Received Blueprint" reward
        notifications — the game's own record of every blueprint the player
        has actually earned, independent of whether it's shown up in a loaded
        mission's reward text yet. Only events newer than the last scan's
        watermark are imported (#222), so re-running the scan against a
        still-growing Game.log doesn't re-walk the player's whole history
        every time.

        Always covers LIVE, plus HOTFIX when its folder is present -- they run
        on the same server and share one account progression, so a blueprint
        earned on one shows up in the other's logs too (#268). There is no
        checkbox for it, and the channel selected in Config makes no
        difference (#446). PTU/EPTU/TECH-PREVIEW are never included; those are
        separate test servers with their own progression, wiped more often.
        Each queued channel runs through the same single-channel worker in
        turn; only one combined summary/owned-set write happens once every
        queued channel has been scanned.
        """
        if self._bp_log_scan_worker is not None:
            return  # already scanning
        self._bp_scan_silent = False  # #386: a manual click always reports normally

        root = AppSettings.get_sc_install_root()
        if not root or not _is_dir_safe(root):
            QMessageBox.warning(
                self,
                tr("enhancements.bp_scan_title"),
                tr("enhancements.bp_scan_no_path"),
            )
            return

        queue = _scan_queue_for_root(root)
        if not queue:
            QMessageBox.information(
                self,
                tr("enhancements.bp_scan_title"),
                tr("enhancements.bp_scan_no_live_hotfix"),
            )
            return

        self._bp_scan_queue = queue
        self._bp_scan_new_names = set()
        # #308: "Rescan all logs" bypasses the saved watermark for every
        # queued channel this run, re-walking each back to the scanner's
        # epoch floor. Read once here (not inside the worker) so a scan
        # already in flight isn't affected by the checkbox changing mid-scan.
        self._bp_scan_force_rescan = self.blueprint_tracker_tab.is_force_rescan_checked()
        self.blueprint_tracker_tab.set_scan_logs_enabled(False)
        self._start_next_blueprint_scan()

    def _start_next_blueprint_scan(self):
        """Pop the next queued channel and start its worker (#268).

        Silently skips a queued channel with no valid install path (logged,
        not surfaced as a dialog -- the install root was already validated
        with a user-facing warning in _run_blueprint_log_scan; this only
        guards the rarer case of a channel whose install turns out to be
        incomplete) and moves on to the next one. Finalizes once the queue is
        empty.

        The one place a scan worker is started, so it is also where a channel
        outside _SCANNED_CHANNELS is refused (#446): PTU, EPTU and
        TECH-PREVIEW are never scanned, even if something put one in the queue.
        """
        if not self._bp_scan_queue:
            self._finish_blueprint_scan_queue()
            return

        channel = self._bp_scan_queue.pop(0)
        if channel not in _SCANNED_CHANNELS:
            logger.error(f"BP Scan: refusing to scan {channel!r}; only LIVE and HOTFIX are ever scanned (#446)")
            self._start_next_blueprint_scan()
            return
        self._bp_scan_channel = channel

        root = AppSettings.get_sc_install_root()
        channel_path = str(Path(root) / channel) if root else ""
        if not channel_path or not _is_dir_safe(channel_path):
            logger.warning(f"BP Scan: skipping {channel} -- no valid install path")
            self._start_next_blueprint_scan()
            return

        since = _blueprint_scan_since(
            self._bp_scan_force_rescan, AppSettings.get_blueprint_log_watermark(channel=channel)
        )
        self._bp_log_scan_worker = BlueprintLogScanWorker(
            channel_path, since, _blueprint_notification_files(channel, channel_path))
        # #386: a silent (startup auto-scan) run gets no progress dialog --
        # it's a background operation, not something the user launched, so
        # popping a window the moment the app starts would defeat the point.
        # The status bar connection below still shows its progress text.
        if self._bp_scan_silent:
            self._bp_log_scan_progress = None
        else:
            self._bp_log_scan_progress = AnimatedProgressDialog(
                tr("enhancements.bp_scan_starting"),
                parent=self,
                title=tr("enhancements.bp_scan_title"),
            )
            self._bp_log_scan_worker.progress.connect(self._bp_log_scan_progress.setLabelText)
            self._bp_log_scan_worker.progress_pct.connect(self._bp_log_scan_progress.set_progress)
        self._bp_log_scan_worker.progress.connect(self._show_blueprint_scan_status)
        self._bp_log_scan_worker.error.connect(self._on_blueprint_log_scan_error)
        self._bp_log_scan_worker.finished.connect(self._on_blueprint_log_scan_finished)
        self._bp_log_scan_worker.start()

    def _show_blueprint_scan_status(self, message: str) -> None:
        """The scan's progress in the status bar, with or without its
        dialog (#386), remembered so the run's end can take it down
        (#527)."""
        self._bp_scan_status = message
        self.statusBar().showMessage(message)

    def _on_blueprint_log_scan_error(self, message: str):
        logger.error(f"BP Scan failed: {message}")
        if self._bp_log_scan_progress is not None:
            self._bp_log_scan_progress.close()
            self._bp_log_scan_progress = None

    def _owned_names_from_log(self, raw_names) -> set:
        """Normalize raw blueprint names from SC logs to the owned-set identity.

        Shared by the Blueprint Tracker's Scan and the Smart Citizen Overlay's
        live Game.log watcher, so both match names the same way.
        """
        from src.utils.owned_items import (
            enclosings_from_tag_configs, normalize_item_name,
            resolve_against_catalogue,
        )

        # Normalize raw log names to the shared owned-set identity; drop blanks.
        enclosings = enclosings_from_tag_configs(AppSettings.get_all_tag_configs())
        catalogue = self._known_item_names or set()
        recovers = bool(catalogue) and AppSettings.get_active_channel() in _SCANNED_CHANNELS

        def name_of(raw: str) -> str:
            """What *raw* names. The style that is set now is only a guess at a
            log's, so it is taken off a name that the recovery below cannot
            place as it is: with no brackets set, "C-788 Cannon (Physical-S4)"
            would lose its "C-788"."""
            plain = normalize_item_name(raw, written=self._item_names_written)
            if recovers and (plain in catalogue
                             or resolve_against_catalogue(plain, catalogue) is not None):
                return plain
            return normalize_item_name(
                raw, enclosings=enclosings, written=self._item_names_written)

        scanned = {name_of(n) for n in raw_names}
        scanned.discard("")

        # #569: a log holds each name as the game showed it, in the language
        # the game was set to then, so an older log can name a blueprint in
        # another language. It is renamed through its loc key, as the load
        # does with the owned set, or the scan would add a second entry for
        # an item already owned. Before the #372 recovery below, which could
        # fold such a name into a shorter item whose name it ends with. Not
        # tied to the Config channel as that recovery is (#446): it matches
        # loc keys exactly, never a shorter name, and the next load would
        # rename the name in any channel anyway.
        scanned, _renamed = self._rename_from_other_languages(scanned, "BP scan")

        # #372: Star Citizen logs whatever name it was DISPLAYING, so a
        # player who previously ran a different localization editor has
        # that tool's naming baked into their old logs forever. Those names
        # match nothing here, so their blueprints silently never show as
        # owned, and regenerating cannot help because the bad names are in
        # the logs rather than in anything we write.
        #
        # Anything that already matches the catalogue is left alone; only
        # otherwise-unusable names are put through recovery, which anchors
        # on the real item list instead of on any one tool's format (see
        # resolve_against_catalogue). Deliberately _known_item_names, not
        # _bp_item_names: the latter only covers names currently offered
        # as a mission reward, so a real item merely rotated out of every
        # mission's reward pool this patch would misread as "foreign" and
        # could resolve into an unrelated shorter item (see
        # owned_items.repair_foreign_owned_names' docstring).
        # #446: _known_item_names is the item list of the channel selected
        # in Config, and the scan no longer follows Config. Recovery is only
        # trustworthy when that list belongs to the same family as the logs
        # (LIVE and HOTFIX, near-identical builds). With a test channel
        # selected, a LIVE log name missing from the test build's list could
        # resolve to a shorter real item and mark the wrong blueprint owned,
        # so recovery is skipped and the name is kept as logged.
        if recovers:
            recovered = set()
            for nm in sorted(scanned - catalogue):
                real = resolve_against_catalogue(nm, catalogue)
                if real is not None:
                    logger.info(
                        f"BP scan: recovered {real!r} from foreign-formatted "
                        f"log name {nm!r} (#372)"
                    )
                    scanned.discard(nm)
                    recovered.add(real)
            scanned |= recovered
        return scanned

    def _on_blueprint_log_scan_finished(self, result):
        """Fold one queued channel's scan result into the running total, then
        either start the next queued channel or finalize (#268).

        Owns all owned-set / watermark mutation (the worker stays read-only),
        so every settings write happens on the main thread. ``result`` is a
        ``ScanResult`` or ``None`` when the scan errored (already surfaced via
        ``_on_blueprint_log_scan_error``) -- either way the queue still
        advances, so one channel's failure doesn't abandon the rest.
        """
        if self._bp_log_scan_progress is not None:
            self._bp_log_scan_progress.close()
            self._bp_log_scan_progress = None
        self._reap_worker(self._bp_log_scan_worker)
        self._bp_log_scan_worker = None

        channel = self._bp_scan_channel
        self._bp_scan_channel = None

        if result is not None:
            self._bp_scan_read = True
            scanned = self._owned_names_from_log(result.names)

            owned = AppSettings.get_owned_items()
            # Exclude names another queued channel already claimed this run,
            # so a blueprint visible in both LIVE's and HOTFIX's logs isn't
            # double-counted in the final summary.
            new_this_channel = scanned - owned - self._bp_scan_new_names
            self._bp_scan_new_names |= new_this_channel

            # Advance this channel's own watermark even when nothing new was
            # imported, so a growing Game.log's already-seen events aren't
            # reparsed next time.
            if result.latest_timestamp is not None:
                prev = AppSettings.get_blueprint_log_watermark(channel=channel)
                newest = (
                    result.latest_timestamp if prev is None
                    else max(prev, result.latest_timestamp)
                )
                AppSettings.set_blueprint_log_watermark(newest, channel=channel)

        if self._bp_scan_queue:
            self._start_next_blueprint_scan()
        else:
            self._finish_blueprint_scan_queue()

    def _finish_blueprint_scan_queue(self):
        """Write the combined owned-set change and report the result,
        covering every channel scanned this run (#268).

        #386: a silent (startup auto-scan) run reports via the status bar
        instead of the modal summary dialogs below -- consumed here, one-shot
        per run, same as the force-rescan checkbox reset just below. Also the
        single terminal point for every run regardless of source (manual or
        auto-scan) or per-channel errors, so it's where the "Scan Logs"
        button re-enables (#386 review) -- it was disabled the moment this
        run actually started, in _run_blueprint_log_scan or
        _maybe_auto_scan_blueprints.
        """
        self.blueprint_tracker_tab.set_scan_logs_enabled(True)
        # The scan's last progress text ("Finishing up…") stayed in the
        # status bar for the rest of the session (#527): nothing else
        # writes there once the app is idle, and neither a run that found
        # nothing nor the summary box replaced it. Taken down only while it
        # is still the scan's, so a message another job showed since then
        # stays.
        if self._bp_scan_status and self.statusBar().currentMessage() == self._bp_scan_status:
            self.statusBar().clearMessage()
        self._bp_scan_status = ""
        silent = self._bp_scan_silent
        self._bp_scan_silent = False
        # #416: a scan also adds any starter blueprint every player owns that
        # is not recorded yet (no log records them): all of them on the first
        # scan, and one declared in a later release on the scan after it.
        # Listed with the scan's own finds so the summary shows what arrived.
        # Empty once every declared starter is recorded.
        new_names = sorted(self._bp_scan_new_names | self._seed_default_owned_blueprints())
        self._bp_scan_new_names = set()
        # #308: one-shot -- the checkbox is consumed by the whole queued run
        # (every channel), whether it found anything new or errored, so it
        # doesn't silently keep forcing a full rescan on every future click.
        self.blueprint_tracker_tab.reset_force_rescan_checkbox()
        if self._bp_scan_read:
            from datetime import datetime
            AppSettings.set_blueprint_last_scan(
                datetime.now(), sum(not self._is_unknown_name(nm) for nm in new_names))
            self.blueprint_tracker_tab.refresh_last_scan()
        self._bp_scan_read = False

        if not new_names:
            if not silent:
                QMessageBox.information(
                    self,
                    tr("enhancements.bp_scan_title"),
                    tr("enhancements.bp_scan_none"),
                )
            return

        owned = AppSettings.get_owned_items()
        AppSettings.set_owned_items(owned | set(new_names))
        self._recompute_owned()
        # _recompute_owned() marks Apply dirty, but a new owned blueprint only
        # changes the game file where a mission lists it, and starters (#416)
        # are in no mission's list. Let the background check decide, as a
        # reload does, so the first scan after updating doesn't leave Apply
        # red and the close prompt armed over a file that would not change.
        self._maybe_refresh_apply_dirty()
        # _recompute_owned() just did the exact re-weave Apply Owned Tags
        # performs, so mark the button clean rather than dirty (#296) —
        # otherwise it stayed red immediately after the summary below told
        # the user its tags were applied.
        self.blueprint_tracker_tab.mark_owned_clean()
        self._report_blueprints_added(new_names, silent)

    def _report_blueprints_added(self, new_names, silent: bool) -> None:
        """Tell the user which blueprints were just added to the Owned set:
        the summary box, or for a *silent* run (the startup auto-scan) a
        status bar message. Shared by the scan finish and a load that
        finishes a deferred starter-blueprint seed (#416).

        A name that no item has is not reported as a blueprint added, since it
        gets no tag and is not counted, but apart, with what it means."""
        unknown = [nm for nm in new_names if self._is_unknown_name(nm)]
        new_names = [nm for nm in new_names if nm not in unknown]
        # #386 follow-up: an opt-in escape hatch back to the normal popup,
        # for anyone who wants the interruption on a launch that finds
        # something new. A quiet run (the not-new_names branch of
        # _finish_blueprint_scan_queue) never gets here, so it ignores this
        # setting entirely.
        if silent and not AppSettings.get_auto_scan_show_popup_enabled():
            self.statusBar().showMessage("  ".join(
                tr(key, count=len(names)) for key, names in (
                    ("blueprint_tracker.auto_scan_status_added", new_names),
                    ("blueprint_tracker.auto_scan_status_unknown", unknown)) if names))
            return

        parts, details = [], []
        if new_names:
            parts.append(tr("blueprint_tracker.owned_added_singular") if len(new_names) == 1
                         else tr("blueprint_tracker.owned_added_plural", count=len(new_names)))
            details.append("\n".join(new_names))
        if unknown:
            parts.append(tr("blueprint_tracker.scan_unknown", count=len(unknown)))
            details.append("\n".join([f"{tr('blueprint_tracker.unknown_heading')}:", *unknown]))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if unknown else QMessageBox.Icon.Information)
        box.setWindowTitle(tr("enhancements.bp_scan_title"))
        box.setText("\n\n".join(parts))
        box.setDetailedText("\n\n".join(details))
        # "Added Blueprints" is not what the names below are with some unknown.
        kind = "names" if unknown else "added"
        _relabel_details_button(
            box,
            tr(f"blueprint_tracker.show_{kind}_btn"),
            tr(f"blueprint_tracker.hide_{kind}_btn"),
        )
        box.exec()

    def toggle_favorite(self, entry_idx: int):
        """Add or remove the sort prefix from a ship's custom value.

        Adding is restricted to ship/vehicle NAME rows (#329): favoriting a
        description edits text nothing in-game reads sorted or starred.
        Removal is allowed on ANY row whose custom_value carries the prefix,
        because pre-#329 builds let any Ships row be favorited and those
        stranded prefixes still apply to the game text; without this they
        would have no removal affordance at all (#330 follow-up).
        """
        if entry_idx >= len(self.entries):
            return
        entry = self.entries[entry_idx]
        prefix = AppSettings.get_favorite_prefix()
        stranded = bool(prefix) and entry.custom_value.startswith(prefix)
        if not is_favoritable_ship(entry) and not stranded:
            return

        if entry.custom_value.startswith(prefix):
            value = entry.custom_value[len(prefix):]
            if value == entry.original_value:
                value = ""
        else:
            value = prefix + (entry.custom_value or entry.original_value)
        self._set_custom_value(entry_idx, value)

    def restore_window_state(self):
        """Restore the dock / toolbar layout and the saved window geometry.

        On a first run there is no saved geometry, so the window falls back to
        the mode-driven default (Simple opens compact, Advanced opens
        maximized — see _size_window_for_mode). That is what makes every fresh
        install open at the same size. Once the user has moved or resized the
        window, their geometry is restored instead and the mode-driven sizing
        is skipped for that launch (see showEvent), so it can't be overridden.

        Sets _geometry_restored, which showEvent reads.
        """
        # Snapshot the as-built dock/toolbar layout before anything is
        # restored over it. This is the only moment a pristine arrangement
        # exists, and it's what "Reset Window Proportions" restores -- there
        # is no Qt API to ask a QMainWindow for its default layout later.
        self._default_window_state = self.saveState()

        state = AppSettings.get_window_state()
        if state:
            self.restoreState(state)
            if self.tabs.isHidden():
                # Simple mode picked since that layout was saved (in Setup, or
                # by an imported setting): see _apply_ui_mode.
                self._hide_tab_docks()
            self._place_editor_panel()

        self._geometry_restored = False
        geometry = self._geometry_for_current_screens(AppSettings.get_window_geometry())
        if geometry:
            # restoreGeometry returns False for a malformed/stale blob (e.g.
            # saved on a monitor layout that no longer exists), in which case
            # we leave the mode-driven default to run as if on a first launch.
            self._geometry_restored = bool(self.restoreGeometry(geometry))

    @staticmethod
    def _geometry_for_current_screens(geometry: bytes) -> bytes:
        """The saved geometry, pointed at the monitor it was saved on.

        restoreGeometry() puts the window on the screen with the saved
        *index*, and Windows can number the monitors differently at the next
        start (one powered on later, one switched to another PC), so the
        window opened on a monitor the player could not see. The monitor
        saved beside the geometry is looked up by what it is, and the blob's
        index set to where it is now. A monitor that is gone gives b"", so
        the window opens as on a first run, on the primary screen. A blob
        saved before the monitor was recorded is used as it is.
        """
        saved = window_placement.decode_record(AppSettings.get_window_screen())
        if not geometry or saved is None:
            return geometry
        from PyQt6.QtGui import QGuiApplication
        index = window_placement.pick_screen(saved, QGuiApplication.screens())
        if index is None:
            logger.info("The monitor the window was closed on (%s) is not connected; "
                        "opening on the primary screen", saved.get("name") or "unnamed")
            return b""
        return window_placement.with_screen_number(geometry, index)

    def markdown_to_html(self, markdown_text: str) -> str:
        """Convert markdown to HTML with theme-aware styling.

        Pulls colors from the application palette (stable even when called
        synchronously right after QApplication.setPalette — widget-local
        palettes can lag one event-loop tick behind the app palette) and
        delegates the conversion to src.gui.markdown_renderer.
        """
        from PyQt6.QtWidgets import QApplication
        palette = QApplication.palette()
        return _md_to_html(
            markdown_text,
            text_color=palette.color(QPalette.ColorRole.Text).name(),
            base_color=palette.color(QPalette.ColorRole.Base).name(),
            link_color=palette.color(QPalette.ColorRole.Link).name(),
        )
