"""The ASOP tab (5.0.0) on its own, and in the window with the strings its
ships' names are kept in."""
import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QSize, Qt
from PyQt6.QtGui import QFontMetrics, QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton

from src.gui import asop_order_widgets
from src.gui.asop_order_tab import AsopOrderTab
from src.gui.asop_order_widgets import OWNED_ROLE, maker_pixmap
from src.gui.string_list import LIST_STAR
from src.gui.string_table_model import COL_STAR
from src.parser.ini_parser import parse_ini_file
from src.utils.asop_order import Fleet, ships_by_maker
from src.utils.i18n import set_language, tr
from src.utils.sco_themes import MAKER_LOGOS
from src.utils.settings import AppSettings
from src.utils.ship_sort_prefix import MARKER, NUMBER, SPACES
from tests.gui_window import build_main_window, retire_main_window, seed_strings
from tests.layout_languages import LAYOUT_LANGUAGES
from tests.real_font import real_font

pytestmark = pytest.mark.unit

ASGARD, HYUN, PROSPECTOR, GALAXY, GLADIUS = (f"vehicle_Name{code}" for code in (
    "ANVL_Asgard", "GAMA_Hyun", "MISC_Prospector", "RSI_Galaxy", "AEGS_Gladius"))
STOCK = {ASGARD: "Anvil Asgard", HYUN: "Gatac Hyun", PROSPECTOR: "MISC Prospector",
         GALAXY: "RSI Galaxy", GLADIUS: "Aegis Gladius"}


def _fleet(texts=(), owned=(), style=""):
    texts = dict(texts)
    return Fleet({key: (name, texts.get(key, "")) for key, name in STOCK.items()},
                 owned, "*", style)


@pytest.fixture
def make_tab(qapp, english_ui):
    tabs = []

    def make(fleet=None, size=(1240, 760)):
        tab = AsopOrderTab()
        tabs.append(tab)
        tab.heard = []
        tab.fleet_changed.connect(lambda: tab.heard.append(tab.fleet.in_game()))
        tab.resize(*size)
        tab.show()
        tab.set_fleet(fleet or _fleet({GALAXY: "   RSI Galaxy", ASGARD: "  My Asgard",
                                       HYUN: " Gatac Hyun"}, {GLADIUS}), ships_by_maker(STOCK))
        for _ in range(4):
            qapp.processEvents()
        return tab

    yield make
    for tab in tabs:
        tab.hide()
        tab.deleteLater()


def _send(widget, kind, where, held=Qt.MouseButton.LeftButton):
    button = (Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove
              else Qt.MouseButton.LeftButton)
    QApplication.sendEvent(widget, QMouseEvent(
        kind, QPointF(widget.mapFromGlobal(where)), QPointF(where), button, held,
        Qt.KeyboardModifier.NoModifier))


def _drag(tab, source, start, to, let_go=True):
    _send(source, QEvent.Type.MouseButtonPress, start)
    _send(source, QEvent.Type.MouseMove, to)
    if let_go:
        _send(source, QEvent.Type.MouseButtonRelease, to, Qt.MouseButton.NoButton)


def _above(tab, key):
    return tab._cards[key].mapToGlobal(QPoint(200, 4))


