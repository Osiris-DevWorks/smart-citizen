"""The Blueprint Tracker's line about the [Owned] tags (4.0.1), and what else
MainWindow does for the tab's new page.

A move between the lists is in the strings table at once, but reaches the game
only with Apply Enhancements, whose button is red for any other change too. So
the line has its own answer: MainWindow keeps which tags the game's file held
when the file was last known to match what is loaded (after an Apply, or when
the already-applied check says so), and compares that with what is owned now.

A real MainWindow (tests/gui_window.py) that loads its strings and applies them
into a game folder of its own.
"""
from __future__ import annotations

import datetime
from unittest.mock import MagicMock

import pytest

from src.gui import main_window
from src.gui.main_window import MainWindow
from src.gui.tab_pieces import wrapped_tip
from src.utils.blueprint_meta import MISSION_BLUEPRINT_DESCS_FILE, write_mission_blueprint_descs
from src.utils.i18n import tr
from src.utils.json_settings import JsonSettings
from src.utils.owned_items import tags_fingerprint
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window
from tests.test_reload_keeps_unsaved_edits import _async_reload

pytestmark = [pytest.mark.unit]

BASE = "\n".join((
    "item_NameSHLD_A=Shield A", "item_NameSHLD_B=Shield B", "item_Name_rifle_c=Rifle C",
    "Bounty_Title_001=Bounty One", "Bounty_Desc_001=Go there.", "k_other=Something",
    "Frontend_PU_Version=Star Citizen", ""))
MISSIONS = ("Bounty_Desc_001=Go there.\\n\\n<EM4>POTENTIAL BLUEPRINTS</EM4>"
            "\\n- Shield A\\n- Shield B\n")
OWNED_A = "- Shield A <EM4>[Owned]</EM4>"
IN_GAME, NOT_IN_GAME = "Your [Owned] tags are in the game.", (
    "Your [Owned] tags are not in the game yet. Press Apply Enhancements.")


class _Box:
    """QMessageBox stand-in: every question answered Yes, nothing shown."""

    class StandardButton:
        Yes, No = 1, 2

    @staticmethod
    def question(*_args, **_kwargs):
        return _Box.StandardButton.Yes

    warning = information = critical = question


def _seed() -> None:
    """The active channel's strings, one mission with two blueprints."""
    base = AppSettings.get_base_ini_path()
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text(BASE, encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(AppSettings.get_user_ini_path()))
    folder = AppSettings.get_enhancements_dir()
    name = AppSettings.ENHANCEMENTS_FILES[AppSettings.ENHANCEMENT_FILE_MISSIONS]
    (folder / name).write_text(MISSIONS, encoding="utf-8")
    write_mission_blueprint_descs(
        folder / MISSION_BLUEPRINT_DESCS_FILE, {"Bounty_Title_001": ["Bounty_Desc_001"]})


@pytest.fixture
def start(qapp, tmp_path, monkeypatch, slot_errors):
    """Starts the app, as often as a test asks, on one profile and game."""
    monkeypatch.setattr(main_window, "QMessageBox", _Box)
    monkeypatch.setattr(AppSettings, "get_game_install_path",
                        staticmethod(lambda: str(tmp_path / "game")))
    monkeypatch.setattr(
        AppSettings, "get_global_ini_path", staticmethod(lambda language=None: (
            tmp_path / "game" / AppSettings.get_active_channel() / "global.ini")))
    windows = []

    def run(load: bool = True):
        win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
        windows.append(win)
        if load:
            _seed()
            win.perform_merge_and_reload()
            win._settle_applied_state_check()
        return win
    yield run
    for win in windows:
        retire_main_window(win)
    assert slot_errors == []


def _line(win) -> "str | None":
    """What the tab says about the tags, None when it says nothing."""
    label = win.blueprint_tracker_tab._tags_label
    return None if label.isHidden() else label.text()


