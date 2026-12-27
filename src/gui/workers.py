"""Background worker threads and shared GUI helpers for the main window.

Extracted from main_window.py so each worker can be reasoned about in
isolation, and so the file size of main_window.py stays manageable.

Contents:
- AnimatedProgressDialog — reusable indeterminate↔determinate progress dialog
- FileLoaderWorker        — loads sources, builds StringEntry list, sort keys
- AppliedStateWorker      — checks off the GUI thread whether the loaded state is already applied
- StartupSyncWorker       — refreshes URL-backed sources on startup
- EnhancementsGeneratorWorker — runs scripts/generate_enhancements_ini.py
- BlueprintLogScanWorker  — scans SC logs for received-blueprint events (#222)
- InstallScanWorker       — finds every Star Citizen install on the machine (2.4)
- P4kExtractWorker        — unp4k extraction of global.ini
- DataForgeExtractWorker  — unp4k + unforge + patch pipeline
- WorkingFolderDeleteWorker — deletes a finished extraction's working folder (#522)
- StaleWorkingFolderSweepWorker — sweeps working folders a crash or a kill left (#522)
- SelectAllDelegate       — Custom Value cell delegate (auto-select, EM3/EM4 wrap)
- OrderSpinBoxDelegate    — Sort Order cell delegate (0-99 spin box, #142)
- TestPlanSubmitWorker    — POSTs a tester's test-plan report to a Discord webhook
"""

import logging
import sys
import threading
import time
from pathlib import Path
from typing import Callable, NamedTuple

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import QProgressBar, QProgressDialog, QStyledItemDelegate

from src.parser.ini_parser import load_source_files, load_sources_from_settings
from src.utils.atomic_io import sweep_stale_temps
from src.utils.i18n import tr
from src.utils.resource_path import resolve_patches_dir
from src.utils.settings import AppSettings
from src.utils.tag_builder import tag_config_fingerprint
logger = logging.getLogger(__name__)


def elide_middle(text: str, limit: int = 56) -> str:
    r"""Shorten *text* to *limit* chars, dropping the middle.

    For paths fed to a progress label. ``QProgressDialog`` resizes itself to
    fit its label and never shrinks back, so a single long path permanently
    stretches the dialog -- a drive scan across a media drive blew it out to
    most of the screen width. Eliding the middle keeps both the drive letter
    and the current folder name, which is the part that reads as progress:
    ``E:\Anime\01. Love`` stays intact, while a deep path becomes
    ``E:\Games\Some...\deep\folder``.
    """
    if len(text) <= limit:
        return text
    keep = max(0, limit - 3)
    head = keep // 2
    tail = keep - head
    return f"{text[:head]}...{text[-tail:] if tail else ''}"


class AnimatedProgressDialog(QProgressDialog):
    """Reusable progress dialog that toggles between indeterminate and determinate.

    Starts indeterminate (range 0-0, auto-animating). Call `set_progress(completed,
    total, message)` to switch to determinate; pass total=0 to drop back to
    indeterminate for phases with an unknown extent. Nothing counted yet
    (completed=0) is indeterminate too, until the first count (#507). The
    phase message shows in the label above the bar. In determinate mode the
    bar displays the percent-complete (default Qt ``%p%`` format);
    indeterminate mode hides the bar text since there's no meaningful
    percentage to show.
    """

    def __init__(
        self, message: str, parent=None, title: str = "Processing",
        cancel_text: str | None = None,
    ):
        # cancel_text=None (every existing caller) makes QProgressDialog omit
        # the button entirely -- most of what this dialog drives (DataForge
        # extraction, generation) isn't safely interruptible mid-phase. Only
        # a caller that actually wires up .canceled and honours it should
        # pass real button text (#385 review: the deep install scan wired
        # the signal but never got a button to emit it from). Text is a
        # caller-supplied string, not a bool + an internal tr() lookup, so
        # this generic/reusable dialog carries no feature-specific string key.
        super().__init__(message, cancel_text, 0, 0, parent)
        self._close_guard = None
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(400)
        # QProgressDialog defaults to autoClose=True/autoReset=True, which
        # hides the dialog the instant setValue() hits maximum() — e.g. the
        # DataForge extraction's Done phase ends with completed == total (3
        # of 3), and the dialog used to vanish at such a point while later
        # phases (patching, enhancement generation) kept running and
        # updating the status bar.
        # Callers own the dialog lifecycle explicitly via .close(), so
        # reaching 100% on one phase must not close it out from under them.
        self.setAutoClose(False)
        self.setAutoReset(False)
        self._bar = self.findChild(QProgressBar)
        if self._bar is not None:
            # Start indeterminate — bar text hidden until set_progress flips
            # to determinate and a real percentage exists to display.
            self._bar.setTextVisible(False)
        self.show()

    def set_close_guard(self, guard) -> None:
        """Ask *guard* before Esc or the title-bar X dismisses the dialog (#471).

        ``guard()`` returns True to let the dialog go the way it always has,
        False to keep it open. None (the default) removes the guard. Only the
        user's own dismissal is asked about: a programmatic ``close()`` or
        ``hide()`` never is, so callers keep closing the dialog exactly as
        before. The DataForge extraction and enhancement generation use this
        to ask Stop, Run in Background or Cancel (#483), the global.ini
        extraction to stop without asking.

        Only for a dialog built without a cancel button (``cancel_text=None``,
        like those two). With a button, QProgressDialog adds its own Escape
        shortcut and the button, both of which cancel straight away without
        passing through ``reject()`` or a spontaneous close. Only the
        title-bar X would still ask, so the guard would cover one of the
        three ways to dismiss the dialog.
        """
        self._close_guard = guard

    def _user_may_dismiss(self) -> bool:
        guard = self._close_guard
        return guard is None or bool(guard())

    def closeEvent(self, event):
        # The title-bar X (and Alt+F4) arrive as a spontaneous close event; a
        # programmatic close() does not, and is never asked about.
        if event.spontaneous() and not self._user_may_dismiss():
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self):
        # Esc lands here (on a dialog without a cancel button, see
        # set_close_guard). A close (the X or a programmatic close()) never
        # does: QProgressDialog.closeEvent emits canceled, whose built-in
        # cancel() hides the dialog before QDialog.closeEvent would reach
        # reject(). tests/test_extraction_stop.py fails if that ever changes.
        if not self._user_may_dismiss():
            return
        super().reject()

    def set_progress(self, completed: int, total: int, message: str = "") -> None:
        """Drive the bar from a ProgressSink. total=0 ⇒ indeterminate.

        So is completed=0 (#507): a bar standing at 0% while the first step
        runs looked as if the app had hung, as the generator's first lookups
        did for seconds. The moving bar stays until something is counted.

        Determinate mode applies a two-tone gradient QSS and shows ``%p%``
        inside the bar. Indeterminate mode clears the QSS so Fusion's
        animated busy indicator still works, and hides the bar text.
        Phase messages go to the label above the bar in both modes.
        """
        if total <= 0 or completed <= 0:
            if self.maximum() != 0 or self.minimum() != 0:
                self.setRange(0, 0)
            if self._bar is not None:
                self._bar.setTextVisible(False)
                self._bar.setStyleSheet("")
        else:
            if self.maximum() != total:
                self.setRange(0, total)
            self.setValue(min(completed, total))
            if self._bar is not None:
                # Reset format to the Qt default so %p% resolves even if
                # something upstream had set a custom format string.
                self._bar.setFormat("%p%")
                self._bar.setTextVisible(True)
                from src.gui.theme import progress_bar_style
                self._bar.setStyleSheet(progress_bar_style())
        if message:
            self.setLabelText(message)


def read_language_name_tables(cached: dict) -> "dict | None":
    """The item name tables of one cached base.ini per language but the
    loaded one (#569: ``blueprint_meta.other_language_files`` over
    ``AppSettings.get_cached_base_ini_paths``, read by
    ``blueprint_meta.read_item_keys_by_name``), reusing the tables in
    *cached* for files that have not changed. What the Owned set's rename
    traces a name saved in another language through.

    Never runs on the GUI thread: ``FileLoaderWorker`` runs it on its own
    thread, and a synchronous reload through :class:`LanguageNameTablesRead`.
    A failure, which it logs at WARNING, never fails the load: the rename is
    an extra. It hands back the tables it had then, with one more entry,
    ``_NOT_LISTED``, that has no stamp, since which languages went unread is
    unknown: the rename still uses the tables, and the #570 label drop waits
    for a load that reads them all (``MainWindow._language_tables_complete``).
    """
    from src.utils.blueprint_meta import other_language_files, read_item_keys_by_name

    try:
        paths = other_language_files(
            AppSettings.get_cached_base_ini_paths(),
            AppSettings.get_source_path(AppSettings.SOURCE_GLOBAL),
            AppSettings.get_active_channel(),
        )
        return read_item_keys_by_name(paths, cached=cached)
    except Exception as e:
        logger.warning(f"Owned names: could not read the other languages' names: {e} (#569)")
        return {**cached, _NOT_LISTED: (None, {})}


# read_language_name_tables' entry for a failure that left unknown which
# languages' files it should have read: no path is "", and its stamp is None.
_NOT_LISTED = ""


class LanguageNameTablesRead:
    """:func:`read_language_name_tables` on a thread of its own, for a
    reload that merges on the GUI thread (#569).

    ``MainWindow.perform_merge_and_reload`` (a channel switch, a data folder
    change, a backup restore, a favourite prefix change) starts one before
    it reads and merges the sources and takes :meth:`result` just before its
    rebuild renames the Owned set, so the GUI thread reads none of these
    files. It waits only if they take longer than the merge, which reads a
    larger file. A daemon thread, so it never holds up the app's exit.
    """

    def __init__(self, cached: dict):
        self._tables = None
        self._thread = threading.Thread(
            target=self._read, args=(dict(cached),),
            name="language-name-tables", daemon=True,
        )
        self._thread.start()

    def _read(self, cached: dict) -> None:
        self._tables = read_language_name_tables(cached)

    def result(self) -> dict:
        """The tables (see :func:`read_language_name_tables`), once the read
        is over."""
        self._thread.join()
        return self._tables


