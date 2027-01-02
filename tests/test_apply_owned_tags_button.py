"""Apply Owned Tags on the Blueprint Tracker (4.0.1).

#668 took the button out, since every change of the Owned set already weaves
the [Owned] tags, and the user brought it back, working as before: in the card
beside Scan Logs for Owned Blueprints and as wide as it, greyed out until the
Owned set changes, then lit red until its own click, a log scan or an import
weaves the tags again. A channel switch lights it, so the tags can be woven
again for the new channel.

The tab offscreen with settings of its own (test_blueprint_tracker_layout.py's
fixtures), and a real MainWindow that loads a mission with two blueprints
(test_owned_tags_in_game.py's).
"""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QBoxLayout

from src.gui import blueprint_tracker_tab as module
from src.gui.tab_pieces import style_card_button, wrapped_tip
from src.gui.theme import get_button_color
from src.utils import i18n
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from tests.test_blueprint_tracker_layout import (  # noqa: F401 (fixtures used by name)
    LANGUAGES, THEMES, _lists, _row, _size, make_tab, profile, theme,
)
from tests.test_owned_tags_in_game import (  # noqa: F401 (the start fixture, used by name)
    OWNED_A, _move, _seed, start,
)
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = [pytest.mark.unit]

LIT_TIP = "blueprint_tracker.apply_owned_tag_tooltip"
GREY_TIP = "blueprint_tracker.apply_owned_tag_tooltip_disabled"


def _lit(button) -> bool:
    """Whether the button is lit, after checking it is all the way lit or all
    the way grey: clickable, its tip what a click does and its text in the
    theme's needs-apply red, or none of the three."""
    red = get_button_color("needs_apply") in button.styleSheet()
    tip = button.toolTip()
    if button.isEnabled():
        assert red and tip == wrapped_tip(tr(LIT_TIP)), (red, tip)
        return True
    assert not red and tip == wrapped_tip(tr(GREY_TIP)), (red, tip)
    return False


def _red_pixels(button) -> int:
    """How many of the button's pixels, as it draws itself, are clearly red."""
    image = button.grab().toImage()
    return sum(1 for x in range(image.width()) for y in range(image.height())
               if (c := image.pixelColor(x, y)).red() > 140
               and c.red() - max(c.green(), c.blue()) > 60)


def _own(tab, *names: str) -> None:
    """Move *names* to Owned with the arrow, as a click does."""
    available, _owned = _lists(tab)
    available.clearSelection()
    for name in names:
        _row(available, name).setSelected(True)
    tab._blueprints_add_btn.click()


def _place(widget, tab):
    return widget.mapTo(tab._card, QPoint(0, 0))


# -- on the card --------------------------------------------------------------

class TestOnTheCard:
    def test_it_sits_beside_the_scan_as_wide_as_it(self, make_tab, qapp):
        tab = make_tab(width=2600)
        apply, scan = tab._apply_owned_btn, tab._scan_logs_btn
        assert apply.isVisible() and apply.text() == "Apply Owned Tags"
        assert tab._card_buttons.direction() == QBoxLayout.Direction.LeftToRight
        a, s = _place(apply, tab), _place(scan, tab)
        assert a.y() == s.y() and apply.height() == scan.height()       # one row
        assert 0 < s.x() - (a.x() + apply.width()) <= 8                 # on its left
        assert apply.width() == scan.width() >= tab._CARD_BUTTON_WIDTH
        # The tick boxes stay under the button they are about.
        assert _place(tab._force_rescan_checkbox, tab).y() >= s.y() + scan.height()

    @pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
    def test_the_two_are_one_size_in_every_language(self, make_tab, qapp, language):
        """As wide as the longer text needs, so neither is cut off and the two
        read as a pair, as the old page's two halves did, and as tall."""
        i18n.set_language(language)
        tab = make_tab(width=2600)
        apply, scan = tab._apply_owned_btn, tab._scan_logs_btn
        need = max(button.text_width() for button in (apply, scan))
        assert apply.width() == scan.width() == max(need, tab._CARD_BUTTON_WIDTH)
        assert apply.height() == scan.height()

    def test_over_the_scan_where_there_is_no_room(self, make_tab, qapp):
        """German at the narrowest the tab goes: one on top of the other, each
        at its own width on the right, and back beside it with room."""
        i18n.set_language("german")
        tab = make_tab(width=2600)
        apply, scan = tab._apply_owned_btn, tab._scan_logs_btn
        seen = set()
        for width in (2600, 900, 2600):
            _size(tab, qapp, width)
            beside = tab._card_buttons.direction() == QBoxLayout.Direction.LeftToRight
            seen.add(beside)
            a, s = _place(apply, tab), _place(scan, tab)
            assert apply.width() == scan.width() and apply.height() == scan.height()
            if beside:
                assert a.y() == s.y() and a.x() < s.x()
            else:
                assert a.y() + apply.height() <= s.y()                   # over the scan
                assert a.x() + apply.width() == s.x() + scan.width()     # on the right
                assert apply.width() == apply.sizeHint().width()         # its own width
        assert seen == {True, False}

    def test_greyed_out_at_the_start(self, make_tab):
        tab = make_tab(owned=["Agni"])
        assert not _lit(tab._apply_owned_btn)


