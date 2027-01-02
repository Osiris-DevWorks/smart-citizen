"""A crate's label on the Tag Builder's Commodities page (5.0.0, #661).

The tractor beam names a crate on one line that the game cuts off at a fixed
width: a long commodity tag takes the average quality behind it with it. The page
shows that line as the game would, and warns while the quality is not all there.

The width is in no file of the game's. It was measured in three screenshots of
Star Citizen 5.0.0 (25 Dec 2026), one of them with a ruler for a name, and the
first tests hold the code to where the game cut each of the three.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QStackedWidget

from src.gui.enhancements_tab import KINDS, EnhancementsTab, _TagBuilderPage
from src.gui.enhancements_widgets import (
    GAME_BLUE, GAME_DIM, GAME_TEXT, Caution, CrateLine, GameLine, as_html, lay_out_now,
)
from src.utils import i18n
from src.utils.enhancement_preview import (
    CRATE_NAME, CRATE_QUALITY, CRATE_ROOM, crate_label, cut_as_on_a_crate, plain, tag_of,
)
from src.utils.settings import AppSettings
from src.utils.tag_builder import ENCLOSINGS, SEPARATORS, default_config

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parent.parent
RULER = "Tin05ABC10ABC15ABC20ABC25ABC30ABC35ABC40ABC45ABC50ABC55ABC60"
# What the 1/8 SCU crates hold, the only ones with a quality that is not 0
# (DataForge of 5.0.205, carryable_2h_*_eighthscu_commodity_*).
CRATE_METALS = """agricium aluminum aslarite beryl bexalite borase cobalt copper corundum gold
    hephaestanite iron laranite lindinium mercury ouratite potassium pressurized_ice quantainium
    quartz riccite savrilium silicon stileron taranite tin titanium torite tungsten""".split()


def tags(*on: str, style: str = "long", codes: int = 4, **changes):
    """The commodity tag of the elements that are *on*."""
    config = default_config("commodities")
    for element in config.elements:
        element.enabled = element.kind in on
        if element.kind == "usage":
            element.style = style
    config.usage_max_codes = codes
    for name, value in changes.items():
        setattr(config, name, value)
    return config


def said(config) -> str:
    return plain(crate_label(config).markup)


# -- where the game cuts it ------------------------------------------------------------------

class TestTheScreenshots:
    def test_the_ruler(self):
        """Tin, its name set to a ruler: cut inside the 30."""
        label = cut_as_on_a_crate(("DIM", RULER))
        assert plain(label.markup) == "100.0% TIN05ABC10ABC15ABC20ABC25ABC"
        assert not label.quality_shows

    def test_a_long_tag(self):
        label = cut_as_on_a_crate(("DIM", "Aluminum"), ("EM4", "[CF|ARMR|COOL|QDRV|RADR|+4]"))
        assert plain(label.markup) == "100.0% ALUMINUM [CF|ARMR|COOL|QDRV|RA"
        assert not label.quality_shows

    def test_a_short_tag(self):
        label = cut_as_on_a_crate(("DIM", "Copper"), ("EM4", "[CF]"))
        assert plain(label.markup) == "100.0% COPPER [CF] [AVG 880Q]"
        assert label.quality_shows


class TestTheCut:
    def test_to_the_last_bit_of_room(self, monkeypatch):
        """What just fits is all there, and one hundredth less takes a letter."""
        from src.utils import enhancement_preview as made
        text = f"Gold {CRATE_QUALITY}".upper()
        needed = sum(made._WIDTHS.get(letter, 100) for letter in text)
        assert needed < CRATE_ROOM
        monkeypatch.setattr(made, "CRATE_ROOM", needed)
        assert made.cut_as_on_a_crate(("DIM", "Gold")).quality_shows
        monkeypatch.setattr(made, "CRATE_ROOM", needed - 1)
        cut = made.cut_as_on_a_crate(("DIM", "Gold"))
        assert plain(cut.markup) == "100.0% GOLD [AVG 880Q" and not cut.quality_shows

    def test_each_part_keeps_its_mark(self):
        assert crate_label(tags("label")).markup == (
            "<DIM>100.0% </DIM><DIM>PRESSURIZED ICE</DIM><EM4> [CF]</EM4> [AVG 880Q]")
        # Cut inside the tag there is nothing behind it, not even an empty mark.
        assert crate_label(tags("label", "usage")).markup.endswith("|COOL|</EM4>")

    def test_a_part_that_has_no_room_at_all(self):
        """The name takes every bit of it: no mark of a tag that is not there."""
        label = cut_as_on_a_crate(("DIM", "A" * 27 + "I"), ("EM4", "[CF]"))
        assert label.markup == "<DIM>100.0% </DIM><DIM>" + "A" * 27 + "I</DIM>"
        assert not label.quality_shows


class TestTheLongestName:
    """Every mineral gets its tag from the same settings, so the one with the least
    room behind its name says whether a tag is too long."""

    def test_no_crate_has_a_longer_one(self):
        from src.utils import enhancement_preview as made
        names = [metal.replace("_", " ") for metal in CRATE_METALS]
        assert CRATE_NAME.lower() == max(names, key=lambda name: sum(
            made._WIDTHS.get(letter, 100) for letter in name.upper()))

    def test_a_tag_only_a_shorter_name_has_room_for(self):
        config = tags("label", "usage", style="short", codes=1)
        tag = ("EM4", tag_of("commodities", config))
        assert cut_as_on_a_crate(("DIM", "Agricium"), tag).quality_shows
        assert not crate_label(config).quality_shows


# -- what the settings make of it --------------------------------------------------------------

class TestTheSettings:
    @pytest.mark.parametrize("config, text, whole", [
        (tags(), "100.0% PRESSURIZED ICE [AVG 880Q]", True),
        (tags("label"), "100.0% PRESSURIZED ICE [CF] [AVG 880Q]", True),
        (tags("usage", style="short", codes=1), "100.0% PRESSURIZED ICE [AR|+5] [AVG 88", False),
        (tags("label", "usage", style="short", codes=1),
         "100.0% PRESSURIZED ICE [CF|AR|+5] [AVG ", False),
        (tags("label", "usage", style="short", codes=3),
         "100.0% PRESSURIZED ICE [CF|AR|C|P|+3] [A", False),
        (tags("usage", codes=1), "100.0% PRESSURIZED ICE [ARMR|+5] [AVG ", False),
        (tags("label", "usage"), "100.0% PRESSURIZED ICE [CF|ARMR|COOL|", False),
        (tags("label", "usage", codes=0), "100.0% PRESSURIZED ICE [CF|ARMR|COOL|", False),
    ])
    def test_a_combination(self, config, text, whole):
        assert said(config) == text
        assert crate_label(config).quality_shows is whole

    @pytest.mark.parametrize("mark", [
        *(("enclosing", key) for key, *_rest in ENCLOSINGS),
        *(("separator", key) for key, *_rest in SEPARATORS)])
    def test_other_brackets_and_separators_are_no_letters(self, mark):
        """Counted as whole letters, they warned of a tag that fits with square
        brackets and pipes. Behind a shorter name, which leaves room for one with
        both of them in it."""
        def on_agricium(config):
            return cut_as_on_a_crate(("DIM", "Agricium"), ("EM4", tag_of("commodities", config)))

        name, key = mark
        changes = {"enclosing": key} if name == "enclosing" else {
            "separator": key, "usage_separator": key}
        config = tags("label", "usage", style="short", codes=2)
        assert plain(on_agricium(config).markup) == "100.0% AGRICIUM [CF|AR|C|+4] [AVG 880Q]"
        for field, value in changes.items():
            setattr(config, field, value)
        assert on_agricium(config).quality_shows, plain(on_agricium(config).markup)

    def test_each_of_them_has_a_width(self):
        """One the Tag Builder gets later has to be given one too."""
        from src.utils import enhancement_preview as made
        marks = {mark for _key, _label, *both in (*ENCLOSINGS, *SEPARATORS) for mark in both}
        assert {"(", "<", "-", "_", "/", "|"} <= marks
        assert marks - {""} <= set(made._WIDTHS)

    @pytest.mark.parametrize("mark, fit", [
        (" ", 36), ("[", 58), ("]", 58), ("(", 55), (")", 55), ("{", 50), ("}", 50), ("<", 32),
        (">", 32), ("|", 53), ("-", 46), ("_", 34), ("/", 42), (".", 55), ("+", 31), ("1", 30),
        ("I", 61), ("M", 23), ("W", 23), ("A", 27)])
    def test_how_many_of_one_the_line_holds(self, mark, fit):
        """Most of the marks are in no screenshot, and a tag has too few of one
        to show that its width is off."""
        shown = plain(cut_as_on_a_crate(("DIM", mark * 99)).markup)
        assert shown == "100.0% " + mark * fit

    def test_a_tag_before_the_name_takes_as_much(self):
        for on, whole in ((("label",), True), (("label", "usage"), False)):
            for placement in ("append", "prepend"):
                assert crate_label(tags(*on, placement=placement)).quality_shows is whole
        assert said(tags("label", placement="prepend")) == (
            "100.0% [CF] PRESSURIZED ICE [AVG 880Q]")

    def test_the_words_a_player_makes_up_count(self):
        """The code of an element can be any text (Edit mapping), so counting
        the codes would not do."""
        config = tags("label")
        assert crate_label(config).quality_shows
        config.class_mapping["Crafting"] = ("used in crafting", "Craft", "Crafting")
        assert not crate_label(config).quality_shows
        assert said(config) == "100.0% PRESSURIZED ICE [USED IN CRAFTI"

    @pytest.mark.parametrize("words", ["", "Ä ß", "鋁", "<EM4>", "</EM4>", "<b>&amp;"])
    def test_whatever_they_are(self, qapp, words):
        config = tags("label")
        config.class_mapping["Crafting"] = (words, words, words)
        line = CrateLine()
        line.show_line(crate_label(config).markup)
        assert line.text()

    def test_collection_is_left_out(self):
        """No metal in a crate that has a quality is a Collection item, so the
        preview above can say Collection where the crate does not."""
        assert "Collection" in tag_of("commodities", tags("label", "collection"))
        assert said(tags("label", "collection")) == said(tags("label"))
        assert said(tags("collection")) == said(tags())

    def test_and_none_of_them_is_one(self):
        script = REPO / "scripts" / "generate_enhancements_ini.py"
        spec = importlib.util.spec_from_file_location("gen_crate_label_test", script)
        gen = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = gen
        spec.loader.exec_module(gen)
        items = {key.lower() for key in gen.COLLECTION_ITEM_KEYS}
        assert "items_commodities_carinite" in items
        assert not items & {f"items_commodities_{metal}" for metal in CRATE_METALS}


# -- on the page ---------------------------------------------------------------------------------

@pytest.fixture
def tab(tmp_profile, qapp, english_ui):
    """The tab with the Commodities page open."""
    made = EnhancementsTab()
    made.resize(1500, 1500)
    made.show()
    made._tag_builder_group.set_open(True)
    made._kind_buttons._buttons["commodities"].click()
    lay_out_now()
    yield made
    made.close()
    made.deleteLater()


def settle(qapp) -> None:
    """Every change builds the rows of the elements again, which takes a round
    of the event loop or two."""
    for _ in range(3):
        qapp.processEvents()
        lay_out_now()


def rows(page) -> dict:
    return {row.spec.kind: row for row in page._rows}


class TestThePage:
    def test_only_commodities_have_it(self, tab):
        assert len(tab.findChildren(CrateLine)) == len(tab.findChildren(Caution)) == 1
        for kind in KINDS:
            page = tab._tag_builder_pages[kind]
            assert (page.crate is None) == (page.crate_warning is None) == (kind != "commodities")

    def test_out_of_the_box_nothing_warns(self, tab):
        page = tab._tag_builder_pages["commodities"]
        assert plain(page.crate.markup()) == "100.0% PRESSURIZED ICE [AVG 880Q]"
        assert page.crate.isVisible() and not page.crate_warning.isVisible()

    def test_it_follows_every_pick(self, tab):
        page = tab._tag_builder_pages["commodities"]
        rows(page)["label"].enable_cb.click()
        assert "[CF] [AVG 880Q]" in plain(page.crate.markup())
        assert not page.crate_warning.isVisible()
        rows(page)["usage"].enable_cb.click()
        assert not plain(page.crate.markup()).endswith("Q]")
        assert page.crate_warning.isVisible()
        assert page.crate_warning.text() == (
            "⚠  This tag combination is too long for some crates in game, "
            "AVG Quality will be hidden.")
        page.usage_max_combo.setCurrentIndex(page.usage_max_combo.findData(2))
        style = rows(page)["usage"].style_combo
        style.setCurrentIndex(style.findData("short"))
        assert "[CF|AR|C|+4]" in plain(page.crate.markup())
        assert page.crate_warning.isVisible()                    # still, for the longest name
        rows(page)["usage"].enable_cb.click()
        assert plain(page.crate.markup()) == "100.0% PRESSURIZED ICE [CF] [AVG 880Q]"
        assert not page.crate_warning.isVisible()

    def test_it_follows_a_reset_and_an_import(self, tab):
        page = tab._tag_builder_pages["commodities"]
        AppSettings.set_tag_config("commodities", tags("label", "usage"))
        tab.reload_tag_builder_from_settings()
        assert page.crate_warning.isVisible()
        page.reset_to_defaults()
        assert not page.crate_warning.isVisible()

    def test_a_saved_tag_warns_from_the_start(self, qapp, english_ui):
        page = _TagBuilderPage("commodities", tags("label", "usage"))
        assert not page.crate_warning.isHidden()
        assert _TagBuilderPage("commodities", tags("label")).crate_warning.isHidden()

    @pytest.mark.parametrize("width", [2600, 1500, 1000])
    def test_nothing_moves_as_the_warning_comes_and_goes(self, tab, qapp, width):
        """From the crate's line down: the preview above can take a second line."""
        page, places, warned = tab._tag_builder_pages["commodities"], set(), set()
        tab.resize(width, 1500)
        for config in (tags("label"), tags("label", "usage"), tags()):
            page.apply_config(config)
            settle(qapp)
            warned.add(page.crate_warning.isVisible())
            places.add(tab._reset_tag_btn.mapTo(tab, QPoint()).y()
                       - page.crate.mapTo(tab, QPoint()).y())
        assert warned == {True, False} and len(places) == 1

    def test_on_a_language_switch(self, tab):
        page = tab._tag_builder_pages["commodities"]
        page.apply_config(tags("label", "usage"))
        for language in ("german", "japanese", "english"):
            i18n.set_language(language)
            tab.retranslate_ui()
            text = i18n.tr("enhancements.crate_quality_hidden")
            assert page.crate_warning.text() == f"⚠  {text}" and "AVG" in text
            assert page.crate_warning.isVisible()

    def test_a_long_text_takes_a_second_line(self, tab, qapp):
        """In the least room it can be shown in, all of it can still be read."""
        page = tab._tag_builder_pages["commodities"]
        page.apply_config(tags("label", "usage"))
        i18n.set_language("french")
        tab.retranslate_ui()
        warning = page.crate_warning
        text = warning.text()
        # Four times over it wraps in any font: a test before may have left a real one, in
        # which the text by itself has room on one line.
        for width, times in ((3000, 1), (640, 4)):
            tab.resize(width, 1500)
            warning.setText(" ".join([text] * times))
            settle(qapp)
            assert warning.height() >= warning.heightForWidth(warning.width()), width
            took = warning.heightForWidth(warning.width()) // warning.fontMetrics().height()
            assert (took == 1) == (times == 1), width

    def test_the_page_is_as_high_as_it_needs(self, tab):
        """The other kinds share the room, so it is the Commodities page's."""
        stack = tab._tag_builder_group.findChild(QStackedWidget)
        assert stack.height() >= tab._tag_builder_pages["commodities"].sizeHint().height()


