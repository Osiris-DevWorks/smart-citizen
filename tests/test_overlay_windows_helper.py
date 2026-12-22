"""Clearing away the overlay windows a test left behind (``tests/overlay_windows.py``)."""

from __future__ import annotations

import time

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QWidget

from src.gui import sco_overlay as so
from src.gui.sco_overlay import BlueprintDrawer, ScoOverlay
from tests.event_loop import pump_until
from tests.overlay_windows import delete_overlay_windows, overlay_windows

pytestmark = pytest.mark.unit


@pytest.fixture
def overlay(qapp, tmp_profile, monkeypatch):
    """An overlay nothing here ever stops, which asks Windows nothing."""
    monkeypatch.setattr(so, "game_in_front", lambda: False)
    monkeypatch.setattr(so, "running_game_screen", lambda: None)
    made = ScoOverlay()
    made.set_options({})
    yield made
    for timer in made.findChildren(QTimer):
        timer.stop()


def test_it_finds_the_overlays_windows_and_no_other(qapp, tmp_profile):
    before = {id(window) for window in overlay_windows()}
    drawer, other = BlueprintDrawer(), QWidget()
    popup = QWidget(drawer)
    assert [window for window in overlay_windows() if id(window) not in before] == [drawer]
    delete_overlay_windows([drawer])
    assert sip.isdeleted(drawer) and sip.isdeleted(popup) and not sip.isdeleted(other)
    other.deleteLater()


@pytest.mark.parametrize("begin", ["start", "show_sample"])
def test_an_overlay_left_running_is_stopped_before_its_windows_go(overlay, begin, slot_errors):
    """Its timers called the deleted drawer, in the next test."""
    getattr(overlay, begin)()
    timers = overlay.findChildren(QTimer)
    assert any(timer.isActive() for timer in timers)
    delete_overlay_windows([overlay.drawer, overlay.label])
    assert sip.isdeleted(overlay.drawer) and sip.isdeleted(overlay.label)
    assert not overlay.is_running() and not overlay.showing_sample()
    assert not any(timer.isActive() for timer in timers)
    until = time.monotonic() + 0.3                      # as long as the shortest ticks a few times
    pump_until(lambda: time.monotonic() > until)
    assert slot_errors == []


def test_two_overlays_are_told_apart(overlay):
    """Only the one whose windows go is stopped."""
    overlay.start()
    other = ScoOverlay()
    delete_overlay_windows([other.drawer, other.label])
    assert overlay.is_running() and not sip.isdeleted(overlay.drawer)
    overlay.stop()
