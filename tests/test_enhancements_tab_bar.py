"""The bar on top of the Enhancements tab (4.0.1).

It says how the enhancements stand, by name what waits, and has one button for
the next step there is: Generate Enhancements, or Apply Enhancements when only
that is left. Before, four buttons (Apply for the categories, Save Tag Changes,
Generate Enhancements and the toolbar's Apply) each did a part of it.

``TestTheBar`` and the tests of its names drive a real tab on a real generated
set (``tests/enhancement_set.py``), the flows the real MainWindow methods on a
stub, and ``TestTheRealWindow`` a whole window (``tests/gui_window.py``).
"""
from __future__ import annotations

import ast
import inspect
import re
import textwrap
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QColor

from src.gui import main_window
from src.gui.enhancements_tab import (
    FORGE_OUTDATED, GENERAL_TAGS, MISSION_FIELDS, SCANNING_TAG, EnhancementsTab,
)
from src.gui.enhancements_widgets import Meter
from src.gui.main_window import MainWindow
from src.gui.tab_pieces import BUSY, GOOD, IDLE, WAITING, wrapped_tip
from src.gui.theme import (
    THEME_DARK, THEME_LIGHT, THEME_ODW, THEME_SCLE, get_progress_chunk_color,
    get_progress_groove_color,
)
from src.utils import i18n
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.tag_builder import CATEGORIES
from tests.enhancement_set import write_generated_set
from tests.event_loop import pump_until
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit]


@pytest.fixture
def tab(tmp_profile, qapp, english_ui):
    """A tab with nothing left to generate, and the apply state not known yet."""
    write_generated_set()
    return EnhancementsTab()


def shown(tab) -> SimpleNamespace:
    """What the bar says and offers."""
    generate, apply = tab._generate_enhancements_btn, tab._apply_btn
    assert generate.isHidden() is not apply.isHidden(), "one button at a time"
    button = apply if generate.isHidden() else generate
    return SimpleNamespace(
        look=tab._bar.look(), title=tab._bar_title.text(),
        line="" if tab._bar_line.isHidden() else tab._bar_line.text(),
        button=button.text(), lit=button.isEnabled(), tip=button.toolTip(),
        meter=not tab._meter.isHidden())


class TestTheBar:
    def test_first_start(self, tmp_profile, qapp, english_ui):
        bar = shown(EnhancementsTab())
        assert (bar.look, bar.title, bar.line) == (
            IDLE, tr("enhancements.forge_status_not_extracted"), "")
        assert (bar.button, bar.lit) == ("Generate Enhancements", True)
        assert bar.tip == wrapped_tip(tr("enhancements.generate_enabled_tooltip"))

    def test_the_game_was_patched(self, tab, monkeypatch):
        tab.set_apply_due(False)
        monkeypatch.setattr(tab, "_read_forge_state", lambda: FORGE_OUTDATED)
        tab.refresh_forge_status()
        bar = shown(tab)
        assert (bar.look, bar.title, bar.line) == (
            WAITING, tr("enhancements.forge_status_outdated"), "")
        assert (bar.button, bar.lit) == ("Generate Enhancements", True)

    @pytest.mark.parametrize("due", [False, True, None])
    def test_a_change_names_itself_whatever_the_apply_state(self, tab, due):
        tab.set_apply_due(due)
        tab._mission_field_checkboxes["cooldown"].click()
        tab._ships_per_type_combo.setCurrentIndex(0)
        bar = shown(tab)
        assert (bar.look, bar.title, bar.line) == (
            WAITING, "Unapplied Changes", "Cooldown, Ships per type")
        assert (bar.button, bar.lit) == ("Generate Enhancements", True)

    def test_only_the_apply_is_left(self, tab):
        tab.set_apply_due(True)
        bar = shown(tab)
        assert (bar.look, bar.title, bar.line) == (WAITING, "Unapplied Changes", "")
        assert (bar.button, bar.lit) == ("Apply Enhancements", True)
        assert bar.tip == wrapped_tip(tr("toolbar.apply_enabled_tooltip"))

    def test_all_done(self, tab):
        tab.set_apply_due(False)
        bar = shown(tab)
        assert (bar.look, bar.title, bar.line) == (
            GOOD, tr("enhancements.forge_status_up_to_date"),
            "Already applied: the game matches your current settings.")
        assert (bar.button, bar.lit) == ("Generate Enhancements", False)
        assert bar.tip == wrapped_tip(tr("enhancements.generate_disabled_tooltip"))

    def test_while_the_apply_state_is_not_known_it_says_nothing_of_it(self, tab):
        bar = shown(tab)
        assert (bar.look, bar.line, bar.lit) == (GOOD, "", False)

    def test_a_running_job(self, tab):
        """The job by its title, its message until it reports, then the first
        line of what it reports, beside the meter."""
        tab.set_apply_due(True)
        tab._stats_prepend_check.click()
        tab.set_changes_locked(True, "locked")
        tab.set_operation_running("Generating…", "Generating Enhancements")
        bar = shown(tab)
        assert (bar.look, bar.title, bar.line) == (
            BUSY, "Generating Enhancements", "Generating…")
        assert (bar.button, bar.lit, bar.meter) == ("Generate Enhancements", False, True)
        assert bar.tip == wrapped_tip("Generating…")
        assert tab._meter.maximum() == 0                     # moving: nothing counted yet

        tab.show_progress(3, 10, "Ships\nand a second line the pop-up has room for")
        assert shown(tab).line == "Ships"
        assert (tab._meter.value(), tab._meter.maximum()) == (3, 10)
        tab._stats_prepend_check.click()
        tab.set_apply_due(False)
        assert shown(tab).line == "Ships", "nothing that changes meanwhile takes its place"

        tab.set_changes_locked(False)
        tab.set_operation_idle(True)
        bar = shown(tab)
        assert (bar.look, bar.meter) == (GOOD, False)
        tab.show_progress(9, 10, "late")                     # still queued as it ended
        assert shown(tab).line == bar.line

    def test_an_extraction_of_the_strings_only_locks(self, tab):
        """The global.ini extraction has nothing to report here."""
        tab.set_changes_locked(True, "locked")
        bar = shown(tab)
        assert (bar.look, bar.title, bar.line, bar.lit, bar.meter) == (
            BUSY, tr("extract.p4k_extraction_title"), "locked", False, False)

    def test_a_language_switch_renews_every_state(self, tab):
        tab._mission_field_checkboxes["cooldown"].click()
        i18n.set_language("german")
        tab.retranslate_ui()
        bar = shown(tab)
        assert bar.title == tr("dialogs.unapplied_changes_title") != "Unapplied Changes"
        assert bar.line == tr("enhancements.mission_field_cooldown") != "Cooldown"
        assert bar.button == tr("enhancements.generate_btn") != "Generate Enhancements"


