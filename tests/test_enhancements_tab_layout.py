"""The Enhancements tab's page (4.0.1): every enhancement with its switch, and
four sections that fold away, which say on their line what is set.

Nothing was taken away: every setting of the old page is on the new one, and
only the buttons that each did a part of Generate are gone (the bar,
``test_enhancements_tab_bar.py``). What the previews say is
``test_enhancement_preview.py``'s, here is that they follow what is changed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QFontMetrics, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QLabel, QLineEdit, QPushButton, QScrollArea, QToolTip, QWidget,
)

from src.gui.enhancements_tab import (
    GENERAL_TAGS, KINDS, MISSION_FIELDS, MISSION_TITLES, WRITTEN_WITH, EnhancementsTab, _aside,
    _parted,
)
from src.gui.enhancements_widgets import (
    INSET, STATS, Beside, CrateLine, Dot, GameLine, JoinedButtons, TitledBox, WideButton, Words,
    WrappingCheckBox, lay_out_now, shortened,
)
from src.gui.tab_pieces import wrapped_tip
from src.gui.theme import THEME_LIGHT, THEME_SCLE, _palette_for
from src.utils import i18n
from src.utils.enhancement_preview import plain
from src.utils.settings import AppSettings
from src.utils.tag_builder import (
    CATEGORY_ELEMENT_KINDS, ElementSpec, TagConfig, default_config,
)
from tests.enhancement_set import write_generated_set
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parent.parent
LANGUAGES = sorted(
    path.parent.name for path in REPO.glob("languages/*/ui.json")
    if "enhancements" in json.loads(path.read_text(encoding="utf-8")))
SECTIONS = ("missions", "titles", "tags", "favorites")
# The ticks whose text says in brackets what they do.
EXPLAINED = ("mt_standardize_cb", "mt_shorten_titles_cb", "mt_shorten_sizes_cb",
             "mt_underline_direct_cb", *(key.split(".")[1] for _tag, key in GENERAL_TAGS))


@pytest.fixture
def make_tab(tmp_profile, qapp, english_ui):
    """Tabs on a generated set, gone again after the test."""
    write_generated_set()
    made = []

    def make(width: int = 1900, height: int = 1500, opened=()) -> EnhancementsTab:
        tab = EnhancementsTab()
        made.append(tab)
        tab.resize(width, height)
        tab.show()
        for name in opened:
            section(tab, name).set_open(True)
        lay_out_now()
        return tab

    yield make
    for tab in made:
        tab.close()
        tab.deleteLater()


def section(tab, name: str):
    return dict(zip(SECTIONS, tab._sections, strict=True))[name]


def place(widget, on) -> QPoint:
    return widget.mapTo(on, QPoint(0, 0))


def click(widget, x: int = 5) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, widget.height() // 2))


# -- what is on it ----------------------------------------------------------------------

class TestWhatIsOnIt:
    def test_every_setting_of_the_old_page(self, make_tab):
        tab = make_tab()
        titles = tab._titles_page
        controls = {
            "missions": [
                *tab._mission_field_checkboxes.values(), tab._ships_per_type_combo,
                tab._annotate_mission_descs_cb, *tab._header_inputs.values(),
                tab._rep_xp_label_input, tab._header_em_buttons],
            "titles": [
                *titles._title_tag_checkboxes.values(), titles._mt_enable, titles._mt_standardize,
                titles._mt_shorten_titles, titles._mt_shorten_sizes,
                *titles._mt_abbrev_boxes.values(), titles._mt_placement, titles._mt_arrow,
                titles._mt_sep, titles._mt_rank_sep, titles._mt_detail, titles.reset_btn],
            "tags": [tab._kind_buttons, tab._reset_tag_btn],
            "favorites": [tab.favorite_prefix_combo, tab._apply_prefix_btn],
            # Whatever is open.
            None: [*tab._enhancements_checkboxes.values(), tab._stats_prepend_check,
                   tab._standardize_ship_names_check, tab._rs_ore_name_annotations_check],
        }
        every = [control for some in controls.values() for control in some]
        assert len(set(map(id, every))) == len(every) == 50
        for opened in (None, *SECTIONS):
            if opened:
                section(tab, opened).set_open(True)
            for name, some in controls.items():
                assert {control.isVisible() for control in some} == {name in (opened, None)}, opened
            if opened:
                section(tab, opened).set_open(False)
        assert set(tab._mission_field_checkboxes) == set(AppSettings._MISSION_FIELD_SETTING)
        assert set(titles._title_tag_checkboxes) == set(AppSettings._MISSION_TITLE_TAG_SETTING)

    def test_every_kind_is_written_with_a_category(self):
        assert set(WRITTEN_WITH) == set(KINDS)
        assert set(WRITTEN_WITH.values()) <= set(AppSettings.ENHANCEMENT_LABELS)

    @pytest.mark.parametrize("kind", KINDS)
    def test_every_kind_of_tag(self, make_tab, kind):
        tab = make_tab(opened=["tags"])
        tab._kind_buttons._buttons[kind].click()
        page = tab._tag_builder_pages[kind]
        assert [tab._tag_builder_pages[k].isVisible() for k in KINDS] == [k == kind for k in KINDS]
        assert {row.spec.kind for row in page._rows} == set(CATEGORY_ELEMENT_KINDS[kind])
        pickers = [page.sep_combo, page.enc_combo, page.placement_combo]
        if kind == "commodities":
            pickers.append(page.usage_sep_combo)
        assert (page.usage_sep_combo is None) is (kind != "commodities")
        assert all(control.isVisible() for control in (*pickers, page.preview))

    def test_every_text_is_there(self, make_tab):
        """The page sets its texts by their keys, which
        test_i18n_key_coverage.py, looking for tr() calls, does not see."""
        tab = make_tab()
        pages = tab._tag_builder_pages.values()
        rows = [row for page in pages for row in getattr(page, "_rows", ())]
        keys = {key for part in (tab, *pages, *rows) for _setter, key in part._texts}
        assert len(keys) > 70
        assert [key for key in keys if i18n.tr(key) == key] == []

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_a_ticks_explanation_stands_beside_it(self, make_tab, language):
        """What its text says in the brackets that end it, and not a word of
        it is lost."""
        i18n.set_language(language)
        texts = {i18n.tr(f"enhancements.{key}") for key in EXPLAINED}
        tab = make_tab(opened=["titles"])
        found = set()
        for box in tab._titles_page.findChildren(WrappingCheckBox):
            beside = [words for words in box.parentWidget().findChildren(Words)
                      if words.text() and words.text() == box.accessibleDescription()]
            for words in beside:
                assert words.text()[0] in "(（" and words.text()[-1] in ")）"
                assert abs(words.geometry().center().y() - box.geometry().center().y()) <= 1
                found.add((box.text(), words.text()))
        assert {"".join("".join(pair).split()) for pair in found} == {
            "".join(text.split()) for text in texts}
        # The two without one keep all of theirs, "(RS)" at its end too.
        assert tab._titles_page._mt_enable.text() == i18n.tr("enhancements.mt_enable_route_cb")
        rs_tag = tab._titles_page._title_tag_checkboxes["rs"]
        assert rs_tag.text() == i18n.tr("enhancements.mt_tag_rs_cb")
        for key in ("tag_preview_no_tag", "mt_preview_route_off"):
            aside = _aside(f"enhancements.{key}")
            assert aside[0] in "(（" and "50 REP" not in aside and "{" not in aside, aside

    def test_a_text_without_an_explanation(self):
        assert _parted("Show Resource Signature (RS) Tags") == (
            "Show Resource Signature (RS) Tags", "")

    def test_the_mouse_wheel_changes_nothing(self, make_tab):
        """The page scrolls under the pointer, over its drop-downs too."""
        tab = make_tab(opened=SECTIONS)
        combos = [combo for combo in tab.findChildren(QComboBox) if combo.count() > 1]
        assert len(combos) > 30
        for combo in combos:
            before = combo.currentIndex()
            for turn in (120, -120):
                QApplication.sendEvent(combo, QWheelEvent(
                    QPointF(5, 5), combo.mapToGlobal(QPointF(5, 5)), QPoint(), QPoint(0, turn),
                    Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase, False))
            assert combo.currentIndex() == before

    def test_a_tag_from_a_newer_version(self, tmp_profile, qapp, english_ui):
        """Smart Sync can bring one this version does not know. It stays as it
        is, with its switch."""
        config = default_config("armor")
        config.elements.append(ElementSpec("from_the_future", True, "long"))
        AppSettings.set_tag_config("armor", config)
        page = EnhancementsTab()._tag_builder_pages["armor"]
        assert page._rows[-1].enable_cb.text() == "from_the_future"
        assert page.config.to_json() == config.to_json()


# -- the switches ---------------------------------------------------------------------------

class TestTheSwitches:
    def test_each_category_and_what_it_is(self, make_tab):
        """One after the other in two columns, as 4.0 had them."""
        tab = make_tab()
        group, boxes = tab._enhancements_group, tab._enhancements_checkboxes
        assert list(boxes) == list(AppSettings.ENHANCEMENT_LABELS)
        at = {key: place(box, group) for key, box in boxes.items()}
        left, right = ["ships", "ship_items", "gear"], [
            "missions", "commodities", "journal", "medical_consumables"]
        for column in (left, right):
            assert len({at[key].x() for key in column}) == 1
            assert [at[key].y() for key in column] == sorted(at[key].y() for key in column)
        assert at["ships"].x() < at["missions"].x() and at["ships"].y() == at["missions"].y()
        for key, box in boxes.items():
            assert box.text() == AppSettings.ENHANCEMENT_LABELS[key]
            assert not box.icon().isNull()
            about = next(words for words in box.parentWidget().findChildren(Words)
                         if words.text() == i18n.tr(f"enhancements.cat_desc_{key}"))
            assert box.accessibleDescription() == about.text()
            assert about.geometry().center().y() == box.geometry().center().y()

    def test_what_it_is_works_as_the_switch(self, make_tab):
        tab, told = make_tab(), []
        tab.category_ticks_changed.connect(told.append)
        box = tab._enhancements_checkboxes["journal"]
        about = next(words for words in box.parentWidget().findChildren(Words)
                     if words.text() == box.accessibleDescription())
        click(about)
        assert (box.isChecked(), told) == (False, [True])
        click(about)
        assert (box.isChecked(), told) == (True, [True, False])

    def test_they_fold_away_as_the_sections_do(self, make_tab):
        """Open at the start, and closed its line names the categories that
        are on."""
        tab = make_tab()
        group, boxes = tab._enhancements_group, tab._enhancements_checkboxes
        assert group.title() == "Localization Enhancements" and group.is_open()
        assert all(box.isVisible() for box in boxes.values())
        click(group._head)
        assert not group.is_open() and not any(box.isVisible() for box in boxes.values())
        assert plain(group.summary()) == ", ".join(AppSettings.ENHANCEMENT_LABELS.values())
        boxes["journal"].click()
        assert "Journal" not in plain(group.summary())

    def test_a_waiting_category_puts_a_dot_on_its_line(self, make_tab):
        tab = make_tab()
        group = tab._enhancements_group
        assert not group.is_waiting()
        tab._enhancements_checkboxes["journal"].click()
        assert group.is_waiting()

    def test_an_option_stands_under_its_category(self, make_tab):
        """Its box under the icon, so its name lines up with the names."""
        tab = make_tab()
        for option, key in ((tab._standardize_ship_names_check, "ships"),
                            (tab._rs_ore_name_annotations_check, "missions")):
            box = tab._enhancements_checkboxes[key]
            following = [other for other in box.parentWidget().findChildren(WrappingCheckBox)
                         if other.y() > box.y()]
            assert min(following, key=lambda other: other.y()) is option
            (tick, text), (its_tick, its_text) = box._drawn(), option._drawn()
            assert its_tick.x() - tick.x() == INSET
            assert option.x() + its_text.x() == box.x() + text.x()

    def test_what_counts_only_with_a_category_is_greyed_out_with_it(self, make_tab):
        """Not its tags and the mission labels: a mission's text has the tags
        of what it pays out, and a commodity's one of the labels."""
        tab = make_tab(opened=SECTIONS)
        boxes, titles = tab._enhancements_checkboxes, tab._titles_page
        words = titles.findChildren(Words)
        bright = {one.styleSheet() for one in words}
        of = {"ships": [tab._standardize_ship_names_check],
              "missions": [*tab._mission_field_checkboxes.values(), titles._mt_enable,
                           *titles._title_tag_checkboxes.values(), titles.reset_btn,
                           tab._rs_ore_name_annotations_check]}
        for key, controls in of.items():
            assert all(control.isEnabled() for control in controls)
            boxes[key].click()
            assert not any(control.isEnabled() for control in controls), key
            if key == "missions":
                assert bright.isdisjoint(one.styleSheet() for one in words)
            boxes[key].click()
            assert all(control.isEnabled() for control in controls), key
            assert {one.styleSheet() for one in words} == bright
        for box in boxes.values():
            box.click()
        stay = [*tab._header_inputs.values(), tab._header_em_buttons, *(
            tab._tag_builder_pages[kind]._rows[0].enable_cb for kind in KINDS)]
        assert all(control.isEnabled() for control in stay)

    def test_an_icon_is_lit_while_its_switch_is_on(self, make_tab):
        tab = make_tab()
        for key, box in (*tab._enhancements_checkboxes.items(), (STATS, tab._stats_prepend_check)):
            def look():
                return box.icon().pixmap(18, 18).toImage()
            before = look()
            box.click()
            assert look() != before, key
            box.click()
            assert look() == before, key


