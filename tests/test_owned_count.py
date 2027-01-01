"""How many blueprints are owned, said alike on the Blueprint Tracker's card and
in the overlay (#766). The card counted every name in Owned and added the ones
on no list to its total, so a player read 521 of 938 there and 368 of 785 in the
overlay. What the count leaves out has a line on the card and a box of its own,
a scan says when a name it found is no item's, and an old name of an item, or
the player's own for it, is traced to the item."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from src.gui import blueprint_tracker_tab as tab_module
from src.gui import main_window as main_window_module
from src.gui.blueprint_tracker_tab import BlueprintTrackerTab
from src.gui.blueprint_tracker_widgets import UnlistedDialog
from src.gui.main_window import MainWindow
from src.gui.sco_overlay import BlueprintDrawer
from src.gui.tab_pieces import WARNING_COLOR, shade
from src.models.string_model import StringEntry
from src.parser.ini_parser import parse_ini_file
from src.utils.blueprint_export import export_owned_blueprints_json
from src.utils.blueprint_meta import (
    DEFAULT_OWNED_MISSION_LABEL, RENAMED_ITEMS, BlueprintItem, custom_item_keys, unlisted_owned,
)
from src.utils.settings import AppSettings
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = [pytest.mark.unit]

META = {name: BlueprintItem(name, frozenset({"Crew Wanted"}), "Shield", tagged_name=name)
        for name in ("Agni", "Bolide", "Colossus", "Neutrino Racing Helmet WhiteHot")}
OLD, UNKNOWN = "Monde Arms Daimyo", "Tractorbeam"       # a real item, and no item
KNOWN = {*META, OLD}


@pytest.fixture
def tab(qapp, tmp_profile):
    widget = BlueprintTrackerTab()
    widget.set_known_item_names(KNOWN)

    def own(*names, meta=META):
        AppSettings.set_owned_items(set(names))
        widget.set_blueprint_items(meta)
        return widget
    widget.own = own
    widget.resize(1400, 800)
    widget.show()
    yield widget
    widget.hide()
    widget.deleteLater()


def test_the_tab_and_the_overlay_say_the_same(tab):
    owned = {"Agni", "Bolide", OLD, UNKNOWN}
    tab.own(*owned)
    drawer = BlueprintDrawer()
    try:
        drawer.set_items(META, owned)
        assert tab._summary_label.text() == drawer._summary.text() == "Owned 2 of 4"
        assert tab._card.ring.percent() == 50
    finally:
        drawer.deleteLater()


def test_what_is_left_out_in_two_kinds():
    owned = {"Agni", OLD, UNKNOWN}
    assert unlisted_owned(owned, META, KNOWN) == ({OLD}, {UNKNOWN})
    # With no items to go by, no name is called unknown.
    assert unlisted_owned(owned, META, ()) == ({OLD, UNKNOWN}, set())


class TestTheLineOnTheCard:
    def test_it_shows_only_while_something_is_left_out(self, tab):
        assert tab.own("Agni")._unlisted_label.isHidden()
        assert not tab.own("Agni", OLD)._unlisted_label.isHidden()
        assert tab._unlisted_label.text() == 'Not counted: 1. <a href="#">Show them</a>'
        orange = shade(WARNING_COLOR, QApplication.palette())
        assert orange not in tab._unlisted_label.styleSheet()       # nothing is wrong
        tab.own("Agni", OLD, UNKNOWN)
        assert tab._unlisted_label.text().startswith(
            "Not counted: 2, names not recognized: 1. ")
        assert orange in tab._unlisted_label.styleSheet()

    def test_none_before_the_missions_have_their_lists(self, tab):
        """The card counts everything owned then."""
        declared = {"Agni": BlueprintItem("Agni", frozenset({DEFAULT_OWNED_MISSION_LABEL}))}
        assert tab.own("Agni", OLD, meta=declared)._unlisted_label.isHidden()
        assert tab._summary_label.text() == "Owned blueprints: 2"

    def test_where_no_name_can_be_told_to_be_unknown(self, tab):
        tab.set_known_item_names(KNOWN, can_tell_unknown=False)
        tab.own("Agni", OLD, UNKNOWN)
        assert tab._unlisted_label.text().startswith("Not counted: 2. ")

    @pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
    def test_it_is_no_wider_than_the_line_about_the_tags(self, tab, language):
        """_arrange leaves the words the room of the tags' lines, so this one
        neither wraps nor moves the tick boxes."""
        from src.utils import i18n
        i18n.set_language(language)
        try:
            tab.retranslate_ui()
            tab.own("Agni", *(f"{OLD} {i}" for i in range(99)))
            plain = tab._unlisted_label.text().split(" <a")[0]
            link = tab._unlisted_label.text().split(">")[1].split("<")[0]
            measure = tab._unlisted_label.fontMetrics().horizontalAdvance
            assert measure(f"{plain} {link}") <= max(
                measure(tab._tags_text(there)) for there in (True, False))
        finally:
            i18n.set_language("english")


class TestTheBox:
    @pytest.fixture
    def opened(self, tab, monkeypatch):
        """The box as Show them opens it, handed to *look* in place of exec."""
        def open_box(look):
            seen = []

            def in_place_of_exec(dialog):
                dialog.show()
                try:
                    seen.append((look(dialog), None))
                except AssertionError as failed:        # PyQt aborts on one raised in a slot
                    seen.append((None, failed))
            monkeypatch.setattr(UnlistedDialog, "exec", in_place_of_exec)
            tab._unlisted_label.linkActivated.emit("#")
            assert seen, "no box opened"
            (result, failed), = seen
            if failed:
                raise failed
            return result
        return open_box

    @staticmethod
    def _names(part) -> list:
        return [part.names.item(i).text() for i in range(part.names.count())]

    def test_it_lists_both_kinds_and_removes_only_what_is_picked(self, tab, opened):
        tab.own("Agni", OLD, UNKNOWN, "Fusil sniper A03")
        changed = []
        tab.owned_items_changed.connect(lambda: changed.append(True))

        def look(box):
            assert box.no_mission.heading.text() == "Not currently earnable via any mission: 1"
            assert self._names(box.no_mission) == [OLD]
            assert box.unknown.heading.text() == "Names not recognized: 2"
            assert self._names(box.unknown) == ["Fusil sniper A03", UNKNOWN]
            assert not box.remove.isEnabled()                       # nothing picked
            box.unknown.names.item(1).setSelected(True)
            box.remove.click()
            assert self._names(box.unknown) == ["Fusil sniper A03"]
            assert box.isVisible()
        opened(look)
        assert AppSettings.get_owned_items() == {"Agni", OLD, "Fusil sniper A03"}
        assert changed == [True]

    def test_enter_closes_it_and_removes_nothing(self, tab, opened):
        tab.own(UNKNOWN)

        def look(box):
            assert box.no_mission.isHidden()
            box.unknown.names.item(0).setSelected(True)
            QTest.keyClick(box, Qt.Key.Key_Return)
            assert not box.isVisible()
        opened(look)
        assert AppSettings.get_owned_items() == {UNKNOWN}

    def test_it_closes_with_the_last_name(self, tab, opened):
        tab.own(UNKNOWN)

        def look(box):
            box.unknown.names.item(0).setSelected(True)
            box.remove.click()
            return box.isVisible()
        assert opened(look) is False
        assert tab._unlisted_label.isHidden()

    def test_it_opens_with_nothing_picked_and_no_gaps(self, tab, opened):
        """The focus was on the first list, whose first name then looked picked,
        and the wrapped lines took the room the short lists left."""
        tab.own(OLD, UNKNOWN)

        def look(box):
            QApplication.processEvents()
            assert box.focusWidget() is box.close_button
            for part in (box.no_mission, box.unknown):
                for label in (part.heading, part.about):
                    assert label.height() <= label.heightForWidth(label.width()) + 1
                assert part.height() - part.names.geometry().bottom() < 10
        opened(look)

    def test_no_button_for_the_ones_that_are_real(self, tab, opened):
        tab.own(OLD)
        assert opened(lambda box: (box.remove.isHidden(), box.unknown.isHidden())) == (True, True)


class _Box:
    """Stands in for the scan's QMessageBox and keeps what it says."""

    Icon = QMessageBox.Icon

    def __init__(self, _parent=None):
        self.said = SimpleNamespace()
        _Box.last = self.said

    def setIcon(self, icon):                # noqa: N802 (Qt's names)
        self.said.icon = icon

    def setWindowTitle(self, _title):       # noqa: N802
        pass

    def setText(self, text):                # noqa: N802
        self.said.text = text

    def setDetailedText(self, text):        # noqa: N802
        self.said.details = text

    def exec(self):
        pass


