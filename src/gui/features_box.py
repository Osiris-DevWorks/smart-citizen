"""The Features switches (5.0.0): the parts of Smart Citizen a player can turn
off for a simpler app. Off hides the feature's tab and stops its work, and
nothing it saved is deleted (``AppSettings.FEATURES``, ``MainWindow._apply_features``).

Two looks for one list: ``FeaturesBox``, a box of rows at the top of the
Config tab, and ``FeatureTicks``, a box of ticks under the Simple page's
buttons. Both save the switch and say so with ``toggled(name, on)``.
"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QGridLayout, QGroupBox, QLabel

from src.gui.tab_pieces import RowBox, RowTick, row_about, row_name
from src.utils.i18n import tr
from src.utils.settings import AppSettings

# Each switch's icon on the Config tab (tab_pieces.ICONS).
FEATURE_ICONS = {
    AppSettings.FEATURE_OVERLAY: "screen",
    AppSettings.FEATURE_SAFE_CITIZEN: "shield",
    AppSettings.FEATURE_CITIZEN_GUARD: "preview",
    AppSettings.FEATURE_ENHANCEMENTS: "tag",
    AppSettings.FEATURE_BLUEPRINT_TRACKER: "sheet",
    AppSettings.FEATURE_STRING_EDITOR: "font",
}

# How many ticks a row of the Simple page's box holds.
TICKS_ACROSS = 3


def feature_name(name: str) -> str:
    return tr(f"features.{name}")


def feature_about(name: str) -> str:
    return tr(f"features.{name}_about")


def written_parts(features: dict) -> dict:
    """What Apply Enhancements writes with the switches as in *features*: the
    generated text and the player's own edits, each by the name that
    ``ini_parser.leave_out_switched_off`` has for it."""
    return {
        "game_text": features[AppSettings.FEATURE_ENHANCEMENTS],
        "string_edits": features[AppSettings.FEATURE_STRING_EDITOR],
    }


def apply_shown(features: dict) -> bool:
    """Whether Apply Enhancements has anything to write. With every one of
    its parts off it is hidden."""
    return any(written_parts(features).values())


class _Switches:
    """What both looks share: a tick a feature, saved as it changes."""

    toggled: pyqtSignal

    def _add_tick(self, name: str, tick: QCheckBox) -> None:
        tick.setChecked(AppSettings.get_feature_on(name))
        tick.toggled.connect(lambda on, name=name: self._on_toggled(name, on))
        self.ticks[name] = tick

    def _on_toggled(self, name: str, on: bool) -> None:
        AppSettings.set_feature_on(name, on)
        self.toggled.emit(name, on)

    def show_features(self, features: dict) -> None:
        """Show *features* ({name: on}) without saving or telling anyone."""
        for name, tick in self.ticks.items():
            tick.blockSignals(True)
            tick.setChecked(features[name])
            tick.blockSignals(False)


class FeaturesBox(RowBox, _Switches):
    """The Config tab's Features box: a row a feature, its name, a line about
    it and its tick, and a line saying what off does."""

    toggled = pyqtSignal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ticks: dict = {}
        self._names: dict = {}
        self._abouts: dict = {}
        for name in AppSettings.FEATURES:
            label, about, tick = row_name(), row_about(), RowTick()
            self._names[name], self._abouts[name] = label, about
            self._add_tick(name, tick)
            self.add_row(FEATURE_ICONS[name], label, about, tick)
        self._note = row_about()
        self.add_line(self._note)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setTitle(tr("features.title"))
        for name in AppSettings.FEATURES:
            self._names[name].setText(feature_name(name))
            self._abouts[name].setText(feature_about(name))
            self.ticks[name].setText(feature_name(name))
            self.ticks[name].setToolTip(feature_about(name))
        self._note.setText(tr("features.note"))


class FeatureTicks(QGroupBox, _Switches):
    """The Simple page's Features box: the ticks in rows, the line about each
    as its tooltip, and the line saying what off does."""

    toggled = pyqtSignal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ticks: dict = {}
        grid = QGridLayout(self)
        grid.setHorizontalSpacing(24)
        for i, name in enumerate(AppSettings.FEATURES):
            tick = QCheckBox()
            self._add_tick(name, tick)
            grid.addWidget(tick, i // TICKS_ACROSS, i % TICKS_ACROSS)
        self._note = QLabel()
        self._note.setWordWrap(True)
        self._note.setProperty("role", "secondary")
        rows = -(-len(AppSettings.FEATURES) // TICKS_ACROSS)
        grid.addWidget(self._note, rows, 0, 1, TICKS_ACROSS)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setTitle(tr("features.title"))
        for name, tick in self.ticks.items():
            tick.setText(feature_name(name))
            tick.setToolTip(feature_about(name))
        self._note.setText(tr("features.note"))
