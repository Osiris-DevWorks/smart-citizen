"""The What's New dialog: shown once per version, from the bundled notes."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from src.gui import main_window
from src.gui.main_window import MainWindow
from src.utils import release_notes
from src.utils.release_notes import bundled_release_notes
from src.utils import version
from src.utils.settings import AppSettings

NOTES = (
    "# Smart Citizen 9.9.9\n"
    "\n"
    "> If Windows blocks the installer: ...\n"
    "\n"
    "**Download:** latest release.\n"
    "\n"
    "## Highlights\n"
    "\n"
    "- Something new.\n"
    "\n"
    "## Fixes\n"
    "\n"
    "- Something fixed.\n"
)


@pytest.fixture
def notes_dir(tmp_path, monkeypatch):
    """Point the bundled-docs lookup at tmp_path/docs."""
    docs = tmp_path / "docs"
    docs.mkdir()
    monkeypatch.setattr(
        release_notes, "get_resource_path", lambda rel: str(tmp_path / rel)
    )
    return docs


class TestBundledReleaseNotes:
    def test_starts_at_the_first_section(self, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
        text = bundled_release_notes("9.9.9")
        assert text.startswith("## Highlights")
        assert "Download" not in text and "Windows blocks" not in text
        assert text.endswith("- Something fixed.")

    def test_a_banner_above_the_first_section_is_kept(self, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(
            "# Title\n\n**Download:** here.\n\n![Banner](https://x/b.png)\n\n"
            "## Highlights\n\n- One.\n",
            encoding="utf-8",
        )
        text = bundled_release_notes("9.9.9")
        assert text.startswith("![Banner](https://x/b.png)\n\n## Highlights")
        assert "Download" not in text

    def test_notes_without_a_section_are_kept_whole(self, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(
            "﻿Just a line.\n", encoding="utf-8"
        )
        assert bundled_release_notes("9.9.9") == "Just a line."

    def test_missing_notes_read_as_empty(self, notes_dir):
        assert bundled_release_notes("9.9.9") == ""

    def test_the_release_workflow_file_name(self):
        assert (
            release_notes.release_notes_path("3.0.1")
            .as_posix()
            .endswith("docs/3.0.1-RELEASE-NOTES.md")
        )


class TestShownOncePerVersion:
    @pytest.fixture
    def shown(self, tmp_profile, notes_dir, monkeypatch):
        """Run the real _maybe_show_whats_new on a stub window, with the
        dialog replaced by a recorder; returns the list of versions shown."""

        class Calls(list):
            pass

        calls = Calls()

        class FakeDialog:
            def __init__(self, parent, version, notes_html, banner=None):
                calls.append((version, notes_html))

            def exec(self):
                return 0

        monkeypatch.setattr(main_window, "WhatsNewDialog", FakeDialog)
        calls.version = "9.9.9"
        monkeypatch.setattr(version, "get_version", lambda: calls.version)
        stub = SimpleNamespace(markdown_to_html=lambda md: f"<html>{md}</html>")
        stub.show_whats_new = lambda: MainWindow.show_whats_new(stub)
        calls.run = lambda: MainWindow._maybe_show_whats_new(stub)
        return calls

    def test_fresh_install_shows_and_records(self, shown, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
        shown.run()
        assert len(shown) == 1
        version, html = shown[0]
        assert version == "9.9.9" and html.startswith("<html>## Highlights")
        assert AppSettings.get_whats_new_seen_version() == "9.9.9"

    def test_second_launch_shows_nothing(self, shown, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
        shown.run()
        shown.run()
        assert len(shown) == 1

    def test_update_from_an_older_version_shows(self, shown, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
        AppSettings.set_whats_new_seen_version("9.9.8")
        shown.run()
        assert len(shown) == 1
        assert AppSettings.get_whats_new_seen_version() == "9.9.9"

    def test_release_candidate_shows_its_releases_notes(self, shown, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
        shown.version = "9.9.9-rc1"
        shown.run()
        assert len(shown) == 1 and shown[0][0] == "9.9.9"
        assert AppSettings.get_whats_new_seen_version() == "9.9.9"

    def test_next_rc_and_final_build_show_nothing_again(self, shown, notes_dir):
        (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
        for build in ("9.9.9-rc1", "9.9.9-rc2", "9.9.9"):
            shown.version = build
            shown.run()
        assert len(shown) == 1

    def test_no_bundled_notes_shows_and_records_nothing(self, shown):
        shown.run()
        assert shown == []
        assert AppSettings.get_whats_new_seen_version() == ""


def test_seen_version_is_per_install_state():
    assert (
        AppSettings.WHATS_NEW_SEEN_VERSION in AppSettings.PROFILE_DEFAULT_EXCLUDE_KEYS
    )
    assert AppSettings.is_smart_sync_local_key(AppSettings.WHATS_NEW_SEEN_VERSION)


def test_dialog_builds(qapp):
    from src.gui.whats_new_dialog import WhatsNewDialog

    dlg = WhatsNewDialog(None, version="9.9.9", notes_html="<p>hi</p>")
    assert dlg.windowTitle() == "What's New"
    assert dlg.heading.text() == "What's New in Smart Citizen 9.9.9"
    dlg.deleteLater()


def test_the_banner_spans_the_dialog_above_the_line(qapp):
    from src.gui.whats_new_dialog import WhatsNewDialog
    from src.utils.resource_path import get_resource_path

    banner = Path(get_resource_path("assets/screenshots/4.1.0/holiday-banner.png"))
    dlg = WhatsNewDialog(None, version="9.9.9", notes_html="<p>hi</p>", banner=banner)
    dlg.resize(560, 600)
    dlg.show()
    qapp.processEvents()
    assert dlg.banner is not None
    assert dlg.banner.width() == dlg.width()
    assert dlg.banner.height() == round(dlg.width() / 3) + 4
    dlg.close()     # deleteLater alone left it open, a modal box over the tests after it
    dlg.deleteLater()


def test_no_banner_without_a_picture(qapp):
    from src.gui.whats_new_dialog import WhatsNewDialog

    dlg = WhatsNewDialog(None, version="9.9.9", notes_html="<p>hi</p>")
    assert dlg.banner is None
    dlg.deleteLater()


def test_split_banner_takes_the_opening_picture(notes_dir):
    picture = notes_dir.parent / "assets" / "b.png"
    picture.parent.mkdir()
    picture.write_bytes(b"x")
    notes = f"![Banner]({release_notes.NOTES_IMAGE_BASE}assets/b.png)\n\n## Highlights\n"
    banner, rest = release_notes.split_banner(notes)
    assert banner == picture and rest == "## Highlights\n"
    assert release_notes.split_banner("## Highlights\n") == (None, "## Highlights\n")
    missing = f"![Banner]({release_notes.NOTES_IMAGE_BASE}assets/gone.png)\n\n## H\n"
    assert release_notes.split_banner(missing) == (None, missing)


def test_close_sits_beside_the_heading_and_closes(qapp):
    """A Close button right of the heading (no X of its own: the window
    frame has one), and Esc closes too."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QToolButton
    from src.gui.whats_new_dialog import WhatsNewDialog

    dlg = WhatsNewDialog(None, version="9.9.9", notes_html="<p>hi</p>")
    assert not dlg.findChildren(QToolButton)
    assert dlg.close_button.text() == "Close"
    dlg.resize(560, 520)
    dlg.show()
    qapp.processEvents()
    assert dlg.close_button.x() > dlg.heading.x() + dlg.heading.width() - 1
    dlg.close_button.click()
    assert not dlg.isVisible() and dlg.result() == dlg.DialogCode.Accepted
    dlg.show()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    assert not dlg.isVisible()
    dlg.deleteLater()


