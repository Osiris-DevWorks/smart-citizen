"""The Config tab's layout (4.0.1): a card that says how the game files stand,
and two columns of boxes with a row for each setting and tool.

Nothing was taken away and nothing was reworded: every control of the old page
is on the new one, and the line on each row is a sentence of the tip that
control already had.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QImage, QPainter, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QCheckBox, QComboBox, QLineEdit, QPushButton, QScrollArea, QStyle,
    QToolTip, QWidget,
)

from src.gui import config_tab as config_tab_module, tab_pieces
from src.gui.config_tab import COLUMN_GAP, ConfigTab
from src.gui.tab_pieces import (
    BUSY, CARD_COLORS, GOOD, ICONS, MISSING, WAITING, RowPicker, icon_pixmap, shade,
    wrapped_tip,
)
from src.gui.theme import (
    THEME_DARK, THEME_LIGHT, THEME_ODW, THEME_SCLE, _app_stylesheet_for, _palette_for,
    get_title_color,
)
from src.utils import i18n
from src.utils.i18n import tr
from src.utils.json_settings import JsonSettings
from src.utils.settings import AppSettings
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parent.parent
REASON = "a job is running"
THEMES = (THEME_SCLE, THEME_LIGHT, THEME_DARK, THEME_ODW)
LANGUAGES = sorted(
    path.parent.name for path in REPO.glob("languages/*/ui.json")
    if "config" in json.loads(path.read_text(encoding="utf-8")))
# Each button and the signal or method it is for. The install check and the
# folder dialogs are methods of the tab, replaced by a note of the call.
SIGNALS = {
    "_import_btn": "import_ini_requested", "_reset_user_ini_btn": "reset_user_ini_requested",
    "_restore_user_ini_btn": "restore_user_ini_requested",
    "_check_updates_btn": "check_updates_requested", "_extract_btn": "p4k_extract_requested",
    "_export_settings_btn": "export_settings_requested",
    "_import_settings_btn": "import_settings_requested", "_preview_btn": "preview_starting",
}
CALLS = {
    "_game_browse_btn": "_browse_game_path", "_card_browse_btn": "_browse_game_path",
    "_dupe_check_btn": "_check_other_installs", "_card_check_btn": "_check_other_installs",
    "_map_lang_btn": "_open_language_source_dialog",
    "_clear_shader_cache_btn": "_clear_shader_cache",
    "_data_browse_btn": "_browse_data_dir", "_data_reset_btn": "_reset_data_dir",
    "_cache_browse_btn": "_browse_cache_dir", "_cache_reset_btn": "_reset_cache_dir",
    "_smart_sync_browse_btn": "_browse_smart_sync_folder",
    "_smart_sync_off_btn": "_turn_smart_sync_off",
}
DROP_DOWNS = ("theme_combo", "font_size_combo", "channel_combo", "language_combo")
TICKS = ("include_new_cb", "patch_reminder_cb", "minimize_to_tray_cb", "disable_tutorial_cb")
FOLDERS = ("game_path_input", "data_dir_input", "cache_dir_input", "smart_sync_input")


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """Settings and folders of this test's own, with LIVE and PTU installed."""
    monkeypatch.setattr(AppSettings, "_backend", JsonSettings(tmp_path / "config.json"))
    AppSettings.set_user_data_dir(tmp_path / "data")
    AppSettings.set_cache_dir(tmp_path / "cache")
    for channel in ("LIVE", "PTU"):
        (tmp_path / "sc" / channel).mkdir(parents=True)
        (tmp_path / "sc" / channel / "Data.p4k").write_bytes(b"x")
    AppSettings.set_sc_install_root(str(tmp_path / "sc"))
    monkeypatch.setattr(config_tab_module, "tray_available", lambda: True)
    i18n.set_language("english")
    yield tmp_path
    i18n.set_language("english")


_LIVE: list = []


@pytest.fixture
def make_tab(qapp, profile):
    def make(width=1400, height=900) -> ConfigTab:
        tab = ConfigTab()
        _LIVE.append(tab)
        if _THEMED:                           # the theme fixture's look, given to the tab
            _give_theme(tab, _THEMED[-1])
        tab.resize(width, height)
        tab.show()
        for _ in range(3):                    # what a part needs goes up a box at a time
            qapp.processEvents()
        return tab
    yield make
    for tab in _LIVE:
        tab.hide()


# The theme the theme fixture put the tabs in, while it is in use.
_THEMED: list = []


def _give_theme(tab, name) -> None:
    tab.setPalette(_palette_for(name))
    tab.setStyleSheet(_app_stylesheet_for(name))


@pytest.fixture
def theme(qapp, monkeypatch):
    """Puts the tabs in a theme, as a theme swap puts the app in one.

    The tabs get the palette and the style sheet, and QApplication.palette()
    gives that palette, rather than apply_theme on the app: that restyles the
    MainWindows tests/gui_window.py keeps alive too, and on Windows that ended
    the run with an access violation (#711, as test_log_tab's)."""
    def use(name):
        AppSettings.set_theme(name)
        palette = _palette_for(name)
        monkeypatch.setattr(QApplication, "palette", staticmethod(lambda *_a: palette))
        _THEMED.append(name)
        for tab in _LIVE:
            _give_theme(tab, name)
    yield use
    _THEMED.clear()


def _content(tab) -> QWidget:
    return tab.findChild(QScrollArea).widget()


def _texts(language: str) -> dict:
    """The language's own Config texts, the Features box's among them, English
    where it has none."""
    ui = json.loads((REPO / "languages" / language / "ui.json").read_text(encoding="utf-8"))
    return {(key if part == "config" else f"{part}.{key}"): entry["ht"] or entry["at"]
            for part in ("config", "features") for key, entry in ui[part].items()
            if isinstance(entry, dict)}


def _base_ini(profile, age: float = 0) -> None:
    """A base.ini, *age* seconds older than Data.p4k."""
    path = AppSettings.get_cache_dir() / "base.ini"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("a=b\n", encoding="utf-8")
    stamp = (profile / "sc" / "LIVE" / "Data.p4k").stat().st_mtime - age
    os.utime(path, (stamp + 1, stamp + 1))


