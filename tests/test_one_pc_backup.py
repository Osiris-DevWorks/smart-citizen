"""What belongs to one PC, and the saved crafting orders, in a backup (#747).

Export Settings left out the overlay's telemetry, tablet view and game control
switches, its undocked tabs and layouts and the scan area, because they belong
to one PC, and the saved crafting orders, because they are files. A backup is
mostly restored on the PC it was made on, into a fresh portable folder, and
there all of it had to be set up again. They now travel in the zip, apart from
settings.json, and Import Settings asks about each group before it brings one
back. Smart Sync still shares none of it.

The first half is Qt-free: what is collected, checked and brought back
(src/utils/one_pc_settings.py) and the saved orders (crafting_order.py), always
through a real zip. The second is the question (import_settings_dialog.py) and
the real Import and Export Settings of a real MainWindow on a temp profile.
"""
from __future__ import annotations

import json
import zipfile

import pytest
from PyQt6.QtWidgets import QAbstractButton, QDialog, QDialogButtonBox, QLabel, QMessageBox

from src.gui import main_window
from src.gui.import_settings_dialog import ImportSettingsDialog
from src.utils import one_pc_settings, settings_profile
from src.utils.crafting_order import (
    OrderLine, export_saved_orders, import_saved_orders, list_saved_orders, read_saved_order,
    save_order, usable_orders,
)
from src.utils.i18n import set_language, tr
from src.utils.json_settings import JsonSettings
from src.utils.one_pc_settings import LAYOUT, TABLET, TELEMETRY
from src.utils.sc_telemetry import USER_CFG_LINES
from src.utils.sco_layouts import (
    DetachedTabs, TabLayout, dump_detached, dump_layouts, parse_detached, parse_layouts,
)
from src.utils.sco_scan_area import DEFAULT_AREA, ScanArea, dump_area
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window, seed_strings
from tests.layout_languages import LAYOUT_LANGUAGES
from tests.test_sco_order import ARMOR, _index

pytestmark = [pytest.mark.unit, pytest.mark.regression]

OUT = DetachedTabs({"minerals": (10, 20, 300, 400)}, "tile", r"\\.\DISPLAY2", {"minerals"})
AREA = ScanArea(0.3, 0.2, 0.2, 0.1, DEFAULT_AREA.digits)
LANGUAGES = ("chinese", "chinese_traditional", "english", "french", "german", "italian", "japanese",
             "korean", "portuguese_br", "russian", "spanish", "turkish")

EVERYTHING = {
    AppSettings.SCO_READ_TELEMETRY: True,
    AppSettings.SCO_GAME_CONTROLS: True,
    AppSettings.SCO_TABLET_VIEW: True,
    AppSettings.SCO_TABLET_CONTROLS: True,
    AppSettings.SCO_DETACHED_TABS: dump_detached(OUT),
    AppSettings.SCO_TAB_LAYOUTS: dump_layouts([TabLayout("Mining", OUT)]),
    AppSettings.SCO_ARRANGE_SCREEN: r"\\.\DISPLAY2",
    AppSettings.SCO_ARRANGE_MODE: "column",
    AppSettings.SCO_DRAWER_SCREEN: '{"name": "LG", "serial": "7"}',
    AppSettings.SCO_SCAN_AREA: dump_area(AREA),
    AppSettings.STRING_COLUMN_WIDTHS: "[10, 20, 30]",
    AppSettings.STRING_EDITOR_SPLIT: "[700, 300]",
    AppSettings.STRING_NAME_WIDTH: "[240]",
}


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """Switches to another empty profile each time it is called."""
    made = []

    def another(**stored) -> JsonSettings:
        made.append(JsonSettings(tmp_path / f"profile{len(made)}.json"))
        monkeypatch.setattr(AppSettings, "_backend", made[-1])
        for key, value in stored.items():
            made[-1].setValue(key, value)
        return made[-1]

    another()
    return another


