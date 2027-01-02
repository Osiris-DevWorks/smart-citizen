"""Overlay tab: SCO switches persist, and the start button mirrors the overlay.

What the tab looks like and its newer parts (4.0.1: the card, the rows, the
picture, the folded sections) are in ``test_overlay_tab_layout.py``.
"""
import pytest
from PyQt6.QtCore import Qt

from src.gui.overlay_tab import PAGE_SWITCHES, TELEMETRY_SWITCHES, OverlayTab
from src.gui.sco_cockpit import PAGES
from src.utils.json_settings import JsonSettings
from src.utils.settings import AppSettings

pytestmark = pytest.mark.unit


# The drawer tabs new in 4.0.0 start off; 3.0.1's stay on.
NEW_IN_4_0_0 = ("finder", "commodity", "ship", "player", "info")
# So does Controls (4.1.0), until Enable game controls turns it on, and Settings (5.0.0).
OFF_BY_DEFAULT = NEW_IN_4_0_0 + ("controls", "settings", "earnings", "notes")
FROM_3_0_1 = ("minerals", "crafting")
# Layouts (#631) was always shown before its switch (#646), so it starts on. So do
# the cockpit's pages (4.1.0), which show with Enable tablet tabs on overlay on.
ON_BY_DEFAULT = FROM_3_0_1 + ("layouts",) + PAGES


@pytest.fixture
def json_backend(tmp_path):
    saved = AppSettings._backend
    AppSettings._backend = JsonSettings(tmp_path / "config.json")
    yield AppSettings._backend
    AppSettings._backend = saved


def test_options_default_on_but_three_alerts_and_the_new_tabs(json_backend):
    # #523's alerts: the glow (the one there was) and the flash start on.
    # The drawer tabs new since 4.0.0 start off.
    off = {"alert_color", "alert_bigger", "alert_sound"} | {
        AppSettings.SCO_DRAWER_SECTION_PREFIX + name for name in OFF_BY_DEFAULT}
    for name in AppSettings.SCO_OPTION_SETTING:
        assert AppSettings.get_sco_option(name) is (name not in off), name