class TestTheList:
    def test_the_cards_stand_as_the_game_has_the_ships(self, make_tab):
        tab = make_tab()
        cards = [widget.key for widget in tab._shown if hasattr(widget, "key")]
        assert cards == [GALAXY, ASGARD, HYUN, GLADIUS]
        tops = [tab._cards[key].y() for key in cards]
        assert tops == sorted(tops) and len(set(tops)) == 4
        name = tab._cards[ASGARD].name
        assert (name.front, name.name, name.stock) == ("  ", "My Asgard", "Anvil Asgard")
        assert tab._favorites_head.text() == "Favorites (3)"
        assert tab._others_head.text() == "Other ships, A to Z (1)"

    def test_a_new_player_is_told_what_to_do(self, make_tab):
        tab = make_tab(_fleet())
        assert tab._shown == [tab._empty] and tab._empty.isVisible()
        tab.maker_list.add_clicked.emit(HYUN)
        assert not tab._empty.isVisible() and tab.heard == [["Gatac Hyun"]]

    def test_the_star(self, make_tab):
        tab = make_tab()
        tab._cards[GLADIUS].star.click()
        assert tab.fleet.favorites == [GALAXY, ASGARD, HYUN, GLADIUS]
        tab._cards[GALAXY].star.click()
        assert tab.fleet.others == [GALAXY]
        assert tab._cards[GALAXY].star.text() == "☆"

    @pytest.mark.parametrize("key, over, order", [
        (HYUN, GALAXY, [HYUN, GALAXY, ASGARD]), (GLADIUS, ASGARD, [GALAXY, GLADIUS, ASGARD, HYUN])])
    def test_a_card_goes_where_it_is_dropped(self, make_tab, key, over, order):
        tab = make_tab()
        start = tab._cards[key].mapToGlobal(QPoint(200, 30))
        _drag(tab, tab._cards[key], start, _above(tab, over), let_go=False)
        assert tab._ghost.isVisible() and tab._drop_line.isVisible() and tab.heard == []
        _send(tab._cards[key], QEvent.Type.MouseButtonRelease, _above(tab, over),
              Qt.MouseButton.NoButton)
        assert tab.fleet.favorites == order and len(tab.heard) == 1
        assert not tab._ghost.isVisible() and not tab._drop_line.isVisible()
        assert not tab._scroll_timer.isActive()

    def test_a_favorite_dropped_below_is_none_any_more(self, make_tab):
        tab = make_tab()
        card = tab._cards[ASGARD]
        _drag(tab, card, card.mapToGlobal(QPoint(200, 30)),
              tab._cards[GLADIUS].mapToGlobal(QPoint(200, 30)))
        assert tab.fleet.favorites == [GALAXY, HYUN] and tab.fleet.text(ASGARD) == "My Asgard"

    def test_dropped_off_the_list_or_where_it_was_nothing_changes(self, make_tab):
        tab = make_tab()
        card = tab._cards[GALAXY]
        start = card.mapToGlobal(QPoint(200, 30))
        _drag(tab, card, start, tab.maker_list.mapToGlobal(QPoint(50, 50)))
        _drag(tab, card, start, _above(tab, ASGARD))
        assert tab.heard == [] and tab.fleet.favorites[0] == GALAXY

    def test_a_drop_once_other_strings_were_loaded(self, make_tab, slot_errors):
        """They can be a channel's that has not that ship."""
        tab = make_tab()
        card = tab._cards[GALAXY]
        _drag(tab, card, card.mapToGlobal(QPoint(200, 30)), _above(tab, HYUN), let_go=False)
        tab.set_fleet(Fleet({HYUN: (STOCK[HYUN], " Gatac Hyun")}, (), "*"), ships_by_maker(
            {HYUN: STOCK[HYUN]}))
        _send(card, QEvent.Type.MouseButtonRelease, _above(tab, HYUN), Qt.MouseButton.NoButton)
        assert slot_errors == [] and tab.heard == [] and not tab._ghost.isVisible()
        assert tab.fleet.keys() == [HYUN]

    def test_a_ship_dragged_over_from_the_makers(self, make_tab):
        tab = make_tab()
        tree, item = tab.maker_list, tab.maker_list._ships[PROSPECTOR]
        item.parent().setExpanded(True)
        QApplication.processEvents()
        start = tree.viewport().mapToGlobal(tree.visualItemRect(item).center())
        _drag(tab, tree.viewport(), start, _above(tab, GALAXY))
        assert tab.fleet.favorites[0] == PROSPECTOR
        assert item.data(1, OWNED_ROLE) is True

    def test_undo_brings_a_ship_back_to_its_place(self, make_tab):
        """Though another was added meanwhile."""
        tab = make_tab()
        tab._cards[ASGARD].remove_btn.click()
        assert ASGARD not in tab.fleet and tab._undo_bar.isVisible()
        assert tab._undo_label.text() == "My Asgard removed"
        tab.maker_list.add_clicked.emit(PROSPECTOR)
        tab.undo_btn.click()
        assert tab.fleet.favorites == [GALAXY, ASGARD, HYUN]
        assert tab.fleet.own_name(ASGARD) == "My Asgard" and PROSPECTOR in tab.fleet
        assert not tab._undo_bar.isVisible()

    def test_undo_goes_after_a_while(self, make_tab):
        tab = make_tab()
        tab._cards[ASGARD].remove_btn.click()
        tab._undo_timer.timeout.emit()
        assert not tab._undo_bar.isVisible() and ASGARD not in tab.fleet