def _through_a_zip(tmp_path, orders=None) -> settings_profile.ProfileContents:
    """This profile's backup, written and read back."""
    backup = tmp_path / "backup.zip"
    settings_profile.write_profile_zip(
        backup, settings=AppSettings.export_all_values(), overrides={},
        one_pc=one_pc_settings.collect(), orders=orders,
        app_version="4.1.0", source_mode=settings_profile.SOURCE_MODE_PORTABLE)
    return settings_profile.read_profile_zip(backup)


def _stored() -> dict:
    backend = AppSettings.settings()
    return {key: backend.value(key) for key in one_pc_settings.KEYS
            if backend.value(key, None) is not None}


# -- what a backup holds -------------------------------------------------------

def test_everything_comes_back_on_a_fresh_profile(profile, tmp_path):
    assert set(EVERYTHING) == one_pc_settings.KEYS
    profile(**EVERYTHING)
    contents = _through_a_zip(tmp_path)

    profile()
    one_pc = one_pc_settings.checked(contents.one_pc)
    assert one_pc_settings.bring_back(one_pc, one_pc_settings.GROUPS) == [TELEMETRY, TABLET, LAYOUT]
    assert _stored() == EVERYTHING


def test_the_registry_gives_the_same(tmp_path, monkeypatch):
    """QSettings hands a saved True back as text."""
    from PyQt6.QtCore import QSettings
    path = str(tmp_path / "reg.ini")
    for key, value in EVERYTHING.items():
        store = QSettings(path, QSettings.Format.IniFormat)
        store.setValue(key, value)
        store.sync()
    monkeypatch.setattr(AppSettings, "settings",
                        staticmethod(lambda: QSettings(path, QSettings.Format.IniFormat)))
    one_pc = one_pc_settings.collect()
    assert {key: value for group in one_pc.values() for key, value in group.items()} == EVERYTHING


def test_every_setting_left_out_on_purpose_is_named():
    """A setting of the overlay's or the String Editor's that is kept out of
    settings.json comes back through a group, or is named here with a reason."""
    never = {AppSettings.SCO_TELEMETRY_PASSPHRASE,      # a key to the player's game
             AppSettings.SCO_EARNINGS_SESSION}          # one evening's, over by then
    assert one_pc_settings.KEYS <= AppSettings.PROFILE_EXCLUDE_KEYS
    kept_out = {key for key in AppSettings.PROFILE_EXCLUDE_KEYS
                if key.startswith(("sco/", "string_"))}
    assert kept_out - one_pc_settings.KEYS == never


def test_nothing_else_gets_them(profile, tmp_path):
    """Neither settings.json, whose every key an older version writes, nor
    Smart Sync, nor the passphrase into any file of the zip."""
    profile(**EVERYTHING, **{AppSettings.SCO_TELEMETRY_PASSPHRASE: "hunter2"})
    contents = _through_a_zip(tmp_path)
    assert not one_pc_settings.KEYS & set(contents.settings)
    assert not one_pc_settings.KEYS & set(AppSettings.smart_sync_settings_values())
    with zipfile.ZipFile(tmp_path / "backup.zip") as zf:
        assert not any(b"hunter2" in zf.read(name) for name in zf.namelist())
    assert contents.schema_version == 1      # 4.0.1 still reads it


def test_a_group_with_nothing_in_it_is_left_out(profile, tmp_path):
    """Off, or saved with nothing in it, as the drawer saves its undocked tabs
    once all are back."""
    profile(**{
        AppSettings.SCO_READ_TELEMETRY: False, AppSettings.SCO_GAME_CONTROLS: True,
        AppSettings.SCO_TABLET_VIEW: False, AppSettings.SCO_TABLET_CONTROLS: True,
        AppSettings.SCO_DETACHED_TABS: dump_detached(DetachedTabs()),
        AppSettings.SCO_TAB_LAYOUTS: "[]", AppSettings.SCO_SCAN_AREA: "",
        AppSettings.SCO_ARRANGE_MODE: "column", AppSettings.SCO_ARRANGE_SCREEN: "x",
        AppSettings.SCO_DRAWER_SCREEN: "x",
    })
    contents = _through_a_zip(tmp_path)
    assert contents.one_pc == {}
    with zipfile.ZipFile(tmp_path / "backup.zip") as zf:
        assert settings_profile.ONE_PC_NAME not in zf.namelist()


