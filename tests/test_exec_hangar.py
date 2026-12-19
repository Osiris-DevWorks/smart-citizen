"""The SCO Info tab's Executive Hangar timer (``src/utils/exec_hangar.py``),
Qt-free.

Xyxyll's ``app.js`` is faked with the lines the real script held on
2026-12-09 (v2.2.34), so nothing goes over the network.
"""

from __future__ import annotations

import json

import pytest

from src.utils import exec_hangar
from src.utils.exec_hangar import (
    APP_JS_URL,
    BUILTIN,
    LIGHT_EMPTY,
    LIGHT_GREEN,
    LIGHT_RED,
    MAX_AGE_S,
    HangarTiming,
    countdown_text,
    hangar_state,
    load_timing,
    parse_app_js,
    read_cache,
)

APP_JS = """
// Executive Hangar Timer v2.2.34
const DESIGN_ONLINE_MIN = 65;
const DESIGN_OFFLINE_MIN = 120;
const CYCLE_DRIFT_MS = 262;
const DESIGN_CYCLE_MS = (DESIGN_ONLINE_MIN + DESIGN_OFFLINE_MIN) * 60 * 1000;
const CYCLE_DURATION = DESIGN_CYCLE_MS + CYCLE_DRIFT_MS;
const INITIAL_OPEN_TIME = new Date('2026-11-12T15:01:40.977-04:00');
"""

NOW = 1_800_000_000.0
F = BUILTIN.first_open


# -- the cycle ----------------------------------------------------------------


def test_the_builtin_values_are_xyxylls():
    assert BUILTIN.built_in
    assert BUILTIN.cycle_s == pytest.approx(11_100.262)
    assert BUILTIN.open_s == pytest.approx(3_900.092)  # round(cycle * 65 / 185)
    assert BUILTIN.open_s + BUILTIN.close_s == pytest.approx(BUILTIN.cycle_s)


def test_just_opened_shows_five_green_and_counts_to_closing():
    state = hangar_state(BUILTIN, F + 1)
    assert state.is_open
    assert state.lights == (LIGHT_GREEN,) * 5
    assert state.next_change == pytest.approx(F + BUILTIN.open_s)
    assert state.closes_at == state.next_change
    assert state.opens_at == pytest.approx(F + BUILTIN.cycle_s)


@pytest.mark.parametrize(
    "share, green",
    [
        (11.9 / 65, 5),
        (12.1 / 65, 4),
        (24.1 / 65, 3),
        (36.1 / 65, 2),
        (48.1 / 65, 1),
        (60.1 / 65, 0),
    ],
)
def test_open_lights_go_out_one_each_twelve_minutes(share, green):
    state = hangar_state(BUILTIN, F + BUILTIN.open_s * share)
    assert state.is_open
    assert state.lights == (LIGHT_GREEN,) * green + (LIGHT_EMPTY,) * (5 - green)


@pytest.mark.parametrize(
    "share, green", [(0.01, 0), (0.21, 1), (0.5, 2), (0.61, 3), (0.99, 4)]
)
def test_closed_lights_turn_green_one_each_fifth(share, green):
    state = hangar_state(BUILTIN, F + BUILTIN.open_s + BUILTIN.close_s * share)
    assert not state.is_open
    assert state.lights == (LIGHT_GREEN,) * green + (LIGHT_RED,) * (5 - green)
    assert state.next_change == pytest.approx(F + BUILTIN.cycle_s)
    assert state.closes_at == pytest.approx(F + BUILTIN.cycle_s + BUILTIN.open_s)


def test_the_cycle_repeats_before_and_after_the_known_opening():
    for cycles in (-3, 1, 40):
        start = F + cycles * BUILTIN.cycle_s
        assert hangar_state(BUILTIN, start + 10).is_open
        assert not hangar_state(BUILTIN, start + BUILTIN.open_s + 10).is_open


@pytest.mark.parametrize(
    "seconds, text",
    [
        (0, "0:00"),
        (-5, "0:00"),
        (59.9, "0:59"),
        (61, "1:01"),
        (3599, "59:59"),
        (3600, "1:00:00"),
        (4185, "1:09:45"),
    ],
)
def test_countdown_text(seconds, text):
    assert countdown_text(seconds) == text