# -- what it names -------------------------------------------------------------------------

def _short(key: str) -> str:
    """A text without the brackets that end it."""
    return re.sub(r" \(.*\)$", "", tr(key))


def _changes(tab) -> dict:
    """Each setting on the tab that counts from the next generation on, by its
    settings key: a change of it and the name the bar must give it."""
    titles = tab._titles_page._title_tag_checkboxes
    changes = {
        AppSettings.STATS_PREPEND: (tab._stats_prepend_check.click, "stats_prepend_cb"),
        AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES: (
            tab._standardize_ship_names_check.click, "standardize_ship_names_cb"),
        AppSettings.RS_ORE_NAME_ANNOTATIONS: (
            tab._rs_ore_name_annotations_check.click, "rs_ore_name_annotations_cb"),
        AppSettings.SHIPS_PER_TYPE: (
            lambda: tab._ships_per_type_combo.setCurrentIndex(2), "ships_per_type_label"),
        AppSettings.TAG_ANNOTATE_MISSION_DESCS: (
            tab._annotate_mission_descs_cb.click, "annotate_mission_descs_cb"),
        AppSettings.MISSION_HEADER_EM_TAG: (
            lambda: tab._header_em_buttons._buttons["EM4"].click(), "mission_labels_group"),
    }
    for field, key in MISSION_FIELDS:
        changes[AppSettings._MISSION_FIELD_SETTING[field]] = (
            tab._mission_field_checkboxes[field].click, key)
    for tag, key in (*GENERAL_TAGS, SCANNING_TAG):
        changes[AppSettings._MISSION_TITLE_TAG_SETTING[tag]] = (titles[tag].click, key)

    def type_in(box):
        def change():
            box.setText("OTHER")
            box.editingFinished.emit()
        return change

    for name, box in tab._header_inputs.items():
        changes[AppSettings._MISSION_HEADER_SETTING[name]] = (type_in(box), "mission_labels_group")
    changes[AppSettings.REP_XP_LABEL] = (type_in(tab._rep_xp_label_input), "mission_labels_group")
    return {setting: (change, f"enhancements.{key.removeprefix('enhancements.')}")
            for setting, (change, key) in changes.items()}


# Woven in on load, as [Owned] is, so nothing is generated for it.
NOT_GENERATED = AppSettings._MISSION_TITLE_TAG_SETTING[AppSettings.MISSION_TITLE_TAG_BP_COMPLETE]