BAD = [
    None, [], "x", 3, {"other": {"sco/read_telemetry": True}},
    {TELEMETRY: None}, {TELEMETRY: []}, {TELEMETRY: {}},
    {TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: "true"}},
    {TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: 1}},
    {TABLET: {AppSettings.SCO_TABLET_CONTROLS: True}},
    {LAYOUT: {AppSettings.SCO_DETACHED_TABS: 5}},
    {LAYOUT: {AppSettings.SCO_DETACHED_TABS: '{"tabs": {"ship": [Infinity, 0, 5, 5]}}'}},
    {LAYOUT: {AppSettings.SCO_TAB_LAYOUTS: '{"a": 1}'}},
    {LAYOUT: {AppSettings.SCO_SCAN_AREA: "[1, 2]"}},
    {LAYOUT: {AppSettings.SCO_SCAN_AREA: "[" + "9" * 400 + ", 0, 1, 1, 1]"}},
    {LAYOUT: {AppSettings.STRING_COLUMN_WIDTHS: "[Infinity]"}},
    {LAYOUT: {AppSettings.STRING_COLUMN_WIDTHS: "nonsense"}},
    # Qt raises on numbers like these, so one saved would stop every start.
    {LAYOUT: {AppSettings.STRING_COLUMN_WIDTHS: "[100, 1000000000000]"}},
    {LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[-5]"}},
    {LAYOUT: {AppSettings.SCO_DETACHED_TABS: '{"tabs": {"ship": [1000000000000, 0, 5, 5]}}'}},
    {LAYOUT: {"user_data_dir": "C:\\elsewhere"}},
]


@pytest.mark.parametrize("raw", BAD, ids=lambda raw: repr(raw)[:60])
def test_what_is_no_group_is_dropped(raw, profile):
    assert one_pc_settings.checked(raw) == {}


@pytest.mark.parametrize("text", ["x", "[1]", "[" * 200_000], ids=["word", "list", "nested"])
def test_a_drawer_screen_that_is_no_monitor_is_left_out(text, profile):
    """The Overlay tab reads it as the window is built, so at every start."""
    raw = {LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[200]", AppSettings.SCO_DRAWER_SCREEN: text}}
    assert one_pc_settings.checked(raw) == {LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[200]"}}


def test_one_window_no_screen_has_does_not_take_the_others_along(profile):
    """The text is kept as it is, and what reads it passes over that window."""
    text = json.dumps({"tabs": {"ship": [10 ** 12, 0, 5, 5], "info": [1, 2, 30, 40]}})
    one_pc_settings.bring_back(one_pc_settings.checked(
        {LAYOUT: {AppSettings.SCO_DETACHED_TABS: text}}), [LAYOUT])
    assert parse_detached(AppSettings.get_sco_detached_tabs()).tabs == {"info": (1, 2, 30, 40)}


def test_a_setting_no_group_has_never_gets_in(profile):
    """A backup is a file from anywhere."""
    raw = {TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: True, "user_data_dir": "C:\\elsewhere"},
           LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[200]", AppSettings.SCO_TABLET_VIEW: True}}
    one_pc = one_pc_settings.checked(raw)
    one_pc_settings.bring_back(one_pc, one_pc_settings.GROUPS)
    assert _stored() == {AppSettings.SCO_READ_TELEMETRY: True,
                         AppSettings.STRING_NAME_WIDTH: "[200]"}
    assert AppSettings.settings().value("user_data_dir", None) is None


# -- what comes back -----------------------------------------------------------

@pytest.mark.parametrize("picked", [[], [TELEMETRY], [TABLET], [LAYOUT], [TELEMETRY, LAYOUT]])
def test_only_what_is_picked_comes_back(picked, profile, tmp_path):
    profile(**EVERYTHING)
    one_pc = one_pc_settings.checked(_through_a_zip(tmp_path).one_pc)
    profile()
    assert one_pc_settings.bring_back(one_pc, picked) == picked
    expected = {key for group in picked for key in one_pc[group]}
    if TELEMETRY not in picked:
        expected.discard(AppSettings.SCO_TABLET_CONTROLS)
    assert set(_stored()) == expected


@pytest.mark.parametrize("from_backup,telemetry_picked,here,gets", [
    # The backup's own controls, brought back with telemetry.
    (True, True, False, True),
    (True, False, False, False),
    (True, False, True, True),
    # Telemetry without them: they stay as they are here.
    (False, True, True, True),
    (False, True, False, False),
    (False, False, True, True),
    (False, False, False, False),
])
def test_a_tablet_gets_the_controls_only_where_they_are_on(
        profile, from_backup, telemetry_picked, here, gets):
    profile(**{AppSettings.SCO_READ_TELEMETRY: here, AppSettings.SCO_GAME_CONTROLS: here})
    one_pc = {TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: True,
                          AppSettings.SCO_GAME_CONTROLS: from_backup},
              TABLET: {AppSettings.SCO_TABLET_VIEW: True, AppSettings.SCO_TABLET_CONTROLS: True}}
    picked = [TABLET, *([TELEMETRY] if telemetry_picked else [])]
    assert one_pc_settings.tablet_gets_controls(one_pc, picked) is gets
    one_pc_settings.bring_back(one_pc, picked)
    assert AppSettings.get_sco_tablet_view()
    assert AppSettings.get_sco_tablet_controls() is gets


def test_an_import_turns_nothing_off(profile):
    """The question says what an import turns on. A backup with telemetry on
    and the game controls off turned the ones here off without a word."""
    profile(**{key: True for keys in one_pc_settings.SWITCHES.values() for key in keys})
    one_pc = one_pc_settings.checked({
        TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: True},
        TABLET: {AppSettings.SCO_TABLET_VIEW: True}})
    assert one_pc[TELEMETRY][AppSettings.SCO_GAME_CONTROLS] is False
    assert one_pc_settings.tablet_gets_controls(one_pc, [TELEMETRY, TABLET])    # as here now
    assert one_pc_settings.bring_back(one_pc, [TELEMETRY, TABLET]) == [TELEMETRY, TABLET]
    assert AppSettings.get_sco_game_controls() and AppSettings.get_sco_tablet_controls()


