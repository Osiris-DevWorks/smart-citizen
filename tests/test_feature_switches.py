"""The Features switches (5.0.0): turn a part of Smart Citizen off for a
simpler app. Off hides its tab and stops its work, and nothing it saved is
deleted. The Config tab's Features box and the Simple page's ticks are the
same switches."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QSettings

from src.gui.features_box import FeaturesBox, FeatureTicks, apply_shown
from src.gui.main_window import _ApplyMergeInputs, _merge_for_apply
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window

ALL = AppSettings.FEATURES


@pytest.fixture
def store(tmp_path, monkeypatch):
    shared = QSettings(str(tmp_path / "reg.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(AppSettings, "settings", staticmethod(lambda: shared))
    return shared


def _inputs(**overrides) -> _ApplyMergeInputs:
    values = dict(user_overrides={}, include_new=False, owned=set(),
                  enclosings=(), bp_header=None, sc_language_id="english")
    values.update(overrides)
    return _ApplyMergeInputs(**values)


class TestSaved:
    def test_every_switch_starts_on(self, store):
        assert AppSettings.get_features_on() == {name: True for name in ALL}

    def test_a_choice_is_kept(self, store):
        AppSettings.set_feature_on(AppSettings.FEATURE_OVERLAY, False)
        assert AppSettings.get_feature_on(AppSettings.FEATURE_OVERLAY) is False
        assert AppSettings.get_feature_on(AppSettings.FEATURE_SAFE_CITIZEN) is True

    def test_an_unknown_switch_is_refused(self, store):
        with pytest.raises(KeyError):
            AppSettings.get_feature_on("citizen_guard_typo")

    def test_backups_and_smart_sync_carry_them(self):
        defaults = AppSettings.profile_default_values()
        for name in ALL:
            key = AppSettings.feature_key(name)
            assert defaults[key] is True
            assert key not in AppSettings.PROFILE_EXCLUDE_KEYS


class TestApplyShown:
    def test_apply_needs_generated_text_or_edits(self):
        on = {name: True for name in ALL}
        assert apply_shown(on)
        assert apply_shown({**on, AppSettings.FEATURE_ENHANCEMENTS: False})
        assert apply_shown({**on, AppSettings.FEATURE_STRING_EDITOR: False})
        none = {**on, AppSettings.FEATURE_ENHANCEMENTS: False,
                AppSettings.FEATURE_STRING_EDITOR: False, AppSettings.FEATURE_ASOP_ORDER: False}
        assert not apply_shown(none)
        assert apply_shown({**none, AppSettings.FEATURE_ASOP_ORDER: True})


class TestMerge:
    SOURCES = {"global": {"a": "stock", "b": "stock"}, "enhancements": {"b": "enhanced"}}

    def _merge(self, **flags):
        sources = {name: dict(values) for name, values in self.SOURCES.items()}
        merged = _merge_for_apply(sources, ["global", "enhancements"],
                                  _inputs(user_overrides={"a": "mine"}, **flags))
        return merged, sources

    def test_all_on_writes_both(self):
        merged, _ = self._merge()
        assert (merged["a"], merged["b"]) == ("mine", "enhanced")

    def test_enhancements_off_leaves_the_generated_text_out(self):
        merged, sources = self._merge(game_text=False)
        assert (merged["a"], merged["b"]) == ("mine", "stock")
        # The success box counts from what was merged.
        assert "enhancements" not in sources

    def test_string_editor_off_pauses_the_edits(self):
        merged, _ = self._merge(string_edits=False)
        assert (merged["a"], merged["b"]) == ("stock", "enhanced")

    @pytest.mark.parametrize("edits, ships, expected", [
        (True, False, ("mine", "My Hyun")), (False, True, ("stock", "My Hyun")),
        (False, False, ("stock", "Gatac Hyun"))])
    def test_ship_names_go_with_either_of_the_two(self, edits, ships, expected):
        """The String Editor's and the ASOP tab's, from the table and from
        user.ini alike."""
        ship, mine = "vehicle_NameGAMA_Hyun", {"a": "mine", "vehicle_NameGAMA_Hyun": "My Hyun"}
        for overrides, user in ((mine, {}), ({}, mine)):
            sources = {"global": {"a": "stock", ship: "Gatac Hyun"}, "user": dict(user)}
            merged = _merge_for_apply(sources, ["global", "user"], _inputs(
                user_overrides=overrides, string_edits=edits, ship_names=ships))
            assert (merged["a"], merged[ship]) == expected

    def test_user_source_is_left_out_too(self):
        sources = {"global": {"a": "stock"}, "user": {"a": "on disk"}}
        merged = _merge_for_apply(sources, ["global", "user"], _inputs(string_edits=False))
        assert merged["a"] == "stock"


class TestBoxes:
    @pytest.mark.parametrize("kind", [FeaturesBox, FeatureTicks])
    def test_a_tick_saves_and_says_so(self, qapp, store, kind):
        box = kind()
        heard = []
        box.toggled.connect(lambda name, on: heard.append((name, on)))
        box.ticks[AppSettings.FEATURE_BLUEPRINT_TRACKER].click()
        assert heard == [(AppSettings.FEATURE_BLUEPRINT_TRACKER, False)]
        assert AppSettings.get_feature_on(AppSettings.FEATURE_BLUEPRINT_TRACKER) is False

    def test_show_features_saves_nothing(self, qapp, store):
        box = FeatureTicks()
        heard = []
        box.toggled.connect(lambda *args: heard.append(args))
        box.show_features({**{name: True for name in ALL}, AppSettings.FEATURE_OVERLAY: False})
        assert not box.ticks[AppSettings.FEATURE_OVERLAY].isChecked()
        assert heard == []
        assert AppSettings.get_feature_on(AppSettings.FEATURE_OVERLAY) is True


@pytest.fixture
def window(qapp, tmp_path):
    with pytest.MonkeyPatch.context() as patch:
        built = build_main_window(tmp_path, patch, AppSettings.UI_MODE_ADVANCED)
        built.show()
        qapp.processEvents()
        yield built
        retire_main_window(built)


def _shown_tabs(window) -> list:
    return [window.tabs.widget(i) for i in range(window.tabs.count())
            if window.tabs.isTabVisible(i)]


class TestWindow:
    def test_off_hides_the_tab_and_on_brings_it_back(self, window):
        tick = window.config_tab.features_box.ticks[AppSettings.FEATURE_BLUEPRINT_TRACKER]
        tick.click()
        assert window.blueprint_tracker_tab not in _shown_tabs(window)
        assert not window.simple_page.features.ticks[
            AppSettings.FEATURE_BLUEPRINT_TRACKER].isChecked()
        tick.click()
        assert window.blueprint_tracker_tab in _shown_tabs(window)

    def test_config_and_log_always_show(self, window):
        for tick in window.config_tab.features_box.ticks.values():
            tick.click()
        assert _shown_tabs(window) == [window.config_tab, window.log_tab]
        assert window.tabs.currentWidget() is window.config_tab

    def test_overlay_off_hides_its_button_and_will_not_start(self, window):
        window.simple_page.features.ticks[AppSettings.FEATURE_OVERLAY].click()
        assert window.sco_btn.isHidden()
        assert window.simple_page.overlay_btn.isHidden()
        window.sco_btn.setChecked(True)
        assert not window.sco_btn.isChecked()
        assert window._sco_overlay is None

    def test_apply_hides_only_with_nothing_to_write(self, window):
        ticks = window.config_tab.features_box.ticks
        ticks[AppSettings.FEATURE_ENHANCEMENTS].click()
        assert not window.apply_btn.isHidden()
        ticks[AppSettings.FEATURE_STRING_EDITOR].click()
        assert not window.apply_btn.isHidden()          # the ships' names are left
        ticks[AppSettings.FEATURE_ASOP_ORDER].click()
        assert window.apply_btn.isHidden()
        assert window.simple_page.generate_apply_btn.isHidden()

    def test_safe_citizen_off_stops_it(self, window):
        AppSettings.set_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON, True)
        window.config_tab.features_box.ticks[AppSettings.FEATURE_SAFE_CITIZEN].click()
        assert not window._safe_citizen.on
        assert not window._telemetry_wanted()
        # Its own switch is kept for when it comes back.
        assert AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON)

    def test_the_tour_leaves_out_what_is_off(self, window):
        window.config_tab.features_box.ticks[AppSettings.FEATURE_ENHANCEMENTS].click()
        assert window._tour_step_switched_off("enh_tag_builder")
        assert window._tour_step_switched_off("enhancements")
        assert not window._tour_step_switched_off("blueprint_tracker")
        assert not window._tour_step_switched_off("apply")

    def test_merge_inputs_follow_the_switches(self, window):
        AppSettings.set_owned_items({"Some Rifle"})
        ticks = window.config_tab.features_box.ticks
        for name in (AppSettings.FEATURE_ENHANCEMENTS, AppSettings.FEATURE_STRING_EDITOR,
                     AppSettings.FEATURE_BLUEPRINT_TRACKER, AppSettings.FEATURE_ASOP_ORDER):
            ticks[name].click()
        inputs = window._apply_merge_inputs()
        assert (inputs.game_text, inputs.string_edits, inputs.ship_names, inputs.owned) == (
            False, False, False, set())
        # The Owned set itself is kept.
        assert AppSettings.get_owned_items() == {"Some Rifle"}
