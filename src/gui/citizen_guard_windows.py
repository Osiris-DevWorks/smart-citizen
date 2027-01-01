"""Citizen Guard's windows (5.0.0): the one-time "I understand" box, Fix and
Turn off Actions (each change in six lines), Programs, Incidents and the
alert over the game.

They say what Citizen Guard saw and offer what the player can do about it;
none of them does anything by itself. Every text goes through ``tr()``,
but the report, which is for CIG's support and stays in English.
"""
from __future__ import annotations

import math
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QElapsedTimer, QRectF, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.utils import citizen_guard as cg
from src.utils import incidents
from src.utils.i18n import tr
from src.utils.settings import AppSettings

AMBER_COLOR = "#FFB347"
RED_COLOR = "#FF5C5C"
WARNING_COLOR = AMBER_COLOR

# The four points of the "I understand" box.
UNDERSTAND_POINTS = ("wrong", "verdict", "guarantee", "call")
# The six lines of Fix and Turn off.
CHANGE_LINES = ("sets", "protects", "keeps", "stops", "when", "undo")


def open_path(path: Path) -> None:
    """Show *path* in Explorer (a file picked in its folder)."""
    path = Path(path)
    if sys.platform == "win32" and path.is_file():
        subprocess.Popen(["explorer", "/select,", str(path)])  # noqa: S603,S607
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent)))