class _Window:
    """What reporting a scan and renaming a name touch on the window."""

    _report_blueprints_added = MainWindow._report_blueprints_added
    _is_unknown_name = MainWindow._is_unknown_name
    _can_tell_unknown_names = MainWindow._can_tell_unknown_names
    _language_tables_complete = MainWindow._language_tables_complete
    _other_language_item_keys = MainWindow._other_language_item_keys
    _other_item_names = MainWindow._other_item_names
    _rename_from_other_languages = MainWindow._rename_from_other_languages

    def __init__(self, entries=()):
        self.entries = list(entries)
        self._known_item_names = set(KNOWN)
        self._bp_item_names = set(META)
        self._item_names_by_key = {
            "item_nameagni": "Agni",
            RENAMED_ITEMS["WhiteHot Racing Helmet"].lower(): "Neutrino Racing Helmet WhiteHot"}
        self._language_name_tables = {}
        self.status = []

    def statusBar(self):                    # noqa: N802 (Qt's name)
        return SimpleNamespace(showMessage=self.status.append)


class TestAScanSaysSo:
    @pytest.fixture
    def report(self, tmp_profile, monkeypatch):
        monkeypatch.setattr(main_window_module, "QMessageBox", _Box)
        monkeypatch.setattr(main_window_module, "_relabel_details_button",
                            lambda _box, shown, hidden: setattr(_Box.last, "button", shown))

        def run(*names, silent=False, window=None):
            window = window or _Window()
            window._report_blueprints_added(list(names), silent)
            return window.status if silent else _Box.last
        return run

    def test_known_names_as_before(self, report):
        said = report("Agni", OLD)
        assert said.text.startswith("2 blueprints added to your Owned list.")
        assert "\n" not in said.text
        assert said.details == f"Agni\n{OLD}"
        assert said.icon == QMessageBox.Icon.Information
        assert said.button == "Show Added Blueprints"

    def test_an_unknown_name_is_told_apart(self, report):
        said = report("Agni", UNKNOWN)
        added, unknown = said.text.split("\n\n")
        assert added.startswith("1 blueprint added")
        assert unknown.startswith("Names in your logs that match no item in the game: 1.")
        assert said.details == f"Agni\n\nNames not recognized:\n{UNKNOWN}"
        assert said.icon == QMessageBox.Icon.Warning
        assert said.button == "Show Names"

    def test_only_unknown_names_add_no_blueprint(self, report):
        assert "added" not in report(UNKNOWN).text

    def test_a_startup_scan_says_it_in_the_status_bar(self, report):
        (line,) = report("Agni", UNKNOWN, silent=True)
        assert line == (
            "Auto-scan: 1 new blueprint(s) added to your Owned list  Auto-scan: 1 name(s) in your "
            "logs match no item in the game, see the Blueprint Tracker tab")

    def test_not_while_a_test_channel_is_picked(self, report):
        """Its items are not the ones the logs are about (#446)."""
        AppSettings.set_active_channel("PTU")
        assert "match no item" not in report("Agni", UNKNOWN).text

    def test_not_while_a_language_went_unread(self, report):
        """The name may be that language's (#569)."""
        window = _Window()
        window._language_name_tables = {"spanish": (None, {})}
        assert "match no item" not in report("Agni", UNKNOWN, window=window).text