class FileLoaderWorker(QThread):
    """Worker thread for loading INI files without blocking UI.

    Loads configured sources from settings and emits the merged entries plus
    pre-computed sort keys so the main thread doesn't need to re-parse base.ini.
    It also reads the other languages' item name tables (#569,
    :func:`read_language_name_tables`), reusing *language_tables*, the
    window's tables when the load started, for files that have not changed.
    """

    # (entries, default_values dict, pre-computed group sort keys,
    #  the other languages' name tables, or None to keep the window's,
    #  and the user.ini it could not read with Windows' reason, or None, #700)
    finished = pyqtSignal(list, dict, list, object, object)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)
    progress_pct = pyqtSignal(int, int, str)  # (completed, total, message)

    # 3 phase boundaries: sources read → entries built → sort keys computed.
    _PHASE_TOTAL = 3

    def __init__(self, language_tables: "dict | None" = None):
        super().__init__()
        # A copy: the window may replace its own while this runs. The
        # tables in it are never changed, only replaced, so sharing them
        # across threads is safe.
        self._language_tables = dict(language_tables or {})

    def run(self):
        from src.gui.string_table_model import _group_sort_key
        try:
            logger.info("FileLoaderWorker starting...")
            self.progress_pct.emit(0, self._PHASE_TOTAL, tr("progress.reading_sources"))
            self.progress.emit(tr("progress.reading_sources"))

            unread = []
            sources_dict, hierarchy, enhancements_key_categories = load_sources_from_settings(
                unread=unread)
            logger.info(f"Loaded from settings: sources={list(sources_dict.keys())}, hierarchy={hierarchy}")

            if not (sources_dict and hierarchy):
                raise ValueError("No sources configured")

            self.progress_pct.emit(1, self._PHASE_TOTAL, tr("progress.creating_entries"))
            self.progress.emit(tr("progress.creating_entries"))
            entries = load_source_files(sources_dict, hierarchy, enhancements_key_categories=enhancements_key_categories)
            logger.info(f"load_source_files returned {len(entries)} entries")

            default_values = dict(sources_dict.get("global", {}))

            self.progress_pct.emit(2, self._PHASE_TOTAL, tr("progress.computing_sort_keys"))
            self.progress.emit(tr("progress.computing_sort_keys"))
            sort_keys = [_group_sort_key(e.key) for e in entries]
            language_tables = read_language_name_tables(self._language_tables)

            self.progress_pct.emit(3, self._PHASE_TOTAL, tr("progress.ready"))
            logger.info("FileLoaderWorker finished successfully")
            self.finished.emit(entries, default_values, sort_keys, language_tables,
                               unread[0] if unread else None)
        except Exception as e:
            logger.exception(f"Error loading files: {e}")
            self.error.emit(str(e))


class AppliedStateWorker(QThread):
    """Work out off the GUI thread whether the loaded state already matches
    the game's global.ini (#398 review).

    The check re-reads every source, re-merges, and parses the applied file,
    which is seconds of work on a real profile, so it can't run in the slot
    that follows a reload.

    ``compute(snapshot, should_stop)`` does the work and is injected by
    MainWindow rather than imported: it shares its merge with Apply to Game,
    which lives in main_window.py, and importing that here would be a
    gui <-> gui cycle. *snapshot* is plain data captured on the main thread so
    nothing in here reads widget or entry state the user may be editing
    mid-run. *token* is echoed back untouched so MainWindow can tell a stale
    result from a current one.

    Emits ``finished`` exactly once and stores the same value in ``result``.
    False means "not verified as applied": a mismatch, an error, or an
    interruption. It is always the safe (red) direction.
    """

    finished = pyqtSignal(bool)

    def __init__(self, compute, snapshot, token: int):
        super().__init__()
        self._compute = compute
        self._snapshot = snapshot
        self.token = token
        self.result = False

    def run(self):
        try:
            self.result = bool(self._compute(self._snapshot, self.isInterruptionRequested))
        except Exception as e:
            logger.debug(f"Could not verify already-applied state: {e}")
            self.result = False
        self.finished.emit(self.result)


class StartupSyncWorker(QThread):
    """Worker thread that syncs all enabled remote sources on startup.

    Uses conditional GET (If-Modified-Since) so only changed files are downloaded.
    Emits source_starting before each download, source_synced after, source_error on
    failure. Always emits finished so loading proceeds even when sources fail.
    """

    source_starting = pyqtSignal(str)        # source_name (about to sync)
    source_synced = pyqtSignal(str, bool)    # (source_name, was_updated)
    source_error = pyqtSignal(str, str)      # (source_name, error_message)
    finished = pyqtSignal()

    def run(self):
        from src.utils.updater import download_file_if_changed

        cache_dir = AppSettings.get_cache_dir()
        cache_mapping = {
            AppSettings.SOURCE_GLOBAL:      "base.ini",
        }

        for source_name in [
            AppSettings.SOURCE_GLOBAL,
        ]:
            if not AppSettings.is_source_enabled(source_name):
                continue
            if not AppSettings.get_source_auto_update(source_name):
                continue

            source_url = AppSettings.get_source_path(source_name)
            if not source_url or not source_url.startswith("http"):
                continue

            self.source_starting.emit(source_name)
            cache_file = cache_dir / cache_mapping.get(source_name, f"{source_name}.ini")
            try:
                updated = download_file_if_changed(source_url, cache_file)
                self.source_synced.emit(source_name, updated)
            except Exception as e:
                logger.warning(f"Startup sync failed for {source_name}: {e}")
                self.source_error.emit(source_name, str(e))

        self.finished.emit()


class LanguageBaseDownloadWorker(QThread):
    """Fetch a language's global.ini to its per-language base.ini path.

    ``source`` is either an ``http(s)://`` URL (the normal case) or a local
    file path (#367: a language whose community source can't be redistributed,
    e.g. Korean, is mapped via *Map Language File* to a file the user already
    has on disk). URLs use ``download_file_if_changed`` so an unchanged remote
    (matched via ETag / Last-Modified) is a fast no-op: switching back to a
    language whose base.ini we already cached doesn't re-download the ~10 MB
    file. A local path is just copied — there's no network round trip to
    save a conditional request on.
    """

    finished = pyqtSignal(bool)  # True = a base.ini is present and usable
    error = pyqtSignal(str)

    def __init__(self, source: str, dest_path):
        super().__init__()
        self._source = source
        self._dest = dest_path
        # True once a fetch wrote a new base.ini (a URL that changed, or a
        # local copy), False for an unchanged URL or a failure (#579: the
        # startup check reloads only after a change).
        self.changed = False

    def run(self):
        from src.utils.updater import fetch_language_base
        is_url = self._source.startswith(("http://", "https://"))
        try:
            changed = fetch_language_base(self._source, self._dest)
            self.changed = bool(changed)
            if is_url:
                logger.info(
                    f"Language base.ini ready: {self._dest} "
                    f"({'downloaded' if changed else 'unchanged, used cache'})"
                )
            else:
                logger.info(f"Language base.ini ready: {self._dest} (copied from local file)")
            self.finished.emit(True)
        except Exception as e:
            logger.exception(f"Language base.ini fetch failed: {e}")
            self.error.emit(str(e))
            # finished(False): a fetch failure isn't fatal — the caller
            # falls back to any cached copy, or to English.
            self.finished.emit(False)


class UexShopDataWorker(QThread):
    """Load the SCO Item Finder's shop data (``src/utils/uex_shops.py``):
    the cached copy when it is under 12 hours old, otherwise a fresh one
    from UEX, falling back to the cached copy when UEX can't be reached.
    The cache read and the download both stay off the GUI thread."""

    # (ShopData or None, error text: "" when nothing went wrong)
    finished = pyqtSignal(object, str)

    def __init__(self, cache_path, *, force: bool = False):
        super().__init__()
        self._cache_path = cache_path
        self._force = force

    def run(self):
        from src.utils.uex_shops import default_opener, load_shop_data
        from src.utils.version import get_version
        try:
            data, error = load_shop_data(
                self._cache_path, default_opener(f"SmartCitizen/{get_version()}"),
                force=self._force)
        except Exception as e:  # never let the finder take the app down
            logger.exception(f"UEX shop data load failed: {e}")
            data, error = None, str(e)
        self.finished.emit(data, error)


class ExecHangarTimingWorker(QThread):
    """Read the Executive Hangar timer's values (``src/utils/exec_hangar.py``)
    for the SCO Info tab: the cached copy when it is under six hours old,
    otherwise exec.xyxyll.com, falling back to the cache and then the
    built-in values. Always emits ``finished`` once."""

    # (HangarTiming, error text: "" when nothing went wrong)
    finished = pyqtSignal(object, str)

    def __init__(self, cache_path):
        super().__init__()
        self._cache_path = cache_path

    def run(self):
        from src.utils.exec_hangar import BUILTIN, default_opener, load_timing
        from src.utils.version import get_version
        try:
            timing, error = load_timing(
                self._cache_path, default_opener(f"SmartCitizen/{get_version()}"))
        except Exception as e:  # never let the timer take the app down
            logger.exception(f"Executive Hangar timer load failed: {e}")
            timing, error = BUILTIN, str(e)
        self.finished.emit(timing, error)


class CitizensWatchWorker(QThread):
    """Citizen's Watch (own branch), off the GUI thread: reads Game.log's new
    lines, turns them and the telemetry handed in (``take``) into reports
    (``citizens_watch.ReportWatch``), sends them while sharing is on, and
    fetches the shard's map every ``POLL_S`` while the tab wants it. Its
    signals: ``map_loaded(DangerMap or None, error)``, ``sent(count)`` and
    ``shard(text)``. ``stop()`` ends it within a second."""

    map_loaded = pyqtSignal(object, str)
    sent = pyqtSignal(int)
    shard = pyqtSignal(str)

    def __init__(self, log_path, server: str):
        super().__init__()
        import queue
        self._log_path = log_path
        self._server = server
        self._snapshots: "queue.Queue" = queue.Queue(maxsize=50)
        self._stop = threading.Event()
        self._share = False
        self._want_map = False
        self._map_now = threading.Event()

    def take(self, snapshot) -> None:
        """A telemetry snapshot (GUI thread); the oldest go when it falls behind."""
        import queue
        try:
            self._snapshots.put_nowait(snapshot)
        except queue.Full:
            try:
                self._snapshots.get_nowait()
                self._snapshots.put_nowait(snapshot)
            except (queue.Empty, queue.Full):
                pass

    def set_wanted(self, share: bool, want_map: bool) -> None:
        self._share, self._want_map = bool(share), bool(want_map)

    def map_now(self) -> None:
        self._map_now.set()

    def stop(self) -> None:
        self._stop.set()

    def run(self):
        import queue

        from src.utils import citizens_watch as cw
        from src.utils import game_log_events as gl
        from src.utils.version import get_version
        client = cw.Client(self._server, cw.default_opener(f"SmartCitizen/{get_version()}"))
        watch = cw.ReportWatch()
        lines = gl.LogLines(self._log_path) if self._log_path else None
        shard, last_map = "", 0.0
        snapshot, me = None, ""
        while not self._stop.is_set():
            try:
                new = lines.poll() if lines is not None else []
                if lines is not None and lines.shard and not watch.shard:
                    watch.shard = lines.shard
                taken = []
                try:
                    while True:
                        taken.append(self._snapshots.get_nowait())
                except queue.Empty:
                    pass
                for item in taken:
                    if item is not None and item.player is not None and item.player.name:
                        me = item.player.name
                events = gl.parse_lines(new, me)
                reports = []
                if taken:
                    # The log's lines with the newest snapshot, the place it says.
                    for index, item in enumerate(taken):
                        last = index == len(taken) - 1
                        reports += watch.take(item, events if last else ())
                    snapshot = taken[-1]
                elif events:
                    reports += watch.take(snapshot, events)
                for report in reports if self._share else []:
                    try:
                        client.send(report, self._stop.is_set)
                        self.sent.emit(client.sent)
                    except cw.ServerError as error:
                        logger.info("Citizen's Watch: a report was not sent (%s)", error)
                if watch.shard != shard:
                    shard = watch.shard
                    self.shard.emit(shard)
                due = time.monotonic() - last_map >= cw.POLL_S or self._map_now.is_set()
                if self._want_map and shard and due:
                    self._map_now.clear()
                    last_map = time.monotonic()
                    try:
                        self.map_loaded.emit(client.map_for(shard), "")
                    except cw.ServerError as error:
                        logger.info("Citizen's Watch: no map (%s)", error)
                        self.map_loaded.emit(None, str(error))
            except Exception as e:  # never let it take the app down
                logger.exception(f"Citizen's Watch failed: {e}")
            self._stop.wait(1.0)


