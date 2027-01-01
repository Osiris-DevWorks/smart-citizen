"""Simple-mode landing page (#180).

A deliberately near-empty screen for users who just want the result: one big
**Apply Enhancements** button that runs the whole export with default
settings, a Start/Stop Overlay button for the Smart Citizen Overlay, plus a
way back to the full **Advanced** UI. The orchestration lives
on ``MainWindow`` (`_run_simple_apply`, `_apply_ui_mode`); this widget only
emits intent.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QLabel,
)

from src.gui.features_box import FeatureTicks, apply_shown
from src.gui.theme import dimmed_color, get_button_color, get_button_text_color
from src.utils.i18n import tr
from src.utils.settings import AppSettings


class SimpleModeWidget(QWidget):
    """The Simple-mode page: a big generate-and-apply button and a mode switch."""

    generate_and_apply_requested = pyqtSignal()
    switch_to_advanced_requested = pyqtSignal()
    # The Overlay button drives the toolbar's Overlay button, as the Overlay
    # tab's does, so all three go through MainWindow._toggle_sco_overlay.
    overlay_toggled = pyqtSignal(bool)
    # A Features tick the player changed (name, on); already saved.
    feature_toggled = pyqtSignal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        # #397: mirrors MainWindow._apply_dirty's own pre-load default --
        # starts True (red/clickable) since nothing is loaded yet to know
        # otherwise. MainWindow._set_apply_btn_dirty is the one chokepoint
        # that keeps this in sync with the Advanced-mode Apply button from
        # here on, including the #387 startup check.
        self._apply_dirty = True
        self._busy = False
        self._busy_reason = ""
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 24, 40, 24)
        layout.setSpacing(16)
        layout.addStretch(1)

        # Both buttons live in one centred, width-capped column and expand to
        # fill it, so they end up the same size. Apply Enhancements (primary)
        # sits on top; Switch to Advanced below it.
        self.generate_apply_btn = QPushButton(tr("simple_mode.generate_apply_btn"))
        self.generate_apply_btn.setMinimumHeight(44)
        self.generate_apply_btn.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        # Tooltip/color/enabled state set below by _refresh_apply_button(),
        # once self._apply_dirty / self._busy both exist -- not hardcoded here.
        self.generate_apply_btn.clicked.connect(self.generate_and_apply_requested)

        self.advanced_btn = QPushButton(tr("simple_mode.switch_to_advanced"))
        self.advanced_btn.setToolTip(tr("simple_mode.switch_to_advanced_tip"))
        self.advanced_btn.setMinimumHeight(44)
        self.advanced_btn.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.advanced_btn.clicked.connect(self.switch_to_advanced_requested)

        # Start/Stop Overlay: the same texts as the Overlay tab's button.
        self.overlay_btn = QPushButton()
        self.overlay_btn.setCheckable(True)
        self.overlay_btn.setMinimumHeight(44)
        self.overlay_btn.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.overlay_btn.toggled.connect(self.overlay_toggled)
        self.overlay_btn.toggled.connect(self._sync_overlay_text)
        self.refresh_styles()

        btn_col = QVBoxLayout()
        btn_col.setSpacing(12)
        btn_col.addWidget(self.generate_apply_btn)   # Apply Enhancements on top
        btn_col.addWidget(self.overlay_btn)          # Start/Stop Overlay
        btn_col.addWidget(self.advanced_btn)         # Switch to Advanced last
        btn_wrap = QWidget()
        btn_wrap.setLayout(btn_col)
        btn_wrap.setMaximumWidth(320)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(btn_wrap)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self.hint_label = QLabel(tr("simple_mode.defaults_hint"))
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setWordWrap(True)
        self.hint_label.setProperty("role", "secondary")
        layout.addWidget(self.hint_label)

        # Which parts of the app are on (5.0.0), the same switches as the
        # Config tab's Features box.
        self.features = FeatureTicks()
        self.features.setMaximumWidth(560)
        self.features.toggled.connect(self.feature_toggled)
        features_row = QHBoxLayout()
        features_row.addStretch(1)
        features_row.addWidget(self.features)
        features_row.addStretch(1)
        layout.addLayout(features_row)

        layout.addStretch(2)

        self._refresh_apply_button()
        self._sync_overlay_text()

    def refresh_styles(self) -> None:
        """Re-apply the theme's colours to the Overlay and Switch to Advanced
        buttons (MainWindow calls this after a live theme swap)."""
        style = (
            f"background-color: {get_button_color('open')}; "
            f"color: {get_button_text_color()}; font-weight: bold; "
            f"font-size: 14px; padding: 10px 20px;"
        )
        self.advanced_btn.setStyleSheet(style)
        self.overlay_btn.setStyleSheet(style)

    def show_features(self, features: dict) -> None:
        """Show which parts are on, and only the buttons that do something:
        Start Overlay with the Overlay on, and Apply Enhancements while
        there is generated text or an edit of the player's to write."""
        self.features.show_features(features)
        self.overlay_btn.setVisible(features[AppSettings.FEATURE_OVERLAY])
        self.generate_apply_btn.setVisible(apply_shown(features))
        self.hint_label.setVisible(apply_shown(features))  # about that button

    def set_overlay_running(self, running: bool) -> None:
        """Mirror the overlay's state without asking for a change."""
        self.overlay_btn.blockSignals(True)
        self.overlay_btn.setChecked(running)
        self.overlay_btn.blockSignals(False)
        self._sync_overlay_text()

    def _sync_overlay_text(self, *_args) -> None:
        running = self.overlay_btn.isChecked()
        self.overlay_btn.setText(tr("overlay.stop_btn" if running else "overlay.start_btn"))
        self.overlay_btn.setToolTip(tr("toolbar.sco_tooltip"))

    def set_busy(self, busy: bool, reason: str = "") -> None:
        """Disable the action button while a run is in progress. *reason*,
        when given, is the button's tooltip meanwhile: an extraction or a
        generation can run with its dialog hidden or sent to the background,
        so the page says why its button is grey (#483)."""
        self._busy = busy
        self._busy_reason = reason if busy else ""
        self._refresh_apply_button()

    def set_apply_dirty(self, dirty: bool) -> None:
        """Mirror the Advanced-mode Apply button's state (#397): red when
        there's something to apply, green when the loaded state already
        matches the game. Driven by MainWindow._set_apply_btn_dirty. Only the
        color and tooltip follow it; see _refresh_apply_button for why the
        button itself never disables on green."""
        self._apply_dirty = dirty
        self._refresh_apply_button()

    def _refresh_apply_button(self) -> None:
        """Single chokepoint for this button's tooltip, enabled state and
        color, so busy-state and dirty-state can't leave any of them out of
        sync. Busy disables it (never clickable mid-run); dirty drives the
        color and tooltip only.

        Dirty deliberately does not disable it, unlike the Advanced-mode
        Apply button. That one can go grey because Config and Enhancements
        still offer other ways to force a recheck (e.g. re-extracting after a
        game patch). Simple mode hides both tabs, so this button is the only
        extract/generate/apply entry point and must stay clickable even when
        the state reads as already applied. Tooltips are resolved via tr() on
        every refresh so a language switch picks them up.

        Busy dims the fill and the text (#483): a stylesheet colour outlives
        setEnabled(False), and with Run in Background a Simple user can sit
        on this page through a whole run, where a button that still looked
        ready dropped every click without a word.
        """
        color = get_button_color("needs_apply" if self._apply_dirty else "apply")
        text = get_button_text_color()
        self.generate_apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {color}; color: {text}; "
            f"font-weight: bold; font-size: 14px; padding: 10px 20px; }} "
            f"QPushButton:disabled {{ background-color: {dimmed_color(color)}; "
            f"color: {dimmed_color(text)}; }}"
        )
        if self._busy and self._busy_reason:
            self.generate_apply_btn.setToolTip(self._busy_reason)
        else:
            self.generate_apply_btn.setToolTip(
                tr("simple_mode.generate_apply_tip") if self._apply_dirty
                else tr("simple_mode.generate_apply_tip_disabled")
            )
        self.generate_apply_btn.setEnabled(not self._busy)

    def retranslate_ui(self) -> None:
        """Re-pull strings after a language switch."""
        self.advanced_btn.setText(tr("simple_mode.switch_to_advanced"))
        self.advanced_btn.setToolTip(tr("simple_mode.switch_to_advanced_tip"))
        self.generate_apply_btn.setText(tr("simple_mode.generate_apply_btn"))
        self.hint_label.setText(tr("simple_mode.defaults_hint"))
        self.features.retranslate_ui()
        self._sync_overlay_text()
        self._refresh_apply_button()  # re-picks the right tooltip variant too