def test_layouts_are_added_to_the_ones_here(profile):
    """The backup's own takes the place of one by the same name."""
    here, other = DetachedTabs({"ship": (0, 0, 50, 50)}), DetachedTabs({"info": (0, 0, 60, 60)})
    profile(**{AppSettings.SCO_TAB_LAYOUTS: dump_layouts(
        [TabLayout("Mine", here), TabLayout("mining", other)])})
    one_pc_settings.bring_back(
        {LAYOUT: {AppSettings.SCO_TAB_LAYOUTS: EVERYTHING[AppSettings.SCO_TAB_LAYOUTS]}}, [LAYOUT])
    assert parse_layouts(AppSettings.get_sco_tab_layouts()) == [
        TabLayout("Mine", here), TabLayout("Mining", OUT)]


def test_what_a_backup_has_none_of_stays(profile):
    """A backup from before a scan area was set takes none away."""
    profile(**{AppSettings.SCO_SCAN_AREA: dump_area(AREA)})
    one_pc_settings.bring_back({LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[200]"}}, [LAYOUT])
    assert AppSettings.get_sco_scan_area() == AREA


# -- saved crafting orders -----------------------------------------------------

LINE = OrderLine("bp_one", 2, [500], [True])


def test_saved_orders_travel(profile, tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    save_order(old, "Für Freunde 1", [LINE])
    save_order(old, "Mining head", [LINE, LINE])
    orders = usable_orders(_through_a_zip(tmp_path, export_saved_orders(old)).orders)

    assert sorted(import_saved_orders(new, orders)) == ["Für Freunde 1", "Mining head"]
    for name in list_saved_orders(old):
        assert read_saved_order(new, name) == read_saved_order(old, name) != []
        assert (new / f"{name}.json").read_bytes() == (old / f"{name}.json").read_bytes()


def test_an_order_that_is_here_stays(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    save_order(old, "Mining head", [LINE, LINE])
    save_order(old, "Other", [LINE])
    save_order(new, "MINING HEAD", [LINE])
    before = (new / "MINING HEAD.json").read_bytes()
    assert import_saved_orders(new, export_saved_orders(old)) == ["Other"]
    assert (new / "MINING HEAD.json").read_bytes() == before


def test_an_order_that_cannot_be_written_stops_no_other(tmp_path, monkeypatch, caplog):
    from src.utils import crafting_order
    write = crafting_order.atomic_write_text

    def too_long(path, text):
        if path.stem == "Long":
            raise FileNotFoundError(2, "The system cannot find the path specified", str(path))
        write(path, text)

    monkeypatch.setattr(crafting_order, "atomic_write_text", too_long)
    text = json.dumps({"lines": []})
    assert import_saved_orders(tmp_path, {"One": text, "Long": text, "Two": text}) == ["One", "Two"]
    assert [r.levelname for r in caplog.records if "'Long'" in r.getMessage()] == ["WARNING"]


def test_no_orders_make_no_folder(tmp_path):
    assert export_saved_orders(tmp_path / "none") == {}
    assert import_saved_orders(tmp_path / "none", {}) == []
    assert not (tmp_path / "none").exists()


@pytest.mark.parametrize("name", [
    "..", "../evil", "a/b", "a\\b", "C:evil", "nul", "", " x", "x.", "y" * 61])
def test_a_name_no_order_can_have_is_never_written(name, tmp_path):
    """The name in a zip is where the file would go."""
    backup, text = tmp_path / "backup.zip", json.dumps({"lines": []})
    settings_profile.write_profile_zip(
        backup, settings={}, overrides={}, orders={name: text, "Good": text},
        app_version="4.1.0", source_mode=settings_profile.SOURCE_MODE_PORTABLE)
    assert list(usable_orders(settings_profile.read_profile_zip(backup).orders)) == ["Good"]


def test_a_file_that_is_no_order_stays_behind(tmp_path):
    save_order(tmp_path, "Good", [LINE])
    (tmp_path / "Notes.json").write_text('["mine"]', encoding="utf-8")
    (tmp_path / "Broken.json").write_bytes(b"\xff\xfe{")
    (tmp_path / "Half.json").write_text('{"lines": [', encoding="utf-8")
    assert list(export_saved_orders(tmp_path)) == ["Good"]


# -- the question --------------------------------------------------------------

EVERY_GROUP = {
    TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: True, AppSettings.SCO_GAME_CONTROLS: True},
    TABLET: {AppSettings.SCO_TABLET_VIEW: True, AppSettings.SCO_TABLET_CONTROLS: True},
    LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[200]"},
}


def _body() -> str:
    return tr("settings_backup.import_confirm_body", version="4.1.0", when="2026-12-24 16:05:12",
              n_settings=139, channels="LIVE, PTU")


def _texts(dialog) -> list[str]:
    return [label.text() for label in dialog.findChildren(QLabel) if label.text()]


@pytest.fixture
def ask(qapp, profile, english_ui):
    made = []

    def build(one_pc, orders=0) -> ImportSettingsDialog:
        made.append(ImportSettingsDialog(_body(), one_pc, orders))
        made[-1].show()
        qapp.processEvents()
        return made[-1]

    yield build
    for dialog in made:
        dialog.close()
        dialog.deleteLater()


def test_the_question_keeps_its_words_and_lists_what_there_is(ask):
    dialog = ask(EVERY_GROUP, 3)
    assert dialog.windowTitle() == "Import These Settings?"
    texts = _texts(dialog)
    assert [text for text in texts if text in _body()] == _body().split("\n\n")
    assert "Saved crafting orders: 3" in texts
    assert [tick.text() for tick in dialog.ticks.values()] == [
        "Game telemetry and game controls", "Tablet view", "Window layout and scan area"]
    assert dialog.picked() == [TELEMETRY, TABLET, LAYOUT]       # all ticked to start with


def test_only_what_the_backup_has_is_listed(ask):
    dialog = ask({TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: True,
                              AppSettings.SCO_GAME_CONTROLS: False}})
    assert [tick.text() for tick in dialog.ticks.values()] == ["Game telemetry"]
    assert not any("crafting orders" in text for text in _texts(dialog))

    orders = ask({}, 2)
    assert orders.ticks == {} and "Saved crafting orders: 2" in _texts(orders)
    assert tr("settings_backup.import_one_pc") not in _texts(orders)


def test_a_tablets_line_follows_the_telemetry_box(ask):
    dialog = ask(EVERY_GROUP)
    with_controls = tr("settings_backup.one_pc_tablet_controls_about")
    without = tr("settings_backup.one_pc_tablet_about")
    assert with_controls in _texts(dialog) and without not in _texts(dialog)
    dialog.ticks[TELEMETRY].click()
    assert without in _texts(dialog) and with_controls not in _texts(dialog)
    assert dialog.ticks[TABLET].accessibleDescription() == without
    dialog.ticks[TELEMETRY].click()
    assert with_controls in _texts(dialog)


def test_enter_and_esc_import_nothing(ask, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Escape):
        dialog = ask(EVERY_GROUP)
        dialog.setResult(QDialog.DialogCode.Accepted)
        QTest.keyClick(dialog.focusWidget() or dialog, key)
        assert dialog.result() == QDialog.DialogCode.Rejected and dialog.isHidden()


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_every_text_has_its_room(language, ask, qapp):
    """In every language nothing is cut off, no tick moves Yes and No, and the
    question itself comes last."""
    set_language(language)
    dialog = ask(EVERY_GROUP, 3)
    assert len(_body().split("\n\n")) == 3
    assert _texts(dialog)[-1] == _body().split("\n\n")[-1]
    before = dialog.size()
    for _ in range(2):
        for label in dialog.findChildren(QLabel):
            if label.text():
                assert label.height() >= label.heightForWidth(label.width()), label.text()
        for tick in dialog.ticks.values():
            assert tick.width() >= tick.sizeHint().width()
        assert dialog.size() == before
        dialog.ticks[TELEMETRY].click()
        qapp.processEvents()


def test_every_language_has_the_texts():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "languages"
    assert sorted(path.parent.name for path in root.glob("*/ui.json")) == sorted(LANGUAGES)
    english = json.loads((root / "english" / "ui.json").read_bytes())["settings_backup"]
    keys = [key for key in english
            if key.startswith("one_pc_") or key in ("import_orders", "import_one_pc")]
    assert len(keys) == 8
    for language in LANGUAGES:
        leaves = json.loads((root / language / "ui.json").read_bytes())["settings_backup"]
        for key in keys:
            text = leaves[key]["ht"] or leaves[key]["at"]
            assert text and ("{count}" in text) == (key == "import_orders"), (language, key)
            assert ("user.cfg" in text) == (key == "one_pc_telemetry_about"), (language, key)
            assert language == "english" or text != english[key]["ht"], (language, key)


# -- the real Import and Export Settings ---------------------------------------

class _Boxes:
    """Every box the window opens. The import question is answered with
    *answer* after unticking *untick*; the box at the end is shut."""

    def __init__(self):
        self.answer, self.untick = QDialogButtonBox.StandardButton.Yes, ()
        self.asked: list = []
        self.plain: list[str] = []
        self.done: list[list[str]] = []

    def exec(self, box) -> int:
        if isinstance(box, ImportSettingsDialog):
            self.asked.append(box)
            for group in self.untick:
                box.ticks[group].setChecked(False)
            box.findChild(QDialogButtonBox).button(self.answer).click()
        else:
            self.done.append([button.text() for button in box.findChildren(QAbstractButton)])
        return box.result()

    def question(self, _parent, title, *_args, **_kwargs):
        self.plain.append(title)
        return QMessageBox.StandardButton.Yes


@pytest.fixture
def boxes(monkeypatch):
    seen = _Boxes()
    monkeypatch.setattr(QDialog, "exec", lambda box: seen.exec(box))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(seen.question))
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *_a, **_k: None))
    return seen


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, english_ui, slot_errors):
    channel = tmp_path / "sc" / "LIVE"
    channel.mkdir(parents=True)
    (channel / "Data.p4k").write_bytes(b"p4k")
    built = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    seed_strings("k_one=Mine\n")
    built.restarts = []
    monkeypatch.setattr(built, "_relaunch_app", lambda: built.restarts.append(True))
    try:
        yield built
        assert slot_errors == []
    finally:
        pump_until(lambda: not built._working_folder_deleters, seconds=30)
        retire_main_window(built)