class BattlestationsLinkWorker(QThread):
    """Link this PC to the player's Battlestations account (5.0.0,
    ``src/utils/battlestations.py``): listen on 127.0.0.1, hand the page to
    open in the browser to the window (``url_ready``), wait for the browser
    to come back with the code, and trade it for the app token. ``cancel()``
    stops the wait. Always emits ``finished`` once: (token, name, "") or
    ("", "", the reason, one of ``battlestations.LinkError``'s)."""

    url_ready = pyqtSignal(str)
    finished = pyqtSignal(str, str, str)

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()

    def cancel(self) -> None:
        self._stop.set()

    def run(self):
        from src.utils import battlestations as bs
        try:
            link = bs.new_link()
            listener = bs.LinkListener(link)
            self.url_ready.emit(bs.link_url(listener.port, link))
            code = listener.wait(stop=self._stop)
            secret, name = bs.redeem_code(code, link.verifier)
        except bs.LinkError as e:
            logger.warning(f"Battlestations link not made: {e.reason}")
            self.finished.emit("", "", e.reason)
            return
        except Exception as e:  # never let linking take the app down
            logger.warning(f"Battlestations link failed: {type(e).__name__}")
            self.finished.emit("", "", "network")
            return
        logger.info("Battlestations account linked")
        self.finished.emit(secret, name, "")


class BattlestationsLoadoutWorker(QThread):
    """Read the mining loadout the player saved in Battlestations for one
    hull (5.0.0). Emits ``finished`` once: (vehicle id, the answer as a dict
    or None, state), the state "ok", "unlinked" (a 401: the link is dead) or
    "failed" (not reached)."""

    finished = pyqtSignal(str, object, str)

    def __init__(self, vehicle_id: str, secret: str):
        super().__init__()
        self._vehicle_id = vehicle_id
        self._secret = secret

    def run(self):
        from src.utils import battlestations as bs
        try:
            answer = bs.ship_readout(self._vehicle_id, self._secret)
        except bs.Unlinked:
            logger.info("Battlestations refused the link: it was unlinked")
            self.finished.emit(self._vehicle_id, None, "unlinked")
            return
        except Exception as e:  # OSError, HTTPError and anything else
            logger.warning(f"Battlestations loadout for {self._vehicle_id} not read: "
                           f"{type(e).__name__}")
            self.finished.emit(self._vehicle_id, None, "failed")
            return
        self.finished.emit(self._vehicle_id, answer, "ok")


class BattlestationsUnlinkWorker(QThread):
    """Ask Battlestations to forget this PC's token (Unlink, 5.0.0). The app
    forgets it first either way; this only tidies the account's Linked Apps."""

    def __init__(self, secret: str):
        super().__init__()
        self._secret = secret

    def run(self):
        from src.utils import battlestations as bs
        try:
            bs.unlink(self._secret)
        except Exception as e:
            logger.warning(f"Battlestations unlink not sent: {type(e).__name__}")


class UexCommodityDataWorker(QThread):
    """Load the SCO Commodity tab's prices (``src/utils/uex_commodities.py``,
    #630): the cached copy when it is under an hour old (unless *force*, the
    tab's Refresh), otherwise a fresh one from UEX, falling back to the cached
    copy when UEX can't be reached. Always emits ``finished`` once."""

    # (CommodityData or None, error text: "" when nothing went wrong)
    finished = pyqtSignal(object, str)

    def __init__(self, cache_path, *, force: bool = False):
        super().__init__()
        self._cache_path = cache_path
        self._force = force

    def run(self):
        from src.utils.uex_commodities import load_commodity_data
        from src.utils.uex_shops import default_opener
        from src.utils.version import get_version
        try:
            data, error = load_commodity_data(
                self._cache_path, default_opener(f"SmartCitizen/{get_version()}"),
                force=self._force)
        except Exception as e:  # never let the tab take the app down
            logger.exception(f"UEX commodity data load failed: {e}")
            data, error = None, str(e)
        self.finished.emit(data, error)


class UexDistanceWorker(QThread):
    """Ask UEX for the distances between terminal pairs the Commodity tab
    shows (``uex_commodities.update_distances``), one request a pair, saved
    in a 30-day cache. Stops between requests on ``requestInterruption``.
    Always emits ``finished`` once: every known distance, the pairs asked
    for, and the first error ("" when none)."""

    finished = pyqtSignal(object, object, str)

    def __init__(self, cache_path, pairs):
        super().__init__()
        self._cache_path = cache_path
        self._pairs = set(pairs)

    def run(self):
        from src.utils.uex_commodities import update_distances
        from src.utils.uex_shops import default_opener
        from src.utils.version import get_version
        try:
            known, error = update_distances(
                self._cache_path, default_opener(f"SmartCitizen/{get_version()}"),
                self._pairs, should_stop=self.isInterruptionRequested)
        except Exception as e:
            logger.exception(f"UEX distance load failed: {e}")
            known, error = {}, str(e)
        self.finished.emit(known, self._pairs, error)


class _Press(NamedTuple):
    """A press on a control, on its way to the game."""

    control: str
    choice: str
    thing: object       # what a newer press takes its place on: the control, or this choice
    number: int         # how many presses had changed that by then,
    own: int            # and how many of them were on it itself
    rest: tuple = ()    # what to ask for once the game took it (``_ask_for_the_rest``)
    due: tuple = ()     # or that itself, which is over once the ship has followed


