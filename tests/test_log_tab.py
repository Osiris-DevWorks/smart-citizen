"""The Log tab (4.0.1): the card, the filters, the search, the list and the ways
to hand the log on, offscreen with settings in ``tmp_profile``."""

from __future__ import annotations

import gc
import logging
import sys
import threading
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QColor, QHelpEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QStyleOptionViewItem, QToolTip

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui import log_tab as lt  # noqa: E402
from src.gui.log_tab import (  # noqa: E402
    CODE, ERROR, MESSAGE, PLAIN, TAB, WARNING, WHEN, LogTab,
)
from src.gui.theme import THEME_LIGHT, THEME_SCLE, _palette_for  # noqa: E402
from src.utils import i18n  # noqa: E402
from src.utils.session_log import (  # noqa: E402
    MAX_ENTRIES, LogEntry, entry_text, keep_early_log,
)
from src.utils.settings import AppSettings  # noqa: E402
from tests.event_loop import pump_until  # noqa: E402

pytestmark = [pytest.mark.unit]

AT = time.mktime((2026, 12, 20, 21, 4, 0, 0, 0, -1))
TRACE = ('Traceback (most recent call last):\n  File "workers.py", line 1295, in run\n'
         "OSError: no space")
STARTED = LogEntry(AT, logging.INFO, "src.main", "Starting Smart Citizen v4.0.1")
LOADED = LogEntry(AT + 1, logging.INFO, "src.parser.ini_parser", "Loaded 91358 entries from global")
SHOPS = LogEntry(AT + 2, logging.WARNING, "src.utils.uex_shops",
                 "UEX shop data could not be fetched")
TIMED = LogEntry(AT + 3, logging.DEBUG, "src.utils.perf", "merge took 0.4 s")
FAILED = LogEntry(AT + 4, logging.ERROR, "src.gui.workers", "Enhancements generation failed", TRACE)
APPLIED = LogEntry(AT + 5, logging.INFO, "src.gui.main_window", "Applied to game: global.ini")
LINES = [STARTED, LOADED, SHOPS, TIMED, FAILED, APPLIED]


@pytest.fixture
def tab(qapp, tmp_profile, english_ui):
    """A Log tab on screen with nothing in it."""
    made = LogTab()
    made._clear()
    made.resize(1100, 500)
    made.show()
    qapp.processEvents()
    yield made
    made.remove_handler()
    made.hide()
    made.deleteLater()


@pytest.fixture
def filled(tab, qapp):
    for entry in LINES:
        tab._append(entry)
    qapp.processEvents()
    return tab


def said(message, like=STARTED):
    return like._replace(message=message)


def shown(tab):
    """The messages of the lines the list shows, top to bottom."""
    return [item.text(MESSAGE) for _entry, item in tab._rows if not item.isHidden()]


def counts(tab):
    return [button.text() for button in tab._filters.values()]


def row_of(tab, message):
    return next(item for entry, item in tab._rows if entry.message == message)


def add_lines(tab, number):
    for i in range(number):
        tab._append(said(f"line {i}"))
    QApplication.processEvents()


def in_view(tab, item):
    """Whether the list shows *item*, once all that a click sets off has run."""
    QApplication.processEvents()
    return tab._view.viewport().rect().contains(tab._view.visualItemRect(item).center())


# -- its texts ------------------------------------------------------------------

def test_its_texts(tab):
    """Word for word as they were agreed. Those it had before are unchanged,
    but for Clear's tip: it promised a log file on disk that is never written."""
    words = {
        tab._copy_btn: ("Copy Log", "Copy the log as text, for Discord"),
        tab._export_btn: (
            "Export to file…",
            "Save the current log buffer to a .log file — useful when filing a bug report."),
        tab._autoscroll_cb: (
            "Auto-scroll",
            "Automatically scroll to the newest log entry as it arrives. Turn off to pin the view "
            "while inspecting older lines."),
        tab._technical_cb: ("Technical details", "Show which part of the code wrote each line"),
        tab._clear_btn: ("Clear", "Clear the on-screen log buffer."),
        tab._folder_btn: ("Open Logs Folder",
                          "Open the folder with your exported logs and crash reports"),
    }
    for widget, (text, tip) in words.items():
        assert (widget.text(), widget.toolTip()) == (text, tip)
    assert tab._search.placeholderText() == "Search the log"
    assert counts(tab) == ["All  0", "Warnings  0", "Errors  0"]


