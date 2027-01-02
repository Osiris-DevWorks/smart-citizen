"""The SCO drawer's Order section (4.0.0, ``src/gui/sco_order.py``), offscreen
with settings in ``tmp_profile``: search, add, one line per item, the summary
at the top, quality sliders, Clear's second click, Watch, the saved order."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QWheelEvent  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QBoxLayout, QSlider, QStyle, QStyleOptionSlider, QWidget,
)

from src.gui.sco_order import OrderSection  # noqa: E402
from src.gui.sco_overlay import OverlayColors  # noqa: E402
from src.gui.sco_scale import FALLBACK_COLORS, Panes  # noqa: E402
from src.gui.sco_slots import (  # noqa: E402
    SLOT_MOST, CountLabel, SignButton, Stat, StatLines, StepSlider, change_color,
)
from src.gui.sco_tablet import Snapshot, apply_action  # noqa: E402
from src.utils import crafting_order as co  # noqa: E402
from src.utils.i18n import tr  # noqa: E402
from src.utils.mining_catalog import CraftingIndex  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.real_font import real_font  # noqa: E402

pytestmark = [pytest.mark.unit]

KICK = "gpp_weapon_recoil_kick"
RIFLE = {
    "k": "rifle",
    "n": "Test Rifle",
    "c": "Rifles",
    "s": [
        {"n": "Frame", "mat": "tungsten", "u": "scu", "q": 0.06, "min": 0, "m": [["int", 0]]},
        {"n": "Cabling", "mat": "gold", "u": "scu", "q": 0.02, "min": 300, "m": []},
    ],
    "p": [],
}
ARMOR = {
    "k": "armor",
    "n": "Test Armor",
    "c": "Armor",
    "s": [{"n": "Plate", "mat": "gold", "u": "scu", "q": 0.5, "min": 0, "m": []}],
    "p": [],
}


# Both slots change its recoil, and only the barrel its fire rate.
PISTOL = {
    "k": "pistol",
    "n": "Test Pistol",
    "c": "Pistols",
    "s": [
        {"n": "Frame", "mat": "gold", "u": "scu", "q": 0.04, "min": 0, "m": [[KICK, 1]]},
        {"n": "Barrel", "mat": "gold", "u": "scu", "q": 0.02, "min": 1,
         "m": [[KICK, 1], ["rate", 2]]},
    ],
    "p": [],
}


def _index() -> CraftingIndex:
    index = CraftingIndex()
    index.materials = {
        "tungsten": {"names": ["Tungsten"], "items": []},
        "gold": {"names": ["Gold"], "items": []},
    }
    index.blueprints = [ARMOR, RIFLE]
    index.stats = {"int": "Integrity", KICK: "Recoil Kick", "rate": "Fire Rate"}
    index.curves = [{"s": [[0, 500, 0.9, 1.0], [500, 1000, 1.0, 1.1]], "add": False},
                    {"s": [[0, 1000, 1.2, 0.8]], "add": False},
                    {"s": [[0, 1000, 0.9, 1.1]], "add": False}]
    return index


@pytest.fixture
def section(qapp, tmp_profile):
    widget = OrderSection()
    widget.set_catalog(_index(), {}, lambda info: "")
    yield widget
    widget.deleteLater()


def _summary_rows(section):
    tree = section._summary_tree
    return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]


def test_no_data_says_so_and_keeps_the_saved_order(qapp, tmp_profile):
    AppSettings.set_sco_order([{"key": "rifle", "count": 2}])
    widget = OrderSection()
    widget.set_catalog(CraftingIndex(), {}, lambda info: "")
    assert widget._status.text() and widget.lines() == []
    widget.add(RIFLE)  # nothing to add to: no catalog yet
    assert AppSettings.get_sco_order() == [{"key": "rifle", "count": 2}]
    widget.set_catalog(_index(), {}, lambda info: "")
    assert [(line.key, line.count) for line in widget.lines()] == [("rifle", 2)]
    assert not widget._status.text()


def test_search_and_add_one_line_per_item(section):
    section.search.setText("test")
    results = section._results
    assert [results.item(i).text() for i in range(results.count())] == ["Test Armor", "Test Rifle"]
    section._on_result_clicked(results.item(1))
    assert section.search.text() == ""
    section.add(RIFLE)
    section.add(ARMOR)
    assert [(line.key, line.count) for line in section.lines()] == [("rifle", 2), ("armor", 1)]
    assert len(section._cards) == 2
    assert section._summary_toggle.text() == "Order summary: 2 items, 3 crafts"
    # Saved as the order changes.
    assert [row["key"] for row in AppSettings.get_sco_order()] == ["rifle", "armor"]


def test_summary_is_above_the_lines(section):
    """In the drawer: beside them only in a wide window of its own."""
    [panes] = section.findChildren(Panes)
    assert panes.side.isAncestorOf(section._summary_toggle)
    assert panes.main.isAncestorOf(section.search)
    assert not panes.beside
    layout = panes.layout()
    assert layout.direction() == QBoxLayout.Direction.TopToBottom
    assert [layout.itemAt(i).widget() for i in range(layout.count())] == [panes.side, panes.main]


def test_summary_totals_and_bands(section):
    section.add(RIFLE, 2)
    section.add(ARMOR)
    assert _summary_rows(section) == ["Gold: 54 cSCU", "Tungsten: 12 cSCU"]
    gold = section._summary_tree.topLevelItem(0)
    assert [gold.child(i).text(0) for i in range(gold.childCount())] == ["Quality 500+: 54 cSCU"]
    assert "Test Armor, Test Rifle" in gold.toolTip(0)
    section._toggle_volume()
    assert _summary_rows(section) == ["Gold: 0.54 SCU", "Tungsten: 0.12 SCU"]
    assert AppSettings.get_sco_order_volume() == "scu"


def test_an_empty_order_says_so_in_full(section):
    """#627: with nothing on the order, a wrapped line in the summary tree's
    place says so. As a tree row it was cut off at the panel's width
    ("Nothing on the order yet. Search below to add an it...")."""
    label, tree = section._empty_label, section._summary_tree
    assert section.lines() == []
    assert not label.isHidden() and label.text() == tr("sco.order_empty")
    assert label.wordWrap() and label.property("role") == "secondary"
    assert tree.isHidden() and _summary_rows(section) == []
    section.add(RIFLE)
    assert label.isHidden() and not tree.isHidden()
    assert _summary_rows(section) == ["Tungsten: 6 cSCU", "Gold: 2 cSCU"]
    section.remove("rifle")
    assert not label.isHidden() and label.text() == tr("sco.order_empty")
    assert tree.isHidden() and _summary_rows(section) == []


def test_the_empty_order_line_shows_every_wrapped_line(section, qapp):
    """Laid out at the drawer panel's width, the line has the height its
    wrapped text needs. Whether the section's other rows fit that width
    depends on the fonts the test machine has, so no edge is checked."""
    from src.gui.sco_overlay import DRAWER_PANEL_WIDTH

    section.setFixedWidth(DRAWER_PANEL_WIDTH)
    section.show()
    qapp.processEvents()
    try:
        label = section._empty_label
        assert label.isVisible()
        assert label.height() >= label.heightForWidth(label.width()) > 0
    finally:
        section.hide()


def test_slider_sets_quality_and_shows_the_bonus(section):
    section.add(RIFLE)
    card = section._cards[0]
    card._toggle.click()
    sliders = card.findChildren(QSlider)
    assert [s.minimum() for s in sliders] == [0, 300]
    assert all(s.focusPolicy() == Qt.FocusPolicy.NoFocus for s in sliders)
    sliders[0].setValue(1000)
    sliders[0].sliderReleased.emit()
    # 500 is a step for every material in the tier table (Amr).
    assert section.lines()[0].q == [1000, 500]
    assert AppSettings.get_sco_order()[0]["q"] == [1000, 500]
    assert card._slots[0].stats.stats == [Stat("Integrity", "+10%", 1)]


def _add_the_pistol(section):
    index = _index()
    index.blueprints.append(PISTOL)
    section.set_catalog(index, {}, lambda info: "")
    section.add(PISTOL)


def test_a_slots_stats_are_one_under_another_green_where_it_gets_better(section):
    _add_the_pistol(section)
    card = section._cards[0]
    barrel = card._slots[1]
    barrel.bar.setValue(1000)
    assert barrel.stats.stats == [Stat("Fire Rate", "+10%", 1), Stat("Recoil Kick", "-20%", 1)]
    assert barrel.stats.heightForWidth(300) == 2 * barrel.stats.fontMetrics().height()
    barrel.bar.setValue(0)
    assert [stat.sign for stat in barrel.stats.stats] == [-1, -1]
    assert change_color(OverlayColors.for_theme("light"), 1) == "#004d1a"
    assert change_color(OverlayColors.for_theme("dark"), 1) == "#5CFF8A"


def test_a_least_quality_is_told_but_for_one(section):
    _add_the_pistol(section)
    section.add(RIFLE)
    pistol, rifle = section._cards
    assert pistol._slots[1].note is None and rifle._slots[0].note is None
    assert rifle._slots[1].note.text() == tr("sco.order_min_quality", quality=300)


def test_all_slots_has_only_what_slots_add_up_to(section):
    _add_the_pistol(section)
    section.add(RIFLE)
    pistol, rifle = section._cards
    for slot in pistol._slots:
        slot.bar.setValue(1000)
    assert pistol._total.stats.stats == [Stat("Recoil Kick", "-36%", 1)]
    assert not pistol._total.heading.isHidden()
    assert rifle._total.heading.isHidden() and rifle._total.stats.isHidden()


def _knob(slider):
    """The middle of *slider*'s knob, on the screen."""
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    return slider.mapToGlobal(slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, slider
    ).center())


