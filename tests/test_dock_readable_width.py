"""#349: the Help / Test Plan docks must open wide enough to read.

Two halves to the bug. The hard cap came from the strings tab's preview
pane demanding a 420px minimum: a minimum on any central-widget child is a
floor on the whole central widget, and QMainWindow will not grow a dock past
the point where the central widget would breach it, so the docks could never
get wider than `window - central_minimum`. The soft half is that a dock Qt
has never sized opens at a sliver.

`_widen_dock_for_reading` is driven on a real QMainWindow (offscreen) rather
than a stub, because the behaviour under test IS Qt's dock layout arithmetic.
The String Editor's own minimum is checked on the app's real window, with its
settings in a temporary folder (tests/gui_window.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QDockWidget,
    QMainWindow,
    QTextBrowser,
    QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.gui.main_window import MainWindow  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.gui_window import build_main_window, retire_main_window  # noqa: E402

pytestmark = [pytest.mark.unit, pytest.mark.regression]


class _DockWindow(QMainWindow):
    """A real main window with a right-hand text dock, no app dependencies."""

    _READABLE_DOCK_WIDTH = MainWindow._READABLE_DOCK_WIDTH
    _widen_dock_for_reading = MainWindow._widen_dock_for_reading

    def __init__(self, central_min_width: int):
        super().__init__()
        central = QWidget()
        central.setMinimumWidth(central_min_width)
        self.setCentralWidget(central)
        self.dock = QDockWidget("Help", self)
        self.dock.setObjectName("helpDock")
        self.dock.setWidget(QTextBrowser(self.dock))
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.resize(1280, 800)


def test_widens_a_sliver_dock(qapp):
    win = _DockWindow(central_min_width=400)
    win.show()
    win.resizeDocks([win.dock], [80], Qt.Orientation.Horizontal)
    qapp.processEvents()

    win._widen_dock_for_reading(win.dock)
    qapp.processEvents()
    assert win.dock.width() >= win._READABLE_DOCK_WIDTH
    win.close()


def test_leaves_an_already_wide_dock_alone(qapp):
    """A width the user dragged (or restoreState brought back) must survive;
    the helper only ever rescues a dock from below the readable floor."""
    win = _DockWindow(central_min_width=400)
    win.show()
    wide = win._READABLE_DOCK_WIDTH + 260
    win.resizeDocks([win.dock], [wide], Qt.Orientation.Horizontal)
    qapp.processEvents()
    before = win.dock.width()

    win._widen_dock_for_reading(win.dock)
    qapp.processEvents()
    assert win.dock.width() == before
    win.close()


def test_never_forces_the_window_wider(qapp):
    """Qt clamps the request against the central widget's minimum. Even with
    a greedy central minimum the helper must not grow the window itself."""
    win = _DockWindow(central_min_width=1100)
    win.show()
    qapp.processEvents()
    width_before = win.width()

    win._widen_dock_for_reading(win.dock)
    qapp.processEvents()
    assert win.width() == width_before
    win.close()


def test_the_string_editor_leaves_room_for_a_readable_dock(qapp, tmp_path, monkeypatch):
    """The regression that caused #349. A tab's minimum width is a floor on the
    central widget, so it directly bounds every side dock. The String Editor's
    preview pane and filter row once left a 1280-wide window ~254px of dock.
    """
    window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        window.tabs.setCurrentIndex(window._strings_tab_index)
        window.show()
        window.showNormal()     # Advanced opens maximized
        window.resize(1280, 800)
        for view in AppSettings.STRING_VIEWS:
            window._on_string_view_picked(view)
            window.show_help()
            qapp.processEvents()
            assert window.width() == 1280
            assert window.help_dock.width() >= MainWindow._READABLE_DOCK_WIDTH
            window.help_dock.hide()
    finally:
        retire_main_window(window)