# -- the sections ---------------------------------------------------------------------------

class TestTheSections:
    def test_all_are_closed_to_start_with(self, make_tab):
        tab = make_tab()
        assert [one.title() for one in tab._sections] == [
            "Missions", "Mission Titles", "Tag Builder", "Favorites"]
        assert not any(one.is_open() for one in tab._sections)

    @pytest.mark.parametrize("name", SECTIONS)
    def test_a_click_anywhere_on_its_line_opens_it(self, make_tab, name):
        """On its title, on what it says and on the room behind that."""
        tab = make_tab()
        one = section(tab, name)
        for part, x in ((one._head, 5), (one._says, 5), (one._says, one._says.width() - 5)):
            click(part, x)
            assert one.is_open() and not one._says.isVisible()
            assert [other.is_open() for other in tab._sections].count(True) == 1
            click(one._head)
            assert not one.is_open() and one._says.isVisible()

    @pytest.mark.parametrize("name", SECTIONS)
    def test_it_comes_into_view_as_it_opens(self, make_tab, name):
        """All of it, or from its top where there is no room for that."""
        tab = make_tab(1300, 560)
        one, area = section(tab, name), tab._area
        click(one._head)
        lay_out_now()
        top = place(one, area.viewport()).y()
        if one.height() <= area.viewport().height():
            assert 0 <= top <= area.viewport().height() - one.height()
        else:
            assert top == 0
        # And stays where the user scrolls it to.
        bar = area.verticalScrollBar()
        bar.setValue(0)
        tab._mission_field_checkboxes["cooldown"].click()
        lay_out_now()
        assert bar.value() == 0

    def test_the_bar_stays_in_view(self, make_tab):
        tab = make_tab(1300, 560, opened=SECTIONS)
        before = place(tab._bar, tab)
        bar = tab._area.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())
        assert place(tab._bar, tab) == before
        assert tab._bar.isVisible() and not tab._area.isAncestorOf(tab._bar)

    def test_the_tour_leaves_only_the_last_one_open(self, make_tab):
        """And what the user has opened."""
        tab = make_tab()
        section(tab, "titles").set_open(True)
        for part, opened in ((tab._favorites_group, {"titles", "favorites"}),
                             (tab.mission_labels_group, {"titles", "missions"}),
                             (tab._titles_page, {"titles"}),
                             (tab._tag_builder_group, {"titles", "tags"}),
                             (tab._tag_builder_group, {"titles", "tags"})):
            tab.show_section(part)
            assert {name for name in SECTIONS if section(tab, name).is_open()} == opened

    def test_a_long_line_is_cut_short(self, make_tab):
        tab = make_tab(1900)
        one = section(tab, "titles")
        whole = plain(one.summary())
        assert one._says.toolTip() == "" and "…" not in one._says.text()
        tab.resize(420, 900)
        lay_out_now()
        assert one._says.toolTip() == whole and "…" in one._says.text()
        assert one._says.width() >= QFontMetrics(one._says.font()).horizontalAdvance(
            plain(shortened(one.summary(), one._says.fontMetrics(), one._says.width())))

    @pytest.mark.parametrize("text, enclosing", [
        ("MIL</EM4>", "square"), ("/EM4", "angle"), ("<EM4>MIL", "square"),
        ("<EM4>MIL</EM4>", "angle")])
    def test_a_tag_with_the_games_own_codes(self, make_tab, slot_errors, text, enclosing):
        """Edit Mapping takes any text. One that closed a code nothing had
        opened could not be cut short, and the error came up with each resize
        and reached whoever told the bar of an edit or an apply."""
        config = default_config("components")
        config.enclosing = enclosing
        config.class_mapping["Military"] = (text,) * 3
        for element in config.elements:
            element.enabled = element.kind == "class"
        AppSettings.set_tag_config("components", config)
        tab = make_tab(1900)
        for width in range(1900, 400, -100):
            tab.resize(width, 900)
            lay_out_now()
        tab.set_apply_due(True)
        tab.set_apply_due(False)
        assert slot_errors == []
        assert "…" in section(tab, "tags")._says.text()