class TestTheFilesOnDisk:
    """The bar was green over a set that was no longer there: told to read the
    disk again, it only looked at the DataForge cache."""

    @staticmethod
    def _delete(category: str) -> None:
        for name in EnhancementsTab._files_for_category(category):
            (AppSettings.get_enhancements_dir() / name).unlink()

    def test_a_file_that_is_gone_is_to_be_generated(self, tab):
        assert shown(tab).look == GOOD
        self._delete("ships")
        tab.refresh_enhancements_status()
        bar = shown(tab)
        assert (bar.look, bar.line, bar.button, bar.lit) == (
            WAITING, "Ships", "Generate Enhancements", True)
        assert tab._enhancements_checkboxes["ships"].is_waiting()

    def test_not_one_of_a_category_that_is_off(self, tab):
        journal = tab._enhancements_checkboxes["journal"]
        journal.setChecked(False)
        tab.apply_pending_category_changes()
        tab.refresh_enhancements_status()
        assert shown(tab).look == GOOD
        # Ticked and not saved it lights Generate by itself, and put back it
        # leaves nothing behind.
        journal.setChecked(True)
        tab.refresh_enhancements_status()
        assert shown(tab).line == "Journal"
        journal.setChecked(False)
        assert shown(tab).look == GOOD

    def test_all_of_them(self, tab):
        for category in AppSettings.ENHANCEMENT_LABELS:
            self._delete(category)
        tab.refresh_enhancements_status()
        assert shown(tab).line == ", ".join(AppSettings.ENHANCEMENT_LABELS.values())


class TestWhatItNames:
    def test_every_setting_of_a_generation_has_a_name(self, tab):
        """A setting added to a generation later needs a line in
        _setting_names, or the bar lights up and says nothing."""
        tags = {AppSettings.tag_config_key(category) for category in CATEGORIES}
        settings = set(AppSettings.generation_settings())
        assert tags < settings
        assert settings - tags == set(_changes(tab)) - {NOT_GENERATED}
        assert settings - tags <= {key for key, _name in tab._setting_names()}

    def test_each_by_its_name_on_the_page(self, tab):
        """Changed one at a time, each is named, and nothing else is."""
        for setting, (change, key) in _changes(tab).items():
            change()
            assert shown(tab).line == ("" if setting == NOT_GENERATED else _short(key)), setting
            AppSettings.set_generated_with(AppSettings.generation_settings())
            AppSettings.set_tag_config_stamp(tab._live_tag_config_fingerprint())
            tab.refresh_enhancements_dirty_state()
            tab.refresh_tag_builder_dirty_state()
            assert shown(tab).look == GOOD, setting

    def test_a_change_put_back_is_none(self, tab):
        """It used to light Generate for good."""
        box = tab._mission_field_checkboxes["spawns"]
        box.click()
        assert shown(tab).line == "Hostiles"
        box.click()
        assert shown(tab).look == GOOD

    def test_the_tags(self, tab):
        page = tab._tag_builder_pages["missiles"]
        page._rows[1].enable_cb.click()
        assert shown(tab).line == "Tag Builder"
        tab._titles_page._mt_abbrev_boxes["cargo"].click()
        assert shown(tab).line == "Hauling Missions, Tag Builder"
        page._rows[1].enable_cb.click()
        assert shown(tab).line == "Hauling Missions"
        tab._titles_page._mt_abbrev_boxes["cargo"].click()
        assert shown(tab).look == GOOD

    def test_a_tag_is_to_be_saved_with_every_category_off_too(self, tab):
        """There is no set then that it could be behind, so it counted for
        nothing: no button saved it, and a restart had forgotten it."""
        for box in tab._enhancements_checkboxes.values():
            box.setChecked(False)
        tab.apply_pending_category_changes()
        assert shown(tab).look == GOOD
        picker = tab._tag_builder_pages["components"].sep_combo
        before = picker.currentIndex()
        picker.setCurrentIndex(picker.findData("none"))
        bar = shown(tab)
        assert (bar.look, bar.line, bar.button, bar.lit) == (
            WAITING, "Tag Builder", "Generate Enhancements", True)
        assert tab._kind_buttons.is_waiting("components") and tab._tag_builder_group.is_waiting()
        picker.setCurrentIndex(before)
        assert shown(tab).look == GOOD

        picker.setCurrentIndex(picker.findData("none"))
        tab._generate_enhancements_btn.click()
        tab.refresh_tag_builder_dirty_state()                # as the run's end does
        assert shown(tab).look == GOOD
        again = EnhancementsTab()._tag_builder_pages["components"]
        assert again.sep_combo.currentData() == "none"

    def test_the_categories(self, tab):
        boxes = tab._enhancements_checkboxes
        boxes["journal"].click()
        bar = shown(tab)                                     # unticked: only to be applied
        assert (bar.line, bar.button) == ("Journal", "Apply Enhancements")
        boxes["journal"].click()
        assert shown(tab).look == GOOD

        for name in AppSettings.ENHANCEMENT_CATEGORY_FILES["gear"]:
            (AppSettings.get_enhancements_dir() / AppSettings.ENHANCEMENTS_FILES[name]).unlink()
        tab.refresh_enhancements_dirty_state()
        tab._mission_field_checkboxes["ace"].click()
        bar = shown(tab)
        assert (bar.line, bar.button) == ("Gear, Ace Pilot", "Generate Enhancements")

    def test_a_set_that_is_there_but_not_current_is_all_of_it(self, tab):
        """Cut off part way, or from before the game's files were extracted
        again: every ticked category is to be made again."""
        AppSettings.invalidate_enhancements_stamp(AppSettings.get_enhancements_dir())
        tab.refresh_enhancements_dirty_state()
        assert shown(tab).line == ", ".join(AppSettings.ENHANCEMENT_LABELS.values())

    def test_a_restart_still_knows_what_changed(self, tab):
        """From the record beside the set. Before 4.0.1 only a changed tag was
        noticed by the next start, and any other setting was forgotten."""
        tab._mission_field_checkboxes["cooldown"].click()
        tab._annotate_mission_descs_cb.click()
        assert shown(EnhancementsTab()).line == (
            "Cooldown, Annotate components and armor in mission descriptions")

    def test_a_set_from_before_401_has_no_record(self, tmp_profile, qapp, english_ui):
        """Then what was saved when the tab first saw it counts, so an update
        does not ask for a generation, and a change still gets its name."""
        write_generated_set(record=False)
        assert AppSettings.get_generated_with() == {}
        tab = EnhancementsTab()
        assert shown(tab).look == GOOD
        tab._mission_field_checkboxes["cooldown"].click()
        assert shown(tab).line == "Cooldown"
        tab._tag_builder_pages["armor"]._rows[0].enable_cb.click()
        assert shown(tab).line == "Cooldown, Tag Builder"

    def test_a_record_that_cannot_be_read_counts_as_none(self, tab):
        for text in ("not json", "[1, 2]", ""):
            (AppSettings.get_enhancements_dir() / AppSettings.GENERATED_WITH_NAME).write_text(
                text, encoding="utf-8")
            assert AppSettings.get_generated_with() == {}
            assert shown(EnhancementsTab()).look == GOOD

    def test_a_change_made_while_a_run_goes_on_still_waits_after_it(self, tab):
        """The run was handed the settings as they were when it started."""
        tab._mission_field_checkboxes["cooldown"].click()
        tab.mark_enhancements_clean()                        # the launch
        tab.set_operation_running("running")
        handed = AppSettings.generation_settings()
        tab._mission_field_checkboxes["ace"].click()
        AppSettings.set_generated_with(handed)               # what the worker writes
        tab.set_operation_idle(True)
        tab.refresh_tag_builder_dirty_state()
        assert shown(tab).line == "Ace Pilot"

    def test_a_change_made_while_the_game_is_extracted_first_is_in_the_run(self, tab):
        """The generation that follows the extraction is handed it."""
        tab.mark_enhancements_clean()                        # the launch
        tab.set_operation_running("extracting")
        tab._mission_field_checkboxes["ace"].click()
        AppSettings.set_generated_with(AppSettings.generation_settings())
        tab.set_operation_idle(True)
        assert shown(tab).look == GOOD

    def test_a_record_that_could_not_be_written(self, tmp_profile, qapp, english_ui):
        """Only logged, as for the stamps: what the run was launched with counts
        then, or Generate would stay lit over a set that is current."""
        write_generated_set(record=False)
        tab = EnhancementsTab()
        tab._mission_field_checkboxes["cooldown"].click()
        tab.mark_enhancements_clean()
        tab.set_operation_running("running")
        tab.set_operation_idle(True)
        assert AppSettings.get_generated_with() == {}
        assert shown(tab).look == GOOD

    def test_an_emptied_label_goes_back_to_the_last_one(self, tab):
        box = tab._header_inputs["details"]
        box.setText("  ")
        box.editingFinished.emit()
        assert box.text() == "MISSION DETAILS"
        assert shown(tab).look == GOOD

    def test_the_record_holds_all_a_generation_is_handed(self):
        """MainWindow hands the worker settings one by one and the record as a
        whole: both have to read the same ones."""
        def read(function) -> set:
            tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
            return {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and getattr(getattr(node.func, "value", None), "id", "") == "AppSettings"
                    and node.func.attr.startswith("get_")}

        handed = read(MainWindow._run_enhancements_generation)
        assert "get_mission_headers" in handed
        assert handed - {"get_enabled_enhancement_categories", "get_selected_language"} == read(
            AppSettings.generation_settings)


