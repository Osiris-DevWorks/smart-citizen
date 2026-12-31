"""The Blueprint Tracker tab's layout (4.0.1): a card that says how far along the
player is, one row of filters, and the two lists with a column for what each
blueprint is and one for its missions. A first start shows what to do first.

Nothing was taken away: every control of the old page is on the new one and
does what it did (Apply Owned Tags, which went and came back, in
test_apply_owned_tags_button.py), and a move no longer draws both lists again.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest
from PyQt6.QtCore import QDateTime, QLocale, QPoint, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QAbstractButton, QApplication, QBoxLayout, QComboBox, QGroupBox, QLabel, QLineEdit, QPushButton,
    QScrollArea, QStyle, QStyleOptionComboBox, QTreeWidget, QWidget,
)

from src.gui.blueprint_tracker_tab import BlueprintTrackerTab
from src.gui.blueprint_tracker_widgets import BlueprintList, ProgressRing
from src.gui.tab_pieces import WARNING_COLOR, RowPicker, edge_color, wrapped_tip
from src.gui.theme import (
    THEME_DARK, THEME_LIGHT, THEME_ODW, THEME_SCLE, _palette_for, get_title_color,
)
from src.utils import i18n
from src.utils.blueprint_meta import FACET_ATTRS, BlueprintItem, build_blueprint_metadata
from src.utils.i18n import tr
from src.utils.json_settings import JsonSettings
from src.utils.settings import AppSettings
from tests.event_loop import pump_until_still
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parent.parent
THEMES = (THEME_SCLE, THEME_LIGHT, THEME_DARK, THEME_ODW)
LANGUAGES = sorted(
    path.parent.name for path in REPO.glob("languages/*/ui.json")
    if "blueprint_tracker" in json.loads(path.read_text(encoding="utf-8")))
NAME, TYPE, MISSIONS = BlueprintList.NAME, BlueprintList.TYPE, BlueprintList.MISSIONS


def _item(name, missions=(), kind=None, cls=None, size=None, grade=None, tagged=""):
    return BlueprintItem(name, frozenset(missions), kind, cls, size, grade, tagged)


META = {item.name: item for item in (
    _item("5CA 'Akura'", {"Crew Wanted", "Salvage Job"}, "Shield", "Civilian", "3", "C",
          "5CA 'Akura' [CIV-S3-C]"),
    _item("AllStop", {"Salvage Job"}, "Shield", "Military", "0", "A"),
    _item("Agni", {"Crew Wanted", "Salvage Job", "Zeta Run"}, "Quantum Drive", "Industrial", "10",
          "B"),
    _item("Bolide", {"Crew Wanted"}, "Power Plant", "Military", "2", "B"),
    _item("P4-AR Rifle", {"Crew Wanted", "Zeta Run"}, "FPS Weapon"),
    _item("Antium Arms", {"Zeta Run"}, "Armor"),
    _item("abrade Scraper Module", {"Salvage Job"}, "Other"),
    _item("Unlisted Thing", kind="Other"),
)}
BY_NAME = sorted(META, key=str.lower)
# The app before any mission has its list: with nothing loaded, and as every
# load leaves it, with the blueprints the app itself declares.
DECLARED = build_blueprint_metadata([])
before_a_list = pytest.mark.parametrize("meta", [{}, DECLARED], ids=["nothing loaded", "no list"])


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """Settings of this test's own, in English."""
    monkeypatch.setattr(AppSettings, "_backend", JsonSettings(tmp_path / "config.json"))
    i18n.set_language("english")
    yield tmp_path
    i18n.set_language("english")


@pytest.fixture
def make_tab(qapp, profile):
    """A tab with *owned* saved and *meta* loaded, as a load leaves it."""
    made = []

    def make(meta=META, owned=(), width=1400, height=800) -> BlueprintTrackerTab:
        AppSettings.set_owned_items(set(owned))
        tab = BlueprintTrackerTab()
        made.append(tab)
        tab.set_blueprint_items(meta)
        tab.resize(width, height)
        tab.show()
        qapp.processEvents()
        return tab
    yield make
    for tab in made:
        tab.hide()
        tab.deleteLater()


@pytest.fixture
def theme(profile, monkeypatch):
    """Gives the code a theme's colors, and a tab its palette. Not the app:
    that draws every window the run has made so far again, which took minutes."""
    def use(name, tab=None):
        AppSettings.set_theme(name)
        palette = _palette_for(name)
        monkeypatch.setattr(QApplication, "palette", staticmethod(lambda *_args: palette))
        if tab is not None:
            tab.setPalette(palette)
            tab.refresh_styles()
    return use


def _names(lst) -> list:
    return [row.name() for row in lst.shown()]


def _row(lst, name):
    return next(row for row in lst.rows() if row.name() == name)


def _lists(tab) -> tuple:
    return tab._blueprints_available_list, tab._blueprints_owned_list


def _signals(tab) -> list:
    """Every signal the tab sends from now on, by name."""
    sent = []
    for name in ("owned_items_changed", "scan_logs_requested", "apply_owned_requested",
                 "generate_requested"):
        getattr(tab, name).connect(lambda name=name: sent.append(name))
    return sent


# -- nothing was lost ---------------------------------------------------------

