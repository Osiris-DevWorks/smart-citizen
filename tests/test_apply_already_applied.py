"""Tests for the "is the loaded state already applied?" check that lets the
Apply button read green instead of unconditionally red (#387, #397, #398).

Three layers, all driven without constructing the whole window:

* Pure functions: ``_matches_applied_output`` (the comparison),
  ``_user_cfg_language_matches``, ``_merge_for_apply`` (the merge Apply to
  Game and the check share), ``_compute_already_applied`` (what the
  background worker runs).
* ``MainWindow._apply_merge_inputs``: the main-thread snapshot of everything
  the merge reads.
* The check's lifecycle on ``MainWindow`` (start, stale-result handling,
  one-thread-at-a-time reruns, settling on close), driven on a lightweight
  stand-in ``self`` with a fake worker so no thread is involved.

The comparison walks stock_dict's own keys, then the keys only merged_dict
has: the New strings _merge_for_apply left in, which merge_ini_files (the real
writer) adds at the end of the file. Those must be the same in the applied
file, no fewer and no more. The whole round trip with discovered items is in
test_include_discovered_items.py.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import src.gui.main_window as main_window
from src.gui.main_window import (
    MainWindow,
    _ApplyMergeInputs,
    _AppliedStateSnapshot,
    _compute_already_applied,
    _matches_applied_output,
    _merge_for_apply,
    _user_cfg_language_matches,
)
from src.utils.settings import AppSettings
from src.utils.version import get_version

pytestmark = pytest.mark.unit


class TestMatchesAppliedOutput:
    def test_empty_stock_dict_is_vacuously_true(self):
        assert _matches_applied_output({}, {}, {}) is True

    def test_untouched_stock_values_match(self):
        """No overrides in merged_dict: applied_dict must equal stock as-is."""
        stock = {"a": "1", "b": "2"}
        applied = {"a": "1", "b": "2"}
        assert _matches_applied_output(stock, {}, applied) is True

    def test_stale_stock_value_on_disk_is_dirty(self):
        """Nothing overrides "a", but the on-disk value has drifted from
        stock (e.g. a stock update since the last apply) -- needs re-apply."""
        stock = {"a": "1"}
        applied = {"a": "stale"}
        assert _matches_applied_output(stock, {}, applied) is False

    def test_applied_override_already_matches(self):
        """merged_dict overrides "a"; the file already has that override."""
        stock = {"a": "1"}
        merged = {"a": "overridden"}
        applied = {"a": "overridden"}
        assert _matches_applied_output(stock, merged, applied) is True

    def test_applied_override_not_yet_written_is_dirty(self):
        """merged_dict overrides "a", but the file still has the stock
        value -- a real apply would change it."""
        stock = {"a": "1"}
        merged = {"a": "overridden"}
        applied = {"a": "1"}
        assert _matches_applied_output(stock, merged, applied) is False

    def test_an_added_key_must_be_in_the_file(self):
        """merge_ini_files adds a key stock_dict doesn't have, so a file
        without it, or with another text for it, is not what an apply would
        write."""
        stock = {"a": "1"}
        merged = {"a": "1", "new_key": "something new"}
        assert _matches_applied_output(stock, merged, dict(merged)) is True
        assert _matches_applied_output(stock, merged, {"a": "1"}) is False
        assert _matches_applied_output(stock, merged, {"a": "1", "new_key": "older"}) is False

    def test_an_added_key_no_longer_wanted_is_dirty(self):
        """Applied with Include discovered items on, then switched off: a new
        apply would take the key out again."""
        stock = {"a": "1"}
        applied = {"a": "1", "new_key": "something new"}
        assert _matches_applied_output(stock, {"a": "1"}, applied) is False

    def test_missing_key_in_applied_file_is_dirty(self):
        stock = {"a": "1"}
        applied = {}  # key absent from the file entirely
        assert _matches_applied_output(stock, {}, applied) is False

    def test_mixed_stock_keys_some_overridden_some_not(self):
        stock = {"a": "1", "b": "2", "c": "3"}
        merged = {"b": "overridden"}
        applied = {"a": "1", "b": "overridden", "c": "3"}
        assert _matches_applied_output(stock, merged, applied) is True

        # Flip one stock-passthrough key stale -> dirty.
        applied_stale = {"a": "1", "b": "overridden", "c": "STALE"}
        assert _matches_applied_output(stock, merged, applied_stale) is False


class TestUserCfgLanguageMatches:
    """#398 review: _compute_already_applied's file-content comparison alone
    missed a real bug. Switching the language selector in Smart Citizen's
    UI never touches user.cfg by itself (only window init and apply-to-game
    time do) -- so switching back to a language that was fully applied in
    the past, with no merge change since, read as "already applied" purely
    on content, even while user.cfg's g_language still pointed at whatever
    language was applied most recently. Green AND disabled, with Apply (the
    only thing that fixes g_language) now unreachable.
    """

    def test_matching_language_is_true(self):
        assert _user_cfg_language_matches("french", "french_(france)") is True

    def test_mismatched_language_is_false(self):
        """The exact bug: selected language is French, but user.cfg still
        has German from whatever was applied most recently."""
        assert _user_cfg_language_matches("french", "german_(germany)") is False

    def test_case_insensitive_match(self):
        """user.cfg's own parser is case-insensitive on the value (see
        ensure_user_cfg_language) -- this comparison must be too, or a
        cosmetic case difference alone would falsely show dirty forever."""
        assert _user_cfg_language_matches("french", "French_(France)") is True

    def test_missing_user_cfg_value_is_false(self):
        """No g_language line in user.cfg at all (fresh install, never
        applied) -- must not match, since nothing has actually applied yet."""
        assert _user_cfg_language_matches("french", None) is False

    def test_unmapped_language_falls_back_to_itself(self):
        """A selected_language not in SC_LANGUAGE_IDS (shouldn't happen in
        practice, but _compute_already_applied must not crash on it) falls
        back to comparing the raw value, same as SC_LANGUAGE_IDS.get's own
        default-to-key behavior everywhere else it's used."""
        assert _user_cfg_language_matches("klingon", "klingon") is True
        assert _user_cfg_language_matches("klingon", "english") is False

def _inputs(**overrides) -> _ApplyMergeInputs:
    values = dict(
        user_overrides={}, include_new=False, owned=set(),
        enclosings=(), bp_header=None, sc_language_id="english",
    )
    values.update(overrides)
    return _ApplyMergeInputs(**values)