def test_support_button_opens_the_donation_page(qapp, monkeypatch):
    from src.gui import whats_new_dialog

    opened = []
    monkeypatch.setattr(whats_new_dialog.QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toString()))
    dlg = whats_new_dialog.WhatsNewDialog(None, version="9.9.9", notes_html="")
    assert dlg.support_button.text() == "Support Smart Citizen"
    assert "running costs" in dlg.support_text.text()
    assert "Osiris &amp; the ODW team" in dlg.support_text.text()
    dlg.support_button.click()
    assert opened == [whats_new_dialog.DONATION_URL]
    dlg.deleteLater()


def test_support_text_is_escaped(qapp, monkeypatch):
    """A translation with < or & cannot break the label's rich text."""
    from src.gui import whats_new_dialog

    monkeypatch.setattr(whats_new_dialog, "tr", lambda key, **kw: "<b>&")
    dlg = whats_new_dialog.WhatsNewDialog(None, version="9.9.9", notes_html="")
    assert "<b>&" not in dlg.support_text.text()
    assert "&lt;b&gt;&amp;" in dlg.support_text.text()
    dlg.deleteLater()


def test_footer_and_dialog_share_one_donation_link():
    from pathlib import Path
    from src.gui.whats_new_dialog import DONATION_URL

    root = Path(__file__).resolve().parent.parent
    for path in (root / "src").rglob("*.py"):
        if path.name != "whats_new_dialog.py":
            assert DONATION_URL not in path.read_text(encoding="utf-8"), path


