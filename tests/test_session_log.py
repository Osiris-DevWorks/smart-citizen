"""The Log tab's Qt-free half (4.0.1, ``src/utils/session_log.py``): a log
record as an entry, its text as an export has always written it, the tab it is
about, and the lines kept for the tab before it is built."""

from __future__ import annotations

import ast
import json
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.utils import session_log  # noqa: E402
from src.utils.session_log import (  # noqa: E402
    MAX_ENTRIES, MESSAGE_TABS, MIXED_MODULES, MODULE_TABS, LogEntry, entry_from, entry_tab,
    entry_text, keep_early_log, split_message, take_early_log,
)

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parent.parent
GENERATOR = REPO / "scripts" / "generate_enhancements_ini.py"


def record(message, *args, level=logging.INFO, name="src.main", error=None):
    info = (type(error), error, error.__traceback__) if error else None
    return logging.LogRecord(name, level, "somewhere.py", 1, message, args, info)


def raised(message):
    try:
        raise OSError(28, message)
    except OSError as e:
        return e


# -- an entry -------------------------------------------------------------------

def test_a_line_is_worded_and_keeps_where_and_when_it_came_from():
    made = record("Loaded %d entries from %s", 91358, "global", level=logging.WARNING)
    assert entry_from(made) == (
        made.created, logging.WARNING, "src.main", "Loaded 91358 entries from global", "")


def test_the_rest_of_a_message_and_the_traceback_are_its_details():
    entry = entry_from(record("unp4k.exe failed; output:\nfirst\r\nsecond",
                              error=raised("No space")))
    assert entry.message == "unp4k.exe failed; output:"
    lines = entry.details.splitlines()
    assert lines[:3] == ["first", "second", "Traceback (most recent call last):"]
    assert lines[-1] == "OSError: [Errno 28] No space"


@pytest.mark.parametrize("logged, first, rest", [
    ("\n=== Done ===\n", "=== Done ===", ""),        # starts with an empty line
    ("Two lines\r\nin a Windows file", "Two lines", "in a Windows file"),
    ("", "", ""),
])
def test_a_line_shows_the_first_one_that_says_something(logged, first, rest):
    assert entry_from(record(logged))[-2:] == split_message(logged) == (first, rest)


@pytest.mark.parametrize("made", [
    record("App is up to date at %s", "4.0.1"),
    record("Two lines:\nthe second", level=logging.WARNING, name="src.utils.pak_extractor"),
    record("Enhancements generation failed", level=logging.ERROR, error=raised("No space")),
    record("A debug line", level=logging.DEBUG),
    record("The worst", level=logging.CRITICAL),
])
def test_it_reads_as_an_export_always_has(made):
    """The layout the Log tab's own formatter gave until 4.0.1."""
    before = logging.Formatter("%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
                               datefmt="%H:%M:%S")
    assert entry_text(entry_from(made)) == before.format(made)


# -- the tab it is about --------------------------------------------------------

@pytest.mark.parametrize("name, message, tab", [
    ("src.gui.sco_overlay", "SCO: following the game", "overlay"),
    ("src.utils.uex_shops", "UEX shop data could not be fetched", "overlay"),
    ("generate_enhancements_ini_worker", "Writing output files…", "enhancements"),
    ("src.utils.blueprint_log_scanner", "Blueprint log scan skipped", "blueprint_tracker"),
    ("src.parser.ini_parser", "Loaded 91358 entries from global", "string_editor"),
    ("src.utils.pak_extractor", "Running unp4k", "config"),
    ("src.utils.dcb_items", "Could not read the items in item_database.json", "config"),
    ("src.main", "Application window shown", ""),
    ("src.utils.crash_handler", "Failed to write crash dump", ""),
    # The two that log about everything go by what they say.
    ("src.gui.workers", "Enhancements generation failed: no space", "enhancements"),
    ("src.gui.workers", "SCO: watching Game.log", "overlay"),
    ("src.gui.workers", "BP Scan: looking for it", "blueprint_tracker"),
    ("src.gui.main_window", "Smart Sync: cannot watch", "config"),
    ("src.gui.main_window", "Merge complete: 5 entries", "string_editor"),
    ("src.gui.main_window", "MainWindow initialized", ""),
    # Anybody else who starts a line that way does not.
    ("src.main", "SCO is what the overlay is called", ""),
])
def test_the_tab_a_line_is_about(name, message, tab):
    assert entry_tab(LogEntry(0.0, logging.INFO, name, message)) == tab