def _move(win, *names: str) -> None:
    """Move *names* to the other list, as a click on its arrow does."""
    tab = win.blueprint_tracker_tab
    for lst, button in ((tab._blueprints_available_list, tab._blueprints_add_btn),
                        (tab._blueprints_owned_list, tab._blueprints_remove_btn)):
        lst.clearSelection()
        rows = [row for row in lst.rows() if row.name() in names]
        if rows:
            for row in rows:
                row.setSelected(True)
            button.click()
            return
    raise AssertionError(f"{names} in neither list")


def _game_text(win) -> str:
    return AppSettings.get_global_ini_path().read_text(encoding="utf-8-sig")


class TestTheLineFollowsTheGame:
    def test_a_move_waits_for_an_apply(self, start):
        win = start()
        assert _line(win) is None                        # nothing owned, nothing to say
        _move(win, "Shield A")
        assert _line(win) == NOT_IN_GAME
        assert win.apply_to_game() is True
        assert _line(win) == IN_GAME and OWNED_A in _game_text(win)
        _move(win, "Shield B")
        assert _line(win) == NOT_IN_GAME
        _move(win, "Shield B")                           # back: as the game has it
        assert _line(win) == IN_GAME

    def test_another_change_is_not_about_the_tags(self, start):
        """The Apply button is red for it, the line stays."""
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        win._mark_apply_dirty()
        assert win._apply_dirty is True
        assert _line(win) == IN_GAME

    def test_the_last_tag_taken_off_waits_too(self, start):
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        _move(win, "Shield A")
        assert AppSettings.get_owned_items() == set()
        assert _line(win) == NOT_IN_GAME                 # the game still shows one
        win.apply_to_game()
        assert _line(win) is None and "[Owned]" not in _game_text(win)

    def test_one_no_mission_lists_changes_nothing_there(self, start):
        """A starter or a rifle no mission gives has no tag anywhere."""
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        AppSettings.set_owned_items({"Shield A", "Rifle C"})
        win._recompute_owned()
        assert _line(win) == IN_GAME
        AppSettings.set_owned_items({"Rifle C"})
        win._recompute_owned()
        assert _line(win) == NOT_IN_GAME                 # Shield A's tag is still there

    def test_only_one_no_mission_lists_says_nothing(self, start):
        win = start()
        AppSettings.set_owned_items({"Rifle C"})
        win._recompute_owned()
        assert _line(win) is None

    def test_the_next_start_still_knows(self, start):
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        again = start()
        assert _line(again) == IN_GAME
        _move(again, "Shield B")
        assert _line(start()) == NOT_IN_GAME

    def test_a_game_file_from_before_this_version(self, start):
        """Applied by 4.0.0, so nothing was kept: the already-applied check
        says the file matches, and that is as good as an Apply."""
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        AppSettings.settings().remove(AppSettings.BLUEPRINT_TAGS_IN_GAME)
        again = start()
        assert _line(again) == IN_GAME

    def test_an_update_never_says_they_are_missing(self, start, monkeypatch):
        """Applied by 4.0.0, which kept nothing and wrote its own version into
        the file. An Apply is due for that, but the tags may well be there."""
        monkeypatch.setattr("src.utils.version.get_version", lambda: "4.0.0")
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        assert "v4.0.0" in _game_text(win)
        AppSettings.settings().remove(AppSettings.BLUEPRINT_TAGS_IN_GAME)
        monkeypatch.setattr("src.utils.version.get_version", lambda: "4.0.1")
        again = start()
        assert again._apply_dirty is True
        assert _line(again) is None
        assert again.apply_to_game() is True
        assert _line(again) == IN_GAME

    def test_nothing_is_said_until_the_check_has_answered(self, start, monkeypatch):
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        AppSettings.settings().remove(AppSettings.BLUEPRINT_TAGS_IN_GAME)
        win._refresh_apply_dirty_after_reload()
        assert win._applied_state_worker is not None
        win._show_tags_in_game()
        assert _line(win) is None
        win._settle_applied_state_check()
        assert _line(win) == IN_GAME

    @pytest.mark.parametrize("theirs, line", [(None, NOT_IN_GAME), ("k_other=Theirs\n", None)])
    def test_a_game_file_changed_outside_apply(self, start, theirs, line):
        """With no file there are no tags. What is in one that another tool
        wrote, or a backup, nobody here knows."""
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        path = AppSettings.get_global_ini_path()
        path.unlink()
        if theirs:
            path.write_text(theirs, encoding="utf-8")
        win._mark_game_file_changed()                    # as Clear Localization and Restore do
        assert _line(win) == line
        assert win.apply_to_game() is True
        assert _line(win) == IN_GAME

    def test_each_channel_has_its_own(self, start):
        win = start()
        _move(win, "Shield A")
        win.apply_to_game()
        AppSettings.set_active_channel("PTU")
        _seed()
        win.perform_merge_and_reload()
        win._settle_applied_state_check()
        assert _line(win) == NOT_IN_GAME                 # owned on both, applied to LIVE only
        win.apply_to_game()
        assert _line(win) == IN_GAME
        AppSettings.set_active_channel("LIVE")
        win.perform_merge_and_reload()
        win._settle_applied_state_check()
        assert _line(win) == IN_GAME

    def test_a_pending_category_tick_keeps_apply_red_but_not_the_line(self, start):
        """#532: the file was written, the tick just waits."""
        win = start()
        _move(win, "Shield A")
        win.enhancements_tab.set_changes_locked(True, "a job is running")
        win.enhancements_tab._enhancements_checkboxes["commodities"].setChecked(False)
        assert win.apply_to_game() is True
        assert win._apply_dirty is True
        assert _line(win) == IN_GAME

    @pytest.mark.parametrize("earned, line", [([], IN_GAME), (["Shield B"], NOT_IN_GAME)])
    def test_the_reload_after_simple_modes_apply(self, start, earned, line):
        """A blueprint the overlay sees while Apply's box is open is not in the
        file that was just written."""
        win = start()
        _move(win, "Shield A")
        applied = win.apply_to_game()
        win._on_sco_blueprints_found(earned, None)
        win._reload_follows_clean_apply = applied
        _async_reload(win)
        win._settle_applied_state_check()
        assert _line(win) == line
        assert win._apply_dirty is bool(earned)

    def test_with_nothing_loaded_it_says_nothing(self, start):
        AppSettings.set_owned_items({"Shield A"})
        win = start(load=False)
        win._show_tags_in_game()
        assert _line(win) is None


