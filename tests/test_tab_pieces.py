"""The pieces an easier settings tab is made of (4.0.1, src/gui/tab_pieces.py): its
drop-downs, its text boxes, its card and its buttons, and its tooltips of long lines.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton, QToolTip, QWidget

from src.gui import tab_pieces
from src.gui.tab_pieces import (
    BUSY, BUTTON_GAP, CARD_COLORS, GOOD, IDLE, MISSING, WAITING, WARNING_COLOR, RowPicker,
    StatusCard, edge_color, shade, style_card_button, style_field, wrapped_tip,
)
from src.gui.theme import THEME_DARK, THEME_LIGHT, THEME_ODW, THEME_SCLE, _palette_for
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit]

THEMES = (THEME_SCLE, THEME_LIGHT, THEME_DARK, THEME_ODW)


# -- the tooltips --------------------------------------------------------------

def _on_a_screen(monkeypatch, width):
    """The tips as they are made for a screen *width* px wide."""
    screen = None if width is None else SimpleNamespace(
        availableGeometry=lambda: QRect(0, 0, width, 900))
    monkeypatch.setattr(tab_pieces.QGuiApplication, "primaryScreen", staticmethod(lambda: screen))


def _widths(tip) -> list:
    """How wide each line of a tip is."""
    metrics = QFontMetrics(QToolTip.font())
    return [metrics.horizontalAdvance(line) for line in tip.split("\n")]


@pytest.mark.parametrize("screen, widest", [
    (2560, 1000), (1920, 1000), (1280, 960), (1024, 768), (None, 1000)])
def test_a_tip_is_one_long_line_while_that_fits(qapp, monkeypatch, screen, widest):
    _on_a_screen(monkeypatch, screen)
    words, n = "word " * 400, 1
    while _widths(words[:5 * n - 1])[0] <= widest:
        n += 1
    fits, too_long = words[:5 * n - 6], words[:5 * n - 1]
    assert wrapped_tip(fits) == fits
    assert wrapped_tip(too_long) == fits + "\nword"
    # As many lines as it takes, each as full as it goes.
    lines = wrapped_tip(words.strip()).split("\n")
    assert len(lines) > 3 and set(lines[:-1]) == {fits} and len(lines[-1]) <= len(fits)


def test_a_tip_keeps_its_own_lines_and_says_exactly_its_text(qapp, monkeypatch):
    _on_a_screen(monkeypatch, 1920)
    for text in ("", "a < b & c", "one\n\ntwo", "{base}\\<channel>\\cache", "\U0001f680 up"):
        assert wrapped_tip(text) == text
    # Letters Qt counts as two, and a language with no spaces to break at.
    for text in ("\U0001f680 rocket " * 60, "提取完成后字符串会自动加载到表格中。" * 20):
        tip = wrapped_tip(text)
        assert "\n" in tip and max(_widths(tip)) <= 1000
        assert "".join(tip.split()) == "".join(text.split())


def test_a_tip_shows_as_wide_as_it_is_made(qapp):
    """Qt folds one wider than the screen, or rich text, into a narrow box."""
    widget = QWidget()
    widget.resize(200, 100)
    widget.show()
    widget.activateWindow()
    qapp.processEvents()                      # or becoming active closes the tip
    tip = wrapped_tip("A sentence of a tooltip that goes on for a while. " * 9)
    assert not Qt.mightBeRichText(tip)
    QToolTip.showText(widget.mapToGlobal(QPoint(5, 5)), tip, widget)
    QTest.qWait(30)
    box = next(w for w in qapp.topLevelWidgets()
               if w.metaObject().className() == "QTipLabel" and w.isVisible())
    assert 0 <= box.width() - max(_widths(tip)) < 20
    QToolTip.hideText()
    widget.hide()


# -- what can be seen ----------------------------------------------------------

def _drawn(widget) -> QImage:
    """The widget as it shows on the page."""
    image = QImage(widget.size(), QImage.Format.Format_RGB32)
    image.fill(QApplication.palette().window().color())
    painter = QPainter(image)
    widget.render(painter, QPoint(0, 0), flags=QWidget.RenderFlag.DrawChildren)
    painter.end()
    return image


def _text_starts_at(combo) -> int:
    """The first column of the drop-down that its text changes."""
    with_text = _drawn(combo)
    combo.setItemText(combo.currentIndex(), "")
    without = _drawn(combo)
    return next(x for x in range(with_text.width())
                if any(with_text.pixel(x, y) != without.pixel(x, y)
                       for y in range(with_text.height())))


def test_a_drop_downs_text_has_a_buttons_gap(qapp):
    """It had half of it, so it sat against the edge."""
    picker = RowPicker()
    picker.addItems(["LIVE", "a longer choice"])
    picker.resize(picker.sizeHint())
    assert BUTTON_GAP <= _text_starts_at(picker) <= BUTTON_GAP + 2


def test_a_drop_down_is_never_squeezed_under_its_text(qapp):
    """Qt works the least width out once, here before there is a choice."""
    picker = RowPicker()
    picker.minimumSizeHint()
    picker.addItem("x" * 40)
    QTest.qWait(60)                           # Qt takes 20 ms to look again
    assert picker.minimumSizeHint().width() > picker.fontMetrics().horizontalAdvance("x" * 40)


@pytest.fixture(params=THEMES)
def palette(request, monkeypatch):
    """Each theme's colors, for the code alone: giving them to the app draws
    every window the run has made so far again."""
    colors = _palette_for(request.param)
    monkeypatch.setattr(AppSettings, "get_theme", staticmethod(lambda: request.param))
    monkeypatch.setattr(QApplication, "palette", staticmethod(lambda *_args: colors))
    colors.name = request.param
    return colors


def test_an_edge_lies_between_the_page_and_its_text(qapp, palette):
    page, text = (color.color().name() for color in (palette.window(), palette.windowText()))
    assert (edge_color(palette, 0), edge_color(palette, 1)) == (page, text)
    field = QLineEdit()
    style_field(field)
    assert edge_color(palette) in field.styleSheet() and edge_color(palette) not in (page, text)
    assert shade(WARNING_COLOR, palette) == WARNING_COLOR[palette.name == THEME_LIGHT]


def test_a_lit_button_that_is_greyed_out_is_dim(qapp, palette):
    """A style sheet's color outlives setEnabled(False), so it still said press
    me (#483)."""
    page = palette.window().color()
    button = QPushButton("Press")
    button.resize(120, 40)

    def stands_out() -> int:
        here = QColor(_drawn(button).pixel(6, 20))
        return sum(abs(a - b) for a, b in zip(here.getRgb()[:3], page.getRgb()[:3]))
    style_card_button(button, lit=True)
    lit = stands_out()
    button.setEnabled(False)
    assert 0 < stands_out() < .7 * lit
    button.setEnabled(True)
    assert stands_out() == lit
    style_card_button(button, lit=False)
    assert "background" not in button.styleSheet()


@pytest.mark.parametrize("look", [GOOD, WAITING, MISSING, BUSY, IDLE])
def test_the_cards_dot_and_tint_say_how_things_stand(qapp, palette, look):
    """Twice: once it had a tint, the card read that as the theme's background
    and took the other theme's color."""
    card = StatusCard()
    card.resize(400, 60)
    page, color = palette.window().color(), QColor(CARD_COLORS[look][palette.name == THEME_LIGHT])
    for _ in range(2):
        card.set_look(look)
        drawn = _drawn(card)
        assert card.look() == look
        assert QColor(drawn.pixel(card._dot.geometry().center())).name() == color.name()
        tint = QColor(drawn.pixel(200, 30))       # a tenth of it over the page
        for got, below, above in zip(tint.getRgb()[:3], page.getRgb()[:3], color.getRgb()[:3]):
            assert abs(got - (below + (above - below) * 26 / 255)) <= 2
