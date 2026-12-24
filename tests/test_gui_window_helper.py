"""Finding a main window that a test built and never retired (``tests/gui_window.py``)."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from tests import gui_window

pytestmark = pytest.mark.unit


def test_a_window_counts_until_it_is_retired(qapp, monkeypatch):
    """``main_windows_retired`` in tests/conftest.py goes by it as each module ends."""
    hidden = []
    window = SimpleNamespace(_error_dialog_handler=logging.NullHandler(),
                             hide=lambda: hidden.append("hidden"))
    monkeypatch.setattr(gui_window, "_LIVE_WINDOWS", [window])
    assert gui_window.not_retired() == []
    logging.getLogger().addHandler(window._error_dialog_handler)  # as it is built
    assert gui_window.not_retired() == [window]
    gui_window.retire_main_window(window)
    assert gui_window.not_retired() == [] and hidden == ["hidden"]