class TestEveryControlIsStillThere:
    def test_the_buttons_do_what_they_did(self, make_tab, monkeypatch):
        done = []
        for name in ("_export_owned_blueprints", "_import_owned_blueprints"):
            monkeypatch.setattr(BlueprintTrackerTab, name,
                                lambda self, *_args, name=name: done.append(name))
        tab = make_tab()
        sent = _signals(tab)
        for button in (tab._scan_logs_btn, tab._export_owned_btn, tab._import_owned_btn):
            assert button.isVisible()
            button.click()
        assert sent == ["scan_logs_requested"]
        assert done == ["_export_owned_blueprints", "_import_owned_blueprints"]
        # Greyed out until the Owned set changes, as it was.
        assert tab._apply_owned_btn.isVisible() and not tab._apply_owned_btn.isEnabled()

    def test_the_tick_boxes_save_what_they_did(self, make_tab):
        tab = make_tab()
        assert not tab._auto_scan_popup_checkbox.isEnabled()
        tab._auto_scan_startup_checkbox.click()
        assert AppSettings.get_auto_scan_blueprints_enabled()
        assert tab._auto_scan_popup_checkbox.isEnabled()
        tab._auto_scan_popup_checkbox.click()
        assert AppSettings.get_auto_scan_show_popup_enabled()
        tab._blueprints_show_tags.click()
        assert AppSettings.get_blueprint_show_tags()
        assert not tab.is_force_rescan_checked()
        tab._force_rescan_checkbox.click()
        assert tab.is_force_rescan_checked()
        tab.reset_force_rescan_checkbox()
        assert not tab.is_force_rescan_checked()

    def test_a_start_shows_the_saved_ticks(self, profile, make_tab):
        AppSettings.set_auto_scan_blueprints_enabled(True)
        AppSettings.set_auto_scan_show_popup_enabled(True)
        AppSettings.set_blueprint_show_tags(True)
        tab = make_tab()
        assert all(box.isChecked() and box.isEnabled() for box in (
            tab._auto_scan_startup_checkbox, tab._auto_scan_popup_checkbox,
            tab._blueprints_show_tags))

    def test_every_text_of_the_old_page_is_word_for_word(self, make_tab):
        """The old page's labels and tips, whose wording the player kept."""
        tab = make_tab()
        for widget, text, tip in (
                (tab._scan_logs_btn, "scan_logs_btn", "scan_logs_tooltip"),
                (tab._apply_owned_btn, "apply_owned_tag_btn", "apply_owned_tag_tooltip_disabled"),
                (tab._force_rescan_checkbox, "force_rescan_checkbox", "force_rescan_tooltip"),
                (tab._auto_scan_startup_checkbox, "auto_scan_startup_checkbox",
                 "auto_scan_startup_tooltip"),
                (tab._auto_scan_popup_checkbox, "auto_scan_popup_checkbox",
                 "auto_scan_popup_tooltip"),
                (tab._export_owned_btn, "export_owned_btn", "export_owned_tooltip"),
                (tab._import_owned_btn, "import_owned_btn", "import_owned_tooltip")):
            assert widget.text() == tr(f"blueprint_tracker.{text}")
            assert widget.toolTip() == wrapped_tip(tr(f"blueprint_tracker.{tip}"))
        assert tab._blueprints_search.placeholderText() == tr(
            "enhancements.blueprints_search_placeholder")
        assert tab._blueprints_show_tags.text() == tr("enhancements.blueprints_show_tags_checkbox")
        assert tab._blueprints_add_btn.toolTip() == tr("enhancements.blueprints_add_tooltip")
        assert tab._blueprints_remove_btn.toolTip() == tr("enhancements.blueprints_remove_tooltip")
        assert [label.text() for label in tab._filter_labels] == [
            "Type:", "Mission:", "Class:", "Size:", "Grade:"]

    def test_the_filters_note_is_the_tip_of_the_four_it_is_about(self, make_tab):
        tab = make_tab()
        note = wrapped_tip(tr("enhancements.blueprints_filter_note"))
        for attr in FACET_ATTRS:
            assert tab._blueprints_facet_combos[attr].toolTip() == note
        assert [label.toolTip() for label in tab._filter_labels] == [note, "", note, note, note]
        assert not tab._blueprints_mission_combo.toolTip()

    def test_a_running_scan_greys_both_scan_buttons_out(self, make_tab):
        tab = make_tab(meta={})
        for enabled, tip in ((False, "scan_logs_already_running_tooltip"),
                             (True, "scan_logs_tooltip")):
            tab.set_scan_logs_enabled(enabled)
            for button in (tab._scan_logs_btn, tab._scan_step.button):
                assert button.isEnabled() is enabled
                assert button.toolTip() == wrapped_tip(tr(f"blueprint_tracker.{tip}"))


# -- the first start ----------------------------------------------------------

