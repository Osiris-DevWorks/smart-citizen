"""The Overlay tab's Panel opacity (#634): the setting, the slider, and the
fill it gives the drawer, its detached tabs and the docked telemetry panel,
while text, outlines and the scan label keep their own look."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QRect

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui import sco_detach as sd  # noqa: E402
from src.gui.overlay_tab import OpacitySlider, OverlayTab  # noqa: E402
from src.gui.sco_overlay import (  # noqa: E402
    DRAWER_ALPHA, DRAWER_HANDLE_SELECTED_ALPHA, ODW_OVERLAY_COLORS, BlueprintDrawer,
    _rgba, panel_alpha,
)
from src.utils.json_settings import JsonSettings  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def json_backend(tmp_path, monkeypatch):
    monkeypatch.setattr(AppSettings, "_backend", JsonSettings(tmp_path / "config.json"))
    yield AppSettings._backend


@pytest.fixture
def drawer(qapp, json_backend):
    widget = BlueprintDrawer()
    widget.show_docked()
    yield widget
    for window in list(widget._detached.values()):
        window.hide()
        window.deleteLater()
    widget.hide()
    widget.deleteLater()


# -- the setting --------------------------------------------------------------

def test_the_default_is_70_percent(json_backend):
    assert AppSettings.get_sco_panel_opacity() == 70
    assert AppSettings.profile_default_values()[AppSettings.SCO_PANEL_OPACITY] == 70


@pytest.mark.parametrize("given, kept", [
    (55, 55), (57, 55), (58, 60), (5, 20), (0, 20), (150, 100), ("85", 85),
    ("junk", 70), (None, 70), (float("nan"), 70),
])
def test_a_value_is_kept_on_a_step_in_range(json_backend, given, kept):
    AppSettings.set_sco_panel_opacity(given)
    assert AppSettings.get_sco_panel_opacity() == kept


def test_a_bad_stored_value_reads_as_the_default(json_backend):
    json_backend.setValue(AppSettings.SCO_PANEL_OPACITY, "nonsense")
    assert AppSettings.get_sco_panel_opacity() == 70


def test_percent_to_alpha():
    assert panel_alpha(100) == 255
    assert panel_alpha(20) == 51
    assert panel_alpha(70) == 178            # near the old fixed DRAWER_ALPHA (184)


# -- the slider -----------------------------------------------------------------

def test_the_slider_reads_the_saved_value_and_its_range(qapp, json_backend):
    AppSettings.set_sco_panel_opacity(40)
    tab = OverlayTab()
    slider = tab._opacity_slider
    assert isinstance(slider, OpacitySlider)
    assert (slider.minimum(), slider.maximum(), slider.value()) == (20, 100, 40)
    assert tab._opacity_value.text() == "40%"


def test_moving_it_applies_at_once_and_saves(qapp, json_backend):
    tab = OverlayTab()
    seen = []
    options = []
    tab.panel_opacity_changed.connect(seen.append)
    tab.options_changed.connect(lambda: options.append(True))
    tab._opacity_slider.setValue(35)
    assert seen == [35]
    assert AppSettings.get_sco_panel_opacity() == 35
    assert tab._opacity_value.text() == "35%"
    assert options == []                  # never the heavier options handler


def test_a_value_between_steps_snaps(qapp, json_backend):
    tab = OverlayTab()
    seen = []
    tab.panel_opacity_changed.connect(seen.append)
    tab._opacity_slider.setValue(43)
    assert tab._opacity_slider.value() == 45
    assert seen == [45]
    assert AppSettings.get_sco_panel_opacity() == 45


def test_a_drag_saves_only_when_let_go(qapp, json_backend):
    tab = OverlayTab()
    slider = tab._opacity_slider
    seen = []
    tab.panel_opacity_changed.connect(seen.append)
    slider.setSliderDown(True)
    slider.setValue(30)
    slider.setValue(25)
    assert seen == [30, 25]                 # live while dragged
    assert AppSettings.get_sco_panel_opacity() == 70
    slider.setSliderDown(False)             # emits sliderReleased
    assert AppSettings.get_sco_panel_opacity() == 25


def test_it_is_not_greyed_out_with_the_drawer(qapp, json_backend):
    tab = OverlayTab()
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert tab._opacity_slider.isEnabled()  # the telemetry panel docks without it


def test_the_wheel_scrolls_the_tab_unless_it_has_focus(qapp, json_backend):
    from PyQt6.QtCore import QPoint, QPointF, Qt
    from PyQt6.QtGui import QWheelEvent
    slider = OpacitySlider()
    slider.setValue(50)
    event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    slider.wheelEvent(event)
    assert not event.isAccepted()
    assert slider.value() == 50


# -- the drawer -------------------------------------------------------------------

def test_the_drawer_panel_and_tabs_take_it(drawer):
    assert _rgba(drawer._colors.background, DRAWER_ALPHA) in drawer._panel.styleSheet()
    drawer.set_panel_alpha(51)
    style = drawer._panel.styleSheet()
    assert _rgba(drawer._colors.background, 51) in style
    assert drawer._colors.accent in style        # the outline keeps its colour
    assert drawer._handle.alpha == 51


def test_the_open_tab_stays_nearly_solid(drawer, monkeypatch):
    """Painting reads the alpha each tab is filled with."""
    from PyQt6.QtGui import QPainter
    filled = []
    real = QPainter.fillPath
    monkeypatch.setattr(QPainter, "fillPath",
                        lambda self, path, color: (filled.append(color.alpha()),
                                                   real(self, path, color)))
    drawer.set_panel_alpha(51)
    name = drawer._handle.sections[0]
    drawer._handle.set_current(name)
    drawer._handle.grab()
    assert DRAWER_HANDLE_SELECTED_ALPHA in filled and 51 in filled
    filled.clear()
    drawer.set_panel_alpha(255)
    drawer._handle.grab()
    assert set(filled) == {255}


def test_a_detached_tab_takes_it_on_the_game_screen_only(drawer):
    area = drawer.screen().availableGeometry()
    drawer.set_panel_alpha(102)
    drawer.detach_section("minerals", QRect(area.topLeft(), sd.DETACHED_DEFAULT_SIZE))
    window = drawer._detached["minerals"]
    drawer.set_detached_visible(True)
    assert window.floating
    assert _rgba(drawer._colors.background, 102) in window._frame.styleSheet()
    drawer.set_panel_alpha(153)                      # follows a later change too
    assert _rgba(drawer._colors.background, 153) in window._frame.styleSheet()
    window.set_floating(False)                       # as on another monitor
    assert _rgba(drawer._colors.background, sd.SOLID_ALPHA) in window._frame.styleSheet()
    assert sd.window_background(drawer._colors, True, 153) == _rgba(
        drawer._colors.background, 153)


def test_a_theme_swap_keeps_it(drawer):
    drawer.set_panel_alpha(77)
    drawer.apply_colors(ODW_OVERLAY_COLORS)
    assert _rgba(ODW_OVERLAY_COLORS.background, 77) in drawer._panel.styleSheet()


# -- the telemetry panel -------------------------------------------------------------

def test_the_docked_telemetry_panel_takes_it(qapp, json_backend):
    from src.gui.sco_telemetry import TelemetryDock, panel_style
    dock = TelemetryDock()
    dock.apply_colors(ODW_OVERLAY_COLORS)
    dock.set_panel_alpha(102)
    assert dock._panel.styleSheet() == panel_style(ODW_OVERLAY_COLORS, 102)
    assert dock._handle.alpha == 102
    dock.apply_colors(ODW_OVERLAY_COLORS)            # the panel's own refresh keeps it
    assert dock._panel.styleSheet() == panel_style(ODW_OVERLAY_COLORS, 102)
    dock.deleteLater()


def test_the_scan_label_keeps_its_own_look(qapp, json_backend):
    """Only the drawer side changes: the scan label is small text over the
    game and keeps the fixed fill."""
    import inspect

    from src.gui import sco_overlay
    source = inspect.getsource(sco_overlay.ScanLabelWindow)
    assert "_alpha" not in source and "panel_alpha" not in source


def test_a_new_telemetry_panel_starts_at_the_saved_opacity(qapp, json_backend):
    """The panel is built the first time it is wanted, after the overlay's
    options were applied, so it takes the saved value then."""
    from PyQt6.QtCore import QObject
    from PyQt6.QtGui import QIcon

    from src.gui.main_window import MainWindow

    class Owner(QObject):
        _sync_telemetry_window = MainWindow._sync_telemetry_window
        _apply_sco_panel_opacity = MainWindow._apply_sco_panel_opacity
        _hand_drawer_to_telemetry = MainWindow._hand_drawer_to_telemetry
        _on_telemetry_window_closed = MainWindow._on_telemetry_window_closed

        def __init__(self):
            super().__init__()
            self._telemetry = None
            self._sco_overlay = None
            self._close_committed = False
            self.overlay_tab = OverlayTab()

        def windowIcon(self):  # noqa: N802 (Qt's name)
            return QIcon()

    AppSettings.set_sco_panel_opacity(40)
    AppSettings.set_sco_telemetry_window_open(True)
    owner = Owner()
    owner._sync_telemetry_window()
    assert owner._telemetry.dock._handle.alpha == panel_alpha(40)
    owner._telemetry.set_open(False)
    owner._telemetry.deleteLater()
