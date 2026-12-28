"""The String Editor's editor on its own (4.0.1): it shows what it is handed and
says what the user does with it. How the window answers is in
test_string_editor_tab.py."""
from dataclasses import replace

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QFocusEvent, QTextCursor, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu, QScrollArea, QWidget

from src.gui.string_editor_panel import StringEditorPanel, StringView
from src.utils.i18n import set_language
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

LONG = "Manufacturer: Aegis\\nA light fighter that is faster than it looks."
NAME = StringView(title="Dart", category="Ships", key="vehicle_NameAEGS_Gladius", text="Dart",
                  default="Aegis Gladius", status="Modified", edited=True,
                  parts=("name", "description"), favorite=True, order="01", preview="<b>list</b>")
TEXT = StringView(title="Dart", category="Ships", key="vehicle_DescAEGS_Gladius", text=LONG,
                  default=LONG + "\\nStock.", status="Enhanced", edited=False, part="description",
                  parts=("name", "description"), preview="<b>text</b>")


@pytest.fixture
def panel(qapp, english_ui):
    panel = StringEditorPanel()
    panel.typed = []
    panel.text_edited.connect(panel.typed.append)
    return panel


def _select(panel, words):
    cursor = panel.text.textCursor()
    at = panel.text.toPlainText().index(words)
    cursor.setPosition(at)
    cursor.setPosition(at + len(words), QTextCursor.MoveMode.KeepAnchor)
    panel.text.setTextCursor(cursor)


def _leave(panel, reason=Qt.FocusReason.OtherFocusReason):
    """The text box loses the focus."""
    QApplication.sendEvent(panel.text, QFocusEvent(QFocusEvent.Type.FocusOut, reason))


@pytest.fixture
def in_use(panel):
    """The panel on screen, high enough for all of it, with the focus in its
    text box and the text there marked. What is typed is answered as the window
    does: an emptied box has the stock text under it."""
    panel.text_edited.connect(lambda text: panel.update_string(
        replace(NAME, text=text.lstrip("*") or "Aegis Gladius")))
    panel.show_string(NAME)
    panel.resize(600, 900)
    panel.show()
    panel.activateWindow()
    assert QTest.qWaitForWindowActive(panel)
    panel.text.setFocus()
    assert panel.text.hasFocus()
    panel.text.selectAll()
    yield panel
    panel.close()


# The box's own menu is open, or the user is in another program, to copy what
# they are about to paste.
BACK_SOON = pytest.mark.parametrize("reason", [Qt.FocusReason.PopupFocusReason,
                                               Qt.FocusReason.ActiveWindowFocusReason])


# -- what it shows ---------------------------------------------------------------------


def test_nothing_picked(panel):
    panel.show_string(NAME)
    panel.show_string(None)
    assert panel.title.text() == "(no row selected)"
    assert (panel.text.toPlainText(), panel.key_label.text(), panel.status.text()) == ("", "", "")
    assert not panel.text.isEnabled()
    assert panel._parts_row.isHidden() and panel._ship_row.isHidden()
    for button in (panel.copy_key_btn, panel.undo_btn, panel.reset_btn, panel.underline_btn):
        assert not button.isEnabled()
    assert panel.typed == []


def test_a_ships_name(panel):
    panel.show_string(NAME)
    assert panel.title.text() == "Dart" and panel.text.toPlainText() == "Dart"
    assert panel.key_label.text().replace("\u200b", "") == "Ships   ·   vehicle_NameAEGS_Gladius"
    assert panel.status.text() == "Modified" and "list" in panel.preview.toPlainText()
    # The stock name, short enough for a line of its own.
    assert not panel._default_row.isHidden() and panel.default_text.text() == "Aegis Gladius"
    assert panel.default_btn.isHidden()
    assert panel.favorite_btn.text() == "★ Remove from Favorites"
    assert panel.order_box.order() == "01" and panel.order_box.text() == "1"
    assert panel.part_buttons["name"].isChecked() and panel.part_buttons["short"].isHidden()
    panel.show_string(replace(NAME, favorite=False, order=""))
    assert panel.favorite_btn.text() == "★ Add to Favorites"
    assert panel.order_box.order() == "" and panel.order_box.text().strip() == ""