class TestFirstStart:
    @staticmethod
    def _shown(tab) -> list:
        return [step for step in (tab._generate_step, tab._scan_step, tab._import_step)
                if step.isVisible()]

    @before_a_list
    def test_no_list_and_nothing_owned_shows_what_to_do(self, make_tab, monkeypatch, meta):
        imports = []
        monkeypatch.setattr(BlueprintTrackerTab, "_import_owned_blueprints",
                            lambda self, *_args: imports.append(1))
        tab = make_tab(meta=meta)
        assert tab._title_label.text() == tr("blueprint_tracker.title")
        assert tab._blueprints_desc_label.text() == tr("enhancements.blueprints_desc")
        assert tab._title_label.isVisible() and tab._blueprints_desc_label.isVisible()
        assert not tab._lists_page.isVisible()
        steps = self._shown(tab)
        assert [step.number.text() for step in steps] == ["1", "2", ""]
        assert [step.about.text() for step in steps] == [
            tr("enhancements.blueprints_empty_note"),
            tr("blueprint_tracker.scan_logs_tooltip").split("\n")[0],
            tr("blueprint_tracker.import_owned_tooltip")]
        assert [step.button.text() for step in steps] == [
            "Generate Enhancements", "Scan Logs for Owned Blueprints", "Import Owned Blueprints…"]
        sent = _signals(tab)
        for step in steps:
            step.button.click()
        assert sent == ["generate_requested", "scan_logs_requested"] and imports == [1]
        # The guided tour runs on a first start too, with no list to point at.
        assert tab.tour_target().isVisible() and tab.tour_target().isAncestorOf(steps[0])

    @before_a_list
    def test_a_list_takes_the_page_away(self, make_tab, qapp, meta):
        tab = make_tab(meta=meta)
        tab.set_blueprint_items({**meta, **META})
        qapp.processEvents()
        assert tab._lists_page.isVisible() and not self._shown(tab)
        assert not tab._title_label.isVisible() and not tab._blueprints_desc_label.isVisible()
        assert tab.tour_target() is tab._blueprints_available_list

    @before_a_list
    def test_owned_with_no_list_still_offers_to_generate(self, make_tab, meta):
        """What is owned is known, how many there are to own is not."""
        tab = make_tab(meta=meta, owned=["Agni", "Bolide"])
        assert self._shown(tab) == [tab._generate_step]
        assert not tab._generate_step.number.isVisible()
        assert tab._lists_page.isVisible() and not tab._title_label.isVisible()
        assert tab._summary_label.text() == "Owned blueprints: 2"
        assert not tab._card.ring.isVisible()
        assert _names(tab._blueprints_owned_list) == ["Agni", "Bolide"]
        row = _row(tab._blueprints_owned_list, "Agni")
        assert [row.text(column) for column in (NAME, TYPE, MISSIONS)] == ["Agni", "", ""]

    def test_generate_waits_for_a_running_job(self, make_tab):
        tab = make_tab(meta={})
        button = tab._generate_step.button
        tab.set_generate_locked("a job is running")
        assert not button.isEnabled() and button.toolTip() == "a job is running"
        tab.retranslate_ui()
        assert not button.isEnabled() and button.toolTip() == "a job is running"
        tab.set_generate_locked("")
        assert button.isEnabled()
        assert button.toolTip() == wrapped_tip(tr("enhancements.generate_enabled_tooltip"))

    @before_a_list
    def test_an_import_before_there_is_a_list(self, make_tab, monkeypatch, tmp_path, meta):
        """Hardly a name in a file could match before there is a list, so every
        item the game has will do."""
        from src.gui import blueprint_tracker_tab as module
        path = tmp_path / "owned.csv"
        path.write_text("name\nBolide\nNot An Item\n", encoding="utf-8")
        monkeypatch.setattr(module.QFileDialog, "getOpenFileName",
                            staticmethod(lambda *_args: (str(path), "")))
        monkeypatch.setattr(module.QMessageBox, "exec", lambda self: None)
        tab = make_tab(meta=meta)
        tab.set_known_item_names({"Bolide", "Agni", *meta})
        tab._import_step.button.click()
        assert AppSettings.get_owned_items() == {"Bolide"}
        # And with a list, one that is not on it (test_owned_count.py).
        tab.set_blueprint_items({"Agni": META["Agni"]})
        AppSettings.set_owned_items(set())
        tab._import_owned_btn.click()
        assert AppSettings.get_owned_items() == {"Bolide"}


# -- the card -----------------------------------------------------------------

class TestTheCard:
    def test_it_says_how_many_are_owned(self, make_tab):
        tab = make_tab(owned=["Agni", "Bolide"])
        assert tab._summary_label.text() == f"Owned 2 of {len(META)}"
        assert tab._card.ring.isVisible() and tab._card.ring.percent() == 25

    def test_one_no_mission_offers_any_more_is_not_counted(self, make_tab):
        """Owned from an older patch: the total is the same for every player,
        and the overlay's (test_owned_count.py)."""
        tab = make_tab(owned=["Agni", "From 4.9"])
        assert tab._summary_label.text() == f"Owned 1 of {len(META)}"

    @pytest.mark.parametrize("done, total, percent", [
        (0, 785, 0), (1, 785, 1), (125, 785, 16), (784, 785, 99), (785, 785, 100), (0, 0, 0)])
    def test_the_ring_is_full_only_with_all_of_them(self, qapp, done, total, percent):
        ring = ProgressRing()
        ring.set_progress(done, total)
        assert ring.percent() == percent

    def test_the_last_scan_in_windows_own_format(self, make_tab):
        tab = make_tab()
        assert not tab._last_scan_label.isVisible()      # none yet
        when = datetime.datetime(2026, 12, 20, 21, 14)
        AppSettings.set_blueprint_last_scan(when, 3)
        tab.refresh_last_scan()
        shown = QLocale.system().toString(QDateTime(when), QLocale.FormatType.ShortFormat)
        assert "2026" in shown or "26" in shown
        assert tab._last_scan_label.text() == f"Last scan: {shown}, 3 new."
        assert tab._last_scan_label.isVisible()

    @pytest.mark.parametrize("name", THEMES)
    def test_whether_the_tags_are_in_the_game(self, make_tab, theme, name):
        tab = make_tab()
        theme(name, tab)
        label = tab._tags_label
        assert not label.isVisible()                     # nothing to say yet
        tab.set_tags_in_game(False)
        assert label.isVisible()
        assert label.text() == (
            "Your [Owned] tags are not in the game yet. Press Apply Enhancements.")
        assert WARNING_COLOR[name == THEME_LIGHT] in label.styleSheet()
        tab.set_tags_in_game(True)
        assert label.text() == "Your [Owned] tags are in the game."
        assert "color" not in label.styleSheet()
        tab.set_tags_in_game(None)
        assert not label.isVisible()