def _mouse(slider, kind, spot):
    """The left button pressed, moved or let go at *spot* of the screen."""
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    QApplication.sendEvent(slider, QMouseEvent(
        kind, QPointF(slider.mapFromGlobal(spot)), QPointF(spot),
        none if kind == QEvent.Type.MouseMove else left,
        none if kind == QEvent.Type.MouseButtonRelease else left,
        Qt.KeyboardModifier.NoModifier))


def _opened_slider(section):
    """The rifle's card, open and laid out, and its first slider."""
    section.add(RIFLE)
    section.resize(340, 700)
    section.show()
    card = section._cards[0]
    card._toggle.click()
    QApplication.processEvents()
    return card, card.findChildren(QSlider)[0]


def test_a_dragged_slider_follows_the_mouse_and_lands_on_a_tier(section):
    """It went to and fro between two tiers with every move of the mouse."""
    _card, slider = _opened_slider(section)
    start = _knob(slider)
    _mouse(slider, QEvent.Type.MouseButtonPress, start)
    knobs, qualities = [], []
    for right in range(1, 40):
        _mouse(slider, QEvent.Type.MouseMove, start + QPointF(right, 0).toPoint())
        QApplication.processEvents()
        knobs.append(_knob(slider).x() - start.x())
        qualities.append(section.lines()[0].q[0])
    assert all(abs(knob - right) <= 1 for right, knob in enumerate(knobs, 1))
    assert qualities == sorted(qualities) and len(set(qualities)) > 2
    assert set(qualities) <= set(slider.steps())
    between = start + QPointF(39, 0).toPoint()
    _mouse(slider, QEvent.Type.MouseButtonRelease, between)
    assert slider.value() == section.lines()[0].q[0] == qualities[-1]
    assert AppSettings.get_sco_order()[0]["q"][0] == qualities[-1]