class TestAnImport:
    @staticmethod
    def _import() -> None:
        """Each setting the tab shows, other than it was."""
        for field in AppSettings._MISSION_FIELD_SETTING:
            AppSettings.set_mission_detail_field(field, False)
        for tag, on in AppSettings.get_mission_title_tags().items():
            AppSettings.set_mission_title_tag(tag, not on)
        AppSettings.set_ships_per_type("64")
        AppSettings.set_tag_annotate_mission_descs(False)
        AppSettings.set_stats_prepend(True)
        AppSettings.set_standardize_earnable_ship_names(True)
        AppSettings.set_rs_ore_name_annotations(False)
        AppSettings.set_mission_header("details", "IMPORTED")
        AppSettings.set_rep_xp_label("XP")
        AppSettings.set_mission_header_em_tag("EM4")
        AppSettings.set_apply_when_done(False)
        AppSettings.set_favorite_prefix("!")

    def test_every_setting_shows_what_was_imported(self, tab):
        """With Restart Later the tab went on showing the old ones, but for
        the tags and the categories."""
        self._import()

        tab.reload_tag_builder_from_settings()

        assert tab._titles_page.title_tags() == AppSettings.get_mission_title_tags()

        assert not any(box.isChecked() for box in tab._mission_field_checkboxes.values())
        assert not tab._ships_per_type_combo.isEnabled()     # with Hostiles off
        assert tab._ships_per_type_combo.currentData() == "64"
        assert [box.isChecked() for box in (
            tab._annotate_mission_descs_cb, tab._stats_prepend_check,
            tab._standardize_ship_names_check, tab._rs_ore_name_annotations_check,
            tab._apply_when_done)] == [False, True, True, False, False]
        assert tab._header_inputs["details"].text() == "IMPORTED"
        assert tab._rep_xp_label_input.text() == "XP"
        assert tab._header_em_buttons.current() == "EM4"
        assert tab.favorite_prefix_combo.currentData() == "!"
        assert tab._apply_prefix_btn.isEnabled() is False, "it is the saved one"
        names = shown(tab).line.split(", ")
        assert {"Cooldown", "Ships per type", "Mission Labels"} <= set(names)

    def test_it_saves_nothing_itself(self, tab, monkeypatch):
        """Showing a setting is no change of it."""
        self._import()
        writes = []
        monkeypatch.setattr(AppSettings._backend, "setValue", lambda *args: writes.append(args))
        tab.reload_tag_builder_from_settings()
        assert writes == []


