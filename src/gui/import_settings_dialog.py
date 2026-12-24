"""Import These Settings?, for a backup that has more than settings (#747).

The question Import Settings has always asked, word for word, with how many
saved crafting orders the backup has and a tick box for each group of what
belongs to one PC (``src/utils/one_pc_settings.py``): what comes back here is
the player's to say, since one turns on the game's telemetry and another opens
a page on the network. Only the groups the backup has are listed. A backup with
none of it gets the plain message box (``MainWindow._confirm_import``).
"""
from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLayout, QStyle, QVBoxLayout,
    QWidget,
)

from src.gui.blueprint_tracker_widgets import SeenCheckBox
from src.utils.i18n import tr
from src.utils.one_pc_settings import (
    LAYOUT, TABLET, TELEMETRY, has_game_controls, tablet_gets_controls,
)

# How wide the text is: about what a message box gives it.
TEXT_WIDTH = 470


class ImportSettingsDialog(QDialog):
    """*body* is the message box's own text, its last paragraph the question.
    ``exec()`` is true for Yes, and :meth:`picked` then says which groups."""

    def __init__(self, body: str, one_pc: dict[str, dict[str, Any]], orders: int,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("settings_backup.import_confirm_title"))
        self._one_pc = one_pc
        self.ticks: dict[str, SeenCheckBox] = {}
        self._abouts: dict[str, QLabel] = {}

        grid = QGridLayout(self)
        grid.setHorizontalSpacing(12)
        # As tall as its text needs, in any language.
        grid.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        style = self.style()
        side = style.pixelMetric(QStyle.PixelMetric.PM_MessageBoxIconSize, None, self)
        icon = QLabel()
        icon.setPixmap(style.standardIcon(
            QStyle.StandardPixmap.SP_MessageBoxQuestion, None, self).pixmap(side, side))
        grid.addWidget(icon, 0, 0, Qt.AlignmentFlag.AlignTop)
        self._page = QVBoxLayout()
        self._page.setSpacing(0)
        grid.addLayout(self._page, 0, 1)

        *holds, question = body.split("\n\n")
        for paragraph in holds:
            self._add_text(paragraph, 12)
        if orders:
            self._add_text(tr("settings_backup.import_orders", count=orders), 2)
        if one_pc:
            self._add_text(tr("settings_backup.import_one_pc"), 14)
        if TELEMETRY in one_pc:
            self._add_group(TELEMETRY, tr("settings_backup.one_pc_telemetry_controls")
                            if has_game_controls(one_pc) else tr("overlay.telemetry_group"),
                            tr("settings_backup.one_pc_telemetry_about"))
            self.ticks[TELEMETRY].toggled.connect(self._say_what_a_tablet_gets)
        if TABLET in one_pc:
            # Room for the longer of its two lines, so that no tick moves Yes
            # and No.
            self._add_group(TABLET, tr("overlay.tablet_group"),
                            tr("settings_backup.one_pc_tablet_controls_about"))
            line = self._abouts[TABLET]
            line.ensurePolished()
            line.setMinimumHeight(line.heightForWidth(line.width()))
            self._say_what_a_tablet_gets()
        if LAYOUT in one_pc:
            self._add_group(LAYOUT, tr("settings_backup.one_pc_layout"),
                            tr("settings_backup.one_pc_layout_about"))
        self._add_text(question, 14)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Yes
                                   | QDialogButtonBox.StandardButton.No)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._page.addSpacing(12)
        grid.addWidget(buttons, 1, 0, 1, 2)
        # No, as in the message box: a stray Enter imports nothing.
        no = buttons.button(QDialogButtonBox.StandardButton.No)
        no.setDefault(True)
        no.setFocus()

    def _add_text(self, text: str, gap: int, indent: int = 0) -> QLabel:
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeading)
        label.setFixedWidth(TEXT_WIDTH - indent)
        if self._page.count():
            self._page.addSpacing(gap)
        line = QHBoxLayout()
        line.addSpacing(indent)
        line.addWidget(label)
        line.addStretch(1)
        self._page.addLayout(line)
        return label

    def _add_group(self, group: str, name: str, about: str) -> None:
        """A tick box, ticked, and a dimmed line under its name."""
        tick = SeenCheckBox(name)
        font = tick.font()
        font.setBold(True)
        tick.setFont(font)
        tick.setChecked(True)
        self._page.addSpacing(9)
        self._page.addWidget(tick)
        style = self.style()
        indent = (style.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, tick)
                  + style.pixelMetric(QStyle.PixelMetric.PM_CheckBoxLabelSpacing, None, tick))
        line = self._add_text(about, 1, indent)
        line.setProperty("role", "secondary")
        tick.setAccessibleDescription(about)
        self.ticks[group], self._abouts[group] = tick, line

    def _say_what_a_tablet_gets(self) -> None:
        """A tablet uses the game controls only where they come back too, so
        its line follows the telemetry box."""
        if TABLET not in self._abouts:
            return
        controls = tablet_gets_controls(self._one_pc, self.picked())
        about = tr("settings_backup.one_pc_tablet_controls_about" if controls
                   else "settings_backup.one_pc_tablet_about")
        self._abouts[TABLET].setText(about)
        self.ticks[TABLET].setAccessibleDescription(about)

    def picked(self) -> list[str]:
        """The groups that are ticked."""
        return [group for group, tick in self.ticks.items() if tick.isChecked()]