# -- the dots ---------------------------------------------------------------------------------

class TestTheDots:
    @staticmethod
    def _shown(tab) -> list:
        """What has a dot: the texts of the ticks, the titles of the boxes, the
        kinds of tag, and the one that stands alone."""
        ships_per_type = tab._ships_per_type_combo.parentWidget().findChild(Dot)
        return [
            *(box.text() for box in tab.findChildren(WrappingCheckBox) if box.is_waiting()),
            *(box.title() for box in tab.findChildren(TitledBox) if box.is_waiting()),
            *(tab._kind_buttons.text(kind) for kind in KINDS if tab._kind_buttons.is_waiting(kind)),
            *(["Ships per type"] if ships_per_type.isVisibleTo(ships_per_type.parentWidget())
              else [])]

    @staticmethod
    def _lines(tab) -> list:
        return [name for name in SECTIONS if section(tab, name).is_waiting()]

    @pytest.fixture
    def changes(self, make_tab):
        """(how to change it and back, what has its dot, its section) of each."""
        tab = make_tab()

        def combo(box):
            def turn():
                box.setCurrentIndex(0 if box.currentIndex() else 1)
            return turn

        def typed(box):
            def turn():
                box.setText(box.text() + "!" if not box.text().endswith("!") else box.text()[:-1])
                box.editingFinished.emit()
            return turn

        def picked(buttons):
            def turn():
                first, second = buttons.choices()
                buttons._buttons[second if buttons.current() == first else first].click()
            return turn

        titles = tab._titles_page
        return tab, [
            *((box.click, box.text(), "missions") for box in (
                *tab._mission_field_checkboxes.values(), tab._annotate_mission_descs_cb)),
            (combo(tab._ships_per_type_combo), "Ships per type", "missions"),
            *((typed(box), "Mission Labels", "missions") for box in (
                *tab._header_inputs.values(), tab._rep_xp_label_input)),
            (picked(tab._header_em_buttons), "Mission Labels", "missions"),
            *((box.click, box.text(), "titles") for box in titles.tag_boxes().values()),
            (combo(titles._mt_arrow), "Hauling Missions", "titles"),
            (titles._mt_enable.click, "Hauling Missions", "titles"),
            *((tab._tag_builder_pages[kind]._rows[0].enable_cb.click,
               tab._kind_buttons.text(kind), "tags") for kind in KINDS),
            *((box.click, box.text(), None) for box in (
                tab._standardize_ship_names_check, tab._rs_ore_name_annotations_check,
                tab._stats_prepend_check))]

    def test_each_change_has_one_and_the_line_it_is_under(self, changes):
        tab, each = changes
        assert self._shown(tab) == self._lines(tab) == []
        for turn, name, line in each:
            turn()
            assert self._shown(tab) == [name], name
            assert self._lines(tab) == ([line] if line else []), name
            # As the bar names it, which calls every kind of tag by one name.
            assert tab._bar_line.text() == (name if line != "tags" else "Tag Builder")
            turn()
            assert self._shown(tab) == self._lines(tab) == [], name

    def test_a_category_has_one(self, make_tab):
        tab = make_tab()
        tab._enhancements_checkboxes["journal"].click()
        assert (self._shown(tab), self._lines(tab)) == (["Journal"], [])

    def test_a_boxs_stands_behind_its_title(self, make_tab):
        tab = make_tab(opened=["missions"])
        tab._header_em_buttons._buttons["EM4"].click()
        box, dot = tab.mission_labels_group, tab.mission_labels_group._dot
        assert box.is_waiting() and dot.isVisible()
        title_ends = box.fontMetrics().horizontalAdvance(box.title())
        assert title_ends < dot.x() < title_ends + 40 and 0 <= dot.y() < box.fontMetrics().height()

    def test_the_one_tag_that_is_not_generated_has_none(self, make_tab):
        """[BP Complete] is woven in on load."""
        tab = make_tab()
        tab._titles_page._title_tag_checkboxes[AppSettings.MISSION_TITLE_TAG_BP_COMPLETE].click()
        assert self._shown(tab) == self._lines(tab) == []

    def test_tags_that_nothing_says_more_of(self, make_tab):
        """The set's stamp is another, and no kind differs from what is on
        record: the bar then says Tag Builder, so its line has the dot."""
        tab = make_tab()
        AppSettings.set_tag_config_stamp("another")
        tab.refresh_tag_builder_dirty_state()
        assert tab._bar_line.text() == "Tag Builder"
        assert (self._shown(tab), self._lines(tab)) == ([], ["tags"])

    def test_none_before_there_is_a_set(self, tmp_profile, qapp, english_ui):
        """On a first start everything waits, which the bar says."""
        tab = EnhancementsTab()
        assert tab._needs_generating()
        assert self._shown(tab) == self._lines(tab) == []
        # What is changed meanwhile has one, whether it is saved yet or not.
        tab._mission_field_checkboxes["cooldown"].click()
        tab._tag_builder_pages["missiles"]._rows[0].enable_cb.click()
        assert self._shown(tab) == ["Cooldown", "Missiles"]
        assert self._lines(tab) == ["missions", "tags"]

    def test_the_picked_kinds_can_be_seen_on_the_accent(self, make_tab):
        tab = make_tab(opened=["tags"])
        buttons = tab._kind_buttons
        for kind in KINDS[:2]:
            tab._tag_builder_pages[kind]._rows[0].enable_cb.click()
        looks = {kind: buttons._dots[kind].styleSheet() for kind in KINDS[:2]}
        assert looks[KINDS[0]] != looks[KINDS[1]]
        buttons._buttons[KINDS[1]].click()
        assert {kind: buttons._dots[kind].styleSheet() for kind in KINDS[:2]} == {
            KINDS[0]: looks[KINDS[1]], KINDS[1]: looks[KINDS[0]]}