class TestRename:
    def _typed(self, tab, key, text):
        card = tab._cards[key]
        card.rename_btn.click()
        card.box.setText(text)
        return card

    def test_enter_keeps_the_name_and_the_place(self, make_tab):
        tab = make_tab()
        card = self._typed(tab, GALAXY, "  Zeus ")
        assert card.reset_btn is None and not card.star.isVisible()
        QTest.keyClick(card.box, Qt.Key.Key_Return)
        assert tab.fleet.own_name(GALAXY) == "Zeus" and tab.fleet.favorites[0] == GALAXY
        assert card.box is None and card.star.isVisible()

    @pytest.mark.parametrize("how", ["escape", "cancel"])
    def test_escape_and_cancel_keep_nothing(self, make_tab, how):
        tab = make_tab()
        card = self._typed(tab, GALAXY, "Zeus")
        if how == "escape":
            QTest.keyClick(card.box, Qt.Key.Key_Escape)
        else:
            assert card.cancel_btn.text() == "Cancel"
            card.cancel_btn.click()
        assert card.box is None and tab.heard == []

    def test_the_games_name_again(self, make_tab):
        tab = make_tab()
        card = tab._cards[ASGARD]
        card.rename_btn.click()
        card.reset_btn.click()
        assert tab.fleet.text(ASGARD) == " Anvil Asgard"


class TestTheOrder:
    def test_each_way(self, make_tab):
        tab = make_tab()
        assert tab.style_buttons.current() == SPACES and not tab.marker_picker.isVisible()
        tab.style_buttons._buttons[NUMBER].click()
        assert tab.fleet.in_game()[:3] == ["01-RSI Galaxy", "02-My Asgard", "03-Gatac Hyun"]
        tab.style_buttons._buttons[MARKER].click()
        assert tab.fleet.in_game()[:3] == ["*Gatac Hyun", "*My Asgard", "*RSI Galaxy"]
        assert tab.marker_picker.isVisible()
        # They go A to Z, so there is nothing to drag, but for the others.
        assert [tab._cards[key]._movable for key in (GALAXY, GLADIUS)] == [False, True]
        at = tab.marker_picker.findData("!")
        tab.marker_picker.setCurrentIndex(at)
        tab.marker_picker.activated.emit(at)
        assert tab.fleet.text(HYUN) == "!Gatac Hyun"

    def test_the_card_offers_apply_only_when_it_is_due(self, make_tab):
        tab = make_tab()
        seen = []
        tab.apply_requested.connect(lambda: seen.append(True))
        for due in (None, False):
            tab.set_apply_due(due)
            tab.apply_btn.click()
        assert seen == []
        tab.set_apply_due(True)
        assert tab._card_title.text() == "Unapplied Changes" and tab._card_line.isVisible()
        tab.apply_btn.click()
        assert seen == [True]


class TestTheMakers:
    def test_a_search_finds_ships_and_makers(self, make_tab):
        tab = make_tab()

        def found():
            return [key for key, item in tab.maker_list._ships.items()
                    if not item.isHidden() and not item.parent().isHidden()]

        tab.search.setText("gal rsi")
        assert found() == [GALAXY] and tab.maker_list._ships[GALAXY].parent().isExpanded()
        tab.search.setText("interplanetary x")
        assert found() == [] and tab._nothing_found.isVisible()
        tab.search.setText("")
        assert len(found()) == 5 and not tab._nothing_found.isVisible()
        assert not tab.maker_list._ships[GALAXY].parent().isExpanded()

    def test_only_the_plus_adds_and_only_once(self, make_tab):
        tab = make_tab()
        item = tab.maker_list._ships[PROSPECTOR]
        tab.maker_list.itemClicked.emit(item, 0)
        assert tab.heard == []
        tab.maker_list.itemClicked.emit(item, 1)
        tab.maker_list.itemClicked.emit(item, 1)
        assert len(tab.heard) == 1 and tab.fleet.others == [GLADIUS, PROSPECTOR]