# -- what lights it and what greys it -----------------------------------------

class TestItLightsAndGreys:
    def test_a_move_either_way_lights_it(self, make_tab, qapp):
        tab = make_tab()
        _own(tab, "Agni")
        assert _lit(tab._apply_owned_btn)
        tab._apply_owned_btn.click()
        tab._blueprints_remove_btn.click()               # Agni is still picked
        assert AppSettings.get_owned_items() == set()
        assert _lit(tab._apply_owned_btn)

    def test_its_click_asks_for_the_tags_and_greys_it(self, make_tab):
        tab = make_tab()
        sent = []
        tab.apply_owned_requested.connect(lambda: sent.append("apply"))
        _own(tab, "Bolide")
        tab._apply_owned_btn.click()
        assert sent == ["apply"]
        assert not _lit(tab._apply_owned_btn)
        tab._apply_owned_btn.click()                     # greyed out: nothing
        assert sent == ["apply"]

    def test_mark_owned_dirty_and_clean(self, make_tab):
        """What MainWindow calls after a channel switch and a log scan."""
        tab = make_tab()
        tab.mark_owned_dirty()
        assert _lit(tab._apply_owned_btn)
        tab.mark_owned_clean()
        assert not _lit(tab._apply_owned_btn)

    def _import(self, tab, monkeypatch, tmp_path, names: str) -> None:
        path = tmp_path / "owned.csv"
        path.write_text(f"name\n{names}\n", encoding="utf-8")
        monkeypatch.setattr(module.QFileDialog, "getOpenFileName",
                            staticmethod(lambda *_args: (str(path), "")))
        monkeypatch.setattr(module.QMessageBox, "exec", lambda self: None)
        tab._import_owned_btn.click()

    def test_an_import_that_adds_greys_it(self, make_tab, monkeypatch, tmp_path):
        """The import wove the tags itself, as a scan does (#296)."""
        tab = make_tab()
        tab.mark_owned_dirty()
        self._import(tab, monkeypatch, tmp_path, "Bolide")
        assert AppSettings.get_owned_items() == {"Bolide"}
        assert not _lit(tab._apply_owned_btn)

    def test_an_import_that_adds_nothing_leaves_it(self, make_tab, monkeypatch, tmp_path):
        tab = make_tab(owned=["Bolide"])
        tab.mark_owned_dirty()
        self._import(tab, monkeypatch, tmp_path, "Bolide")
        assert _lit(tab._apply_owned_btn)


# -- texts and themes ---------------------------------------------------------

class TestTextsAndThemes:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_its_texts_in_every_language(self, make_tab, language):
        i18n.set_language(language)
        tab = make_tab()
        button = tab._apply_owned_btn
        assert button.text() == tr("blueprint_tracker.apply_owned_tag_btn")
        assert not _lit(button)
        tab.mark_owned_dirty()
        assert _lit(button)
        for key in ("apply_owned_tag_btn", LIT_TIP.split(".")[1], GREY_TIP.split(".")[1],
                    "owned_tags_refreshed"):
            assert tr(f"blueprint_tracker.{key}") != f"blueprint_tracker.{key}"

    @pytest.mark.parametrize("lit", [True, False], ids=["lit", "grey"])
    def test_a_language_switch_keeps_its_state(self, make_tab, lit):
        tab = make_tab()
        if lit:
            tab.mark_owned_dirty()
        i18n.set_language("german")
        tab.retranslate_ui()
        assert tab._apply_owned_btn.text() == tr("blueprint_tracker.apply_owned_tag_btn")
        assert _lit(tab._apply_owned_btn) is lit

    def test_the_red_follows_the_theme(self, make_tab, theme):
        tab = make_tab()
        tab.mark_owned_dirty()
        seen = set()
        for name in THEMES:
            theme(name, tab)
            assert _lit(tab._apply_owned_btn)            # in this theme's red
            seen.add(get_button_color("needs_apply"))
        assert len(seen) == len(THEMES)
        tab.mark_owned_clean()
        assert not _lit(tab._apply_owned_btn)

    @pytest.mark.parametrize("form", ["declarations", "rule"])
    def test_the_red_is_on_the_screen(self, make_tab, theme, monkeypatch, form):
        """The lit text is red in its pixels too, in every theme, whether the
        card's plain style comes as a list of declarations or as a QPushButton
        rule, as another copy of tab_pieces.py writes it. Qt ignores a
        declaration added after a rule, and the style's text does not show
        that."""
        if form == "rule":
            def as_rule(button, lit):
                style_card_button(button, lit)
                if "{" not in button.styleSheet():
                    button.setStyleSheet(f"QPushButton {{ {button.styleSheet()} }}")
            monkeypatch.setattr(module, "style_card_button", as_rule)
        tab = make_tab()
        button = tab._apply_owned_btn
        grey = button.sizeHint()
        tab.mark_owned_dirty()
        for name in THEMES:
            theme(name, tab)
            assert _red_pixels(button) > 20, name
            assert button.sizeHint() == grey, name             # the red changes no size
        tab.mark_owned_clean()
        assert _red_pixels(button) == 0


