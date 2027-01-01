"""The main window's Citizen Guard tab (5.0.0): its switches and how it stands.

A card on top (on or off, with Incidents and Turn on), then three boxes.
Game settings and connections: the exposure check, with Fix and its warning
lines under it, and the connection watch, with Programs. In the game: the
key check and the impossible death. Evidence: Save clip with its key and
length, Incidents and the incidents folder. A line under them says what a
finding is and is not.

Every change is saved here at once and announced with ``changed``; the
``CitizenGuard`` (``src/gui/citizen_guard.py``) reads the settings again.
The windows it opens are in ``citizen_guard_windows.py``.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from src.gui import citizen_guard as guard_mod
from src.gui.citizen_guard_windows import (
    WARNING_COLOR, ChangeDialog, IncidentsDialog, ProgramsDialog, ensure_understood, open_path,
    tell_unchanged,
)
from src.gui.tab_pieces import (
    BUSY, GOOD, IDLE, WAITING, RowBox, RowButton, RowPicker, RowTick, StatusCard,
    row_about, row_name, style_card_button,
)
from src.gui.theme import host_in_scroll_area
from src.utils import citizen_guard as cg
from src.utils import incidents
from src.utils.i18n import tr
from src.utils.settings import AppSettings

# Each row: its switch, its name and its icon.
ROWS = (
    (AppSettings.CITIZEN_GUARD_EXPOSURE, "exposure", "shaders"),
    (AppSettings.CITIZEN_GUARD_CONNECTIONS, "connections", "preview"),
    (AppSettings.CITIZEN_GUARD_KEY_CHECK, "key_check", "font"),
    (AppSettings.CITIZEN_GUARD_IMPOSSIBLE_DEATH, "impossible_death", "theme"),
    (AppSettings.CITIZEN_GUARD_SAVE_CLIP, "save_clip", "screen"),
)
TWO_COLUMNS_FROM = 1100


class CitizenGuardTab(QWidget):
    changed = pyqtSignal()

    def __init__(self, guard, parent=None):
        super().__init__(parent)
        self.guard = guard
        self._names: dict = {}
        self._abouts: dict = {}
        self._ticks: dict = {}
        self.setup_ui()
        guard.changed.connect(self._show_status)

    # -- building ------------------------------------------------------------

    def setup_ui(self) -> None:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(16, 12, 16, 10)
        page.setSpacing(10)
        page.addWidget(self._build_card())
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        self._settings_box = self._build_settings_box()
        left.addWidget(self._settings_box)
        self._game_box = self._build_game_box()
        left.addWidget(self._game_box)
        left.addStretch()
        self._columns.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(10)
        self._evidence_box = self._build_evidence_box()
        right.addWidget(self._evidence_box)
        right.addStretch()
        self._columns.addLayout(right, 1)
        page.addLayout(self._columns)
        self._footer = QLabel()
        self._footer.setProperty("role", "secondary")
        self._footer.setWordWrap(True)
        page.addWidget(self._footer)
        page.addStretch()
        host_in_scroll_area(self, content)
        self.refresh_styles()
        self.retranslate_ui()

    def _build_card(self) -> StatusCard:
        self._card = StatusCard()
        self._title = QLabel()
        self._title.setStyleSheet("font-weight: bold; font-size: 16px;")
        self._title.setWordWrap(True)
        self._says = QLabel()
        self._says.setProperty("role", "secondary")
        self._says.setWordWrap(True)
        self._card.words.addWidget(self._title)
        self._card.words.addWidget(self._says)
        self.incidents_btn = QPushButton()
        self.incidents_btn.clicked.connect(self.open_incidents)
        self._card.buttons.addWidget(self.incidents_btn)
        self.on_btn = QPushButton()
        self.on_btn.clicked.connect(self._on_turn)
        self._card.buttons.addWidget(self.on_btn)
        return self._card

    def _row(self, box: RowBox, name: str, *controls) -> None:
        key, _name, icon = next(row for row in ROWS if row[1] == name)
        self._names[name], self._abouts[name] = row_name(), row_about()
        self._abouts[name].setWordWrap(True)
        tick = self._ticks[name] = RowTick()
        tick.setChecked(AppSettings.get_citizen_guard_switch(key))
        tick.toggled.connect(lambda on, k=key: self._save_switch(k, on))
        box.add_row(icon, self._names[name], self._abouts[name], *controls, tick)

    def _build_settings_box(self) -> RowBox:
        box = RowBox()
        self.fix_btn = RowButton(70)
        self.fix_btn.clicked.connect(self.fix)
        self._row(box, "exposure", self.fix_btn)
        self._warning = QLabel()
        self._warning.setWordWrap(True)
        self._warning.setStyleSheet(f"color: {WARNING_COLOR}; font-size: 12px;")
        self._warning.linkActivated.connect(self._on_link)
        box.add_line(self._warning)
        self.programs_btn = RowButton(90)
        self.programs_btn.clicked.connect(self.open_programs)
        self._row(box, "connections", self.programs_btn)
        return box

    def _build_game_box(self) -> RowBox:
        box = RowBox()
        self._row(box, "key_check")
        self._row(box, "impossible_death")
        return box

    def _build_evidence_box(self) -> RowBox:
        box = RowBox()
        from src.gui.overlay_tab import HotkeyEdit
        self.hotkey = HotkeyEdit()
        self.hotkey.set_sequence(AppSettings.get_citizen_guard_clip_hotkey())
        self.hotkey.setFixedWidth(130)
        self.hotkey.recorded.connect(self._save_hotkey)
        self.hotkey.refused.connect(self._hotkey_refused)
        self.seconds = RowPicker()
        for seconds in AppSettings.CITIZEN_GUARD_CLIP_CHOICES:
            self.seconds.addItem("", seconds)
        self.seconds.setCurrentIndex(max(0, self.seconds.findData(
            AppSettings.get_citizen_guard_clip_seconds())))
        self.seconds.currentIndexChanged.connect(self._save_seconds)
        self._row(box, "save_clip", self.hotkey, self.seconds)
        self._hotkey_line = QLabel()
        self._hotkey_line.setWordWrap(True)
        self._hotkey_line.setStyleSheet(f"color: {WARNING_COLOR}; font-size: 12px;")
        self._hotkey_line.hide()
        box.add_line(self._hotkey_line)
        self._names["incidents"], self._abouts["incidents"] = row_name(), row_about()
        self._abouts["incidents"].setWordWrap(True)
        self.open_btn = RowButton(90)
        self.open_btn.clicked.connect(self.open_incidents)
        box.add_row("backup", self._names["incidents"], self._abouts["incidents"], self.open_btn)
        self._names["folder"], self._abouts["folder"] = row_name(), row_about()
        self._abouts["folder"].setWordWrap(True)
        self.folder_btn = RowButton(70)
        self.folder_btn.clicked.connect(self._open_folder)
        box.add_row("folder", self._names["folder"], self._abouts["folder"], self.folder_btn)
        return box

    # -- words ---------------------------------------------------------------

    def retranslate_ui(self) -> None:
        self._settings_box.setTitle(tr("citizen_guard.settings_group"))
        self._game_box.setTitle(tr("citizen_guard.game_group"))
        self._evidence_box.setTitle(tr("citizen_guard.evidence_group"))
        for name, label in self._names.items():
            label.setText(tr(f"citizen_guard.{name}"))
        for name, label in self._abouts.items():
            if name != "folder":
                label.setText(tr(f"citizen_guard.{name}_about"))
        self._abouts["folder"].setText(tr("citizen_guard.folder_about",
                                          folder=str(AppSettings.get_incidents_dir()),
                                          count=incidents.KEEP_INCIDENTS))
        self.fix_btn.setText(tr("citizen_guard.fix"))
        self.fix_btn.setToolTip(tr("citizen_guard.fix_hint"))
        self.programs_btn.setText(tr("citizen_guard.programs"))
        self.folder_btn.setText(tr("citizen_guard.open"))
        self.hotkey.setToolTip(tr("citizen_guard.hotkey_hint"))
        for index in range(self.seconds.count()):
            self.seconds.setItemText(index, tr("citizen_guard.seconds",
                                               seconds=self.seconds.itemData(index)))
        self._footer.setText(tr("citizen_guard.footer"))
        self._show_status()

    def refresh_styles(self) -> None:
        for box in (self._settings_box, self._game_box, self._evidence_box):
            box.refresh_styles()
        self._card.refresh_styles()
        self._show_status()

    # -- how it stands -------------------------------------------------------

    def _show_status(self) -> None:
        status = self.guard.status()
        on = status != guard_mod.STATUS_OFF
        count = self.guard.incident_count()
        self._title.setText(tr("citizen_guard.title_on" if on else "citizen_guard.title_off"))
        self._says.setText(tr(f"citizen_guard.status_{status}", count=count,
                              switch=tr("overlay.read_telemetry"), tab=tr("tabs.overlay")))
        self._card.set_look({guard_mod.STATUS_ON: GOOD, guard_mod.STATUS_WARNING: BUSY,
                             guard_mod.STATUS_NO_TELEMETRY: WAITING}.get(status, IDLE))
        self.on_btn.setText(tr("citizen_guard.turn_off" if on else "citizen_guard.turn_on"))
        self.incidents_btn.setText(tr("citizen_guard.incidents_button", count=count))
        self.open_btn.setText(tr("citizen_guard.open_count", count=count))
        style_card_button(self.on_btn, not on)
        style_card_button(self.incidents_btn, False)
        self._show_warnings()
        problem = self.guard.hotkey_problem
        self._hotkey_line.setVisible(bool(problem))
        if problem:
            from src.gui.overlay_tab import hotkey_problem_text
            self._hotkey_line.setText(hotkey_problem_text(problem))

    def _show_warnings(self) -> None:
        lines = []
        names = {"actions_cfg": "actions", "actions_profile": "actions",
                 "external_cfg": "external", "external_profile": "external"}
        for tamper in self.guard.tampers:
            setting = names.get(tamper.setting, "actions")
            lines.append(tr("citizen_guard.warn_tamper",
                            setting=tr(f"citizen_guard.setting_{setting}"),
                            channel=tamper.channel)
                         + f' <a href="me">{tr("citizen_guard.it_was_me")}</a>'
                         + f' · <a href="undo">{tr("citizen_guard.fix")}</a>')
        for warning in self.guard.warnings:
            text = tr(f"citizen_guard.warn_{warning}")
            if warning == cg.ACTIONS:
                text += f' <a href="actions">{tr("citizen_guard.turn_off_link")}</a>'
            lines.append(text)
        self._warning.setText("<br>".join(f"⚠&nbsp; {line}" for line in lines))
        self._warning.setVisible(bool(lines))
        self.fix_btn.setEnabled(self.guard.on and (cg.EXTERNAL in self.guard.warnings
                                                   or bool(self.guard.tampers)))

    # -- what the buttons do -------------------------------------------------

    def _on_turn(self) -> None:
        on = not AppSettings.get_citizen_guard_switch(AppSettings.CITIZEN_GUARD_ON)
        if on and not ensure_understood(self):
            return
        AppSettings.set_citizen_guard_switch(AppSettings.CITIZEN_GUARD_ON, on)
        self.changed.emit()
        self._show_status()

    def _save_switch(self, key: str, on: bool) -> None:
        AppSettings.set_citizen_guard_switch(key, on)
        self.changed.emit()

    def _save_seconds(self, _index: int) -> None:
        AppSettings.set_citizen_guard_clip_seconds(self.seconds.currentData())
        self.changed.emit()

    def _save_hotkey(self, sequence: str) -> None:
        AppSettings.set_citizen_guard_clip_hotkey(sequence)
        self.changed.emit()

    def _hotkey_refused(self) -> None:
        self.hotkey.set_sequence(AppSettings.get_citizen_guard_clip_hotkey())

    def _on_link(self, link: str) -> None:
        if link == "me":
            self.guard.it_was_me()
        elif link == "undo":
            self.fix()
        elif link == "actions":
            self.turn_off_actions()

    def fix(self) -> None:
        if self.guard.tampers:
            tell_unchanged(self, self.guard.fix_tampers())
            return
        if ChangeDialog("fix", self).exec():
            tell_unchanged(self, self.guard.fix_local_only())

    def turn_off_actions(self) -> None:
        dialog = ChangeDialog("actions", self)
        if dialog.exec():
            tell_unchanged(self, self.guard.turn_off_actions())
        elif dialog.kept:
            self.guard.keep_actions_on()

    def open_programs(self) -> None:
        ProgramsDialog(self.guard, self).exec()

    def open_incidents(self) -> None:
        IncidentsDialog(self).exec()
        self._show_status()

    def _open_folder(self) -> None:
        folder = AppSettings.get_incidents_dir()
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        wide = event.size().width() >= TWO_COLUMNS_FROM
        direction = (QBoxLayout.Direction.LeftToRight if wide
                     else QBoxLayout.Direction.TopToBottom)
        if self._columns.direction() != direction:
            self._columns.setDirection(direction)

    def ticked(self, name: str) -> Optional[bool]:
        tick = self._ticks.get(name)
        return tick.isChecked() if tick is not None else None


__all__ = ["CitizenGuardTab", "QHBoxLayout"]