# -- the card -------------------------------------------------------------------

def test_the_card_says_whether_anything_went_wrong(tab, qapp):
    def card():
        return [label.text() for label in tab._card.findChildren(QLabel) if label.text()]

    assert card() == ["No problems"]
    dots = {tab._dot.styleSheet()}
    for entry, says in ((STARTED, "No problems"), (SHOPS, "Errors: 0, Warnings: 1"),
                        (FAILED, "Errors: 1, Warnings: 1"), (FAILED, "Errors: 2, Warnings: 1")):
        tab._append(entry)
        qapp.processEvents()
        assert card() == [says]
        dots.add(tab._dot.styleSheet())
    assert len(dots) == 3                       # green, amber, red
    tab._clear()
    assert card() == ["No problems"]


def test_the_lines_before_the_tab_are_its_first(qapp, tmp_profile, english_ui, caplog):
    caplog.set_level(logging.INFO)
    keep_early_log()
    logging.getLogger("src.main").info("Starting Smart Citizen v4.0.1")
    made = LogTab()
    try:
        logging.getLogger("src.main").info("Application window shown")
        entries = [entry for entry, _item in made._rows]
        assert [entry.message for entry in entries][:2] == [
            "Starting Smart Citizen v4.0.1", "Application window shown"]
    finally:
        made.remove_handler()


# -- the list -------------------------------------------------------------------

def test_a_row_says_when_where_and_what(filled):
    rows = [[item.text(column) for column in (WHEN, TAB, MESSAGE)] for _entry, item in filled._rows
            if not item.isHidden()]
    assert rows == [
        ["21:04:00", "Smart Citizen", "Starting Smart Citizen v4.0.1"],
        ["21:04:01", "String Editor", "Loaded 91358 entries from global"],
        ["21:04:02", "Overlay", "UEX shop data could not be fetched"],
        ["21:04:04", "Enhancements", "Enhancements generation failed"],
        ["21:04:05", "Smart Citizen", "Applied to game: global.ini"],
    ]


def test_the_rest_of_a_line_is_folded_under_it(filled):
    item = row_of(filled, FAILED.message)
    assert not item.isExpanded()
    assert [item.child(i).text(MESSAGE) for i in range(item.childCount())] == TRACE.splitlines()
    assert not item.child(0).flags() & Qt.ItemFlag.ItemIsSelectable      # picked with its line
    assert row_of(filled, LOADED.message).childCount() == 0


def test_what_opens_on_the_last_row_comes_into_view(filled, qapp):
    add_lines(filled, 40)
    filled._append(said("The newest one", FAILED))
    qapp.processEvents()
    item = row_of(filled, "The newest one")
    item.setExpanded(True)
    assert in_view(filled, item) and in_view(filled, item.child(item.childCount() - 1))
    # More than the list has room for: from the line itself on.
    filled._append(FAILED._replace(message="Long", details="\n".join("a line" for _ in range(90))))
    item = row_of(filled, "Long")
    item.setExpanded(True)
    assert in_view(filled, item) and in_view(filled, item.child(3))


def test_only_the_newest_lines_are_kept(tab, qapp):
    tab._append(FAILED)
    for i in range(MAX_ENTRIES + 3):
        tab._append(said(f"line {i}"))
    qapp.processEvents()
    assert tab._view.topLevelItemCount() == len(tab._rows) == MAX_ENTRIES
    assert tab._view.topLevelItem(0).text(MESSAGE) == "line 3"
    assert tab._status.text() == "No problems"                      # the error went with its line


def test_clear_empties_it(filled):
    filled._clear_btn.click()
    assert filled._view.topLevelItemCount() == 0 and not filled._rows
    assert counts(filled) == ["All  0", "Warnings  0", "Errors  0"]


def test_nothing_in_it_scrolls_sideways(filled, qapp):
    filled._append(said("Y" * 4000))
    qapp.processEvents()
    assert not filled._view.horizontalScrollBar().isVisible()


def test_a_line_that_is_cut_off_shows_in_full_when_pointed_at(filled, qapp, monkeypatch):
    long = "A <b>long</b> line " + "Y" * 4000
    filled._append(said(long))
    qapp.processEvents()
    told = []
    monkeypatch.setattr(QToolTip, "showText",
                        staticmethod(lambda at, text, *rest: told.append(text)))
    view = filled._view

    def point_at(message):
        index = view.indexFromItem(row_of(filled, message), MESSAGE)
        option = QStyleOptionViewItem()
        option.initFrom(view)
        option.rect = view.visualRect(index)
        event = QHelpEvent(QEvent.Type.ToolTip, option.rect.center(), QPoint(0, 0))
        assert view.itemDelegate().helpEvent(event, view, option, index)

    point_at(LOADED.message)
    assert told == []
    point_at(long)
    assert len(told) == 1 and "&lt;b&gt;long&lt;/b&gt;" in told[0] and "Y" * 4000 in told[0]


