"""r/LowSodiumStarCitizen in the footer (#637): the badge in the footer gold,
the subreddit's name over its tagline, one link, and the text hiding when the
footer cannot give it its full width."""

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parent.parent


@pytest.fixture
def link(qapp):
    from src.gui.main_window import MainWindow
    from src.gui.subreddit_link import SubredditLink

    widget = SubredditLink(
        MainWindow._footer_pixmap("lowsodium-community.png"), "Tagline", "Tooltip"
    )
    yield widget
    widget.deleteLater()


def test_the_badge_is_gold_and_see_through():
    from PIL import Image

    image = Image.open(ROOT / "assets" / "lowsodium-community.png").convert("RGBA")
    from src.gui.subreddit_link import FOOTER_GOLD

    gold = tuple(int(FOOTER_GOLD[i:i + 2], 16) for i in (1, 3, 5))
    colours = {pixel[:3] for pixel in image.getdata() if pixel[3] == 255}
    assert colours == {gold}
    assert image.getpixel((0, 0))[3] == 0


def test_the_badge_is_scaled_to_the_footer_height(link):
    from src.gui.main_window import MainWindow

    assert link.badge.pixmap().height() == MainWindow._FOOTER_IMAGE_HEIGHT


def test_it_shows_the_name_tagline_and_tooltip(link):
    from src.gui.subreddit_link import SUBREDDIT_NAME

    assert link.name_label.text() == SUBREDDIT_NAME == "r/LowSodiumStarCitizen"
    assert link.tagline_label.text() == "Tagline"
    assert link.toolTip() == "Tooltip"
    link.retranslate("Neu", "Tipp")
    assert (link.tagline_label.text(), link.toolTip()) == ("Neu", "Tipp")


def test_a_click_opens_the_subreddit(link, monkeypatch):
    from src.gui import subreddit_link

    opened = []
    monkeypatch.setattr(
        subreddit_link.QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )
    link.mousePressEvent(None)
    assert opened == ["https://www.reddit.com/r/LowSodiumStarCitizen"]


def test_the_text_hides_when_narrow_and_comes_back(link):
    full = link.full_width()
    assert link.minimumSizeHint().width() < full
    assert link.sizeHint().width() == full
    link.show()
    link.resize(link.minimumSizeHint().width(), link.sizeHint().height())
    assert not link.text.isVisibleTo(link)
    link.resize(full, link.sizeHint().height())
    assert link.text.isVisibleTo(link)
    link.hide()


def test_with_no_badge_the_text_never_hides(qapp):
    from src.gui.subreddit_link import SubredditLink

    widget = SubredditLink(None, "Tagline", "Tooltip")
    assert widget.minimumSizeHint().width() == widget.full_width()
    widget.deleteLater()


@pytest.mark.parametrize(
    "path", sorted((ROOT / "languages").glob("*/ui.json")), ids=lambda p: p.parent.name
)
def test_every_language_has_the_strings(path):
    toolbar = json.loads(path.read_text(encoding="utf-8")).get("toolbar")
    if toolbar is None:
        pytest.skip("stub language")
    for key in ("subreddit_tooltip", "subreddit_tagline"):
        entry = toolbar[key]
        assert entry["ht"] or entry["at"]