def test_line_breaks_are_real_ones_while_editing(panel):
    panel.show_string(TEXT)
    assert panel.text.toPlainText().split("\n")[0] == "Manufacturer: Aegis"
    assert panel.typed == []                # filling the box is no edit
    panel.text.moveCursor(QTextCursor.MoveOperation.End)
    panel.text.insertPlainText("\nMine.")
    assert panel.typed == [LONG + "\\nMine."]


def test_no_break_spaces_stay(panel):
    """The ship lists in mission texts are indented with them. Qt's own way to
    read the box gives plain spaces, which the game draws as none."""
    listed = "Hostiles:\\n\u00a0\u00a0\u00a0\u00a03x Cutlass"
    panel.show_string(replace(TEXT, text=listed))
    panel.text.moveCursor(QTextCursor.MoveOperation.End)
    panel.text.insertPlainText(" and more")
    assert panel.typed == [listed + " and more"]
    panel.update_string(replace(TEXT, text=listed + " and more"))
    panel.show_string(replace(TEXT, text=listed + " and more"))
    assert panel.undo_btn.isEnabled()           # the same text: the box was left alone
    QTest.keyClick(panel.text, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert panel.typed[-1].endswith(" and more\\n")


def test_a_string_on_its_own_has_no_parts_to_pick(panel):
    panel.show_string(replace(NAME, parts=("name",), favorite=None))
    assert panel._parts_row.isHidden() and panel._ship_row.isHidden()


def test_a_long_stock_text_is_behind_its_button(panel):
    panel.show_string(TEXT)
    assert not panel.default_btn.isHidden() and panel._default_row.isHidden()
    panel.text.insertPlainText("Mine. ")
    panel.default_btn.click()
    assert panel._boxes.currentWidget() is panel.default_box
    assert panel.default_box.toPlainText().endswith("\nStock.") and panel.default_box.isReadOnly()
    assert panel._text_label.text() == "Default Value"
    assert not panel.undo_btn.isEnabled() and not panel.reset_btn.isEnabled()
    panel.default_btn.click()
    # Looking at it costs nothing: what can be undone still can.
    assert panel._boxes.currentWidget() is panel.text
    assert panel._text_label.text() == "Custom Value" and panel.undo_btn.isEnabled()


def test_another_string_puts_the_stock_text_away(panel):
    panel.show_string(TEXT)
    panel.default_btn.click()
    panel.show_string(replace(TEXT, key="other"))
    assert panel._boxes.currentWidget() is panel.text


def test_a_stock_text_there_is_none_of_is_not_offered(panel):
    for view in (replace(NAME, default=""), replace(NAME, default="Dart")):
        panel.show_string(view)
        assert panel._default_row.isHidden() and panel.default_btn.isHidden()


def test_a_short_text_gets_a_low_box(panel):
    panel.show_string(NAME)
    low = panel._boxes.maximumHeight()
    panel.show_string(TEXT)
    assert low < 100 < panel._boxes.maximumHeight()


# -- what the user does ----------------------------------------------------------------


def test_the_same_text_again_leaves_the_box_and_its_undo_alone(panel):
    panel.show_string(NAME)
    panel.text.insertPlainText("My ")
    cursor = panel.text.textCursor().position()
    panel.show_string(replace(NAME, text="My Dart", favorite=False))
    assert panel.text.textCursor().position() == cursor and panel.undo_btn.isEnabled()
    panel.show_string(replace(NAME, text="From elsewhere"))
    assert panel.text.toPlainText() == "From elsewhere"
    assert not panel.undo_btn.isEnabled()


@BACK_SOON
def test_an_emptied_box_stays_empty_until_the_user_is_done(panel, reason):
    panel.show_string(NAME)
    panel.text.selectAll()
    QTest.keyClick(panel.text, Qt.Key.Key_Delete)
    assert panel.typed == [""]
    # The window answers with the text under the user's own.
    panel.update_string(replace(NAME, text="Aegis Gladius", edited=False))
    assert panel.text.toPlainText() == ""
    _leave(panel, reason)
    assert panel.text.toPlainText() == ""
    _leave(panel)
    assert panel.text.toPlainText() == "Aegis Gladius"
    assert panel.typed == [""]


@BACK_SOON
def test_a_star_and_a_number_typed_with_a_name_go_once_the_user_is_done(panel, reason):
    """They are the ship's own, with a button and a box for them."""
    panel.show_string(NAME)
    panel.text.selectAll()
    QTest.keyClicks(panel.text, "*05-Dart")
    panel.update_string(replace(NAME, text="Dart", order="05"))
    _leave(panel, reason)
    assert panel.text.toPlainText() == "*05-Dart"
    _leave(panel)
    assert panel.text.toPlainText() == "Dart"
    assert panel.typed[-1] == "*05-Dart"


def test_what_was_typed_can_still_be_undone_after_another_box(panel):
    """Leaving the box changes nothing where it says what the string is."""
    panel.show_string(TEXT)
    QTest.keyClicks(panel.text, "A")
    panel.update_string(replace(TEXT, text="A" + LONG, edited=True))
    _leave(panel)
    assert panel.undo_btn.isEnabled()


def test_the_same_string_shown_again_leaves_a_text_being_typed_alone(in_use):
    """A sort does that, and so does a blueprint found meanwhile, whose tag goes
    on the names. What is in the box is not what the string is, and stays."""
    QTest.keyClick(in_use.text, Qt.Key.Key_Delete)
    in_use.show_string(replace(NAME, text="Aegis Gladius", edited=False, order="07"))
    assert in_use.text.toPlainText() == "" and in_use.undo_btn.isEnabled()
    assert in_use.order_box.order() == "07"
    in_use.show_string(replace(NAME, text="From elsewhere"))
    assert in_use.text.toPlainText() == "From elsewhere"


def test_the_box_shows_what_the_string_is_once_it_is_back_in_the_tab(in_use):
    """Closing its window is the end of typing, and no focus goes anywhere."""
    in_use.set_popped_out(True)
    QTest.keyClick(in_use.text, Qt.Key.Key_Delete)
    in_use.set_popped_out(False)
    assert in_use.text.toPlainText() == "Aegis Gladius" and in_use.undo_btn.isEnabled()


@pytest.mark.parametrize("left", [False, True])
def test_one_click_on_undo_brings_back_a_text_emptied_by_mistake(in_use, left):
    """Also once the box shows the stock text in its place."""
    QTest.keyClick(in_use.text, Qt.Key.Key_Delete)
    if left:
        in_use.order_box.setFocus()
    assert in_use.text.toPlainText() == ("Aegis Gladius" if left else "")
    QTest.mouseClick(in_use.undo_btn, Qt.MouseButton.LeftButton)
    assert in_use.text.toPlainText() == in_use.typed[-1] == "Dart"
    assert in_use.text.hasFocus() is not left


def test_a_click_on_a_mark_leaves_the_selection_in_the_box(in_use):
    QTest.keyClicks(in_use.text, "*Dart")
    _select(in_use, "Dart")
    QTest.mouseClick(in_use.underline_btn, Qt.MouseButton.LeftButton)
    assert in_use.text.toPlainText() == "*<EM3>Dart</EM3>"
    _select(in_use, "Dart")
    QTest.mouseClick(in_use.highlight_btn, Qt.MouseButton.LeftButton)
    assert in_use.text.toPlainText() == "*<EM3><EM4>Dart</EM4></EM3>"


def test_the_text_boxes_menu_has_the_two_marks(panel, monkeypatch):
    """The tour sends people here for them."""
    opened = []
    monkeypatch.setattr(QMenu, "exec", lambda menu, at: opened.append((menu, at)))
    panel.show_string(TEXT)

    def marks():
        panel.text.customContextMenuRequested.emit(QPoint(7, 9))
        return {a.text(): a for a in opened[-1][0].actions()}

    assert not marks()["Underline"].isEnabled() and not marks()["Highlight"].isEnabled()
    # By the pointer, whose place is in the part that scrolls.
    assert opened[-1][1] == panel.text.viewport().mapToGlobal(QPoint(7, 9))
    _select(panel, "Aegis")
    marks()["Highlight"].trigger()
    assert panel.typed[-1] == LONG.replace("Aegis", "<EM4>Aegis</EM4>")
    _select(panel, "Manufacturer")
    marks()["Underline"].trigger()
    assert panel.typed[-1].startswith("<EM3>Manufacturer</EM3>")


def test_only_a_panel_with_nothing_picked_asks_to_pick_something(panel):
    panel.show_string(None)
    assert panel.text.placeholderText().startswith("Select a row")
    panel.show_string(replace(NAME, text="", default=""))
    assert panel.text.placeholderText() == ""


def test_a_speech_is_cut_at_a_word_for_the_title(panel):
    speech = "Welcome aboard, Captain. " * 20
    panel.show_string(replace(NAME, title=speech))
    title = panel.title.text()
    assert 70 < len(title) <= 91 and title.endswith("…")
    assert speech.startswith(title[:-1] + " ")
    key = "a_key_" * 30                         # nowhere to cut, and still cut
    panel.show_string(replace(NAME, title=key))
    assert panel.title.text().replace("\u200b", "") == key[:90] + "…"


def test_the_wheel_over_the_number_scrolls_on_unless_it_was_clicked(panel, qapp):
    def wheel():
        event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                            Qt.ScrollPhase.NoScrollPhase, False)
        panel.order_box.wheelEvent(event)
        return panel.order_box.value(), event.isAccepted()

    panel.show_string(NAME)
    assert wheel() == (1, False)
    panel.order_box.hasFocus = lambda: True
    assert wheel() == (2, True)


