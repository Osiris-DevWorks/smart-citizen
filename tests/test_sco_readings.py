"""4.0.0: choosing which readings the SCO drawer's Ship, Player and Info tabs
show. The catalogue (``sco_telemetry.READINGS``), the saved hidden set, each
tab hiding what is unticked, the gear's picker, the drawer passing it on and
the Overlay tab's Select readings window."""
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QToolButton

from src.gui import sco_telemetry as gt
from src.gui.overlay_tab import OverlayTab, ReadingsDialog
from src.gui.sco_telemetry import (
    READINGS, InfoSection, PlayerSection, ReadingsTree, ShipSection, group_leaves,
    reading_id, tab_leaves,
)
from src.utils import i18n
from src.utils.i18n import tr
from src.utils.sc_telemetry import (
    ContractInfo, GameInfo, PlayerState, ShipState, TelemetrySnapshot,
)
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit]

LANGUAGES = sorted(path.parent.name for path in (
    Path(__file__).parent.parent / "languages").glob("*/ui.json"))

SHIP = ShipState(name="Cutlass Black", manufacturer="Drake", master_mode="nav", speed=212.0,
                 g_force=1.5, shields=0.9, shield_faces=(0.9, 0.8, 1.0, 0.7), hull=0.8,
                 hydrogen_fuel=0.6, boost=0.4, landed=False, gear="retracted", lights_on=True,
                 decoys=12, noise=6, lights=(("Fuel", gt.LIGHT_MINOR),),
                 power=(("engines", True), ("weapons", False)))
PLAYER = PlayerState(name="Osiris", operator_mode="flight", wallet=125000,
                     location=("Stanton", "Hurston"), vitals=(("health", 0.8),),
                     heart_rate=80.0,
                     contract=ContractInfo(title="Deliver", giver="Covalex", objective="Go",
                                           done=1, total=3))
GAME = GameInfo(state="in_game", fps=60.0, ping_ms=35.0, server_fps=30.0, shard="pub_1")
SNAPSHOT = TelemetrySnapshot(SHIP, PLAYER, GAME)


@pytest.fixture
def json_backend(tmp_path):
    from src.utils.json_settings import JsonSettings
    saved = AppSettings._backend
    AppSettings._backend = JsonSettings(tmp_path / "config.json")
    yield AppSettings._backend
    AppSettings._backend = saved


@pytest.fixture
def sections(qapp, english_ui):
    made = [ShipSection(), PlayerSection(), InfoSection()]
    for section in made:
        section.set_status(gt.STATUS_LIVE)
        section.set_state(SNAPSHOT)
        section.show()
    yield made
    for section in made:
        section.hide()
        section.deleteLater()


def _shown(widget) -> bool:
    return not widget.isHidden()


class TestCatalogue:
    def test_three_tabs_with_unique_ids(self):
        assert set(READINGS) == {"ship", "player", "info"}
        for tab in READINGS:
            leaves = tab_leaves(tab)
            assert len(leaves) == len(set(leaves))
            assert all(leaf.startswith(tab + ".") and "," not in leaf for leaf in leaves)

    def test_every_label_has_english_text(self, english_ui):
        english = json.loads(Path("languages/english/ui.json").read_text(encoding="utf-8"))
        for tab, groups in READINGS.items():
            for _group, key, rows in groups:
                for label in (key,) + tuple(row_key for _row, row_key in rows):
                    if label:                       # "" is the app's own name
                        section, name = label.split(".")
                        assert name in english[section], label

    def test_new_keys_translated_in_every_language(self):
        keys = [name for name in json.loads(Path("languages/english/ui.json").read_text(
            encoding="utf-8"))["sco"] if name.startswith("readings_")]
        keys = [("sco", name) for name in keys] + [
            ("overlay", name) for name in ("choose_readings", "choose_readings_title",
                                           "choose_readings_close")]
        for folder in Path("languages").iterdir():
            if not (folder / "ui.json").exists() or folder.name == "english":
                continue
            strings = json.loads((folder / "ui.json").read_text(encoding="utf-8"))
            if set(strings) <= {"_comment"}:
                continue
            for section, name in keys:
                leaf = strings[section][name]
                assert leaf["ht"] or leaf["at"], (folder.name, name)

    def test_group_leaves(self):
        assert group_leaves("ship", "lights") == ("ship.lights",)
        assert group_leaves("ship", "levels") == tuple(
            reading_id("ship", "levels", name) for name in gt.LEVEL_BARS)