class TestAnImportKeepsThem:
    """A list exported on one PC and imported on another lost the blueprints no
    mission gives any more: the import skipped them, and only its box ever
    named them."""

    @pytest.fixture
    def brought_in(self, tab, tmp_path, monkeypatch):
        """Import a file with *names* over an Owned list of *owned*, and what
        the box said, a paragraph each."""
        monkeypatch.setattr(tab_module, "QMessageBox", _Box)
        monkeypatch.setattr(tab_module, "_relabel_details_button", lambda *_a: None)
        file = tmp_path / "owned.json"
        monkeypatch.setattr(tab_module, "QFileDialog", SimpleNamespace(
            getOpenFileName=lambda *_a: (str(file), "")))

        def run(*names, owned=(), meta=META):
            tab.own(*owned, meta=meta)
            file.write_text(export_owned_blueprints_json(set(names), {}), encoding="utf-8")
            tab._import_owned_blueprints()
            return _Box.last.text.split("\n\n")
        return run

    def test_the_real_ones_are_owned_and_not_counted(self, tab, brought_in):
        added, kept, skipped = brought_in("Agni", "Bolide", OLD, UNKNOWN)
        assert AppSettings.get_owned_items() == {"Agni", "Bolide", OLD}
        assert tab._summary_label.text() == "Owned 2 of 4"
        assert tab._unlisted_label.text().startswith("Not counted: 1. ")
        assert added.startswith("2 blueprints added to your Owned list.")
        assert kept.startswith("Not currently earnable via any mission: 1. They are in")
        assert skipped == ("Names in the file that Smart Citizen does not recognize: 1. "
                           "They were skipped.")
        assert _Box.last.details == UNKNOWN

    def test_only_what_is_new_is_told(self, brought_in):
        assert [part[:22] for part in brought_in("Agni", OLD, owned=[OLD])] == [
            "1 blueprint added to y"]
        assert [part[:22] for part in brought_in("Agni", OLD, owned=["Agni"])] == [
            "Not currently earnable"]
        assert [part[:22] for part in brought_in("Agni", OLD, owned=["Agni", OLD])] == [
            "0 blueprints added to "]

    def test_none_is_told_apart_before_the_missions_have_their_lists(self, brought_in):
        """The card counts everything owned then."""
        declared = {"Agni": BlueprintItem("Agni", frozenset({DEFAULT_OWNED_MISSION_LABEL}))}
        (added,) = brought_in("Agni", "Bolide", OLD, meta=declared)
        assert added.startswith("3 blueprints added to your Owned list.")