# -- Apply to game when done ---------------------------------------------------------------

def _window(**attrs) -> MagicMock:
    me = MagicMock()
    me._close_committed = False
    me._enhancements_progress_dialog = None
    me._after_unfinished_generation = None
    me._simple_run_active = me._tab_run_active = False
    me._reload_follows_clean_apply = False
    me._end_simple_run = lambda: MainWindow._end_simple_run(me)
    me.apply_to_game.return_value = True
    for name, value in attrs.items():
        setattr(me, name, value)
    return me


class TestApplyWhenDone:
    def test_a_screen_reader_saves_it_too(self, tab):
        """It turns a box on or off without a click."""
        tab._apply_when_done.toggle()
        assert AppSettings.get_apply_when_done() is False
        tab._apply_when_done.toggle()
        assert AppSettings.get_apply_when_done() is True

    def test_on_by_default_and_kept(self, tmp_profile, qapp, english_ui):
        assert AppSettings.get_apply_when_done() is True
        assert AppSettings.profile_default_values()[AppSettings.APPLY_WHEN_DONE] is True
        box = EnhancementsTab()._apply_when_done
        assert (box.isChecked(), box.text()) == (True, "Apply to game when done")
        box.click()
        assert AppSettings.get_apply_when_done() is False
        assert EnhancementsTab()._apply_when_done.isChecked() is False

    @pytest.mark.parametrize("ticked", [True, False])
    @pytest.mark.parametrize("from_the_tab", [True, False])
    def test_a_finished_run(self, tmp_profile, ticked, from_the_tab):
        """Only a run the tab's Generate started goes on to apply, and only
        while the box is ticked. The table is reloaded either way."""
        AppSettings.set_apply_when_done(ticked)
        me = _window(_tab_run_active=from_the_tab)
        MainWindow._on_enhancements_generation_finished(me, True, me._enhancements_worker)
        applies = ticked and from_the_tab
        assert me.apply_to_game.called is applies
        assert me._reload_follows_clean_apply is applies
        me._show_loading_progress.assert_called_once_with(
            tr("progress.reloading_with_enhancements"))
        assert me._tab_run_active is False, "the next run is not the tab's"

    def test_an_apply_that_failed_is_not_taken_for_one(self, tmp_profile):
        me = _window(_tab_run_active=True)
        me.apply_to_game.return_value = False
        MainWindow._on_enhancements_generation_finished(me, True, me._enhancements_worker)
        assert me._reload_follows_clean_apply is False

    def test_a_failed_run_applies_nothing_and_ends_it(self, tmp_profile):
        me = _window(_tab_run_active=True)
        MainWindow._on_enhancements_generation_finished(me, False, me._enhancements_worker)
        me.apply_to_game.assert_not_called()
        assert me._tab_run_active is False

    def test_a_stop_ends_it(self):
        """Stop, from either progress dialog: nothing may be applied after it."""
        me = _window(_tab_run_active=True)
        MainWindow._stop_generation_from_dialog(me, MagicMock(), None)
        assert me._tab_run_active is False

    def test_a_stopped_extraction_ends_it(self, monkeypatch):
        monkeypatch.setattr(main_window, "_ask_stop_or_background",
                            lambda *_args: main_window._ANSWER_STOP)
        worker = MagicMock()
        worker.isRunning.return_value, worker.isInterruptionRequested.return_value = True, False
        me = _window(_tab_run_active=True, _forge_worker=worker)
        assert MainWindow._confirm_stop_dataforge_extraction(me, worker) is True
        worker.requestInterruption.assert_called_once_with()
        assert me._tab_run_active is False

    @pytest.mark.parametrize("started", [True, False])
    @pytest.mark.parametrize("before", [True, False])
    def test_only_a_run_that_started_is_the_tabs(self, started, before):
        """A click that came while another job runs starts nothing, and leaves
        that job's own end alone."""
        me = _window(_tab_run_active=before)
        me._run_enhancements_pipeline.return_value = started
        MainWindow._run_generate_from_tab(me)
        assert me._tab_run_active is (started or before)

    @pytest.mark.parametrize("fresh", [True, False])
    def test_the_pipeline_says_whether_a_run_started(self, monkeypatch, fresh):
        monkeypatch.setattr("src.utils.pak_extractor.dataforge_cache_is_fresh",
                            lambda *_args: fresh)
        monkeypatch.setattr(main_window, "AppSettings", MagicMock())
        me = _window()
        me._job_running.return_value = False
        me._extract_base_ini_first.return_value = False     # base.ini is there
        me._load_strings_first.return_value = False         # and loaded
        me._language_file_missing.return_value = False      # the language's is there too
        result = MainWindow._run_enhancements_pipeline(me)
        ran, not_ran = me._run_enhancements_generation, me._run_dataforge_extraction
        if not fresh:
            ran, not_ran = not_ran, ran
        assert result is ran.return_value
        not_ran.assert_not_called()
        me._job_running.return_value = True
        assert MainWindow._run_enhancements_pipeline(me) is False