def _import(window, tmp_path, monkeypatch, one_pc=None, orders=None, **settings) -> None:
    backup = tmp_path / "settings.zip"
    settings_profile.write_profile_zip(
        backup, settings={AppSettings.THEME: "dark", **settings}, overrides={}, one_pc=one_pc,
        orders=orders, app_version="4.1.0", source_mode=settings_profile.SOURCE_MODE_PORTABLE)
    monkeypatch.setattr(main_window.QFileDialog, "getOpenFileName",
                        staticmethod(lambda *_a, **_k: (str(backup), "")))
    window._handle_import_settings()


def _user_cfg(tmp_path) -> str:
    path = tmp_path / "sc" / "LIVE" / "user.cfg"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _has_the_lines(tmp_path) -> bool:
    return all(name in _user_cfg(tmp_path) for name, _value in USER_CFG_LINES)


def test_import_brings_back_what_is_ticked(window, boxes, tmp_path, monkeypatch):
    """And offers no Restart Later: this window still shows those switches as
    they were."""
    assert not _has_the_lines(tmp_path)
    order = json.dumps({"version": 1, "name": "Head", "lines": [LINE.to_dict()]})
    _import(window, tmp_path, monkeypatch, EVERY_GROUP, {"Head": order})

    assert len(boxes.asked) == 1 and boxes.plain == []
    assert AppSettings.get_sco_read_telemetry() and AppSettings.get_sco_game_controls()
    assert AppSettings.get_sco_tablet_view() and AppSettings.get_sco_tablet_controls()
    assert AppSettings.get_string_name_width() == 200
    assert _has_the_lines(tmp_path)         # as the switch itself does
    assert list_saved_orders(AppSettings.get_sco_orders_dir()) == ["Head"]
    assert boxes.done == [[tr("settings_backup.restart_now_btn")]]
    assert window.restarts == [True]