class TestWhatIsKept:
    """The settings behind the card, both this PC's own."""

    @pytest.fixture(autouse=True)
    def _settings(self, tmp_path, monkeypatch):
        monkeypatch.setattr(AppSettings, "_backend", JsonSettings(tmp_path / "config.json"))

    def test_the_last_scan(self):
        assert AppSettings.get_blueprint_last_scan() is None
        when = datetime.datetime(2026, 12, 20, 21, 14, 5)
        AppSettings.set_blueprint_last_scan(when, 3)
        assert AppSettings.get_blueprint_last_scan() == (when, 3)

    def test_the_tags_of_each_channel(self):
        assert AppSettings.get_tags_in_game("LIVE") == []
        AppSettings.set_tags_in_game("LIVE", ["a", 1, 2, "x"])
        AppSettings.set_tags_in_game("PTU", ["b", 3, 4, "y"])
        assert AppSettings.get_tags_in_game("LIVE") == ["a", 1, 2, "x"]
        assert AppSettings.get_tags_in_game("PTU") == ["b", 3, 4, "y"]

    @pytest.mark.parametrize("text", ["", "not json", "5", "null", "[]", '{"LIVE": 5}',
                                      '{"LIVE": "text"}', '["2026-12-20"]', '["soon", 3]'])
    def test_a_damaged_setting_reads_as_none_kept(self, text):
        for key in (AppSettings.BLUEPRINT_LAST_SCAN, AppSettings.BLUEPRINT_TAGS_IN_GAME):
            AppSettings.settings().setValue(key, text)
        assert AppSettings.get_blueprint_last_scan() is None
        assert AppSettings.get_tags_in_game("LIVE") == []
        AppSettings.set_tags_in_game("LIVE", ["a", 1, 2, "x"])
        assert AppSettings.get_tags_in_game("LIVE") == ["a", 1, 2, "x"]

    @pytest.mark.parametrize("key", [AppSettings.BLUEPRINT_LAST_SCAN,
                                     AppSettings.BLUEPRINT_TAGS_IN_GAME])
    def test_another_pc_never_gets_them(self, key):
        """Both are about this PC's logs and game, so no settings backup or
        Smart Sync carries them."""
        assert key in AppSettings.PROFILE_EXCLUDE_KEYS
        AppSettings.settings().setValue(key, "[]")
        assert key not in AppSettings.export_all_values()

    def test_the_fingerprint_is_about_the_names_alone(self):
        assert tags_fingerprint(["b", "a"]) == tags_fingerprint({"a", "b"})
        assert len({tags_fingerprint(names) for names in ((), ["a"], ["b"], ["a", "b"])}) == 4