# -- what it shows --------------------------------------------------------------

def test_a_filter_hides_the_lines_already_there_and_loses_none(filled, qapp):
    """The level it replaced only ever changed what came next, and a line it
    kept out was gone for good."""
    everything = shown(filled)
    filled._filters[WARNING].click()
    assert shown(filled) == [SHOPS.message]
    filled._append(said("Logged meanwhile"))
    filled._append(said("Another warning", SHOPS))
    qapp.processEvents()
    assert shown(filled) == [SHOPS.message, "Another warning"]
    filled._filters[PLAIN].click()
    assert shown(filled) == everything + ["Logged meanwhile", "Another warning"]


@pytest.mark.parametrize("press", ["click", "toggle"])      # a screen reader's is a toggle
def test_warnings_and_errors_can_both_be_on(filled, press):
    buttons = {kind: getattr(button, press) for kind, button in filled._filters.items()}

    def lit():
        return [kind for kind, button in filled._filters.items() if button.isChecked()]

    assert lit() == [PLAIN]
    buttons[ERROR]()
    assert lit() == [ERROR] and shown(filled) == [FAILED.message]
    buttons[WARNING]()
    assert lit() == [WARNING, ERROR] and shown(filled) == [SHOPS.message, FAILED.message]
    buttons[PLAIN]()
    assert lit() == [PLAIN] and len(shown(filled)) == 5
    buttons[WARNING]()
    buttons[WARNING]()
    assert lit() == [PLAIN] and len(shown(filled)) == 5
    buttons[PLAIN]()
    assert lit() == [PLAIN]                      # All is never switched off by itself


def test_each_button_says_how_many_lines_it_stands_for(filled):
    assert counts(filled) == ["All  5", "Warnings  1", "Errors  1"]
    filled._filters[ERROR].click()
    filled._search.setText("no such line")
    assert counts(filled) == ["All  5", "Warnings  1", "Errors  1"]
    filled._append(FAILED._replace(level=logging.CRITICAL))
    filled._refresh()
    assert counts(filled) == ["All  6", "Warnings  1", "Errors  2"]


@pytest.mark.parametrize("typed, found", [
    ("ENTRIES from", [LOADED.message]),
    ("overlay", [SHOPS.message]),                # the tab it is about
    ("line 1295", [FAILED.message]),             # folded under it
    ("21:04:05", [APPLIED.message]),
    ("  loaded  ", [LOADED.message]),
    ("ini_parser", []),                          # nothing shows that
])
def test_the_search_looks_at_what_a_line_shows(filled, typed, found):
    filled._search.setText(typed)
    assert shown(filled) == found
    filled._search.clear()
    assert len(shown(filled)) == 5


def test_a_new_line_is_searched_too(filled):
    filled._search.setText("global")
    filled._append(said("Extracted global.ini"))
    filled._append(said("Something else"))
    assert shown(filled) == [LOADED.message, APPLIED.message, "Extracted global.ini"]


def test_technical_details_add_the_code_and_the_debug_lines(filled):
    view = filled._view
    assert view.isColumnHidden(CODE) and TIMED.message not in shown(filled)
    filled._technical_cb.click()
    assert not view.isColumnHidden(CODE)
    assert row_of(filled, TIMED.message).text(CODE) == "src.utils.perf"
    assert len(shown(filled)) == 6 and counts(filled)[0] == "All  6"
    filled._search.setText("ini_parser")
    assert shown(filled) == [LOADED.message]
    filled._technical_cb.click()
    assert view.isColumnHidden(CODE) and shown(filled) == []


# -- the end of the list --------------------------------------------------------

def test_it_follows_the_newest_line_while_auto_scroll_is_on(tab, qapp):
    bar = tab._view.verticalScrollBar()
    add_lines(tab, 60)
    assert bar.maximum() > 0 and bar.value() == bar.maximum()
    tab._autoscroll_cb.click()
    bar.setValue(3)
    add_lines(tab, 20)
    assert bar.value() == 3
    tab._autoscroll_cb.click()
    qapp.processEvents()
    assert bar.value() == bar.maximum()
    tab.resize(1100, 320)
    qapp.processEvents()
    assert bar.value() == bar.maximum()
    tab.hide()
    add_lines(tab, 20)
    tab.show()
    qapp.processEvents()
    assert bar.value() == bar.maximum()


