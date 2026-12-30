"""The Overlay tab's Transparency (#634): the setting, the slider, and the
fill it gives the drawer and its detached tabs,
while text, outlines and the scan label keep their own look."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtGui import QColor, QImage, QRegion
from PyQt6.QtWidgets import QWidget

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui import sco_detach as sd  # noqa: E402
from src.gui.overlay_tab import OverlayTab, TransparencySlider  # noqa: E402
from src.gui.sco_cards import CARD_ALPHA, CardBox, CardPage, rgba, tint  # noqa: E402
from src.gui.sco_overlay import (  # noqa: E402
    DRAWER_ALPHA, DRAWER_HANDLE_SELECTED_ALPHA, ODW_OVERLAY_COLORS, BlueprintDrawer,
    cards_shown, panel_alpha,
)
from src.gui.sco_scale import StripBox  # noqa: E402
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
    (55, 55), (57, 55), (58, 60), (3, 5), (0, 0), (-5, 0), (150, 100), ("85", 85),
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
    assert panel_alpha(0) == 1              # none would let clicks through to the game
    assert panel_alpha(70) == 178            # near the old fixed DRAWER_ALPHA (184)


# -- the slider -----------------------------------------------------------------

def test_the_slider_reads_the_saved_value_and_its_range(qapp, json_backend):
    AppSettings.set_sco_panel_opacity(40)
    tab = OverlayTab()
    slider = tab._transparency_slider
    assert isinstance(slider, TransparencySlider)
    assert (slider.minimum(), slider.maximum(), slider.value()) == (0, 100, 60)
    assert tab._transparency_value.text() == "60%"


def test_it_is_called_transparency_and_goes_that_way(qapp, json_backend, english_ui):
    """4.0.1: the setting says how solid the drawer is, the slider how
    see-through, so further right is a fainter drawer and a bigger number."""
    tab = OverlayTab()
    assert tab._transparency_label.text() == "Transparency"
    assert tab._transparency_value.text() == "30%"          # the default, 70% solid
    fills = []
    tab.panel_opacity_changed.connect(lambda percent: fills.append(panel_alpha(percent)))
    for percent in (0, 40, 80):
        tab._transparency_slider.setValue(percent)
        assert tab._transparency_value.text() == f"{percent}%"
        assert tab._picture._opacity == 100 - percent
    assert fills == sorted(fills, reverse=True) and fills[0] == 255


def test_moving_it_applies_at_once_and_saves(qapp, json_backend):
    tab = OverlayTab()
    seen = []
    options = []
    tab.panel_opacity_changed.connect(seen.append)
    tab.options_changed.connect(lambda: options.append(True))
    tab._transparency_slider.setValue(65)
    assert seen == [35]
    assert AppSettings.get_sco_panel_opacity() == 35
    assert tab._transparency_value.text() == "65%"
    assert options == []                  # never the heavier options handler


def test_a_value_between_steps_snaps(qapp, json_backend):
    tab = OverlayTab()
    seen = []
    tab.panel_opacity_changed.connect(seen.append)
    tab._transparency_slider.setValue(43)
    assert tab._transparency_slider.value() == 45
    assert seen == [55]
    assert AppSettings.get_sco_panel_opacity() == 55


def test_a_drag_saves_only_when_let_go(qapp, json_backend):
    tab = OverlayTab()
    slider = tab._transparency_slider
    seen = []
    tab.panel_opacity_changed.connect(seen.append)
    slider.setSliderDown(True)
    slider.setValue(70)
    slider.setValue(75)
    assert seen == [30, 25]                 # live while dragged
    assert AppSettings.get_sco_panel_opacity() == 70
    slider.setSliderDown(False)             # emits sliderReleased
    assert AppSettings.get_sco_panel_opacity() == 25


def test_it_is_not_greyed_out_with_the_drawer(qapp, json_backend):
    tab = OverlayTab()
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert tab._transparency_slider.isEnabled()


def test_the_wheel_scrolls_the_tab_unless_it_has_focus(qapp, json_backend):
    from PyQt6.QtCore import QPoint, QPointF, Qt
    from PyQt6.QtGui import QWheelEvent
    slider = TransparencySlider()
    slider.setValue(50)
    event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    slider.wheelEvent(event)
    assert not event.isAccepted()
    assert slider.value() == 50


# -- the drawer -------------------------------------------------------------------

def test_the_drawer_panel_and_tabs_take_it(drawer):
    assert drawer._panel._fill == tint(drawer._colors.background, DRAWER_ALPHA)
    drawer.set_panel_alpha(51)
    assert drawer._handle.alpha == 51
    drawer._panel.resize(300, 200)
    shown = drawer._panel.grab().toImage()
    inside, outline = (shown.pixelColor(x, 120) for x in (2, 0))
    assert inside.alpha() == 51
    assert outline == QColor(drawer._colors.accent)         # keeps its colour


def test_a_step_styles_nothing_again(drawer, monkeypatch):
    """Each step of the slider went through every part of the drawer: 0.14 s with all
    of its tabs on, and seconds for one drag."""
    styled = []
    monkeypatch.setattr(QWidget, "setStyleSheet", lambda self, css: styled.append(self))
    monkeypatch.setattr(type(drawer), "apply_colors", lambda *_a: styled.append("colors"))
    drawer.set_panel_alpha(102)
    assert styled == [] and drawer._panel._fill.alpha() == 102


def test_the_cards_go_too_on_the_way_to_100_percent(drawer):
    """The user at 100%: "it still shows backgrounds", the cards'."""
    assert [round(cards_shown(panel_alpha(100 - at)), 2) for at in (0, 30, 80, 90, 100)] == [
        1, 1, 1, 0.51, 0]

    def filled() -> int:
        """The alpha in the middle of an empty card."""
        card = CardPage(drawer._panel)
        box = CardBox()
        box.setContentsMargins(30, 30, 30, 30)
        box.addWidget(QWidget())
        rows = StripBox(card)
        rows.addLayout(box)
        card.resize(200, 100)
        rows.activate()
        shown = QImage(200, 100, QImage.Format.Format_ARGB32)
        shown.fill(0)
        card.render(shown, QPoint(), QRegion(), QWidget.RenderFlag(0))
        card.deleteLater()
        return shown.pixelColor(100, 50).alpha()
    before = filled()
    assert before > 0 and f"{CARD_ALPHA})" in drawer._panel.styleSheet()
    drawer.set_panel_alpha(panel_alpha(0))
    assert drawer._cards_wait.isActive()            # they wait for the slider to rest
    drawer._cards_wait.timeout.emit()
    assert filled() == 0 and drawer._colors.cards == 0
    assert "background: rgba(111, 181, 208, 0)" in drawer._panel.styleSheet()
    drawer.set_panel_alpha(panel_alpha(70))
    drawer._cards_wait.timeout.emit()
    assert filled() == before