class GameTelemetryWorker(QThread):
    """Read Star Citizen's telemetry feed for the SCO drawer's Ship, Player
    and Info tabs (#636), while the overlay runs with the Overlay tab's Enable
    game telemetry switch on.

    It opens the one read-only stream (``sc_telemetry.open_grpc_stream``),
    decodes each frame and keeps ``sc_telemetry.TelemetryState``, handing a
    snapshot to ``state_changed`` every ``EMIT_INTERVAL_S``, and at once when a
    frame changes what the Controls tab shows. While
    the game is not serving the feed it tries again after
    ``RECONNECT_DELAYS_S`` (the last one repeating), and a feed that stops
    sends a None snapshot. ``status_changed`` gives one of the
    ``sco_telemetry`` statuses, each once until it changes:

    * ``STATUS_WAITING``: no feed, and the game is not running, or has run
      for less than ``GAME_RUNNING_GRACE_S``.
    * ``STATUS_NO_FEED``: Star Citizen has run that long and still serves no
      feed (this game version has none, or it was started before the switch).
      Whether it runs is asked of Windows (``game_running``) at most every
      ``GAME_CHECK_EVERY_S``.
    * ``STATUS_LIVE``: frames this version can read.
    * ``STATUS_UNREADABLE``: the game answers, but with frames none of which
      this version can read for ``UNREADABLE_AFTER_S``, or without the one
      call it reads (gRPC's UNIMPLEMENTED): the game's telemetry changed.
    * ``STATUS_REFUSED``: the game refused every passphrase there was
      (gRPC's UNAUTHENTICATED or PERMISSION_DENIED; none at all counts too).
    * ``STATUS_NO_READER``: grpcio could not be loaded; the worker then ends.

    The passphrase (Star Citizen 5.0 asks for one) is asked of
    ``passphrases`` before each connection: ``(source, passphrase)`` pairs,
    the game profile's of each channel and the one pasted on the Overlay tab,
    read afresh each time because the game's Regenerate makes a new one and
    drops the apps connected. The one the game last took goes first; a
    refused one moves on to the next at once. ``passphrase_source`` gives the
    source of the one the game took (a channel's name, ``PASTED_SOURCE``, or
    "" for none sent), each time the feed starts. A passphrase is never
    logged.

    A failed connection is logged once a streak with its gRPC status code
    (UNAVAILABLE: nothing serves the port), again when the code changes.
    ``stop()`` asks it to end and cancels the call, so it ends within a
    moment. Nothing it meets is logged above WARNING: the error box must
    never open over the game.

    It holds the one connection to the game, so a press of a control on the
    drawer's Controls tab goes through it too (``press_control``, 4.1.0),
    and ``control_answered`` says how the game answered."""

    state_changed = pyqtSignal(object)
    status_changed = pyqtSignal(str)
    passphrase_source = pyqtSignal(str)
    # A press of a control: which one, the choice, whether the game did it,
    # and whether its Game Telemetry Actions option is off.
    control_answered = pyqtSignal(str, str, bool, bool)

    REFUSED_CODES = ("UNAUTHENTICATED", "PERMISSION_DENIED")

    EMIT_INTERVAL_S = 0.2
    # How long after the game says "not now" a press is asked for again, each
    # time. Never within 200 ms: the game refuses the same action that soon.
    ASK_AGAIN_S = (0.3, 0.5)
    # And the rest of a press (``game_controls.AND_THEN``), until the ship has followed once:
    # one that is only just starting may say OK to it and stay as it is.
    REST_AGAIN_S = (1.5, 2.5)
    RECONNECT_DELAYS_S = (1.0, 2.0, 5.0, 10.0)
    GAME_RUNNING_GRACE_S = 90.0
    GAME_CHECK_EVERY_S = 10.0
    UNREADABLE_AFTER_S = 10.0
    _WAIT_SLICE_S = 0.1

    def __init__(self, address=None, open_stream=None, clock=None, game_running=None,
                 passphrases=None, actions_off=None, allowed=None):
        super().__init__()
        self._passphrases = passphrases
        self._accepted = None           # the passphrase the game last took
        self._source = ""               # and where that one came from
        self._actions_off = actions_off
        self._own: dict = {}            # how often each thing was pressed
        self._newest: dict = {}         # and with All power and its parts counted for each other
        self._asked_at: dict = {}       # when the game was last asked for each choice, or took it
        self._due: tuple = ()           # the rest of a press, until the ship has done it
        self._ran = False               # and whether the ship was seen on since
        self._ship = None               # as the last frame had it
        # Held from a look at whether something is still to be asked for until it was: the
        # player presses in the window's thread, and what is asked for later comes from others.
        self._asking = threading.RLock()
        # Whether the player has the game's controls on (AppSettings.get_sco_game_controls).
        self._allowed = allowed or (lambda: True)
        from src.utils.sc_telemetry import TELEMETRY_ADDRESS
        self._address = address or TELEMETRY_ADDRESS
        self._open_stream = open_stream
        self._clock = clock or time.monotonic
        self._game_running = game_running
        self._lock = threading.Lock()
        self._stream = None
        self._stop = threading.Event()
        self._status = None
        self._game_seen_at = None       # when the game was first seen running
        self._game_checked_at = None

    def stop(self):
        """Ask the reader to end, and cancel the call it is blocked in."""
        self.requestInterruption()
        self._stop.set()
        with self._lock:
            stream = self._stream
        if stream is not None:
            try:
                stream.cancel()
            except Exception as e:
                logger.debug(f"Telemetry stream cancel: {e}")

    def _stopping(self) -> bool:
        return self._stop.is_set() or self.isInterruptionRequested()

    def _say(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.status_changed.emit(status)

    def press_control(self, control: str, choice: str) -> None:
        """Ask the game for *choice* on *control* (``game_controls``), for a
        press on the Controls tab and nothing else. Returns at once;
        ``control_answered`` follows, from one of gRPC's threads."""
        from src.utils.game_controls import AND_THEN, POWER_READINGS, STATED
        # A control with a reading is on one of its choices, so the next press on
        # it is the newer one whatever it asks for. Any other choice is a thing by
        # itself, and many of those are toggles.
        thing = control if control in STATED else (control, choice)
        self._own[thing] = self._own.get(thing, 0) + 1
        # All power has the weapons', the engines' and the shields' in it: a press on
        # either is the newer one on the other too.
        parts = POWER_READINGS if control == "power" else ()
        for each in (thing, *(("power",) if control in POWER_READINGS else parts)):
            self._newest[each] = self._newest.get(each, 0) + 1
        rest = AND_THEN.get((control, choice), ())
        if rest:
            rest = (*rest, self._newest[rest[0]])
        self._ask_the_game(_Press(
            control, choice, thing, self._newest[thing], self._own[thing], rest))

    def _ask_the_game(self, press: _Press, asked: int = 0) -> None:
        from src.utils.game_controls import TOGGLED, Answer, control_state, press_control

        def answered(answer) -> None:
            self._on_control_answer(press, answer, asked)

        with self._asking:
            if asked and (self._newest[press.thing] != press.number or not self._allowed()
                          or press.due and press.due != self._due
                          or press.control in TOGGLED and self._ship is not None
                          and press.choice == control_state(
                              press.control, self._ship, None).choice):
                return                          # the player or the ship was quicker
            self._asked_at[press.control, press.choice] = self._clock()
            with self._lock:
                stream = self._stream
            try:
                if stream is None:
                    raise ConnectionError("no feed")
                press_control(stream, press.control, press.choice, answered)
            except Exception as e:
                answered(Answer(False, True, type(e).__name__))

    def _on_control_answer(self, press: _Press, answer, asked: int) -> None:
        """Log how the game answered and pass it on. Where the answer leaves
        open whether the game takes controls at all, its own option says
        (``actions_off``, asked with where the passphrase came from): even
        for one it took, in case nothing comes of it.

        A press on the drawer comes just as the game gets its focus back, so
        one it says "not now" to is asked for again, a moment later."""
        from src.utils.game_controls import FRAME_LATE_S
        what = f"Game controls: {press.control} {press.choice}"
        if answer.not_now and asked < len(self.ASK_AGAIN_S) and not self._stopping():
            logger.info(f"{what}: {answer.detail}, asking again")
            self._later(self.ASK_AGAIN_S[asked], self._ask_the_game, press, asked + 1)
            return
        off = answer.taking is False
        if answer.taking is None and self._actions_off is not None:
            try:
                off = bool(self._actions_off(self._source))
            except Exception as e:
                logger.debug(f"Game controls: could not read the game's option ({e})")
        logger.info(f"{what}: {answer.detail}"
                    + (" (the game has Game Telemetry Actions off)" if off else ""))
        try:
            # Not once it was told to stop: nobody is left to hear it, and one
            # still queued when the reader is let go would call what is gone. Nor for
            # one that the player has pressed again since: that waits for its own.
            if not self._stopping() and self._own.get(press.thing, 0) == press.own:
                self.control_answered.emit(press.control, press.choice, answer.took, off)
        except RuntimeError:            # the reader went while the game answered
            return
        if answer.took:
            self._asked_at[press.control, press.choice] = self._clock()
            if press.rest:              # until then a frame can be from before the last Off
                last = max(self._asked_at.get((each, "off"), float("-inf"))
                           for each in (press.control, press.rest[0]))
                self._ask_for_the_rest((*press.rest, last + FRAME_LATE_S))

    def _ask_for_the_rest(self, due: tuple, asked: int = 0) -> None:
        """What a press asks for as well (``game_controls.AND_THEN``), now that the game took
        the first: *due* is that control, its choice, how many presses had changed it by then,
        and from when on a frame counts. The first time whatever the feed says, and again after
        each of ``REST_AGAIN_S`` until the ship has followed, the player has pressed something
        newer on it or got out, or has the controls off."""
        control, choice, number, _late = due
        with self._asking:
            if not asked:
                self._due, self._ran = due, False
            if (self._stopping() or self._due != due or self._newest[control] != number
                    or not self._allowed()):
                return
            if asked:
                logger.info(f"Game controls: {control} {choice}: the ship did not follow, "
                            "asking again")
            self._ask_the_game(_Press(
                control, choice, control, number, self._own.get(control, 0), due=due))
        if asked < len(self.REST_AGAIN_S):
            self._later(self.REST_AGAIN_S[asked], self._ask_for_the_rest, due, asked + 1)

    def _see(self, ship, player) -> None:
        """A new frame. Once the ship is as the rest of a press asked, that is done: what
        changes from then on is the player's own doing, by a key of the game's. Nor is it
        asked for once they are out of the ship, or have switched it off by such a key."""
        from src.utils.game_controls import control_state, on_foot
        with self._asking:
            self._ship, due = ship, self._due
            if due and on_foot(ship, player):
                self._due = ()
            elif due and ship is not None and self._clock() >= due[3]:
                runs = control_state("power", ship, None).choice == "on"
                if self._ran and not runs or control_state(due[0], ship, None).choice == due[1]:
                    self._due = ()
                self._ran = runs

    @staticmethod
    def _later(seconds: float, what: Callable, *args) -> None:
        timer = threading.Timer(seconds, what, args)
        timer.daemon = True
        timer.start()

    def _passphrase_order(self) -> list:
        """The ``(source, passphrase)`` pairs to try, the one the game last
        took first; one ``("", None)`` when there is none."""
        found = []
        if self._passphrases is not None:
            try:
                found = [(str(source), phrase) for source, phrase in self._passphrases() if phrase]
            except Exception:
                # Nothing about the passphrase is logged, not even a failure
                # to read it: the status line says what the player needs.
                pass
        found.sort(key=lambda pair: pair[1] != self._accepted)
        return found or [("", None)]

    def _game_has_run_a_while(self, now: float) -> bool:
        """Star Citizen has run for ``GAME_RUNNING_GRACE_S``, by a check of
        Windows' process list made at most every ``GAME_CHECK_EVERY_S``."""
        if self._game_checked_at is None or now - self._game_checked_at >= self.GAME_CHECK_EVERY_S:
            self._game_checked_at = now
            game_running = self._game_running
            if game_running is None:
                from src.utils.shader_cache import is_star_citizen_running as game_running
            try:
                running = bool(game_running())
            except Exception as e:
                logger.debug(f"Game telemetry: could not check for the game ({e})")
                running = False
            if not running:
                self._game_seen_at = None
            elif self._game_seen_at is None:
                self._game_seen_at = now
        return (self._game_seen_at is not None
                and now - self._game_seen_at >= self.GAME_RUNNING_GRACE_S)

    def run(self):
        from src.gui.sco_telemetry import (
            STATUS_LIVE, STATUS_NO_FEED, STATUS_NO_READER, STATUS_REFUSED, STATUS_UNREADABLE,
            STATUS_WAITING,
        )
        from src.utils.game_controls import shown_readings
        from src.utils.sc_telemetry import (
            TelemetryDecodeError, TelemetryState, decode_frame, grpc_code, open_grpc_stream,
        )
        open_stream = self._open_stream
        if open_stream is None:
            try:
                import grpc  # noqa: F401  (only to know it loads)
            except Exception as e:
                logger.warning(f"Game telemetry: grpcio could not be loaded ({e})")
                self._say(STATUS_NO_READER)
                return
            open_stream = open_grpc_stream
        self._say(STATUS_WAITING)
        failures = 0
        logged_failure = None           # the code last logged this streak, None for none
        to_try: list = []               # passphrases still to try this round
        while not self._stopping():
            if not to_try:
                to_try = self._passphrase_order()
            source, passphrase = to_try.pop(0)
            refused = False
            state = TelemetryState()
            live = False
            unreadable = False
            first_data_at = None
            last_emit = 0.0
            last_shown = None
            bad_frames = 0
            try:
                stream = open_stream(self._address, passphrase)
                with self._lock:
                    self._stream = stream
                if self._stopping():
                    break
                for data in stream:
                    if self._stopping():
                        break
                    now = self._clock()
                    if first_data_at is None:
                        first_data_at = now
                    try:
                        frame = decode_frame(data)
                    except TelemetryDecodeError as e:
                        frame = None
                        bad_frames += 1
                        if bad_frames == 1:
                            logger.warning(f"Game telemetry: a frame could not be read ({e})")
                    if frame is None or not frame.recognised:
                        if (not live and not unreadable
                                and now - first_data_at >= self.UNREADABLE_AFTER_S):
                            unreadable = True
                            logger.warning("Game telemetry: the game sends frames this version "
                                           "cannot read; its telemetry may have changed")
                            self._say(STATUS_UNREADABLE)
                        continue
                    state.take(frame, now)
                    self._see(state.ship, state.player)
                    if not live:
                        live = True
                        failures = 0
                        logged_failure = None
                        to_try = []
                        self._accepted = passphrase
                        self._source = source
                        logger.info(f"Game telemetry: reading the feed at {self._address}")
                        self.passphrase_source.emit(source)
                        self._say(STATUS_LIVE)
                    # What the Controls tab shows goes out with its frame, so
                    # that a gear lever pulled in the cockpit moves there too.
                    shown = shown_readings(state.ship, state.player)
                    if shown != last_shown or now - last_emit >= self.EMIT_INTERVAL_S:
                        last_emit, last_shown = now, shown
                        self.state_changed.emit(state.snapshot())
            except Exception as e:
                if not self._stopping():
                    code = grpc_code(e)
                    if code != logged_failure:
                        # The usual case is the game not running or not serving
                        # the feed: said once per streak, then quietly retried.
                        logged_failure = code
                        reason = f"{type(e).__name__}, {code}" if code else type(e).__name__
                        logger.info(f"Game telemetry: no feed at {self._address} ({reason})")
                    if code in self.REFUSED_CODES:
                        refused = True
                        if passphrase == self._accepted:
                            self._accepted = None
                        if not to_try:
                            # Every passphrase there was is refused. The
                            # status says so; the log says nothing of it.
                            self._say(STATUS_REFUSED)
                    elif code == "UNIMPLEMENTED":
                        # Something answers, but without the call read here.
                        if self._status != STATUS_UNREADABLE:
                            logger.warning("Game telemetry: the game does not offer the "
                                           "telemetry call this version reads")
                        self._say(STATUS_UNREADABLE)
                    elif not live:
                        self._say(STATUS_NO_FEED if self._game_has_run_a_while(self._clock())
                                  else STATUS_WAITING)
            finally:
                with self._lock:
                    stream, self._stream = self._stream, None
                self._due = ()
                if stream is not None:
                    try:
                        stream.cancel()
                    except Exception as e:
                        logger.debug(f"Telemetry stream cancel: {e}")
            if live:
                self.state_changed.emit(None)
                if not self._stopping():
                    logger.info("Game telemetry: the feed stopped")
            if (live or unreadable) and not self._stopping():
                self._say(STATUS_WAITING)
            if self._stopping():
                break
            if refused and to_try:
                continue                # the next passphrase, at once
            to_try = []
            delay = self.RECONNECT_DELAYS_S[min(failures, len(self.RECONNECT_DELAYS_S) - 1)]
            failures += 1
            self._stop.wait(delay)


class ShaderCacheWorker(QThread):
    """Clean or remove one Star Citizen shader cache folder.

    A cache folder holds several GB in many small files, so deleting it on
    the main thread would freeze the window.
    """

    STATUS_DONE = "done"
    STATUS_FAILED = "failed"
    STATUS_GAME_RUNNING = "game_running"  # nothing was touched

    finished = pyqtSignal(str)  # one of the STATUS_* values, always emitted once

    def __init__(self, path, remove: bool, root):
        super().__init__()
        self._path = path
        self._remove = remove
        self._root = root

    def run(self):
        from src.utils.shader_cache import (
            clean_shader_cache, is_star_citizen_running, remove_build_folder,
        )
        try:
            # Checked here, not on the GUI thread: tasklist takes a moment.
            if is_star_citizen_running():
                self.finished.emit(self.STATUS_GAME_RUNNING)
                return
            action = remove_build_folder if self._remove else clean_shader_cache
            ok = action(self._path, self._root)
        except Exception:
            # WARNING, not ERROR: the dialog shows its own failure box, and
            # ERROR would raise a second one via ErrorDialogHandler.
            logger.warning(
                f"Shader cache {'remove' if self._remove else 'clean'} failed",
                exc_info=True,
            )
            ok = False
        self.finished.emit(self.STATUS_DONE if ok else self.STATUS_FAILED)


class BlueprintLogScanWorker(QThread):
    """Scan a channel's SC logs for received-blueprint events (#222).

    Thin wrapper over ``blueprint_log_scanner.scan_channel``: it does the I/O
    (reading up to hundreds of log files, some tens of MB) off the main thread
    and reports per-file progress. It intentionally does *not* touch the owned
    set or the watermark — the main-thread slot normalizes the returned raw
    names, unions them into the owned set, and advances the watermark, so all
    settings mutation stays on one thread.

    *loc_files* are the files MainWindow names for the notification's text in
    the language the game shows (#564). They are read here, not on the main
    thread, because each can be about 11 MB.
    """

    progress = pyqtSignal(str)
    progress_pct = pyqtSignal(int, int, str)  # (completed, total, message)
    finished = pyqtSignal(object)             # ScanResult, or None on error
    error = pyqtSignal(str)

    def __init__(self, channel_dir, since, loc_files=()):
        super().__init__()
        self._channel_dir = channel_dir
        self._since = since  # datetime watermark, or None to use the epoch floor
        self._loc_files = tuple(loc_files)

    def run(self):
        from src.utils.blueprint_log_scanner import notification_templates, scan_channel
        try:
            def _cb(done, total, name):
                msg = (tr("enhancements.bp_scan_progress", file=name)
                       if name else tr("enhancements.bp_scan_finishing"))
                self.progress.emit(msg)
                self.progress_pct.emit(done, total, msg)

            templates = notification_templates(self._loc_files)
            logger.info("BP Scan: looking for %s", ", ".join(repr(t) for t in templates))
            result = scan_channel(
                self._channel_dir, since=self._since, progress=_cb, templates=templates)
            logger.info(
                "BP Scan: %d new names across %d files (latest=%s)",
                len(result.names), result.files_scanned, result.latest_timestamp,
            )
            self.finished.emit(result)
        except Exception as e:
            logger.exception(f"Blueprint log scan failed: {e}")
            self.error.emit(str(e))
            self.finished.emit(None)


class SmartSyncWorker(QThread):
    """Run one Smart Sync (#567) off the GUI thread.

    The sync folder is usually a cloud client's folder, and one on a NAS or
    a OneDrive online-only folder can take a while to answer, so the read,
    merge and write happen here. Everything it needs is handed in as plain
    data captured on the main thread, and the merged result goes back in
    ``finished``; the main-thread slot writes the settings, so the owned set
    and the ledger are only ever changed on one thread.

    Always emits ``finished`` once: a ``SyncResult``, or None when the folder
    could not be used (the reason, logged at WARNING, goes in ``error``
    first, so the global error dialog opens no box for it).
    """

    finished = pyqtSignal(object)   # smart_sync.SyncResult, or None
    error = pyqtSignal(str)

    def __init__(self, folder, machine_id, ledger, seeded, last_written, **extra):
        super().__init__()
        self._folder = folder
        self._machine_id = machine_id
        self._ledger = ledger
        self._seeded = seeded
        self._last_written = last_written
        # Settings and user.ini ledgers and baselines (smart_sync.sync's
        # keyword arguments), captured on the main thread like the rest.
        self._extra = extra

    def run(self):
        from src.utils import smart_sync
        try:
            result = smart_sync.sync(
                self._folder, self._machine_id, self._ledger, self._seeded,
                last_written=self._last_written, **self._extra,
            )
        except OSError as e:
            logger.warning("Smart Sync: could not use %s: %s", self._folder, e)
            self.error.emit(str(e))
            self.finished.emit(None)
            return
        except Exception as e:
            logger.warning("Smart Sync failed: %s", e, exc_info=True)
            self.error.emit(str(e))
            self.finished.emit(None)
            return
        self.finished.emit(result)


class LiveBlueprintLogWorker(QThread):
    """Watch the active channel's live ``Game.log`` for new blueprints while
    the Smart Citizen Overlay runs.

    Polls ``blueprint_log_scanner.GameLogTail`` every few seconds. The first
    poll can read a whole (tens of MB) ``Game.log``, so this runs off the main
    thread. Like ``BlueprintLogScanWorker`` it stays read-only: it emits raw
    names plus the newest timestamp, and the main-thread slot normalizes them
    and updates the owned set (the persisted watermark stays the Scan's).
    Only started for LIVE or HOTFIX (#446). Stop with
    ``requestInterruption()`` + ``wait()``.

    *loc_files* are as for ``BlueprintLogScanWorker`` (#564), read once when
    the watch starts: the game keeps the language it was started in, whatever
    the Config tab is switched to while it runs.
    """

    POLL_MS = 3000

    blueprints_found = pyqtSignal(object, object)  # (list[str] raw names, datetime newest)

    def __init__(self, log_path, since, loc_files=()):
        super().__init__()
        self._log_path = log_path
        self._since = since
        self._loc_files = tuple(loc_files)

    def run(self):
        from src.utils.blueprint_log_scanner import (
            ENGLISH_NOTIFICATION, GameLogTail, notification_templates,
        )
        try:
            templates = notification_templates(self._loc_files)
        except Exception:
            # Guarded as a poll is, so a failure here never ends the watch:
            # it goes on with English alone. At WARNING, not ERROR, which
            # would open the error box over the game for a failure the watch
            # has already got past. Nothing is lost for good: the watermark
            # is the Scan's, and the Scan reads its own texts.
            logger.warning(
                "SCO: could not read the notification texts, watching for English alone",
                exc_info=True)
            templates = (ENGLISH_NOTIFICATION,)
        logger.info("SCO: watching Game.log for %s", ", ".join(repr(t) for t in templates))
        tail = GameLogTail(self._log_path, since=self._since, templates=templates)
        failing = False
        while not self.isInterruptionRequested():
            try:
                events = tail.poll()
                failing = False
            except Exception:
                # The first failure in a row with its traceback; repeats at
                # debug, so a lasting fault doesn't flood the Log tab every
                # poll.
                if failing:
                    logger.debug("Live blueprint log poll failed again", exc_info=True)
                else:
                    logger.exception("Live blueprint log poll failed")
                failing = True
                events = []
            if events:
                self.blueprints_found.emit(
                    [ev.name for ev in events], max(ev.timestamp for ev in events)
                )
            # Sleep in short steps so stop() doesn't wait a full poll interval.
            for _ in range(self.POLL_MS // 100):
                if self.isInterruptionRequested():
                    return
                self.msleep(100)


class InstallScanWorker(QThread):
    """Find every Star Citizen install on this machine (2.4).

    Thin wrapper over ``install_scanner.scan_installs``. Both scan modes run
    here, not just the deep one: even the quick scan reads each install's
    applied ``global.ini`` looking for the apply watermark, and on a cold file
    cache that measured 26 s against a real 11 MB file — long enough to freeze
    the window if it ran on the main thread.

    Unlike the tag-config hand-off ``src/utils/CLAUDE.md`` documents (settings
    read on the main thread, frozen before the worker starts, specifically so
    a mid-run edit elsewhere can't half-rewrite the input), the settings this
    worker needs have no such "must be frozen at launch" concern -- nothing
    else can change them mid-scan -- and root ``CLAUDE.md``'s own threading
    section states ``AppSettings`` is thread-safe from either thread. So they
    are read in :meth:`run`, on the worker thread, not ``__init__``: an
    unconfigured profile makes ``get_sc_install_root()`` fall through to
    ``_scan_common_sc_install_locations()``, whose own docstring warns a
    disconnected network drive can hang that call for seconds -- exactly the
    kind of I/O this class exists to keep off the main thread (#385 review).
    """

    progress_pct = pyqtSignal(int, int, str)
    finished = pyqtSignal(object)  # ScanReport, or None on error
    error = pyqtSignal(str)

    def __init__(self, deep: bool = False):
        super().__init__()
        self._deep = deep
        self._cancelled = False

    def cancel(self) -> None:
        """Ask a deep scan to stop at the next directory boundary."""
        self._cancelled = True

    def run(self):
        from src.utils.install_scanner import scan_installs
        from src.utils.settings import _path_ends_in_channel

        configured_root = AppSettings.get_sc_install_root()
        registry_root = AppSettings._read_legacy_installer_sc_directory()
        if registry_root and _path_ends_in_channel(registry_root):
            # Reuses settings.py's own stripping helper rather than a second
            # implementation (#385 review: an earlier version of this fix
            # introduced install_scanner.is_channel_name for the same check
            # AppSettings already had). The legacy installer can write a
            # channel-suffixed path (e.g. ...\StarCitizen\LIVE) into this
            # key. Passed through unstripped, read_install() would look for
            # a nested LIVE\LIVE and silently drop this registry evidence
            # for anyone on that older flow.
            registry_root = str(Path(registry_root).parent)

        try:
            def _progress(visited: int, current: str) -> None:
                # total=0: there is no knowable upper bound for either scan
                # mode (a directory walk doesn't know its own size in
                # advance), so this legitimately stays indeterminate rather
                # than faking a percentage. Routing through progress_pct (the
                # signal src/gui/CLAUDE.md documents every worker emitting)
                # rather than a bespoke str signal is still the point: it
                # keeps this worker on the one path AnimatedProgressDialog's
                # callers already use (#385 review).
                self.progress_pct.emit(0, 0, tr(
                    "config.dupe_scan_progress",
                    count=visited,
                    path=elide_middle(current),
                ))

            report = scan_installs(
                configured_root=configured_root or None,
                registry_root=registry_root,
                deep=self._deep,
                progress=_progress if self._deep else None,
                should_cancel=(lambda: self._cancelled) if self._deep else None,
            )
            logger.info(
                "Install scan: %d install(s), verdict=%s, launcher=%s, deep=%s",
                report.count, report.verdict, report.launcher_root, self._deep,
            )
            self.finished.emit(report)
        except Exception as e:
            logger.exception(f"Install scan failed: {e}")
            self.error.emit(str(e))
            self.finished.emit(None)


class EnhancementsGeneratorWorker(QThread):
    """Worker thread for generating enhancements INI files via generate_enhancements_ini.py.

    requestInterruption() stops it: MainWindow.closeEvent does this, as it
    does for the extraction workers (#471). The generator's main() polls
    isInterruptionRequested between jobs and raises GenerationStopped, never
    during its write phase, so a stop leaves every INI whole: all old before
    the writes began, all new once they had. A stop is not a failure, so it
    ends with finished(False), no error signal and nothing logged at ERROR,
    which would fire the global ErrorDialogHandler on a window that is
    closing.
    """

    progress = pyqtSignal(str)
    progress_pct = pyqtSignal(int, int, str)  # (completed, total, message)
    finished = pyqtSignal(bool)
    error = pyqtSignal(str)

    def __init__(self, categories: set[str] | None = None,
                 tag_configs: dict | None = None,
                 annotate_mission_descs: bool = True,
                 rep_xp_label: str = AppSettings.DEFAULT_REP_XP_LABEL,
                 mission_headers: dict[str, str] | None = None,
                 mission_header_em_tag: str = AppSettings.DEFAULT_MISSION_HEADER_EM_TAG,
                 mission_detail_fields: dict | None = None,
                 ships_per_type: str = AppSettings.SHIPS_PER_TYPE_DEFAULT,
                 mission_title_tags: dict | None = None,
                 stats_prepend: bool = False,
                 standardize_earnable_ship_names: bool = False,
                 rs_ore_name_annotations: bool = True,
                 generated_with: dict | None = None,
                 language: str | None = None):
        super().__init__()
        self.categories = categories
        self.tag_configs = tag_configs
        self.annotate_mission_descs = annotate_mission_descs
        self.rep_xp_label = rep_xp_label
        self.mission_headers = mission_headers
        self.mission_header_em_tag = mission_header_em_tag
        self.mission_detail_fields = mission_detail_fields
        self.ships_per_type = ships_per_type
        self.mission_title_tags = mission_title_tags
        self.stats_prepend = stats_prepend
        self.standardize_earnable_ship_names = standardize_earnable_ship_names
        self.rs_ore_name_annotations = rs_ore_name_annotations
        # All of the above by their settings keys (AppSettings.generation_settings),
        # kept beside the set so the app can say later what changed since.
        self.generated_with = generated_with
        # Which language's base.ini to generate against. None resolves to the
        # selected language at run time. English uses the P4K base.ini in the
        # channel cache root; other languages use the downloaded per-language
        # base.ini, so output lands beside it in the language dir (#30).
        self.language = language
        # True once a run ended because a stop was requested. Read it rather
        # than isInterruptionRequested() after the thread is done: QThread
        # reports no interruption once the thread has finished, so a finished
        # slot that waits for the thread first would always see False.
        self.stopped = False

    def _stopped_before(self, where: str) -> bool:
        """End the run quietly if a stop was requested before *where*.

        Used ahead of the steps before the generator's main(). Nothing has
        touched the INIs or the stamp yet, so the set stays as current as it
        was and the next start asks nothing."""
        if not self.isInterruptionRequested():
            return False
        logger.info(f"Enhancements generation stopped before {where}")
        self.stopped = True
        self.finished.emit(False)
        return True

    def run(self):
        import importlib.util
        import sys as sys_module
        from src.utils.dataforge_patcher import apply_patches
        from src.utils.dataforge_trim import trim_contracts
        from src.utils.pak_extractor import DATAFORGE_LOOKUPS_SUBPATH, DATAFORGE_RECORDS_SUBPATH
        try:
            if getattr(sys, 'frozen', False):
                script_path = Path(sys._MEIPASS) / 'scripts' / 'generate_enhancements_ini.py'
            else:
                script_path = Path(__file__).parent.parent.parent / 'scripts' / 'generate_enhancements_ini.py'

            if not script_path.exists():
                raise FileNotFoundError(f"Enhancements generator script not found: {script_path}")

            # Everything the stamps will say is captured once, here. Reading
            # the folder and the build key when the run ended let a channel,
            # data-folder or cache-folder change during a hidden run stamp a
            # set this run never wrote, which then read as current.
            base_ini     = AppSettings.get_base_ini_path(self.language)
            enh_dir      = AppSettings.get_enhancements_dir(self.language)
            # Never makes the cache folder (#494): every launcher checks the
            # cache is there first, so the creating getter has nothing to
            # make, and it would raise for a folder Windows refuses. The run
            # still writes into the cache (the patches, the generator's
            # lookup pickles).
            forge_dir    = AppSettings.get_dataforge_cache_leaf()
            english_base = AppSettings.get_base_ini_path(AppSettings.DEFAULT_LANGUAGE)
            # With the language's generated-text table in it (#579), so a
            # table an update changes makes the set read as out of date.
            text_language = self.language or AppSettings.get_selected_language()
            build_key    = AppSettings.enhancements_stamp_value(
                AppSettings.get_dataforge_build_key(forge_dir), text_language)
            tag_stamp    = tag_config_fingerprint(self.tag_configs, self.annotate_mission_descs)
            # Temp files a hard kill left between a write and its swap
            # (atomic_io): the INI folder and the generator's lookup pickle
            # folder (_cached_lookup's DATAFORGE_LOOKUPS_SUBPATH). The patcher
            # sweeps each record folder it patches itself.
            sweep_stale_temps(enh_dir)
            sweep_stale_temps(forge_dir / DATAFORGE_LOOKUPS_SUBPATH)
            # No diff-cache check: every category handed in is generated. The
            # manifest has not narrowed a run since ded720a, and asking it
            # still hashed the whole DataForge cache on every generation.
            if self._stopped_before("its patches"):
                return
            # Re-apply DataForge patches before generation. apply_patches is
            # idempotent: already-patched files are a cheap no-op, so running
            # this every regen picks up newly-added patches without forcing
            # the user through a full re-extract. Bar stays indeterminate
            # here — ``mod.main()`` below takes over with determinate ticks
            # once its ProgressSink is wired up.
            self.progress_pct.emit(0, 0, tr("progress.applying_patches"))
            self.progress.emit(tr("progress.applying_patches"))
            # A cache extracted before the extraction trimmed it (#663) can hold a
            # contract file of several GB, which takes over a minute and
            # ~26 GB of memory to read. Cut back once, here, before anything
            # opens it. With nothing that big it is a look at ~130 file sizes.
            trim_contracts(forge_dir / DATAFORGE_RECORDS_SUBPATH, self.isInterruptionRequested)
            if self._stopped_before("its patches"):
                return
            patch_report = apply_patches(
                resolve_patches_dir(), forge_dir,
                progress_callback=self.progress.emit,
            )
            logger.info(f"DataForge patches: {patch_report.summary_line()}")
            if patch_report.errors:
                for err in patch_report.errors:
                    logger.warning(f"  patch error: {err}")

            if self._stopped_before("loading the generator"):
                return
            self.progress.emit(tr("progress.loading_generator"))

            module_name = "generate_enhancements_ini_worker"
            if module_name in sys_module.modules:
                del sys_module.modules[module_name]

            spec = importlib.util.spec_from_file_location(module_name, script_path)
            mod = importlib.util.module_from_spec(spec)
            sys_module.modules[module_name] = mod
            spec.loader.exec_module(mod)

            self.progress.emit(tr("progress.generating_enhancements"))
            logger.info("Enhancements generation worker: calling mod.main()")

            cat_desc = ", ".join(sorted(self.categories)) if self.categories else "all"
            logger.info(f"Enhancements generation: base_ini={base_ini}, forge_dir={forge_dir}, categories={cat_desc}")

            # Bridge the script's ProgressSink callback into a Qt-safe signal.
            # PyQt signal emits are thread-safe across QThread boundaries, so
            # this is safe to call from lookup-pool workers.
            def _on_progress(completed: int, total: int, message: str) -> None:
                self.progress_pct.emit(completed, total, message)

            if self._stopped_before("the generator's main()"):
                return
            # From here on the set in enh_dir is in progress: a run cut off
            # or failed before the stamp below is written reads as out of
            # date, and the next start offers to generate it again. After the
            # patches and the module load, so a failure there keeps a good
            # stamp. Before main() rather than its write phase, so a
            # same-build regenerate (Generate, Tag Builder, a label change)
            # cut off before writing still reads as stale.
            AppSettings.invalidate_enhancements_stamp(enh_dir)

            # should_cancel: main() stops between jobs, never during its
            # writes. A stop that lands during them is ignored, and the run
            # goes on to certify the set it wrote.
            mod.main(base_ini, forge_dir, categories=self.categories,
                     progress_callback=_on_progress,
                     patches_dir=resolve_patches_dir(),
                     max_workers=1,
                     tag_configs=self.tag_configs,
                     annotate_mission_descs=self.annotate_mission_descs,
                     rep_xp_label=self.rep_xp_label,
                     mission_headers=self.mission_headers,
                     mission_header_em_tag=self.mission_header_em_tag,
                     mission_detail_fields=self.mission_detail_fields,
                     ships_per_type=self.ships_per_type,
                     mission_title_tags=self.mission_title_tags,
                     stats_prepend=self.stats_prepend,
                     standardize_earnable_ship_names=self.standardize_earnable_ship_names,
                     rs_ore_name_annotations=self.rs_ore_name_annotations,
                     english_base_ini_path=english_base,
                     should_cancel=self.isInterruptionRequested,
                     language=text_language)
            logger.info("Enhancements generation worker: mod.main() completed successfully")

            # What the INIs were generated with, so the Enhancements tab can
            # name the settings changed since, and the fingerprint of their
            # Tag Builder config, so it can tell that their tags are behind.
            # Both as captured for THIS run (self.*), not live settings, so
            # they reflect exactly what was generated.
            if self.generated_with is not None:
                AppSettings.set_generated_with(self.generated_with, self.language,
                                               folder=enh_dir)
            AppSettings.set_tag_config_stamp(tag_stamp, self.language, folder=enh_dir)
            # And which DataForge build, so the startup check, the Generate
            # button and a later language switch can tell fresh from stale
            # (#30, Approach 1). This one is the certificate that the set is
            # whole, so it is written last.
            AppSettings.set_enhancements_stamp(build_key, self.language, folder=enh_dir)

            self.finished.emit(True)
        except Exception as e:
            if self.isInterruptionRequested():
                # A stop (see the class docstring). The generator module is
                # loaded afresh for every run, so its GenerationStopped is
                # told apart by name. Any other failure after a stop belongs
                # to the stop too, and is reported the same quiet way, as
                # the extraction workers do (#471).
                if type(e).__name__ == "GenerationStopped":
                    logger.info(f"Enhancements generation stopped ({e})")
                else:
                    logger.warning(f"Enhancements generation ended with an error after a stop: {e}")
                self.stopped = True
                self.finished.emit(False)
                return
            # The script stays free of tr(), and is loaded afresh for every run,
            # so its ContractScanFailed is told apart by name and worded here.
            if type(e).__name__ == "ContractScanFailed":
                message = (
                    tr("extract.contract_scan_failed", skipped=e.skipped,
                       total=e.total, first=e.first)
                    if e.total else tr("extract.contract_scan_stopped", first=e.first)
                )
                logger.exception(message)
            else:
                message = str(e)
                logger.exception(f"Enhancements generation failed: {e}")
            self.error.emit(message)
            self.finished.emit(False)


class P4kExtractWorker(QThread):
    """Worker thread for extracting global.ini from Data.p4k via unp4k.exe.

    requestInterruption() stops it (#471): MainWindow.closeEvent does this so
    closing never leaves unp4k running on its own, and so does Esc or the
    title-bar X on its progress dialog. extract_global_ini polls
    isInterruptionRequested, kills unp4k, deletes its working folder and
    raises ExtractionCancelled. A stop is not a failure, so it ends with
    finished(False), no error signal and nothing logged at ERROR.
    """

    progress = pyqtSignal(str)   # status message
    progress_pct = pyqtSignal(int, int, str)  # (completed, total, message)
    finished = pyqtSignal(bool)  # True = success
    error = pyqtSignal(str)      # error message (emitted before finished(False))

    def __init__(self, p4k_path, output_path, unp4k_exe, scratch_near=None):
        super().__init__()
        self._p4k = p4k_path
        self._out = output_path
        self._exe = unp4k_exe
        # The DataForge cache folder, captured on the main thread: unp4k
        # works beside it rather than in %TEMP% (#471).
        self._scratch_near = scratch_near
        # True once a run ended because a stop was requested (#471), read
        # after the thread is done, as DataForgeExtractWorker.stopped is.
        self.stopped = False

    def run(self):
        from src.utils.pak_extractor import (
            ANTICIPATED_EXTRACTION_ERRORS, ExtractionCancelled, extract_global_ini,
        )
        try:
            extract_global_ini(
                self._p4k, self._out, self._exe,
                progress_callback=self.progress.emit,
                progress_pct_callback=lambda c, t, m: self.progress_pct.emit(c, t, m),
                should_cancel=self.isInterruptionRequested,
                scratch_near=self._scratch_near,
            )
            self.finished.emit(True)
        except ExtractionCancelled as e:
            # Closing or its dialog stopped it (#471). Not a failure: see the
            # class docstring.
            logger.info(f"global.ini extraction stopped ({e})")
            self.stopped = True
            self.finished.emit(False)
        except Exception as e:
            if self.isInterruptionRequested():
                # A failure on the way out of a stop (#471) belongs to the
                # stop: report it the same quiet way.
                logger.warning(f"P4K extraction ended with an error after a stop: {e}")
                self.stopped = True
                self.finished.emit(False)
                return
            if isinstance(e, ANTICIPATED_EXTRACTION_ERRORS):
                # A locked Data.p4k, a full drive (#482) or a working folder
                # Windows refused (#490): it carries its own message and was
                # logged at WARNING, with the detail, where it was raised.
                # logger.exception would open the global error dialog (any
                # ERROR-level record, app-wide) on top of the box the error
                # signal shows.
                logger.warning(f"P4K extraction: {type(e).__name__}: {e}")
            else:
                logger.exception(f"P4K extraction failed: {e}")
            self.error.emit(str(e))
            self.finished.emit(False)


# How often a wait for a background delete looks for a stop (#522).
_BACKGROUND_DELETE_POLL_SECONDS = 0.05


def _wait_for_background_deletes(done_events, should_stop) -> bool:
    """Wait on this thread until every background delete in *done_events*
    is over, each a WorkingFolderDeleteWorker's ``done`` (#522).
    Returns False as soon as *should_stop()* turns True instead, so a stop
    or a close is never held up by a delete."""
    for done in done_events:
        while not done.wait(_BACKGROUND_DELETE_POLL_SECONDS):
            if should_stop():
                return False
    return True


class DataForgeExtractWorker(QThread):
    """Worker thread for extracting DataForge entity XMLs from Data.p4k.

    requestInterruption() stops it (#471). MainWindow does this when the
    window closes (_stop_workers_for_close) and when the user picks Stop
    in the progress dialog's question. extract_dataforge polls
    isInterruptionRequested, kills unp4k or unforge, deletes its working
    folder and raises ExtractionCancelled. A stop is not a failure, so it
    ends with finished(False), no error signal and nothing logged at ERROR,
    which would fire the global ErrorDialogHandler for something the user
    asked for.

    A successful run keeps its working folder (#522):
    extract_dataforge hands it over instead of deleting it, and MainWindow
    takes it with take_working_folder() once this thread is done and has it
    deleted in the background (WorkingFolderDeleteWorker) while enhancements
    are generated. Every other outcome deletes it here, before finished, as
    extract_dataforge did, so a stop or a failure leaves nothing behind and
    closing waits for it with the thread.

    *wait_for* holds the ``done`` events of the background deletes still
    going when the run was started (#522). The run waits for them
    before extract_dataforge, so its sweep does not skip an earlier run's
    working folder still being deleted and its free-space check does not
    count that folder as used. It waits here, never on the GUI thread, with
    the progress dialog's busy bar (nothing is counted yet), and a stop or a
    close ends the wait at once, as a stop.
    """

    progress = pyqtSignal(str)
    progress_pct = pyqtSignal(int, int, str)  # (completed, total, message)
    finished = pyqtSignal(bool)
    error = pyqtSignal(str)

    def __init__(self, p4k_path, unp4k_exe, unforge_exe, cache_dir, wait_for=(), *,
                 channel: str, cache_base):
        super().__init__()
        self._p4k       = p4k_path
        self._unp4k_exe = unp4k_exe
        self._unforge_exe = unforge_exe
        self._cache_dir = cache_dir
        self._wait_for = tuple(wait_for)
        # The channel and the cache base (AppSettings.get_dataforge_cache_base)
        # this run was started for, which together name its cache folder
        # (#483). With Run in Background the window stays usable, so the
        # finished slot checks the run still matches the settings before it
        # chains anything.
        self.channel = channel
        self.cache_base = cache_base
        # True once a run ended because a stop was requested (#471). Read it
        # rather than isInterruptionRequested() after the thread is done:
        # QThread reports no interruption once the thread has finished, so a
        # finished slot that waits for the thread first would always see False.
        self.stopped = False
        # The working folder extract_dataforge handed over (#522).
        self._working_folder = None
        # Set when the user sends the run to the background from the progress
        # dialog's question (#483): the generation that follows runs without a
        # dialog too.
        self.in_background = False

    def _keep_working_folder(self, folder) -> None:
        """extract_dataforge's defer_cleanup: keep *folder* for MainWindow."""
        self._working_folder = folder

    def take_working_folder(self):
        """The working folder a successful run kept (a
        pak_extractor.WorkingFolder), or None, and from then on None. Read
        after the thread is done, as stopped is."""
        folder, self._working_folder = self._working_folder, None
        return folder

    def _finish(self, success: bool) -> None:
        """Emit finished. A run that did not succeed deletes a working
        folder it kept first (#522): a stop after the cache was
        written, during the patches or as a failure on the way out, or a
        failure after extract_dataforge returned.

        finished is emitted whatever the delete does. A delete that raises
        (WorkingFolder.delete keeps every OSError to itself, so only
        something like a MemoryError in a delete thread) is logged at
        WARNING and the folder left for the next extraction's sweep, as
        WorkingFolderDeleteWorker does: with no finished, the window would
        keep the run as its current extraction for the rest of the
        session."""
        try:
            if not success:
                folder = self.take_working_folder()
                if folder is not None:
                    folder.delete()
        except Exception as e:
            # The type too: a MemoryError has no text of its own.
            logger.warning(f"Could not delete the working folder of a DataForge run that did "
                           f"not succeed ({type(e).__name__}: {e}); the next extraction's "
                           f"sweep removes it")
        finally:
            self.finished.emit(success)

    @property
    def cache_dir(self):
        """The DataForge cache folder this run writes (#483)."""
        return self._cache_dir

    def run(self):
        from src.utils.pak_extractor import (
            ANTICIPATED_EXTRACTION_ERRORS, ExtractionCancelled, extract_dataforge,
        )
        from src.utils.dataforge_patcher import apply_patches
        try:
            if not all(done.is_set() for done in self._wait_for):
                logger.info("DataForge extraction waits for a working folder's background "
                            "delete to end first")
            if not _wait_for_background_deletes(self._wait_for, self.isInterruptionRequested):
                raise ExtractionCancelled(
                    "stopped while it waited for a working folder's background delete")
            extract_dataforge(
                self._p4k,
                self._unp4k_exe,
                self._unforge_exe,
                self._cache_dir,
                progress_callback=self.progress.emit,
                progress_pct_callback=lambda c, t, m: self.progress_pct.emit(c, t, m),
                should_cancel=self.isInterruptionRequested,
                defer_cleanup=self._keep_working_folder,
            )
            if self.isInterruptionRequested():
                # Stopped after the cache was written and stamped (#471). The
                # generator re-applies the patches before every run, so
                # skipping them here loses nothing.
                logger.info("DataForge extraction stopped before its patches")
                self.stopped = True
                self._finish(False)
                return
            # Apply declarative patches over known CIG data bugs so downstream
            # consumers (enhancement generator, future tooling) see corrected
            # data. Patch failures are recorded in the report but don't block
            # the pipeline.
            #
            # Flip the progress bar back to indeterminate (range 0-0, auto-
            # animating) so the user can see we're still working — after
            # extract_dataforge completes, the bar sits at its final 3/3
            # "Done" determinate state, which would look like the dialog is
            # about to close. The patches phase has no useful per-file
            # progress, so indeterminate is the honest signal.
            self.progress_pct.emit(0, 0, tr("progress.applying_patches"))
            self.progress.emit(tr("progress.applying_patches"))
            patch_root = resolve_patches_dir()
            report = apply_patches(patch_root, self._cache_dir,
                                   progress_callback=self.progress.emit)
            logger.info(f"DataForge patches: {report.summary_line()}")
            if report.errors:
                for err in report.errors:
                    logger.warning(f"  patch error: {err}")
            if self.isInterruptionRequested():
                # Stop was picked in the dialog's question while the patches ran
                # (#471). The cache is complete, but the user asked to stop,
                # so nothing may chain into generation or a Simple-mode apply.
                logger.info("DataForge extraction stopped after its patches")
                self.stopped = True
                self._finish(False)
                return
            self._finish(True)
        except ExtractionCancelled as e:
            # A stop (#471). Not a failure: see the class docstring.
            logger.info(f"DataForge extraction stopped ({e})")
            self.stopped = True
            self._finish(False)
        except Exception as e:
            if self.isInterruptionRequested():
                # A failure on the way out of a stop (a file the killed tool
                # still held, a full disk during the last copy) belongs to the
                # stop (#471). Report it the same quiet way.
                logger.warning(f"DataForge extraction ended with an error after a stop: {e}")
                self.stopped = True
                self._finish(False)
                return
            if isinstance(e, ANTICIPATED_EXTRACTION_ERRORS):
                # A locked Data.p4k, an unforge timeout, a full drive (#482)
                # or a working folder Windows refused (#490): it carries its
                # own message and was logged at WARNING, with the detail
                # (unforge's partial output, the byte counts, the Windows
                # error), where it was raised. logger.exception would open
                # the global error dialog on top of the box the error signal
                # shows.
                logger.warning(f"DataForge extraction: {type(e).__name__}: {e}")
            else:
                logger.exception(f"DataForge extraction failed: {e}")
            self.error.emit(str(e))
            self._finish(False)


class WorkingFolderDeleteWorker(QThread):
    """Deletes the working folder a successful DataForge extraction kept
    (#522), so enhancement generation does not wait for it.

    MainWindow starts it on the GUI thread once the extraction's own thread
    is done, never from inside another worker, and closing waits for it
    within the extraction's close deadline (#471). run() only deletes files
    and folders (pak_extractor.WorkingFolder.delete): it parses no XML, so
    it is not #389's shape (a thread pool nested in the QThread that parses
    XML with lxml), and it runs beside the generator's thread, not inside
    it. It touches only the working folder, which is beside the cache
    folder, or in %TEMP% when the run worked there, never the cache folder
    the generator reads.

    ``done`` is set once run() is over. A DataForge extraction started
    meanwhile waits on it (DataForgeExtractWorker's *wait_for*): a plain
    event, which outlives this QThread's deleteLater()."""

    def __init__(self, working_folder):
        super().__init__()
        self.working_folder = working_folder
        self.done = threading.Event()

    def run(self):
        try:
            self._delete()
        except Exception as e:
            # A backstop: an exception out of run() would reach the crash
            # handler for a housekeeping job the next extraction redoes.
            logger.warning(f"A background delete or sweep of DataForge working folders "
                           f"failed ({type(e).__name__}: {e}); a later sweep removes what "
                           f"is left")
        finally:
            # Let go of the folder before done is set: after a delete that
            # raised something other than an OSError, the WorkingFolder still
            # holds its open marker, and an extraction waiting on done sweeps
            # beside it at once, which skips a folder whose marker is held.
            self.working_folder = None
            self.done.set()

    def _delete(self) -> None:
        self.working_folder.delete()   # never raises an OSError (run() catches the rest)


class StaleWorkingFolderSweepWorker(WorkingFolderDeleteWorker):
    """Sweeps the DataForge working folders a crash or a kill left in one
    folder (#522): pak_extractor's own sweep, which deletes only a
    folder whose marker it can delete, so it leaves alone a folder a live
    run or delete in this or another window still holds.

    A successful run's working folder, with the old cache set aside in it,
    now lives on while enhancements are generated, so a crash or a kill
    during its background delete leaves up to about 1.6 GB behind (the
    dcb and the old cache), or about 2.3 GB after an unforge without
    --exclude-file, whose ~31,000 records the cache does not keep stay
    there too. Only the next DataForge extraction beside the same cache
    folder used to sweep it, and after a cache folder change none ever
    did. MainWindow runs this once a session at startup beside the active
    cache folder, and beside a queued old cache folder when it cleans that
    up.

    It first waits for the background deletes that were running when it
    was started (*after*, their ``done`` events), so it never works on a
    folder one of them is finishing. Like a delete, it never runs on the
    GUI thread and sets ``done`` when it is over. Unlike a delete it can be
    stopped: closing calls requestInterruption(), which ends the wait at
    once and stops the sweep before its next leftover folder. A folder it
    has begun is finished, so a single leftover old cache is still waited
    for, within the close deadline."""

    def __init__(self, parent_folder, after=()):
        super().__init__(None)   # no folder of its own: it sweeps parent_folder
        self.parent_folder = Path(parent_folder)
        self._after = tuple(after)

    def _delete(self) -> None:
        from src.utils.pak_extractor import DATAFORGE_SCRATCH_PREFIX, _sweep_stale_scratch
        if _wait_for_background_deletes(self._after, self.isInterruptionRequested):
            # Never raises an OSError (run() catches the rest).
            _sweep_stale_scratch(self.parent_folder, DATAFORGE_SCRATCH_PREFIX,
                                 should_cancel=self.isInterruptionRequested)


class SelectAllDelegate(QStyledItemDelegate):
    """Custom delegate for the Custom Value column.

    - Selects all text when the editor opens so typing overwrites but Esc keeps it.
    - Extends the editor's right-click menu with <EM3>/<EM4> wrap actions so
      authors can apply Star Citizen emphasis tags around the selected text.
    - Supports ``cursor_at_start`` mode: when set, the editor opens with the
      cursor at position 0 instead of selecting all (used by the double-click-
      on-Current-Value shortcut).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cursor_at_start = False

    def set_cursor_at_start(self, flag: bool) -> None:
        """Next editor will open with the cursor at position 0."""
        self._cursor_at_start = flag

    def createEditor(self, parent, option, index):
        from PyQt6.QtWidgets import QLineEdit
        editor = super().createEditor(parent, option, index)
        if isinstance(editor, QLineEdit):
            editor.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            editor.customContextMenuRequested.connect(
                lambda pos, ed=editor: SelectAllDelegate._show_editor_menu(ed, pos)
            )
        if self._cursor_at_start:
            self._cursor_at_start = False
            if hasattr(editor, 'setCursorPosition'):
                editor.setCursorPosition(0)
        elif hasattr(editor, 'selectAll'):
            editor.selectAll()
        return editor

    @staticmethod
    def _show_editor_menu(editor, pos):
        menu = editor.createStandardContextMenu()
        menu.addSeparator()
        has_sel = editor.hasSelectedText()
        em3 = menu.addAction(tr("strings_tab.context_underline"))
        em3.setEnabled(has_sel)
        em3.triggered.connect(lambda: SelectAllDelegate._wrap_selection(editor, "EM3"))
        em4 = menu.addAction(tr("strings_tab.context_highlight"))
        em4.setEnabled(has_sel)
        em4.triggered.connect(lambda: SelectAllDelegate._wrap_selection(editor, "EM4"))
        menu.exec(editor.mapToGlobal(pos))

    @staticmethod
    def _wrap_selection(editor, tag: str):
        sel = editor.selectedText()
        if not sel:
            return
        # QLineEdit.insert replaces the current selection. Place the caret
        # just inside the closing tag so successive edits stay near the text.
        wrapped = f"<{tag}>{sel}</{tag}>"
        start = editor.selectionStart()
        editor.insert(wrapped)
        editor.setCursorPosition(start + len(f"<{tag}>") + len(sel))


class OrderSpinBoxDelegate(QStyledItemDelegate):
    """Editor for the Sort Order column (issue #142): the String Editor's own box
    for a ship's number. The model stores the order as a zero-padded two-digit
    string on the ship's custom_value, "" for none, and the box speaks that.
    """

    def createEditor(self, parent, option, index):
        from src.gui.string_editor_panel import OrderBox
        return OrderBox(parent)

    def updateEditorGeometry(self, editor, option, index):
        """Over the next cell where it has to be: the column is as wide as its
        numbers, with no room for the box's arrows."""
        super().updateEditorGeometry(editor, option, index)
        editor.resize(max(editor.width(), editor.minimumSizeHint().width()), editor.height())

    def setEditorData(self, editor, index):
        editor.set_order(index.data(Qt.ItemDataRole.EditRole) or "")

    def setModelData(self, editor, model, index):
        model.setData(index, editor.order(), Qt.ItemDataRole.EditRole)


class TestPlanSubmitWorker(QThread):
    """Post a tester's test-plan report to a Discord webhook (#144).

    Network I/O off the main thread, per the project threading model. The
    report is pre-split into Discord-sized chunks; each posts as its own
    message in order. Emits finished(ok, message).
    """

    finished = pyqtSignal(bool, str)

    def __init__(self, webhook_url: str, chunks: list):
        super().__init__()
        self._webhook_url = webhook_url
        self._chunks = chunks

    def _redact(self, text: str) -> str:
        """Strip the webhook URL (a bearer secret) out of any message so it
        never lands in the Log tab, an exported log bundle, or an error toast."""
        if self._webhook_url:
            return text.replace(self._webhook_url, "<webhook>")
        return text

    def run(self):
        import json as _json
        import urllib.request

        # Only speak HTTPS to a webhook — reject file:// / ftp:// and other
        # schemes rather than hand a user-supplied string straight to urlopen.
        if not str(self._webhook_url).lower().startswith("https://"):
            self.finished.emit(False, "Webhook URL must start with https://")
            return

        try:
            for chunk in self._chunks:
                data = _json.dumps({"content": chunk}).encode("utf-8")
                req = urllib.request.Request(
                    self._webhook_url,
                    data=data,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if resp.status >= 300:
                        self.finished.emit(False, f"Discord returned HTTP {resp.status}")
                        return
            self.finished.emit(True, "Report sent to Discord.")
        except Exception as e:
            # Static message + no traceback dump: the webhook URL can appear in
            # a urllib exception's text, so scrub it before it reaches the log.
            logger.error("Test plan report submission failed: %s", self._redact(str(e)))
            self.finished.emit(False, f"Could not send report: {self._redact(str(e))}")
