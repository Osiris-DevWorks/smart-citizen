"""4.0.1: the order of the Advanced view's tabs, and Legal in the More menu.

The tabs run Overlay, Enhancements, Blueprint Tracker, String Editor, Config,
About, FAQ, Log, and a switch to Advanced opens the first. Legal, a tab until
then, is the More menu's last entry and opens as a side panel, as Help does.

The jumps to a tab (an error box's Show Log, and Config when no game folder is
set) leave Simple mode first. They used to pick the tab behind the Simple page,
where nothing showed it.

On one real MainWindow (tests/gui_window.py): the order, the tab each index
the window keeps names, and what the menu opens are properties of the whole
window. What a language switch does to the Legal panel is in
test_language_switch_text.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.gui import main_window  # noqa: E402
from src.utils.i18n import tr  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.gui_window import build_main_window, retire_main_window  # noqa: E402

pytestmark = pytest.mark.unit

ADVANCED = AppSettings.UI_MODE_ADVANCED

# Each tab from left to right: its title, the index the window keeps for it
# and a widget only that tab holds.
TABS = (
    ("tabs.overlay", "_overlay_tab_index", lambda w: w.overlay_tab),
    ("tabs.enhancements", "_enhancements_tab_index", lambda w: w.enhancements_tab),
    ("tabs.blueprint_tracker", "_blueprint_tracker_tab_index",
     lambda w: w.blueprint_tracker_tab),
    ("tabs.string_editor", "_strings_tab_index", lambda w: w.table),
    ("tabs.config", "_config_tab_index", lambda w: w.config_tab),
    ("tabs.about", "_about_tab_index", lambda w: w.about_browser),
    ("tabs.faq", "_faq_tab_index", lambda w: w.faq_browser),
    ("tabs.log", "_log_tab_index", lambda w: w.log_tab),
)


@pytest.fixture(scope="module")
def window(qapp, tmp_path_factory):
    """One window started in Advanced, with the tab it opened on kept as
    ``opened_on`` (the tests below change tabs). MonkeyPatch.context(), as in
    test_tab_scrollbar_placement.py, so a failed construction still undoes
    the redirected settings."""
    with pytest.MonkeyPatch.context() as patch:
        win = build_main_window(tmp_path_factory.mktemp("tab_order"), patch, ADVANCED)
        win.show()
        qapp.processEvents()
        win.opened_on = win.tabs.currentWidget()
        yield win
        retire_main_window(win)


def _leave_for_simple(win):
    win._action_switch_to_simple.trigger()
    assert win.tabs.isHidden()


def _switch_to_advanced(win):
    win.simple_page.advanced_btn.click()
    assert not win.tabs.isHidden()


class _ErrorBox:
    """The error dialog's QMessageBox, answered with its first button, Show
    Log. Any other box a test meets is dismissed."""
    Icon = QMessageBox.Icon
    ButtonRole = QMessageBox.ButtonRole

    def __init__(self, *_args):
        self._buttons = []

    def addButton(self, *_args):
        self._buttons.append(object())
        return self._buttons[-1]

    def clickedButton(self):
        return self._buttons[0]

    def setIcon(self, *_args):
        pass

    setWindowTitle = setText = setDetailedText = exec = setIcon
    information = staticmethod(lambda *_args: None)


# ── The order ───────────────────────────────────────────────────────────────

def test_the_tabs_run_in_order(window):
    """Each title sits over its own page, and each index the window keeps
    (the language switch, the tour and the jumps to Config and Log go through
    them) names that page. Legal is not among them."""
    tabs = window.tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [tr(key) for key, _, _ in TABS]
    for position, (key, index, inside) in enumerate(TABS):
        page, widget = tabs.widget(position), inside(window)
        assert page is widget or page.isAncestorOf(widget), key
        assert getattr(window, index) == position, index


def test_each_tour_step_opens_the_tab_its_target_is_on(window):
    """The tour's steps switch tabs by those indexes. Each starts from the
    Log tab, which no step points at, so a step that switches nowhere fails."""
    tabs = window.tabs
    pages = [tabs.widget(i) for i in range(tabs.count())]
    checked = set()
    for step_id, wiring in window._tutorial_step_wiring().items():
        target = wiring["target"]()
        page = next((p for p in pages if target is not None and p.isAncestorOf(target)), None)
        if page is None:
            continue  # on the toolbar or the footer, or no target at all
        tabs.setCurrentIndex(window._log_tab_index)
        wiring["pre_action"]()
        assert tabs.currentWidget() is page, step_id
        checked.add(step_id)
    assert {"overlay", "enhancements", "blueprint_tracker", "extract", "edit"} <= checked


# ── What a switch to Advanced opens ─────────────────────────────────────────

def test_advanced_opens_on_the_overlay_tab(window):
    """At a start in Advanced, and at every switch to it, whichever tab was
    open when it was left."""
    assert window.opened_on is window.overlay_tab
    for index in (window._strings_tab_index, window._faq_tab_index):
        window.tabs.setCurrentIndex(index)
        _leave_for_simple(window)
        _switch_to_advanced(window)
        assert window.tabs.currentWidget() is window.overlay_tab


# ── The jumps to a tab ──────────────────────────────────────────────────────

@pytest.fixture
def show_log(window, monkeypatch):
    """Open the error box and click Show Log on it."""
    monkeypatch.setattr(main_window, "QMessageBox", _ErrorBox)

    def click():
        window._last_error_dialog_time = 0.0  # past the cooldown
        window._show_error_dialog("boom", "")
    return click


def test_show_log_in_simple_mode_shows_the_log(window, show_log):
    """It switches to Advanced, on the Log tab. The next switch to Advanced
    opens Overlay again."""
    _leave_for_simple(window)
    show_log()
    assert not window.tabs.isHidden()
    assert window.tabs.currentWidget() is window.log_tab
    assert AppSettings.get_ui_mode() == ADVANCED

    _leave_for_simple(window)
    _switch_to_advanced(window)
    assert window.tabs.currentWidget() is window.overlay_tab


def test_show_log_in_advanced_leaves_the_window_size_alone(window, show_log, monkeypatch):
    """The tabs already show, so nothing is switched: a switch to Advanced
    maximizes the window, also one the user made smaller."""
    sized = []
    monkeypatch.setattr(window, "_size_window_for_mode", sized.append)
    window.tabs.setCurrentIndex(window._config_tab_index)
    show_log()
    assert window.tabs.currentWidget() is window.log_tab
    assert sized == []


@pytest.mark.parametrize("mode", [AppSettings.UI_MODE_SIMPLE, ADVANCED])
@pytest.mark.parametrize("put_away", ["hide", "showMinimized"])
def test_show_log_brings_the_window_back(window, show_log, put_away, mode, qapp):
    """The window can be in the tray (Minimize to Tray) or on the taskbar
    when the error comes, and the box opens on its own."""
    if mode == AppSettings.UI_MODE_SIMPLE:
        _leave_for_simple(window)
    getattr(window, put_away)()
    qapp.processEvents()
    show_log()
    qapp.processEvents()
    assert window.isVisible() and not window.isMinimized()
    assert not window.tabs.isHidden()
    assert window.tabs.currentWidget() is window.log_tab


def test_show_log_never_brings_a_closing_window_back(window, show_log, monkeypatch):
    """Qt still delivers an error logged just before the window closed."""
    monkeypatch.setattr(window, "_close_committed", True)
    window.hide()
    try:
        show_log()
        assert not window.isVisible()
    finally:
        window.show()


@pytest.mark.parametrize("mode", [AppSettings.UI_MODE_SIMPLE, ADVANCED])
def test_show_log_on_an_error_at_the_start_opens_on_the_log(
        qapp, tmp_path, monkeypatch, slot_errors, mode):
    """The box opens while the window is still being built (here for a
    HELP.md that cannot be read), with no tray controller yet. The window
    then comes up on the Log tab, and not again at the next show."""
    find_doc = AppSettings.get_localized_doc_path

    def unreadable_help(name, *args):
        if name == "HELP.md":
            raise OSError("cannot be read")
        return find_doc(name, *args)

    monkeypatch.setattr(AppSettings, "get_localized_doc_path", staticmethod(unreadable_help))
    monkeypatch.setattr(main_window, "QMessageBox", _ErrorBox)
    win = build_main_window(tmp_path, monkeypatch, mode)
    try:
        assert not win.isVisible()  # main() shows it once it is built
        win.show()
        qapp.processEvents()
        assert not win.tabs.isHidden()
        assert win.tabs.currentWidget() is win.log_tab

        win.tabs.setCurrentIndex(win._config_tab_index)
        win.hide()
        win.show()
        assert win.tabs.currentWidget() is win.config_tab
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _startup_with_no_game_path(window, monkeypatch):
    monkeypatch.setattr(AppSettings, "get_sc_install_root", staticmethod(lambda: ""))
    assert not (AppSettings.get_cache_dir() / "base.ini").exists()
    window._on_startup_sync_finished()


def _settings_imported_with_no_install(window, monkeypatch):
    AppSettings.set_post_import_apply_pending(True)
    window._maybe_prompt_post_import_apply()
    assert not AppSettings.get_post_import_apply_pending()


def _simple_modes_apply(window, _monkeypatch):
    window._run_simple_apply()


@pytest.mark.parametrize("jump", [_startup_with_no_game_path,
                                  _settings_imported_with_no_install,
                                  _simple_modes_apply])
def test_a_missing_game_folder_opens_config_from_simple_mode(window, monkeypatch, jump):
    """Each box tells the user to set it on the Config tab, so each leaves
    them there."""
    monkeypatch.setattr(main_window, "QMessageBox", _ErrorBox)
    monkeypatch.setattr(AppSettings, "get_game_install_path", staticmethod(lambda: ""))
    _leave_for_simple(window)
    jump(window, monkeypatch)
    assert not window.tabs.isHidden()
    assert window.tabs.currentWidget() is window.config_tab


# ── Legal, from the More menu ───────────────────────────────────────────────

def test_legal_is_the_more_menus_last_entry(window):
    *_, separator, legal = window.more_btn.menu().actions()
    assert separator.isSeparator()
    assert legal is window._action_legal
    assert legal.text() == tr("tabs.legal")


def test_the_legal_entry_opens_and_closes_the_panel(window, qapp):
    """On the right, wide enough to read, with LEGAL.md and the Made by the
    Community badge in it."""
    dock = window.legal_dock
    assert not dock.isVisible()  # closed until asked for

    window._action_legal.trigger()
    qapp.processEvents()
    assert dock.isVisible()
    assert dock.windowTitle() == tr("tabs.legal")
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert dock.width() >= window._READABLE_DOCK_WIDTH
    heading = AppSettings.get_localized_doc_path("LEGAL.md").read_text(
        encoding="utf-8").splitlines()[0].lstrip("# ")
    assert heading and heading in window.legal_browser.toPlainText()
    assert "sc-community.png" in window.legal_browser.toHtml()

    window._action_legal.trigger()
    assert not dock.isVisible()


def test_the_saved_layout_covers_the_legal_panel(window, qapp, monkeypatch):
    """Built with the window, as Help is, so a restart brings the panel back
    as it was left, and Reset Window Proportions closes it."""
    window.show_legal()
    left_open = window.saveState()
    window.show_legal()
    assert not window.legal_dock.isVisible()

    window.restoreState(left_open)  # as a restart does
    qapp.processEvents()
    assert window.legal_dock.isVisible()

    monkeypatch.setattr(main_window.QMessageBox, "question",
                        staticmethod(lambda *_args: QMessageBox.StandardButton.Yes))
    window._reset_window_proportions()
    assert not window.legal_dock.isVisible()


def test_the_legal_panel_closes_with_the_tabs(window, monkeypatch):
    """Simple mode hides the More menu that opens and closes it, and the
    Legal tab went away with the tabs. A start in Simple mode leaves it
    closed too, when the saved layout had it open in Advanced."""
    window.show_legal()
    left_open = window.saveState()
    _leave_for_simple(window)
    assert not window.legal_dock.isVisible()

    monkeypatch.setattr(AppSettings, "get_window_state", staticmethod(lambda: left_open))
    window.restore_window_state()
    assert not window.legal_dock.isVisible()

    _switch_to_advanced(window)
    assert not window.legal_dock.isVisible()
    window.restore_window_state()
    assert window.legal_dock.isVisible()  # as it was left, in Advanced
    window.show_legal()


def test_simple_mode_fits_its_page_after_the_legal_panel(window, qapp):
    """The window shrinks to Simple mode's page straight after the panel
    closes, when the layout still counted the panel's width."""
    widths = []
    for legal_open in (False, True):
        window.showNormal()  # Advanced opens maximized
        window.resize(1200, 800)
        qapp.processEvents()
        if legal_open:
            window.show_legal()
            qapp.processEvents()
            assert window.legal_dock.isVisible()
        _leave_for_simple(window)
        qapp.processEvents()
        widths.append(window.width())
        _switch_to_advanced(window)
        qapp.processEvents()
    assert widths[0] < 1200
    assert widths[1] == widths[0]
