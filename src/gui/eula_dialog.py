"""The End User Licence Agreement pop-up (4.1.1).

``ensure_eula_accepted()`` runs in ``main()`` before the main window is
built. It shows the agreement in the selected language until the install has
accepted the current ``EULA_VERSION``. Accept is greyed out until the box is
ticked and records the version; Decline tells the player how to uninstall
and the app closes.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.gui.markdown_renderer import markdown_to_html
from src.gui.theme import get_title_color
from src.utils import build_mode
from src.utils.eula import EULA_FILE, EULA_VERSION, eula_text, needs_acceptance
from src.utils.i18n import tr
from src.utils.settings import AppSettings


def eula_html() -> str:
    """The agreement in the selected language, styled from the palette."""
    palette = QApplication.palette()
    text = eula_text(AppSettings.get_localized_doc_path(EULA_FILE))
    return markdown_to_html(
        text,
        text_color=palette.color(QPalette.ColorRole.Text).name(),
        base_color=palette.color(QPalette.ColorRole.Base).name(),
        link_color=palette.color(QPalette.ColorRole.Link).name(),
    )


class EulaDialog(QDialog):
    """Accept closes it with Accepted; Decline, Esc and the X with Rejected."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("eula.window_title"))
        self.setModal(True)
        self.resize(600, 620)

        palette = self.palette()
        title_color = get_title_color()
        band = palette.color(QPalette.ColorRole.AlternateBase).name()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        head = QFrame(self)
        head.setObjectName("eulaHead")
        head.setStyleSheet(
            f"QFrame#eulaHead {{ background: {band}; border: none;"
            f" border-bottom: 1px solid {title_color}; }}"
        )
        words = QVBoxLayout(head)
        words.setContentsMargins(16, 12, 16, 12)
        words.setSpacing(2)
        self.heading = QLabel(tr("eula.heading"), head)
        self.heading.setWordWrap(True)
        self.heading.setStyleSheet(
            f"color: {title_color}; font-size: 18px; font-weight: bold;"
            " background: transparent;"
        )
        words.addWidget(self.heading)
        intro = QLabel(tr("eula.intro"), head)
        intro.setWordWrap(True)
        intro.setStyleSheet("background: transparent;")
        words.addWidget(intro)
        layout.addWidget(head)

        body = QWidget(self)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 12, 12, 12)
        self.text = QTextBrowser(body)
        self.text.setOpenExternalLinks(True)
        self.text.setHtml(eula_html())
        body_layout.addWidget(self.text)
        layout.addWidget(body, stretch=1)

        foot = QFrame(self)
        foot.setObjectName("eulaFoot")
        foot.setStyleSheet(
            f"QFrame#eulaFoot {{ background: {band}; border: none; }}"
        )
        row = QHBoxLayout(foot)
        row.setContentsMargins(16, 10, 16, 10)
        self.agree = QCheckBox(tr("eula.agree"), foot)
        row.addWidget(self.agree, 1)
        self.decline_button = QPushButton(tr("eula.decline"), foot)
        self.decline_button.clicked.connect(self.reject)
        row.addWidget(self.decline_button)
        self.accept_button = QPushButton(tr("eula.accept"), foot)
        self.accept_button.setEnabled(False)
        self.accept_button.clicked.connect(self.accept)
        row.addWidget(self.accept_button, 0, Qt.AlignmentFlag.AlignRight)
        self.agree.toggled.connect(self.accept_button.setEnabled)
        self.agree.toggled.connect(self.accept_button.setDefault)
        layout.addWidget(foot)


def uninstall_help() -> str:
    """How to remove this copy: the portable build has no uninstaller."""
    if build_mode.IS_PORTABLE:
        return tr("eula.declined_body_portable")
    return tr("eula.declined_body")


def ensure_eula_accepted(dialog_factory=EulaDialog) -> bool:
    """Ask for the current agreement if this install has not accepted it.

    True when it is (or was already) accepted. False after Decline, once the
    player has been told how to uninstall: the caller then exits.
    """
    if not needs_acceptance(AppSettings.get_eula_accepted_version()):
        return True
    dialog = dialog_factory()
    if dialog.exec() == QDialog.DialogCode.Accepted:
        AppSettings.set_eula_accepted_version(EULA_VERSION)
        return True
    QMessageBox.information(None, tr("eula.declined_title"), uninstall_help())
    return False