# -- the lists ----------------------------------------------------------------

class TestTheLists:
    def test_the_columns(self, make_tab):
        tab = make_tab()
        lst = tab._blueprints_available_list
        assert [lst.headerItem().text(i) for i in range(3)] == ["Blueprints", "Type", "Missions"]
        read = {row.name(): [row.text(i) for i in range(3)] for row in lst.rows()}
        assert read == {
            "5CA 'Akura'": ["5CA 'Akura'", "Shield, Civilian, size 3, grade C", "2"],
            "AllStop": ["AllStop", "Shield, Military, size 0, grade A", "Salvage Job"],
            "Agni": ["Agni", "Quantum Drive, Industrial, size 10, grade B", "3"],
            "Bolide": ["Bolide", "Power Plant, Military, size 2, grade B", "Crew Wanted"],
            "P4-AR Rifle": ["P4-AR Rifle", "FPS Weapon", "2"],
            "Antium Arms": ["Antium Arms", "Armor", "Zeta Run"],
            "abrade Scraper Module": ["abrade Scraper Module", "Other", "Salvage Job"],
            "Unlisted Thing": ["Unlisted Thing", "Other", ""],
        }

    def test_the_hover_text_is_the_old_one_on_every_column(self, make_tab):
        row = _row(make_tab()._blueprints_available_list, "5CA 'Akura'")
        assert {row.toolTip(i) for i in range(3)} == {
            "Shield Civilian 3 C\nMissions:\n  • Crew Wanted\n  • Salvage Job"}

    @pytest.mark.parametrize("column, first", [
        (NAME, BY_NAME),
        # By what it is, then class, size as a number and grade. Other last.
        (TYPE, ["Antium Arms", "P4-AR Rifle", "Bolide", "Agni", "5CA 'Akura'", "AllStop",
                "abrade Scraper Module", "Unlisted Thing"]),
        # By how many, those with one by its name.
        (MISSIONS, ["Unlisted Thing", "Bolide", "abrade Scraper Module", "AllStop", "Antium Arms",
                    "5CA 'Akura'", "P4-AR Rifle", "Agni"]),
    ])
    def test_a_click_on_a_heading_sorts_by_it(self, make_tab, qapp, column, first):
        lst = make_tab()._blueprints_available_list
        assert _names(lst) == BY_NAME                    # to start with
        header = lst.header()
        spot = QPoint(header.sectionViewportPosition(column) + 20, header.height() // 2)
        if column == NAME:                               # its first click turns it round
            QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=spot)
            assert _names(lst) == first[::-1]
        QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=spot)
        assert _names(lst) == first

    def test_sizes_sort_as_numbers(self, make_tab):
        meta = {f"S{n}": _item(f"S{n}", kind="Shield", cls="Civilian", size=str(n))
                for n in (10, 2, 0, 9)}
        lst = make_tab(meta=meta)._blueprints_available_list
        lst.sortByColumn(TYPE, Qt.SortOrder.AscendingOrder)
        assert _names(lst) == ["S0", "S2", "S9", "S10"]

    def test_the_tags_show_when_asked(self, make_tab):
        tab = make_tab()
        lst = tab._blueprints_available_list
        _row(lst, "5CA 'Akura'").setSelected(True)
        tab._blueprints_show_tags.click()
        assert _row(lst, "5CA 'Akura'").text(NAME) == "5CA 'Akura' [CIV-S3-C]"
        assert _row(lst, "Agni").text(NAME) == "Agni"    # no tag to show
        assert lst.picked_names() == ["5CA 'Akura'"]     # the pick stays
        tab._blueprints_show_tags.click()
        assert _row(lst, "5CA 'Akura'").text(NAME) == "5CA 'Akura'"

    def test_every_blueprint_is_in_one_list(self, make_tab):
        tab = make_tab(owned=["Agni", "From 4.9"])
        available, owned = _lists(tab)
        assert _names(owned) == ["Agni", "From 4.9"]
        assert _names(available) == [name for name in BY_NAME if name != "Agni"]


# -- moving -------------------------------------------------------------------