def test_more_menu_reopens_whats_new(tmp_profile, notes_dir, monkeypatch):
    """More > What's New shows the notes again and records nothing."""
    shown = []

    class FakeDialog:
        def __init__(self, parent, version, notes_html, banner=None):
            shown.append(version)

        def exec(self):
            return 0

    monkeypatch.setattr(main_window, "WhatsNewDialog", FakeDialog)
    monkeypatch.setattr(version, "get_version", lambda: "9.9.9")
    (notes_dir / "9.9.9-RELEASE-NOTES.md").write_text(NOTES, encoding="utf-8")
    stub = SimpleNamespace(markdown_to_html=lambda md: md)
    AppSettings.set_whats_new_seen_version("9.9.9")
    assert MainWindow.show_whats_new(stub) is True
    assert MainWindow.show_whats_new(stub) is True
    assert shown == ["9.9.9", "9.9.9"]
    (notes_dir / "9.9.9-RELEASE-NOTES.md").unlink()
    assert MainWindow.show_whats_new(stub) is False


def test_pictures_point_at_their_bundled_copies_or_are_left_out(tmp_path, monkeypatch):
    """The release body shows the notes' pictures from main; the dialog reads
    the copies the build bundled, and leaves out one it has none of."""
    monkeypatch.setattr(release_notes, "get_resource_path", lambda rel: str(tmp_path / rel))
    shots = tmp_path / "assets" / "screenshots" / "9.9.9"
    shots.mkdir(parents=True)
    (shots / "here.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + bytes(8) + (400).to_bytes(4, "big") + (800).to_bytes(4, "big"))
    base = release_notes.NOTES_IMAGE_BASE
    notes = (f"- One.\n\n![Here]({base}assets/screenshots/9.9.9/here.png)\n\n"
             f"![Gone]({base}assets/screenshots/9.9.9/gone.png)\n\n"
             "![Other](https://example.com/x.png)\n")
    local = release_notes.local_images(notes)
    # A tall picture is drawn no taller than PICTURE_MAX_HEIGHT.
    assert (f'<img src="{(shots / "here.png").as_uri()}" alt="Here" width="200">') in local
    assert "Gone" not in local and base not in local
    assert "![Other](https://example.com/x.png)" in local  # not one of ours: untouched


def test_the_real_notes_pictures_are_all_in_the_repo():
    """Every picture the shipped notes name from main is in assets, so the
    release body and the dialog both find it once the release merges."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for notes in (root / "docs").glob("*-RELEASE-NOTES.md"):
        for rel in re.findall(re.escape(release_notes.NOTES_IMAGE_BASE) + r"([^)\s]+)",
                              notes.read_text(encoding="utf-8")):
            assert (root / rel).is_file(), f"{notes.name} names a missing picture: {rel}"


def test_the_sign_off_emojis_are_not_in_italics():
    from src.gui.whats_new_dialog import _signature_html

    html = _signature_html("\u2014 Osiris & the ODW team \U0001fae1\u2764\ufe0f")
    italic, plain = html.split("</span>", 1)
    assert "font-style: italic" in italic and "Osiris &amp; the ODW team" in italic
    assert "\U0001fae1" not in italic and "\U0001fae1\u2764\ufe0f" in plain
    assert "font-style" not in plain
    assert "<span" in _signature_html("plain") and "</span><span" not in _signature_html("plain")