class TestTheTabAndTheWindow:
    def test_what_to_do_first_stays_until_a_mission_has_its_list(self, start):
        """The strings alone bring the app's own blueprints (an event's, the
        starters), which took the page away before it had done its work."""
        win = start()
        tab = win.blueprint_tracker_tab
        assert not tab._lists_page.isHidden() and tab._steps.isHidden()
        folder = AppSettings.get_enhancements_dir()
        (folder / AppSettings.ENHANCEMENTS_FILES[AppSettings.ENHANCEMENT_FILE_MISSIONS]).unlink()
        win.perform_merge_and_reload()
        win._settle_applied_state_check()
        assert win.entries and win._blueprint_meta
        assert tab._lists_page.isHidden() and not tab._steps.isHidden()
        _seed()                                          # as a generation leaves it
        win.perform_merge_and_reload()
        assert not tab._lists_page.isHidden() and tab._steps.isHidden()

    def test_generate_there_makes_what_the_list_is_made_of(self, start, monkeypatch):
        """Missions or their Blueprints line unticked on the Enhancements tab
        would end the run on the same empty page, so the press ticks them."""
        runs = []
        monkeypatch.setattr(MainWindow, "_run_enhancements_pipeline", lambda self: runs.append((
            self.enhancements_tab._enhancements_checkboxes["missions"].isChecked(),
            AppSettings.get_mission_detail_fields()["blueprints"],
            self.enhancements_tab._enhancements_checkboxes["ships"].isChecked())))
        win = start(load=False)
        tab = win.enhancements_tab
        tab._enhancements_checkboxes["missions"].setChecked(False)
        tab._enhancements_checkboxes["ships"].setChecked(False)
        tab._mission_field_checkboxes["blueprints"].setChecked(False)
        assert AppSettings.get_mission_detail_fields()["blueprints"] is False
        win.blueprint_tracker_tab._generate_step.button.click()
        assert runs == [(True, True, False)]             # and nothing else was touched

    def test_generate_there_is_locked_while_a_job_runs(self, start):
        win = start(load=False)
        button = win.blueprint_tracker_tab._generate_step.button
        assert button.isEnabled()
        for attr, _dialog in MainWindow._WORKERS_STOPPED_ON_CLOSE:
            setattr(win, attr, object())
            win._refresh_job_lock()
            assert not button.isEnabled()
            assert button.toolTip() == wrapped_tip(tr("extract.locked_while_job_runs"))
            setattr(win, attr, None)
            win._refresh_job_lock()
            assert button.isEnabled()

    def test_a_live_theme_swap_reaches_the_tab(self):
        window = MagicMock()
        MainWindow.refresh_action_buttons(window)
        window.blueprint_tracker_tab.refresh_styles.assert_called_once_with()

    def test_a_channel_switch_leaves_no_button_behind(self, start):
        """Apply Owned Tags is gone (4.0.1): a move, a scan, an import and a
        load each weave the tags themselves, so it had nothing left to do."""
        win = start()
        assert not hasattr(win.blueprint_tracker_tab, "mark_owned_dirty")
        assert not hasattr(MainWindow, "_on_apply_owned_tags_clicked")
        _move(win, "Shield A")
        entry = next(e for e in win.entries if e.key == "Bounty_Desc_001")
        assert OWNED_A in entry.original_value