def test_a_slider_keeps_its_length_whatever_the_quality(section):
    _card, slider = _opened_slider(section)
    lengths = set()
    for quality in slider.steps():
        slider.setValue(quality)
        QApplication.processEvents()
        lengths.add((slider.width(), _card._slots[0].name.width()))
    assert section.lines()[0].q[0] == 1000 and len(lengths) == 1


def test_a_click_takes_the_slider_to_the_nearest_tier(section):
    _card, slider = _opened_slider(section)
    spot = slider.mapToGlobal(QPoint(slider.width() * 9 // 10, slider.height() // 2))
    _mouse(slider, QEvent.Type.MouseButtonPress, spot)
    assert slider.isSliderDown() and section.lines()[0].q[0] == 902
    _mouse(slider, QEvent.Type.MouseMove, spot + QPoint(-40, 0))
    assert section.lines()[0].q[0] < 902                # held, it goes on with the mouse
    _mouse(slider, QEvent.Type.MouseButtonRelease, spot)
    assert slider.value() == section.lines()[0].q[0]


def test_an_item_whose_stats_stay_says_so(section):
    section.add(ARMOR)
    section.add(RIFLE)
    armor, rifle = section._cards
    assert not armor._no_bonus.isHidden() and rifle._no_bonus.isHidden()
    assert armor._no_bonus.text() == tr("sco.order_no_bonus")


def test_a_tablet_gets_what_slots_add_up_to_and_their_least_quality(section):
    _add_the_pistol(section)
    section.add(RIFLE)
    for card in section._cards:
        card._toggle.click()
    pistol, rifle = (Snapshot().layout_node(card._body.layout())["kids"] for card in section._cards)
    assert pistol[-1] == {"t": "slot", "head": tr("sco.order_all_slots"),
                          "stats": [["Recoil Kick", "0%", 0]]}
    assert [kid["note"] and kid["note"]["text"] for kid in rifle] == [
        None, tr("sco.order_min_quality", quality=300)]


def test_a_tablet_gets_a_slots_marks_stats_and_one_quality(section):
    section.add(RIFLE)
    card = section._cards[0]
    card._toggle.click()
    snapshot = Snapshot()
    slot = snapshot.layout_node(card._body.layout())["kids"][0]
    assert slot["quality"] == slot["texts"]["500"] == card._slots[0].quality.text()
    assert slot["marks"] == list(card._slots[0].bar.steps())
    assert slot["stats"] == [["Integrity", "0%", 0]]
    # Let go a little over 500, it lands there and not on the next one.
    assert apply_action(snapshot.targets, {"path": slot["id"], "kind": "value", "value": 510})
    assert section.lines()[0].q[0] == 500
    apply_action(snapshot.targets, {"path": slot["id"], "kind": "value", "value": 990})
    assert AppSettings.get_sco_order()[0]["q"][0] == 1000


def test_a_slider_that_goes_while_it_is_held_is_let_go(section):
    """The drawer's hotkey in the middle of a drag: what was picked is saved."""
    _card, slider = _opened_slider(section)
    start = _knob(slider)
    _mouse(slider, QEvent.Type.MouseButtonPress, start)
    _mouse(slider, QEvent.Type.MouseMove, start + QPoint(20, 0))
    picked = section.lines()[0].q[0]
    assert picked != 500 and AppSettings.get_sco_order()[0]["q"][0] == 500
    section.hide()
    assert not slider.isSliderDown() and slider.value() == picked
    assert AppSettings.get_sco_order()[0]["q"][0] == picked


def test_slots_stand_beside_each_other_with_their_bars_in_line(section):
    _add_the_pistol(section)
    card = section._cards[0]
    pane = card._body
    low = pane.heightForWidth(300)
    card._slots[0].name.setText("A name that takes two lines or more beside its quality")
    assert pane.heightForWidth(300) > low
    for width, across in ((300, 1), (600, 2), (1000, 3), (1600, 3)):
        pane.resize(width, pane.heightForWidth(width))
        pane.slots.setGeometry(pane.rect())
        frame, barrel = (slot.bar.geometry() for slot in card._slots)
        total = card._total.heading.geometry()
        assert (frame.top() == barrel.top()) == (across > 1), width
        assert (total.left() > barrel.right()) == (across > 2), width
        assert across == 1 or frame.width() <= SLOT_MOST
        # A line over each slot but the first row's, and nothing under another.
        assert len(pane.slots.rules) == 3 - across
        assert total.bottom() < card._total.stats.geometry().bottom() <= pane.height()


def _drawn(widget, width=120, height=40, scale=1):
    """*widget* as it is drawn on black."""
    widget.resize(width, height)
    image = QImage(width * scale, height * scale, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(scale)
    image.fill(QColor("black"))
    painter = QPainter(image)
    widget.render(painter, QPoint(), flags=QWidget.RenderFlag.DrawChildren)
    painter.end()
    return image


def _where(image, color, across):
    """Where *image* has *color*, of the columns *across* only. Or nearly: a small text in a real
    font, as on Linux, has smooth edges and may have no pixel of its very color. Up to 33 off
    with seven fonts, where the nearest of the other colors is 72 off."""
    want = QColor(color).getRgb()[:3]
    return [(x, y) for x in across for y in range(image.height())
            if max(abs(a - b) for a, b in zip(image.pixelColor(x, y).getRgb(), want)) < 50]


def test_what_a_slots_stats_look_like(qapp):
    def drawn(*signs):
        lines = StatLines()
        lines.show_stats([Stat("Ab", "+8%", sign) for sign in signs], ["-88.8%"])
        return _drawn(lines, 300, lines.heightForWidth(300))

    better, worse, none = (change_color(FALLBACK_COLORS, sign) for sign in (1, -1, 0))
    image = drawn(1, -1, 0)
    row = image.height() // 3
    assert _where(image, FALLBACK_COLORS.text, range(150))      # the names, at the left
    for n, color in enumerate((better, worse, none)):           # the changes, at the right
        found = _where(image, color, range(150, 300))
        assert found and {y // row for _x, y in found} == {n}, color
    assert StatLines(strong=True)._change_font().bold() and not StatLines()._change_font().bold()
    # A change that gets longer leaves the names their room.
    lines = StatLines()
    lines.show_stats([Stat("A name that goes on", "0%", 0)], ["-88.8%"])
    short = lines.heightForWidth(170)
    lines.show_stats([Stat("A name that goes on", "-32.7%", 1)], ["-88.8%"])
    assert lines.heightForWidth(170) == short


def test_the_bar_lights_the_mark_it_lands_on(qapp):
    bar = StepSlider()
    bar.setRange(0, 1000)
    bar.set_steps((0, 500, 1000))
    bar.set_mark(500)
    image = _drawn(bar, 200, bar.minimumHeight())
    foot = range(image.height() - 3, image.height())
    under = [(x, y) for x in range(image.width()) for y in foot]
    lit = {x for x, y in under if image.pixelColor(x, y) == QColor(FALLBACK_COLORS.accent)}
    plain = {x for x, y in under if image.pixelColor(x, y) == QColor(FALLBACK_COLORS.text)}
    assert len(plain) == 2 and len(lit) == 3 and min(plain) < min(lit) and max(lit) < max(plain)


def test_the_knob_stays_put_when_it_is_gripped_off_its_middle(section):
    section._quality_steps.setChecked(False)
    _card, slider = _opened_slider(section)
    _mouse(slider, QEvent.Type.MouseButtonPress, _knob(slider) + QPoint(3, 0))
    _mouse(slider, QEvent.Type.MouseMove, _knob(slider) + QPoint(3, 0))
    # Within what one pixel of the bar stands for.
    moved = abs(section.lines()[0].q[0] - 500)
    assert slider.isSliderDown() and moved <= 1000 / slider.width()


@pytest.mark.parametrize("sign", ["−", "+", "✕"])
def test_a_sign_is_in_the_middle_of_its_button(qapp, sign):
    button = SignButton(sign)
    button.setStyleSheet("QPushButton { border: none; background: black; color: white; }")
    image = _drawn(button, 24, 22, scale=2)
    drawn = [(x, y) for x in range(48) for y in range(44)
             if image.pixelColor(x, y).lightness() > 60]
    for at, size in ((0, 48), (1, 44)):
        places = [spot[at] for spot in drawn]
        assert min(places) == size - 1 - max(places)


def test_the_count_is_level_with_the_signs_beside_it(qapp):
    with real_font("segoeui.ttf"):
        count = CountLabel("1")
        count.setStyleSheet("color: white;")
        image = _drawn(count, 26, 22, scale=2)
    rows = [y for x in range(52) for y in range(44) if image.pixelColor(x, y).lightness() > 60]
    assert rows and abs(min(rows) - (43 - max(rows))) <= 1


def test_the_wheel_over_a_slider_scrolls_the_page(section):
    section._quality_steps.setChecked(False)
    _card, slider = _opened_slider(section)
    spot = QPointF(slider.rect().center())
    event = QWheelEvent(
        spot, slider.mapToGlobal(spot), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(slider, event)
    assert section.lines()[0].q[0] == 500 and not event.isAccepted()


def test_quality_snaps_to_the_material_tiers(section):
    """Amr: a slot's quality can only be one its material comes at."""
    section.add(RIFLE)
    card = section._cards[0]
    card._toggle.click()
    tungsten, gold = card.findChildren(QSlider)
    # Its tiers, plus 0, 500 and 1000 for every material (Amr).
    assert tungsten.steps() == (0, 363, 500, 530, 662, 787, 858, 902, 964, 1000)
    # Gold needs 300 or better, so 0 is never picked.
    gold.setValue(0)
    assert section.lines()[0].q[1] == 359
    tungsten.setValue(700)
    assert section.lines()[0].q[0] == 662 and tungsten.value() == 662
    assert card._slots[0].quality.text() == tr("sco.order_quality_tier", quality=662, tier="D")
    assert "D 662" in tungsten.toolTip() and "Alpha 4.9" in tungsten.toolTip()


def test_full_range_takes_any_quality_and_steps_snap_back(section):
    """Amr: ores mixed together land between tiers, so a toggle lets the
    slider take any quality; on by default, and saved."""
    assert section._quality_steps.isChecked() and section.stepped
    section.add(RIFLE)
    section._cards[0]._toggle.click()
    section._quality_steps.setChecked(False)
    assert AppSettings.get_sco_order_quality_steps() is False
    card = section._cards[0]
    tungsten, gold = card.findChildren(QSlider)
    assert tungsten.steps() == () and gold.steps() == ()
    tungsten.setValue(700)
    assert section.lines()[0].q[0] == 700 and tungsten.value() == 700
    assert card._slots[0].quality.text() == tr("sco.order_quality", quality=700)
    assert "D 662" in tungsten.toolTip()
    assert tungsten.toolTip() != tr(
        "sco.order_quality_tiers_tooltip", material="Tungsten", source="x", tiers="x"
    )
    # Still never under the slot's minimum.
    gold.setValue(0)
    assert section.lines()[0].q[1] == 300
    assert AppSettings.get_sco_order()[0]["q"] == [700, 300]
    # A new line is not snapped either, and the order loads unsnapped.
    reloaded = OrderSection()
    reloaded.set_catalog(_index(), {}, lambda info: "")
    assert not reloaded._quality_steps.isChecked()
    assert reloaded.lines()[0].q == [700, 300]
    reloaded.deleteLater()
    # Back on steps: every quality snaps to its nearest tier, and is saved.
    section._quality_steps.setChecked(True)
    assert section.lines()[0].q == [662, 359]
    assert AppSettings.get_sco_order()[0]["q"] == [662, 359]
    assert section._cards[0].findChildren(QSlider)[0].steps()


def test_a_material_off_the_table_takes_any_quality(qapp, tmp_profile):
    bp = {
        "k": "gizmo",
        "n": "Gizmo",
        "c": "Gear",
        "s": [{"n": "Core", "mat": "unknown:abc", "u": "unit", "q": 1, "min": 0, "m": []}],
        "p": [],
    }
    index = _index()
    index.blueprints = [bp]
    widget = OrderSection()
    widget.set_catalog(index, {}, lambda info: "")
    widget.add(bp)
    assert widget.lines()[0].q == [500]
    card = widget._cards[0]
    slider = card.findChildren(QSlider)[0]
    assert slider.steps() == ()
    slider.setValue(612)
    assert widget.lines()[0].q == [612]
    assert slider.toolTip() == tr("sco.order_quality_tooltip")
    widget.deleteLater()


def test_a_saved_quality_snaps_when_the_order_loads(qapp, tmp_profile):
    AppSettings.set_sco_order([{"key": "rifle", "count": 1, "q": [700, 600], "on": [True, True]}])
    widget = OrderSection()
    widget.set_catalog(_index(), {}, lambda info: "")
    assert widget.lines()[0].q == [662, 644]
    widget.deleteLater()


def test_count_buttons_and_remove(section):
    section.add(RIFLE)
    card = section._cards[0]
    card._step(1)
    assert section.lines()[0].count == 2
    card._step(-5)
    assert section.lines()[0].count == 1
    card.removed.emit("rifle")
    assert section.lines() == [] and section._cards == []


def test_new_order_needs_a_second_click(section):
    section.add(RIFLE)
    section._save_name.setText("mining run")
    section.new_button.click()
    assert section.lines() and section.new_button.text() == tr("sco.order_new_confirm")
    assert section._status.text() == tr("sco.order_new_note")
    section.new_button.click()
    assert section.lines() == [] and AppSettings.get_sco_order() == []
    assert section.new_button.text() == tr("sco.order_new")
    assert section._save_name.text() == "" and section._status_note == ""


def test_new_order_note_goes_when_the_click_times_out(section):
    section.add(RIFLE)
    section.new_button.click()
    section._new_timer.timeout.emit()
    assert section.lines() and section._status_note == ""
    assert section.new_button.text() == tr("sco.order_new")


def test_new_order_confirm_is_never_wider_than_the_button():
    """Amr: "Click again to clear" ran off the drawer. The armed text must
    not be longer than the label in any language, so the button never grows."""
    root = Path(__file__).resolve().parent.parent / "languages"
    for path in sorted(root.glob("*/ui.json")):
        sco = json.loads(path.read_text(encoding="utf-8"))["sco"]
        label = sco["order_new"]["ht"] or sco["order_new"]["at"]
        confirm = sco["order_new_confirm"]["ht"] or sco["order_new_confirm"]["at"]
        assert label and confirm and len(confirm) <= len(label), path.parent.name


def test_watch_asks_for_the_order_minerals(section):
    seen = []
    section.watch_requested.connect(seen.append)
    section.add(RIFLE)
    section._watch_btn.click()
    assert seen and seen[0] == {"tungsten", "gold"}


def test_copy_puts_the_order_on_the_clipboard(section):
    section.add(RIFLE)
    section._copy_btn.click()
    text = QApplication.clipboard().text()
    assert "1 x Test Rifle" in text and "Tungsten: 6 cSCU" in text


def test_copied_and_saved_go_back_without_a_timer_outliving_the_section(
        qapp, tmp_profile, tmp_path, monkeypatch, slot_errors):
    """Copied / Saved go back after DONE_SHOWN_MS, on timers the section
    owns: a bare QTimer.singleShot lambda fired on a deleted button when the
    section went first, inside whichever test ran the event loop next (the
    full parallel run's flaky overlay test)."""
    from PyQt6.QtCore import QCoreApplication, QEvent
    from src.gui import sco_order
    from tests.event_loop import pump_until

    monkeypatch.setattr(sco_order, "DONE_SHOWN_MS", 10)
    monkeypatch.setattr(AppSettings, "get_sco_orders_dir", staticmethod(lambda: tmp_path))
    widget = OrderSection()
    widget.set_catalog(_index(), {}, lambda info: "")
    widget.add(RIFLE)
    widget._copy_btn.click()
    assert widget._copy_btn.text() == tr("sco.order_copied")
    assert pump_until(lambda: widget._copy_btn.text() == tr("sco.order_copy"), seconds=2)
    widget._save_name.setText("mine")
    widget._save_btn.click()
    assert widget._save_btn.text() == tr("sco.order_saved")
    assert pump_until(lambda: widget._save_btn.text() == tr("sco.order_save"), seconds=2)

    widget._copy_btn.click()
    widget._save_name.setText("other")
    widget._save_btn.click()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    pump_until(lambda: False, seconds=0.1)                      # past both timers
    assert not slot_errors


def test_not_owned_is_marked(section):
    section.add(RIFLE)
    card = section._cards[0]
    assert card._owned.text() == tr("sco.order_not_owned")
    section.set_owned({"test rifle"})
    assert not section._cards[0]._owned.isVisibleTo(section._cards[0])


def test_owned_follows_at_once_and_matches_tagged_names(section):
    section.search.setText("test")
    section.add(RIFLE)
    # A tracker name with a Tag Builder tag still matches (the normalizer).
    section.set_owned({"[Mil-S1-A] Test Rifle"})
    assert not section._cards[0]._owned.isVisibleTo(section._cards[0])
    assert tr("sco.order_not_owned") not in section._results.item(1).toolTip()
    section.set_owned(set())
    assert section._cards[0]._owned.text() == tr("sco.order_not_owned")
    assert tr("sco.order_not_owned") in section._results.item(1).toolTip()


def test_owned_only_is_a_saved_toggle_off_by_default(section):
    assert not section._owned_only.isChecked()
    section.set_owned({"test rifle"})
    section.search.setText("test")
    assert section._results.count() == 2
    section._owned_only.setChecked(True)
    assert [section._results.item(i).text() for i in range(section._results.count())] == [
        "Test Rifle"
    ]
    assert AppSettings.get_sco_order_owned_only() is True
    # Real time: owning the armor puts it in the filtered list.
    section.set_owned({"test rifle", "test armor"})
    assert section._results.count() == 2


def test_unknown_and_item_materials_are_named(qapp, tmp_profile):
    index = _index()
    gem = {
        "k": "gem",
        "n": "Test Gem",
        "c": "Rifles",
        "s": [
            {"n": "Core", "mat": "item:abc", "u": "unit", "q": 1, "min": 0, "m": []},
            {"n": "Shell", "mat": "unknown:def", "u": "scu", "q": 0.1, "min": 0, "m": []},
        ],
        "p": [],
    }
    index.blueprints = [gem]
    index.item_materials = {"item:abc": "Widget"}
    widget = OrderSection()
    widget.set_catalog(index, {}, lambda info: "")
    widget.add(gem)
    unknown = tr("sco.order_unknown_material")
    assert sorted(_summary_rows(widget)) == sorted([f"{unknown}: 10 cSCU", "Widget: 1 pcs"])
    widget.search.setText("widget")
    assert widget._results.count() == 1
    widget.deleteLater()


def test_save_and_load_a_named_order(section):
    folder = AppSettings.get_sco_orders_dir()
    assert not section._save_btn.isEnabled() and not section._load_btn.isEnabled()
    section.add(RIFLE, 2)
    section._save_name.setText("My: run")
    section._save_btn.click()
    assert (folder / "My run.json").is_file()
    assert section._save_name.text() == ""
    assert section._saved_orders.currentText() == "My run"
    # Load replaces the order with the saved one.
    section.clear()
    section.add(ARMOR)
    section._load_btn.click()
    assert [(line.key, line.count) for line in section.lines()] == [("rifle", 2)]
    assert [row["key"] for row in AppSettings.get_sco_order()] == ["rifle"]


def test_saving_over_a_name_needs_a_second_click(section):
    section.add(RIFLE)
    section._save_name.setText("run")
    section._save_btn.click()
    section.add(ARMOR)
    section._save_name.setText("run")
    section._save_btn.click()
    assert section._save_btn.text() == tr("sco.order_save_replace")
    assert len(co.read_saved_order(AppSettings.get_sco_orders_dir(), "run")) == 1
    section._save_btn.click()
    assert len(co.read_saved_order(AppSettings.get_sco_orders_dir(), "run")) == 2


def test_delete_a_saved_order_needs_a_second_click(section):
    folder = AppSettings.get_sco_orders_dir()
    section.add(RIFLE)
    section._save_name.setText("run")
    section._save_btn.click()
    assert section._delete_btn.isEnabled()
    section._delete_btn.click()
    assert section._delete_btn.text() == tr("sco.order_delete_confirm")
    assert section._status.text() == tr("sco.order_delete_note", name="run")
    assert (folder / "run.json").is_file()
    section._delete_btn.click()
    assert not (folder / "run.json").exists()
    assert section._saved_orders.count() == 0 and not section._delete_btn.isEnabled()
    assert section._status_note == "" and section._delete_btn.text() == tr("sco.order_delete")
    # The order being built is left alone.
    assert [line.key for line in section.lines()] == ["rifle"]


def test_picking_another_saved_order_disarms_delete(section):
    section.add(RIFLE)
    for name in ("a", "b"):
        section._save_name.setText(name)
        section._save_btn.click()
    section._saved_orders.setCurrentIndex(0)
    section._delete_btn.click()
    section._saved_orders.setCurrentIndex(1)
    assert section._delete_btn.text() == tr("sco.order_delete")
    section._delete_btn.click()
    assert co.list_saved_orders(AppSettings.get_sco_orders_dir()) == ["a", "b"]


def test_an_unusable_name_says_so(section):
    section.add(RIFLE)
    section._save_name.setText("???")
    section._save_btn.click()
    assert section._status.text() == tr("sco.order_save_name_needed")
    assert co.list_saved_orders(AppSettings.get_sco_orders_dir()) == []


def test_only_the_search_takes_the_keyboard(section):
    from PyQt6.QtWidgets import QWidget

    section.add(RIFLE)
    section._cards[0]._toggle.click()
    takers = [
        w
        for w in section.findChildren(QWidget)
        if w.focusPolicy() != Qt.FocusPolicy.NoFocus
        and not any(box is w or box.isAncestorOf(w) for box in (section.search, section._save_name))
    ]
    assert takers == []
