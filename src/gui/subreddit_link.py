"""The footer's r/LowSodiumStarCitizen link (#637).

The community badge in the footer gold, then the subreddit's name over a
one-line tagline, all one link. The two lines of text take about 230 px, more
than a 900 px window has left once the other footer items are in, so the text
hides when the footer cannot give the block its full width and the badge
stays (its tooltip still names the sub).
"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, QUrl
from PyQt6.QtGui import QCursor, QDesktopServices, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLayout, QVBoxLayout, QWidget

SUBREDDIT_NAME = "r/LowSodiumStarCitizen"
SUBREDDIT_URL = "https://www.reddit.com/r/LowSodiumStarCitizen"
# The Osiris DevWorks logo's median gold. The subreddit badge is recoloured to
# it and the Karolinger Guides logo to the Osiris logo's own range of golds,
# so the text and both images match the Osiris logo.
FOOTER_GOLD = "#B4985F"
_BADGE_TEXT_SPACING = 6


class SubredditLink(QWidget):
    """Badge plus name and tagline. Its minimum width is the badge's alone, so
    a narrow footer shrinks it to the badge and the text hides; with room it
    gets its full width and the text shows."""

    def __init__(self, badge: QPixmap | None, tagline: str, tooltip: str, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_BADGE_TEXT_SPACING)
        # The widget's own size hints decide its width, not the layout's.
        row.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

        self.badge = QLabel()
        if badge is not None:
            self.badge.setPixmap(badge)
            row.addWidget(self.badge)

        self.text = QWidget()
        lines = QVBoxLayout(self.text)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(0)
        lines.addStretch()
        self.name_label = QLabel(SUBREDDIT_NAME)
        self.name_label.setStyleSheet(f"color: {FOOTER_GOLD}; font-size: 13px; font-weight: bold;")
        lines.addWidget(self.name_label)
        self.tagline_label = QLabel(tagline)
        self.tagline_label.setStyleSheet(f"color: {FOOTER_GOLD}; font-size: 11px;")
        lines.addWidget(self.tagline_label)
        lines.addStretch()
        row.addWidget(self.text)

        self.setToolTip(tooltip)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def _badge_width(self) -> int:
        pixmap = self.badge.pixmap()
        return self.badge.sizeHint().width() if pixmap and not pixmap.isNull() else 0

    def full_width(self) -> int:
        """The width the block needs with its text showing."""
        badge = self._badge_width()
        text = self.text.sizeHint().width()
        return badge + (_BADGE_TEXT_SPACING if badge else 0) + text

    def _height(self) -> int:
        return max(self.badge.sizeHint().height(), self.text.sizeHint().height())

    def sizeHint(self) -> QSize:
        return QSize(self.full_width(), self._height())

    def minimumSizeHint(self) -> QSize:
        # With no badge the text is all there is, so it never hides.
        badge = self._badge_width()
        return QSize(badge or self.full_width(), self._height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.text.setVisible(self.width() >= self.full_width())

    def retranslate(self, tagline: str, tooltip: str) -> None:
        self.tagline_label.setText(tagline)
        self.setToolTip(tooltip)
        self.updateGeometry()
        self.text.setVisible(self.width() >= self.full_width())

    def mousePressEvent(self, event):
        QDesktopServices.openUrl(QUrl(SUBREDDIT_URL))