# -- its shape ------------------------------------------------------------------------------

def cut_off(tab, least: int = 10) -> list:
    """What shows and has less room than all of its text needs. There have to
    be more than *least* texts, or nothing was looked at."""
    found = []
    parts = [part for kind in (QLabel, QPushButton, WrappingCheckBox)
             for part in tab.findChildren(kind) if part.isVisible() and part.text()]
    assert len(parts) > least
    for part in parts:
        width, height = part.width(), part.height()
        if part.hasHeightForWidth():
            longest = part.minimumSizeHint().width() if isinstance(part, QLabel) else 0
            fits = height >= part.heightForWidth(width) and width >= longest
        elif isinstance(part, CrateLine):       # its text has the colors in it too
            words = QFontMetrics(part.font()).horizontalAdvance(plain(part.markup()))
            fits = height >= part.fontMetrics().height() and width >= words + 20
        else:
            metrics = part.fontMetrics()
            fits = (height >= metrics.height()
                    and width >= metrics.horizontalAdvance(part.text()) + 8 * part.inherits(
                        "QPushButton"))
        if not fits:
            found.append((type(part).__name__, part.text(), part.size(), part.sizeHint()))
    for combo in tab.findChildren(QComboBox):
        if combo.isVisible() and combo.width() < combo.sizeHint().width():
            found.append(("combo", combo.currentText(), combo.width(), combo.sizeHint()))
    return found


def places(tab) -> list:
    """Where everything on the page stands, with its size and its text."""
    return [(type(part).__name__, place(part, tab._settings), part.size(),
             part.text() if isinstance(part, (QLabel, QPushButton, WrappingCheckBox)) else "")
            for part in tab._settings.findChildren(QWidget) if part.isVisible()]


class TestItsShape:
    @pytest.mark.parametrize("language", [name for name in LANGUAGES if name != "english"])
    def test_a_switch_leaves_it_as_a_start_in_that_language(self, make_tab, language):
        """Widths are shared out when the page is built: the labels of the
        route kept the old language's, so the preview stood out of line."""
        switched = make_tab(1300, opened=["titles"])
        i18n.set_language(language)
        switched.retranslate_ui()
        started = make_tab(1300, opened=["titles"])
        for tab in (switched, started):
            for one in tab._sections:
                one.set_open(True)
            lay_out_now()
            lay_out_now()
        assert places(switched) == places(started)

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_the_card_is_never_cut_off(self, make_tab, language):
        """Its buttons take the width of their text in every language. Only its
        line is cut short, and then has all of it as its tooltip."""
        i18n.set_language(language)
        tab = make_tab()
        for change, button in ((tab._stats_prepend_check.click, tab._generate_enhancements_btn),
                               (lambda: (tab._stats_prepend_check.click(),
                                         tab.set_apply_due(True)), tab._apply_btn)):
            change()
            for width in (1900, 1000, 700, 500):
                tab.resize(width, 900)
                lay_out_now()
                lay_out_now()
                short = [found for found in cut_off(tab._bar, 2) if found[0] != "ShortenedLabel"]
                assert button.isVisible() and short == [], width

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_nothing_is_cut_off(self, make_tab, language):
        """Whatever the window's width, with everything open and after a
        language switch while it was closed."""
        tab = make_tab(opened=[])
        i18n.set_language(language)
        tab.retranslate_ui()
        for one in tab._sections:
            one.set_open(True)
        lay_out_now()
        # The least it can be shown in, which hangs on the font and the language.
        least = tab._settings.minimumSizeHint().width() + tab._area.verticalScrollBar(
            ).sizeHint().width() + tab.width() - tab._area.width()
        assert least < 1300
        for width in (4000, 2500, 1868, 1500, 1300, least + 60, least):
            tab.resize(width, 900)
            lay_out_now()
            lay_out_now()
            assert cut_off(tab._settings) == [], width
            assert tab._area.horizontalScrollBar().maximum() == 0, width
            for kind in KINDS:
                tab._kind_buttons._buttons[kind].click()
                lay_out_now()
                assert cut_off(tab._tag_builder_group) == [], (width, kind)

    def test_a_small_window_scrolls_and_asks_nothing_of_the_window(self, make_tab):
        tab = make_tab(1300, 700, opened=SECTIONS)
        assert tab.minimumSizeHint().width() < 200 and tab.minimumSizeHint().height() < 200
        tab.resize(500, 300)
        lay_out_now()
        assert tab._area.verticalScrollBar().maximum() > 0

    def test_the_boxes_stand_beside_each_other_while_there_is_room(self, make_tab):
        """And then they are equally high, with their titles on one line."""
        tab = make_tab(6000, opened=["missions", "titles"])
        titles = tab._titles_page
        pairs = ((tab._details_group, tab.mission_labels_group),
                 (titles.hauling_box, titles._title_tag_checkboxes["rs"].parentWidget()
                  .parentWidget()))
        for width, beside in ((6000, True), (900, False)):
            tab.resize(width, 1500)
            lay_out_now()
            lay_out_now()
            for first, second in pairs:
                one, other = (place(box, tab._settings) for box in (first, second))
                assert (one.y() == other.y()) is beside, width
                assert (first.height() == second.height()) is beside, width
                if beside:
                    assert one.x() + first.width() < other.x()

    def test_the_rows_do_not_spread(self, make_tab):
        """The shorter of two columns keeps the distance of the longer one's
        lines, so that they stay level."""
        tab = make_tab(2500, opened=["missions"])
        boxes = tab._mission_field_checkboxes
        rows = [place(boxes[name], tab._settings).y() + boxes[name].height() // 2 for name in (
            "mission_type", "difficulty", "spawns", "reputation")]
        right = [place(box, tab._settings).y() + box.height() // 2 for box in (
            boxes["blueprints"], tab._annotate_mission_descs_cb, boxes["ace"], boxes["cooldown"])]
        assert all(abs(a - b) <= 1 for a, b in zip(rows, right))
        assert {b - a for a, b in zip(rows, rows[1:])} <= {31, 32, 33}

    def test_nothing_moves_with_the_kind_of_tag(self, make_tab):
        tab = make_tab(opened=["tags"])
        places = set()
        for kind in KINDS:
            tab._kind_buttons._buttons[kind].click()
            lay_out_now()
            page = tab._tag_builder_pages[kind]
            places.add((tab._tag_builder_group.height(), place(tab._reset_tag_btn, tab).y(),
                        *(place(part, tab).x() for part in (
                            page._rows[0].style_combo, page._rows[0].edit_btn or tab,
                            page.sep_combo.parentWidget()))))
        assert len(places) == 1

    def test_the_frames_are_in_place_before_they_are_filled(
            self, tmp_profile, qapp, monkeypatch):
        """Qt styles all that is in a frame again as that gets a parent. Put
        into its frames once it was done, the page made every start of the app
        a quarter of a second longer."""
        in_place = {}

        def watch(name):
            build = getattr(EnhancementsTab, name)

            def watched(tab):
                frame = tab._page if name == "_build_bar" else tab._settings
                in_place[name] = tab.isAncestorOf(frame)
                return build(tab)
            monkeypatch.setattr(EnhancementsTab, name, watched)

        parts = ("_build_bar", "_build_enhancements_group", "_build_missions_section",
                 "_build_titles_section", "_build_tag_builder_section",
                 "_build_favorites_section")
        for name in parts:
            watch(name)
        EnhancementsTab()
        assert in_place == dict.fromkeys(parts, True)

    def test_no_box_takes_the_room_that_is_left_over(self, make_tab):
        """The first one did, and was higher than what is in it."""
        tab = make_tab(1900, 1500)
        high = tab._enhancements_group.height()
        tab.resize(1900, 800)
        lay_out_now()
        assert tab._enhancements_group.height() == high
        assert high == tab._enhancements_group.heightForWidth(tab._enhancements_group.width())