class TestMoving:
    def test_the_arrows_move_what_is_picked(self, make_tab):
        tab = make_tab()
        available, owned = _lists(tab)
        sent = _signals(tab)
        for name in ("Agni", "Bolide"):
            _row(available, name).setSelected(True)
        tab._blueprints_add_btn.click()
        assert AppSettings.get_owned_items() == {"Agni", "Bolide"}
        assert _names(owned) == ["Agni", "Bolide"] == owned.picked_names()
        assert "Agni" not in _names(available) and not available.picked_names()
        assert sent == ["owned_items_changed"]           # once for them all
        assert tab._summary_label.text() == f"Owned 2 of {len(META)}"
        # They are still picked, so the other arrow takes the move back.
        tab._blueprints_remove_btn.click()
        assert AppSettings.get_owned_items() == set()
        assert _names(available) == BY_NAME
        assert available.picked_names() == ["Agni", "Bolide"]
        assert sent == ["owned_items_changed"] * 2

    def test_a_double_click_moves_the_row(self, make_tab, qapp):
        tab = make_tab()
        available, owned = _lists(tab)
        for source, target in ((available, owned), (owned, available)):
            spot = source.visualItemRect(_row(source, "Agni")).center()
            QTest.mouseClick(source.viewport(), Qt.MouseButton.LeftButton, pos=spot)
            QTest.mouseDClick(source.viewport(), Qt.MouseButton.LeftButton, pos=spot)
            assert "Agni" in _names(target) and "Agni" not in _names(source)

    def test_an_arrow_is_lit_only_with_something_to_move(self, make_tab):
        tab = make_tab(owned=["Agni"])
        add, remove = tab._blueprints_add_btn, tab._blueprints_remove_btn
        assert not add.isEnabled() and not remove.isEnabled()
        _row(tab._blueprints_available_list, "Bolide").setSelected(True)
        assert add.isEnabled() and not remove.isEnabled()
        tab._blueprints_search.setText("agni")           # what is picked is out of sight
        assert not add.isEnabled()
        tab._blueprints_search.clear()
        assert add.isEnabled()
        _row(tab._blueprints_owned_list, "Agni").setSelected(True)
        assert add.isEnabled() and remove.isEnabled()

    def test_what_a_filter_hides_is_not_moved(self, make_tab):
        """#374 review: only what the player can see."""
        tab = make_tab(owned=["Agni", "Bolide"])
        owned = tab._blueprints_owned_list
        owned.selectAll()
        tab._blueprints_search.setText("agni")
        tab._blueprints_remove_btn.click()
        assert AppSettings.get_owned_items() == {"Bolide"}

    def test_only_the_moved_rows_are_drawn_again(self, make_tab, qapp, monkeypatch):
        """The list keeps its place and its rows. It used to be filled again
        from nothing on every move."""
        meta = {f"Blueprint {i:03}": _item(f"Blueprint {i:03}", {"Crew Wanted"}, "Armor")
                for i in range(200)}
        tab = make_tab(meta=meta)
        lst = tab._blueprints_available_list
        lst.verticalScrollBar().setValue(90)
        qapp.processEvents()
        assert lst.topLevelItem(90) is lst.itemAt(QPoint(5, 5))
        made = []
        make = BlueprintTrackerTab._make_blueprint_item
        monkeypatch.setattr(BlueprintTrackerTab, "_make_blueprint_item",
                            lambda self, name: made.append(name) or make(self, name))
        for i in (95, 96):
            _row(lst, f"Blueprint {i:03}").setSelected(True)
        tab._blueprints_add_btn.click()
        tab.set_blueprint_items(dict(meta))              # as MainWindow answers the move
        qapp.processEvents()
        assert sorted(made) == ["Blueprint 095", "Blueprint 096"]
        assert lst.verticalScrollBar().value() == 90
        assert lst.itemAt(QPoint(5, 5)).name() == "Blueprint 090"

    def test_moving_many_is_told_once(self, make_tab):
        """Not once a row: moving 700 took a second, each row asking the
        arrows to look through both lists again."""
        tab = make_tab(meta={f"B{i:03}": _item(f"B{i:03}") for i in range(200)})
        available, owned = _lists(tab)
        available.selectAll()
        told = []
        for lst in (available, owned):
            lst.itemSelectionChanged.connect(lambda lst=lst: told.append(lst))
        tab._blueprints_add_btn.click()
        assert len(owned.picked_names()) == 200
        assert told.count(available) == 1 and told.count(owned) == 2    # filled, then picked

    def test_the_place_is_kept_when_every_row_changes(self, make_tab, qapp):
        meta = {f"Blueprint {i:03}": _item(f"Blueprint {i:03}", tagged=f"Blueprint {i:03} [X]")
                for i in range(200)}
        tab = make_tab(meta=meta)
        lst = tab._blueprints_available_list
        lst.verticalScrollBar().setValue(90)
        tab._blueprints_show_tags.click()
        qapp.processEvents()
        assert lst.itemAt(QPoint(5, 5)).text(NAME) == "Blueprint 090 [X]"

    def test_the_moved_row_comes_into_view(self, make_tab, qapp):
        names = [f"Blueprint {i:03}" for i in range(200)]
        tab = make_tab(meta={n: _item(n) for n in [*names, "Blueprint 150b"]}, owned=names)
        available, owned = _lists(tab)
        _row(available, "Blueprint 150b").setSelected(True)
        tab._blueprints_add_btn.click()
        qapp.processEvents()
        spot = owned.visualItemRect(_row(owned, "Blueprint 150b"))
        assert owned.viewport().rect().contains(spot.center())
        assert owned.picked_names() == ["Blueprint 150b"]

    def test_the_keyboard_stays_in_the_list(self, make_tab, qapp):
        """The arrow pressed is greyed out once its rows are gone, and Qt would
        hand its focus to the other arrow, which takes the move back."""
        tab = make_tab()
        tab.activateWindow()
        _row(tab._blueprints_available_list, "Agni").setSelected(True)
        tab._blueprints_add_btn.setFocus()
        tab._blueprints_add_btn.click()
        assert tab.focusWidget() is tab._blueprints_available_list


