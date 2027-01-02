"""4.0.1: the order of the Advanced view's tabs, and About, FAQ and Legal in
the More menu.

The tabs run Overlay, Enhancements, Blueprint Tracker, ASOP (5.0.0), String
Editor, Config, Log, and a switch to Advanced opens the first. About, FAQ and Legal, tabs until
then, end the More menu and open as side panels, as Help does, one at a time.

The jumps to a tab (an error box's Show Log, and Config when no game folder is
set) leave Simple mode first. They used to pick the tab behind the Simple page,
where nothing showed it.

On one real MainWindow (tests/gui_window.py): the order, the tab each index
the window keeps names, and what the menu opens are properties of the whole
window. What a language switch does to the panels is in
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
    ("tabs.safe_citizen", "_safe_citizen_tab_index", lambda w: w.safe_citizen_tab),
    ("tabs.citizen_guard", "_citizen_guard_tab_index", lambda w: w.citizen_guard_tab),
    ("tabs.enhancements", "_enhancements_tab_index", lambda w: w.enhancements_tab),
    ("tabs.blueprint_tracker", "_blueprint_tracker_tab_index",
     lambda w: w.blueprint_tracker_tab),
    ("tabs.asop_order", "_asop_order_tab_index", lambda w: w.asop_order_tab),
    ("tabs.string_editor", "_strings_tab_index", lambda w: w.table),
    ("tabs.config", "_config_tab_index", lambda w: w.config_tab),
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
    them) names that page. About, FAQ and Legal are not among them."""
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
    assert {"overlay", "enhancements", "blueprint_tracker", "asop_order", "extract",
            "edit"} <= checked


# ── What a switch to Advanced opens ─────────────────────────────────────────

def test_advanced_opens_on_the_overlay_tab(window):
    """At a start in Advanced, and at every switch to it, whichever tab was
    open when it was left."""
    assert window.opened_on is window.overlay_tab
    for index in (window._strings_tab_index, window._log_tab_index):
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


# ── About, FAQ and Legal, from the More menu ────────────────────────────────

DOCUMENTS = {"about": "ABOUT.md", "faq": "FAQ.md", "legal": "LEGAL.md"}


def _choose(win, qapp, name):
    """Choose a document in the More menu."""
    win._document_actions[name].trigger()
    qapp.processEvents()


def _open_documents(win):
    return [name for name, dock in win._document_docks.items() if dock.isVisible()]


def test_the_documents_end_the_more_menu(window):
    *_, separator, whats_new, about, faq, legal = window.more_btn.menu().actions()
    assert separator.isSeparator()
    assert whats_new is window._action_whats_new
    assert whats_new.text() == tr("dialogs.whats_new_title")
    assert [a.text() for a in (about, faq, legal)] == [tr(f"tabs.{name}") for name in DOCUMENTS]
    assert list(window._document_actions.values()) == [about, faq, legal]


@pytest.mark.parametrize("name, doc", DOCUMENTS.items())
def test_a_documents_entry_opens_and_closes_its_panel(window, qapp, name, doc):
    """On the right, wide enough to read, with that document in it."""
    dock = window._document_docks[name]
    assert not dock.isVisible()  # closed until asked for

    _choose(window, qapp, name)
    assert dock.isVisible()
    assert dock.windowTitle() == tr(f"tabs.{name}")
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert dock.width() >= window._READABLE_DOCK_WIDTH
    browser = getattr(window, f"{name}_browser")
    assert dock.isAncestorOf(browser)
    # Its second heading: ABOUT.md's first gets the version added to it.
    headings = [line.lstrip("# ") for line in AppSettings.get_localized_doc_path(doc).read_text(
        encoding="utf-8").splitlines() if line.startswith("#")]
    assert headings[1] and headings[1] in browser.toPlainText()
    assert ("sc-community.png" in browser.toHtml()) == (name == "legal")

    _choose(window, qapp, name)
    assert not dock.isVisible()


def test_the_documents_take_turns_in_one_place(window, qapp):
    """As their tabs did. Stacked, three would leave each a third of the
    height. Help is the toolbar's own panel and stays beside them."""
    window.show_help()
    for name in DOCUMENTS:
        _choose(window, qapp, name)
        assert _open_documents(window) == [name]
    assert window.help_dock.isVisible()
    window.show_help()
    _choose(window, qapp, "legal")
    assert _open_documents(window) == []


def _heights(win, qapp, *docks):
    qapp.processEvents()
    assert all(dock.isVisible() for dock in docks)
    return [dock.height() for dock in docks]


