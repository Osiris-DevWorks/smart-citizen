"""tests/event_loop.py's ``pump_until``, the one loop the tests run the Qt
event loop with while they wait for a queued slot (#522 review: it
replaced a copy each in test_applied_state_worker.py, test_extraction_stop.py,
test_live_blueprint_log_worker.py and test_pending_cache_cleanup.py).

A signal from a real thread reaches a slot on the GUI thread only while the
loop runs, and the helper returns as soon as the condition holds, asks once
more at the deadline and otherwise gives up there. ``pump_until_still``, for
tests that measure a page, sees out late changes and pauses. Offscreen Qt via
the session ``qapp`` fixture, no pytest-qt.
"""
from __future__ import annotations

import threading
import time

import pytest

from PyQt6.QtCore import QThread, QTimer, pyqtSignal

import tests.event_loop as event_loop
from tests.event_loop import pump_until, pump_until_still

pytestmark = pytest.mark.unit


class _Emitter(QThread):
    said = pyqtSignal(int)

    def run(self):
        self.said.emit(7)


def test_a_signal_from_a_real_thread_reaches_the_gui_thread(qapp):
    """Queued: nothing arrives until the loop runs, and then on the GUI
    thread."""
    got = []
    thread = _Emitter()
    thread.said.connect(lambda value: got.append((value, threading.get_ident())))
    thread.start()
    assert thread.wait(5000)
    assert got == []
    assert pump_until(lambda: got != [], seconds=5)
    assert got == [(7, threading.get_ident())]


def test_it_returns_as_soon_as_the_condition_holds(qapp):
    asked = []

    def third_time():
        asked.append(1)
        return len(asked) == 3

    started = time.monotonic()
    assert pump_until(third_time, seconds=5) is True
    assert len(asked) == 3
    assert time.monotonic() - started < 1


def test_it_gives_up_at_the_deadline(qapp):
    started = time.monotonic()
    assert pump_until(lambda: False, seconds=0.2) is False
    assert 0.2 <= time.monotonic() - started < 2


class _Clock:
    """Stands in for the helper's ``time``: each sleep moves it on."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_it_asks_once_more_at_the_deadline(qapp, monkeypatch):
    """A condition that turns true just as the time runs out still counts.
    Inside the loop the clock is always short of the deadline, so only the
    last ask can see it true."""
    clock = _Clock()
    monkeypatch.setattr(event_loop, "time", clock)
    asked_at = []

    def from_the_deadline_on():
        asked_at.append(clock.now)
        return clock.now >= 0.2

    assert pump_until(from_the_deadline_on, seconds=0.2) is True
    assert all(now < 0.2 for now in asked_at[:-1]) and asked_at[-1] >= 0.2


def test_a_round_that_takes_all_the_time_is_not_the_last(monkeypatch):
    """One slow event can use up the whole wait, with the one waited for
    queued behind it."""
    clock, rounds = _Clock(), []

    class _SlowLoop:
        @staticmethod
        def processEvents():  # noqa: N802 (Qt's name)
            rounds.append(1)
            clock.now += 5

    monkeypatch.setattr(event_loop, "time", clock)
    monkeypatch.setattr(event_loop, "QCoreApplication", _SlowLoop)
    assert pump_until(lambda: len(rounds) == 2, seconds=1) is True


def test_a_page_is_still_only_after_its_late_changes(qapp):
    """Two changes on 20 ms timers, as Qt sizes a drop-down again. The first
    starts the second's timer."""
    seen = []

    def second():
        seen.append("second")

    def first():
        seen.append("first")
        QTimer.singleShot(20, second)

    QTimer.singleShot(20, first)
    assert pump_until_still(lambda: len(seen)) is True
    assert seen == ["first", "second"]


def test_what_never_stops_is_never_still(qapp):
    asked = []

    def one_more():
        asked.append(1)
        return len(asked)

    started = time.monotonic()
    assert pump_until_still(one_more, seconds=0.2) is False
    assert 0.2 <= time.monotonic() - started < 2


def test_a_pause_is_not_taken_for_a_page_at_rest(qapp, monkeypatch):
    """A busy runner can stop for longer than the whole wait between two
    rounds. The change that comes in the round after is still seen, and ten
    more rounds follow it."""
    clock = _Clock()
    monkeypatch.setattr(event_loop, "time", clock)
    monkeypatch.setattr(clock, "sleep", lambda _seconds: setattr(clock, "now", clock.now + 1))
    asked = []

    def changes_in_the_third_round():
        asked.append(1)
        return len(asked) > 3

    assert pump_until_still(changes_in_the_third_round, seconds=60) is True
    assert len(asked) == 1 + 3 + 10
