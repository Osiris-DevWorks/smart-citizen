"""The overlay drawer's Notes tab (5.0.0, src/gui/sco_notes.py), on a real drawer with settings
of its own."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QDateTime, QLocale, QRect, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem, QWidget

from src.gui import sco_notes, sco_overlay
from src.gui.sco_cards import UNDER_ROLE
from src.gui.sco_notes import (
    BULLET_ROOM, CLOCK, CLOCK_SIZE, CROSS, CROSS_SIZE, NOTE, NOTE_LENGTH, small, timer_text,
)
from src.gui.sco_overlay import BlueprintDrawer, ScoOverlay
from src.gui.sco_tablet import MAX_TEXT, Snapshot, apply_action
from src.utils.settings import AppSettings
from tests.event_loop import pump_until

pytestmark = pytest.mark.unit

LONG = "32 SCU of Tungsten left at Everus Harbor, sell it at Area 18"
LINK = "https://example.com/" + "x" * 150
MINUTE, HOUR, DAY = 60, 3600, 86400


@pytest.fixture
def drawer(qapp, english_ui, tmp_profile):
    AppSettings.set_sco_notes(["first", LONG, "last"])      # from before notes had timers
    made = BlueprintDrawer()
    made.set_sections(["minerals", "notes"])
    made.show_docked()
    made.open_section("notes")
    settle()
    yield made
    made.hide()
    made.deleteLater()


@pytest.fixture
def clock(monkeypatch):
    """What time it is for the tab. Add to its ``now`` and time goes by."""
    told = SimpleNamespace(now=1_798_880_400.0)
    monkeypatch.setattr(sco_notes, "time", SimpleNamespace(time=lambda: told.now))
    return told


def settle() -> None:
    for _ in range(6):
        QApplication.processEvents()


def listed(page) -> list[str]:
    """What the list shows, with the note that is being changed in brackets."""
    rows = [tree.topLevelItem(i) for tree in page.list.trees
            for i in range(tree.topLevelItemCount())]
    return [f"[{row.text(NOTE)}]" if row.isSelected() else row.text(NOTE) for row in rows]


def kept() -> list[str]:
    """The texts of the saved notes."""
    return [note["text"] for note in AppSettings.get_sco_notes()]


def timers(page) -> list:
    """What is under each note, None under one with no timer."""
    return [tree.topLevelItem(i).data(NOTE, UNDER_ROLE) for tree in page.list.trees
            for i in range(tree.topLevelItemCount())]


def click(page, number: int, column: int) -> None:
    """The mouse on note *number*, on its clock or on its X."""
    settle()
    tree = page.list.tree
    spot = tree.visualRect(tree.model().index(number, column)).center()
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=spot)


def enter(page, text: str) -> None:
    page.box.setText(text)
    QTest.keyClick(page.box, Qt.Key.Key_Return)


def test_enter_puts_a_note_on_top_and_it_is_there_again_the_next_time(drawer):
    page, done = drawer.notes, []
    page.entered.connect(lambda: done.append(listed(page)[0]))
    page.box.setFocus()
    enter(page, "  Refining at CRU-L1 ")
    assert listed(page) == ["Refining at CRU-L1", "first", LONG, "last"]
    assert page.box.text() == "" and not page.box.hasFocus()
    enter(page, "   ")                                      # nothing to add
    assert done == ["Refining at CRU-L1"] * 2               # and done with the keyboard too
    again = BlueprintDrawer()
    assert listed(again.notes) == listed(page) == kept()
    again.deleteLater()


def test_a_note_is_changed_where_it_is(drawer):
    page = drawer.notes
    page.box.setText("half typed")
    click(page, 1, NOTE)
    assert listed(page) == ["first", f"[{LONG}]", "last"] and page.box.text() == LONG
    assert page.box.hasFocus()                              # to be typed in at once
    click(page, 2, NOTE)                                    # the other one instead
    enter(page, "last one")
    assert listed(page) == kept() == ["first", LONG, "last one"]
    assert page.box.text() == "half typed"


def test_a_note_in_the_second_column_of_a_wide_list_is_lit_too(drawer):
    page = drawer.notes
    page.list.set_most(2, fill=True)
    assert page.list.columns == 2
    page._on_clicked(page.list.trees[1].topLevelItem(0), NOTE)
    for columns in (2, 1, 2):                               # as its window is dragged
        page.list.set_most(columns, fill=True)
        assert listed(page) == ["first", LONG, "[last]"] and page.box.text() == "last"
    enter(page, "last one")
    assert listed(page) == ["first", LONG, "last one"]


@pytest.mark.parametrize("leave", [
    lambda box: QTest.keyClick(box, Qt.Key.Key_Escape),
    lambda box: box.clear(),                                # what an X in the box does
    lambda box: (box.setText(""), QTest.keyClick(box, Qt.Key.Key_Return)),
], ids=["Esc", "emptied", "Enter with nothing"])
def test_a_note_stays_as_it_was_without_a_new_text(drawer, leave):
    page = drawer.notes
    page.box.setText("half typed")
    QTest.keyClick(page.box, Qt.Key.Key_Escape)             # there is no note to leave yet
    click(page, 0, NOTE)
    page.box.setText("something else")
    leave(page.box)
    assert listed(page) == kept() == ["first", LONG, "last"]
    assert page.box.text() == "half typed"
    QTest.keyClick(page.box, Qt.Key.Key_Escape)             # nor now
    assert page.box.text() == "half typed"
    enter(page, "new")
    assert listed(page)[0] == "new"


def test_a_new_note_is_in_view_and_a_changed_one_stays_there(drawer):
    AppSettings.set_sco_notes([f"note {number}" for number in range(80)])
    drawer.load_saved()
    page, bar = drawer.notes, drawer.notes.list.tree.verticalScrollBar()
    settle()
    bar.setValue(bar.maximum())
    place = bar.value()
    page._on_clicked(page.list.tree.topLevelItem(79), NOTE)
    enter(page, "the last")
    assert listed(page)[79] == "the last" and bar.value() == place > 0
    enter(page, "the first")
    assert listed(page)[0] == "the first" and bar.value() == 0


def test_the_saved_notes_take_the_place_of_the_ones_there(drawer):
    """As they do after Import Settings, also with a note in the box."""
    page = drawer.notes
    page.box.setText("half typed")
    click(page, 2, NOTE)
    for saved in (["one"], ["two", "three"]):
        AppSettings.set_sco_notes(saved)
        drawer.load_saved()
        assert listed(page) == saved and page.box.text() == "half typed"


def test_its_x_removes_a_note_and_only_that_one(drawer):
    page = drawer.notes
    click(page, 2, NOTE)
    click(page, 0, CROSS)                                   # one above the note in the box
    assert listed(page) == [LONG, "[last]"]
    enter(page, "last one")
    assert listed(page) == kept() == [LONG, "last one"]
    click(page, 1, NOTE)
    click(page, 1, CROSS)                                   # the note in the box itself
    assert listed(page) == [LONG] and page.box.text() == ""
    click(page, 0, CROSS)
    assert listed(page) == ["No notes yet."] and kept() == []
    for column in (NOTE, CLOCK, CROSS):                     # that line is no note
        click(page, 0, column)
    assert listed(page) == ["No notes yet."] and page.box.text() == ""


def test_its_clock_starts_a_timer_at_0_and_ends_it(drawer, clock):
    page = drawer.notes

    def height() -> int:
        settle()
        return page.list.tree.visualRect(page.list.tree.model().index(1, NOTE)).height()

    low = height()
    page.box.setText("half typed")
    clock.now += HOUR                                       # it counts from the click alone
    started = clock.now
    click(page, 1, CLOCK)
    assert timers(page) == [None, "0 s", None] and height() > low   # for that note alone
    row = page.list.tree.topLevelItem(1)
    when = QLocale.system().toString(
        QDateTime.fromSecsSinceEpoch(int(started)), QLocale.FormatType.ShortFormat)
    assert row.toolTip(CLOCK) == f"Started on {when}"
    assert page.box.text() == "half typed" and listed(page) == ["first", LONG, "last"]
    clock.now += 12
    page._seconds.timeout.emit()
    assert timers(page) == [None, "12 s", None]
    click(page, 1, NOTE)
    enter(page, "changed")                                  # which leaves it alone
    assert AppSettings.get_sco_notes()[1] == {"text": "changed", "started": started}
    enter(page, "new")                                      # with none, over the other one
    clock.now += DAY + 3 * HOUR
    again = BlueprintDrawer()                               # the app was closed meanwhile
    assert timers(again.notes) == [None, None, "1 d 3 h", None]
    again.deleteLater()
    click(page, 2, CLOCK)
    assert timers(page) == [None] * 4 and AppSettings.get_sco_notes()[2] == {"text": "changed"}
    assert page.list.tree.topLevelItem(2).toolTip(CLOCK) == "Add a timer for this note"
    click(page, 2, CLOCK)
    assert timers(page)[2] == "0 s"                         # and not where it was


def test_a_click_on_a_clock_leaves_the_note_in_the_box(drawer):
    page = drawer.notes
    click(page, 0, NOTE)
    page.box.setText("something else")
    for number in (0, 1):
        click(page, number, CLOCK)
        assert listed(page) == ["[first]", LONG, "last"]
        assert page.box.text() == "something else" and page.box.hasFocus()
    enter(page, "changed")
    assert [note["text"] for note in AppSettings.get_sco_notes() if "started" in note] == [
        "changed", LONG]


@pytest.mark.parametrize("seconds,says", [
    (-HOUR, "0 s"), (0.9, "0 s"), (59.9, "59 s"), (MINUTE, "1 min 00 s"),
    (14 * MINUTE + 5, "14 min 05 s"), (HOUR - 1, "59 min 59 s"), (HOUR, "1 h 00 min"),
    (DAY - 1, "23 h 59 min"), (DAY, "1 d 0 h"), (12 * DAY + 6 * HOUR, "12 d 6 h"),
])
def test_a_timer_at_every_age(seconds, says):
    assert timer_text(seconds) == says


def test_a_timer_is_smaller_than_its_note(qapp):
    points, pixels = QFont("Segoe UI", 20), QFont("Segoe UI")
    pixels.setPixelSize(20)
    assert small(points).pointSizeF() == pytest.approx(18.4) and small(pixels).pixelSize() == 18


def test_the_timers_are_drawn_again_only_while_the_tab_shows(drawer):
    assert drawer.notes._seconds.isActive()
    drawer.open_section("minerals")
    settle()
    assert not drawer.notes._seconds.isActive()             # a tablet asks for them itself


@pytest.mark.parametrize("saved,left", [
    ("{", []), ("7", []), ('{"a": 1}', []),
    ('[1, null, "kept", {"started": 5}, {"text": 5}]', [{"text": "kept"}]),
    ('[{"text": "a", "started": "x"}, {"text": "b", "started": 0}]',
     [{"text": "a"}, {"text": "b"}]),
    ('[{"text": "a", "started": NaN}, {"text": "b", "started": 1e300}]',
     [{"text": "a"}, {"text": "b"}]),
    ('[{"text": "a", "started": 5, "else": 1}]', [{"text": "a", "started": 5}]),
])
def test_what_cannot_be_read_is_left_out(tmp_profile, saved, left):
    AppSettings.settings().setValue(AppSettings.SCO_NOTES, saved)
    assert AppSettings.get_sco_notes() == left


def test_a_backup_has_the_notes_and_smart_sync_does_not(tmp_profile):
    assert AppSettings.SCO_NOTES not in AppSettings.export_all_values()     # none empties none
    AppSettings.set_sco_notes(["mine"])
    assert AppSettings.SCO_NOTES in AppSettings.export_all_values()
    assert AppSettings.SCO_NOTES not in AppSettings.smart_sync_settings_values()


@pytest.mark.parametrize("undocked", [False, True])
def test_enter_gives_the_game_its_keyboard_back(qapp, tmp_profile, monkeypatch, undocked):
    overlay = ScoOverlay()
    overlay._hotkey = MagicMock()
    window = QWidget() if undocked else overlay.drawer
    monkeypatch.setattr(window, "isActiveWindow", lambda: True)
    if undocked:
        window.taken_from = 77
        monkeypatch.setattr(overlay.drawer, "windows", lambda: [overlay.drawer, window])
    else:
        overlay._focus_before_drawer = 77
    given = []
    monkeypatch.setattr(sco_overlay, "_mouse_button_held", lambda: False)
    monkeypatch.setattr(sco_overlay, "is_game_window", lambda hwnd: hwnd == 77)
    monkeypatch.setattr(sco_overlay, "give_focus_back", lambda hwnd: given.append(hwnd) or True)
    enter(overlay.drawer.notes, "Refining at CRU-L1")
    assert pump_until(lambda: given) and given == [77]


def test_a_tablet_reads_and_writes_notes(drawer, clock):
    page = drawer.notes

    def parts():
        """The box and the list as a tablet has them, and what its taps go to."""
        snapshot = Snapshot(drawer.colors)
        box, notes = snapshot.page_node(drawer.tablet_pages()["notes"])["kids"]
        return snapshot.targets, box, notes["items"]

    targets, box, rows = parts()
    assert NOTE_LENGTH == MAX_TEXT == page.box.maxLength()
    assert box["hint"] == "Add a note..." and [row["text"][0] for row in rows] == listed(page)
    assert {row["crossTip"] for row in rows} == {"Remove this note"}
    for kind in ("text", "submit"):
        assert apply_action(targets, {"path": box["id"], "kind": kind, "value": "from afar"})
    targets, box, rows = parts()
    assert apply_action(targets, {"path": rows[1]["id"], "kind": "click"})
    targets, box, rows = parts()
    assert box["text"] == "first"
    assert [row.get("picked") for row in rows] == [None, True, None, None]
    assert not page.box.hasFocus()                          # nobody types on the PC
    assert apply_action(targets, {"path": rows[2]["cross"], "kind": "click"})
    assert kept() == ["from afar", "first", "last"]
    page.box.setText("half typed")
    targets, box, rows = parts()
    assert (rows[0]["clockOn"], rows[0]["clockTip"]) == (False, "Add a timer for this note")
    assert apply_action(targets, {"path": rows[0]["clock"], "kind": "click"})
    targets, box, rows = parts()
    assert rows[0]["clockOn"] and rows[0]["under"] == "0 s" and "under" not in rows[1]
    assert box["text"] == "half typed"
    clock.now += 5 * MINUTE
    page.tick()                                             # as for a drawer that is closed
    assert parts()[2][0]["under"] == "5 min 00 s"
    AppSettings.set_sco_notes([])
    empty = BlueprintDrawer()
    node = Snapshot(empty.colors).page_node(empty.notes)["kids"][1]
    assert [(row["text"][0], "cross" in row, "clock" in row) for row in node["items"]] == [
        ("No notes yet.", False, False)]
    empty.deleteLater()


def test_a_note_shows_whole_at_any_width(drawer):
    """Qt keeps how tall a row was, so a long note was cut off when the tab first opened."""
    page, tree = drawer.notes, drawer.notes.list.tree
    enter(page, LINK)                                       # one word, longer than any line
    page._on_clicked(tree.topLevelItem(0), CLOCK)
    lines = {}
    for width in (280, 340, 620, 300):
        drawer._panel.setFixedWidth(width)
        settle()
        assert tree.viewport().width() < width
        metrics = QFontMetrics(tree.font())
        for number, text in enumerate(listed(page)):
            row = tree.visualRect(tree.model().index(number, NOTE))
            needs = metrics.boundingRect(
                QRect(0, 0, row.width() - 15, 1 << 20), int(Qt.TextFlag.TextWrapAnywhere), text)
            under = QFontMetrics(small(tree.font())).height() if text == LINK else 0
            assert row.height() >= needs.height() + under and needs.width() <= row.width()
            lines.setdefault(text, []).append(row.height())
    assert lines["first"] == [lines["first"][0]] * 4
    assert lines[LONG][0] >= lines[LONG][1] > lines[LONG][2] < lines[LONG][3]


def cell(page, number: int, column: int, state=QStyle.StateFlag.State_None) -> QImage:
    """A cell as the delegate draws it, on nothing."""
    tree = page.list.tree
    index = tree.model().index(number, column)
    option = QStyleOptionViewItem()
    option.font, option.state = tree.font(), state
    option.rect = QRect(0, 0, tree.columnWidth(column), tree.visualRect(index).height())
    image = QImage(option.rect.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    tree.itemDelegate().paint(painter, option, index)
    painter.end()
    return image


def drawn(page, number: int, column: int, color: str, state=QStyle.StateFlag.State_None) -> QRect:
    """Where a cell has something in *color*."""
    image, want, found = cell(page, number, column, state), QColor(color), QRect()
    for x in range(image.width()):
        for y in range(image.height()):
            dot = image.pixelColor(x, y)
            if dot.alpha() > 100 and all(abs(a - b) < 12 for a, b in zip(
                    dot.getRgb()[:3], want.getRgb()[:3])):
                found |= QRect(x, y, 1, 1)
    return found


@pytest.mark.parametrize("scale", [1, 2])
def test_what_a_note_looks_like(drawer, clock, monkeypatch, scale):
    monkeypatch.setattr(sco_notes, "scale_of", lambda widget: scale)
    page, colors = drawer.notes, drawer.colors
    AppSettings.set_sco_notes([
        "first", {"text": LONG, "started": clock.now - 2 * HOUR}, "last"])
    drawer.load_saved()
    page.list.tree.scheduleDelayedItemsLayout()
    settle()
    line, width = QFontMetrics(page.list.tree.font()).height(), page.list.tree.columnWidth(NOTE)
    bullet = drawn(page, 1, NOTE, colors.accent)
    text = drawn(page, 1, NOTE, colors.text)
    for side in (bullet.width(), bullet.height()):          # by where its middle falls
        assert 3 * scale <= side <= 4 * scale + 1
    assert 0 < bullet.left() and bullet.right() < BULLET_ROOM * scale <= text.left()
    first = sco_notes.EDGES[0] * scale + line / 2           # the middle of its first line
    assert abs(bullet.center().y() - first) <= 1
    assert text.height() > line and width / 2 < text.right() < width
    timer = drawn(page, 1, NOTE, colors.secondary)          # a smaller line under the last
    assert abs(timer.left() - text.left()) <= 2 and timer.top() > text.bottom() - line / 2
    assert timer.height() < line and drawn(page, 0, NOTE, colors.secondary).isNull()
    for number, color, solid in ((0, colors.secondary, False), (1, colors.accent, True)):
        face = drawn(page, number, CLOCK, color)
        room = cell(page, number, CLOCK).rect()
        for side in (face.width(), face.height()):
            assert 0 <= side - CLOCK_SIZE * scale <= scale + 1
        assert (face.center() - room.center()).manhattanLength() <= 2
        seen = max(cell(page, number, CLOCK).pixelColor(x, face.center().y()).alpha()
                   for x in range(room.width()))
        assert (seen > 200) == solid                        # dim while it is off
        up, down = (cell(page, number, CLOCK).pixelColor(
            face.center().x(), face.center().y() + way * scale).alpha() for way in (-2, 3))
        assert up > 50 and not down                         # its hands
    assert not drawn(page, 0, CLOCK, colors.accent, QStyle.StateFlag.State_MouseOver).isNull()
    for state, color, other in (
            (QStyle.StateFlag.State_None, colors.secondary, colors.accent),
            (QStyle.StateFlag.State_MouseOver, colors.accent, colors.secondary)):
        cross = drawn(page, 0, CROSS, color, state)
        room = QRect(0, 0, page.list.tree.columnWidth(CROSS), page.list.tree.visualRect(
            page.list.tree.model().index(0, CROSS)).height())
        for side in (cross.width(), cross.height()):
            assert 0 <= side - CROSS_SIZE * scale <= 2
        assert (cross.center() - room.center()).manhattanLength() <= 2
        assert drawn(page, 0, CROSS, other, state).isNull()
    assert drawn(page, 0, NOTE, colors.text, QStyle.StateFlag.State_MouseOver).isNull()
    for column in (NOTE, CLOCK, CROSS):                     # the note in the box
        for state, behind in ((QStyle.StateFlag.State_Selected, sco_notes.PICKED_ALPHA),
                              (QStyle.StateFlag.State_None, 0)):
            assert cell(page, 0, column, state).pixelColor(0, 0).alpha() == behind
    AppSettings.set_sco_notes([])
    drawer.load_saved()
    settle()
    for column in (NOTE, CLOCK, CROSS):                     # nothing but the line for no note
        assert drawn(page, 0, column, colors.accent, QStyle.StateFlag.State_MouseOver).isNull()
        assert drawn(page, 0, column, colors.secondary).isNull() == (column != NOTE)