class TestAnotherNameOfAnItem:
    def test_the_name_an_item_had(self, tmp_profile):
        names, _renamed = _Window()._rename_from_other_languages(
            {"WhiteHot Racing Helmet", OLD}, "Owned set")
        assert names == {"Neutrino Racing Helmet WhiteHot", OLD}

    def test_every_one_is_what_its_key_once_said(self):
        """Against a whole game file of May 2026, from before the change."""
        then = parse_ini_file(Path(__file__).parent / "fixtures" / "kraken_global_latest.ini")
        assert {name: then.get(key) for name, key in RENAMED_ITEMS.items()} == {
            name: name for name in RENAMED_ITEMS}

    def test_the_players_own_name_for_it(self, tmp_profile):
        """The game shows, and logs, the text of the String Editor."""
        entry = StringEntry("item_NameAgni", "global", "Ship Items", "Agni", "Agni my favorite",
                            "Modified")
        names, _renamed = _Window([entry])._rename_from_other_languages(
            {"Agni my favorite"}, "BP scan")
        assert names == {"Agni"}

    def test_a_short_label_names_no_item(self):
        entry = StringEntry("item_NameAgni_short", "global", "Ship Items", "Agni", "My Agni",
                            "Modified")
        assert custom_item_keys([entry]) == {}