def test_import_leaves_alone_what_is_not_ticked(window, boxes, tmp_path, monkeypatch):
    boxes.untick = (TELEMETRY, TABLET, LAYOUT)
    _import(window, tmp_path, monkeypatch, EVERY_GROUP)
    assert AppSettings.get_theme() == "dark"
    assert not AppSettings.get_sco_read_telemetry() and not AppSettings.get_sco_tablet_view()
    assert AppSettings.get_string_name_width() == 0
    assert not _has_the_lines(tmp_path)
    assert tr("settings_backup.restart_later_btn") in boxes.done[0]
    assert window.restarts == []


def test_no_imports_nothing(window, boxes, tmp_path, monkeypatch):
    boxes.answer = QDialogButtonBox.StandardButton.No
    before = AppSettings.get_theme()
    _import(window, tmp_path, monkeypatch, EVERY_GROUP, {"Head": '{"lines": []}'})
    assert AppSettings.get_theme() == before != "dark"
    assert not AppSettings.get_sco_read_telemetry()
    assert list_saved_orders(AppSettings.get_sco_orders_dir()) == []
    assert boxes.done == [] and window.restarts == []


def test_an_older_backup_gets_the_box_it_always_had(window, boxes, tmp_path, monkeypatch):
    _import(window, tmp_path, monkeypatch)
    assert boxes.asked == [] and boxes.plain == ["Import These Settings?"]
    assert AppSettings.get_theme() == "dark"


