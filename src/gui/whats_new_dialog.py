"""What's New dialog, shown once after an install or an update.

The caller renders the notes to HTML (``MainWindow.markdown_to_html``, which
supplies palette colours), as for ``UpdateDialog``.

The title and its X sit in a band above the notes, with the release's banner
under them when the notes open with one, and a gold band below the notes asks
for a donation; only the notes scroll (4.1.0).
"""

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.gui.subreddit_link import FOOTER_GOLD
from src.gui.theme import get_title_color
from src.utils.i18n import tr

# The PayPal page the footer's donation button opens too.
DONATION_URL = "https://www.paypal.com/ncp/payment/YAWXHMGZH8T76"

# The support text: light gold on a dark theme, dark gold on a light one.
_SUPPORT_TEXT_ON_DARK = "#E6D3A8"
_SUPPORT_TEXT_ON_LIGHT = "#6E5828"
_BUTTON_HOVER = "#C9AD72"
_BUTTON_TEXT = "#14110A"


class BannerPicture(QLabel):
    """The release's banner, as wide as the band, its shape kept."""

    def __init__(self, pixmap: QPixmap, parent=None):
        super().__init__(parent)
        self._pixmap = pixmap
        self.setMinimumWidth(1)
        self.setStyleSheet("background: transparent;")

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return max(1, round(width * self._pixmap.height() / self._pixmap.width()))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        ratio = self.devicePixelRatioF()
        shown = self._pixmap.scaledToWidth(
            max(1, round(self.width() * ratio)),
            Qt.TransformationMode.SmoothTransformation,
        )
        shown.setDevicePixelRatio(ratio)
        self.setPixmap(shown)


class WhatsNewDialog(QDialog):
    def __init__(self, parent, version: str, notes_html: str,
                 banner: Optional[Path] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialogs.whats_new_title"))
        self.setModal(True)
        self.resize(560, 520)

        palette = self.palette()
        title_color = get_title_color()
        band = palette.color(QPalette.ColorRole.AlternateBase).name()
        dark = palette.color(QPalette.ColorRole.Window).lightness() < 128

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Title band: heading, the installed line, and the X.
        head = QFrame(self)
        head.setObjectName("whatsNewHead")
        head.setStyleSheet(
            f"QFrame#whatsNewHead {{ background: {band}; border: none;"
            f" border-bottom: 1px solid {title_color}; }}"
        )
        head_column = QVBoxLayout(head)
        head_column.setContentsMargins(0, 0, 0, 1)
        head_column.setSpacing(0)
        head_row = QHBoxLayout()
        head_row.setContentsMargins(16, 12, 12, 12)
        head_column.addLayout(head_row)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.heading = QLabel(tr("dialogs.whats_new_heading", version=version))
        self.heading.setStyleSheet(
            f"color: {title_color}; font-size: 18px; font-weight: bold;"
            " background: transparent;"
        )
        self.heading.setWordWrap(True)
        words.addWidget(self.heading)
        headline = QLabel(tr("dialogs.whats_new_body", version=version))
        headline.setWordWrap(True)
        headline.setStyleSheet("background: transparent;")
        words.addWidget(headline)
        head_row.addLayout(words, 1)
        self.close_button = QToolButton(head)
        self.close_button.setText("\u2715")
        self.close_button.setToolTip(tr("dialogs.whats_new_close"))
        self.close_button.setAccessibleName(tr("dialogs.whats_new_close"))
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setStyleSheet(
            "QToolButton { color: #9AA4B2; font-size: 18px; border: none;"
            " background: transparent; padding: 2px 6px; }"
            f" QToolButton:hover {{ color: {title_color}; }}"
        )
        self.close_button.clicked.connect(self.accept)
        head_row.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        # The release's banner, edge to edge between two lines like the band's.
        self.banner = None
        picture = QPixmap(str(banner)) if banner else QPixmap()
        if not picture.isNull():
            line = QFrame(head)
            line.setObjectName("whatsNewBannerLine")
            line.setFixedHeight(1)
            line.setStyleSheet(
                f"QFrame#whatsNewBannerLine {{ background: {title_color}; border: none; }}"
            )
            head_column.addWidget(line)
            # The same 1 px gap as between the banner and the band's line.
            head_column.addSpacing(1)
            self.banner = BannerPicture(picture, head)
            head_column.addWidget(self.banner)
        layout.addWidget(head)

        # The notes, the only part that scrolls.
        body = QWidget(self)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 12, 12, 12)
        notes = QTextBrowser(body)
        notes.setHtml(notes_html)
        notes.setOpenExternalLinks(True)
        body_layout.addWidget(notes)
        layout.addWidget(body, stretch=1)

        # Support band, in the footer's Osiris gold.
        foot = QFrame(self)
        foot.setObjectName("whatsNewSupport")
        foot.setStyleSheet(
            "QFrame#whatsNewSupport { background: rgba(180, 152, 95, 0.16);"
            f" border: none; border-top: 2px solid {FOOTER_GOLD}; }}"
        )
        foot_row = QHBoxLayout(foot)
        foot_row.setContentsMargins(16, 10, 12, 10)
        text_color = _SUPPORT_TEXT_ON_DARK if dark else _SUPPORT_TEXT_ON_LIGHT
        self.support_text = QLabel(
            f"{_escape(tr('dialogs.whats_new_support_body'))}<br>"
            '<span style="font-weight: normal; font-style: italic;">'
            f"{_escape(tr('dialogs.whats_new_support_signature'))}</span>"
        )
        self.support_text.setTextFormat(Qt.TextFormat.RichText)
        self.support_text.setWordWrap(True)
        self.support_text.setStyleSheet(
            f"color: {text_color}; font-weight: bold; background: transparent;"
        )
        foot_row.addWidget(self.support_text, 1)
        self.support_button = QPushButton(tr("dialogs.whats_new_support_button"))
        self.support_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.support_button.setAutoDefault(False)
        self.support_button.setStyleSheet(
            f"QPushButton {{ background: {FOOTER_GOLD}; color: {_BUTTON_TEXT};"
            " font-weight: bold; border: none; border-radius: 4px;"
            " padding: 7px 14px; }"
            f" QPushButton:hover {{ background: {_BUTTON_HOVER}; }}"
        )
        self.support_button.clicked.connect(open_donation_page)
        foot_row.addWidget(self.support_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(foot)


def open_donation_page() -> None:
    """Open the donation page in the browser."""
    QDesktopServices.openUrl(QUrl(DONATION_URL))


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
