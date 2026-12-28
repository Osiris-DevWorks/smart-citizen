"""The telemetry passphrase found in a game profile, on the Overlay tab (#775)."""
from __future__ import annotations

from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from src.gui.overlay_tab_widgets import BUTTON_WIDTH, CHECK_TEXT_INDENT
from src.gui.tab_pieces import RowButton
from src.utils.i18n import tr


class FoundPassphrase(QWidget):
    """The telemetry passphrase found in a game profile, as dots until Show is
    clicked, and as dots again once it is out of sight or another one: it is a
    key to the player's telemetry, and the tab may be on a stream."""

    def __init__(self, parent=None):
        super().__init__(parent)
        line = QHBoxLayout(self)
        line.setContentsMargins(CHECK_TEXT_INDENT, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setReadOnly(True)
        line.addWidget(self.edit, 1)
        self.button = RowButton(BUTTON_WIDTH)
        self.button.clicked.connect(lambda: self._reveal(not self.is_revealed()))
        line.addWidget(self.button)
        self._reveal(False)

    def is_revealed(self) -> bool:
        return self.edit.echoMode() == QLineEdit.EchoMode.Normal

    def set_passphrase(self, passphrase: str) -> None:
        """Show *passphrase*, or nothing at all for ""."""
        if passphrase != self.edit.text():
            self._reveal(False)                   # Show was for the one before
            self.edit.setText(passphrase)
            self.edit.setCursorPosition(0)        # a long one from its start
        self.setVisible(bool(passphrase))

    def _reveal(self, on: bool) -> None:
        self.edit.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        self._show_button_text()

    def _show_button_text(self) -> None:
        self.button.setText(tr("overlay.passphrase_hide" if self.is_revealed()
                               else "overlay.passphrase_show"))

    def retranslate_ui(self) -> None:
        self.edit.setAccessibleName(tr("overlay.passphrase_placeholder"))
        # As wide as the longer of its two texts, so that nothing moves at a click.
        widths = []
        for key in ("passphrase_show", "passphrase_hide"):
            self.button.setText(tr(f"overlay.{key}"))
            widths.append(self.button.sizeHint().width())
        self.button.setMinimumWidth(max(widths))
        self._show_button_text()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        self._reveal(False)
        super().hideEvent(event)