def test_a_running_overlay_keeps_the_notes_and_the_order_that_came_back(
        window, boxes, tmp_path, monkeypatch):
    """With Restart Later it still had the ones from before, and its next change saved
    those over the backup's."""
    window._ready_sco_overlay()
    drawer = window._sco_overlay.drawer
    drawer._order.set_catalog(_index(), {}, lambda info: "")
    note = {"text": "from the backup", "started": 5}
    rifle = {"key": "rifle", "count": 2, "q": [700, 300]}   # off the steps of its materials
    _import(window, tmp_path, monkeypatch, **{
        AppSettings.SCO_NOTES: json.dumps([note]),
        AppSettings.SCO_ORDER: json.dumps([rifle]),
        AppSettings.SCO_ORDER_QUALITY_STEPS: False})
    assert window.restarts == []
    drawer.notes.box.setText("new")
    drawer.notes.box.returnPressed.emit()
    drawer._order.add(ARMOR)
    new, back = AppSettings.get_sco_notes()
    assert new["text"] == "new" and back == note
    saved = AppSettings.get_sco_order()
    assert [row["key"] for row in saved] == ["rifle", "armor"]
    assert {key: saved[0][key] for key in rifle} == rifle
    assert AppSettings.get_sco_order_quality_steps() is False


@pytest.mark.parametrize("group,width", [(LAYOUT, 200), (TELEMETRY, 333)])
def test_the_close_keeps_the_columns_that_came_back(
        group, width, window, boxes, tmp_path, monkeypatch):
    """The window saves its own columns as it closes, over the imported ones.
    One that brought none back saves them as ever."""
    monkeypatch.setattr(window.string_list, "name_width", lambda: 333)
    boxes.untick = tuple(set(EVERY_GROUP) - {group})
    _import(window, tmp_path, monkeypatch, EVERY_GROUP)
    window._save_string_widths()
    assert AppSettings.get_string_name_width() == width