# -- the filters --------------------------------------------------------------

class TestTheFilters:
    def test_every_filter_works_on_both_lists(self, make_tab):
        tab = make_tab(owned=["Agni", "AllStop"])
        available, owned = _lists(tab)
        facets = tab._blueprints_facet_combos

        def pick(combo, value):
            combo.setCurrentIndex(combo.findData(value))

        for combo, value, left, right in (
                (tab._blueprints_mission_combo, "Crew Wanted",
                 ["5CA 'Akura'", "Bolide", "P4-AR Rifle"], ["Agni"]),
                (facets["type"], "Shield", ["5CA 'Akura'"], ["AllStop"]),
                (facets["cls"], "Military", ["Bolide"], ["AllStop"]),
                (facets["size"], "10", [], ["Agni"]),
                (facets["grade"], "B", ["Bolide"], ["Agni"])):
            pick(combo, value)
            assert (_names(available), _names(owned)) == (left, right), value
            # The headings count what shows.
            assert tab._available_box.title() == f"Available blueprints: {len(left)}"
            assert tab._owned_box.title() == f"Owned blueprints: {len(right)}"
            pick(combo, None)
        tab._blueprints_search.setText("  RIFLE ")
        assert (_names(available), _names(owned)) == (["P4-AR Rifle"], [])
        tab._blueprints_search.clear()
        assert tab._available_box.title() == f"Available blueprints: {len(META) - 2}"
        assert tab._owned_box.title() == "Owned blueprints: 2"

    def test_class_size_and_grade_work_with_any_type(self, make_tab):
        tab = make_tab()
        assert tab._blueprints_facet_combos["type"].currentData() is None
        for attr in ("cls", "size", "grade"):
            assert tab._blueprints_facet_combos[attr].isEnabled()

    def test_a_filter_holds_through_a_move_and_a_load(self, make_tab):
        tab = make_tab()
        combo = tab._blueprints_facet_combos["type"]
        combo.setCurrentIndex(combo.findData("Shield"))
        _row(tab._blueprints_available_list, "AllStop").setSelected(True)
        tab._blueprints_add_btn.click()
        assert _names(tab._blueprints_available_list) == ["5CA 'Akura'"]
        tab.set_blueprint_items({**META, "New Shield": _item("New Shield", kind="Shield")})
        assert combo.currentData() == "Shield"
        assert _names(tab._blueprints_available_list) == ["5CA 'Akura'", "New Shield"]
        # A value the new list does not have goes back to Any.
        tab.set_blueprint_items({"Antium Arms": META["Antium Arms"]})
        assert combo.currentData() is None
        assert _names(tab._blueprints_available_list) == ["Antium Arms"]

    def test_a_long_name_is_read_in_full_in_the_open_list(self, make_tab, qapp):
        """The boxes share one row, too narrow for most missions' names. The
        open list is as wide as they are, and stays on the screen where the
        box is too near its right edge for that."""
        long = "A Mission Name Too Long For Its Box In The One Row"
        tab = make_tab(meta={"Thing": _item("Thing", {long}, "Other")}, width=760)
        area = tab.screen().availableGeometry()
        tab.move(area.left() + 300, area.top())
        qapp.processEvents()
        combo = tab._blueprints_mission_combo
        combo.showPopup()
        qapp.processEvents()
        popup = combo.view().window()
        try:
            needed = combo.fontMetrics().horizontalAdvance(long)
            assert combo.width() < needed <= combo.view().viewport().width()
            left = combo.mapToGlobal(QPoint(0, 0)).x()
            assert left + needed > area.right()          # it would run off the screen
            assert area.left() <= popup.x() < left
            assert popup.x() + popup.width() <= area.right() + 1
        finally:
            combo.hidePopup()

    def test_a_screen_reader_can_name_every_filter(self, make_tab):
        """By the texts beside them: Qt takes neither a hint nor a label that
        only stands next to a box for its name."""
        tab = make_tab()
        assert tab._blueprints_search.accessibleName() == "Search blueprints by name…"
        named = {label.text(): label.buddy() for label in tab._filter_labels}
        assert named == {"Mission:": tab._blueprints_mission_combo, **{
            text: tab._blueprints_facet_combos[attr]
            for text, attr in zip(("Type:", "Class:", "Size:", "Grade:"), FACET_ATTRS)}}

    def test_the_drop_downs_are_the_ones_the_other_tabs_have(self, make_tab):
        """The wheel scrolls past them (#224), and their text has the gap every
        button's has (tests/test_tab_pieces.py)."""
        from src.gui.blueprint_tracker_tab import _NoWheelComboBox
        tab = make_tab()
        combos = tab.findChildren(QComboBox)
        assert len(combos) == 5 and all(isinstance(combo, _NoWheelComboBox) for combo in combos)
        assert issubclass(_NoWheelComboBox, RowPicker)
        for combo in combos:
            assert combo._shift() > 0 and combo.width() >= combo.sizeHint().width()