class TestTheLine:
    def test_it_is_one_line_in_the_games_colors(self, qapp):
        line = CrateLine()
        line.show_line(crate_label(tags("label")).markup)
        quality, metal, tag = "#38d4fc", "#ccf7f5", "#e0282d"     # light blue, pale, red
        assert re.findall(r"color: (#\w+)'>([^<]*)", line.text()) == [
            (metal, "100.0% "), (metal, "PRESSURIZED ICE"), (tag, " [CF]")]
        assert f"color: {quality};" in line.styleSheet() and line.text().endswith(" [AVG 880Q]")
        assert line.accessibleName() == "100.0% PRESSURIZED ICE [CF] [AVG 880Q]"
        assert not line.wordWrap() and line.font().bold()
        assert line.sizeHint().height() < 2 * line.fontMetrics().height()
        assert line.minimumSizeHint().width() >= line.fontMetrics().horizontalAdvance(
            plain(line.markup()))

    def test_the_preview_above_it_keeps_its_own(self, qapp):
        line = GameLine()
        line.show_line("<DIM>Agricium</DIM> <EM4>[CF]</EM4>")
        assert line.text() == as_html("<DIM>Agricium</DIM> <EM4>[CF]</EM4>", GAME_DIM, GAME_BLUE)
        assert GAME_DIM != GAME_BLUE and f"color: {GAME_TEXT};" in line.styleSheet()

    def test_a_warning_is_dimmed_like_any_line_while_it_is_disabled(self, qapp):
        warning = Caution()
        warning.warn("Too long")
        lit = warning.styleSheet()
        warning.setEnabled(False)
        assert warning.styleSheet() not in ("", lit)
        warning.setEnabled(True)
        assert warning.styleSheet() == lit != ""