# -- nothing is lost ----------------------------------------------------------

def test_every_control_is_on_the_page_once(make_tab):
    content = _content(make_tab())
    for kind, names, spares in (
            (QPushButton, {*SIGNALS, *CALLS}, 0), (QComboBox, DROP_DOWNS, 0),
            (QCheckBox, TICKS, 0), (QLineEdit, FOLDERS, 0)):
        tab = _LIVE[-1]
        # The Features box's ticks (5.0.0) are kept by feature name.
        features = tab.features_box.ticks.values() if kind is QCheckBox else ()
        assert {id(w) for w in content.findChildren(kind)} == {
            *(id(getattr(tab, name)) for name in names), *map(id, features)}, kind.__name__


def test_what_shows_is_all_but_the_way_to_a_missing_game(make_tab):
    tab = make_tab()
    hidden = [name for name in (*SIGNALS, *CALLS, *DROP_DOWNS, *TICKS, *FOLDERS)
              if not getattr(tab, name).isVisible()]
    assert sorted(hidden) == ["_card_browse_btn", "_card_check_btn"]


@pytest.mark.parametrize("button, signal", SIGNALS.items())
def test_a_button_asks_for_what_it_says(make_tab, monkeypatch, button, signal):
    monkeypatch.setattr(ConfigTab, "preview_merge", lambda self: None)
    tab, heard = make_tab(), []
    getattr(tab, signal).connect(lambda: heard.append(signal))
    getattr(tab, button).click()
    assert heard == [signal]


@pytest.mark.parametrize("button, call", CALLS.items())
def test_a_button_does_what_it_says(profile, qapp, monkeypatch, button, call):
    """The card's two buttons do what the same buttons on the rows do."""
    AppSettings.set_smart_sync_folder(str(profile))      # or Turn Off has nothing to turn off
    heard = []
    monkeypatch.setattr(ConfigTab, call, lambda self, **how: heard.append((call, how)))
    tab = ConfigTab()
    _LIVE.append(tab)
    getattr(tab, button).click()
    assert heard == [(call, {"deep": False} if call == "_check_other_installs" else {})]


