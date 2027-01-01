"""An empty checkbox can be seen on every theme (#792).

Fusion edges a checkbox a shade darker than the background, and the dark
themes fill it with the background's own color, so on them an empty box was
all but unseen: players could not find Enable game telemetry."""

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QStyle, QStyleOptionButton  # noqa: E402

from src.gui import theme  # noqa: E402

SIZE = 13
MIN_CONTRAST = 60  # the edge against the background, summed over R, G and B


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def draw_box(theme_name: str, enabled: bool = True) -> tuple[QImage, QColor]:
    palette = theme._palette_for(theme_name)
    if not enabled:
        palette.setCurrentColorGroup(QPalette.ColorGroup.Disabled)
    back = palette.color(QPalette.ColorRole.Window)
    image = QImage(SIZE + 4, SIZE + 4, QImage.Format.Format_RGB32)
    image.fill(back)
    option = QStyleOptionButton()
    option.rect = QRect(2, 2, SIZE, SIZE)
    option.palette = palette
    option.state = QStyle.StateFlag.State_Off
    if enabled:
        option.state |= QStyle.StateFlag.State_Enabled
    style = theme._SmartCitizenProxyStyle("Fusion")
    painter = QPainter(image)
    style.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorCheckBox, option, painter)
    painter.end()
    return image, back


def contrast(a: QColor, b: QColor) -> int:
    return sum(abs(x - y) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))


@pytest.mark.parametrize("theme_name", theme.AVAILABLE_THEMES)
def test_an_empty_box_has_an_edge_that_shows(app, theme_name):
    image, back = draw_box(theme_name)
    left_edge = QColor(image.pixel(2, 2 + SIZE // 2))
    assert contrast(left_edge, back) >= MIN_CONTRAST


@pytest.mark.parametrize("theme_name", theme.AVAILABLE_THEMES)
def test_a_greyed_out_box_is_fainter_but_still_there(app, theme_name):
    on, back = draw_box(theme_name)
    off, _ = draw_box(theme_name, enabled=False)
    on_edge = QColor(on.pixel(2, 2 + SIZE // 2))
    off_edge = QColor(off.pixel(2, 2 + SIZE // 2))
    assert 0 < contrast(off_edge, back) < contrast(on_edge, back)


def test_the_edge_is_half_way_from_background_to_text(app):
    palette = theme._palette_for(theme.THEME_ODW)
    assert theme.check_edge_color(palette) == theme.blend(
        palette.color(QPalette.ColorRole.Window),
        palette.color(QPalette.ColorRole.WindowText),
        theme.CHECK_EDGE_SHARE,
    )