class TestSetting:
    def test_empty_by_default_and_saved_sorted(self, json_backend):
        assert AppSettings.get_sco_hidden_readings() == frozenset()
        AppSettings.set_sco_hidden_readings({"ship.power.engines", "info.clock.au"})
        assert AppSettings.get_sco_hidden_readings() == {"ship.power.engines", "info.clock.au"}
        assert json_backend.value(AppSettings.SCO_HIDDEN_READINGS) == \
            "info.clock.au,ship.power.engines"
        AppSettings.set_sco_hidden_readings(())
        assert AppSettings.get_sco_hidden_readings() == frozenset()

    def test_travels_with_a_settings_backup(self):
        assert AppSettings.SCO_HIDDEN_READINGS not in AppSettings.PROFILE_EXCLUDE_KEYS
        assert AppSettings.profile_default_values()[AppSettings.SCO_HIDDEN_READINGS] == ""


class TestShip:
    def test_everything_shows_by_default(self, sections):
        ship = sections[0]
        assert ship.message == ""
        _caps, bars, _figs, _key = ship._levels
        assert _shown(bars["boost"]) and _shown(ship._power_heading) and _shown(ship._rose)
        assert ship._speed_caption.text() == tr("sco.telemetry_g_force", g="1.5")

    def test_g_force_caption_has_no_speed_unit(self, sections):
        # #681: "m/s   1.0 G" read as the G-force being in m/s.
        caption = sections[0]._speed_caption.text()
        assert "m/s" not in caption
        assert caption.startswith(tr("sco.readings_g_force")) and caption.endswith("1.5 G")

    def test_a_hidden_reading_and_group_go(self, sections):
        ship = sections[0]
        ship.set_hidden_readings({"ship.levels.boost", *group_leaves("ship", "power"),
                                  "ship.shields.faces", "ship.header.mode", "ship.lights"})
        captions, bars, figures, _key = ship._levels
        assert not any(_shown(w) for w in (captions["boost"], bars["boost"], figures["boost"]))
        assert _shown(bars["hull"])
        assert not _shown(ship._power_heading)
        assert not any(_shown(w) for pair in ship._power.values() for w in pair)
        assert not _shown(ship._rose) and _shown(ship._shields)
        assert not _shown(ship._mode) and _shown(ship._name)
        assert not _shown(ship._lights_box)
        # Back again: a frame later still shows them.
        ship.set_hidden_readings(())
        assert _shown(bars["boost"]) and _shown(ship._power_heading) and _shown(ship._mode)
        assert _shown(ship._lights_box)

    def test_state_line_keeps_only_ticked_parts(self, sections):
        ship = sections[0]
        ship.set_hidden_readings({"ship.state.decoys", "ship.state.noise"})
        text = ship._state.text()
        assert tr("sco.telemetry_flying") in text and "decoys" not in text
        ship.set_hidden_readings({reading_id("ship", "state", part)
                                  for part in ShipSection.STATE_PARTS})
        assert not _shown(ship._state) and not _shown(ship._state_heading)

    def test_g_force_without_speed_and_speed_without_g_force(self, sections):
        ship = sections[0]
        ship.set_hidden_readings({"ship.speed.g_force"})
        assert ship._speed_caption.text() == tr("sco.readings_speed")
        ship.set_hidden_readings({"ship.speed.speed"})
        assert not _shown(ship._speed)
        assert ship._speed_caption.text() == tr("sco.telemetry_g_force", g="1.5")
        ship.set_hidden_readings(group_leaves("ship", "speed"))
        assert not _shown(ship._speed_caption)

    def test_all_hidden_says_so(self, sections):
        ship = sections[0]
        ship.set_hidden_readings(tab_leaves("ship"))
        assert ship.message == tr("sco.readings_all_hidden")
        # A status message still comes first.
        ship.set_status(gt.STATUS_OFF)
        assert ship.message == tr("sco.telemetry_off")


