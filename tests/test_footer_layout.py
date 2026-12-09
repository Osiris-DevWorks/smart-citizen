"""The footer's layout: Osiris DevWorks and Discord on the left, the PayPal
button at the footer's centre, Karolinger Guides and the subreddit at the
right end."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.utils.settings import AppSettings  # noqa: E402
from tests.gui_window import build_main_window, retire_main_window  # noqa: E402

pytestmark = [pytest.mark.unit]

WIDE = (1400, 700)


@pytest.fixture(scope="module")
def window(qapp, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("footer_layout")
    with pytest.MonkeyPatch.context() as patch:
        win = build_main_window(tmp, patch, AppSettings.UI_MODE_ADVANCED)
        win.show()
        for _ in range(8):
            qapp.processEvents()
        # Advanced mode opens maximized, which on a small test screen is
        # narrower than WIDE.
        win.showNormal()
        win.resize(*WIDE)
        for _ in range(8):
            qapp.processEvents()
        yield win
        retire_main_window(win)


def _x_range(window, widget):
    left = widget.mapTo(window, widget.rect().topLeft()).x()
    return left, left + widget.width()


def test_paypal_is_centred(window):
    left, right = _x_range(window, window.paypal_button)
    assert abs((left + right) // 2 - window.width() // 2) <= 2


def test_guides_and_subreddit_sit_at_the_right_end(window):
    _, guides_right = _x_range(window, window.karolinger_label)
    sub_left, sub_right = _x_range(window, window.subreddit_link)
    _, paypal_right = _x_range(window, window.paypal_button)
    assert guides_right < sub_left
    assert window.width() - sub_right <= 20
    assert window.subreddit_link.text.isVisible()
    assert _x_range(window, window.karolinger_label)[0] > paypal_right


def test_osiris_and_discord_stay_on_the_left(window):
    _, discord_right = _x_range(window, window.feedback_label)
    paypal_left, _ = _x_range(window, window.paypal_button)
    assert _x_range(window, window.osiris_button)[0] <= 20
    assert discord_right < paypal_left