@pytest.fixture
def number(in_use):
    """The box for a ship's number, which has the focus and its 1 marked, with
    each one picked there answered as the window does."""
    box = in_use.order_box
    box.picked = []
    in_use.order_picked.connect(box.picked.append)
    in_use.order_picked.connect(
        lambda order: in_use.show_string(replace(in_use._view, order=order)))
    box.setFocus()
    box.selectAll()
    return box


@pytest.mark.parametrize("keys, order", [
    ("5", "05"), ("05", "05"), ("12", "12"), ("1234", "12"), ("1a2", "12"), ("a", "01"),
    ("0", ""), ("00", "00"), (" ", ""),
])
def test_a_number_counts_with_each_key(in_use, number, keys, order):
    """As a text does. It used to wait for Enter or a click somewhere else, and
    was lost when the app was closed before that."""
    QTest.keyClicks(number, keys)
    assert number.order() == order
    assert number.picked[-1:] == ([order] if order != "01" else [])
    in_use.text.setFocus()              # left, it reads as it always does
    assert number.text().strip() == (order.lstrip("0") or order)


def test_an_emptied_number_box_is_no_number(in_use, number):
    QTest.keyClick(number, Qt.Key.Key_Delete)
    assert number.picked == [""]
    in_use.text.setFocus()
    assert number.order() == "" and number.picked == [""]


