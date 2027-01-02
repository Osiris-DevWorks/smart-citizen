"""Run the Qt event loop until something holds, or until a page has come to
rest (a helper module, not a test file, like gui_window.py).

A worker on a real thread reaches a slot on the GUI thread through a queued
connection, which only the event loop delivers, so a test that waits for such
a slot runs the loop meanwhile. test_applied_state_worker.py,
test_extraction_stop.py, test_live_blueprint_log_worker.py and
test_pending_cache_cleanup.py each had a copy of this loop (#522 review:
the third copy is the signal to extract).
Import it as ``from tests.event_loop import pump_until``. It runs the session
``qapp``'s loop (tests/conftest.py), so a test that pumps requests ``qapp``.
``pump_until_still`` is for a test that measures a page.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QCoreApplication


def pump_until(predicate, seconds: float = 10.0) -> bool:
    """Run the event loop until *predicate()* holds, for up to *seconds*.

    Returns whether it held. The loop runs once more at the deadline before
    the last ask: one slow event can take all of the time, with the one
    waited for already queued behind it. A caller asserts on the result, or
    ignores it to let queued slots run."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def pump_until_still(read, rounds: int = 10, seconds: float = 10.0) -> bool:
    """Run the event loop until *read()* gives the same *rounds* times in a
    row, for up to *seconds*. Returns whether it did.

    Qt lays a page out a pass at a time, and sizes a drop-down again 20 ms
    after its choices change, so after a fixed wait a busy runner can still be
    half way. Each round sleeps 10 ms and then runs the loop. Rounds count,
    not the time gone by: a runner that stops for a moment is not a page at
    rest."""
    deadline = time.monotonic() + seconds
    last, same = read(), 0
    while same < rounds and time.monotonic() < deadline:
        time.sleep(0.01)
        QCoreApplication.processEvents()
        now = read()
        same = same + 1 if now == last else 0
        last = now
    return same >= rounds