class TestMergeForApply:
    """The one merge Apply to Game and the background check both run, so the
    check can never compute different content than a real apply writes."""

    def test_user_overrides_win_over_every_source(self):
        sources = {"global": {"a": "stock"}, "enhancements": {"a": "enhanced"}}
        merged = _merge_for_apply(
            sources, ["global", "enhancements"], _inputs(user_overrides={"a": "mine"}),
        )
        assert merged["a"] == "mine"

    def test_later_sources_override_earlier_ones(self):
        sources = {"global": {"a": "stock"}, "enhancements": {"a": "enhanced"}}
        merged = _merge_for_apply(sources, ["global", "enhancements"], _inputs())
        assert merged["a"] == "enhanced"

    def test_discovered_items_are_left_out_while_the_box_is_empty(self):
        """Also out of the enhancements source, which the counts read."""
        sources = {
            "global": {"a": "stock"},
            "enhancements": {"a": "enhanced", "new_key": "discovered"},
        }
        merged = _merge_for_apply(sources, ["global", "enhancements"], _inputs())
        assert merged == {"a": "enhanced"}
        assert sources["enhancements"] == {"a": "enhanced"}

    def test_discovered_items_are_kept_with_the_box_ticked(self):
        sources = {"global": {"a": "stock"}, "enhancements": {"new_key": "discovered"}}
        merged = _merge_for_apply(
            sources, ["global", "enhancements"], _inputs(include_new=True))
        assert merged == {"a": "stock", "new_key": "discovered"}

    def test_the_users_own_text_for_one_is_kept_either_way(self):
        for include_new in (False, True):
            sources = {"global": {"a": "stock"}, "enhancements": {"new_key": "discovered"}}
            merged = _merge_for_apply(
                sources, ["global", "enhancements"],
                _inputs(user_overrides={"new_key": "mine"}, include_new=include_new),
            )
            assert merged == {"a": "stock", "new_key": "mine"}, include_new

    def test_the_stock_source_is_never_touched(self):
        """apply_to_game reads the stock keys from it after the merge."""
        stock = {"a": "stock"}
        sources = {"global": stock, "enhancements": {"new_key": "discovered"}}
        _merge_for_apply(sources, ["global", "enhancements"], _inputs(include_new=True))
        assert sources["global"] is stock
        assert stock == {"a": "stock"}

    def test_owned_weave_is_skipped_when_nothing_is_owned(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "src.utils.owned_items.apply_owned_to_value",
            lambda value, *a, **k: calls.append(value) or value,
        )
        _merge_for_apply({"global": {"a": "x"}}, ["global"], _inputs())
        assert calls == []

    def test_owned_weave_receives_the_snapshot_arguments(self, monkeypatch):
        seen = []

        def fake(value, owned, enclosings=None, bp_header=None, written=None):
            seen.append((value, owned, enclosings, bp_header, written))
            return value + "!"

        monkeypatch.setattr("src.utils.owned_items.apply_owned_to_value", fake)
        merged = _merge_for_apply(
            {"global": {"item_NameA": "Item"}, "enhancements": {"item_NameA": "[S1] Item"}},
            ["global", "enhancements"],
            _inputs(owned={"Item"}, enclosings=(("[", "]"),), bp_header="BP"),
        )
        # With how each item is written in the strings it writes.
        written = {"[S1] Item": "Item", "Item": "Item"}
        assert seen == [("[S1] Item", {"Item"}, (("[", "]"),), "BP", written)]
        assert merged["item_NameA"] == "[S1] Item!"

    def test_frontend_version_chip_is_stamped_only_when_the_key_exists(self):
        with_key = _merge_for_apply(
            {"global": {"Frontend_PU_Version": "Alpha 4.0"}}, ["global"], _inputs(),
        )
        assert with_key["Frontend_PU_Version"].endswith(
            f"Localizations Enhanced with Smart Citizen v{get_version()}"
        )
        without_key = _merge_for_apply({"global": {"a": "x"}}, ["global"], _inputs())
        assert "Frontend_PU_Version" not in without_key

    def test_the_play_button_gets_the_reminder_only_when_the_key_exists(self):
        stock = {"Frontend_play_star_citizen": "Play Star Citizen"}
        with_key = _merge_for_apply({"global": stock}, ["global"], _inputs())
        label, reminder = with_key["Frontend_play_star_citizen"].split("\\n")
        assert label.lstrip("\u00a0") == "Play Star Citizen"  # centred with no-break spaces
        assert reminder == "Run Smart Citizen after every patch"
        without_key = _merge_for_apply({"global": {"a": "x"}}, ["global"], _inputs())
        assert "Frontend_play_star_citizen" not in without_key

    def test_the_play_button_is_centred_in_the_font_of_the_language_slot(self):
        # The Korean slot draws the button in Noto Sans, where the label needs
        # 23 no-break spaces, and English in Blender Pro Medium, where it needs 19.
        def label(slot):
            stock = {"Frontend_play_star_citizen": "Play Star Citizen"}
            merged = _merge_for_apply({"global": stock}, ["global"], _inputs(sc_language_id=slot))
            return merged["Frontend_play_star_citizen"].split("\\n")[0]

        assert label("korean_(south_korea)") == "\u00a0" * 23 + "Play Star Citizen"
        assert label("english") == "\u00a0" * 19 + "Play Star Citizen"

    def test_modified_journal_entries_are_stamped_and_stock_ones_are_not(self):
        sources = {"global": {"journal_a_body": "stock a", "journal_b_body": "stock b"}}
        merged = _merge_for_apply(
            sources, ["global"], _inputs(user_overrides={"journal_a_body": "mine"}),
        )
        assert merged["journal_a_body"].endswith(f"[Edited with Smart Citizen v{get_version()}]")
        assert merged["journal_b_body"] == "stock b"


class _Entry:
    def __init__(self, key, custom_value="", status="Unmodified"):
        self.key = key
        self.custom_value = custom_value
        self.status = status


class _InputsWindow:
    """Carries just what _apply_merge_inputs touches."""

    _apply_merge_inputs = MainWindow._apply_merge_inputs
    _build_apply_merged_dict = MainWindow._build_apply_merged_dict
    _bp_complete_record = MainWindow._bp_complete_record

    def __init__(self, entries, bp_header=None, mission_bp_descs=None):
        self.entries = entries
        self._header = bp_header
        self._mission_bp_descs = mission_bp_descs or {}

    def _bp_header(self):
        return self._header

    def _read_mission_bp_descs(self):
        """The record is handed in; the real method reads it from disk."""


@pytest.fixture
def settings(monkeypatch):
    state = {
        "include_new": True, "owned": set(), "tag_configs": {"cfg": 1}, "tag_config_reads": 0,
        "language": "english",
    }

    def get_all_tag_configs():
        state["tag_config_reads"] += 1
        return state["tag_configs"]

    monkeypatch.setattr(
        AppSettings, "get_selected_language", staticmethod(lambda: state["language"]),
    )
    monkeypatch.setattr(AppSettings, "get_include_new_lines", staticmethod(lambda: state["include_new"]))
    monkeypatch.setattr(AppSettings, "get_owned_items", staticmethod(lambda: set(state["owned"])))
    monkeypatch.setattr(AppSettings, "get_all_tag_configs", staticmethod(get_all_tag_configs))
    return state