def test_with_auto_scroll_off_a_full_log_keeps_its_place(tab, monkeypatch):
    """Each new line takes the oldest away, above what is being read."""
    def top():
        return tab._view.itemAt(5, 5).text(MESSAGE)

    monkeypatch.setattr(lt, "MAX_ENTRIES", 60)
    tab._append(FAILED)
    row_of(tab, FAILED.message).setExpanded(True)       # three rows more to leave with it
    tab._append(said("This one is folded", FAILED))
    add_lines(tab, 58)
    tab._autoscroll_cb.click()
    tab._view.verticalScrollBar().setValue(30)
    before = top()
    for number in (1, 8):
        add_lines(tab, number)
        assert len(tab._rows) == 60 and top() == before


def test_the_current_line_can_leave_a_full_log_without_a_jump(tab, monkeypatch):
    """The oldest is current once the list has the keyboard. The arrow keys
    still bring the line they go to into view."""
    monkeypatch.setattr(lt, "MAX_ENTRIES", 60)
    add_lines(tab, 60)
    tab._autoscroll_cb.click()
    tab._view.setCurrentItem(tab._rows[0][1])
    tab._view.verticalScrollBar().setValue(30)
    before = tab._view.itemAt(5, 5).text(MESSAGE)
    for _ in range(4):
        add_lines(tab, 1)
        assert tab._view.itemAt(5, 5).text(MESSAGE) == before
    QTest.keyClick(tab._view, Qt.Key.Key_Down)
    assert in_view(tab, tab._view.currentItem())


def test_a_hidden_line_that_leaves_moves_nothing(tab, monkeypatch):
    monkeypatch.setattr(lt, "MAX_ENTRIES", 80)
    for i in range(20):
        tab._append(said(f"hidden {i}"))
    add_lines(tab, 60)
    tab._search.setText("line")
    tab._autoscroll_cb.click()
    tab._view.verticalScrollBar().setValue(12)
    add_lines(tab, 5)
    assert tab._view.itemAt(5, 5).text(MESSAGE) == "line 12"


def test_a_place_scrolled_up_to_is_kept_until_a_new_line_comes(tab, qapp):
    add_lines(tab, 60)
    bar = tab._view.verticalScrollBar()
    bar.setValue(7)
    for move in (tab.hide, tab.show, lambda: tab.resize(1100, 560)):
        move()
        qapp.processEvents()
        assert bar.value() == 7
    add_lines(tab, 1)
    assert bar.value() == bar.maximum()


def test_a_picked_line_stays_in_view_past_a_filter(filled):
    """What led to an error is there to read once Errors is off again."""
    add_lines(filled, 60)
    bar, item = filled._view.verticalScrollBar(), row_of(filled, FAILED.message)
    filled._filters[ERROR].click()
    item.setSelected(True)
    filled._view.setCurrentItem(item)
    filled._filters[PLAIN].click()
    assert in_view(filled, item) and bar.value() < bar.maximum()
    filled._search.setText("smart citizen")           # hides it, so the newest of the rest
    QApplication.processEvents()
    assert item.isHidden() and bar.value() == bar.maximum() > 0
    filled._search.clear()
    assert in_view(filled, item)
    filled._view.clearSelection()
    filled._filters[WARNING].click()
    filled._filters[PLAIN].click()
    QApplication.processEvents()
    assert bar.value() == bar.maximum() > 0


def test_show_log_finds_its_error_past_a_newer_one_a_filter_and_a_search(filled):
    filled._append(said("The one in the box", FAILED))
    filled._append(said("A second one for the same failure", FAILED))
    add_lines(filled, 60)
    filled._filters[WARNING].click()
    filled._search.setText("shop")
    filled.show_error("The one in the box\nand its second line")
    bar, item = filled._view.verticalScrollBar(), row_of(filled, "The one in the box")
    assert filled._view.currentItem() is item and in_view(filled, item)
    assert filled._search.text() == "" and filled._filters[PLAIN].isChecked()
    bar.setValue(bar.maximum())
    filled.show_error("The one in the box")             # it is the one picked already
    assert in_view(filled, item)
    add_lines(filled, 1)
    assert bar.value() == bar.maximum()


