"""Every drop-down's open list, in the app and in the overlay (``DropDown`` in
``src/gui/combo_box.py``, ``SH_ComboBox_Popup`` in ``src/gui/theme.py``)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QStyle, QVBoxLayout, QWidget

from src.gui import theme
from src.gui.blueprint_tracker_tab import _NoWheelComboBox
from src.gui.combo_box import MOST_ROWS, DropDown, NoScrollComboBox
from src.gui.sco_cards import CardCombo, NarrowCardCombo
from src.gui.sco_overlay import DEFAULT_OVERLAY_COLORS, drawer_panel_style
from src.gui.sco_scale import set_colors_in
from src.gui.tab_pieces import RowPicker

pytestmark = [pytest.mark.unit]

KINDS = (DropDown, NoScrollComboBox, RowPicker, _NoWheelComboBox, CardCombo, NarrowCardCombo)
SRC = Path(__file__).resolve().parent.parent / "src" / "gui"


@pytest.fixture
def style(qapp):
    """The app's own: a drop-down's list goes where that says. Only the boxes here get it,
    as a new one for the app styles all that other tests left behind."""
    return theme._SmartCitizenProxyStyle("Fusion")


@pytest.fixture
def box(style):
    """Makes a drop-down of a kind with some choices, on a page near the top of the screen."""
    made = []

    def make(kind, choices, at=60):
        page = QWidget()
        if kind.__name__.endswith("CardCombo"):
            page.setStyleSheet(drawer_panel_style(DEFAULT_OVERLAY_COLORS))
            set_colors_in(page, DEFAULT_OVERLAY_COLORS)
        column, combo = QVBoxLayout(page), kind()
        combo.setStyle(style)
        combo.addItems(choices)
        column.addWidget(combo)
        page.resize(240, 60)
        area = page.screen().availableGeometry()
        page.move(area.left() + 40, area.top() + at)
        page.show()
        QApplication.processEvents()
        made.append(page)
        return combo
    yield make
    for page in made:
        page.close()
        page.deleteLater()


def _opened(combo):
    combo.showPopup()
    QApplication.processEvents()
    return combo.view().window().geometry()


@pytest.mark.parametrize("kind", KINDS)
def test_the_list_opens_under_its_box_whatever_is_chosen(box, kind):
    """Its choice was laid over the box's text, so the last one had the whole list go up."""
    combo = box(kind, [f"Choice {n}" for n in range(7)])
    foot = combo.mapToGlobal(QPoint(0, combo.height()))
    for choice in (0, 3, 6):
        combo.setCurrentIndex(choice)
        # As wide as the box is now: 20 ms after its choices came, Qt gives a RowPicker the
        # width they need until its page is laid out again, which a slow run gets to see.
        wide = combo.width()
        place = _opened(combo)
        combo.hidePopup()
        assert abs(place.top() - foot.y()) <= 1
        assert (place.left(), place.width()) == (foot.x(), wide)


@pytest.mark.parametrize("kind", KINDS)
def test_the_choice_stays_marked_with_the_mouse_on_another(box, kind):
    combo = box(kind, [f"Choice {n}" for n in range(7)])
    combo.setCurrentIndex(5)
    _opened(combo)
    view, model = combo.view(), combo.model()
    view.setCurrentIndex(model.index(1, 0))         # as the mouse on it does
    QApplication.processEvents()
    picture = QImage(view.viewport().size(), QImage.Format.Format_RGB32)
    view.viewport().render(picture)

    def shade(row, x):
        spot = view.visualRect(model.index(row, 0))
        return QColor(picture.pixel(spot.left() + x, spot.center().y())).name()
    far = view.viewport().width() - 4
    combo.hidePopup()
    assert shade(5, 0) == combo.mark_color().name()
    assert len({shade(row, far) for row in (1, 5, 3)}) == 3     # lit, chosen and neither
    assert shade(2, far) == shade(3, far) == shade(3, 0)


def test_a_long_list_scrolls_to_its_choice_and_a_low_box_opens_up(box):
    many = [f"Choice {n}" for n in range(30)]
    combo = box(CardCombo, many)
    combo.setCurrentIndex(20)
    _opened(combo)
    view = combo.view()
    row = view.visualRect(combo.model().index(20, 0))
    assert view.viewport().rect().contains(row)
    assert view.viewport().height() // row.height() == MOST_ROWS
    combo.hidePopup()
    area = combo.screen().availableGeometry()
    low = box(CardCombo, many, at=area.height() - 80)
    place = _opened(low)
    low.hidePopup()
    assert area.contains(place) and place.bottom() <= low.mapToGlobal(QPoint()).y() + 1


def test_a_choice_longer_than_its_box_is_read_in_full(box):
    long = "A choice that is a good deal longer than the box it is in is wide"
    combo = box(CardCombo, ["Short", long])
    combo.setFixedWidth(120)
    place = _opened(combo)
    combo.hidePopup()
    assert place.width() >= combo.fontMetrics().horizontalAdvance(long)


def test_the_style_says_where_every_other_list_goes(style):
    assert not style.styleHint(QStyle.StyleHint.SH_ComboBox_Popup)


def test_a_short_list_has_no_scroll_bar(box):
    """The Blueprint Tracker's filters had one at all times."""
    for count in (3, 30):
        combo = box(_NoWheelComboBox, [f"Choice {n}" for n in range(count)])
        _opened(combo)
        shown = combo.view().verticalScrollBar().isVisible()
        combo.hidePopup()
        assert shown == (count > MOST_ROWS)


def test_nothing_makes_a_drop_down_of_its_own():
    """A plain QComboBox does not keep its choice marked."""
    plain = [f"{path.name}:{node.lineno}" for path in SRC.glob("*.py")
             for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "QComboBox"]
    assert not plain