class TestApplyMergeInputs:
    """The main-thread snapshot the merge (and the worker) runs from."""

    def test_overrides_come_only_from_entries_with_a_custom_value(self, settings):
        window = _InputsWindow([_Entry("a", "x"), _Entry("b", ""), _Entry("c", "y")])
        assert window._apply_merge_inputs().user_overrides == {"a": "x", "c": "y"}

    @pytest.mark.parametrize("ticked", [True, False])
    def test_include_discovered_items_is_captured(self, settings, ticked):
        settings["include_new"] = ticked
        window = _InputsWindow([_Entry("new", "", "New"), _Entry("new_edited", "mine", "New")])
        inputs = window._apply_merge_inputs()
        assert inputs.include_new is ticked
        assert inputs.user_overrides == {"new_edited": "mine"}

    def test_the_tables_statuses_do_not_decide(self, settings):
        """Simple mode applies straight after a generation, before the reload,
        so the table can know none of the discovered items yet. They are still
        left out while the box is empty."""
        settings["include_new"] = False
        window = _InputsWindow([_Entry("a")])  # loaded before the generation
        merged = window._build_apply_merged_dict(
            {"global": {"a": "stock"}, "enhancements": {"new_key": "discovered"}},
            ["global", "enhancements"],
        )
        assert merged == {"a": "stock"}

    def test_tag_configs_are_not_read_when_nothing_is_owned(self, settings):
        window = _InputsWindow([])
        inputs = window._apply_merge_inputs()
        assert inputs.owned == set()
        assert inputs.enclosings == ()
        assert settings["tag_config_reads"] == 0

    def test_owned_items_pull_enclosings_from_the_tag_configs(self, settings, monkeypatch):
        settings["owned"] = {"Item"}
        passed = []

        def fake_enclosings(tag_configs):
            passed.append(tag_configs)
            return (("[", "]"),)

        monkeypatch.setattr("src.utils.owned_items.enclosings_from_tag_configs", fake_enclosings)
        inputs = _InputsWindow([])._apply_merge_inputs()
        assert inputs.owned == {"Item"}
        assert inputs.enclosings == (("[", "]"),)
        assert passed == [{"cfg": 1}]

    @pytest.mark.parametrize("ticked", [True, False])
    def test_the_patch_reminder_is_captured(self, settings, monkeypatch, ticked):
        monkeypatch.setattr(AppSettings, "get_patch_reminder", staticmethod(lambda: ticked))
        assert _InputsWindow([])._apply_merge_inputs().patch_reminder is ticked

    def test_blueprint_header_is_captured(self, settings):
        assert _InputsWindow([], bp_header="Blueprints")._apply_merge_inputs().bp_header == "Blueprints"

    def test_the_language_slot_is_captured(self, settings):
        # The game's slot for the selected language, which picks the font the
        # Play button reminder is centred in: Russian borrows the Korean one.
        settings["language"] = "russian"
        assert _InputsWindow([])._apply_merge_inputs().sc_language_id == "korean_(south_korea)"

    def test_the_language_slot_has_no_default(self):
        # Inputs built without it fail at once, rather than centring every
        # language in Blender Pro.
        with pytest.raises(TypeError, match="sc_language_id"):
            _ApplyMergeInputs(
                user_overrides={}, include_new=False, owned=set(),
                enclosings=(), bp_header=None,
            )

    def test_apply_to_game_merges_exactly_what_the_snapshot_would(self, settings):
        """_build_apply_merged_dict (apply_to_game's entry) is the pure merge
        over the same snapshot the background check uses."""
        window = _InputsWindow([_Entry("a", "mine")])
        sources = {"global": {"a": "stock", "b": "stock"}}
        via_window = window._build_apply_merged_dict({"global": dict(sources["global"])}, ["global"])
        direct = _merge_for_apply(
            {"global": dict(sources["global"])}, ["global"], window._apply_merge_inputs(),
        )
        assert via_window == direct
        assert via_window["a"] == "mine"


class TestComputeAlreadyApplied:
    """What AppliedStateWorker runs: the same verdict the synchronous check
    used to give, from a snapshot instead of live window state."""

    STOCK = {"a": "stock a", "b": "stock b"}

    @pytest.fixture
    def env(self, tmp_path, monkeypatch):
        channel = tmp_path / "LIVE"
        channel.mkdir()
        (channel / "user.cfg").write_text("g_language = french_(france)\n", encoding="utf-8")
        applied = tmp_path / "global.ini"
        loads = []

        def fake_load():
            loads.append(1)
            return {"global": dict(self.STOCK)}, ["global"], {}

        monkeypatch.setattr(main_window, "load_sources_from_settings", fake_load)
        parses = []
        real_parse = main_window.parse_ini_file

        def counting_parse(path, *a, **k):
            parses.append(path)
            return real_parse(path, *a, **k)

        monkeypatch.setattr(main_window, "parse_ini_file", counting_parse)
        return type("Env", (), {
            "channel": channel, "applied": applied, "loads": loads, "parses": parses,
        })

    def _write_applied(self, env, mapping):
        env.applied.write_text("".join(f"{k}={v}\n" for k, v in mapping.items()), encoding="utf-8")

    def _snapshot(self, env, overrides=None, language="french"):
        return _AppliedStateSnapshot(
            merge_inputs=_inputs(user_overrides=overrides or {}),
            target_path=env.applied,
            channel_path=str(env.channel),
            selected_language=language,
        )

    def test_true_when_content_and_g_language_both_match(self, env):
        self._write_applied(env, self.STOCK)
        assert _compute_already_applied(self._snapshot(env)) is True

    def test_false_when_nothing_has_been_applied_yet(self, env):
        assert _compute_already_applied(self._snapshot(env)) is False
        assert env.loads == []  # no point re-reading every source

    def test_false_when_no_stock_base_is_loaded(self, env, monkeypatch):
        self._write_applied(env, self.STOCK)
        monkeypatch.setattr(main_window, "load_sources_from_settings", lambda: ({"global": {}}, ["global"], {}))
        assert _compute_already_applied(self._snapshot(env)) is False

    def test_false_when_the_applied_content_is_stale(self, env):
        self._write_applied(env, {"a": "old", "b": "stock b"})
        assert _compute_already_applied(self._snapshot(env)) is False

    def test_a_snapshot_override_is_expected_in_the_applied_file(self, env):
        self._write_applied(env, {"a": "mine", "b": "stock b"})
        assert _compute_already_applied(self._snapshot(env, overrides={"a": "mine"})) is True
        self._write_applied(env, self.STOCK)
        assert _compute_already_applied(self._snapshot(env, overrides={"a": "mine"})) is False

    def test_an_override_cleared_in_memory_is_not_read_back_from_user_ini(self, env, monkeypatch):
        """user.ini on disk still holds an override the user has since cleared
        (Apply hasn't saved yet). Apply rewrites user.ini from the loaded
        entries first, so it would write stock "a"; the check must not read the
        stale override back and call the old applied file current."""
        self._write_applied(env, {"a": "mine", "b": "stock b"})
        monkeypatch.setattr(main_window, "load_sources_from_settings", lambda: (
            {"global": dict(self.STOCK), "user": {"a": "mine"}}, ["global", "user"], {},
        ))
        assert _compute_already_applied(self._snapshot(env, overrides={})) is False
        # ...while an override still in memory is expected, as before.
        assert _compute_already_applied(self._snapshot(env, overrides={"a": "mine"})) is True

    def test_an_override_with_whitespace_reads_as_applied_after_a_real_apply(self, env, tmp_path):
        """A space favourite prefix (#100) is written verbatim, so the applied
        file holds it and the check must read it back verbatim too. Stripping
        the applied values made such an override compare unequal after every
        real apply, and the button stayed red."""
        from src.merger.ini_merger import merge_ini_files

        base = tmp_path / "base.ini"
        base.write_text("a=stock a\nb=stock b\n", encoding="utf-8")
        merge_ini_files(str(base), {"a": " *mine ", "b": "stock b"}, str(env.applied))

        assert _compute_already_applied(self._snapshot(env, overrides={"a": " *mine "})) is True
        # A different amount of whitespace is a real difference, not a match.
        assert _compute_already_applied(self._snapshot(env, overrides={"a": "*mine"})) is False

    def test_the_play_button_reminder_reads_as_applied_after_a_real_apply(
        self, env, tmp_path, monkeypatch,
    ):
        """Apply adds the Play button reminder in _merge_for_apply, the merge
        the check shares, so the button reads green after a real apply. A file
        applied without the reminder, by a version before it, reads as not
        applied, so the next Apply adds it."""
        from src.merger.ini_merger import merge_ini_files

        stock = {"Frontend_play_star_citizen": "Play Star Citizen", "b": "stock b"}
        monkeypatch.setattr(main_window, "load_sources_from_settings", lambda: (
            {"global": dict(stock)}, ["global"], {},
        ))
        base = tmp_path / "base.ini"
        base.write_text("".join(f"{k}={v}\n" for k, v in stock.items()), encoding="utf-8")
        merged = _merge_for_apply({"global": dict(stock)}, ["global"], _inputs())
        merge_ini_files(str(base), merged, str(env.applied))
        assert _compute_already_applied(self._snapshot(env)) is True

        self._write_applied(env, stock)
        assert _compute_already_applied(self._snapshot(env)) is False

    def test_false_when_user_cfg_points_at_another_language(self, env):
        """Content matches, but switching language in the UI never touches
        user.cfg, so the game would still load the other language."""
        self._write_applied(env, self.STOCK)
        (env.channel / "user.cfg").write_text("g_language = german_(germany)\n", encoding="utf-8")
        assert _compute_already_applied(self._snapshot(env)) is False

    def test_false_for_korean_while_russian_content_is_applied(self, env):
        """Russian and Korean share korean_(south_korea), so user.cfg reads
        the same for both. With Korean selected and Russian strings in the
        game file, only the content can tell them apart, and it must read
        "not applied" so Apply stays reachable."""
        cfg = env.channel / "user.cfg"
        cfg.write_text("g_language = korean_(south_korea)\n", encoding="utf-8")
        self._write_applied(env, {"a": "русский a", "b": "русский b"})
        assert _compute_already_applied(self._snapshot(env, language="korean")) is False
        # The same file with Russian selected and loaded is applied.
        self._write_applied(env, self.STOCK)
        assert _compute_already_applied(self._snapshot(env, language="russian")) is True

    def test_false_when_user_cfg_is_missing(self, env):
        self._write_applied(env, self.STOCK)
        (env.channel / "user.cfg").unlink()
        assert _compute_already_applied(self._snapshot(env)) is False

    def test_stopping_early_skips_the_expensive_steps(self, env):
        self._write_applied(env, self.STOCK)
        assert _compute_already_applied(self._snapshot(env), should_stop=lambda: True) is False
        assert env.parses == []  # never got as far as parsing the applied file

    def test_stopping_after_the_parse_is_honoured_too(self, env):
        """A stop requested during the applied-file parse must not be
        overridden by a content match that finished a moment later."""
        self._write_applied(env, self.STOCK)
        answers = iter([False, False, True])
        assert _compute_already_applied(self._snapshot(env), should_stop=lambda: next(answers)) is False
        assert len(env.parses) == 1