def test_show_log_takes_the_newest_for_an_error_no_longer_there(filled):
    newest = said("The newest one", FAILED)
    filled._append(newest)
    filled.show_error("It left with the oldest lines")
    assert filled._view.currentItem() is row_of(filled, newest.message)


def test_show_log_keeps_a_filter_the_error_shows_through(filled):
    filled._filters[ERROR].click()
    filled.show_error(FAILED.message)
    assert filled._filters[ERROR].isChecked() and shown(filled) == [FAILED.message]


def test_show_log_with_no_error_left_changes_nothing(tab):
    tab._append(SHOPS)
    tab._search.setText("nothing like it")
    tab.show_error("It failed")
    assert tab._search.text() == "nothing like it"


# -- handing it on --------------------------------------------------------------

def test_copy_log_takes_all_of_it_whatever_shows(filled):
    filled._filters[ERROR].click()
    filled._search.setText("no such line")
    filled._copy_btn.click()
    text = QApplication.clipboard().text()
    assert text == "\n".join(entry_text(entry) for entry in LINES if entry is not TIMED)
    assert "OSError: no space" in text
    filled._technical_cb.click()
    filled._copy_btn.click()
    assert TIMED.message in QApplication.clipboard().text()


def test_copy_log_shows_a_tick_for_a_moment_and_moves_nothing(filled, qapp):
    button, width = filled._copy_btn, filled._copy_btn.width()
    assert button.icon().isNull()
    button.click()
    qapp.processEvents()
    assert not button.icon().isNull() and button.width() == width
    filled._copied_timer.setInterval(1)
    button.click()
    assert pump_until(lambda: button.icon().isNull())


def test_a_tab_that_is_gone_before_its_tick_breaks_nothing(qapp, tmp_profile, english_ui):
    """Its timer lives on. It used to call a lambda that Python had already
    taken apart, which ended the program with an access violation."""
    made = LogTab()
    made.remove_handler()
    made._copied_timer.setInterval(1)
    made._copy_btn.click()
    made.deleteLater()
    del made
    gc.collect()
    QTest.qWait(30)


