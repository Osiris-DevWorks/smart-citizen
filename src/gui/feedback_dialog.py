"""Send Feedback (4.1.0): a bug report or an idea, posted to the Smart Citizen
feedback channel on Discord, with no account needed.

Opened by the toolbar's Feedback button and the Simple page's. The sending is
``src/utils/feedback.py``, run off the GUI thread by ``FeedbackSendWorker``.
A build with no webhook (a run from source) offers the channel in the browser
instead.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from src.gui.theme import get_button_color, get_button_text_color
from src.utils import feedback as fb
from src.utils.i18n import tr
from src.utils.settings import AppSettings

CONTACT_MAX = 64


class FeedbackDialog(QDialog):
    """*details* are the app details shown and sent while their box is ticked;
    *log_text* gives the session's log when Attach my log is ticked."""

    def __init__(self, parent, details: dict, log_text: Callable[[], str]):
        super().__init__(parent)
        self._details = details
        self._log_text = log_text
        self._worker = None
        self.setWindowTitle(tr("feedback.title"))
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(tr("feedback.intro"))
        intro.setWordWrap(True)
        layout.addWidget(intro)

        kinds = QHBoxLayout()
        self.bug_radio = QRadioButton(tr("feedback.kind_bug"))
        self.idea_radio = QRadioButton(tr("feedback.kind_idea"))
        self.bug_radio.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.bug_radio)
        group.addButton(self.idea_radio)
        kinds.addWidget(self.bug_radio)
        kinds.addWidget(self.idea_radio)
        kinds.addStretch()
        layout.addLayout(kinds)

        layout.addWidget(QLabel(tr("feedback.summary_label")))
        self.summary_edit = QLineEdit()
        self.summary_edit.setMaxLength(fb.TITLE_MAX)
        self.summary_edit.setPlaceholderText(tr("feedback.summary_placeholder"))
        layout.addWidget(self.summary_edit)

        layout.addWidget(QLabel(tr("feedback.details_label")))
        self.details_edit = QPlainTextEdit()
        self.details_edit.setMinimumHeight(140)
        layout.addWidget(self.details_edit)

        layout.addWidget(QLabel(tr("feedback.contact_label")))
        self.contact_edit = QLineEdit()
        self.contact_edit.setMaxLength(CONTACT_MAX)
        self.contact_edit.setPlaceholderText(tr("feedback.contact_placeholder"))
        layout.addWidget(self.contact_edit)

        self.include_check = QCheckBox(tr("feedback.include_details"))
        self.include_check.setChecked(True)
        self.include_check.setToolTip(
            "\n".join(f"{k}: {v}" for k, v in details.items()))
        layout.addWidget(self.include_check)

        self.log_check = QCheckBox(tr("feedback.attach_log"))
        self.log_check.setToolTip(tr("feedback.attach_log_tip"))
        layout.addWidget(self.log_check)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel_btn = QPushButton(tr("feedback.cancel_btn"))
        self.cancel_btn.clicked.connect(self.reject)
        self.send_btn = QPushButton(tr("feedback.send_btn"))
        self.send_btn.setStyleSheet(
            f"background-color: {get_button_color('apply')}; "
            f"color: {get_button_text_color()}; font-weight: bold; padding: 6px 18px;")
        self.send_btn.setDefault(True)
        self.send_btn.clicked.connect(self._send)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.send_btn)
        layout.addLayout(buttons)

        self.bug_radio.toggled.connect(self._sync)
        self.summary_edit.textChanged.connect(self._sync)
        self._sync()

    def kind(self) -> str:
        return fb.KIND_BUG if self.bug_radio.isChecked() else fb.KIND_IDEA

    def _sync(self, *_args) -> None:
        bug = self.bug_radio.isChecked()
        self.details_edit.setPlaceholderText(
            tr("feedback.details_placeholder_bug" if bug
               else "feedback.details_placeholder_idea"))
        # A log helps with a bug; an idea rarely needs one.
        self.log_check.setChecked(bug)
        self.send_btn.setEnabled(
            self._worker is None and bool(self.summary_edit.text().strip()))

    def feedback(self) -> fb.Feedback:
        """What Send posts, from the boxes as they are now."""
        details = dict(self._details) if self.include_check.isChecked() else {}
        contact = self.contact_edit.text().strip()
        if contact:
            details = {tr("feedback.contact_field"): contact, **details}
        return fb.Feedback(
            kind=self.kind(),
            title=self.summary_edit.text(),
            details=self.details_edit.toPlainText(),
            app_details=details,
            log_text=self._log_text() if self.log_check.isChecked() else None,
        )

    def _send(self) -> None:
        url = fb.webhook_url()
        if url is None:
            if QMessageBox.question(
                    self, tr("feedback.title"), tr("feedback.no_webhook_body")
            ) == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl(fb.FEEDBACK_CHANNEL_URL))
            return
        wait = fb.seconds_until_next_send(AppSettings.get_feedback_sent_at())
        if wait:
            QMessageBox.information(
                self, tr("feedback.title"), _wait_text(wait))
            return
        from src.gui.workers import FeedbackSendWorker
        self._worker = FeedbackSendWorker(self.feedback(), url)
        self._worker.finished.connect(self._sent)
        self.send_btn.setText(tr("feedback.sending"))
        self._sync()
        self._worker.start()

    def _sent(self, error: str) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.quit()
            worker.wait()
        self.send_btn.setText(tr("feedback.send_btn"))
        self._sync()
        if not error:
            AppSettings.set_feedback_sent_at(
                fb.recent_sends(AppSettings.get_feedback_sent_at()) + [time.time()])
            QMessageBox.information(
                self, tr("feedback.sent_title"), tr("feedback.sent_body"))
            self.accept()
            return
        if QMessageBox.question(
                self, tr("feedback.title"), tr("feedback.failed_body", error=error)
        ) == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl(fb.FEEDBACK_CHANNEL_URL))

    def reject(self) -> None:
        # Closing while it sends would drop a running QThread.
        if self._worker is None:
            super().reject()

    def closeEvent(self, event) -> None:
        if self._worker is not None:
            event.ignore()
            return
        super().closeEvent(event)


def _wait_text(seconds: int) -> str:
    """A wait under two minutes in seconds, else in hours and minutes."""
    if seconds < 120:
        return tr("feedback.wait_seconds", seconds=seconds)
    hours, minutes = divmod((seconds + 59) // 60, 60)
    return tr("feedback.wait_day", hours=hours, minutes=minutes)


def open_feedback(parent, details: dict, log_text: Callable[[], str]) -> Optional[int]:
    return FeedbackDialog(parent, details, log_text).exec()