# -- every width, theme and language ------------------------------------------

def _text_room(combo) -> int:
    """The width a drop-down has for its text, which starts further in than the
    style puts it (tab_pieces.RowPicker)."""
    option = QStyleOptionComboBox()
    combo.initStyleOption(option)
    field = combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, combo)
    return field.width() - combo._shift() - 2


def _too_wide(tab) -> "list[str]":
    """What does not fit: a page wider than the tab, or a text cut off."""
    page = tab.findChild(QScrollArea)
    wide = [] if page.widget().width() <= page.viewport().width() else ["the page"]
    for widget in page.widget().findChildren(QWidget):
        if not widget.isVisible():
            continue
        if isinstance(widget, QPushButton):              # Qt's own answer, not the widget's
            needed = QPushButton.sizeHint(widget).width()
        elif isinstance(widget, QAbstractButton) and widget.text():
            needed = widget.sizeHint().width()
        elif isinstance(widget, QLabel) and widget.text() and not widget.wordWrap():
            needed = widget.sizeHint().width()
        elif isinstance(widget, QComboBox):
            # Whatever is picked in it. Of the missions only "Any", which is all
            # it says most of the time: the open list shows their names in full.
            rows = 1 if widget is tab._blueprints_mission_combo else widget.count()
            longest = max(map(widget.itemText, range(rows)),
                          key=widget.fontMetrics().horizontalAdvance)
            missing = widget.fontMetrics().horizontalAdvance(longest) - _text_room(widget)
            if missing > 0:
                wide.append(f"{longest!r} in a drop-down: {missing} px too few")
            continue
        else:
            continue
        if widget.width() < needed:
            wide.append(f"{widget.text()!r}: {widget.width()} of {needed} px")
    return wide


def _size(tab, qapp, width: int, height: int = 780) -> None:
    """The tab at that size once everything on it has settled: a change goes
    up from a row to the page a box at a time."""
    tab.resize(width, height)
    for _ in range(4):
        qapp.processEvents()


def _least(tab, qapp) -> int:
    """The narrowest the tab can be with its page in full: what the page needs
    with everything folded, and the scroll bar. Measured, since the letters
    are twice as wide here as on a screen."""
    _size(tab, qapp, 300)
    return (tab.findChild(QScrollArea).widget().minimumSizeHint().width()
            + tab.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))


class TestItFits:
    def test_one_row_of_filters_while_there_is_room(self, make_tab, qapp):
        tab = make_tab()
        least, rows = _least(tab, qapp), {}
        widths = list(range(least, 2600, 50))
        for width in widths + widths[::-1]:
            _size(tab, qapp, width)
            state = tuple(box.direction() == QBoxLayout.Direction.LeftToRight
                          for box in (tab._filters, tab._scan_ticks))
            assert rows.setdefault(width, state) == state    # the same on the way back
            assert not _too_wide(tab), width
        for part in range(2):
            across = [rows[width][part] for width in widths]
            assert across == sorted(across) and set(across) == {False, True}

    @pytest.mark.parametrize("meta, owned", [(META, ["Agni"]), ({}, ["Agni"]), ({}, [])],
                             ids=["lists", "owned and no list", "first start"])
    def test_it_rests_while_nobody_touches_it(self, make_tab, qapp, monkeypatch, meta, owned):
        """Each time Qt laid the page out, the tab set a spacing that was
        already there, for which Qt laid it out again: most of a processor
        core, for as long as the lists showed."""
        tab = make_tab(meta=meta, owned=owned)
        arranged = []
        arrange = BlueprintTrackerTab._arrange
        monkeypatch.setattr(BlueprintTrackerTab, "_arrange",
                            lambda self: arranged.append(self) or arrange(self))
        for width in (_least(tab, qapp), 1500, 2600):
            tab.resize(width, 780)
            # Laid out again each round, the count would never stand still.
            assert pump_until_still(lambda: arranged.count(tab)), width

    def test_moving_a_blueprint_never_shifts_the_tick_boxes(self, make_tab, qapp):
        """The line about the tags changes with each move, and is longer while
        they are not in the game."""
        tab = make_tab()
        seen = set()
        for width in range(_least(tab, qapp), 2600, 50):
            _size(tab, qapp, width)
            states = set()
            for there in (True, False, None):
                tab.set_tags_in_game(there)
                qapp.processEvents()
                states.add(tab._scan_ticks.direction())
            assert len(states) == 1, width
            seen |= states
        assert len(seen) == 2

    @pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
    def test_no_language_runs_off_the_side(self, make_tab, qapp, monkeypatch, language):
        # The one fixed width on the page, for letters twice as wide as usual.
        monkeypatch.setattr(BlueprintTrackerTab, "_STEPS_WIDTH",
                            2 * BlueprintTrackerTab._STEPS_WIDTH)
        i18n.set_language(language)
        for meta, owned in ((META, ["Agni"]), ({}, ["Agni"]), ({}, [])):
            tab = make_tab(meta=meta, owned=owned)
            tab.set_tags_in_game(False)
            least = _least(tab, qapp)
            for width in [w for w in (3000, 2300, 1800, 1500) if w > least] + [least]:
                _size(tab, qapp, width)
                assert not _too_wide(tab), (language, width, bool(meta), owned)

    def test_the_columns_fill_the_list_and_no_more(self, make_tab, qapp):
        tab = make_tab()
        for width in (2600, 1880, 1240, _least(tab, qapp)):
            _size(tab, qapp, width)
            for lst in _lists(tab):
                room = lst.viewport().width()
                assert lst.header().length() == room, width
                assert not lst.horizontalScrollBar().isVisible()
                widths = [lst.columnWidth(i) for i in range(3)]
                assert min(widths) >= 64 and widths[NAME] == max(widths), (width, widths)

    def test_a_column_set_by_hand_stays_so(self, make_tab, qapp):
        tab = make_tab()
        lst = tab._blueprints_available_list
        lst.header().resizeSection(TYPE, 133)            # as a drag does
        tab.resize(1240, 780)
        qapp.processEvents()
        assert lst.columnWidth(TYPE) == 133
        assert tab._blueprints_owned_list.columnWidth(TYPE) != 133

    def test_the_lists_get_the_height(self, make_tab):
        """The old page gave 43% of its height to what is above them."""
        tab = make_tab(width=1880, height=780)
        lst = tab._blueprints_available_list
        assert lst.mapTo(tab, QPoint(0, 0)).y() < 200
        assert lst.viewport().height() > 500