class _FakeSignal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self, value):
        for callback in list(self.callbacks):
            callback(value)


class _FakeWorker:
    """Stands in for AppliedStateWorker: records what MainWindow does with it
    and lets a test decide when, and with what, the check finishes."""

    instances: list = []

    def __init__(self, compute, snapshot, token):
        self.compute = compute
        self.snapshot = snapshot
        self.token = token
        self.result = False
        self.started = False
        self.quit_called = False
        self.delete_later_called = False
        self.wait_called = False
        self.interrupted = False
        self.waits_to_finish = True
        self.finished = _FakeSignal()
        _FakeWorker.instances.append(self)

    def start(self):
        self.started = True

    def quit(self):
        self.quit_called = True

    def deleteLater(self):
        self.delete_later_called = True

    def requestInterruption(self):
        self.interrupted = True

    def wait(self, timeout=None):
        # Once interrupted, a stuck worker finishes too unless a test says otherwise.
        self.wait_called = True
        return self.waits_to_finish

    def finish(self, result):
        """The thread finishing and delivering its verdict to the GUI thread."""
        self.result = result
        self.finished.emit(result)


class _NoTickPending:
    """The Enhancements tab with no category tick waiting to be saved, which
    a verdict checks before it turns Apply green (#532). Its bar is
    test_enhancements_tab_bar.py's."""

    def has_pending_category_changes(self):
        return False

    def has_pending_unticks(self):
        return False

    def set_apply_due(self, due):
        pass


class _Window:
    """Carries just what the already-applied check touches, with the real
    MainWindow methods bound onto it."""

    _refresh_apply_dirty_after_reload = MainWindow._refresh_apply_dirty_after_reload
    _invalidate_applied_check = MainWindow._invalidate_applied_check
    _launch_applied_state_check = MainWindow._launch_applied_state_check
    _on_applied_state_ready = MainWindow._on_applied_state_ready
    _apply_applied_state_verdict = MainWindow._apply_applied_state_verdict
    _ticks_light_apply = MainWindow._ticks_light_apply
    _settle_applied_state_check = MainWindow._settle_applied_state_check
    _mark_apply_dirty = MainWindow._mark_apply_dirty
    _mark_applied = MainWindow._mark_applied
    _mark_game_file_changed = MainWindow._mark_game_file_changed
    _show_apply_state_on_tab = MainWindow._show_apply_state_on_tab
    entries = ("loaded",)
    _apply_dirty = True

    def __init__(self):
        self._applied_state_worker = None
        self._applied_check_token = 0
        self._applied_check_rerun_pending = False
        self._initial_load_done = True
        self._session_has_unapplied_edit = True
        self.enhancements_tab = _NoTickPending()
        self.dirty_calls: list[bool] = []
        self.snapshots_taken = 0
        self.fail_snapshot = False

    def _apply_merge_inputs(self):
        if self.fail_snapshot:
            raise RuntimeError("snapshot failed")
        self.snapshots_taken += 1
        return "merge-inputs"

    def _set_apply_btn_dirty(self, dirty: bool) -> None:
        self.dirty_calls.append(dirty)

    def _keep_tags_in_game(self) -> None:
        """The Blueprint Tracker's line, in test_owned_tags_in_game.py."""


@pytest.fixture
def window(monkeypatch):
    _FakeWorker.instances = []
    monkeypatch.setattr(main_window, "AppliedStateWorker", _FakeWorker)
    monkeypatch.setattr(AppSettings, "get_global_ini_path", staticmethod(lambda: Path("applied.ini")))
    monkeypatch.setattr(AppSettings, "get_game_install_path", staticmethod(lambda: "C:/SC/LIVE"))
    monkeypatch.setattr(AppSettings, "get_selected_language", staticmethod(lambda: "french"))
    return _Window()


class TestAppliedStateLifecycle:
    """The check runs off the GUI thread, so the window has to cope with
    results that arrive late. Whatever changed the state in the meantime (an
    edit, a successful apply, a newer reload) already set the right button
    state and must keep it."""

    def test_a_reload_starts_one_check_from_a_fresh_snapshot(self, window):
        window._refresh_apply_dirty_after_reload()
        (worker,) = _FakeWorker.instances
        assert worker.started
        assert worker.compute is _compute_already_applied
        assert worker.snapshot == _AppliedStateSnapshot(
            merge_inputs="merge-inputs", target_path=Path("applied.ini"),
            channel_path="C:/SC/LIVE", selected_language="french",
        )
        assert worker.token == window._applied_check_token
        assert window._applied_state_worker is worker

    def test_already_applied_turns_green_and_clears_the_session_flag(self, window):
        window._refresh_apply_dirty_after_reload()
        _FakeWorker.instances[0].finish(True)
        assert window.dirty_calls == [False]
        assert window._session_has_unapplied_edit is False
        assert window._applied_state_worker is None

    def test_a_finished_worker_gets_the_standard_cleanup(self, window):
        """quit() + wait(), as the root CLAUDE.md threading model asks, then
        deleteLater() so the finished thread object is freed."""
        window._refresh_apply_dirty_after_reload()
        worker = _FakeWorker.instances[0]
        worker.finish(True)
        assert worker.quit_called and worker.wait_called and worker.delete_later_called

    def test_not_applied_stays_red_and_leaves_the_session_flag_alone(self, window):
        """A genuinely dirty reload (e.g. just regenerated enhancements, not
        yet applied) must still show red, and must not clear a session flag a
        real earlier edit set."""
        window._refresh_apply_dirty_after_reload()
        _FakeWorker.instances[0].finish(False)
        assert window.dirty_calls == [True]
        assert window._session_has_unapplied_edit is True

    def test_an_edit_during_the_check_discards_its_verdict(self, window):
        """The snapshot predates the edit, so a green verdict computed from it
        would hide the pending change. _mark_apply_dirty, and a successful
        apply, both go through _invalidate_applied_check."""
        window._refresh_apply_dirty_after_reload()
        window._invalidate_applied_check()
        _FakeWorker.instances[0].finish(True)
        assert window.dirty_calls == []
        assert window._session_has_unapplied_edit is True

    def test_a_reload_mid_check_interrupts_it_and_reruns_from_a_newer_snapshot(self, window):
        window._refresh_apply_dirty_after_reload()
        first = _FakeWorker.instances[0]
        window._refresh_apply_dirty_after_reload()

        assert first.interrupted
        assert len(_FakeWorker.instances) == 1  # one thread at a time
        assert window.snapshots_taken == 1

        first.finish(True)  # the superseded check reports back
        assert window.dirty_calls == []  # its verdict is stale
        assert len(_FakeWorker.instances) == 2
        assert window.snapshots_taken == 2  # the rerun snapshots newer state
        second = _FakeWorker.instances[1]
        assert second.started
        assert second.token == window._applied_check_token

        second.finish(True)
        assert window.dirty_calls == [False]

    def test_several_reloads_mid_check_collapse_into_one_rerun(self, window):
        for _ in range(4):
            window._refresh_apply_dirty_after_reload()
        _FakeWorker.instances[0].finish(False)
        assert len(_FakeWorker.instances) == 2

    def test_a_snapshot_that_cannot_be_taken_falls_back_to_red(self, window):
        window.fail_snapshot = True
        window._refresh_apply_dirty_after_reload()
        assert _FakeWorker.instances == []
        assert window.dirty_calls == [True]