def test_a_groups_heading_sits_in_its_box(sections):
    # heading(layout) once fell back to the tab's own layout when handed an
    # empty one (an empty QLayout is falsy), so these headings showed outside
    # their groups.
    ship, player, _info = sections
    assert ship._lights_heading.parent() is ship._lights_box
    assert ship._quantum_heading.parent() is ship._quantum_box
    assert player._contract_heading.parent() is player._contract_box


class TestPlayerAndInfo:
    def test_player_rows_and_groups(self, sections):
        player = sections[1]
        player.set_hidden_readings({"player.wallet", "player.where.zone",
                                    *group_leaves("player", "vitals"), "player.contract.done",
                                    "player.header.mode"})
        assert not _shown(player._wallet) and not _shown(player._wallet_caption)
        assert not _shown(player._where.values["zone"]) and _shown(player._where.values["where"])
        assert not _shown(player._vitals_heading)
        assert not _shown(player._contract.values["done"])
        assert _shown(player._contract.values["from"])
        assert not _shown(player._mode) and _shown(player._name)
        player.set_hidden_readings(group_leaves("player", "contract"))
        assert not _shown(player._contract_box)

    def test_info_groups(self, sections):
        info = sections[2]
        info.set_hidden_readings({*group_leaves("info", "hangar"), "info.clock.au",
                                  "info.game.ping"})
        assert not _shown(info._hangar_heading) and not _shown(info._hangar_state)
        assert not any(_shown(light) for light in info._hangar_lights)
        assert not _shown(info._regions["au"]) and _shown(info._regions["eu"])
        assert not any(_shown(w) for w in info._cities["sydney"])
        assert not _shown(info._game.values["ping"]) and _shown(info._game.values["fps"])
        info.set_hidden_readings(tab_leaves("info"))
        assert info.message == tr("sco.readings_all_hidden")


class TestPicker:
    def test_a_group_box_ticks_its_rows_and_keeps_other_tabs(self, qapp, english_ui):
        tree = ReadingsTree("ship")
        tree.set_hidden({"player.wallet"})
        got = []
        tree.changed.connect(got.append)
        tree._items["ship.power"].setCheckState(0, Qt.CheckState.Unchecked)
        assert got[-1] == {"player.wallet", *group_leaves("ship", "power")}
        assert tree._items["ship.power"].checkState(0) == Qt.CheckState.Unchecked
        tree._items["ship.power.engines"].setCheckState(0, Qt.CheckState.Checked)
        assert "ship.power.engines" not in got[-1]
        assert tree._items["ship.power"].checkState(0) == Qt.CheckState.PartiallyChecked
        tree.show_all()
        assert got[-1] == {"player.wallet"}
        tree.deleteLater()

    def test_set_hidden_is_quiet(self, qapp, english_ui):
        tree = ReadingsTree("info")
        got = []
        tree.changed.connect(got.append)
        tree.set_hidden({"info.clock.local"})
        assert got == []
        assert tree._items["info.clock.local"].checkState(0) == Qt.CheckState.Unchecked
        tree.deleteLater()

    def test_the_gear_opens_this_tabs_list_and_announces_ticks(self, sections):
        ship = sections[0]
        got = []
        ship.readings_changed.connect(got.append)
        ship.open_picker()
        popup = ship._popup
        assert popup.isVisible() and popup.tree.tab == "ship"
        assert popup._title.text() == tr("sco.readings_title", tab=tr("overlay.drawer_ship"))
        popup.tree._items["ship.levels.boost"].setCheckState(0, Qt.CheckState.Unchecked)
        assert got == [frozenset({"ship.levels.boost"})]
        assert ship.hidden_readings == {"ship.levels.boost"}
        assert not _shown(ship._levels[1]["boost"])
        # A change from elsewhere reaches the open list.
        ship.set_hidden_readings(())
        assert popup.tree._items["ship.levels.boost"].checkState(0) == Qt.CheckState.Checked
        popup.hide()

    def test_gear_never_takes_focus(self, sections):
        for section in sections:
            assert section._gear.focusPolicy() == Qt.FocusPolicy.NoFocus
            assert section._gear.toolTip() == tr("sco.readings_choose")