@pytest.mark.parametrize("order, key, then", [
    ("", Qt.Key.Key_Up, "01"), ("", Qt.Key.Key_Down, ""), ("01", Qt.Key.Key_Down, ""),
    ("99", Qt.Key.Key_Up, "99"), ("", Qt.Key.Key_PageUp, "10"), ("05", Qt.Key.Key_PageDown, ""),
    ("00", Qt.Key.Key_Up, "01"), ("00", Qt.Key.Key_Down, ""),
], ids=["up from none", "down from none", "down from 1", "up from 99", "ten up", "ten down",
        "up from 00", "down from 00"])
def test_the_arrows_go_from_none_up_to_99(in_use, number, order, key, then):
    in_use.show_string(replace(NAME, order=order))
    QTest.keyClick(number, key)
    assert number.order() == then
    if then != order:                   # and the next key types over it
        assert number.lineEdit().selectedText() == number.text()


def test_a_ship_numbered_00_says_so_and_can_be_without(in_use, number):
    """The list had its 00 while the box was empty, and a 0 there did nothing."""
    in_use.show_string(replace(NAME, order="00"))
    assert number.text() == "00" and number.picked == []
    number.selectAll()
    QTest.keyClicks(number, "0")
    assert number.picked == [""]


def test_marks_go_round_the_selection(panel):
    panel.show_string(TEXT)
    assert not panel.highlight_btn.isEnabled()
    _select(panel, "light fighter")
    assert panel.highlight_btn.isEnabled()
    panel.highlight_btn.click()
    assert "A <EM4>light fighter</EM4> that" in panel.typed[-1]
    _select(panel, "Aegis\nA")
    panel.underline_btn.click()
    assert "<EM3>Aegis\\nA</EM3>" in panel.typed[-1]