class TestSettleOnClose:
    """closeEvent lets a running check finish: the thread must be gone before
    exit, and its verdict decides whether the unapplied-changes warning shows
    (a reload sets that flag provisionally, so closing right after a clean
    apply would otherwise warn about changes that don't exist)."""

    def test_nothing_running_is_a_no_op(self, window):
        window._settle_applied_state_check()
        assert window.dirty_calls == []

    def test_a_verdict_that_finishes_in_time_is_applied(self, window):
        window._refresh_apply_dirty_after_reload()
        worker = _FakeWorker.instances[0]
        worker.result = True
        window._settle_applied_state_check()
        assert worker.quit_called and worker.wait_called  # the threading model's cleanup
        assert window.dirty_calls == [False]
        assert window._session_has_unapplied_edit is False
        assert window._applied_state_worker is None
        worker.finished.emit(True)  # Qt still delivers the signal it had queued
        assert window.dirty_calls == [False]  # ...and it must not apply the verdict twice

    def test_a_queued_rerun_is_not_started_while_closing(self, window):
        window._refresh_apply_dirty_after_reload()
        window._refresh_apply_dirty_after_reload()  # rerun now pending
        window._settle_applied_state_check()
        assert len(_FakeWorker.instances) == 1
        assert window._applied_state_worker is None

    def test_a_late_signal_after_settling_cannot_start_another_run(self, window):
        """Qt can still deliver a result that was already queued when closing
        settled the check. It must not start a new thread mid-shutdown."""
        window._refresh_apply_dirty_after_reload()
        window._refresh_apply_dirty_after_reload()  # rerun now pending
        worker = _FakeWorker.instances[0]
        window._settle_applied_state_check()
        window._on_applied_state_ready(worker, True)  # the late delivery
        assert len(_FakeWorker.instances) == 1

    def test_a_stale_verdict_is_not_applied(self, window):
        window._refresh_apply_dirty_after_reload()
        _FakeWorker.instances[0].result = True
        window._invalidate_applied_check()
        window._settle_applied_state_check()
        assert window.dirty_calls == []

    def test_a_check_that_stops_after_being_interrupted_is_not_applied(self, window):
        window._refresh_apply_dirty_after_reload()
        worker = _FakeWorker.instances[0]
        worker.result = True
        answers = iter([False, True])  # misses the first deadline, finishes once interrupted
        worker.wait = lambda timeout=None: next(answers)
        window._settle_applied_state_check()
        assert worker.interrupted
        assert window.dirty_calls == []  # an interrupted verdict is unknown
        assert window._applied_state_worker is None

    def test_a_check_that_will_not_stop_keeps_its_reference(self, window):
        """Dropping the last Python reference to a running QThread destroys
        it mid-run, so keep it and let the process deal with the straggler."""
        window._refresh_apply_dirty_after_reload()
        worker = _FakeWorker.instances[0]
        worker.waits_to_finish = False
        window._settle_applied_state_check()
        assert worker.interrupted
        assert window._applied_state_worker is worker
        assert window.dirty_calls == []


class TestEntryPointsKeepTheCheckHonest:
    """The events that change the answer after a snapshot was taken must
    actually invalidate an in-flight check. The lifecycle tests above call
    _invalidate_applied_check directly; these prove the real entry points do."""

    def test_an_edit_marks_red_and_discards_an_in_flight_verdict(self, window):
        window._refresh_apply_dirty_after_reload()
        window._mark_apply_dirty()  # what any table edit does
        _FakeWorker.instances[0].finish(True)
        assert window.dirty_calls == [True]  # the edit's red, not the stale green
        assert window._session_has_unapplied_edit is True

    def test_a_successful_apply_discards_a_stale_red_verdict(self, window):
        """A check that started before the apply computes "not applied" from
        pre-apply state; letting that land would flip the fresh green back."""
        window._refresh_apply_dirty_after_reload()
        window._mark_applied()
        _FakeWorker.instances[0].finish(False)
        assert window.dirty_calls == [False]
        assert window._session_has_unapplied_edit is False

    def test_an_edit_before_the_first_load_finishes_is_not_a_session_edit(self, window):
        window._initial_load_done = False
        window._session_has_unapplied_edit = False
        window._mark_apply_dirty()
        assert window.dirty_calls == [True]
        assert window._session_has_unapplied_edit is False

    def test_a_game_file_change_marks_red_and_clears_the_close_reminder(self, window):
        """Clear Localization and Restore Backup change the game file, not what
        Apply would write. The button goes red and any verdict about the old
        file is dropped, and closing must not then offer (as its default
        button) to re-apply over a deliberate revert."""
        window._mark_game_file_changed()
        assert window.dirty_calls == [True]
        assert window._session_has_unapplied_edit is False

    def test_a_revert_during_a_check_does_not_strand_a_provisional_reminder(self, window):
        """A reload sets the reminder only until its check answers. A revert
        that lands mid-check drops that answer, so the reminder it left behind
        would never be cleared, and closing would offer Apply Now over the
        revert."""
        window._refresh_apply_dirty_after_reload()  # flag still provisionally True
        window._mark_game_file_changed()
        _FakeWorker.instances[0].finish(True)  # the dropped "already applied" answer
        assert window.dirty_calls == [True]  # red, not the stale green
        assert window._session_has_unapplied_edit is False


def _loading_self(clean_reload: bool):
    """A MagicMock standing in for MainWindow, so the real
    _on_loading_finished can run and its call order can be inspected."""
    me = MagicMock()
    me._loading_progress = None
    me._loader_worker = None
    me._snapshot_pending_user_edits.return_value = {}
    me._restore_pending_user_edits.return_value = 0
    me._check_enhancements_after_loading = False
    me._after_base_ini = None     # no run waits for these strings
    me._apply_question_open = False
    me._reload_follows_clean_apply = clean_reload
    return me


def _call_names(me):
    return [call[0] for call in me.mock_calls]