def test_every_tab_is_one_the_window_has():
    tabs = json.loads((REPO / "languages/english/ui.json").read_text(encoding="utf-8"))["tabs"]
    assert set(MODULE_TABS) == set(MESSAGE_TABS) <= set(tabs)


def modules():
    """Every module's logger name, as ``logging.getLogger(__name__)`` gives it."""
    found = {".".join(path.relative_to(REPO).with_suffix("").parts): path
             for path in (REPO / "src").rglob("*.py")}
    # The worker loads the generator under a name of its own.
    return {**found, "generate_enhancements_ini_worker": GENERATOR}


def test_every_module_named_is_there():
    names = modules()
    for tab, starts in MODULE_TABS.items():
        for start in starts:
            assert any(name.startswith(start) for name in names), (tab, start)
    assert set(MIXED_MODULES) <= set(names)


def first_words(path):
    """How each message *path* logs starts: up to its first filled-in part."""
    levels = ("debug", "info", "warning", "error", "exception", "critical")
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in levels and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger" and node.args):
            continue
        said = node.args[0]
        if isinstance(said, ast.JoinedStr):
            said = said.values[0]
        if isinstance(said, ast.Constant) and isinstance(said.value, str):
            yield said.value


def test_every_start_named_is_still_logged():
    """A message worded another way would fall back to Smart Citizen without
    a word."""
    logged = [words for name in MIXED_MODULES for words in first_words(modules()[name])]
    assert len(logged) > 150
    for tab, starts in MESSAGE_TABS.items():
        for start in starts:
            assert any(words.startswith(start) for words in logged), (tab, start)


# -- the lines before the tab ---------------------------------------------------

@pytest.fixture
def root_logger(caplog):
    """The root logger at INFO, as ``main()`` runs it, with nothing kept after."""
    caplog.set_level(logging.INFO)
    take_early_log()
    yield logging.getLogger()
    take_early_log()


def test_the_early_lines_are_kept_until_they_are_taken(root_logger):
    logging.getLogger("src.main").info("Before")
    keep_early_log()
    logging.getLogger("src.main").info("Starting Smart Citizen v4.0.1")
    logging.getLogger("src.gui.theme").warning("Unknown theme %r", "pink")
    kept = take_early_log()
    assert [(e.name, e.message) for e in kept] == [
        ("src.main", "Starting Smart Citizen v4.0.1"), ("src.gui.theme", "Unknown theme 'pink'")]
    logging.getLogger("src.main").info("After")
    assert take_early_log() == []


def test_asking_twice_keeps_each_line_once(root_logger):
    before = len(root_logger.handlers)
    keep_early_log()
    keep_early_log()
    assert len(root_logger.handlers) == before + 1
    logging.getLogger("src.main").info("Once")
    assert [e.message for e in take_early_log()] == ["Once"]
    assert len(root_logger.handlers) == before


def test_no_more_is_kept_than_the_tab_shows(root_logger):
    keep_early_log()
    for i in range(MAX_ENTRIES + 5):
        logging.getLogger("src.main").info("line %d", i)
    kept = take_early_log()
    assert len(kept) == MAX_ENTRIES and kept[0].message == "line 5"


def test_a_line_that_cannot_be_worded_stops_nothing(root_logger, monkeypatch):
    monkeypatch.setattr(logging, "raiseExceptions", False)
    keep_early_log()
    session_log._early.handle(record("%d entries", "many"))
    logging.getLogger("src.main").info("The next one")
    assert [e.message for e in take_early_log()] == ["The next one"]


def test_main_keeps_its_first_line(root_logger, tmp_profile, qapp, monkeypatch):
    """The line that says which version this is, which no Log tab and no
    exported log had."""
    from src import main as start
    from src.utils import crash_handler
    from src.utils.version import get_version
    monkeypatch.setattr(crash_handler, "install_crash_handler", lambda folder: None)
    # As if a copy in the tray came back: main() ends right there.
    monkeypatch.setattr(start, "bring_back_hidden_copy", lambda name: True)
    start.main()
    assert take_early_log()[0].message == f"Starting Smart Citizen v{get_version()}"