def _bold(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet("font-weight: bold;")
    label.setWordWrap(True)
    return label


def _line(text: str, secondary: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if secondary:
        label.setProperty("role", "secondary")
    return label


def _buttons(layout: QVBoxLayout, *buttons: QPushButton) -> None:
    row = QHBoxLayout()
    row.addStretch()
    for button in buttons:
        row.addWidget(button)
    layout.addLayout(row)


# -- I understand ----------------------------------------------------------------


class UnderstandDialog(QDialog):
    """What Citizen Guard's findings are and are not, asked once, before
    it turns on."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("citizen_guard.understand_title"))
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(_line(tr("citizen_guard.understand_intro")))
        for point in UNDERSTAND_POINTS:
            layout.addWidget(_bold(tr(f"citizen_guard.understand_{point}")))
            layout.addWidget(_line(tr(f"citizen_guard.understand_{point}_about"), True))
        cancel = QPushButton(tr("citizen_guard.cancel"))
        cancel.clicked.connect(self.reject)
        ok = QPushButton(tr("citizen_guard.understand_ok"))
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        _buttons(layout, cancel, ok)


def ensure_understood(parent=None) -> bool:
    """True once the player has said I understand, on this PC."""
    if AppSettings.get_citizen_guard_understood():
        return True
    if UnderstandDialog(parent).exec() != QDialog.DialogCode.Accepted:
        return False
    AppSettings.set_citizen_guard_understood(True)
    return True


# -- Fix and Turn off --------------------------------------------------------------


class ChangeDialog(QDialog):
    """One user.cfg change, in six lines (``CHANGE_LINES``). *kind* is
    "fix" (Local Only) or "actions" (Turn off Actions). ``kept`` is set
    when the player picks Keep it on."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.kept = False
        self.setWindowTitle(tr(f"citizen_guard.{kind}_title"))
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        for name in CHANGE_LINES:
            row = QHBoxLayout()
            head = _bold(tr(f"citizen_guard.change_{name}"))
            head.setFixedWidth(120)
            head.setAlignment(Qt.AlignmentFlag.AlignTop)
            row.addWidget(head)
            row.addWidget(_line(tr(f"citizen_guard.{kind}_{name}")), 1)
            layout.addLayout(row)
        if kind == "actions":
            keep = QPushButton(tr("citizen_guard.keep_on"))
            keep.setToolTip(tr("citizen_guard.keep_on_hint"))
            keep.clicked.connect(self._keep)
            go = QPushButton(tr("citizen_guard.turn_off_actions"))
        else:
            keep = QPushButton(tr("citizen_guard.cancel"))
            keep.clicked.connect(self.reject)
            go = QPushButton(tr("citizen_guard.fix"))
        go.setDefault(True)
        go.clicked.connect(self.accept)
        _buttons(layout, keep, go)

    def _keep(self) -> None:
        self.kept = True
        self.reject()


def tell_unchanged(parent, failed: list) -> None:
    """The user.cfg files Windows would not let Citizen Guard change."""
    if failed:
        QMessageBox.warning(parent, tr("citizen_guard.not_changed_title"),
                            tr("citizen_guard.not_changed_body",
                               files="\n".join(str(path) for path in failed)))


# -- Programs ----------------------------------------------------------------------


class ProgramsDialog(QDialog):
    """What is connected to the game's telemetry now, and what the player
    trusts. Reads ``guard`` again whenever it changes."""

    def __init__(self, guard, parent=None):
        super().__init__(parent)
        self.guard = guard
        self.setWindowTitle(tr("citizen_guard.programs_title"))
        self.resize(640, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(_line(tr("citizen_guard.programs_about"), True))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("citizen_guard.programs_name"),
                                   tr("citizen_guard.programs_signed"),
                                   tr("citizen_guard.programs_state")])
        self.tree.setRootIsDecorated(False)
        self.tree.itemSelectionChanged.connect(self._sync_buttons)
        layout.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.show_btn = QPushButton(tr("citizen_guard.show_file"))
        self.show_btn.clicked.connect(self._show_file)
        self.close_btn = QPushButton(tr("citizen_guard.close_program"))
        self.close_btn.clicked.connect(self._close_program)
        self.trust_btn = QPushButton(tr("citizen_guard.trust"))
        self.trust_btn.setToolTip(tr("citizen_guard.trust_hint"))
        self.trust_btn.clicked.connect(self._trust)
        self.forget_btn = QPushButton(tr("citizen_guard.forget"))
        self.forget_btn.clicked.connect(self._forget)
        self.cut_btn = QPushButton(tr("citizen_guard.cut_off"))
        self.cut_btn.clicked.connect(self._cut_off)
        for button in (self.show_btn, self.close_btn, self.trust_btn, self.forget_btn):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(self.cut_btn)
        layout.addLayout(row)
        done = QPushButton(tr("citizen_guard.close"))
        done.clicked.connect(self.accept)
        _buttons(layout, done)
        guard.changed.connect(self.fill)
        self.fill()

    def fill(self) -> None:
        picked = self._picked()
        picked_key = picked[1] if picked else None
        self.tree.clear()
        connected = QTreeWidgetItem([tr("citizen_guard.connected_now")])
        trusted_head = QTreeWidgetItem([tr("citizen_guard.trusted_by_you")])
        for head in (connected, trusted_head):
            font = head.font(0)
            font.setBold(True)
            head.setFont(0, font)
            head.setFlags(Qt.ItemFlag.ItemIsEnabled)
            head.setFirstColumnSpanned(True)
        self.tree.addTopLevelItem(connected)
        for seen in self.guard.programs.values():
            state = (tr("citizen_guard.state_known") if seen.known is not None
                     else tr("citizen_guard.state_trusted") if seen.trusted
                     else tr("citizen_guard.state_not_trusted"))
            signer = seen.program.signer or tr("citizen_guard.not_signed")
            item = QTreeWidgetItem([seen.name, signer, state])
            item.setToolTip(0, seen.program.remote or seen.program.path)
            item.setData(0, Qt.ItemDataRole.UserRole, ("seen", seen.key))
            if seen.unknown:
                item.setForeground(2, QColor(AMBER_COLOR))
            self.tree.addTopLevelItem(item)
        if not self.guard.programs:
            self.tree.addTopLevelItem(QTreeWidgetItem([tr("citizen_guard.none_connected")]))
        self.tree.addTopLevelItem(trusted_head)
        trusted = AppSettings.get_citizen_guard_trusted()
        for entry in trusted:
            signer = entry.signer or tr("citizen_guard.not_signed")
            item = QTreeWidgetItem([Path(entry.path).name, signer,
                                    tr("citizen_guard.state_trusted")])
            item.setToolTip(0, entry.path)
            item.setData(0, Qt.ItemDataRole.UserRole, ("trusted", entry.path))
            self.tree.addTopLevelItem(item)
        if not trusted:
            self.tree.addTopLevelItem(QTreeWidgetItem([tr("citizen_guard.none_trusted")]))
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if picked_key and item.data(0, Qt.ItemDataRole.UserRole) == picked:
                item.setSelected(True)
        for column in range(3):
            self.tree.resizeColumnToContents(column)
        self._sync_buttons()

    def _picked(self) -> Optional[tuple]:
        items = self.tree.selectedItems()
        return items[0].data(0, Qt.ItemDataRole.UserRole) if items else None

    def _seen(self):
        picked = self._picked()
        if not picked or picked[0] != "seen":
            return None
        return self.guard.programs.get(picked[1])

    def _sync_buttons(self) -> None:
        picked = self._picked()
        seen = self._seen()
        from src.utils.win_connections import is_game_file
        local = seen is not None and bool(seen.program.path)
        self.show_btn.setEnabled(local or bool(picked and picked[0] == "trusted"))
        self.close_btn.setEnabled(local and seen.known is None
                                  and not is_game_file(seen.program.path))
        self.trust_btn.setEnabled(local and seen.known is None and not seen.trusted)
        self.forget_btn.setEnabled(bool(picked and picked[0] == "trusted")
                                   or (seen is not None and seen.trusted))

    def _show_file(self) -> None:
        picked = self._picked()
        seen = self._seen()
        path = seen.program.path if seen is not None else (picked[1] if picked else "")
        if path:
            open_path(Path(path))

    def _close_program(self) -> None:
        seen = self._seen()
        if seen is None:
            return
        answer = QMessageBox.question(self, tr("citizen_guard.close_program"),
                                      tr("citizen_guard.close_program_ask", program=seen.name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not self.guard.close_program(seen):
            QMessageBox.warning(self, tr("citizen_guard.close_program"),
                                tr("citizen_guard.close_program_refused", program=seen.name))

    def _trust(self) -> None:
        seen = self._seen()
        if seen is not None:
            self.guard.trust(seen)

    def _forget(self) -> None:
        picked = self._picked()
        seen = self._seen()
        path = seen.program.path if seen is not None else (picked[1] if picked else "")
        if path:
            self.guard.forget(path)

    def _cut_off(self) -> None:
        QMessageBox.information(self, tr("citizen_guard.cut_off"), tr("citizen_guard.cut_off_body"))

    def done(self, result: int) -> None:  # noqa: A003 (Qt's name)
        try:
            self.guard.changed.disconnect(self.fill)
        except TypeError:
            pass
        super().done(result)


# -- Incidents ---------------------------------------------------------------------


class IncidentsDialog(QDialog):
    """The saved incidents, newest first, with the report of the one picked."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("citizen_guard.incidents_title"))
        self.resize(780, 520)
        layout = QVBoxLayout(self)
        note = _line(tr("citizen_guard.incidents_note"))
        note.setStyleSheet(f"color: {WARNING_COLOR};")
        layout.addWidget(note)
        middle = QHBoxLayout()
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show)
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.play_btn = QPushButton(tr("citizen_guard.play_clip"))
        self.play_btn.clicked.connect(self._play)
        self.delete_btn = QPushButton(tr("citizen_guard.delete"))
        self.delete_btn.clicked.connect(self._delete)
        row.addWidget(self.play_btn)
        row.addWidget(self.delete_btn)
        left.addLayout(row)
        middle.addLayout(left, 2)
        right = QVBoxLayout()
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        right.addWidget(self.report, 1)
        row = QHBoxLayout()
        self.files_btn = QPushButton(tr("citizen_guard.show_files"))
        self.files_btn.clicked.connect(self._files)
        self.copy_btn = QPushButton(tr("citizen_guard.copy_report"))
        self.copy_btn.clicked.connect(self._copy)
        self.support_btn = QPushButton(tr("citizen_guard.open_support"))
        self.support_btn.setToolTip(tr("citizen_guard.open_support_hint"))
        self.support_btn.clicked.connect(lambda: webbrowser.open(incidents.SUPPORT_URL))
        for button in (self.files_btn, self.copy_btn, self.support_btn):
            row.addWidget(button)
        row.addStretch()
        right.addLayout(row)
        middle.addLayout(right, 3)
        layout.addLayout(middle, 1)
        done = QPushButton(tr("citizen_guard.close"))
        done.clicked.connect(self.accept)
        _buttons(layout, done)
        self.fill()

    def fill(self) -> None:
        self._incidents = incidents.list_incidents(AppSettings.get_incidents_dir())
        self.list.clear()
        for incident in self._incidents:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(incident.when))
            item = QListWidgetItem(f"{stamp}  {incident.title}")
            if incident.clip is not None:
                item.setToolTip(tr("citizen_guard.has_clip"))
            self.list.addItem(item)
        if not self._incidents:
            self.list.addItem(tr("citizen_guard.no_incidents"))
            self.list.item(0).setFlags(Qt.ItemFlag.NoItemFlags)
        self.list.setCurrentRow(0 if self._incidents else -1)
        self._show(self.list.currentRow())

    def _current(self) -> Optional[incidents.Incident]:
        row = self.list.currentRow()
        return self._incidents[row] if 0 <= row < len(self._incidents) else None

    def _show(self, _row: int) -> None:
        incident = self._current()
        text = ""
        if incident is not None:
            try:
                text = incident.report.read_text(encoding="utf-8")
            except OSError:
                text = tr("citizen_guard.report_unreadable")
        self.report.setPlainText(text)
        for button in (self.files_btn, self.copy_btn, self.delete_btn):
            button.setEnabled(incident is not None)
        self.play_btn.setEnabled(incident is not None and incident.clip is not None)

    def _play(self) -> None:
        incident = self._current()
        if incident is not None and incident.clip is not None:
            if hasattr(os, "startfile"):
                os.startfile(str(incident.clip))  # noqa: S606 (the player's own file)
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(incident.clip)))

    def _files(self) -> None:
        incident = self._current()
        if incident is not None:
            open_path(incident.folder)

    def _copy(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.report.toPlainText())
        self.copy_btn.setText(tr("citizen_guard.copied"))
        QTimer.singleShot(1500, self._copy_back)

    def _copy_back(self) -> None:
        self.copy_btn.setText(tr("citizen_guard.copy_report"))

    def _delete(self) -> None:
        incident = self._current()
        if incident is None:
            return
        answer = QMessageBox.question(self, tr("citizen_guard.delete"),
                                      tr("citizen_guard.delete_ask", incident=incident.title))
        if answer == QMessageBox.StandardButton.Yes:
            incidents.delete(incident.folder)
            self.fill()


# -- the alert over the game -------------------------------------------------------

ALERT_SHOW_MS = 12000
PULSE_MS = 1100
FRAME_MS = 40
WIDTH_FRACTION = 0.24
SMALLEST_WIDTH = 380
TOP_FRACTION = 0.26
GLOW = 24
PAD = 14
PANEL_ALPHA = 205


class GuardAlert(QWidget):
    """A pop-up over the game that shows only: it takes no click or focus.
    Amber for a program, red and pulsing for an event or a change. It goes
    after ``ALERT_SHOW_MS``."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.look = "amber"
        self.title = ""
        self.lines: list = []
        self._clock = QElapsedTimer()
        self._clock.start()
        self._frames = QTimer(self)
        self._frames.setInterval(FRAME_MS)
        self._frames.timeout.connect(self.update)
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(self.close_alert)

    @property
    def color(self) -> QColor:
        return QColor(RED_COLOR if self.look == "red" else AMBER_COLOR)

    def show_alert(self, look: str, title: str, lines: list, screen=None) -> None:
        self.look, self.title, self.lines = look, title, list(lines)
        self._place(screen)
        self.show()
        self.raise_()
        if look == "red":
            self._frames.start()
        else:
            self._frames.stop()
        self._hide.start(ALERT_SHOW_MS)
        self.update()

    def close_alert(self) -> None:
        self._frames.stop()
        self._hide.stop()
        self.hide()

    def _fonts(self) -> tuple:
        base = QFont(self.font())
        base.setPointSizeF(max(10.0, base.pointSizeF() * 1.15))
        heading = QFont(base)
        heading.setBold(True)
        heading.setPointSizeF(base.pointSizeF() * 1.2)
        return heading, base

    def _text_height(self, width: float) -> float:
        heading, base = self._fonts()
        height = QFontMetricsF(heading).boundingRect(
            QRectF(0, 0, width, 1000), Qt.TextFlag.TextWordWrap, self.title).height()
        metrics = QFontMetricsF(base)
        for line in self.lines:
            height += 6 + metrics.boundingRect(QRectF(0, 0, width, 1000),
                                               Qt.TextFlag.TextWordWrap, line).height()
        return height

    def _place(self, screen) -> None:
        screen = screen or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.geometry()
        panel = max(SMALLEST_WIDTH, int(area.width() * WIDTH_FRACTION))
        width = panel + 2 * GLOW
        height = int(self._text_height(panel - 2 * PAD)) + 2 * PAD + 2 * GLOW
        self.setGeometry(area.x() + (area.width() - width) // 2,
                         area.y() + int(area.height() * TOP_FRACTION) - GLOW, width, height)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QRectF(self.rect()).adjusted(GLOW, GLOW, -GLOW, -GLOW)
        color = self.color
        strength = 1.0
        if self.look == "red":
            strength = 0.5 + 0.5 * math.sin(self._clock.elapsed() / PULSE_MS * 2 * math.pi)
        for step in range(GLOW, 0, -4):
            glow = QColor(color)
            glow.setAlpha(int(70 * strength * (1 - step / GLOW)))
            path = QPainterPath()
            path.addRoundedRect(panel.adjusted(-step, -step, step, step), 10 + step, 10 + step)
            painter.fillPath(path, glow)
        path = QPainterPath()
        path.addRoundedRect(panel, 10, 10)
        painter.fillPath(path, QColor(10, 14, 22, PANEL_ALPHA))
        painter.setPen(QPen(color, 2))
        painter.drawPath(path)
        heading, base = self._fonts()
        text = panel.adjusted(PAD, PAD, -PAD, -PAD)
        painter.setFont(heading)
        painter.setPen(color)
        drawn = painter.boundingRect(text, Qt.TextFlag.TextWordWrap, self.title)
        painter.drawText(text, Qt.TextFlag.TextWordWrap, self.title)
        top = text.top() + drawn.height()
        painter.setFont(base)
        for index, line in enumerate(self.lines):
            painter.setPen(QColor("#B8C2CC") if index == len(self.lines) - 1 else QColor("#F0F4F8"))
            box = QRectF(text.left(), top + 6, text.width(), 1000)
            drawn = painter.boundingRect(box, Qt.TextFlag.TextWordWrap, line)
            painter.drawText(box, Qt.TextFlag.TextWordWrap, line)
            top += 6 + drawn.height()


__all__ = ["ChangeDialog", "GuardAlert", "IncidentsDialog", "ProgramsDialog",
           "UnderstandDialog", "ensure_understood", "open_path", "tell_unchanged", "cg", "QWidget"]