class TestDrawer:
    def test_drawer_passes_the_set_both_ways(self, qapp, tmp_profile, english_ui):
        from src.gui.sco_overlay import BlueprintDrawer
        drawer = BlueprintDrawer()
        got = []
        drawer.readings_changed.connect(got.append)
        drawer.set_hidden_readings({"info.clock.na"})
        assert all(s.hidden_readings == {"info.clock.na"}
                   for s in (drawer.ship, drawer.player, drawer.info))
        drawer.player.readings_changed.emit(frozenset({"player.wallet"}))
        assert got == [frozenset({"player.wallet"})]
        drawer.deleteLater()


class TestOverlayTab:
    def test_choose_readings_opens_the_three_lists(self, qapp, json_backend, english_ui):
        AppSettings.set_sco_hidden_readings({"ship.lights"})
        tab = OverlayTab()
        # A gear on each one's row, as on the drawer's own tabs (4.0.1).
        assert list(tab._gears) == ["drawer_ship", "drawer_player", "drawer_info"]
        assert {g.toolTip() for g in tab._gears.values()} == {tr("overlay.choose_readings")}
        got = []
        tab.readings_changed.connect(got.append)
        tab._checks["drawer_player"].setChecked(True)
        tab._gears["drawer_player"].click()
        dialog = tab._readings_dialog
        assert isinstance(dialog, ReadingsDialog) and dialog.isVisible()
        assert dialog._tabs.currentWidget() is dialog.trees["player"]
        tab.open_readings("info")
        assert dialog._tabs.currentWidget() is dialog.trees["info"]
        assert [dialog._tabs.tabText(i) for i in range(3)] == [
            tr("overlay.drawer_ship"), tr("overlay.drawer_player"), tr("overlay.drawer_info")]
        assert dialog.trees["ship"]._items["ship.lights"].checkState(0) == Qt.CheckState.Unchecked
        dialog.trees["info"]._items["info.app.channel"].setCheckState(0, Qt.CheckState.Unchecked)
        assert got == [frozenset({"ship.lights", "info.app.channel"})]
        # Every list keeps the whole set, so a tick on another tab keeps it.
        assert dialog.trees["player"].hidden == {"ship.lights", "info.app.channel"}
        tab.set_hidden_readings(())
        assert dialog.trees["ship"]._items["ship.lights"].checkState(0) == Qt.CheckState.Checked
        dialog.close()
        tab.deleteLater()

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_the_three_names_show_whole(self, qapp, english_ui, language):
        """The window is as wide as they need, also when the language changes
        while it is open: arrows would cover the last one."""
        dialog = ReadingsDialog(())
        dialog.show()
        for name in (language, "english", language):
            i18n.set_language(name)
            dialog.retranslate_ui()
            QTest.qWait(20)
            names = dialog._tabs.tabBar()
            assert names.tabRect(2).right() < names.width(), [names.tabText(i) for i in range(3)]
            assert not any(arrow.isVisible() for arrow in names.findChildren(QToolButton))
        dialog.close()
        dialog.deleteLater()


def test_main_window_saves_and_spreads_a_change(json_backend):
    from src.gui.main_window import MainWindow
    window = MagicMock()
    MainWindow._set_sco_hidden_readings(window, frozenset({"ship.power.weapons"}))
    assert AppSettings.get_sco_hidden_readings() == {"ship.power.weapons"}
    window.overlay_tab.set_hidden_readings.assert_called_once_with({"ship.power.weapons"})
    window._sco_overlay.drawer.set_hidden_readings.assert_called_once_with(
        {"ship.power.weapons"})