class TestReloadAfterACleanApply:
    """Simple mode applies and then reloads. The reload marks everything dirty
    and the background check then re-confirms it, which used to paint the
    button red for the seconds the check takes. The restore has to happen
    before control returns to the event loop, so it must sit right after the
    dirty-marking and before anything that can spin a nested loop."""

    def test_a_clean_reload_restores_green_straight_after_the_dirty_marking(self, monkeypatch):
        monkeypatch.setattr(main_window, "QTimer", MagicMock())
        me = _loading_self(clean_reload=True)
        MainWindow._on_loading_finished(me, [], {}, [])

        names = _call_names(me)
        assert names[names.index("_recompute_owned") + 1] == "_set_apply_btn_dirty"
        me._set_apply_btn_dirty.assert_called_once_with(False)
        assert me._reload_follows_clean_apply is False  # one-shot
        assert names.index("_set_apply_btn_dirty") < names.index("_refresh_apply_dirty_after_reload")

    def test_an_ordinary_reload_leaves_the_button_to_the_dirty_marking(self, monkeypatch):
        monkeypatch.setattr(main_window, "QTimer", MagicMock())
        me = _loading_self(clean_reload=False)
        MainWindow._on_loading_finished(me, [], {}, [])

        names = _call_names(me)
        assert "_set_apply_btn_dirty" not in names
        assert names.index("_recompute_owned") < names.index("_refresh_apply_dirty_after_reload")

    def test_every_reload_requests_a_check(self, monkeypatch):
        monkeypatch.setattr(main_window, "QTimer", MagicMock())
        for clean in (True, False):
            me = _loading_self(clean_reload=clean)
            MainWindow._on_loading_finished(me, [], {}, [])
            me._refresh_apply_dirty_after_reload.assert_called_once_with()


def _generation_self(simple: bool, apply_cleans: bool, starts_dirty: bool = True):
    me = MagicMock()
    me._enhancements_progress_dialog = None
    # A MagicMock attribute reads truthy, and the finished slot returns early
    # while the window is closing, which would make these pass vacuously.
    me._close_committed = False
    # No language switch is waiting on the run, as in a real Simple-mode or
    # Generate run (a MagicMock here would take the switch's reload instead).
    me._after_unfinished_generation = None
    me._simple_run_active = simple
    # Nor did the Enhancements tab's Generate start it, whose run can apply
    # too (test_enhancements_tab_bar.py).
    me._tab_run_active = False
    me._apply_dirty = starts_dirty
    me._reload_follows_clean_apply = False

    def fake_apply():
        if apply_cleans:
            me._apply_dirty = False
        return apply_cleans  # apply_to_game reports whether it really applied

    me.apply_to_game.side_effect = fake_apply
    return me


class TestSimpleFlowFlagsTheCleanReload:
    """Only the Simple-mode apply-then-reload sequence is known to be a
    refresh of just-applied state, so only it sets the one-shot flag."""

    def test_a_successful_simple_apply_flags_the_reload(self):
        me = _generation_self(simple=True, apply_cleans=True)
        MainWindow._on_enhancements_generation_finished(me, True, me._enhancements_worker)
        me.apply_to_game.assert_called_once_with()
        assert me._reload_follows_clean_apply is True

    def test_a_failed_or_cancelled_apply_does_not(self):
        me = _generation_self(simple=True, apply_cleans=False)
        MainWindow._on_enhancements_generation_finished(me, True, me._enhancements_worker)
        assert me._reload_follows_clean_apply is False

    def test_a_failed_apply_does_not_flag_even_when_the_button_was_already_green(self):
        """Simple mode keeps its button clickable on green (to re-apply after a
        game patch). A run that starts green and then fails to apply must not
        dress the reload up as a refresh of applied state."""
        me = _generation_self(simple=True, apply_cleans=False, starts_dirty=False)
        MainWindow._on_enhancements_generation_finished(me, True, me._enhancements_worker)
        assert me._reload_follows_clean_apply is False

    def test_a_failed_reload_clears_the_one_shot(self):
        me = MagicMock()
        me._reload_follows_clean_apply = True
        me._loader_worker = None
        with patch.object(main_window, "QMessageBox"):
            MainWindow._on_loading_error(me, "boom")
        assert me._reload_follows_clean_apply is False

    def test_a_manual_generate_does_not_apply_or_flag(self):
        me = _generation_self(simple=False, apply_cleans=True)
        MainWindow._on_enhancements_generation_finished(me, True, me._enhancements_worker)
        me.apply_to_game.assert_not_called()
        assert me._reload_follows_clean_apply is False

    def test_a_failed_generation_does_not_flag(self):
        me = _generation_self(simple=True, apply_cleans=True)
        MainWindow._on_enhancements_generation_finished(me, False, me._enhancements_worker)
        me.apply_to_game.assert_not_called()
        assert me._reload_follows_clean_apply is False


class TestCloseEventSettlesTheCheck:
    """The verdict of a still-running check decides whether the unapplied-
    changes warning is shown, so closing has to settle it first, not after."""

    @staticmethod
    def _closing_self(order, unapplied):
        me = MagicMock()
        me._session_has_unapplied_edit = unapplied
        me._suppress_user_ini_autosave = False
        me._loader_worker = None
        me._user_resized_columns = False
        me.entries = []
        me._settle_applied_state_check.side_effect = lambda: order.append("settle")
        return me

    def test_the_check_is_settled_before_the_warning_decision(self, monkeypatch):
        order = []
        box = MagicMock()
        monkeypatch.setattr(
            main_window, "QMessageBox",
            MagicMock(side_effect=lambda *a, **k: order.append("warn") or box),
        )
        for setter in ("set_window_state", "set_window_geometry", "set_string_column_widths"):
            monkeypatch.setattr(AppSettings, setter, staticmethod(lambda *a, **k: None))

        MainWindow.closeEvent(self._closing_self(order, unapplied=True), MagicMock())

        # The fake box's click matches neither Cancel nor Apply Now, so this is
        # the Exit path, which settles again after the prompt's event loop
        # (#416 review: a scan finishing there can start a check).
        assert order == ["settle", "warn", "settle"]

    def test_the_check_is_settled_even_when_there_is_nothing_to_warn_about(self, monkeypatch):
        order = []
        for setter in ("set_window_state", "set_window_geometry", "set_string_column_widths"):
            monkeypatch.setattr(AppSettings, setter, staticmethod(lambda *a, **k: None))

        MainWindow.closeEvent(self._closing_self(order, unapplied=False), MagicMock())

        assert order == ["settle"]

    def test_cancelling_the_close_re_checks_the_button(self, monkeypatch):
        """Settling may drop a verdict or a queued rerun so the window can close
        quickly. When the user cancels instead, the window stays, so the button
        gets a fresh check rather than keeping a provisional red."""
        order = []
        buttons = [MagicMock(name="apply"), MagicMock(name="exit"), MagicMock(name="cancel")]
        box = MagicMock()
        box.addButton.side_effect = list(buttons)
        box.clickedButton.return_value = buttons[2]
        monkeypatch.setattr(main_window, "QMessageBox", MagicMock(return_value=box))
        me = self._closing_self(order, unapplied=True)
        event = MagicMock()

        MainWindow.closeEvent(me, event)

        event.ignore.assert_called_once_with()
        me._refresh_apply_dirty_after_reload.assert_called_once_with()

    def test_exiting_without_applying_starts_no_check(self, monkeypatch):
        """The window is closing, and a check thread started now would have to
        be gone before the process exits."""
        buttons = [MagicMock(name="apply"), MagicMock(name="exit"), MagicMock(name="cancel")]
        box = MagicMock()
        box.addButton.side_effect = list(buttons)
        box.clickedButton.return_value = buttons[1]
        monkeypatch.setattr(main_window, "QMessageBox", MagicMock(return_value=box))
        for setter in ("set_window_state", "set_window_geometry", "set_string_column_widths"):
            monkeypatch.setattr(AppSettings, setter, staticmethod(lambda *a, **k: None))
        me = self._closing_self([], unapplied=True)
        event = MagicMock()

        MainWindow.closeEvent(me, event)

        event.accept.assert_called_once_with()
        me.apply_to_game.assert_not_called()
        me._refresh_apply_dirty_after_reload.assert_not_called()

    @pytest.mark.parametrize(
        "applied, touched_button, rechecks",
        [
            (True, True, False),    # a real apply set the button green itself
            (False, True, False),   # a failed write or validation marked it red itself
            (False, False, True),   # a declined prompt or failed save left it alone
        ],
    )
    def test_apply_now_re_checks_only_when_the_apply_left_the_button_alone(
        self, monkeypatch, applied, touched_button, rechecks
    ):
        """Apply Now keeps the window open too. An apply that stopped before
        it touched the button leaves it where settling left it, so it needs the
        same fresh check as Cancel. One that set the button itself (green on
        success, red on a failed write or validation) must keep that state,
        or a re-check could paint green over an apply the user just saw fail."""
        order = []
        buttons = [MagicMock(name="apply"), MagicMock(name="exit"), MagicMock(name="cancel")]
        box = MagicMock()
        box.addButton.side_effect = list(buttons)
        box.clickedButton.return_value = buttons[0]
        monkeypatch.setattr(main_window, "QMessageBox", MagicMock(return_value=box))
        me = self._closing_self(order, unapplied=True)
        me._applied_check_token = 0

        def fake_apply():
            if touched_button:  # every mark goes through _invalidate_applied_check
                me._applied_check_token += 1
            return applied

        me.apply_to_game.side_effect = fake_apply
        event = MagicMock()

        MainWindow.closeEvent(me, event)

        me.apply_to_game.assert_called_once_with()
        event.ignore.assert_called_once_with()
        assert me._refresh_apply_dirty_after_reload.called is rechecks