@pytest.mark.parametrize("help_first", [True, False])
def test_help_and_a_document_share_the_height(qapp, tmp_path, monkeypatch, help_first):
    """Qt gave the second to open a sliver: Help 167 of 838 pixels. Heights
    the user then drags come back with the panel, as they did before."""
    win = build_main_window(tmp_path, monkeypatch, ADVANCED)
    monkeypatch.setattr(win, "_size_window_for_mode", lambda _mode: None)
    try:
        win.resize(1200, 900)
        win.show()
        help_dock, legal = win.help_dock, win._document_docks["legal"]
        opens = [win.show_help, lambda: win.show_document("legal")]
        for open_panel in opens if help_first else reversed(opens):
            open_panel()
            qapp.processEvents()
        low, high = sorted(_heights(win, qapp, help_dock, legal))
        assert low > .8 * high

        win.resizeDocks([help_dock, legal], [600, 250], Qt.Orientation.Vertical)
        dragged = _heights(win, qapp, help_dock, legal)
        assert dragged[0] > 1.5 * dragged[1]
        for open_panel in opens:
            open_panel()  # closed
            qapp.processEvents()
            open_panel()  # and open again
            assert _heights(win, qapp, help_dock, legal) == pytest.approx(dragged, abs=3)

        # The next document takes the last one's place as it was.
        for name in ("about", "faq", "legal"):
            win.show_document(name)
            assert _heights(win, qapp, help_dock,
                            win._document_docks[name]) == pytest.approx(dragged, abs=3)
    finally:
        retire_main_window(win)


def test_a_panel_opened_while_the_window_is_hidden_waits_for_it(window, qapp):
    """In the tray, say: nothing shows then, so there is nothing to share."""
    window.hide()
    window._document_docks["faq"].resize(400, 100)  # as short as one never opened
    window.show_document("faq")
    assert _open_documents(window) == []
    window.show()
    qapp.processEvents()
    assert _open_documents(window) == ["faq"]
    window.show_document("faq")


def test_a_document_pulled_out_of_the_window_is_left_alone(window, qapp):
    """It is in nobody's way there, and the user put it there."""
    _choose(window, qapp, "legal")
    legal = window._document_docks["legal"]
    legal.setFloating(True)
    qapp.processEvents()
    _choose(window, qapp, "faq")
    assert _open_documents(window) == ["faq", "legal"]
    _choose(window, qapp, "legal")  # its own entry closes it, and only it
    assert _open_documents(window) == ["faq"]
    _choose(window, qapp, "legal")  # and it opens where it was, beside FAQ
    assert _open_documents(window) == ["faq", "legal"] and legal.isFloating()
    _choose(window, qapp, "legal")
    _choose(window, qapp, "faq")
    legal.setFloating(False)
    assert _open_documents(window) == []


def test_the_saved_layout_covers_the_documents(window, qapp, monkeypatch):
    """Built with the window, as Help is, so a restart brings the open one
    back as it was left, and Reset Window Proportions closes it."""
    window.show_document("faq")
    left_open = window.saveState()
    window.show_document("faq")
    assert _open_documents(window) == []

    window.restoreState(left_open)  # as a restart does
    qapp.processEvents()
    assert _open_documents(window) == ["faq"]

    monkeypatch.setattr(main_window.QMessageBox, "question",
                        staticmethod(lambda *_args: QMessageBox.StandardButton.Yes))
    window._reset_window_proportions()
    assert _open_documents(window) == []


@pytest.mark.parametrize("name", DOCUMENTS)
def test_the_documents_close_with_the_tabs(window, monkeypatch, name):
    """Simple mode hides the More menu that opens and closes them, and their
    own tabs went away with the tabs. A start in Simple mode leaves them
    closed too, when the saved layout had one open in Advanced."""
    window.show_document(name)
    left_open = window.saveState()
    _leave_for_simple(window)
    assert _open_documents(window) == []

    monkeypatch.setattr(AppSettings, "get_window_state", staticmethod(lambda: left_open))
    window.restore_window_state()
    assert _open_documents(window) == []

    _switch_to_advanced(window)
    assert _open_documents(window) == []
    window.restore_window_state()
    assert _open_documents(window) == [name]  # as it was left, in Advanced
    window.show_document(name)


def test_simple_mode_fits_its_page_after_a_document(window, qapp):
    """The window shrinks to Simple mode's page straight after the panel
    closes, when the layout still counted the panel's width."""
    widths = []
    for document_open in (False, True):
        window.showNormal()  # Advanced opens maximized
        window.resize(1200, 800)
        qapp.processEvents()
        if document_open:
            _choose(window, qapp, "legal")
            assert _open_documents(window) == ["legal"]
        _leave_for_simple(window)
        qapp.processEvents()
        widths.append(window.width())
        _switch_to_advanced(window)
        qapp.processEvents()
    assert widths[0] < 1200
    assert widths[1] == widths[0]