# -- the previews ----------------------------------------------------------------------------

class TestThePreviews:
    OUT_OF_THE_BOX = ("Master Rank - Direct Medium Cargo Haul - Area18, ArcCorp > Lorville, Hurston"
                      " [50 Rep]")

    @staticmethod
    def _title(tab) -> str:
        """What both say: the line of the section, and the preview in it."""
        line, page = section(tab, "titles").summary(), tab._titles_page.preview
        assert page.markup().startswith(line)
        assert plain(page.markup()) == page.accessibleName()
        return plain(line)

    def test_a_hauls_title(self, make_tab):
        tab = make_tab()
        page = tab._titles_page
        assert self._title(tab) == self.OUT_OF_THE_BOX
        page._mt_arrow.setCurrentIndex(page._mt_arrow.findData("to"))
        page._mt_abbrev_boxes["cargo"].click()
        page._title_tag_checkboxes["rep_track"].click()
        assert self._title(tab) == (
            "Master Rank - Direct Medium Haul - Area18, ArcCorp to Lorville, Hurston"
            " [50 Rep (Hauling)]")
        page._title_tag_checkboxes["rep"].click()
        assert self._title(tab).endswith("Hurston")
        page.reset_btn.click()
        assert self._title(tab) == self.OUT_OF_THE_BOX

    def test_the_rep_label_is_shown_as_it_is_typed_and_saved_once_it_is_done(self, make_tab):
        tab = make_tab()
        box = tab._rep_xp_label_input
        box.clear()
        QTest.keyClicks(box, "Points")
        assert self._title(tab).endswith("[50 Points]")
        assert AppSettings.get_rep_xp_label() == "Rep"
        box.editingFinished.emit()
        assert AppSettings.get_rep_xp_label() == "Points"

    def test_without_a_route_it_says_so(self, make_tab):
        """As the preview did before. The closed line has only the title."""
        tab = make_tab()
        tab._titles_page._mt_enable.click()
        assert self._title(tab) == "Master Rank - Direct Medium Cargo Haul [50 Rep]"
        assert plain(tab._titles_page.preview.markup()).endswith("[50 Rep]  (route off)")
        tab._titles_page._mt_enable.click()
        assert plain(tab._titles_page.preview.markup()) == self.OUT_OF_THE_BOX

    def test_without_the_missions_it_is_the_games_own(self, make_tab):
        tab = make_tab()
        tab._enhancements_checkboxes["missions"].click()
        assert section(tab, "titles").summary() == (
            "<DIM>Master Rank - Direct Medium Cargo Haul</DIM>")

    def test_the_lines_of_a_mission(self, make_tab):
        """The ones that are ticked, by their names and in their order."""
        tab = make_tab()
        names = [i18n.tr(key) for _field, key in MISSION_FIELDS]
        assert plain(section(tab, "missions").summary()) == ", ".join(names)
        tab._mission_field_checkboxes["cooldown"].click()
        assert plain(section(tab, "missions").summary()) == ", ".join(
            name for name in names if name != "Cooldown")

    @pytest.mark.parametrize("kind", KINDS)
    def test_a_tag(self, make_tab, kind):
        tab = make_tab()
        page = tab._tag_builder_pages[kind]
        for row in page._rows:
            row.enable_cb.setChecked(True)
        with_all = plain(page.preview.markup())
        assert with_all in plain(section(tab, "tags").summary())
        page.placement_combo.setCurrentIndex(1 - page.placement_combo.currentIndex())
        page.enc_combo.setCurrentIndex(page.enc_combo.findData("round"))
        other = plain(page.preview.markup())
        assert other != with_all and "(" in other and other in plain(section(tab, "tags").summary())
        for row in page._rows:
            row.enable_cb.setChecked(False)
        name = plain(page.preview.markup())
        assert name.endswith("   (no tag — every element is empty or disabled)")
        assert name.split("   ")[0] not in plain(section(tab, "tags").summary())

    def test_the_closed_line_has_the_tags_that_are_written(self, make_tab):
        """Out of the box those of the ship items. The preview on the page
        shows what a tag looks like with its category off too."""
        tab = make_tab()
        assert plain(section(tab, "tags").summary()) == (
            "[MIL-S2-A] FR-76    [IR-S1] Marksman I Missile    [E-S2] MaxOx NN-14")
        for kind in ("commodities", "armor"):
            tab._tag_builder_pages[kind]._rows[0].enable_cb.setChecked(True)
        tab._enhancements_checkboxes["ship_items"].click()
        line = plain(section(tab, "tags").summary())
        assert line == "Agricium [CF]    [H] ADP-mk4 Core"
        assert plain(tab._tag_builder_pages["components"].preview.markup()) == "[MIL-S2-A] FR-76"
        tab._enhancements_checkboxes["gear"].click()
        assert plain(section(tab, "tags").summary()) == "Agricium [CF]"
        tab._enhancements_checkboxes["commodities"].click()
        assert section(tab, "tags").summary() == ""

    def test_the_favorites_once_it_is_applied(self, make_tab):
        tab = make_tab()
        assert plain(section(tab, "favorites").summary()) == "*Anvil F8C Lightning"
        tab.favorite_prefix_combo.setCurrentIndex(tab.favorite_prefix_combo.findData("!"))
        assert plain(section(tab, "favorites").summary()) == "*Anvil F8C Lightning"
        tab._apply_prefix_btn.click()
        assert plain(section(tab, "favorites").summary()) == "!Anvil F8C Lightning"

    def test_an_import_shows(self, make_tab):
        tab = make_tab()
        AppSettings.set_mission_detail_field("cooldown", False)
        AppSettings.set_rep_xp_label("XP")
        AppSettings.set_favorite_prefix("!")
        config = default_config("components")
        config.placement = "append"
        AppSettings.set_tag_config("components", config)
        tab.reload_tag_builder_from_settings()
        said = [plain(one.summary()) for one in tab._sections]
        assert "Cooldown" not in said[0] and said[1].endswith("[50 XP]")
        assert said[2].startswith("FR-76 [MIL-S2-A]") and said[3].startswith("!")
        assert plain(tab._tag_builder_pages["components"].preview.markup()) == "FR-76 [MIL-S2-A]"