def test_a_solid_window_keeps_its_cards(drawer):
    area = drawer.screen().availableGeometry()
    drawer.set_panel_alpha(panel_alpha(0))
    drawer._cards_wait.timeout.emit()
    drawer.detach_section("earnings", QRect(area.topLeft(), sd.DETACHED_DEFAULT_SIZE))
    window, tab = drawer._detached["earnings"], drawer.earnings
    drawer.set_detached_visible(True)
    window.set_floating(True)
    assert window._colors.cards == tab._colors.cards == 0
    window.set_floating(False)                      # as on another monitor
    assert window._colors.cards == tab._colors.cards == 1
    drawer.attach_section("earnings")
    assert tab._colors.cards == 0


def test_a_drag_that_rests_is_saved_before_it_is_let_go(json_backend, qapp):
    """The game can take the mouse, and the button's release with it."""
    slider, settled = TransparencySlider(), []
    slider.set_opacity(70)
    slider.settled.connect(lambda: settled.append(slider.opacity()))
    slider.setSliderDown(True)
    slider.set_opacity(40)
    assert settled == [] and slider._rests.isActive()
    slider._rests.timeout.emit()
    assert settled == [40]
    slider.setSliderDown(False)
    assert settled == [40, 40] and not slider._rests.isActive()


def test_the_open_tab_stays_solid(drawer, monkeypatch):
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
    assert window._frame._fill == tint(drawer._colors.background, 102)
    drawer.set_panel_alpha(153)                      # follows a later change too
    assert window._frame._fill == tint(drawer._colors.background, 153)
    window.set_floating(False)                       # as on another monitor
    assert window._frame._fill == tint(drawer._colors.background, sd.SOLID_ALPHA)
    assert sd.window_background(drawer._colors, True, 153) == rgba(
        drawer._colors.background, 153)


def test_a_theme_swap_keeps_it(drawer):
    drawer.set_panel_alpha(77)
    drawer.apply_colors(ODW_OVERLAY_COLORS)
    assert drawer._panel._fill == tint(ODW_OVERLAY_COLORS.background, 77)


def test_the_scan_label_keeps_its_own_look(qapp, json_backend):
    """Only the drawer side changes: the scan label is small text over the
    game and keeps the fixed fill."""
    import inspect

    from src.gui import sco_overlay
    source = inspect.getsource(sco_overlay.ScanLabelWindow)
    assert "_alpha" not in source and "panel_alpha" not in source