# -- the window ---------------------------------------------------------------

def _bounty(win):
    return next(e for e in win.entries if e.key == "Bounty_Desc_001")


class TestTheWindow:
    def test_a_click_weaves_the_tags_again(self, start):
        """What it is for: the tags put back on demand, whatever took them away."""
        win = start()
        tab = win.blueprint_tracker_tab
        _move(win, "Shield A")
        assert OWNED_A in _bounty(win).original_value and _lit(tab._apply_owned_btn)
        _bounty(win).original_value = _bounty(win).original_value.replace(
            " <EM4>[Owned]</EM4>", "")
        tab._apply_owned_btn.click()
        assert OWNED_A in _bounty(win).original_value
        assert win.statusBar().currentMessage() == tr("blueprint_tracker.owned_tags_refreshed")
        assert not _lit(tab._apply_owned_btn)

    def test_its_click_leaves_apply_green_over_a_game_that_has_the_tags(self, start):
        """Apply Enhancements does not grey Apply Owned Tags out, so a click
        often follows it. The click weaves in what the game file already
        holds, and the background check says so, as after a log scan: Apply
        Enhancements stays green and closing offers no Apply Now."""
        win = start()
        win._initial_load_done = True                    # as after the first load
        tab = win.blueprint_tracker_tab
        _move(win, "Shield A")
        assert win.apply_to_game() is True
        assert win._apply_dirty is False and _lit(tab._apply_owned_btn)
        tab._apply_owned_btn.click()
        win._settle_applied_state_check()
        assert win._apply_dirty is False
        assert win._session_has_unapplied_edit is False

    def test_its_click_leaves_apply_red_over_a_game_without_them(self, start):
        """The control: a blueprint moved since the Apply, so the game file
        lacks its tag, and the check keeps Apply Enhancements red."""
        win = start()
        win._initial_load_done = True
        tab = win.blueprint_tracker_tab
        _move(win, "Shield A")
        assert win.apply_to_game() is True
        _move(win, "Shield B")
        tab._apply_owned_btn.click()
        win._settle_applied_state_check()
        assert win._apply_dirty is True
        assert win._session_has_unapplied_edit is True

    @pytest.mark.parametrize("state", ["nothing loaded", "a load running", "closing"])
    def test_its_click_starts_no_check_then(self, start, monkeypatch, state):
        """As after a log scan: with nothing loaded there is nothing to check,
        a load that is running checks after its own reload, and a check
        started while closing is a thread the close no longer waits for."""
        win = start(load=state != "nothing loaded")
        checks = []
        monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload",
                            lambda: checks.append("check"))
        tab = win.blueprint_tracker_tab
        tab.mark_owned_dirty()
        with monkeypatch.context() as patch:
            if state == "a load running":
                patch.setattr(win, "_loader_worker", object())
            elif state == "closing":
                patch.setattr(win, "_close_committed", True)
            tab._apply_owned_btn.click()
        assert checks == []
        assert not _lit(tab._apply_owned_btn)            # the click itself still works

    def test_a_channel_switch_lights_it(self, start, monkeypatch):
        win = start()
        tab = win.blueprint_tracker_tab
        assert not _lit(tab._apply_owned_btn)
        AppSettings.set_active_channel("PTU")
        _seed()
        monkeypatch.setattr(win, "_check_p4k_freshness", lambda **_k: False)
        monkeypatch.setattr(win, "_maybe_prompt_dataforge_refresh", lambda *_a, **_k: None)
        win._on_channel_changed("PTU")
        assert _lit(tab._apply_owned_btn)

    def test_a_scan_that_adds_greys_it_and_one_that_adds_nothing_does_not(self, start):
        win = start()
        tab = win.blueprint_tracker_tab
        for found, lit_after in (({"Shield B"}, False), (set(), True)):
            _move(win, "Shield A")                      # lights it, either way round
            assert _lit(tab._apply_owned_btn)
            win._bp_scan_new_names, win._bp_scan_silent = set(found), True
            win._finish_blueprint_scan_queue()
            win._settle_applied_state_check()
            assert _lit(tab._apply_owned_btn) is lit_after, found
        assert "Shield B" in AppSettings.get_owned_items()