# -- reading xyxyll's script -----------------------------------------------------


def test_the_script_gives_the_timing():
    timing = parse_app_js(APP_JS, NOW)
    assert timing == HangarTiming(
        first_open=F, online_min=65, offline_min=120, drift_ms=262, fetched_at=NOW
    )
    assert not timing.built_in


def test_a_new_drift_and_opening_are_read():
    script = APP_JS.replace("262", "300").replace(
        "2026-11-12T15:01:40.977-04:00", "2026-12-24T09:00:00.000Z"
    )
    timing = parse_app_js(script, NOW)
    assert timing.drift_ms == 300
    assert timing.first_open == pytest.approx(1_798_102_800.0)


@pytest.mark.parametrize(
    "script",
    [
        "",
        APP_JS.replace("INITIAL_OPEN_TIME", "OPENED_AT"),
        APP_JS.replace("CYCLE_DRIFT_MS = 262", "CYCLE_DRIFT_MS = getDrift()"),
        APP_JS.replace("-04:00", ""),  # no time zone
        APP_JS.replace("DESIGN_ONLINE_MIN = 65", "DESIGN_ONLINE_MIN = 5"),
        APP_JS.replace("CYCLE_DRIFT_MS = 262", "CYCLE_DRIFT_MS = 600000"),
    ],
)
def test_a_changed_or_implausible_script_is_refused(script):
    with pytest.raises(ValueError):
        parse_app_js(script, NOW)


# -- the cache and the fallbacks ---------------------------------------------------


class FakeSite:
    def __init__(self, body=APP_JS.encode(), error=None):
        self.body, self.error, self.urls = body, error, []

    def __call__(self, url):
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.body


def test_a_read_is_saved_and_a_fresh_cache_is_used_without_asking(tmp_path):
    cache = tmp_path / exec_hangar.HANGAR_CACHE_FILE
    site = FakeSite()
    timing, error = load_timing(cache, site, now=NOW)
    assert error == "" and site.urls == [APP_JS_URL] and timing.fetched_at == NOW
    assert read_cache(cache) == timing
    again, error = load_timing(
        cache, FakeSite(error=OSError("no")), now=NOW + MAX_AGE_S - 1
    )
    assert again == timing and error == ""


def test_an_old_cache_is_read_again(tmp_path):
    cache = tmp_path / exec_hangar.HANGAR_CACHE_FILE
    load_timing(cache, FakeSite(), now=NOW)
    site = FakeSite()
    timing, _ = load_timing(cache, site, now=NOW + MAX_AGE_S + 1)
    assert site.urls == [APP_JS_URL] and timing.fetched_at == NOW + MAX_AGE_S + 1


def test_offline_falls_back_to_the_old_cache(tmp_path):
    cache = tmp_path / exec_hangar.HANGAR_CACHE_FILE
    first, _ = load_timing(cache, FakeSite(), now=NOW)
    timing, error = load_timing(
        cache, FakeSite(error=OSError("offline")), now=NOW + 10 * MAX_AGE_S
    )
    assert timing == first and "offline" in error


@pytest.mark.parametrize(
    "site",
    [
        FakeSite(error=OSError("offline")),
        FakeSite(body=b"<html>moved</html>"),
        FakeSite(body=b"x" * (exec_hangar.MAX_SCRIPT_BYTES + 1)),
    ],
)
def test_with_no_cache_a_failure_counts_from_the_builtin_values(tmp_path, site):
    cache = tmp_path / exec_hangar.HANGAR_CACHE_FILE
    timing, error = load_timing(cache, site, now=NOW)
    assert timing is BUILTIN and error
    assert not cache.exists()


def test_no_cache_folder_still_reads_the_site():
    timing, error = load_timing(None, FakeSite(), now=NOW)
    assert error == "" and timing.fetched_at == NOW


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        json.dumps({"version": 99}),
        json.dumps({"version": exec_hangar.CACHE_VERSION}),
    ],
)
def test_a_broken_or_old_format_cache_reads_as_none(tmp_path, text):
    cache = tmp_path / exec_hangar.HANGAR_CACHE_FILE
    cache.write_text(text, encoding="utf-8")
    assert read_cache(cache) is None
    assert read_cache(tmp_path / "missing.json") is None
