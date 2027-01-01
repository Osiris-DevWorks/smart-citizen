"""The licence agreement pop-up (4.1.1): asked once per EULA version."""

import re
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QDialog, QMessageBox

from src.gui.eula_dialog import EulaDialog, ensure_eula_accepted
from src.utils.eula import EULA_FILE, EULA_VERSION, needs_acceptance
from src.utils.settings import AppSettings

ROOT = Path(__file__).resolve().parent.parent
LANGUAGES = sorted(
    p.name
    for p in (ROOT / "languages").iterdir()
    if p.is_dir() and p.name != "english" and (p / "LEGAL.md").exists()
)


def _sections(text):
    return re.findall(r"^## (\d+)\.", text, re.M)


def _bullets(text):
    return len(re.findall(r"^- ", text, re.M))


class FakeDialog:
    def __init__(self, result):
        self.result = result
        self.shown = 0

    def __call__(self):
        return self

    def exec(self):
        self.shown += 1
        return self.result


@pytest.fixture
def told(monkeypatch):
    """What the Decline box would have said, without showing it."""
    said = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda parent, title, text: said.append((title, text)),
    )
    return said


class TestAskedOncePerVersion:
    def test_a_new_install_has_not_accepted(self, tmp_profile):
        assert AppSettings.get_eula_accepted_version() == 0
        assert needs_acceptance(0)

    def test_accept_records_the_version(self, tmp_profile, told):
        dialog = FakeDialog(QDialog.DialogCode.Accepted)
        assert ensure_eula_accepted(dialog) is True
        assert AppSettings.get_eula_accepted_version() == EULA_VERSION
        assert not told

    def test_an_accepted_version_is_not_asked_again(self, tmp_profile):
        AppSettings.set_eula_accepted_version(EULA_VERSION)
        dialog = FakeDialog(QDialog.DialogCode.Accepted)
        assert ensure_eula_accepted(dialog) is True
        assert dialog.shown == 0

    def test_an_older_version_is_asked_again(self, tmp_profile, told):
        AppSettings.set_eula_accepted_version(EULA_VERSION - 1)
        dialog = FakeDialog(QDialog.DialogCode.Accepted)
        ensure_eula_accepted(dialog)
        assert dialog.shown == 1

    def test_decline_says_how_to_uninstall_and_records_nothing(
        self, tmp_profile, told, english_ui
    ):
        dialog = FakeDialog(QDialog.DialogCode.Rejected)
        assert ensure_eula_accepted(dialog) is False
        assert AppSettings.get_eula_accepted_version() == 0
        assert "Uninstall" in told[0][1]

    def test_a_portable_copy_is_told_to_delete_its_folder(
        self, tmp_profile, told, english_ui, monkeypatch
    ):
        monkeypatch.setattr("src.utils.build_mode.IS_PORTABLE", True)
        ensure_eula_accepted(FakeDialog(QDialog.DialogCode.Rejected))
        assert "folder" in told[0][1]

    def test_setup_writes_the_version_as_text(self, tmp_profile):
        AppSettings.settings().setValue(AppSettings.EULA_ACCEPTED_VERSION, "1")
        assert AppSettings.get_eula_accepted_version() == 1
        AppSettings.settings().setValue(AppSettings.EULA_ACCEPTED_VERSION, "x")
        assert AppSettings.get_eula_accepted_version() == 0


class TestDialog:
    def test_accept_waits_for_the_box(self, qapp, tmp_profile, english_ui):
        dialog = EulaDialog()
        assert not dialog.accept_button.isEnabled()
        dialog.agree.setChecked(True)
        assert dialog.accept_button.isEnabled()
        assert "Malicious use is not allowed" in dialog.text.toPlainText()
        dialog.deleteLater()


class TestTheAgreement:
    def test_setup_and_the_app_agree_on_the_version(self):
        iss = (ROOT / "installer.iss").read_text(encoding="utf-8")
        assert f'#define EulaVersion "{EULA_VERSION}"' in iss
        assert "LicenseFile=docs\\EULA.md" in iss

    def test_the_english_copy_is_plain_text_for_setup(self):
        text = (ROOT / "docs" / EULA_FILE).read_text(encoding="utf-8")
        assert text.isascii()
        assert "**" not in text

    def test_both_build_lists_bundle_it(self):
        assert "docs/EULA.md" in (ROOT / "SmartCitizen.spec").read_text(
            encoding="utf-8"
        )
        assert "'EULA.md'" in (ROOT / "scripts/build/build_exe.py").read_text(
            encoding="utf-8"
        )

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_every_language_has_the_same_sections(self, language):
        english = (ROOT / "docs" / EULA_FILE).read_text(encoding="utf-8")
        other = (ROOT / "languages" / language / EULA_FILE).read_text(encoding="utf-8")
        assert _sections(other) == _sections(english)
        assert _bullets(other) == _bullets(english)
        assert "github.com/Osiris-DevWorks/smart-citizen" in other