def test_columns_the_backup_has_none_of_stay_as_dragged(window, boxes, tmp_path, monkeypatch):
    """The layout group can be a scan area alone. This session's columns were
    lost with it: the close no longer saved them."""
    AppSettings.set_string_name_width(100)              # the last session's
    monkeypatch.setattr(window.string_list, "name_width", lambda: 333)
    window._user_string_split = [600, 400]
    _import(window, tmp_path, monkeypatch,
            {LAYOUT: {AppSettings.SCO_SCAN_AREA: dump_area(AREA),
                      AppSettings.STRING_EDITOR_SPLIT: "[700, 300]"}})
    window._save_string_widths()                        # as the close does
    assert AppSettings.get_sco_scan_area() == AREA
    assert AppSettings.get_string_name_width() == 333
    assert AppSettings.get_string_editor_split() == [700, 300]


def test_an_order_that_cannot_be_saved_stops_nothing(window, boxes, tmp_path, monkeypatch):
    """A file where the orders folder goes. The import said it failed after
    user.ini was replaced, and brought no setting back."""
    AppSettings.get_sco_orders_dir().write_text("in the way", encoding="utf-8")
    failed = []
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **_k: failed.append(a[1])))
    _import(window, tmp_path, monkeypatch, EVERY_GROUP, {"Head": '{"lines": []}'})
    assert failed == []
    assert AppSettings.get_theme() == "dark" and AppSettings.get_sco_read_telemetry()
    assert window.restarts == [True]


def test_export_has_the_columns_as_they_stand(window, boxes, tmp_path, monkeypatch):
    """They are saved as the window closes, so a backup had last time's."""
    AppSettings.set_string_name_width(100)
    AppSettings.set_sco_read_telemetry(True)
    save_order(AppSettings.get_sco_orders_dir(), "Head", [LINE])
    monkeypatch.setattr(window.string_list, "name_width", lambda: 333)
    path = tmp_path / "out.zip"
    monkeypatch.setattr(main_window.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *_a, **_k: (str(path), "")))
    window._handle_export_settings()
    contents = settings_profile.read_profile_zip(path)
    assert contents.one_pc == {
        TELEMETRY: {AppSettings.SCO_READ_TELEMETRY: True, AppSettings.SCO_GAME_CONTROLS: False},
        LAYOUT: {AppSettings.STRING_NAME_WIDTH: "[333]"}}
    assert list(contents.orders) == ["Head"]


def test_smart_syncs_own_backup_has_it_too(window):
    """The zip it saves before a sync changes anything is one Import Settings
    restores."""
    AppSettings.set_sco_tablet_view(True)
    save_order(AppSettings.get_sco_orders_dir(), "Head", [LINE])
    contents = settings_profile.read_profile_zip(AppSettings.write_smart_sync_backup())
    assert set(contents.one_pc) == {TABLET} and list(contents.orders) == ["Head"]