# -- nothing is reworded ------------------------------------------------------

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_rows_line_is_a_sentence_of_its_own_tip(language):
    texts = _texts(language)
    lines = [key for key in texts if key.endswith("_about") and key != "include_new_about"
             and not key.startswith("features.")]   # their rows' lines are their tips
    assert len(lines) == 14
    for key in lines:
        name = key.removesuffix("_about")
        whole = texts["smart_sync_desc" if name == "smart_sync" else f"{name}_tooltip"]
        assert texts[key].strip() and texts[key] in whole, key


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_the_discovered_items_have_a_short_line_of_their_own(make_tab, language):
    """Their tip is one long sentence, which took two lines even in a full
    size window, so the user picked a short line for the row ("lets shorten
    the text here so it doesn't require two lines"). The tip keeps it all."""
    i18n.set_language(language)
    tab, texts = make_tab(), _texts(language)
    line, tip = tab._abouts["include_new"].text(), texts["include_new_tooltip"]
    if language == "english":
        assert line == "When checked, items marked 'New' are added to global.ini."
    status = json.loads((REPO / "languages" / language / "ui.json").read_text(
        encoding="utf-8"))["strings_tab"]["status_new"]
    assert (status["ht"] or status["at"]) in line         # as the String Editor shows it
    assert "global.ini" in line and len(line) < len(tip) * .7 and "DataForge" in tip
    for part in (tab._include_new_label, tab._abouts["include_new"], tab.include_new_cb):
        assert part.toolTip() == wrapped_tip(tip)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_newer_game_is_said_as_the_startup_question_says_it(language):
    question = json.loads((REPO / "languages" / language / "ui.json").read_text(
        encoding="utf-8"))["extract"]["p4k_prompt_p4k_newer"]
    assert (question["ht"] or question["at"]).split("\n")[0] == _texts(language)["p4k_status_newer"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_extract_claims_only_the_games_text(language):
    """Its tip, Help (three places), About, the README (twice) and the tour
    said it also unpacks the DataForge data, for the enhancements. Generate
    Enhancements does that."""
    ui = json.loads((REPO / "languages" / language / "ui.json").read_text(encoding="utf-8"))
    texts = _texts(language)

    def naming_it(paper: Path) -> list:
        """The lines of a document that name the button."""
        return [line for line in paper.read_text(encoding="utf-8").splitlines()
                if f"**{texts['extract_btn']}**" in line]

    folder = REPO / "docs" if language == "english" else REPO / "languages" / language
    helped, about = naming_it(folder / "HELP.md"), naming_it(folder / "ABOUT.md")
    readme = naming_it(REPO / "README.md") if language == "english" else []
    assert len(helped) >= 7 and len(about) >= 1 and len(readme) == 2 * (language == "english")
    listed = [line for line in helped
              if line.startswith("- **")
              and texts["base_localization_label"].casefold() in line[:60].casefold()]
    assert len(listed) == 1
    if language == "english":
        steps = json.loads((REPO / "assets" / "tutorial.json").read_text(encoding="utf-8"))
        tour = next(s for s in steps["steps"] if s["id"] == "cfg_p4k_extraction")["description"]
    else:
        leaf = ui["tutorial"]["cfg_p4k_extraction"]["description"]
        tour = leaf["ht"] or leaf["at"]
    for text in (texts["extract_tooltip"], tour, *helped, *about, *readme):
        assert "DataForge" not in text
    # The start of this language's word for the enhancements, whatever its ending.
    leaf = ui["tabs"]["enhancements"]
    enhancements = (leaf["ht"] or leaf["at"]).casefold()[:7]
    for text in (texts["extract_tooltip"], helped[0], listed[0], tour):
        assert enhancements not in text.casefold()
    assert "base.ini" in texts["extract_tooltip"] and "Data.p4k" in tour


def test_the_boxes_keep_their_names(make_tab):
    tab = make_tab()
    assert [box.title() for box in tab._boxes()] == [
        "Features", "Star Citizen", "Tools", "Star Citizen Tools", "Appearance", "Settings Backup",
        "Smart Sync", "Smart Citizen Data"]
    assert tab._p4k_title_label.text() == "Base Localization (P4K Extraction)"


def test_each_paragraph_is_its_boxs_tip(make_tab):
    tab = make_tab()
    for box, key in ((tab._p4k_group, "p4k_desc"), (tab._loc_group, "installation_desc"),
                     (tab._tools_group, "tools_desc"), (tab._backup_group, "backup_desc"),
                     (tab._smart_sync_group, "smart_sync_desc"), (tab._data_group, "data_desc")):
        assert box.toolTip() == wrapped_tip(tr(f"config.{key}"))
    assert tab._sc_tools_desc_label.text() == tr("config.sc_tools_desc")


def _on_a_screen(monkeypatch, width):
    """The tips as they are made for a screen *width* px wide."""
    screen = None if width is None else SimpleNamespace(
        availableGeometry=lambda: QRect(0, 0, width, 900))
    monkeypatch.setattr(tab_pieces.QGuiApplication, "primaryScreen", staticmethod(lambda: screen))


def _tip_widths(tip) -> list:
    """How wide each line of a tip is."""
    metrics = QFontMetrics(QToolTip.font())
    return [metrics.horizontalAdvance(line) for line in tip.split("\n")]


@pytest.mark.parametrize("screen, widest", [
    (2560, 1000), (1920, 1000), (1280, 960), (1024, 768), (None, 1000)])
def test_a_tip_is_one_long_line_while_that_fits(qapp, monkeypatch, screen, widest):
    """The user's words: "can we change the mouse over boxes so they aren't so
    small? no need to wrap text into a small box"."""
    _on_a_screen(monkeypatch, screen)
    words, n = "word " * 400, 1
    while _tip_widths(words[:5 * n - 1])[0] <= widest:
        n += 1
    fits, too_long = words[:5 * n - 6], words[:5 * n - 1]
    assert wrapped_tip(fits) == fits
    assert wrapped_tip(too_long) == fits + "\nword"
    # As many lines as it takes, each as full as it goes.
    lines = wrapped_tip(words.strip()).split("\n")
    assert len(lines) > 3 and set(lines[:-1]) == {fits} and len(lines[-1]) <= len(fits)


def test_a_tip_keeps_its_own_lines_and_says_exactly_its_text(qapp, monkeypatch):
    _on_a_screen(monkeypatch, 1920)
    for text in ("", "a < b & c", "one\n\ntwo", "{base}\\<channel>\\cache", "\U0001f680 up"):
        assert wrapped_tip(text) == text
    # Letters Qt counts as two, and a language with no spaces to break at.
    for text in ("\U0001f680 rocket " * 60, "提取完成后字符串会自动加载到表格中。" * 20):
        tip = wrapped_tip(text)
        assert "\n" in tip and max(_tip_widths(tip)) <= 1000
        assert "".join(tip.split()) == "".join(text.split())


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_every_tip_is_as_wide_as_its_text_needs(make_tab, monkeypatch, language):
    _on_a_screen(monkeypatch, 1920)
    i18n.set_language(language)
    tips = {w.toolTip() for w in _content(make_tab()).findChildren(QWidget) if w.toolTip()}
    assert len(tips) > 25
    texts = {"".join(text.split()): text for text in _texts(language).values()}
    for tip in tips:
        assert not Qt.mightBeRichText(tip), tip         # or Qt folds it into a small box
        assert max(_tip_widths(tip)) <= 1000, tip
        lines, text = tip.split("\n"), texts["".join(tip.split())]
        assert (len(lines) == 1) is (_tip_widths(text)[0] <= 1000), tip
        for line, following in zip(lines, lines[1:]):
            assert _tip_widths(f"{line} {following.split(' ')[0]}")[0] > 1000, tip


def test_a_tip_shows_as_wide_as_it_is_made(make_tab, qapp):
    """The box in the user's picture was a third of this width and six lines."""
    tab = make_tab()
    tab.activateWindow()
    tip = tab._p4k_group.toolTip()
    QToolTip.showText(tab.mapToGlobal(QPoint(5, 5)), tip, tab)
    QTest.qWait(30)
    box = next(w for w in qapp.topLevelWidgets()
               if w.metaObject().className() == "QTipLabel" and w.isVisible())
    assert 0 <= box.width() - max(_tip_widths(tip)) < 20
    QToolTip.hideText()


# -- the card -----------------------------------------------------------------

def _card(tab) -> tuple:
    """What the card says and offers."""
    shown = [label.text() for label in (tab._p4k_status_label, tab._job_lock_label)
             if not label.isHidden()]
    buttons = [name for name in ("_card_check_btn", "_card_browse_btn", "_extract_btn")
               if not getattr(tab, name).isHidden()]
    return tab._p4k_group.look(), shown, buttons


def test_the_card_while_everything_is_there(make_tab, profile):
    _base_ini(profile)
    look, (says,), buttons = _card(make_tab())
    assert (look, buttons) == (GOOD, ["_extract_btn"])
    assert says.startswith("Data.p4k found  |  base.ini last updated: ")


def test_the_card_before_the_first_extraction(make_tab):
    look, says, buttons = _card(make_tab())
    assert (look, buttons) == (WAITING, ["_extract_btn"])
    assert says == ["Data.p4k found  |  base.ini not yet extracted"]


def test_the_card_after_a_game_patch(make_tab, profile):
    _base_ini(profile, age=3600)
    look, says, buttons = _card(make_tab())
    assert (look, buttons) == (WAITING, ["_extract_btn"])
    assert says == ["Data.p4k is newer than your cached base.ini."]


def test_the_card_with_no_game_offers_the_way_to_one(make_tab, profile):
    AppSettings.set_active_channel("PTU")
    (profile / "sc" / "PTU" / "Data.p4k").unlink()
    look, (says,), buttons = _card(make_tab())
    assert (look, buttons) == (MISSING, ["_card_check_btn", "_card_browse_btn"])
    assert says.startswith("Data.p4k not found at: ") and says.endswith("Data.p4k")


def test_the_card_says_why_things_are_locked(make_tab, profile):
    _base_ini(profile)
    tab = make_tab()
    tab.set_data_locations_locked(True, REASON)
    assert _card(tab) == (BUSY, [REASON], ["_extract_btn"])
    assert not tab._extract_btn.isEnabled()
    tab.set_data_locations_locked(False)
    assert _card(tab)[0] == GOOD
    assert tab._extract_btn.isEnabled()


def test_the_extract_button_is_lit_only_while_it_is_next(make_tab, profile):
    tab = make_tab()
    lit = tab._extract_btn.styleSheet()
    _base_ini(profile)
    tab._refresh_p4k_status()
    assert tab._extract_btn.styleSheet() != lit
    assert "background-color" in lit and "background-color" not in tab._extract_btn.styleSheet()


@pytest.mark.parametrize("name", THEMES)
def test_the_card_keeps_its_themes_colors_as_it_changes(make_tab, theme, name):
    """A card with a tint gave that tint as the window's color, so from its
    second look on a dark theme was read as a light one."""
    theme(name)
    tab = make_tab()
    for look in (WAITING, GOOD, MISSING, BUSY, WAITING):
        tab._p4k_group.set_look(look)
        wanted = shade(CARD_COLORS[look], QApplication.palette())
        assert wanted == CARD_COLORS[look][name == THEME_LIGHT]
        assert QColor(wanted).name() in tab._p4k_group._dot.styleSheet()


# -- the rows -----------------------------------------------------------------

@pytest.mark.parametrize("name", DROP_DOWNS)
def test_the_wheel_scrolls_past_a_drop_down(make_tab, name):
    """It switched the channel to PTU and the language to French with nothing
    but the page scrolling under the pointer."""
    tab = make_tab()
    combo = getattr(tab, name)
    tab.setFocus()
    assert combo.count() > 1
    before = combo.currentIndex()
    for turn in (-120, 120):
        event = QWheelEvent(
            QPointF(5, 5), QPointF(combo.mapToGlobal(QPoint(5, 5))), QPoint(0, 0),
            QPoint(0, turn), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(combo, event)
        assert combo.currentIndex() == before
        assert not event.isAccepted()


@pytest.mark.parametrize("box, name, about", [
    ("include_new_cb", "_include_new_label", "include_new"),
    ("patch_reminder_cb", "_patch_reminder_label", "patch_reminder"),
    ("minimize_to_tray_cb", "_tray_label", "minimize_to_tray"),
    ("disable_tutorial_cb", "_tutorial_label", "disable_tutorial")])
def test_a_tick_boxs_words_tick_it(make_tab, box, name, about):
    tab = make_tab()
    tick, label = getattr(tab, box), getattr(tab, name)
    line = tab._abouts[about]
    assert tick.text() == label.text() != ""              # the name a screen reader says
    tip = wrapped_tip(_texts("english")[f"{about}_tooltip"])
    assert {part.toolTip() for part in (label, line, tick)} == {tip}
    for part in (label, line, tick):
        before = tick.isChecked()
        QTest.mouseClick(part, Qt.MouseButton.LeftButton)
        assert tick.isChecked() is not before, part
        QTest.mouseClick(part, Qt.MouseButton.RightButton)
        assert tick.isChecked() is not before, part


def test_the_whole_tick_box_takes_a_click(make_tab):
    """Qt asks where the name it thinks it drew is, and so let a third of the
    box's own pixels go."""
    tick = make_tab().include_new_cb
    right, bottom = tick.width() - 1, tick.height() - 1
    for x, y in ((0, 0), (right, 0), (0, bottom), (right, bottom)):
        before = tick.isChecked()
        QTest.mouseClick(tick, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
        assert tick.isChecked() is not before, (x, y)


def test_a_greyed_out_tick_boxs_words_do_nothing(make_tab, monkeypatch):
    monkeypatch.setattr(config_tab_module, "tray_available", lambda: False)
    tab = make_tab()
    for part in (tab._tray_label, tab._abouts["minimize_to_tray"], tab.minimize_to_tray_cb):
        assert not part.isEnabled()
        QTest.mouseClick(part, Qt.MouseButton.LeftButton)
    assert not tab.minimize_to_tray_cb.isChecked()


def test_the_ticks_save_what_they_say(make_tab):
    tab = make_tab()
    for box, saved in (("include_new_cb", AppSettings.get_include_new_lines),
                       ("patch_reminder_cb", AppSettings.get_patch_reminder),
                       ("minimize_to_tray_cb", AppSettings.get_minimize_to_tray),
                       ("disable_tutorial_cb", AppSettings.get_tutorial_disabled)):
        for _ in range(2):
            getattr(tab, box).click()
            assert saved() is getattr(tab, box).isChecked()


def test_reset_is_greyed_out_for_a_default_folder(make_tab, profile):
    tab = make_tab()
    assert tab._data_reset_btn.isEnabled() and tab._cache_reset_btn.isEnabled()
    AppSettings.set_user_data_dir(None)
    AppSettings.set_cache_dir(None)
    tab._refresh_locked_controls()
    assert not tab._data_reset_btn.isEnabled() and not tab._cache_reset_btn.isEnabled()
    tab.set_data_locations_locked(True, REASON)
    tab.set_data_locations_locked(False)
    assert not tab._data_reset_btn.isEnabled() and not tab._cache_reset_btn.isEnabled()


@pytest.fixture
def defaults(profile, monkeypatch):
    """The folders a Reset leads to, in this test's own folder: (data, cache)."""
    monkeypatch.setattr(AppSettings, "_resolve_docs_base", staticmethod(lambda: profile / "docs"))
    monkeypatch.setenv("LOCALAPPDATA", str(profile / "local"))
    return profile / "docs" / "Smart Citizen", profile / "local" / "Smart Citizen"


def test_reset_is_greyed_out_for_a_default_folder_saved_as_a_choice(make_tab, defaults):
    """A click into the box and out again saves the folder it shows, and Reset
    then lit up with the next job, did nothing and stayed lit."""
    AppSettings.set_user_data_dir(None)
    AppSettings.set_cache_dir(str(defaults[1]).upper())
    tab = make_tab()
    tab.data_dir_input.editingFinished.emit()
    assert Path(AppSettings.get_user_data_dir_override()) == defaults[0].resolve()
    for _ in range(2):
        assert not tab._data_reset_btn.isEnabled() and not tab._cache_reset_btn.isEnabled()
        tab.set_data_locations_locked(True, REASON)
        tab.set_data_locations_locked(False)


def test_a_reset_clears_a_folder_on_a_drive_that_is_gone(make_tab, defaults):
    """The app already uses the default folder then, and Reset is how to stop
    it looking for the other one at every start."""
    AppSettings.settings().setValue(AppSettings.USER_DATA_DIR, "Q:\\gone\\Smart Citizen")
    tab = make_tab()
    assert Path(tab.data_dir_input.text()) == defaults[0]
    assert tab._data_reset_btn.isEnabled()
    tab._data_reset_btn.click()
    assert AppSettings.get_user_data_dir_override() == ""
    assert not tab._data_reset_btn.isEnabled()


def test_a_default_folder_out_of_reach_is_compared_by_name(make_tab, monkeypatch):
    """Documents can be on a share that is offline, which may be why the data
    folder was moved. Any look at it can take seconds or fail."""
    class Offline(type(Path())):
        def _no(self, *_args, **_kwargs):
            raise OSError(1231, "The network location cannot be reached")
        resolve = exists = stat = is_dir = absolute = _no

    share = Offline("//server/home/Documents/Smart Citizen")
    monkeypatch.setattr(AppSettings, "get_default_user_data_dir", staticmethod(lambda: share))
    tab = make_tab()
    assert tab._data_reset_btn.isEnabled()
    AppSettings.settings().setValue(AppSettings.USER_DATA_DIR, str(share).upper())
    tab._refresh_folder_controls()
    assert not tab._data_reset_btn.isEnabled()


def test_the_default_data_folder_is_the_one_used_while_nothing_is_saved(defaults):
    AppSettings.set_user_data_dir(None)
    assert AppSettings.get_default_user_data_dir() == defaults[0]
    assert not defaults[0].exists()                               # named, not made
    assert AppSettings.get_user_data_dir() == defaults[0]


@pytest.fixture
def portable(profile, monkeypatch):
    """This copy is a portable, with its data folder beside the program."""
    from src.utils import build_mode
    monkeypatch.setattr(AppSettings, "_portable_data_dir",
                        staticmethod(lambda: profile / "program" / "data"))
    monkeypatch.setattr(build_mode, "IS_PORTABLE", True)
    return profile / "program" / "data"


def test_a_portables_data_folder_is_greyed_out_and_says_why(make_tab, portable):
    tab = make_tab()
    assert Path(tab.data_dir_input.text()) == portable == AppSettings.get_default_user_data_dir()
    row = (tab.data_dir_input, tab._data_browse_btn, tab._data_reset_btn)
    for _ in range(2):
        assert not any(control.isEnabled() for control in row)
        tab.set_data_locations_locked(True, REASON)
        tab.set_data_locations_locked(False)
    for part in (tab._app_data_label, *row):
        assert part.toolTip() == wrapped_tip(
            "The portable version keeps its data next to the program.")
    assert tab.cache_dir_input.isEnabled() and tab._cache_browse_btn.isEnabled()
    assert "portable" not in tab.cache_dir_input.toolTip()


def test_a_portables_data_folder_stays_where_it_is(make_tab, portable, profile):
    """Also for the startup OneDrive warning's Move, which does not go through
    the greyed out box."""
    tab, heard = make_tab(), []
    tab.data_dir_changed.connect(heard.append)
    before = AppSettings.get_user_data_dir_override()
    tab.change_data_dir_to(str(profile / "picked"))
    assert Path(tab.data_dir_input.text()) == portable
    assert AppSettings.get_user_data_dir_override() == before
    assert not (profile / "picked").exists() and heard == []


def test_an_installed_copys_data_folder_can_move(make_tab, profile, monkeypatch):
    monkeypatch.setattr(ConfigTab, "_maybe_migrate_data", lambda self, old, new: None)
    tab, heard = make_tab(), []
    for part, tip in ((tab.data_dir_input, "data_dir_tooltip"),
                      (tab._data_browse_btn, "browse_data_tooltip"),
                      (tab._data_reset_btn, "reset_data_tooltip")):
        assert part.toolTip() == wrapped_tip(i18n.tr(f"config.{tip}"))
    tab.data_dir_changed.connect(heard.append)
    tab.change_data_dir_to(str(profile / "picked"))
    assert AppSettings.get_user_data_dir() == (profile / "picked").resolve()
    assert heard == [str((profile / "picked").resolve())]


def test_a_reset_greys_itself_out_and_a_new_folder_lights_it(make_tab, profile, monkeypatch):
    monkeypatch.setattr(AppSettings, "get_default_dataforge_cache_base",
                        staticmethod(lambda: profile / "default"))
    monkeypatch.setenv("LOCALAPPDATA", str(profile / "local"))
    tab = make_tab()
    tab._cache_reset_btn.click()
    assert not tab._cache_reset_btn.isEnabled()
    tab.cache_dir_input.setText(str(profile / "elsewhere"))
    tab._save_cache_dir()
    assert tab._cache_reset_btn.isEnabled()


def test_the_channel_line_warns_about_one_that_is_not_installed(make_tab, profile):
    tab = make_tab()
    assert tab._channel_hint_label.text() == (
        "Star Citizen channel to read Data.p4k from and write global.ini to.")
    plain = tab._channel_hint_label.styleSheet()
    AppSettings.set_active_channel("EPTU")
    tab._populate_channel_combo()
    assert "EPTU isn't installed" in tab._channel_hint_label.text()
    assert "color" in tab._channel_hint_label.styleSheet() and "color" not in plain
    AppSettings.set_active_channel("LIVE")
    tab._populate_channel_combo()
    assert tab._channel_hint_label.styleSheet() == plain


def test_smart_sync_always_says_what_it_is_for(make_tab, profile):
    """On a line of its own over how the last sync went (the user, 2026-12-24)."""
    tab = make_tab()
    about = "Sync your Owned blueprints, edits and settings across your PCs."
    assert tab._smart_sync_about_label.text() == about
    assert tab._smart_sync_status_label.text() == "Smart Sync is off."
    AppSettings.set_smart_sync_folder(str(profile))
    tab.set_smart_sync_status("ok", time="18:02", count=1)
    assert tab._smart_sync_about_label.text() == about
    assert tab._smart_sync_status_label.text() == (
        "Last synced at 18:02. Other PCs in this folder: 1.")


def test_a_folder_or_list_is_named_by_its_label(make_tab):
    """For a screen reader, which finds a control's name through its label."""
    tab = make_tab()
    for label, control in ((tab._install_label, tab.game_path_input),
                           (tab._channel_label, tab.channel_combo),
                           (tab._language_label, tab.language_combo),
                           (tab._theme_label, tab.theme_combo),
                           (tab._font_size_label, tab.font_size_combo),
                           (tab._app_data_label, tab.data_dir_input),
                           (tab._cache_label, tab.cache_dir_input)):
        assert label.buddy() is control


# -- what can be seen ---------------------------------------------------------

def _drawn(widget) -> QImage:
    """The widget as it shows on the page."""
    image = QImage(widget.size(), QImage.Format.Format_RGB32)
    image.fill(QApplication.palette().window().color())
    painter = QPainter(image)
    widget.render(painter, QPoint(0, 0), flags=QWidget.RenderFlag.DrawChildren)
    painter.end()
    return image


def _contrast(a: QColor, b: QColor) -> float:
    """How far apart two colors are, by the WCAG rule (1 is the same)."""
    def light(color):
        return sum(weight * (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4)
                   for weight, c in zip((.2126, .7152, .0722),
                                        (color.redF(), color.greenF(), color.blueF())))
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + .05) / (low + .05)


def _text_starts_at(widget) -> int:
    """The first column of the widget its text changes."""
    with_text = _drawn(widget)
    if isinstance(widget, QComboBox):
        widget.setItemText(widget.currentIndex(), "")
    else:
        widget.setText("")
    without = _drawn(widget)
    return next(x for x in range(with_text.width())
                if any(with_text.pixel(x, y) != without.pixel(x, y)
                       for y in range(with_text.height())))


# The buttons and drop-downs of one size: the big ones of each column, and the
# small ones beside a folder box.
FIRST = ("_dupe_check_btn", "channel_combo", "language_combo", "_import_btn",
         "_restore_user_ini_btn", "_reset_user_ini_btn", "_preview_btn", "_check_updates_btn",
         "_clear_shader_cache_btn")
SECOND = ("theme_combo", "font_size_combo", "_export_settings_btn", "_import_settings_btn")
SMALL = ("_game_browse_btn", "_smart_sync_browse_btn", "_smart_sync_off_btn",
         "_data_browse_btn", "_data_reset_btn", "_cache_browse_btn", "_cache_reset_btn")


def test_no_text_sits_against_the_edge_of_its_button(make_tab):
    """The buttons had 11 px before their text and the drop-downs under them 5,
    so LIVE and English sat against the edge. The longest text has that gap
    too, and the others, in the middle of their buttons, have more."""
    tab = make_tab()
    gaps = {name: _text_starts_at(getattr(tab, name))
            for name in (*FIRST, "_map_lang_btn", *SECOND, *SMALL)}
    assert set(gaps) == {*SIGNALS, *CALLS, *DROP_DOWNS} - {
        "_extract_btn", "_card_check_btn", "_card_browse_btn"}
    in_drop_downs = [gaps[name] for name in DROP_DOWNS]
    assert 10 <= min(in_drop_downs) and max(in_drop_downs) <= 12, gaps
    assert min(gaps.values()) >= 10, gaps
    for names in (FIRST, SMALL):              # a drop-down is the widest of the second's
        assert min(gaps[name] for name in names if name not in DROP_DOWNS) <= 12, (names, gaps)


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
@pytest.mark.parametrize("width", [2400, 900])
def test_the_buttons_are_two_sizes_and_line_up(make_tab, language, width):
    """The user, with a picture of the first column: "can we make all these
    buttons the same size as the top three so it looks more uniform", and
    then both sides."""
    i18n.set_language(language)
    tab = make_tab(width)

    def sizes(*names) -> set:
        return {(getattr(tab, name).width(), getattr(tab, name).height()) for name in names}

    def left_edges(*names) -> set:
        return {getattr(tab, name).mapTo(_content(tab), QPoint(0, 0)).x() for name in names}

    for names in (FIRST, SECOND, SMALL):
        assert len(sizes(*names)) == 1, (names, sizes(*names))
    assert len({high for _wide, high in sizes(*FIRST, "_map_lang_btn", *SECOND, *SMALL)}) == 1
    for names in (FIRST, ("theme_combo", "font_size_combo", "_import_settings_btn"),
                  ("_smart_sync_browse_btn", "_data_browse_btn", "_cache_browse_btn"),
                  ("_smart_sync_off_btn", "_data_reset_btn", "_cache_reset_btn")):
        assert len(left_edges(*names)) == 1, (names, left_edges(*names))
    # As wide as the widest needs, so nothing is cut, and no wider. The columns
    # share the drop-downs' width only: a long button of one would cost a small
    # window the other, as it would where it is Map Language File's neighbor.
    for names, matched in ((FIRST, DROP_DOWNS), (("_map_lang_btn",), DROP_DOWNS),
                           (SECOND, DROP_DOWNS), (SMALL, ())):
        needed = max(getattr(tab, name).sizeHint().width() for name in (*names, *matched))
        assert getattr(tab, names[0]).width() == needed, names


def _room_for_text(combo) -> int:
    """How many px wide a text a drop-down shows whole: Qt draws it one px in
    from either end of this."""
    field = combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, combo._option(),
        QStyle.SubControl.SC_ComboBoxEditField, combo)
    return field.width() - combo._shift() - 2


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_a_drop_downs_longest_choice_fits(make_tab, language):
    i18n.set_language(language)
    tab = make_tab()
    for name in DROP_DOWNS:
        combo = getattr(tab, name)
        for i in range(combo.count()):
            combo.blockSignals(True)
            combo.setCurrentIndex(i)
            assert _room_for_text(combo) >= combo.fontMetrics().horizontalAdvance(
                combo.itemText(i)), (name, i)


def test_a_drop_down_on_its_own_is_never_squeezed_under_its_text(qapp):
    """Qt works the least width out once, here before there is a choice."""
    picker = RowPicker()
    picker.minimumSizeHint()
    picker.addItem("x" * 40)
    QTest.qWait(60)                           # Qt takes 20 ms to look again
    picker.resize(picker.minimumSizeHint())
    assert _room_for_text(picker) >= picker.fontMetrics().horizontalAdvance("x" * 40)


def test_the_ends_of_the_rows_widen_for_a_longer_choice(make_tab):
    """The choices come after a drop-down is built, and a language switch
    renames them."""
    tab = make_tab(2400)
    before = tab.theme_combo.width(), tab.channel_combo.width()
    for text, wider in (("x" * 60, True), ("x", False)):
        tab.theme_combo.setItemText(0, text)
        QTest.qWait(60)                       # Qt takes 20 ms to look again
        for names in (FIRST, SECOND):
            assert len({getattr(tab, name).width() for name in names}) == 1, names
        assert tab.theme_combo.width() > tab.theme_combo.fontMetrics().horizontalAdvance(text)
        now = tab.theme_combo.width(), tab.channel_combo.width()
        assert all((after > was) is wider for after, was in zip(now, before)), (now, before)


def _shown_again(tab):
    tab.hide()
    tab.show()


def _in_front_again(tab):
    """As Qt tells a window that comes back to the front, which passes it on."""
    QApplication.sendEvent(tab, QEvent(QEvent.Type.WindowActivate))


@pytest.mark.parametrize("comes_back", [_shown_again, _in_front_again])
def test_the_card_notices_what_happened_to_the_game_meanwhile(
        make_tab, profile, qapp, comes_back):
    """It kept what it had read until a restart, and with no Data.p4k then
    there was no Extract button to press either."""
    p4k = AppSettings.get_p4k_path()
    p4k.unlink()
    tab = make_tab()

    def seen() -> tuple:
        comes_back(tab)
        qapp.processEvents()
        look, _words, buttons = _card(tab)
        return look, buttons, tab._channel_hint_label.text() == tr("config.channel_about")

    assert seen() == (MISSING, ["_card_check_btn", "_card_browse_btn"], False)
    p4k.write_bytes(b"x")                                         # installed
    assert seen() == (WAITING, ["_extract_btn"], True)
    assert tab.channel_combo.model().item(0).isEnabled()
    _base_ini(profile)                                            # extracted
    assert seen() == (GOOD, ["_extract_btn"], True)
    p4k.write_bytes(b"a patch")
    os.utime(p4k)
    assert seen() == (WAITING, ["_extract_btn"], True)
    p4k.unlink()                                                  # its drive is gone
    assert seen() == (MISSING, ["_card_check_btn", "_card_browse_btn"], False)


def test_looking_again_leaves_a_channel_list_that_is_still_right_alone(
        make_tab, profile, monkeypatch):
    """It is rebuilt only for a change: a box that closes in the middle of a
    channel switch brings the window back to the front too."""
    tab, rebuilt = make_tab(), []
    monkeypatch.setattr(tab, "_populate_channel_combo", lambda: rebuilt.append(1))
    _in_front_again(tab)
    _shown_again(tab)
    assert rebuilt == []
    (profile / "sc" / "PTU" / "Data.p4k").unlink()
    _in_front_again(tab)
    assert rebuilt == [1]


def test_looking_again_shows_a_game_folder_that_was_changed_elsewhere(make_tab, profile):
    """As a settings backup does with Restart Later. The card and the channel
    list would name one folder and the box beside them another."""
    moved = profile / "moved"
    (moved / "EPTU").mkdir(parents=True)
    (moved / "EPTU" / "Data.p4k").write_bytes(b"x")
    tab = make_tab()
    AppSettings.set_sc_install_root(str(moved))
    _in_front_again(tab)
    assert tab.game_path_input.text() == str(moved)
    assert str(moved) in tab._p4k_status_label.text()
    assert [tab.channel_combo.model().item(i).isEnabled() for i in range(3)] == [
        False, False, True]                                       # LIVE, PTU, EPTU
    tab.game_path_input.setText("")
    QTest.keyClicks(tab.game_path_input, "C:\\half typ")
    AppSettings.set_sc_install_root(str(profile / "sc"))
    _in_front_again(tab)
    assert tab.game_path_input.text() == "C:\\half typ"


def test_looking_again_never_searches_the_drives(make_tab, monkeypatch):
    """With no game folder known, finding one walks every drive. The card
    offers that, and opening the tab does not start it. Called by itself: an
    error inside one of Qt's events ends the whole test run."""
    tab, searched = make_tab(), []
    tab.game_path_input.setText("")
    monkeypatch.setattr(AppSettings, "get_sc_install_root", staticmethod(
        lambda: searched.append(1) or ""))
    tab._look_at_the_game_again()
    assert searched == []


def test_looking_again_with_the_data_folder_out_of_reach_changes_nothing(
        make_tab, profile, monkeypatch):
    """Documents can be on a share that is gone for a moment. The tab still
    opens, with the card as it was."""
    _base_ini(profile)
    tab = make_tab()
    before = _card(tab)
    monkeypatch.setattr(AppSettings, "get_cache_dir", staticmethod(
        lambda: (_ for _ in ()).throw(OSError(53, "The network path was not found"))))
    tab._look_at_the_game_again()             # by itself, as above
    assert _card(tab) == before


@pytest.mark.parametrize("installed", [True, False])
def test_the_tours_extract_step_always_has_something_to_point_at(make_tab, installed):
    """With no Data.p4k the card has no Extract button, and the tour dimmed
    the whole window and pointed at nothing."""
    from src.gui.coach_mark import CoachMarkOverlay
    from src.gui.main_window import MainWindow
    if not installed:
        AppSettings.get_p4k_path().unlink()
    tab = make_tab()
    step = MainWindow._tutorial_step_wiring(SimpleNamespace(config_tab=tab))["extract"]
    target = CoachMarkOverlay._resolve_visible_target(step["target"])
    assert target is (tab._extract_btn if installed else tab._p4k_group)


@pytest.mark.parametrize("name", THEMES)
def test_an_empty_tick_box_and_a_folder_box_can_be_seen(make_tab, theme, name):
    theme(name)
    tab = make_tab()
    page = QApplication.palette().window().color()
    for widget, least in ((tab.disable_tutorial_cb, 3.0), (tab.game_path_input, 1.5)):
        image = _drawn(widget)
        middle = image.height() // 2
        across = [QColor(image.pixel(x, middle)) for x in range(6)]
        assert max(_contrast(color, page) for color in across) >= least, (name, widget)


def _is_drawn_in(image: QImage, color: str) -> bool:
    """Whether an icon's most solid pixel is of this color, but for rounding."""
    pixels = [QColor.fromRgba(image.pixel(x, y))
              for x in range(image.width()) for y in range(image.height())]
    drawn, wanted = max(pixels, key=QColor.alpha), QColor(color)
    return all(abs(a - b) <= 3 for a, b in zip(drawn.getRgb()[:3], wanted.getRgb()[:3]))


@pytest.mark.parametrize("name", sorted(ICONS))
def test_an_icon_fits_its_place(qapp, name):
    image = icon_pixmap(name, "#ffffff").toImage()
    inked = [(x, y) for x in range(image.width()) for y in range(image.height())
             if QColor.fromRgba(image.pixel(x, y)).alpha() > 40]
    assert len(inked) > 80
    xs, ys = zip(*inked)
    assert min(xs) > 0 and max(xs) < image.width() - 1
    assert min(ys) > 0 and max(ys) < image.height() - 1


def test_a_theme_swap_recolors_the_icons(make_tab, theme):
    theme(THEME_SCLE)
    tab = make_tab()
    pictures = [picture for box in tab._boxes() for picture, _icon in box._icons]
    assert len(pictures) == 25           # 19, and the Features box's 6 (5.0.0)
    for name in (THEME_SCLE, THEME_ODW):
        theme(name)
        tab.refresh_styles()
        for picture in pictures:
            assert _is_drawn_in(picture.pixmap().toImage(), get_title_color()), name


# -- the shape of the page ----------------------------------------------------

def _room_for_two(tab) -> int:
    """The narrowest tab with room for both columns, its scroll bar included."""
    margins = tab._page.contentsMargins()
    return (sum(half.minimumSizeHint().width() for half in tab._halves) + COLUMN_GAP
            + margins.left() + margins.right()
            + tab.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))