@pytest.mark.parametrize("light", [False, True])
def test_mirais_sign_keeps_its_characters_on_a_light_theme(qapp, monkeypatch, light):
    """It has a logo of its own for one. The white ones are all dark there."""
    monkeypatch.setattr(asop_order_widgets, "is_light", lambda _palette: light)
    mirai = next(logo for logo in MAKER_LOGOS if logo.id == "mirai")
    picture = maker_pixmap(mirai, QSize(120, 40)).toImage()
    solid = [color for color in (picture.pixelColor(x, y) for x in range(picture.width())
                                 for y in range(picture.height())) if color.alpha() > 200]
    sign, name = solid[:len(solid) // 4], solid[len(solid) // 2:]           # from the left
    assert any(color.red() > 200 and color.green() < 60 for color in sign)
    assert any(color.lightness() > 230 and color.saturation() < 40 for color in sign)
    assert all((color.lightness() < 60) is light for color in name)


class TestThePreview:
    @pytest.fixture
    def preview(self, make_tab):
        tab = make_tab()
        tab.set_fleet(tab.fleet, tab._makers, {"ShipSelector_Header_Main": "Flottenmanager"})
        tab.preview_btn.click()
        yield tab._preview
        tab._preview.close()

    def test_it_has_the_ships_in_the_games_order_and_words(self, preview):
        assert preview.isVisible()
        assert preview.list.texts == [
            "   RSI Galaxy", "  My Asgard", " Gatac Hyun", "Aegis Gladius"]
        assert preview.top.title == "FLOTTENMANAGER"
        assert preview.top.heads[:2] == ["VEHICLE", "LOCATION"]

    @pytest.mark.parametrize("how", ["x", "escape", "off it"])
    def test_every_way_to_close_it(self, preview, how):
        if how == "x":
            preview.close_btn.click()
        elif how == "escape":
            QTest.keyClick(preview, Qt.Key.Key_Escape)
        else:
            _send(preview, QEvent.Type.MouseButtonPress, preview.mapToGlobal(QPoint(-20, 30)))
            # Set at the press, or what is there would be clicked too.
            assert preview.testAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        assert not preview.isVisible()

    def test_its_x_is_in_the_middle_of_the_bar(self, preview):
        """With as much room over it as under it and beside it."""
        picture = preview.grab().toImage()
        x = preview.close_btn.geometry().translated(preview.top.pos())
        dark = picture.pixelColor(x.left() - 20, x.center().y())

        def room(at, step):
            return next(n for n in range(100) if picture.pixelColor(at + step * (n + 1)) != dark)

        over = room(QPoint(x.center().x(), x.top()), QPoint(0, -1))
        under = room(QPoint(x.center().x(), x.bottom()), QPoint(0, 1))
        beside = room(QPoint(x.right(), x.center().y()), QPoint(1, 0))
        assert over == under == beside > 20

    def test_a_click_in_it_keeps_it(self, preview):
        QTest.mouseClick(preview.list, Qt.MouseButton.LeftButton)
        assert preview.isVisible()


@pytest.mark.parametrize("find", [
    lambda tab: tab.help_btn, lambda tab: tab._cards[GALAXY].star,
    lambda tab: tab._cards[GLADIUS].star, lambda tab: tab._cards[GALAXY].remove_btn,
    lambda tab: tab._preview.close_btn], ids=["help", "star", "no star", "x", "preview x"])
def test_each_sign_is_in_the_middle_of_its_button(make_tab, find):
    with real_font("segoeui.ttf", "seguisym.ttf"):
        tab = make_tab()
        tab.open_preview()
        button = find(tab)
        written = button.grab().toImage()
        button.setText("")
        empty = button.grab().toImage()
        tab._preview.close()
    ink = [(x, y) for x in range(written.width()) for y in range(written.height())
           if written.pixelColor(x, y) != empty.pixelColor(x, y)]
    for places, size in zip(zip(*ink), (written.width(), written.height())):
        assert len(set(places)) > 4
        assert abs(min(places) + max(places) + 1 - size) <= 1      # half a pixel


@pytest.mark.parametrize("due", [True, False])
@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_the_preview_button_is_right_under_apply(make_tab, language, due):
    set_language(language)
    tab = make_tab()
    tab.set_apply_due(due)
    QApplication.processEvents()
    edges = [[button.mapTo(tab, QPoint(x, 0)).x() for x in (0, button.width())]
             for button in (tab.apply_btn, tab.preview_btn)]
    assert edges[0] == edges[1]


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_nothing_is_cut_off(make_tab, language):
    set_language(language)
    tab = make_tab(size=(1100, 640))
    tab.set_apply_due(True)
    tab._cards[ASGARD].rename_btn.click()
    QApplication.processEvents()
    for button in tab.findChildren(QPushButton):
        if button.isVisible() and button.text():
            assert button.width() >= QFontMetrics(button.font()).horizontalAdvance(button.text())
    for label in (tab._head_star, tab._head_actions, tab._order_label, tab._undo_label):
        assert label.width() >= label.fontMetrics().horizontalAdvance(label.text()), label.text()
    # The star and the buttons are under their headings.
    for part, head in ((tab._cards[HYUN].star, tab._head_star),
                       (tab._cards[HYUN].actions, tab._head_actions)):
        middles = [w.mapTo(tab, w.rect().center()).x() for w in (part, head)]
        assert abs(middles[0] - middles[1]) <= 2


# -- in the window -------------------------------------------------------------------------

@pytest.fixture
def window(qapp, tmp_path, monkeypatch, english_ui):
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    seed_strings(f"{GALAXY}=*01-RSI Galaxy\n{ASGARD}=*02-My Asgard\n",
                 "".join(f"{key}={name}\n" for key, name in STOCK.items()) + "k_one=One\n")
    win.show()
    win.tabs.setCurrentIndex(win._asop_order_tab_index)
    win.perform_merge_and_reload()
    try:
        yield win
    finally:
        retire_main_window(win)


def _text(window, key):
    return next(e.custom_value for e in window.entries if e.key == key)


def _star_in_editor(window, key):
    row = window._list_model.row_of_entry(window._ship_rows[key])
    window._on_list_cell_clicked(window._list_model.index(row, LIST_STAR))
    return window._list_model.data(window._list_model.index(row, LIST_STAR))


class TestInTheWindow:
    def test_it_opens_with_what_was_changed_before(self, window):
        """And writes nothing by that."""
        tab = window.asop_order_tab
        assert tab.fleet.keys() == [GALAXY, ASGARD] and tab.fleet.style == NUMBER
        assert _text(window, GALAXY) == "*01-RSI Galaxy"
        assert window._snapshot_pending_user_edits() == {}
        assert AppSettings.get_asop_ships() == {GALAXY, ASGARD}

    def test_a_change_is_in_the_strings_and_saved(self, window):
        tab = window.asop_order_tab
        tab.style_buttons._buttons[SPACES].click()
        tab._on_add(HYUN)
        tab._cards[HYUN].star.click()
        assert [_text(window, key) for key in (GALAXY, ASGARD, HYUN)] == [
            "   RSI Galaxy", "  My Asgard", " Gatac Hyun"]
        window._edits_timer.stop()
        window._edits_timer.timeout.emit()
        assert parse_ini_file(AppSettings.get_user_ini_path(), strip_values=False) == {
            GALAXY: "   RSI Galaxy", ASGARD: "  My Asgard", HYUN: " Gatac Hyun"}
        window.perform_merge_and_reload()
        assert tab.fleet.favorites == [GALAXY, ASGARD, HYUN] and tab.fleet.style == SPACES

    def test_a_digit_that_an_older_version_had_as_the_marker(self, window):
        """Both tabs tell it from the start of a name, and show the same."""
        AppSettings.settings().setValue(AppSettings.FAVORITE_PREFIX, "3")
        seed_strings(f"{GALAXY}=3RSI Galaxy\n{ASGARD}=300i Mine\n",
                     "".join(f"{key}={name}\n" for key, name in STOCK.items()))
        window.perform_merge_and_reload()
        tab = window.asop_order_tab
        assert (tab.fleet.favorites, tab.fleet.others) == ([GALAXY], [ASGARD])
        for key, star, name in ((GALAXY, "★", "RSI Galaxy"), (ASGARD, "☆", "300i Mine")):
            row = window._ship_rows[key]
            assert window._model.data(window._model.index(row, COL_STAR)) == star
            assert window._list_model.name_of_entry(row) == window._string_view_of(row).text == name
            assert window._string_view_of(row).favorite == (star == "★")
        tab._cards[GALAXY].star.click()
        assert (_text(window, GALAXY), _text(window, ASGARD)) == ("", "300i Mine")

    def test_the_full_table_keeps_its_place_through_a_change(self, window):
        resets = []
        window._model.modelReset.connect(lambda: resets.append(True))
        window.asop_order_tab._cards[GALAXY].star.click()
        assert resets == [] and _text(window, GALAXY) == ""

    def test_the_star_is_one_and_the_same_in_the_string_editor(self, window):
        tab = window.asop_order_tab
        assert _star_in_editor(window, HYUN) == "★"
        assert tab.fleet.favorites == [GALAXY, ASGARD, HYUN]
        tab._cards[GALAXY].star.click()
        row = window._list_model.row_of_entry(window._ship_rows[GALAXY])
        assert window._list_model.data(window._list_model.index(row, LIST_STAR)) == "☆"
        # A ship the list has shown stays in it without its star.
        assert _star_in_editor(window, HYUN) == "☆" and tab.fleet.others == [HYUN, GALAXY]

    def test_another_marker_is_known_to_the_string_editor(self, window):
        tab = window.asop_order_tab
        tab.style_buttons._buttons[MARKER].click()
        tab._on_add(GLADIUS)
        at = tab.marker_picker.findData("!")
        tab.marker_picker.setCurrentIndex(at)
        tab.marker_picker.activated.emit(at)
        assert _text(window, GALAXY) == "!RSI Galaxy"
        row = window._list_model.row_of_entry(window._ship_rows[GALAXY])
        assert window._list_model.data(window._list_model.index(row, LIST_STAR)) == "★"

    def test_removed_a_ship_is_gone_for_good(self, window):
        """Once strings are loaded again, which can be another channel's, and Undo
        would put it in that one's list."""
        window.asop_order_tab._cards[ASGARD].remove_btn.click()
        assert window.asop_order_tab._undo_bar.isVisible()
        assert _text(window, ASGARD) == "" and _text(window, GALAXY) == "01-RSI Galaxy"
        assert AppSettings.get_asop_ships() == {GALAXY}
        window.perform_merge_and_reload()
        assert window.asop_order_tab.fleet.keys() == [GALAXY]
        assert not window.asop_order_tab._undo_bar.isVisible()

    def test_a_reset_in_the_string_editor_closes_the_gap(self, window):
        window.reset_to_original(window._ship_rows[GALAXY])
        assert (_text(window, GALAXY), _text(window, ASGARD)) == ("", "01-My Asgard")

    def test_the_tour_has_a_step_for_it(self, window):
        titles = [step.title for step in window._build_tutorial_steps()]
        assert "7. ASOP" in titles and titles.index("7. ASOP") == 7
        AppSettings.set_feature_on(AppSettings.FEATURE_ASOP_ORDER, False)
        assert window._tour_step_switched_off("asop_order")

    def test_it_says_the_same_in_another_language(self, window):
        set_language("german")
        window.retranslate_ui()
        tab = window.asop_order_tab
        assert tab._others_head.text() == tr("asop_order.others_head", count=0)