class _RecordingMessageBox:
    """Stands in for QMessageBox: records each dialog into a shared call list
    and answers No to any question."""

    calls: list = []

    class StandardButton:
        Yes = 1
        No = 2

    @classmethod
    def _record(cls, kind):
        cls.calls.append(f"dialog-{kind}")

    # Something to run while the success box is open, standing in for what its
    # event loop can deliver (a blueprint scan finishing, #416).
    during_information = None

    @classmethod
    def information(cls, *args, **kwargs):
        cls._record("information")
        if cls.during_information is not None:
            cls.during_information()

    @classmethod
    def warning(cls, *args, **kwargs):
        cls._record("warning")
        return cls.StandardButton.No

    @classmethod
    def critical(cls, *args, **kwargs):
        cls._record("critical")


class TestApplyToGameKeepsTheCheckHonest:
    """The real apply_to_game on a MagicMock self, with file I/O stubbed. A
    verdict computed from the file Apply is replacing must not land later (a
    dialog's event loop can deliver it), and a failed apply must not be left
    looking clean. apply_to_game also reports whether it really applied."""

    @pytest.fixture
    def env(self, tmp_path, monkeypatch):
        import src.merger.ini_merger as ini_merger
        import src.utils.user_cfg as user_cfg
        import src.utils.user_ini_manager as user_ini_manager

        calls: list = []
        _RecordingMessageBox.calls = calls
        _RecordingMessageBox.during_information = None
        base = tmp_path / "base.ini"
        base.write_text("a=stock a\n", encoding="utf-8")
        state = type("State", (), {"merge_raises": False, "sources": None})

        def fake_merge(base_file, merged, target):
            calls.append("write")
            if state.merge_raises:
                raise OSError(28, "No space left on device")

        monkeypatch.setattr(main_window, "QMessageBox", _RecordingMessageBox)
        monkeypatch.setattr(main_window, "load_sources_from_settings", lambda: state.sources or (
            {AppSettings.SOURCE_GLOBAL: {"a": "stock a"}}, [AppSettings.SOURCE_GLOBAL], {},
        ))
        monkeypatch.setattr(ini_merger, "merge_ini_files", fake_merge)
        monkeypatch.setattr(user_ini_manager, "save_user_ini", lambda entries, path: 0)
        monkeypatch.setattr(user_cfg, "ensure_user_cfg_language", lambda: None)
        for name, value in (
            ("get_game_install_path", lambda: str(tmp_path)),
            ("get_user_ini_path", lambda: tmp_path / "user.ini"),
            ("get_global_ini_path", lambda: tmp_path / "game" / "global.ini"),
            ("get_source_path", lambda name: str(base)),
            ("is_source_enabled", lambda name: True),
            ("get_language_languages_ini_path", lambda: None),
        ):
            monkeypatch.setattr(AppSettings, name, staticmethod(value))

        me = MagicMock()
        me.entries = [object()]
        me._build_apply_merged_dict.return_value = {"a": "mine"}
        me._validate_applied_file.return_value = ""
        me._invalidate_applied_check.side_effect = lambda: calls.append("invalidate")
        me._mark_apply_dirty.side_effect = lambda: calls.append("dirty")
        me._mark_applied.side_effect = lambda: calls.append("applied")
        return type("Env", (), {"me": me, "calls": calls, "state": state})

    def test_a_successful_apply_invalidates_before_writing_and_reports_true(self, env):
        assert MainWindow.apply_to_game(env.me) is True
        # Marked applied before the success box (#416 review), like Clear
        # Localization: the box's event loop can deliver a later change.
        assert env.calls == ["invalidate", "write", "applied", "dialog-information"]

    def test_a_change_made_while_the_success_box_is_open_keeps_apply_red(self, env):
        """#416 review: a blueprint scan that finishes while the success box is
        open adds blueprints and marks Apply red. Marking applied after the box
        painted that green over a change the written file does not have."""
        state = {"dirty": None}
        env.me._mark_applied.side_effect = lambda: (
            env.calls.append("applied"), state.update(dirty=False))
        env.me._mark_apply_dirty.side_effect = lambda: (
            env.calls.append("dirty"), state.update(dirty=True))
        _RecordingMessageBox.during_information = env.me._mark_apply_dirty

        assert MainWindow.apply_to_game(env.me) is True

        assert env.calls == ["invalidate", "write", "applied", "dialog-information", "dirty"]
        assert state["dirty"] is True

    def test_a_failed_write_is_marked_dirty_before_its_error_dialog(self, env):
        env.state.merge_raises = True
        assert MainWindow.apply_to_game(env.me) is False
        assert env.calls == ["invalidate", "write", "dirty", "dialog-critical"]

    def test_a_failed_validation_is_marked_dirty_before_its_error_dialog(self, env):
        env.me._validate_applied_file.return_value = "missing keys"
        assert MainWindow.apply_to_game(env.me) is False
        assert env.calls == ["invalidate", "write", "dirty", "dialog-critical"]

    def test_declining_missing_sources_writes_nothing_and_reports_false(self, env):
        env.state.sources = ({}, [AppSettings.SOURCE_GLOBAL], {})
        assert MainWindow.apply_to_game(env.me) is False
        assert env.calls == ["dialog-warning"]

    def test_no_loaded_entries_writes_nothing_and_reports_false(self, env):
        env.me.entries = []
        assert MainWindow.apply_to_game(env.me) is False
        assert env.calls == ["dialog-warning"]

    def test_no_game_path_writes_nothing_and_reports_false(self, env, monkeypatch):
        monkeypatch.setattr(AppSettings, "get_game_install_path", staticmethod(lambda: ""))
        assert MainWindow.apply_to_game(env.me) is False
        assert env.calls == ["dialog-warning"]

    def test_a_failed_user_ini_save_writes_nothing_and_reports_false(self, env, monkeypatch):
        """user.ini is saved first, so a failure there leaves the game file
        alone and nothing was applied."""
        import src.utils.user_ini_manager as user_ini_manager

        def refuse(entries, path):
            raise PermissionError(13, "Access is denied")

        monkeypatch.setattr(user_ini_manager, "save_user_ini", refuse)
        assert MainWindow.apply_to_game(env.me) is False
        assert env.calls == ["dialog-critical"]