@pytest.mark.parametrize("spare, direction", [
    (0, QBoxLayout.Direction.LeftToRight), (-1, QBoxLayout.Direction.TopToBottom)])
def test_two_columns_while_there_is_room_for_both(make_tab, qapp, spare, direction):
    """From the first time it shows: what its parts need is known only after
    the first resize, and it once kept two columns in a window too narrow."""
    width = _room_for_two(make_tab()) + spare
    tab = make_tab(width)
    assert tab._columns.direction() == direction
    for other in (width - 400, width + 400):
        tab.resize(other, 900)
        qapp.processEvents()
        tab.resize(width, 900)
        qapp.processEvents()
        assert tab._columns.direction() == direction


def test_a_text_that_grows_can_take_the_second_columns_room(make_tab, qapp):
    tab = make_tab(_room_for_two(make_tab()))
    for status, direction in (("x" * 200, QBoxLayout.Direction.TopToBottom),
                              ("", QBoxLayout.Direction.LeftToRight)):
        tab.set_update_status(status)
        for _ in range(3):                    # it goes up from the row, a box at a time
            qapp.processEvents()
        assert tab._columns.direction() == direction


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_no_language_runs_off_the_side(make_tab, qapp, language):
    """The page is never wider than the tab, down to what one column needs, so
    nothing is reached only by scrolling sideways."""
    i18n.set_language(language)
    tab = make_tab(2000)
    bar = tab.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
    tab.resize(700, 800)
    qapp.processEvents()
    least = _content(tab).minimumSizeHint().width() + bar
    for width in (2000, 1500, 1300, max(1100, least), least):
        tab.resize(width, 800)
        qapp.processEvents()
        area = tab.findChild(QScrollArea)
        assert area.horizontalScrollBar().maximum() == 0, (language, width)


def test_a_language_switch_shows_what_a_restart_shows(make_tab, profile):
    _base_ini(profile)
    switched = make_tab()
    i18n.set_language("german")
    switched.retranslate_ui()
    restarted = make_tab()

    def said(tab):
        return [(type(w).__name__, w.text(), w.toolTip())
                for w in _content(tab).findChildren(QWidget) if hasattr(w, "text")]
    assert said(switched) == said(restarted)
    assert switched._tools_group.title() == restarted._tools_group.title() == _texts(
        "german")["tools_group"]


def test_a_live_theme_swap_reaches_the_tab(monkeypatch):
    """MainWindow tells it, as it tells the Overlay tab."""
    from unittest.mock import MagicMock
    from src.gui.main_window import MainWindow
    window = MagicMock()
    MainWindow.refresh_action_buttons(window)
    window.config_tab.refresh_styles.assert_called_once_with()