def test_ctrl_c_takes_the_lines_picked(filled):
    def ctrl_c():
        QTest.keyClick(filled._view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        return QApplication.clipboard().text()

    QApplication.clipboard().setText("from before")
    filled.activateWindow()
    filled._view.setFocus()
    assert ctrl_c() == "from before"                                 # none picked
    for entry in (FAILED, LOADED):
        row_of(filled, entry.message).setSelected(True)
    assert ctrl_c() == f"{entry_text(LOADED)}\n{entry_text(FAILED)}"
    assert filled._view.contextMenuPolicy() == Qt.ContextMenuPolicy.ActionsContextMenu
    assert [action.text() for action in filled._view.actions()] == ["Copy"]


def test_a_picked_line_that_a_search_hides_is_not_copied(filled):
    filled._view.selectAll()
    filled._search.setText("global")
    filled._copy_lines.trigger()
    assert QApplication.clipboard().text() == f"{entry_text(LOADED)}\n{entry_text(APPLIED)}"


def test_export_writes_all_of_it(filled, tmp_path, monkeypatch):
    asked, target = [], tmp_path / "mine.log"
    monkeypatch.setattr(lt.QFileDialog, "getSaveFileName",
                        lambda *args: asked.append(args) or (str(target), ""))
    filled._filters[WARNING].click()
    filled._export_btn.click()
    written = target.read_text(encoding="utf-8")
    assert written == filled._log_text()
    assert LOADED.message in written and "OSError: no space" in written
    assert asked[0][1] == "Export log"
    assert Path(asked[0][2]).parent == AppSettings.get_logs_dir()


def test_an_export_that_fails_says_so(filled, tmp_path, monkeypatch):
    told = []
    monkeypatch.setattr(lt.QMessageBox, "critical", lambda *args: told.append(args[1]))
    for picked in (str(tmp_path), ""):               # a folder, then Cancel
        monkeypatch.setattr(lt.QFileDialog, "getSaveFileName", lambda *args: (picked, ""))
        filled._export_btn.click()
        assert told == ["Export failed"]


def test_open_logs_folder_opens_the_one_exports_go_to(filled, monkeypatch):
    opened, told = [], []
    monkeypatch.setattr(lt.QDesktopServices, "openUrl",
                        lambda url: opened.append(Path(url.toLocalFile())))
    monkeypatch.setattr(lt.QMessageBox, "critical", lambda *args: told.append(args[2]))
    filled._folder_btn.click()
    assert opened == [AppSettings.get_logs_dir()] and opened[0].is_dir()

    def refused():
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(AppSettings, "get_logs_dir", staticmethod(refused))
    filled._folder_btn.click()
    assert len(opened) == 1 and len(told) == 1 and "Access is denied" in told[0]


# -- where the lines come from --------------------------------------------------

def test_a_line_from_another_thread_arrives(tab, caplog):
    caplog.set_level(logging.INFO)
    logger = logging.getLogger("src.gui.workers")
    thread = threading.Thread(target=lambda: logger.error("Failed: %s", "why"))
    thread.start()
    thread.join()
    assert pump_until(lambda: "Failed: why" in shown(tab))


def test_a_line_that_cannot_be_worded_stops_nothing(tab, monkeypatch):
    monkeypatch.setattr(logging, "raiseExceptions", False)
    tab._handler.handle(
        logging.LogRecord("src.main", logging.INFO, "", 1, "%d lines", ("many",), None))
    assert shown(tab) == []


def test_it_hears_nothing_once_the_window_closed(tab, caplog):
    caplog.set_level(logging.INFO)
    tab.remove_handler()
    logging.getLogger("src.main").error("Too late")
    assert shown(tab) == []


# -- languages and themes -------------------------------------------------------

def test_a_language_switch_renames_the_tabs_in_the_list(filled):
    i18n.set_language("german")
    filled.retranslate_ui()
    names = [item.text(TAB) for _entry, item in filled._rows]
    assert (names[0], names[1], names[4]) == ("Smart Citizen", "String-Editor", "Erweiterungen")
    metrics = filled._view.fontMetrics()
    assert all(metrics.horizontalAdvance(name) < filled._view.columnWidth(TAB) for name in names)


def test_a_search_follows_the_tabs_names_through_a_switch(filled):
    filled._search.setText("string-editor")
    assert shown(filled) == []
    i18n.set_language("german")
    filled.retranslate_ui()
    assert shown(filled) == [LOADED.message]


def test_a_theme_swap_recolors_the_rows(filled, monkeypatch):
    """The theme's palette goes to the tab, not the app: apply_theme on the
    app draws every window the run has made again, and with the windows
    tests/gui_window.py keeps alive that ended the run on Windows with an
    access violation."""
    def colors():
        bad, plain = row_of(filled, FAILED.message), row_of(filled, LOADED.message)
        return (bad.foreground(TAB).color().name(), plain.foreground(TAB).color().name(),
                plain.foreground(WHEN).color().name(), filled._view.styleSheet())

    seen = []
    for theme in (THEME_SCLE, THEME_LIGHT):
        AppSettings.set_theme(theme)
        palette = _palette_for(theme)
        monkeypatch.setattr(QApplication, "palette", staticmethod(lambda *_args, p=palette: p))
        filled.setPalette(palette)
        filled.refresh_styles()
        seen.append(colors())
    assert all(dark != light for dark, light in zip(*seen))
    # Light text on the dark list, and the other way round.
    assert QColor(seen[1][2]).lightness() < 128 < QColor(seen[0][2]).lightness()


# -- in the window --------------------------------------------------------------

def test_the_window_hands_it_a_theme_swap_and_show_log(qapp, tmp_path, monkeypatch, english_ui):
    from src.gui.main_window import QMessageBox
    from tests.gui_window import build_main_window, retire_main_window
    window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        window.show()
        calls, tab = [], window.log_tab
        monkeypatch.setattr(tab, "refresh_styles", lambda: calls.append("styles"))
        window.refresh_action_buttons()
        assert calls == ["styles"]

        # An error near the top, on a tab that was never opened.
        tab._clear()
        for entry in LINES:
            tab._append(entry)
        tab._append(said("A second one for the same failure", FAILED))
        add_lines(tab, 90)
        assert window.tabs.currentWidget() is not tab
        monkeypatch.setattr(QMessageBox, "exec", lambda box: 0)
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: next(
            button for button in box.buttons() if button.text() == "Show Log"))
        window._show_error_dialog(FAILED.message, "")
        assert window.tabs.currentWidget() is tab
        picked = tab._view.currentItem()
        assert picked is row_of(tab, FAILED.message) and in_view(tab, picked)
    finally:
        retire_main_window(window)