def _contrast(one: QColor, other: QColor) -> float:
    """How far apart two colors are, 1 for the same (WCAG)."""
    def light(color):
        parts = (c / 255 for c in (color.red(), color.green(), color.blue()))
        r, g, b = (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in parts)
        return .2126 * r + .7152 * g + .0722 * b
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + .05) / (low + .05)


class TestThemes:
    @pytest.mark.parametrize("name", THEMES)
    def test_an_empty_tick_box_can_be_seen(self, make_tab, theme, name):
        tab = make_tab()
        theme(name, tab)
        for box in (tab._force_rescan_checkbox, tab._blueprints_show_tags):
            image = box.grab().toImage()
            middle = image.height() // 2
            row = [image.pixelColor(x, middle) for x in range(round(16 * image.devicePixelRatio()))]
            page = box.palette().color(box.backgroundRole())
            assert max(_contrast(color, page) for color in row) > 2.5, name

    def test_a_theme_swap_colors_the_page_again(self, make_tab, theme):
        tab = make_tab(meta={})
        seen = set()
        for name in THEMES:
            theme(name, tab)
            assert edge_color(QApplication.palette()) in tab._blueprints_search.styleSheet()
            assert get_title_color() in tab._generate_step.styleSheet()
            seen.add((tab._card.styleSheet(), tab._generate_step.styleSheet(),
                      tab._scan_logs_btn.styleSheet()))
        assert len(seen) == len(THEMES)


def _texts(tab) -> "list[tuple]":
    """Every text on the tab, shown or not."""
    read = []
    for widget in tab.findChildren(QWidget):
        kind = type(widget).__name__
        if isinstance(widget, (QAbstractButton, QLabel)):
            read.append((kind, widget.text(), widget.toolTip()))
        elif isinstance(widget, QGroupBox):
            read.append((kind, widget.title()))
        elif isinstance(widget, QLineEdit):
            read.append((kind, widget.placeholderText(), widget.accessibleName()))
        elif isinstance(widget, QComboBox):
            read.append((kind, [widget.itemText(i) for i in range(widget.count())],
                         widget.toolTip()))
        elif isinstance(widget, QTreeWidget):
            read.append((kind, [widget.headerItem().text(i) for i in range(3)], [
                (row.text(0), row.text(1), row.text(2), row.toolTip(0)) for row in widget.rows()]))
    return read


class TestLanguages:
    @pytest.mark.parametrize("language", [name for name in LAYOUT_LANGUAGES if name != "english"])
    def test_a_switch_shows_what_a_start_in_it_shows(self, make_tab, profile, language):
        """With a list loaded: tests/test_language_switch_text.py compares the
        whole window with nothing loaded. The starters in it have a mission label
        of the app's own, and the load after a switch to a language with no
        strings brings the same list, so it changes nothing on the tab."""
        AppSettings.set_blueprint_last_scan(datetime.datetime(2026, 12, 20, 21, 14), 3)
        meta = {**DECLARED, **META}
        switched = make_tab(meta=meta, owned=["Agni"])
        switched.set_tags_in_game(False)
        english = _texts(switched)
        i18n.set_language(language)
        switched.retranslate_ui()
        switched.set_blueprint_items(dict(meta))
        started = make_tab(meta=meta, owned=["Agni"])
        started.set_tags_in_game(False)
        assert _texts(switched) == _texts(started) != english

    @pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
    def test_every_tip_is_in_long_lines(self, make_tab, language):
        """A tip left as it is would be one line across the screen, or a small
        box of short ones."""
        i18n.set_language(language)
        tab = make_tab()
        tips = {widget.toolTip() for widget in tab.findChildren(QWidget) if widget.toolTip()}
        assert len(tips) >= 10
        for tip in tips:
            assert tip == wrapped_tip(tip) and "<" not in tip