# -- what the resets do ----------------------------------------------------------------------------

class TestTheTips:
    def test_a_preview_says_what_is_bright_and_what_is_dimmed(self, make_tab):
        tab = make_tab(opened=SECTIONS)
        for language in ("english", "german"):
            i18n.set_language(language)
            tab.retranslate_ui()
            labels = [label for label in tab.findChildren(QLabel)
                      if label.text() == i18n.tr("enhancements.preview_label")]
            # A crate's label has colors of its own, which say something else.
            lines = [line for line in tab.findChildren(GameLine) if not isinstance(line, CrateLine)]
            assert len(labels) == len(lines) == len(KINDS) + 1       # one for the titles
            assert {part.toolTip() for part in (*labels, *lines)} == {
                wrapped_tip(i18n.tr("enhancements.preview_hint"))}, language

    def test_each_looks_like_any_other(self, make_tab, qapp):
        """Qt hands what a widget's style sheet says on to its tooltip: the one
        of Generate was in bold while the button was greyed out, and those of
        the previews were as dark as the game."""
        tab = make_tab(opened=SECTIONS)
        tab.activateWindow()
        qapp.processEvents()                  # or becoming active closes the tip

        def look(widget) -> tuple:
            QToolTip.showText(tab.mapToGlobal(QPoint(5, 5)), "What it is", widget)
            qapp.processEvents()
            tip = next(top for top in qapp.topLevelWidgets()
                       if top.metaObject().className() == "QTipLabel" and top.isVisible())
            back = tip.grab().toImage().pixelColor(3, tip.height() - 4).name()
            return tip.font().toString(), tip.width(), tip.height(), back

        usual = look(tab)
        with_one = [part for part in tab.findChildren(QWidget) if part.toolTip()]
        assert {tab._generate_enhancements_btn, tab._reset_tag_btn, tab._titles_page.preview,
                tab._rep_xp_label_input} <= set(with_one)
        assert not tab._generate_enhancements_btn.isEnabled()
        tab._bar_line.setToolTip("cut short")
        for part in (*with_one, tab._bar_line):
            assert look(part) == usual, f"{part!r} {part.toolTip()[:60]}"
        QToolTip.hideText()


class TestTheResets:
    @staticmethod
    def _titles_all_changed(tab):
        page = tab._titles_page
        for combo in (page._mt_placement, page._mt_arrow, page._mt_sep, page._mt_rank_sep,
                      page._mt_detail):
            combo.setCurrentIndex(combo.count() - 1)
        for box in (page._mt_enable, page._mt_standardize, page._mt_shorten_titles,
                    page._mt_shorten_sizes, *page._mt_abbrev_boxes.values(),
                    *page._title_tag_checkboxes.values()):
            box.click()
        default = default_config(MISSION_TITLES).to_dict()
        changed = page.config.to_dict()
        # Every field a hauling title has, so none can be forgotten below.
        assert {name for name in changed if changed[name] != default[name]} == {
            "elements", "placement", "route_arrow", "title_separator", "rank_separator",
            "location_detail", "standardize_hauling_names", "abbreviated_phrases",
            "shortened_sizes"}
        return page

    def test_mission_titles_go_back_whole(self, make_tab):
        """Route arrow, title separator and location detail used to stay as
        they were."""
        tab = make_tab()
        page = self._titles_all_changed(tab)
        page.reset_btn.click()
        assert page.config.to_json() == default_config(MISSION_TITLES).to_json()
        assert page._mt_arrow.currentData() == page.config.route_arrow
        assert page._mt_enable.isChecked() and page._mt_arrow.isEnabled()
        assert AppSettings.get_mission_title_tags() == page.title_tags() == {
            tag: AppSettings.get_mission_title_tag_default(tag) for tag in page.title_tags()}
        # As on a page that never changed.
        fresh = make_tab()._titles_page
        for name, box in vars(fresh).items():
            if isinstance(box, QComboBox):
                assert getattr(page, name).currentIndex() == box.currentIndex(), name
            elif name.startswith("_mt_") and hasattr(box, "isChecked"):
                assert getattr(page, name).isChecked() == box.isChecked(), name

    def test_the_tag_builders_leaves_the_titles_alone(self, make_tab):
        """And resets every kind, as its tip says."""
        tab = make_tab()
        titles = self._titles_all_changed(tab).config.to_json()
        tags = AppSettings.get_mission_title_tags()
        for kind in KINDS:
            tab._tag_builder_pages[kind]._rows[0].enable_cb.click()
        tab._reset_tag_btn.click()
        for kind in KINDS:
            assert tab._tag_builder_pages[kind].config.to_json() == default_config(kind).to_json()
        assert tab._titles_page.config.to_json() == titles
        assert AppSettings.get_mission_title_tags() == tags

    def test_neither_saves_the_tag_configs(self, make_tab):
        """They wait for Generate Enhancements, as their tips say."""
        saved = TagConfig.from_json(default_config("missiles").to_json())
        saved.separator = "dot"
        AppSettings.set_tag_config("missiles", saved)
        tab = make_tab()
        tab._reset_tag_btn.click()
        assert AppSettings.get_tag_config("missiles").separator == "dot"
        tab._on_generate_enhancements_clicked()
        assert AppSettings.get_tag_config("missiles").separator == "hyphen"


# -- its own widgets -------------------------------------------------------------------------------

