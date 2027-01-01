"""tests/real_font.py leaves nothing behind for the tests after it."""
import pytest
from PyQt6.QtGui import QFontDatabase, QFontMetrics
from PyQt6.QtWidgets import QApplication, QLabel

from src.gui import theme
from tests.real_font import real_font

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("makers", [False, True])
def test_the_tests_own_font_is_back_after_a_real_one(qapp, makers):
    def widths() -> tuple:
        return tuple(QFontMetrics(font).horizontalAdvance("Avertissement")
                     for font in (QApplication.font(), QLabel("x").font()))

    before, own = widths(), QApplication.font()
    with real_font("segoeui.ttf"):
        if makers:
            theme.load_maker_fonts()
        assert max(widths()) < min(before)              # real letters are narrower
        QFontMetrics(own).horizontalAdvance("x")        # as a widget that still has it does
    assert widths() == before and QFontDatabase.families() == []
