"""The log as the Log tab shows it (4.0.1), without Qt: an entry a line, the tab
each one is about, its text for Copy Log and Export to file, and the lines
written before the tab is built."""
from __future__ import annotations

import logging
import time
from collections import deque
from typing import NamedTuple, Optional

# The newest entries the tab keeps. The oldest go first.
MAX_ENTRIES = 2000


class LogEntry(NamedTuple):
    """One thing the app logged."""

    created: float      # seconds since the epoch
    level: int
    name: str           # the logger's, which is the module that wrote it
    message: str        # its first line
    details: str = ""   # any other lines it has, then an error's traceback


_whole = logging.Formatter("%(message)s")


def split_message(text: str) -> tuple[str, str]:
    """The first line of *text*, and the rest of it."""
    first, _, rest = text.strip("\r\n").partition("\n")
    return first.rstrip("\r"), rest


def entry_from(record: logging.LogRecord) -> LogEntry:
    """*record* as an entry. Called on the thread that logged it, so a
    message is worded before its arguments can change."""
    return LogEntry(record.created, record.levelno, record.name,
                    *split_message(_whole.format(record)))


def clock(created: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(created))


def entry_text(entry: LogEntry) -> str:
    """*entry* as text, the way an exported log has always read."""
    line = (f"{clock(entry.created)}  {logging.getLevelName(entry.level):<8}  "
            f"{entry.name} — {entry.message}")
    return f"{line}\n{entry.details}" if entry.details else line


# -- which tab an entry is about ----------------------------------------------

# By the module that wrote it, and for the two that write about everything by
# how the message starts. The names are ``tabs.*`` text keys.
MODULE_TABS = {
    "overlay": (
        "src.utils.earnings",
        "src.gui.sco_", "src.gui.overlay_tab", "src.gui.global_hotkey", "src.gui.game_screen",
        "src.utils.sco_", "src.utils.sc_telemetry", "src.utils.uex_", "src.utils.exec_hangar",
        "src.utils.mining_", "src.utils.crafting_order"),
    "enhancements": (
        "generate_enhancements_ini", "src.gui.enhancements_tab", "src.utils.enhancement_text",
        "src.utils.tag_builder"),
    "blueprint_tracker": (
        "src.gui.blueprint_tracker_tab", "src.utils.blueprint_", "src.utils.owned_items"),
    "string_editor": (
        "src.parser.", "src.merger.", "src.gui.import_dialog", "src.utils.ini_io",
        "src.utils.user_ini_manager", "src.utils.entry_filter", "src.utils.strings_csv"),
    "config": (
        "src.gui.config_tab", "src.gui.theme", "src.gui.tray", "src.utils.settings",
        "src.utils.json_settings", "src.utils.user_cfg", "src.utils.updater",
        "src.utils.app_updater", "src.utils.pak_extractor", "src.utils.dataforge_",
        "src.utils.dcb_", "src.utils.smart_sync", "src.utils.install_scanner",
        "src.utils.settings_profile", "src.utils.one_pc_settings",
        "src.utils.shader_cache", "src.utils.ui_scale"),
}
MIXED_MODULES = ("src.gui.main_window", "src.gui.workers")
MESSAGE_TABS = {
    "overlay": ("SCO", "Game telemetry", "Game controls", "UEX ", "Executive Hangar",
                "Live blueprint log poll"),
    "enhancements": ("Enhancement",),
    "blueprint_tracker": ("BP ", "[BP Complete]", "Blueprint log scan", "Owned ",
                          "Starter blueprints"),
    "string_editor": ("FileLoaderWorker", "Loaded from settings", "load_source_files",
                      "Error loading files", "Load completed", "Merging configured sources",
                      "Merge complete", "Error during merge", "Import CSV", "Export CSV"),
    "config": ("DataForge", "P4K extraction", "global.ini extraction", "Startup sync",
               "Language ", "MainWindow reacting to", "Import Settings", "Export Settings",
               "Smart Sync", "Install scan", "Shader cache", "App update", "Update "),
}


def entry_tab(entry: LogEntry) -> str:
    """The ``tabs.*`` text key of the tab *entry* is about, or "" for the app
    itself."""
    mixed = entry.name in MIXED_MODULES
    said, table = (entry.message, MESSAGE_TABS) if mixed else (entry.name, MODULE_TABS)
    return next((tab for tab, starts in table.items() if said.startswith(starts)), "")


# -- the lines before the tab --------------------------------------------------

class _EarlyLog(logging.Handler):
    def __init__(self):
        super().__init__()
        self.entries: deque[LogEntry] = deque(maxlen=MAX_ENTRIES)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.entries.append(entry_from(record))
        except Exception:
            self.handleError(record)


_early: Optional[_EarlyLog] = None


def keep_early_log() -> None:
    """Keep what is logged from here on for the Log tab, until it is built and
    takes it. ``main()`` calls this ahead of its first line, the one that says
    which version this is: a log without it, and every exported one, left
    whoever read it to ask."""
    global _early
    if _early is None:
        _early = _EarlyLog()
        logging.getLogger().addHandler(_early)


def take_early_log() -> list[LogEntry]:
    """What ``keep_early_log`` kept, once, and no more of it is kept."""
    global _early
    early, _early = _early, None
    if early is None:
        return []
    logging.getLogger().removeHandler(early)
    return list(early.entries)