class TestJoinedButtons:
    @pytest.fixture
    def buttons(self, qapp):
        return JoinedButtons((("a", "One"), ("b", "A longer one"), ("c", "Three")), "b")

    def test_only_a_click_is_a_pick(self, buttons):
        picked = []
        buttons.picked.connect(picked.append)
        assert (buttons.current(), buttons.choices()) == ("b", ["a", "b", "c"])
        buttons.set_current("c")
        buttons.set_text("c", "Other")
        assert (buttons.current(), buttons.text("c"), picked) == ("c", "Other", [])
        buttons._buttons["a"].click()
        assert (buttons.current(), picked) == ("a", ["a"])
        # As a screen reader does it: a click is not sent then.
        buttons._buttons["b"].toggle()
        assert (buttons.current(), picked) == ("b", ["a", "b"])
        buttons._buttons["b"].toggle()                   # one always is picked
        assert (buttons.current(), picked) == ("b", ["a", "b"])

    def test_picking_moves_nothing(self, buttons):
        """The picked one is bold, and so wider, but for the room kept for it."""
        widths = set()
        for data in buttons.choices():
            buttons.set_current(data)
            buttons.refresh_styles()
            widths.add(buttons.sizeHint().width())
        assert len(widths) == 1

    def test_an_unknown_or_no_choice(self, qapp):
        assert JoinedButtons((("a", "One"),), "gone").current() == "a"
        assert JoinedButtons(()).current() is None

    def test_its_dots_take_no_room_from_the_text_and_no_click(self, qapp):
        buttons = JoinedButtons((("a", "One"), ("b", "Two")), marks=True)
        buttons.resize(600, 30)
        buttons.show()
        button, dot = buttons._buttons["b"], buttons._dots["b"]
        buttons.set_waiting("b", True)
        assert buttons.is_waiting("b") and not buttons.is_waiting("a")
        metrics = QFontMetrics(button.font())
        text_ends = (button.width() + metrics.horizontalAdvance("Two")) // 2
        assert text_ends + 2 < dot.x() and dot.geometry().right() < button.width() - 1
        # Nor do they spread over the room there is.
        assert buttons._buttons["a"].width() + button.width() < 300
        QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=dot.geometry().center())
        assert buttons.current() == "b"
        buttons.close()