def test_a_replaced_text_can_be_undone(panel):
    panel.show_string(NAME)
    panel.replace_text("Aegis Gladius")
    assert panel.typed == ["Aegis Gladius"]
    panel.undo_btn.click()
    assert panel.text.toPlainText() == "Dart" and panel.typed[-1] == "Dart"


def test_the_other_controls_say_what_was_pressed(panel):
    said = []
    panel.part_picked.connect(lambda part: said.append(part))
    panel.favorite_toggled.connect(lambda: said.append("star"))
    panel.order_picked.connect(lambda order: said.append(f"# {order}"))
    panel.reset_requested.connect(lambda: said.append("reset"))
    panel.copy_key_requested.connect(lambda: said.append("key"))
    panel.pop_out_requested.connect(lambda: said.append("out"))
    panel.show_string(NAME)
    assert said == []                       # showing a number is not picking one
    panel.part_buttons["description"].click()
    panel.favorite_btn.click()
    panel.order_box.set_order("07")
    panel.order_box.set_order("")
    panel.reset_btn.click()
    panel.copy_key_btn.click()
    panel.pop_out_btn.click()
    assert said == ["description", "star", "# 07", "# ", "reset", "key", "out"]


def test_tab_leaves_the_box(panel):
    panel.show_string(NAME)
    QTest.keyClick(panel.text, Qt.Key.Key_Tab)
    assert panel.text.toPlainText() == "Dart"


# -- size and language -----------------------------------------------------------------


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_it_fits_its_least_width_and_scrolls_only_down(qapp, english_ui, language):
    set_language(language)
    key = "northrock_bounty_fps_UGF_boss_nocivs_desc_001_" * 3
    panel = StringEditorPanel()
    panel.resize(panel.minimumWidth(), 200)
    panel.show_string(replace(TEXT, key=key, title=key, parts=("name", "short", "description"),
                              favorite=True))
    panel.show()
    qapp.processEvents()
    scroll = panel.findChild(QScrollArea)
    content = scroll.widget()
    assert scroll.verticalScrollBar().maximum() > 0
    assert content.width() == scroll.viewport().width()
    for child in content.findChildren(QWidget):
        if child.isVisible():
            right = child.mapTo(content, child.rect().topRight()).x()
            assert right <= content.width(), (type(child).__name__, right, content.width())
    assert panel._boxes.height() >= 60 and panel.preview.height() >= 60
    panel.hide()


def test_a_tall_panel_does_not_scroll(panel, qapp):
    panel.show_string(TEXT)
    panel.resize(600, 800)
    panel.show()
    qapp.processEvents()
    assert panel.findChild(QScrollArea).verticalScrollBar().maximum() == 0
    assert panel.preview.height() > panel._boxes.height() > 150
    panel.hide()


def test_popped_out_it_has_no_way_out_again(panel):
    panel.set_popped_out(True)
    assert panel.pop_out_btn.isHidden()
    panel.set_popped_out(False)
    assert not panel.pop_out_btn.isHidden()