def test_a_checkbox_saves_its_option(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    assert set(tab._checks) == set(AppSettings.SCO_OPTION_SETTING)
    tab._checks["scan_decoder"].setChecked(False)
    assert AppSettings.get_sco_option("scan_decoder") is False
    assert AppSettings.get_sco_option("drawer") is True
    assert changed == [True]
    # A new tab reads the saved state back.
    assert not OverlayTab()._checks["scan_decoder"].isChecked()


def test_start_button_asks_and_set_running_only_mirrors(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    asked = []
    tab.overlay_toggled.connect(asked.append)
    tab._start_btn.click()
    assert asked == [True]
    tab.set_running(False)   # e.g. the overlay refused to start
    assert asked == [True] and not tab._start_btn.isChecked()


def test_refresh_styles_follows_a_theme_swap(qapp, json_backend, tmp_path, monkeypatch):
    tab = OverlayTab()
    monkeypatch.setattr("src.gui.overlay_tab.get_button_color", lambda role: "#123456")
    assert "#123456" not in tab._start_btn.styleSheet()
    tab.refresh_styles()
    assert "background-color: #123456" in tab._start_btn.styleSheet()


def test_the_wheel_scrolls_the_tab_over_every_drop_down(qapp, json_backend, tmp_path):
    from PyQt6.QtWidgets import QComboBox

    from src.gui.combo_box import NoScrollComboBox
    combos = OverlayTab().findChildren(QComboBox)
    assert len(combos) == 23 and all(isinstance(c, NoScrollComboBox) for c in combos)


def test_option_defaults_reach_settings_backups(json_backend):
    defaults = AppSettings.profile_default_values()
    for key, default in AppSettings.SCO_OPTION_SETTING.values():
        assert defaults[key] == default


def test_drawer_off_greys_out_its_sections(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    sections = [n for n in tab._checks if n.startswith("drawer_")]
    assert sections and all(tab._checks[n].isEnabled() for n in sections)
    tab._checks["drawer"].setChecked(False)
    assert not any(tab._checks[n].isEnabled() for n in sections)
    # Kept as they were, just greyed out.
    assert all(AppSettings.get_sco_option(n) is AppSettings.SCO_OPTION_SETTING[n][1]
               for n in sections)


def test_catalog_refresh_reads_only_changed_files(json_backend, tmp_path, monkeypatch):
    """MainWindow feeds the drawer from the English base.ini and the crafting
    index, and skips the re-read while neither file changed."""
    from types import SimpleNamespace

    from src.gui.main_window import MainWindow

    base = tmp_path / "base.ini"
    base.write_text("Journal_General_Mining_Compendium_Content=Beryl - Yela\n", encoding="utf-8")
    # Both files are named through the leaf getter, which makes no folder (#627).
    monkeypatch.setattr(AppSettings, "get_base_ini_leaf",
                        staticmethod(lambda language=None, channel=None: base))
    fed = []
    stub = SimpleNamespace(_sco_catalog_key=None, _sco_overlay=SimpleNamespace(
        drawer=SimpleNamespace(set_catalog=lambda m, c: fed.append(sorted(m)),
                               set_mining_parts=lambda parts: None,
                               break_section=SimpleNamespace(shown_hull=lambda: ""))),
        _show_battlestations_loadouts=lambda: None,
        _want_battlestations_loadout=lambda hull: None)
    MainWindow._refresh_sco_catalog(stub)
    MainWindow._refresh_sco_catalog(stub)
    assert fed == [["Beryl"]]
    base.write_text("Journal_General_Mining_Compendium_Content=Gold - Yela\n", encoding="utf-8")
    import os
    os.utime(base, ns=(1, 1))
    MainWindow._refresh_sco_catalog(stub)
    assert fed == [["Beryl"], ["Gold"]]


def test_tour_has_an_overlay_step_on_the_start_button():
    """The guided tour covers the Overlay: tutorial.json lists the step,
    numbered in order, and MainWindow wires it to the tab's start button."""
    import json
    import re
    from pathlib import Path
    from types import SimpleNamespace

    from src.gui.main_window import MainWindow

    steps = json.loads((Path(__file__).parent.parent / "assets" / "tutorial.json")
                       .read_text(encoding="utf-8"))["steps"]
    ids = [s["id"] for s in steps]
    assert ids.index("overlay") == ids.index("blueprint_tracker") + 1
    numbers = [int(re.match(r"(\d+)\.", s["title"])[1]) for s in steps[1:]]
    assert numbers == list(range(1, len(steps)))
    start_btn = object()
    stub = SimpleNamespace(overlay_tab=SimpleNamespace(_start_btn=start_btn))
    wiring = MainWindow._tutorial_step_wiring(stub)
    assert set(ids) <= set(wiring)
    assert wiring["overlay"]["target"]() is start_btn


def test_the_picture_moves_the_drawer(qapp, json_backend, tmp_path):
    """#584's eight places, picked on a picture of the screen since 4.0.1."""
    from PyQt6.QtTest import QTest
    assert AppSettings.get_sco_drawer_position() == "middle_right"
    tab = OverlayTab()
    picture = tab._picture
    assert set(picture.SPOTS) == set(AppSettings.SCO_DRAWER_POSITIONS) and len(picture.SPOTS) == 8
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    for position in AppSettings.SCO_DRAWER_POSITIONS:
        QTest.mouseClick(picture, Qt.MouseButton.LeftButton, pos=picture._spot(position).toPoint())
        assert AppSettings.get_sco_drawer_position() == position == picture._position
    assert len(changed) == 8
    QTest.mouseClick(picture, Qt.MouseButton.LeftButton, pos=picture.rect().center())
    assert len(changed) == 8                                  # no spot there
    assert OverlayTab()._picture._position == AppSettings.SCO_DRAWER_POSITIONS[-1]
    tab._checks["drawer"].setChecked(False)
    QTest.mouseClick(picture, Qt.MouseButton.LeftButton, pos=picture._spot("top_left").toPoint())
    assert AppSettings.get_sco_drawer_position() == AppSettings.SCO_DRAWER_POSITIONS[-1]


def test_bad_stored_position_reads_as_default(json_backend):
    json_backend.setValue(AppSettings.SCO_DRAWER_POSITION, "middle_center")
    assert AppSettings.get_sco_drawer_position() == "middle_right"


def test_set_option_mirrors_without_saving_or_emitting(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    tab.set_option("scan_decoder", False)   # the drawer's switch already saved it
    assert not tab._checks["scan_decoder"].isChecked()
    assert changed == [] and AppSettings.get_sco_option("scan_decoder") is True


def test_watched_minerals_round_trip(json_backend):
    assert AppSettings.get_sco_watched_minerals() == set()
    AppSettings.set_sco_watched_minerals({"iron", "beryl"})
    assert AppSettings.get_sco_watched_minerals() == {"iron", "beryl"}
    json_backend.setValue(AppSettings.SCO_WATCHED_MINERALS, "not json")
    assert AppSettings.get_sco_watched_minerals() == set()
    assert AppSettings.profile_default_values()[AppSettings.SCO_WATCHED_MINERALS] == "[]"


def test_drawer_scan_decoder_switch_saves_and_mirrors(qapp, json_backend, tmp_path):
    from types import SimpleNamespace

    from src.gui.main_window import MainWindow

    tab = OverlayTab()
    applied = []
    stub = SimpleNamespace(overlay_tab=tab, _apply_sco_options=lambda: applied.append(True))
    MainWindow._on_sco_scan_decoder_toggled(stub, False)
    assert AppSettings.get_sco_option("scan_decoder") is False
    assert not tab._checks["scan_decoder"].isChecked() and applied == [True]


class _RecordedWorker:
    started = []

    def __init__(self, log_path, since, loc_files=()):
        self.log_path, self.since, self.loc_files = log_path, since, loc_files
        self.blueprints_found = self

    def connect(self, _slot):
        pass

    def start(self):
        _RecordedWorker.started.append(self)


@pytest.mark.parametrize("channel, watched", [
    ("LIVE", True), ("HOTFIX", True), ("PTU", False), ("EPTU", False), ("TECH-PREVIEW", False),
])
def test_live_watch_only_on_scanned_channels(json_backend, tmp_path, monkeypatch, channel, watched):
    """#446: the owned set is shared, so test-server blueprints never reach it."""
    from types import SimpleNamespace

    from src.gui import main_window
    (tmp_path / channel).mkdir()
    monkeypatch.setattr(AppSettings, "get_active_channel", staticmethod(lambda: channel))
    monkeypatch.setattr(AppSettings, "get_channel_install_path",
                        staticmethod(lambda: str(tmp_path / channel)))
    monkeypatch.setattr(main_window, "LiveBlueprintLogWorker", _RecordedWorker)
    # #564: a record of what it was asked about. The real one reads the
    # settings and names files in the data folder.
    monkeypatch.setattr(main_window, "_blueprint_notification_files",
                        lambda ch, ch_dir: ("loc files for", ch, str(ch_dir)))
    _RecordedWorker.started = []
    # Strings loaded: the watch waits for them otherwise (#627).
    me = SimpleNamespace(_sco_log_worker=None, _on_sco_blueprints_found=lambda *a: None,
                         _known_item_names={"Agni"})
    main_window.MainWindow._start_sco_log_watcher(me)
    assert bool(_RecordedWorker.started) is watched
    assert (me._sco_log_worker is not None) is watched
    expected = [("loc files for", channel, str(tmp_path / channel))] if watched else []
    assert [w.loc_files for w in _RecordedWorker.started] == expected


def test_live_watch_survives_an_unreadable_install_path(json_backend, monkeypatch):
    """Python 3.11's Path.is_dir re-raises access denied; that must not crash."""
    from pathlib import Path
    from types import SimpleNamespace

    from src.gui import main_window

    def denied(self):
        raise PermissionError("denied")

    monkeypatch.setattr(AppSettings, "get_active_channel", staticmethod(lambda: "LIVE"))
    monkeypatch.setattr(AppSettings, "get_channel_install_path", staticmethod(lambda: "X:/LIVE"))
    monkeypatch.setattr(Path, "is_dir", denied)
    me = SimpleNamespace(_sco_log_worker=None, _known_item_names={"Agni"})  # strings loaded
    main_window.MainWindow._start_sco_log_watcher(me)
    assert me._sco_log_worker is None


def test_live_watch_leaves_the_scan_watermark_alone(json_backend, monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from src.gui import main_window
    me = SimpleNamespace(
        _owned_names_from_log=lambda raw: set(raw), _recompute_owned=lambda: None,
        _sco_overlay=None,
    )
    newest = datetime(2026, 10, 7, 20, 0, tzinfo=timezone.utc)
    main_window.MainWindow._on_sco_blueprints_found(me, ["Agni"], newest)
    assert "Agni" in AppSettings.get_owned_items()
    for channel in ("LIVE", "HOTFIX", "PTU"):
        assert AppSettings.get_blueprint_log_watermark(channel=channel) is None


def test_alerts_and_text_size_hang_under_the_scan_decoder(qapp, json_backend, tmp_path):
    """#523: the alerts and the text size are the scan label's, so they sit
    indented under its switch and grey out with it, kept as they were."""
    tab = OverlayTab()
    alerts = [n for n in tab._checks if n.startswith("alert_")]
    assert alerts == ["alert_glow", "alert_flash", "alert_color", "alert_bigger", "alert_sound"]
    assert tab._checks["alert_glow"].text() == "Glow"
    assert tab._alerts_box.title() == "Target minerals"
    assert all(tab._checks[n].isEnabled() for n in alerts) and tab._size_combo.isEnabled()
    tab._checks["scan_decoder"].setChecked(False)
    assert not any(tab._checks[n].isEnabled() for n in alerts)
    assert not (tab._size_combo.isEnabled() or tab._watch_btn.isEnabled()
                or tab._set_area_btn.isEnabled())
    assert tab._hotkey_edit.isEnabled()                       # the drawer's, not the decoder's
    assert AppSettings.get_sco_option("alert_glow") is True   # kept, just greyed out
    tab._checks["drawer"].setChecked(False)
    assert not tab._hotkey_edit.isEnabled()
    assert tab._picture.isEnabled() and not tab._picture._drawer     # it still opens larger


def test_scan_text_size_picker(qapp, json_backend, tmp_path):
    from src.gui.combo_box import NoScrollComboBox

    assert AppSettings.get_sco_label_size() == "medium"
    tab = OverlayTab()
    combo = tab._size_combo
    assert isinstance(combo, NoScrollComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Small", "Medium", "Large", "Extra large"]
    assert combo.currentData() == "medium"
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    combo.setCurrentIndex(AppSettings.SCO_LABEL_SIZES.index("large"))
    assert AppSettings.get_sco_label_size() == "large" and changed == [True]
    assert OverlayTab()._size_combo.currentData() == "large"
    json_backend.setValue(AppSettings.SCO_LABEL_SIZE, "huge")
    assert AppSettings.get_sco_label_size() == "medium"


def test_alert_sound_picker_and_preview(qapp, json_backend, tmp_path, monkeypatch):
    """The "Play sound" alert's sound: Smart Citizen's chime by default or a
    Windows sound, saved when picked, and a Test button that plays it."""
    from src.gui import sco_overlay
    from src.gui.combo_box import NoScrollComboBox

    assert AppSettings.get_sco_alert_sound() == "default"
    AppSettings.set_sco_option("alert_sound", True)
    tab = OverlayTab()
    combo = tab._sound_combo
    assert isinstance(combo, NoScrollComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Smart Citizen Default",
        "Voice: US, female", "Voice: US, male", "Voice: UK, female", "Voice: UK, male",
        "Voice: Australia, female", "Voice: Australia, male",
        "Voice: Ireland, female", "Voice: Ireland, male",
        "Voice: Nigeria, female", "Voice: Nigeria, male",
        "Windows Asterisk", "Windows Exclamation",
        "Windows Critical Stop", "Windows Default Beep", "Windows Notification"]
    assert tab._sound_preview.text() == "Test"
    played = []
    monkeypatch.setattr(sco_overlay, "play_alert_sound", played.append)
    tab._sound_preview.click()
    assert played == ["default"]
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    combo.setCurrentIndex(AppSettings.SCO_ALERT_SOUNDS.index("notification"))
    assert AppSettings.get_sco_alert_sound() == "notification" and changed == [True]
    tab._sound_preview.click()
    assert played == ["default", "notification"]
    assert OverlayTab()._sound_combo.currentData() == "notification"
    json_backend.setValue(AppSettings.SCO_ALERT_SOUND, "kazoo")
    assert AppSettings.get_sco_alert_sound() == "default"


def test_the_sound_picker_hangs_under_play_a_sound(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    parts = (tab._sound_combo, tab._sound_preview)
    assert AppSettings.get_sco_option("alert_sound") is False
    assert not any(w.isEnabled() for w in parts)            # sound alert off by default
    tab._checks["alert_sound"].setChecked(True)
    assert all(w.isEnabled() for w in parts)
    tab._checks["scan_decoder"].setChecked(False)
    assert not any(w.isEnabled() for w in parts)


def test_text_size_and_hotkey_reach_settings_backups(json_backend):
    defaults = AppSettings.profile_default_values()
    assert defaults[AppSettings.SCO_ALERT_SOUND] == "default"
    assert defaults[AppSettings.SCO_LABEL_SIZE] == "medium"
    assert defaults[AppSettings.SCO_DRAWER_HOTKEY] == ""


CTRL, ALT, SHIFT = (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier,
                    Qt.KeyboardModifier.ShiftModifier)


def _press(widget, key, modifiers=Qt.KeyboardModifier.NoModifier, virtual_key=0,
           release=True):
    """A key press as Windows delivers it: Qt's key (the character the layout
    makes), the modifiers held and the virtual key, then its release."""
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)[:2 if release else 1]:
        QApplication.sendEvent(widget, QKeyEvent(kind, key, modifiers, 0, virtual_key, 0, ""))


def test_hotkey_box_takes_combinations_and_refuses_others(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    edit = tab._hotkey_edit
    assert edit.sequence() == "" and AppSettings.get_sco_drawer_hotkey() == ""
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    # #523: where Ctrl+Alt is AltGr, Ctrl+Alt+O makes "ó", which the old box
    # took for the key and refused. The virtual key says O.
    _press(edit, Qt.Key.Key_Oacute, CTRL | ALT, 0x4F)
    assert AppSettings.get_sco_drawer_hotkey() == "Ctrl+Alt+O" and changed == [True]
    assert edit.text() == "Ctrl+Alt+O" and tab._hotkey_problem.isHidden()
    _press(edit, Qt.Key.Key_Exclam, CTRL | SHIFT, 0x31)        # Shift+1 makes "!"
    assert AppSettings.get_sco_drawer_hotkey() == "Ctrl+Shift+1"
    # A key Windows has no hotkey code for is not saved; the box goes back.
    _press(edit, Qt.Key.Key_Escape, CTRL, 0x1B)
    assert AppSettings.get_sco_drawer_hotkey() == "Ctrl+Shift+1" and len(changed) == 2
    assert edit.text() == "Ctrl+Shift+1" and not tab._hotkey_problem.isHidden()
    assert tab._hotkey_problem.text().startswith("This can't be used as a hotkey.")
    edit.clear_action.trigger()                                # the X in the box
    assert AppSettings.get_sco_drawer_hotkey() == "" and len(changed) == 3
    assert edit.text() == "" and tab._hotkey_problem.isHidden()
    assert OverlayTab()._hotkey_edit.sequence() == ""
    _press(edit, Qt.Key.Key_F9, virtual_key=0x78)
    assert OverlayTab()._hotkey_edit.text() == "F9"


def test_an_x_in_the_box_or_backspace_removes_the_hotkey(qapp, json_backend, tmp_path):
    """#523: every key pressed in the box is taken as the hotkey, so an X at its
    end is how a hotkey is removed, there only while one is saved. Tab does not
    get to it, so Backspace alone, which is no hotkey, does the same."""
    from PyQt6.QtCore import Qt as QtCoreQt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QToolButton

    tab = OverlayTab()
    edit = tab._hotkey_edit
    button = edit.findChild(QToolButton)
    tab.show()
    assert button.isHidden() and edit.clear_action.toolTip() == "Clear"
    for remove in (lambda: QTest.mouseClick(button, QtCoreQt.MouseButton.LeftButton),
                   lambda: _press(edit, Qt.Key.Key_Backspace, virtual_key=0x08)):
        _press(edit, Qt.Key.Key_O, CTRL | ALT, 0x4F)
        assert AppSettings.get_sco_drawer_hotkey() == "Ctrl+Alt+O" and button.isVisible()
        qapp.processEvents()
        assert edit.rect().contains(button.geometry())
        remove()
        assert AppSettings.get_sco_drawer_hotkey() == edit.text() == "" and button.isHidden()
    # Backspace with nothing to remove is no mistake, and with Ctrl it is a key like any.
    _press(edit, Qt.Key.Key_Backspace, virtual_key=0x08)
    assert tab._hotkey_problem.isHidden()
    _press(edit, Qt.Key.Key_F9, virtual_key=0x78)
    _press(edit, Qt.Key.Key_Backspace, CTRL, 0x08)
    assert edit.sequence() == "F9" and not tab._hotkey_problem.isHidden()
    tab._checks["drawer"].setChecked(False)
    assert not button.isEnabled()                               # greyed with the drawer
    tab.hide()
    assert OverlayTab()._hotkey_edit.clear_action.isVisible()   # a saved one


def test_hotkey_box_shows_held_modifiers_and_takes_every_key(qapp, json_backend, tmp_path):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    edit = OverlayTab()._hotkey_edit
    _press(edit, Qt.Key.Key_Control, CTRL, 0x11, release=False)
    _press(edit, Qt.Key.Key_Alt, CTRL | ALT, 0x12, release=False)
    assert edit.text() == "Ctrl+Alt+" and edit.sequence() == ""   # more keys can follow
    for key in (Qt.Key.Key_Alt, Qt.Key.Key_Control):
        QApplication.sendEvent(edit, QKeyEvent(QEvent.Type.KeyRelease, key,
                                               Qt.KeyboardModifier.NoModifier, 0, 0, 0, ""))
    assert edit.text() == ""                                   # let go: nothing recorded
    # Tab is a key here, not a focus move: alone it is refused (it needs
    # Ctrl, Alt or Win), with Ctrl it is recorded, and the box keeps the
    # focus both times. No app shortcut takes a key first.
    tab = edit.window()
    tab.show()
    edit.setFocus()
    qapp.processEvents()
    _press(edit, Qt.Key.Key_Tab, virtual_key=0x09)
    assert edit.sequence() == "" and edit.hasFocus() and not tab._hotkey_problem.isHidden()
    _press(edit, Qt.Key.Key_Tab, CTRL, 0x09)
    assert edit.sequence() == "Ctrl+Tab" and edit.hasFocus()
    tab.hide()
    override = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_S, CTRL, 0, 0x53, 0, "")
    QApplication.sendEvent(edit, override)
    assert override.isAccepted()
    # Nothing can be typed: a plain letter is refused, not text, and the box
    # goes back to the saved combination. An F key can stand alone.
    _press(edit, Qt.Key.Key_P, virtual_key=0x50)
    assert edit.sequence() == "Ctrl+Tab" and edit.text() == "Ctrl+Tab"
    _press(edit, Qt.Key.Key_F9, virtual_key=0x78)
    assert edit.sequence() == "F9"


def test_hotkey_box_takes_a_symbol_key(qapp, json_backend, tmp_path, monkeypatch):
    """#523: Ctrl+/ is saved by the symbol its key types on the player's
    layout (looked up through Windows, stood in for here)."""
    from src.gui import global_hotkey

    monkeypatch.setattr(global_hotkey, "layout_symbol", {0xBF: "/"}.get)
    monkeypatch.setattr(global_hotkey, "layout_symbol_key", {"/": 0xBF}.get)
    tab = OverlayTab()
    _press(tab._hotkey_edit, Qt.Key.Key_Slash, CTRL, 0xBF)
    assert AppSettings.get_sco_drawer_hotkey() == "Ctrl+/" and tab._hotkey_problem.isHidden()
    _press(tab._hotkey_edit, Qt.Key.Key_Slash, virtual_key=0xBF)   # alone: refused
    assert AppSettings.get_sco_drawer_hotkey() == "Ctrl+/" and not tab._hotkey_problem.isHidden()


def test_hotkey_box_without_a_virtual_key_uses_qt_key(qapp, json_backend, tmp_path):
    """A press with no Windows key (another platform, or sent by code) still
    records the keys Qt names."""
    edit = OverlayTab()._hotkey_edit
    _press(edit, Qt.Key.Key_O, CTRL | ALT)
    assert edit.sequence() == "Ctrl+Alt+O"
    _press(edit, Qt.Key.Key_Oacute, CTRL | ALT)                # no key to fall back on
    assert edit.sequence() == "Ctrl+Alt+O"


def test_every_option_sits_in_its_titled_box(qapp, json_backend, tmp_path):
    """#523's titled boxes, as 4.0.1 arranges them: the overlay's features, what
    a target mineral sets off, where the drawer sits and how it looks, and the
    two folded sections."""
    tab = OverlayTab()
    boxes = {"shows": tab._shows_box, "alerts": tab._alerts_box, "looks": tab._looks_box,
             "telemetry": tab._telemetry_box, "layouts": tab._layouts_box}
    assert [box.title() for box in boxes.values()] == [
        "Overlay features", "Target minerals", "Preview", "Game telemetry", "Saved layouts"]
    for name, check in tab._checks.items():
        home = ("alerts" if name.startswith("alert_") else
                "telemetry" if name in PAGE_SWITCHES else "shows")
        assert boxes[home].isAncestorOf(check), name
        if name in tab._places:
            assert boxes[home].isAncestorOf(tab._places[name]), name
    for home, widgets in {
            "shows": (tab._set_area_btn, *tab._gears.values()),
            "alerts": (tab._watching, tab._watch_btn, tab._sound_combo, tab._sound_preview),
            "looks": (tab._picture, tab._size_combo, tab._transparency_slider, tab._hotkey_edit,
                      tab._sample_btn),
            "telemetry": (tab._read_telemetry, tab._read_telemetry_hint,
                          tab._telemetry_status_label, tab._passphrase_row, tab._advanced,
                          tab._game_controls),
            "layouts": (tab._layout_list, tab._arrange_btn, tab._put_back_btn)}.items():
        for widget in widgets:
            assert boxes[home].isAncestorOf(widget)


def test_read_game_telemetry_is_a_switch_off_by_default(
        qapp, json_backend, tmp_path, english_ui):
    """#636: one checkbox, saved by the tab, announced on its own signal
    (MainWindow changes user.cfg and starts the reader), not one of the
    overlay's options."""
    from src.utils import i18n
    tab = OverlayTab()
    box = tab._read_telemetry
    assert box.text() == "Enable game telemetry" and not box.isChecked()
    assert AppSettings.get_sco_read_telemetry() is False
    assert "three lines to the game's user.cfg" in tab._read_telemetry_hint.text()
    assert "turning it off removes them" in tab._read_telemetry_hint.text()
    asked, changed = [], []
    tab.read_telemetry_toggled.connect(asked.append)
    tab.options_changed.connect(lambda: changed.append(True))
    box.click()
    assert asked == [True] and AppSettings.get_sco_read_telemetry() is True
    changed.clear()  # turning it on turned on Ship, Player and Info
    box.click()
    assert asked == [True, False] and AppSettings.get_sco_read_telemetry() is False
    assert changed == []
    AppSettings.set_sco_read_telemetry(True)
    again = OverlayTab()
    assert again._read_telemetry.isChecked()
    i18n.set_language("german")                 # english_ui puts English back
    again.retranslate_ui()
    assert again._read_telemetry.text() != "Enable game telemetry"


def test_the_telemetry_status_line_names_the_status_and_failed_files(
        qapp, json_backend, tmp_path, english_ui):
    from src.gui.sco_telemetry import STATUSES
    from src.utils.i18n import tr
    tab = OverlayTab()
    for status in STATUSES:
        tab.set_telemetry_status(status)
        assert tr(f"sco.telemetry_status_{status}") in tab._telemetry_status_label.text()
    tab.set_telemetry_status("waiting", [tmp_path / "LIVE" / "user.cfg"])
    assert str(tmp_path / "LIVE" / "user.cfg") in tab._telemetry_status_label.text()
    for status in ("no_feed", "unreadable"):                     # says what to do too
        tab.set_telemetry_status(status)
        assert tr(f"sco.telemetry_{status}") in tab._telemetry_status_label.text()
    tab.set_telemetry_status("waiting")
    assert tr("sco.telemetry_no_feed") not in tab._telemetry_status_label.text()


def test_the_three_telemetry_tabs_have_drawer_switches(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    for name in ("ship", "player", "info"):
        key = AppSettings.SCO_DRAWER_SECTION_PREFIX + name
        assert key in tab._checks and not tab._checks[key].isChecked()


def test_only_the_tabs_from_3_0_1_are_on_by_default(qapp, json_backend, tmp_path):
    prefix = AppSettings.SCO_DRAWER_SECTION_PREFIX
    tab = OverlayTab()
    for name in ON_BY_DEFAULT:
        assert AppSettings.get_sco_option(prefix + name), name
        assert tab._checks[prefix + name].isChecked(), name
    for name in OFF_BY_DEFAULT:
        assert not AppSettings.get_sco_option(prefix + name), name
        assert not tab._checks[prefix + name].isChecked(), name
    switches = {n[len(prefix):] for n in AppSettings.SCO_OPTION_SETTING if n.startswith(prefix)}
    assert switches == set(ON_BY_DEFAULT + OFF_BY_DEFAULT)


def test_a_new_tab_turned_on_stays_on(qapp, json_backend, tmp_path):
    key = AppSettings.SCO_DRAWER_SECTION_PREFIX + "commodity"
    OverlayTab()._checks[key].setChecked(True)
    assert AppSettings.get_sco_option(key)
    assert OverlayTab()._checks[key].isChecked()


def test_reading_telemetry_turns_on_ship_player_and_info(qapp, json_backend, tmp_path):
    tab = OverlayTab()
    changed = []
    tab.options_changed.connect(lambda: changed.append(True))
    tab._read_telemetry.setChecked(True)
    for key in TELEMETRY_SWITCHES:
        assert tab._checks[key].isChecked() and AppSettings.get_sco_option(key), key
    assert changed
    # Each can still be turned off, and turning the feed off leaves them.
    ship = AppSettings.SCO_DRAWER_SECTION_PREFIX + "ship"
    tab._checks[ship].setChecked(False)
    tab._read_telemetry.setChecked(False)
    assert not AppSettings.get_sco_option(ship)
    for name in ("player", "info"):
        assert AppSettings.get_sco_option(AppSettings.SCO_DRAWER_SECTION_PREFIX + name)


def test_a_refused_hotkey_shows_on_the_tab_and_the_status_bar(qapp, json_backend, tmp_path):
    from types import SimpleNamespace

    from src.gui.main_window import MainWindow

    tab = OverlayTab()
    shown = []
    stub = SimpleNamespace(overlay_tab=tab,
                           statusBar=lambda: SimpleNamespace(showMessage=shown.append))
    MainWindow._on_sco_hotkey_problem(stub, "taken")
    assert not tab._hotkey_problem.isHidden()
    assert tab._hotkey_problem.text().startswith("This hotkey isn't available")
    assert shown == [tab._hotkey_problem.text()]
    MainWindow._on_sco_hotkey_problem(stub, "")
    assert tab._hotkey_problem.isHidden() and len(shown) == 1


def test_apply_options_hands_the_overlay_its_size_and_hotkey(json_backend):
    from types import SimpleNamespace

    from src.gui.main_window import MainWindow

    AppSettings.set_sco_label_size("large")
    AppSettings.set_sco_result_place("tab")                      # #746
    AppSettings.set_sco_drawer_hotkey("Ctrl+Shift+O")
    AppSettings.set_sco_drawer_screen("a monitor")               # #680
    got = {}
    overlay = SimpleNamespace(
        set_options=lambda options: got.setdefault("options", options),
        drawer=SimpleNamespace(refresh_settings_page=lambda: None,
                               set_position=lambda p: got.setdefault("position", p),
                               set_open_size=lambda size: got.setdefault("open", size),
                               set_own_screen=lambda key: got.setdefault("screen", key),
                               set_hidden_readings=lambda h: got.setdefault("readings", h),
                               set_controls_allowed=lambda *on: got.setdefault("controls", on)),
        set_label_size=lambda s: got.setdefault("size", s),
        set_result_place=lambda p: got.setdefault("place", p),
        set_scan_area=lambda a: got.setdefault("area", a),
        set_alert_sound=lambda s: got.setdefault("sound", s),
        set_drawer_hotkey=lambda h: got.setdefault("hotkey", h),
        set_theme=lambda *theme: got.setdefault("theme", theme),
        set_scale_with_window=lambda on: got.setdefault("scale", on),
        is_running=lambda: False)
    AppSettings.set_sco_panel_opacity(45)
    AppSettings.set_sco_scale_with_window(True)
    AppSettings.set_sco_theme("drake")                           # #715
    AppSettings.set_sco_theme_follow_ship(True)
    AppSettings.set_sco_hidden_readings({"ship.power"})
    AppSettings.set_sco_drawer_width(500)
    me = SimpleNamespace(_sco_overlay=overlay,
                         _apply_sco_panel_opacity=lambda p: got.setdefault("opacity", p))
    me._apply_sco_drawer_size = lambda size: MainWindow._apply_sco_drawer_size(me, size)
    MainWindow._apply_sco_options(me)
    assert got["open"].width == 500                              # Overlay width
    assert (got["size"], got["hotkey"], got["sound"]) == ("large", "Ctrl+Shift+O", "default")
    assert got["opacity"] == 45                                  # #634
    assert got["place"] == "tab"                                 # #746
    assert got["screen"] == "a monitor"                          # #680
    assert got["readings"] == {"ship.power"}                     # Select readings
    assert got["theme"] == ("drake", True, "overlay")
    assert got["scale"] is True
    assert set(got["options"]) == set(AppSettings.SCO_OPTION_SETTING)


def test_channel_switch_restarts_the_live_watch(monkeypatch):
    from unittest.mock import MagicMock

    from src.gui import main_window
    monkeypatch.setattr(main_window, "AppSettings", MagicMock())
    me = MagicMock()
    me._check_p4k_freshness.return_value = False
    main_window.MainWindow._on_channel_changed(me, "PTU")
    me._stop_sco_log_watcher.assert_called_once_with()
    me._apply_sco_options.assert_called_once_with()


def test_the_battlestations_box_links_waits_and_unlinks(qapp, json_backend, english_ui):
    from src.utils.i18n import tr
    tab = OverlayTab()
    asked = []
    tab.battlestations_link_requested.connect(lambda: asked.append("link"))
    tab.battlestations_cancel_requested.connect(lambda: asked.append("cancel"))
    tab.battlestations_unlink_requested.connect(lambda: asked.append("unlink"))
    button = tab._battlestations_btn
    assert tab._battlestations_label.text() == tr("overlay.battlestations_not_linked")
    button.click()
    tab.set_battlestations(tab.BS_WAITING)
    button.click()
    tab.set_battlestations(tab.BS_UNLINKED, failure="timeout")
    assert tab._battlestations_problem.text() == tr("overlay.battlestations_failed_timeout")
    tab.set_battlestations(tab.BS_LINKED, "Osiris")
    assert tab._battlestations_label.text() == tr("overlay.battlestations_linked", name="Osiris")
    assert button.text() == tr("overlay.battlestations_unlink")
    button.click()
    assert asked == ["link", "cancel", "unlink"]
    tab.deleteLater()