# -- the Apply button's state ----------------------------------------------------------------

class TestTheApplyState:
    @pytest.mark.parametrize("dirty", [True, False])
    @pytest.mark.parametrize("loaded, check, rerun, known", [
        (True, None, False, True),            # no check runs: the button is right
        (False, None, False, False),          # nothing loaded yet
        (True, "current", False, False),      # the check after a load is out
        (True, "stale", False, True),         # an edit overtook it
        (True, "stale", True, False)])        # a newer load waits for its turn
    def test_it_waits_for_the_check_after_a_load(self, loaded, check, rerun, known, dirty):
        """The toolbar's button is red meanwhile, only to be safe. The bar
        would call that a change."""
        me = SimpleNamespace(
            entries=["one"] if loaded else [], _applied_check_token=5,
            _applied_check_rerun_pending=rerun, _apply_dirty=dirty,
            _applied_state_worker=check and SimpleNamespace(token=5 if check == "current" else 4),
            enhancements_tab=MagicMock())
        MainWindow._show_apply_state_on_tab(me)
        me.enhancements_tab.set_apply_due.assert_called_once_with(dirty if known else None)


@pytest.fixture(scope="module")
def window(qapp, tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        win = build_main_window(tmp_path_factory.mktemp("bar"), patch,
                                AppSettings.UI_MODE_ADVANCED)
        yield win
        retire_main_window(win)


class TestTheRealWindow:
    def test_its_buttons_are_connected(self, window, monkeypatch):
        calls = []
        monkeypatch.setattr(window, "_run_enhancements_pipeline", lambda: calls.append("generate"))
        tab = window.enhancements_tab
        assert shown(tab).button == "Generate Enhancements"
        tab._generate_enhancements_btn.click()
        assert calls == ["generate"]
        assert window._tab_run_active is False, "no run started"

        monkeypatch.setattr(main_window, "QMessageBox", MagicMock())
        tab.apply_requested.emit()          # nothing is loaded, so it only says so
        main_window.QMessageBox.warning.assert_called_once()

    def test_the_toolbars_button_and_the_bar_agree(self, window, monkeypatch):
        """Through a load's check, an edit and an apply."""
        tab, states = window.enhancements_tab, []
        monkeypatch.setattr(window, "entries", [object()])
        monkeypatch.setattr(tab, "set_apply_due", states.append)
        window._mark_apply_dirty()
        window._mark_applied()
        assert states == [True, False]
        window._set_apply_btn_dirty(True)
        window.refresh_action_buttons()     # a theme swap colors it again
        assert states[2:] == [True, True]

    def test_an_edit_does_not_draw_the_bar_again(self, window, monkeypatch):
        """Each row of a batch of edits, as Smart Sync brings them, says that
        an apply is due. A thousand froze the window for 1.6 s."""
        tab, drawn = window.enhancements_tab, []
        monkeypatch.setattr(window, "entries", [object()])
        window._mark_applied()
        show = tab._show_bar
        monkeypatch.setattr(tab, "_show_bar", lambda: (drawn.append(tab._apply_due), show()))
        for _row in range(5):
            window._mark_apply_dirty()
        assert drawn == [True]
        window._mark_applied()
        window._mark_applied()
        assert drawn == [True, False]
        monkeypatch.setattr(window, "entries", [])
        window._mark_apply_dirty()              # nothing is loaded: nothing to say
        assert drawn == [True, False, None]

    def test_the_bar_waits_for_the_check_after_a_load(self, window, monkeypatch):
        tab, states, checks = window.enhancements_tab, [], []

        def check(_compute, _snapshot, token):
            checks.append(MagicMock(token=token))
            return checks[-1]

        monkeypatch.setattr(main_window, "AppliedStateWorker", check)
        monkeypatch.setattr(window, "entries", [object()])
        monkeypatch.setattr(window, "_apply_merge_inputs", lambda: None)
        window._settle_applied_state_check()
        monkeypatch.setattr(tab, "set_apply_due", states.append)
        window._mark_apply_dirty()                  # what every reload does first
        window._refresh_apply_dirty_after_reload()
        assert states == [True, None]
        window._on_applied_state_ready(checks[0], True)
        assert states == [True, None, False]

    def test_the_tab_follows_a_run(self, window):
        """Both workers' progress reaches the bar, with the dialog and without."""
        source = inspect.getsource(MainWindow)
        for signal, slot in (("progress", "show_progress_text"), ("progress_pct", "show_progress")):
            connected = f"worker.{signal}.connect(self.enhancements_tab.{slot})"
            assert source.count(connected) == 2, connected


class _Generator(QThread):
    """Stands in for EnhancementsGeneratorWorker on its own thread: writes one
    line that says whether the stats go first, and the set's records."""

    progress = pyqtSignal(str)
    progress_pct = pyqtSignal(int, int, str)
    error = pyqtSignal(str)
    finished = pyqtSignal(bool)
    stopped = False

    def __init__(self, stats_prepend=False, generated_with=None, **_handed):
        super().__init__()
        self.stats_prepend, self.generated_with = stats_prepend, generated_with

    def run(self):
        self.progress_pct.emit(1, 2, "half way")
        ships = AppSettings.ENHANCEMENTS_FILES["ship_descs"]
        (AppSettings.get_enhancements_dir() / ships).write_text(
            f"k_one=Stock one, stats first: {self.stats_prepend}\n", encoding="utf-8")
        AppSettings.set_generated_with(self.generated_with)
        AppSettings.set_enhancements_stamp(AppSettings.get_dataforge_build_key())
        self.finished.emit(True)


class TestAllTheWayToTheGame:
    """A click on Generate on a whole window, through the run on its thread,
    the apply, the reload and its check, to what the bar then says."""

    @pytest.fixture
    def window(self, qapp, tmp_path, monkeypatch, slot_errors):
        win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
        p4k = AppSettings.get_p4k_path()
        p4k.parent.mkdir(parents=True)
        p4k.write_bytes(b"p4k")
        base = AppSettings.get_base_ini_path()
        base.parent.mkdir(parents=True, exist_ok=True)
        base.write_text("k_one=Stock one\nk_two=Stock two\n", encoding="utf-8")
        AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
        write_generated_set()
        boxes = MagicMock()
        monkeypatch.setattr(main_window, "QMessageBox", boxes)
        monkeypatch.setattr(main_window, "EnhancementsGeneratorWorker", _Generator)
        win.enhancements_tab.refresh_enhancements_status()
        win.enhancements_tab.refresh_enhancements_dirty_state()
        win.enhancements_tab.refresh_tag_builder_dirty_state()
        win._show_loading_progress()
        self._settle(win)
        try:
            yield win
            assert slot_errors == []
            assert not boxes.critical.called and not boxes.warning.called
        finally:
            retire_main_window(win)

    @staticmethod
    def _settle(win) -> None:
        assert pump_until(lambda: win._enhancements_worker is None and win._loader_worker is None
                          and win._applied_state_worker is None)

    @staticmethod
    def _in_game() -> str:
        game = AppSettings.get_global_ini_path()
        return game.read_text(encoding="utf-8-sig") if game.exists() else ""

    def test_generate_goes_on_to_apply(self, window):
        tab = window.enhancements_tab
        assert shown(tab).button == "Apply Enhancements", "generated, and never applied"
        tab._stats_prepend_check.click()
        assert shown(tab).line == "Show stats above description"
        assert self._in_game() == ""

        tab._generate_enhancements_btn.click()
        assert shown(tab).look == BUSY
        assert shown(tab).title == "Generating Enhancements"
        assert pump_until(lambda: tab._bar_line.text() == "half way"
                          or window._enhancements_worker is None)
        self._settle(window)

        assert "k_one=Stock one, stats first: True" in self._in_game()
        bar = shown(tab)
        assert (bar.look, bar.line) == (GOOD, tr("toolbar.apply_disabled_tooltip"))
        assert window.apply_btn.isEnabled() is False
        assert window._tab_run_active is False

    def test_without_the_tick_the_apply_is_the_next_step(self, window):
        tab = window.enhancements_tab
        tab._apply_when_done.click()
        tab._stats_prepend_check.click()
        tab._generate_enhancements_btn.click()
        self._settle(window)

        assert self._in_game() == ""
        bar = shown(tab)
        assert (bar.look, bar.line, bar.button, bar.lit) == (
            WAITING, "", "Apply Enhancements", True)
        assert window.apply_btn.isEnabled() is True
        tab._apply_btn.click()
        self._settle(window)

        assert "k_one=Stock one, stats first: True" in self._in_game()
        assert shown(tab).look == GOOD

    def test_another_data_folder_has_a_set_of_its_own(self, window, monkeypatch, tmp_path):
        """The bar went on about the old folder's."""
        tab = window.enhancements_tab
        everything = ", ".join(AppSettings.ENHANCEMENT_LABELS.values())
        monkeypatch.setattr(window, "_check_p4k_freshness", lambda **_how: True)
        first, second = AppSettings.get_user_data_dir(), tmp_path / "second"

        def change_to(folder):
            AppSettings.set_user_data_dir(folder)
            window._on_data_dir_changed(str(folder))
            return shown(tab)

        assert shown(tab).button == "Apply Enhancements"        # nothing to generate
        bar = change_to(second)
        assert (bar.look, bar.line, bar.button, bar.lit) == (
            WAITING, everything, "Generate Enhancements", True)
        # And back, where nothing is missing.
        bar = change_to(first)
        assert (bar.line, bar.button) == ("", "Apply Enhancements")

        # What the other one was generated with, its tags too.
        change_to(second)
        tab._stats_prepend_check.click()
        tab._tag_builder_pages["missiles"]._rows[0].enable_cb.click()
        tab.flush_pending_tag_edits()
        write_generated_set()
        assert (change_to(second).line, shown(tab).button) == ("", "Apply Enhancements")
        bar = change_to(first)
        assert (bar.line, bar.button) == (
            "Show stats above description, Tag Builder", "Generate Enhancements")

    def test_a_cleared_cache_is_to_be_generated_again(self, window, monkeypatch):
        """More > Clear Cache with a Yes to its files and a No to DataForge's."""
        tab, boxes = window.enhancements_tab, main_window.QMessageBox
        monkeypatch.setattr(window, "_start_startup_sync", lambda: None)
        boxes.question.side_effect = [boxes.StandardButton.Yes, boxes.StandardButton.No]
        window.clear_cache()
        assert boxes.question.call_count == 2
        bar = shown(tab)
        assert (bar.look, bar.line, bar.button, bar.lit) == (
            WAITING, ", ".join(AppSettings.ENHANCEMENT_LABELS.values()),
            "Generate Enhancements", True)

    def test_an_unticked_category_only_needs_the_apply(self, window):
        tab = window.enhancements_tab
        tab._apply_btn.click()
        self._settle(window)
        assert shown(tab).look == GOOD
        tab._enhancements_checkboxes["journal"].click()
        bar = shown(tab)
        assert (bar.line, bar.button) == ("Journal", "Apply Enhancements")
        tab._apply_btn.click()
        self._settle(window)
        assert AppSettings.get_enhancement_category_enabled("journal") is False
        assert shown(tab).look == GOOD


# -- the meter ---------------------------------------------------------------------------------

def _contrast(one: QColor, other: QColor) -> float:
    """How well one color can be read on the other: WCAG's ratio, 1 to 21."""
    def luminance(color):
        return sum(weight * (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4)
                   for weight, c in zip((.2126, .7152, .0722), color.getRgbF()[:3]))

    dark, light = sorted((luminance(one), luminance(other)))
    return (light + .05) / (dark + .05)


class TestTheMeter:
    @pytest.mark.parametrize("theme", [THEME_SCLE, THEME_LIGHT, THEME_DARK, THEME_ODW])
    @pytest.mark.parametrize("done", [20, 45, 52, 58, 90])
    def test_the_percentage_can_be_read_on_both_halves(self, qapp, monkeypatch, theme, done):
        """One color for both was lost on one of them: white on light blue."""
        monkeypatch.setattr(AppSettings, "get_theme", staticmethod(lambda: theme))
        meter = Meter()
        meter.resize(300, 18)
        meter.show_progress(done, 100)
        assert meter.text() == f"{done}%"
        with_it = meter.grab().toImage()
        monkeypatch.setattr(Meter, "text", lambda self: "")
        without = meter.grab().toImage()
        ink = {}
        for x in range(with_it.width()):
            for y in range(with_it.height()):
                was, now = QColor(without.pixel(x, y)), QColor(with_it.pixel(x, y))
                if was != now:
                    filled = x < 300 * done // 100
                    ink[filled] = max(ink.get(filled, 0), _contrast(now, was))
        assert set(ink) == ({True} if done > 55 else {False} if done < 45 else {True, False})
        assert min(ink.values()) > 4.5, (get_progress_chunk_color(),
                                         get_progress_groove_color(), ink)

    def test_nothing_counted_yet_moves_and_says_no_number(self, qapp):
        meter = Meter()
        meter.show_progress(0, 100)
        assert (meter.minimum(), meter.maximum()) == (0, 0)
        assert meter.styleSheet() == "", "a stylesheet would stop it moving"
        meter.grab()                        # and paints without dividing by nothing