class TestWrappingCheckBox:
    LONG = "Standardize the names of everything that is hauled (as one company has them)"

    def test_a_long_text_takes_more_lines(self, qapp):
        box = WrappingCheckBox(self.LONG)
        one_line = box.sizeHint().width()
        assert box.heightForWidth(one_line) == box.sizeHint().height() == box.LOWEST
        assert box.minimumSizeHint().width() == box.NARROWEST < one_line
        line = box.fontMetrics().lineSpacing()
        assert box.heightForWidth(one_line - 8) >= 2 * line
        heights = [box.heightForWidth(width) for width in range(one_line, box.NARROWEST, -20)]
        assert heights == sorted(heights) and heights[-1] >= 3 * line

    def test_all_of_it_is_drawn(self, qapp):
        """The last line of it too, wherever the width breaks it."""
        box = WrappingCheckBox(self.LONG)
        for width in (box.sizeHint().width(), 320, 250, box.NARROWEST):
            box.resize(width, box.heightForWidth(width))
            _tick, text = box._drawn()
            assert text.right() < width and text.bottom() < box.height()
            picture = box.grab().toImage()
            back = picture.pixel(width - 1, 0)
            line = box.fontMetrics().height()
            last = [(x, y) for y in range(text.bottom() - line + 1, text.bottom() + 1)
                    for x in range(text.left(), text.left() + 40) if picture.pixel(x, y) != back]
            assert last, width

    @pytest.mark.parametrize("inset", [0, INSET])
    @pytest.mark.parametrize("height", [24, 32, 60])
    def test_where_a_click_counts(self, qapp, height, inset):
        """On the box, its words and what is between them, in the middle of its
        line, and not beside them."""
        box = WrappingCheckBox("Short", inset=inset)
        box.resize(400, height)
        box.show()
        tick, text = box._drawn()
        assert tick.x() == inset + WrappingCheckBox.BOX_LEFT and text.x() == inset + INSET
        assert abs(text.center().y() - height // 2) <= 1 and abs(
            tick.center().y() - height // 2) <= 1
        assert tick.right() < text.left()
        on = False
        for x, counts in ((tick.center().x(), True), ((tick.right() + text.left()) // 2, True),
                          (text.center().x(), True), (text.right() + 20, False), (380, False)):
            QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(x, height // 2))
            on ^= counts
            assert box.isChecked() is on, x
        box.close()

    def test_its_dot_is_drawn_behind_the_text(self, qapp):
        box = WrappingCheckBox("Short")
        box.resize(box.sizeHint())
        _tick, text = box._drawn()
        at = text.right() + 10, box.height() // 2
        clear = box.grab().toImage().pixel(*at)
        box.set_waiting(True)
        assert box.is_waiting() and box.grab().toImage().pixel(*at) != clear
        box.set_waiting(False)
        assert box.grab().toImage().pixel(*at) == clear


class TestBeside:
    """Two parts that like to be 300 and 200 wide and can do with 100 each."""

    class _Part(QWidget):
        def __init__(self, likes: int, high: int):
            super().__init__()
            self._likes, self._high = likes, high
            self.setMinimumWidth(100)

        def sizeHint(self):  # noqa: N802 (Qt's name)
            return self.minimumSize().expandedTo(self.size() * 0 + type(self.size())(
                self._likes, self._high))

    def _layout(self, **how):
        self.parts = self._Part(300, 40), self._Part(200, 60)
        self.holder = QWidget()
        layout = Beside(*self.parts, gap=20, line_gap=5, **how)
        self.holder.setLayout(layout)
        return layout

    @pytest.mark.parametrize("how, width, widths", [
        ({}, 520, (300, 200)), ({}, 519, None), ({}, 620, (300, 300)), ({}, 1020, (500, 500)),
        # Half each only as far as that suits the wider one.
        ({}, 560, (300, 240)),
        ({"share": 0}, 1020, (300, 700)), ({"share": .75}, 620, (375, 225)),
        ({"slack": (50, 0)}, 480, (260, 200)), ({"slack": (50, 0)}, 469, None),
        ({"slack": (50, 30)}, 450, (250, 180)), ({"slack": (50, 30)}, 439, None),
        # Never less than they can do with.
        ({"slack": (900, 900)}, 320, (100, 200)), ({"slack": (900, 900)}, 219, None)])
    def test_the_widths(self, qapp, how, width, widths):
        layout = self._layout(**how)
        assert layout.widths(width) == widths
        self.holder.resize(width, 300)
        layout.setGeometry(self.holder.rect().adjusted(0, 0, 0, 60 - 300))
        first, second = (part.geometry() for part in self.parts)
        if widths:
            assert (first.width(), second.width()) == widths
            assert second.x() == first.width() + 20 and first.y() == second.y()
            assert first.height() == second.height() == 60
            assert layout.heightForWidth(width) == 60
        else:
            assert first.width() == second.width() == width
            assert (first.y(), second.y()) == (0, 45)
            assert layout.heightForWidth(width) == 105

    def test_what_it_asks_for(self, qapp):
        layout = self._layout()
        assert (layout.sizeHint().width(), layout.sizeHint().height()) == (520, 60)
        assert layout.minimumSize().width() == 100


def test_a_wide_button_is_never_narrower_than_its_text(qapp):
    """A longer language would be cut off where a row is squeezed."""
    button = WideButton(60)
    button.setText("A good deal longer than that")
    assert button.minimumSizeHint().width() > button.fontMetrics().horizontalAdvance(button.text())
    button.setText("OK")
    assert button.minimumSizeHint().width() == button.sizeHint().width() == 60


class TestWords:
    def test_one_line_where_there_is_room_and_more_where_there_is_not(self, qapp):
        words = Words()
        words.setText("The game fills in the real pickup and drop-off locations.")
        wide, high = words.sizeHint().width(), words.sizeHint().height()
        assert words.heightForWidth(wide) == high < 2 * words.fontMetrics().height()
        assert words.heightForWidth(wide // 2) > high
        assert words.minimumSizeHint().width() < wide // 3

    def test_a_note_does_not_ask_for_all_of_it(self, qapp):
        note = Words(120)
        note.setText("A text that is a good deal longer than that.")
        assert note.sizeHint().width() == 120
        note.setText("Short")
        assert note.sizeHint().width() < 120


class TestAGameLine:
    MARKUP = "[MIL-S2-A] <DIM>FR-76</DIM> <EM4>[50 Rep]</EM4> <EM3>DIRECT</EM3> & <b>"

    @pytest.mark.parametrize("points", [8, 9, 10.5, 14])
    def test_it_is_as_wide_as_its_text(self, qapp, points):
        """It wrapped at the width it asked for."""
        before = qapp.font()
        font = qapp.font()
        font.setPointSizeF(points)
        qapp.setFont(font)
        try:
            line = GameLine()
            line.show_line(self.MARKUP)
            line.show()
            assert line.heightForWidth(line.sizeHint().width()) == line.heightForWidth(4000)
            assert line.heightForWidth(line.sizeHint().width() - 40) > line.heightForWidth(4000)
            line.close()
        finally:
            qapp.setFont(before)

    def test_what_it_shows(self, qapp):
        line = GameLine()
        line.show_line(self.MARKUP)
        assert line.markup() == self.MARKUP
        assert "<u>DIRECT</u>" in line.text() and "&amp; &lt;b&gt;" in line.text()
        assert line.accessibleName() == "[MIL-S2-A] FR-76 [50 Rep] DIRECT & <b>"

    def test_cut_short(self, qapp):
        metrics = QFontMetrics(qapp.font())
        whole = metrics.horizontalAdvance(plain(self.MARKUP))
        assert shortened(self.MARKUP, metrics, whole) == self.MARKUP
        lengths = []
        for width in range(whole - 1, 0, -3):
            cut = shortened(self.MARKUP, metrics, width)
            assert plain(cut).endswith("…") or plain(cut) == "…"
            assert plain(self.MARKUP).startswith(plain(cut)[:-1].rstrip())
            assert metrics.horizontalAdvance(plain(cut)) <= max(
                width, metrics.horizontalAdvance("…")), width
            for tag in ("DIM", "EM4", "EM3"):
                assert cut.count(f"<{tag}>") == cut.count(f"</{tag}>"), cut
            lengths.append(len(plain(cut)))
        assert lengths == sorted(lengths, reverse=True)

    @pytest.mark.parametrize("markup", [
        "[MIL</EM4>-S2-A] <DIM>FR-76</DIM> and some more",
        "</EM4></EM3></DIM> and some more",
        "<EM4>[50 </EM4></EM4>Rep]</EM4> and some more",
        "<EM3>one </EM4>two</EM3> and some more",
        "<EM4>never closed and some more"])
    def test_cut_short_with_codes_that_do_not_match(self, qapp, markup):
        metrics = QFontMetrics(qapp.font())
        for width in range(metrics.horizontalAdvance(plain(markup)) - 1, 0, -3):
            cut = plain(shortened(markup, metrics, width))
            assert cut.endswith("…") and plain(markup).startswith(cut[:-1].rstrip())


# -- in the window ---------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def window(qapp, tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        win = build_main_window(tmp_path_factory.mktemp("page"), patch,
                                AppSettings.UI_MODE_ADVANCED)
        win.resize(1100, 760)
        win.show()
        QTest.qWait(1)
        yield win
        retire_main_window(win)


class TestInTheWindow:
    def test_the_tour_points_at_what_it_talks_about(self, window, qapp):
        """Its steps open the section they are about."""
        tab = window.enhancements_tab
        window.tabs.setCurrentIndex(0)
        wiring = window._tutorial_step_wiring()
        steps = [step for step in wiring if step.startswith("enh")]
        assert len(steps) == 5
        for step in steps:
            wiring[step]["pre_action"]()
            qapp.processEvents()
            target = wiring[step]["target"]()
            assert target.isVisible(), step
            if tab._area.isAncestorOf(target):
                top = target.mapTo(tab._area.viewport(), QPoint(0, 0)).y()
                assert 0 <= top < tab._area.viewport().height(), step
                if target.height() <= tab._area.viewport().height():
                    assert top + target.height() <= tab._area.viewport().height(), step
        for one in tab._sections:
            one.set_open(False)

    def test_a_theme_swap_colors_it_again(self, window, monkeypatch):
        """Each theme's colors for the code and this tab alone: giving them to
        the app draws every window the run has made so far again."""
        tab = window.enhancements_tab
        looks = []
        # With something greyed out, as that color is the theme's too.
        missions = tab._enhancements_checkboxes["missions"]
        missions.click()
        greyed = tab._titles_page.findChild(Words)
        try:
            for theme in (THEME_LIGHT, THEME_SCLE):
                colors = _palette_for(theme)
                monkeypatch.setattr(AppSettings, "get_theme", staticmethod(lambda t=theme: t))
                monkeypatch.setattr(
                    QApplication, "palette", staticmethod(lambda *_args, c=colors: c))
                tab.setPalette(colors)
                window.refresh_action_buttons()
                titles = section(tab, "titles")
                looks.append((
                    tab._enhancements_checkboxes["ships"].icon().pixmap(18, 18).toImage(),
                    tab._star.pixmap().toImage(), titles.styleSheet(), titles._says.text(),
                    titles.findChild(Dot).styleSheet(), greyed.styleSheet(),
                    tab._kind_buttons._buttons["components"].styleSheet(),
                    tab._header_inputs["details"].styleSheet(), tab._bar.styleSheet(),
                    tab._tag_builder_pages["commodities"].crate_warning.styleSheet()))
                # The game's own colors stay.
                assert tab._titles_page.preview.styleSheet() == GameLine().styleSheet()
                assert (tab._tag_builder_pages["commodities"].crate.styleSheet()
                        == CrateLine().styleSheet() != GameLine().styleSheet())
        finally:
            monkeypatch.undo()
            tab.setPalette(QApplication.palette())
            window.refresh_action_buttons()
            missions.click()
        assert greyed.styleSheet() == ""
        assert all(light != dark for light, dark in zip(*looks))

    def test_the_boxes_of_a_label_are_as_wide_as_each_other(self, window):
        fields = [*window.enhancements_tab._header_inputs.values(),
                  window.enhancements_tab._rep_xp_label_input]
        assert all(isinstance(field, QLineEdit) for field in fields)
        assert len({field.width() for field in fields}) == 1
        # With room for the game's own words.
        longest = max(AppSettings.MISSION_HEADER_DEFAULTS.values(), key=len)
        assert QFontMetrics(fields[0].font()).horizontalAdvance(longest) + 20 < fields[0].width()

    def test_it_scrolls_by_itself_in_the_window(self, window):
        """Only its own area has a bar, not the one around every tab."""
        tab = window.enhancements_tab
        window.tabs.setCurrentWidget(tab)
        window.resize(1400, 760)
        for one in tab._sections:
            one.set_open(True)
        QTest.qWait(1)
        lay_out_now()
        outer = tab.findChild(QScrollArea)
        assert outer is not tab._area and outer.isAncestorOf(tab._area)
        assert outer.verticalScrollBar().maximum() == 0
        assert outer.horizontalScrollBar().maximum() == 0
        assert tab._area.verticalScrollBar().maximum() > 0
        for one in tab._sections:
            one.set_open(False)