class TestOtherEntryPointsMarkTheButton:
    @pytest.fixture
    def clear_env(self, tmp_path, monkeypatch):
        game_ini = tmp_path / "global.ini"
        game_ini.write_text("a=x\n", encoding="utf-8")
        box = MagicMock()
        box.StandardButton.Yes = "yes"
        box.question.return_value = "yes"
        monkeypatch.setattr(main_window, "QMessageBox", box)
        monkeypatch.setattr(AppSettings, "get_game_install_path", staticmethod(lambda: str(tmp_path)))
        monkeypatch.setattr(AppSettings, "get_global_ini_path", staticmethod(lambda: game_ini))
        me = MagicMock()
        return type("Env", (), {"me": me, "box": box, "game_ini": game_ini})

    def test_clear_localization_marks_the_game_file_changed(self, clear_env):
        """Red, but through the marker that is not an unapplied edit: a
        deliberate revert must not make closing offer to re-apply over it."""
        MainWindow.clear_localization(clear_env.me)

        assert not clear_env.game_ini.exists()
        clear_env.me._mark_game_file_changed.assert_called_once_with()
        clear_env.me._mark_apply_dirty.assert_not_called()

    def test_clear_localization_marks_only_after_the_file_is_gone(self, clear_env):
        """The mark clears the close reminder, which is right for a revert that
        happened and wrong for one that did not."""
        seen = []
        clear_env.me._mark_game_file_changed.side_effect = lambda: seen.append(
            clear_env.game_ini.exists()
        )
        MainWindow.clear_localization(clear_env.me)
        assert seen == [False]

    def test_clear_localization_marks_before_its_success_dialog(self, clear_env):
        """The dialog runs its own event loop, which can deliver a verdict about
        the file that was just deleted. The mark drops that verdict, so it has
        to come first."""
        order = []
        clear_env.me._mark_game_file_changed.side_effect = lambda: order.append("mark")
        clear_env.box.information.side_effect = lambda *a, **k: order.append("dialog")

        MainWindow.clear_localization(clear_env.me)

        assert order == ["mark", "dialog"]

    def test_a_clear_that_fails_to_delete_marks_nothing(self, clear_env, monkeypatch):
        """Controlled Folder Access or a read-only global.ini: the game file is
        unchanged, so a pending edit keeps its close reminder."""
        def denied(self, missing_ok=False):
            raise PermissionError(13, "Access is denied")

        monkeypatch.setattr(Path, "unlink", denied)
        MainWindow.clear_localization(clear_env.me)

        clear_env.me._mark_game_file_changed.assert_not_called()
        clear_env.box.critical.assert_called_once()

    def test_a_file_already_gone_counts_as_cleared(self, clear_env):
        """The file can be deleted outside the app while the confirmation is
        open. It is as cleared as one we delete, so the button is marked and
        the user is not told the clear failed."""
        clear_env.box.question.side_effect = lambda *a, **k: (
            clear_env.game_ini.unlink() or "yes"
        )
        MainWindow.clear_localization(clear_env.me)

        clear_env.me._mark_game_file_changed.assert_called_once_with()
        clear_env.box.critical.assert_not_called()

    @pytest.fixture
    def restore_env(self, tmp_path, monkeypatch):
        backup = tmp_path / "global.ini.bak_1"
        backup.write_text("a=old\n", encoding="utf-8")
        target = tmp_path / "global.ini"
        calls: list = []
        dialog = MagicMock()
        dialog.getOpenFileName.return_value = (str(backup), "")
        box = MagicMock()
        box.critical.side_effect = lambda *a, **k: calls.append("dialog-critical")
        monkeypatch.setattr(main_window, "QFileDialog", dialog)
        monkeypatch.setattr(main_window, "QMessageBox", box)
        monkeypatch.setattr(AppSettings, "get_game_install_path", staticmethod(lambda: str(tmp_path)))
        monkeypatch.setattr(AppSettings, "get_backups_dir", staticmethod(lambda: tmp_path))
        monkeypatch.setattr(AppSettings, "get_global_ini_path", staticmethod(lambda: target))
        me = MagicMock()
        me._session_has_unapplied_edit = False
        me._mark_game_file_changed.side_effect = lambda: calls.append(
            "marked-with-target-present" if target.exists() else "marked"
        )
        me._refresh_apply_dirty_after_reload.side_effect = lambda: calls.append("recheck")

        def reload():
            # What the real reload does to the flag: _recompute_owned calls
            # _mark_apply_dirty, which counts as an edit after the first load.
            calls.append("reload")
            me._session_has_unapplied_edit = True

        me.perform_merge_and_reload.side_effect = reload
        return type("Env", (), {"me": me, "calls": calls, "target": target})

    def test_restore_backup_marks_after_copying_and_before_reloading(self, restore_env):
        MainWindow.restore_backup(restore_env.me)

        assert restore_env.target.read_text(encoding="utf-8") == "a=old\n"
        assert restore_env.calls == ["marked-with-target-present", "reload"]
        restore_env.me._mark_apply_dirty.assert_not_called()

    @pytest.mark.parametrize("had_flag", [False, True])
    def test_a_restore_clears_the_close_reminder_its_reload_set(self, restore_env, had_flag):
        """The reload would count as an unapplied edit, and closing would then
        offer Apply Now (the default button) over the backup the user just
        chose. Like _mark_game_file_changed, the restore leaves it cleared."""
        restore_env.me._session_has_unapplied_edit = had_flag
        MainWindow.restore_backup(restore_env.me)
        assert restore_env.me._session_has_unapplied_edit is False

    def test_a_failed_restore_keeps_the_reminder_and_rechecks_before_its_error_dialog(
        self, restore_env, monkeypatch
    ):
        """A failed restore is no revert, so a pending edit keeps its close
        reminder. The copy may still have changed the file part-way, and the
        error dialog's event loop could deliver a verdict about the old one,
        so a fresh check (which drops that verdict) runs before the dialog."""
        import shutil

        def failing_copy(src, dst):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(shutil, "copy2", failing_copy)
        restore_env.me._session_has_unapplied_edit = True
        MainWindow.restore_backup(restore_env.me)

        assert restore_env.calls == ["recheck", "dialog-critical"]
        assert restore_env.me._session_has_unapplied_edit is True
        restore_env.me.perform_merge_and_reload.assert_not_called()

    def test_a_synchronous_reload_requests_a_check_after_the_dirty_marking(self, monkeypatch):
        """Channel switch, Config save, restore and the rest reload through
        perform_merge_and_reload, not the async loader; they need the same
        authoritative check, after _recompute_owned marks everything red."""
        monkeypatch.setattr(main_window, "load_sources_from_settings", lambda unread=None: (
            {AppSettings.SOURCE_GLOBAL: {}}, [AppSettings.SOURCE_GLOBAL], {},
        ))
        monkeypatch.setattr(main_window, "load_source_files", lambda *a, **k: [])
        me = MagicMock()
        me._snapshot_pending_user_edits.return_value = {}
        me._restore_pending_user_edits.return_value = 0

        MainWindow.perform_merge_and_reload(me)

        names = _call_names(me)
        me._refresh_apply_dirty_after_reload.assert_called_once_with()
        assert names.index("_recompute_owned") < names.index("_refresh_apply_dirty_after_reload")
