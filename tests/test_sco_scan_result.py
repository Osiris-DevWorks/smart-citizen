"""#746: where a scan's result shows, in game, on the drawer's Minerals tab or in both
(the Overlay tab's Show result)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QRect, QRectF
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QPushButton

from src.gui import sco_overlay as so
from src.gui.overlay_tab import OverlayTab
from src.gui.overlay_tab_widgets import ScreenPicture
from src.gui.sco_detach import new_window_rect
from src.gui.sco_preview import PictureDrawer
from src.gui.sco_overlay import (
    ALERT_COLOR, DRAWER_PANEL_WIDTH, FLASH_TOGGLES, LAYOUTS_TAB, MINERALS, OverlayColors,
    ScoOverlay, drawer_edge,
)
from src.gui.sco_tablet import Snapshot
from src.utils import i18n
from src.utils.mining_signatures import ORE_SIGNATURES
from src.utils.sco_scan_area import DEFAULT_AREA
from src.utils.settings import AppSettings
from tests.test_sco_preview import windows_font  # noqa: F401

pytestmark = pytest.mark.unit

AT = QPoint(400, 300)
TUNGSTEN, QUANTAINIUM, SALVAGE, UNKNOWN = 7740, 3170, 12_000, 99_999
MINERALS_SWITCH = AppSettings.SCO_DRAWER_SECTION_PREFIX + MINERALS


@pytest.fixture
def overlay(qapp, tmp_profile, english_ui, monkeypatch):
    """A running overlay that captures nothing, on a clock of its own."""
    monkeypatch.setattr(so, "game_in_front", lambda: False)
    monkeypatch.setattr(so, "running_game_screen", lambda: None)
    monkeypatch.setattr(so, "play_alert_sound", lambda name: made.sounds.append(name))
    made = ScoOverlay()
    made.sounds, made.now = [], 100.0
    monkeypatch.setattr(so.time, "monotonic", lambda: made.now)
    made.set_reader(None)
    made.set_options({})
    made.start()
    yield made
    made.stop()


def scan(overlay, value, seconds_later=60.0):
    """A new rock: read as often as it takes to be believed."""
    overlay.now += seconds_later
    overlay.label.hide()
    for _ in range(so.READINGS_TO_CHANGE):
        overlay._on_reading(value, AT)


def said(overlay) -> dict:
    """What the Minerals tab says of it, for each text that shows."""
    box = overlay.drawer.last_scan
    return {name: label.text() for name, label in (
        ("result", box._result), ("note", box._note))
        if not (box.isHidden() or label.isHidden())}


def watch(overlay, *ores):
    overlay.set_watched_minerals({ore for ore in ORE_SIGNATURES if ore.title() in ores})


@pytest.mark.parametrize("place, on_hud, on_tab", [
    ("hud", True, False), ("tab", False, True), ("both", True, True)])
def test_it_shows_where_the_player_picked(overlay, place, on_hud, on_tab):
    overlay.set_result_place(place)
    scan(overlay, TUNGSTEN)
    assert overlay.label.isVisible() == on_hud
    assert bool(said(overlay)) == on_tab


def test_until_a_scan_the_tab_says_so(overlay):
    overlay.set_result_place("tab")
    assert said(overlay) == {"result": "Nothing scanned yet"}


@pytest.mark.parametrize("off", [AppSettings.SCO_DRAWER, MINERALS_SWITCH])
def test_with_no_minerals_tab_it_shows_in_game(overlay, off):
    """It would be nowhere."""
    overlay.set_result_place("tab")
    overlay.set_options({off: False})
    scan(overlay, TUNGSTEN)
    assert overlay.label.isVisible() and not said(overlay)
    overlay.set_options({})
    assert not overlay.label.isVisible() and said(overlay)["result"] == "2 × Tungsten"


def test_with_the_decoder_off_the_tab_has_no_line(overlay):
    overlay.set_result_place("both")
    overlay.set_options({AppSettings.SCO_SCAN_DECODER: False})
    assert not said(overlay)


def test_a_line_in_the_drawer_and_a_box_in_a_window_of_its_own(overlay):
    """The box has the result alone (the user, 2026-12-24)."""
    overlay.set_result_place("tab")
    watch(overlay, "Tungsten")
    scan(overlay, QUANTAINIUM)
    scan(overlay, TUNGSTEN)
    line = {"result": "2 × Tungsten", "note": "7,740"}
    assert said(overlay) == line
    overlay.drawer.detach_section(MINERALS, QRect(20, 20, 340, 520))
    assert said(overlay) == {"result": "2 × Tungsten"}
    small = overlay.drawer.last_scan.sizeHint().height()
    overlay.drawer.attach_section(MINERALS)
    assert said(overlay) == line and overlay.drawer.last_scan.sizeHint().height() < small


def test_a_number_that_can_be_several_things_has_a_line_for_each(overlay):
    overlay.set_result_place("tab")
    scan(overlay, SALVAGE)
    assert said(overlay) == {"note": "12,000", "result": (
        "6 × Salvage\n3 × ROC/GEO Mineable (surface only)\n4 × Hand Mineable (surface only)")}


def test_one_nobody_knows_is_not_taken_for_the_last(overlay):
    """The tab went on saying what the rock before was."""
    overlay.set_result_place("tab")
    scan(overlay, TUNGSTEN)
    scan(overlay, UNKNOWN)
    assert said(overlay) == {"result": "Unidentified", "note": "99,999"}


def test_the_same_rock_held_is_one_result(overlay):
    """On the tab alone no label shows that it is still there: each capture was a new
    one, with its sound, and asked for the next at once."""
    overlay.set_options({AppSettings.SCO_ALERT_PREFIX + "sound": True})
    overlay.set_result_place("tab")
    watch(overlay, "Tungsten")
    scan(overlay, TUNGSTEN)
    for _ in range(5):
        overlay.now += 0.4
        overlay._on_reading(TUNGSTEN, AT)
    assert len(overlay.sounds) == 1 and overlay._candidate is None
    overlay.now += 0.4                              # another number, then back: both are new
    for value in (QUANTAINIUM, TUNGSTEN):
        for _ in range(so.READINGS_TO_CHANGE):
            overlay._on_reading(value, AT)
    assert len(overlay.sounds) == 2
    scan(overlay, TUNGSTEN)                         # and so is the same one a while later
    assert len(overlay.sounds) == 3


@pytest.mark.parametrize("alerts, green, flashes", [
    ((), False, False), (("glow",), True, False), (("color",), True, False),
    (("flash",), False, True), (("glow", "flash"), True, True)])
def test_a_target_has_the_alerts_on_the_tab(overlay, alerts, green, flashes):
    overlay.set_options({AppSettings.SCO_ALERT_PREFIX + name: name in alerts for name in so.ALERTS})
    overlay.set_result_place("tab")
    overlay.drawer.open_section(MINERALS)
    watch(overlay, "Tungsten")
    box = overlay.drawer.last_scan
    scan(overlay, QUANTAINIUM)
    assert ALERT_COLOR not in box._result.styleSheet() and not box._flash_timer.isActive()
    scan(overlay, TUNGSTEN)
    assert box._flash_timer.isActive() == flashes
    looks = [box.styleSheet() + box._result.styleSheet()]
    for _ in range(FLASH_TOGGLES + 2):
        box._flash_tick()
        looks.append(box.styleSheet() + box._result.styleSheet())
    assert not box._flash_timer.isActive() and (len(set(looks)) == 2) == flashes
    assert (ALERT_COLOR in box._result.styleSheet()) == green
    watch(overlay)                                  # no longer looked for
    assert ALERT_COLOR not in box._result.styleSheet()


def test_a_new_scan_area_or_a_stop_forgets_what_showed(overlay):
    overlay.set_result_place("tab")
    scan(overlay, TUNGSTEN)
    assert overlay._result_shows()
    overlay._drop_reading()
    assert not overlay._result_shows()


def test_the_preview_shows_it_on_the_tab_for_a_while(overlay):
    overlay.set_result_place("tab")
    scan(overlay, UNKNOWN)
    overlay.drawer.open_section("crafting")                 # the one used last
    overlay.drawer.close_drawer()
    overlay.show_sample()
    assert not overlay.label.isVisible() and overlay.drawer.is_open()
    assert overlay.drawer.last_scan.isVisible()             # so it is open on Minerals
    assert said(overlay)["result"] == so.format_matches(so.decode_signature(so.SAMPLE_SIGNATURE))
    overlay.set_result_place("both")                         # picked while it shows
    assert overlay.label.isVisible()
    overlay.hide_sample()
    assert said(overlay)["result"] == "Unidentified"


@pytest.mark.parametrize("is_open", [True, False])
def test_the_preview_with_minerals_undocked_keeps_to_the_tab_used_last(overlay, is_open):
    """The drawer opened on Minerals, whose page was not in it: another's showed, and no
    tab was lit. It is not the first one shown either."""
    overlay.set_result_place("tab")
    drawer = overlay.drawer
    drawer.detach_section(MINERALS, QRect(20, 20, 340, 520))
    drawer.open_section(LAYOUTS_TAB)
    if not is_open:
        drawer.close_drawer()
    page = drawer._sections.currentWidget()
    overlay.show_sample()
    assert drawer.is_open() and drawer._handle.current == LAYOUTS_TAB
    assert drawer._sections.currentWidget() is page
    assert said(overlay)["result"] == "1 × Quantainium"
    overlay.hide_sample()
    assert drawer.is_open() == is_open and drawer.open_on == LAYOUTS_TAB


@pytest.mark.parametrize("is_open", [True, False])
@pytest.mark.parametrize("place", ["tab", "both"])
def test_the_preview_goes_to_minerals_and_back(overlay, place, is_open):
    """Open on another tab the drawer stayed there, and the result was nowhere to be
    seen (the user, 2026-12-24)."""
    overlay.set_result_place(place)
    drawer = overlay.drawer
    drawer.open_section("crafting")
    if not is_open:
        drawer.close_drawer()
    overlay.show_sample()
    assert drawer.is_open() and drawer._handle.current == MINERALS and drawer.last_scan.isVisible()
    overlay.hide_sample()
    assert drawer.is_open() == is_open and drawer.open_on == "crafting"


def test_the_preview_in_game_leaves_the_drawer_where_it_is(overlay):
    overlay.drawer.open_section("crafting")
    overlay.show_sample()
    assert overlay.drawer.open_on == "crafting" and overlay.label.isVisible()


def test_what_is_picked_while_the_preview_shows_can_be_seen(overlay):
    """Also a Minerals tab that was off, and then the player's own choice stays."""
    drawer = overlay.drawer
    drawer.open_section("crafting")
    overlay.show_sample()
    overlay.set_result_place("tab")
    assert drawer.open_on == MINERALS and not overlay.label.isVisible()
    overlay.set_options({MINERALS_SWITCH: False})
    assert overlay.label.isVisible() and not drawer.is_open()
    overlay.set_options({})
    assert drawer.is_open() and drawer.open_on == MINERALS and not overlay.label.isVisible()
    drawer.open_section(LAYOUTS_TAB)                        # a click of the player's
    overlay.set_options({})                                 # and a switch of something else
    assert drawer.open_on == LAYOUTS_TAB
    overlay.hide_sample()
    assert drawer.open_on == LAYOUTS_TAB


def test_it_is_in_the_language_that_is_set(overlay):
    overlay.set_result_place("tab")
    scan(overlay, UNKNOWN)
    i18n.set_language("german")
    overlay.drawer.retranslate_ui()
    assert said(overlay)["result"] == "Unbekannt"


def test_a_tablet_has_it_too(overlay):
    page = overlay.drawer._section_pages[MINERALS]

    def texts() -> str:
        return str(Snapshot(overlay.drawer.colors).page_node(page))

    scan(overlay, TUNGSTEN)
    assert "2 × Tungsten" not in texts()
    overlay.set_result_place("both")
    assert "2 × Tungsten" in texts()


def test_in_a_window_that_scales_the_list_still_shows_whole(overlay):
    """The box takes some of its height, more with a result than without."""
    from src.utils.mining_catalog import CraftingIndex, MineralInfo

    drawer = overlay.drawer
    drawer.set_catalog({ore.title(): MineralInfo(ore.title(), "Common", ("Yela",))
                        for ore in ORE_SIGNATURES}, CraftingIndex())
    overlay.set_scale_with_window(True)
    drawer.detach_section(MINERALS, QRect(20, 20, 900, 700))
    window, bars, scales = drawer._detached[MINERALS], [], []
    for step in (lambda: overlay.set_result_place("tab"), lambda: scan(overlay, SALVAGE),
                 lambda: scan(overlay, TUNGSTEN), lambda: overlay.set_result_place("hud")):
        step()
        for _ in range(8):
            QApplication.processEvents()
        bars += [tree.verticalScrollBar().maximum() for tree in drawer._mineral_columns.trees]
        scales.append(window.scale)
    assert set(bars) == {0}
    assert scales[3] >= scales[2] >= scales[1] > 1


@pytest.mark.parametrize("language", sorted(
    path.parent.name for path in Path("languages").glob("*/ui.json")))
def test_the_decoders_name_shows_whole_beside_clear_all(
        overlay, windows_font, language):  # noqa: F811
    """Its end was cut off in Portuguese and Russian, and in a tall window that
    scales in Spanish and Italian as well."""
    from src.utils.mining_catalog import CraftingIndex, MineralInfo

    i18n.set_language(language)
    drawer = so.BlueprintDrawer()
    drawer.set_catalog({ore.title(): MineralInfo(ore.title(), "Common", ("Yela",))
                        for ore in ORE_SIGNATURES}, CraftingIndex())
    drawer.set_sections([MINERALS])
    drawer.set_scale_with_window(True)
    drawer.show_docked()
    drawer.open_section(MINERALS)
    page, name = drawer._section_pages[MINERALS], drawer._decoder_check

    def shows_whole() -> None:
        for _ in range(8):
            QApplication.processEvents()
        assert page.minimumSizeHint().width() <= page.width()
        assert name.width() >= name.sizeHint().width()
        assert name.geometry().right() < drawer._clear_watched_btn.x()

    shows_whole()
    drawer.set_detached_visible(True)
    drawer.detach_section(MINERALS, QRect(20, 20, 340, 520))
    window = drawer._detached[MINERALS]
    for size in ((340, 520), (500, 1000), (340, 1200), (800, 1600), (1200, 700)):
        window.resize(*size)
        shows_whole()
        # As large as such a window is against the drawer, at the least.
        assert window.scale >= 0.95 * min(size[0] / 340, size[1] / 620)
    # What the list itself needs, in many columns, holds nothing back.
    columns, over = drawer._mineral_columns, window._fit._least_over(drawer._mineral_columns)
    columns.setMinimumWidth(2000)
    assert window._fit._least_over(columns) == over > name.width()
    drawer.hide()
    window.hide()
    drawer.deleteLater()


class TestTheOverlayTab:
    @pytest.fixture
    def tab(self, qapp, tmp_profile, english_ui):
        return OverlayTab()

    def test_the_list_is_in_game_until_picked_and_saves(self, tab):
        combo, asked = tab._result_place_combo, []
        tab.options_changed.connect(lambda: asked.append(AppSettings.get_sco_result_place()))
        assert [combo.itemText(i) for i in range(3)] == ["On HUD", "Minerals tab", "Both"]
        assert combo.currentData() == AppSettings.get_sco_result_place() == "hud"
        combo.setCurrentIndex(1)
        assert asked == ["tab"] and OverlayTab()._result_place_combo.currentData() == "tab"

    def test_the_decoders_line_says_where_it_shows(self, tab):
        about = tab._abouts[AppSettings.SCO_SCAN_DECODER]
        for place, says in (("tab", "in the Minerals tab."), ("both", "below the number."),
                            ("tab", "in the Minerals tab."), ("hud", "below the number.")):
            tab._result_place_combo.setCurrentIndex(tab._result_place_combo.findData(place))
            assert about.text().endswith(says), place
        tab._result_place_combo.setCurrentIndex(1)
        i18n.set_language("german")
        tab.retranslate_ui()
        assert about.text().endswith("im Mineralien-Tab.")
        i18n.set_language("english")
        tab.retranslate_ui()
        tab._checks[MINERALS_SWITCH].setChecked(False)      # so it shows in game after all
        assert about.text().endswith("below the number.")

    def test_the_drawer_has_no_pick_of_its_own(self, overlay):
        """It is on the Overlay tab alone (the user, 2026-12-24)."""
        page = overlay.drawer._minerals_pages[so.MINERALS_SCAN]      # where the result shows
        texts = [button.text() for button in page.findChildren(QPushButton)]
        overlay.set_result_place("both")
        assert texts == ["Clear all"]
        assert texts == [button.text() for button in page.findChildren(QPushButton)]

    def test_what_only_the_text_in_game_has_goes_grey_with_it(self, tab):
        only = tab._size_combo, tab._checks[AppSettings.SCO_ALERT_PREFIX + "bigger"]
        tab._result_place_combo.setCurrentIndex(1)
        assert not any(widget.isEnabled() for widget in only) and not tab._picture._on_hud
        tab._checks[MINERALS_SWITCH].setChecked(False)      # so it shows in game after all
        assert not tab._result_place_combo.isEnabled()
        assert all(widget.isEnabled() for widget in only) and tab._picture._on_hud

    @pytest.mark.parametrize("place, on_hud, on_tab", [
        ("hud", True, False), ("tab", False, True), ("both", True, True)])
    def test_the_picture_shows_it_where_the_overlay_does(self, tab, overlay, place, on_hud,
                                                         on_tab):
        def shown() -> tuple:
            overlay.set_options({name: AppSettings.get_sco_option(name)
                                 for name in AppSettings.SCO_OPTION_SETTING})
            overlay.set_result_place(AppSettings.get_sco_result_place())
            assert tab._picture._in_tab == overlay._in_tab
            assert tab._picture._on_hud == overlay._on_hud
            return tab._picture._on_hud, tab._picture._in_tab

        tab._result_place_combo.setCurrentIndex(tab._result_place_combo.findData(place))
        assert shown() == (on_hud, on_tab)
        for off in (MINERALS_SWITCH, AppSettings.SCO_DRAWER):
            tab._checks[off].setChecked(False)
            assert shown() == (True, False)
            tab._checks[off].setChecked(True)
        tab._checks[AppSettings.SCO_SCAN_DECODER].setChecked(False)
        assert not shown()[1]

    def test_it_is_in_a_settings_backup(self, tab):
        assert AppSettings.SCO_RESULT_PLACE not in AppSettings.PROFILE_EXCLUDE_KEYS
        AppSettings.settings().setValue(AppSettings.SCO_RESULT_PLACE, "nowhere")
        assert AppSettings.get_sco_result_place() == "hud"


class TestThePicture:
    """The Overlay tab's Preview showed the number and nothing of its result with
    that on the Minerals tab, and then a label such as the one in game there (the
    user, 2026-12-24: "the preview should show how it really looks")."""

    DOCKED, UNDOCKED = (MINERALS, "crafting", "ship"), ("crafting", "ship")

    @pytest.fixture
    def picture(self, qapp, tmp_profile, english_ui):
        return ScreenPicture()

    @pytest.fixture
    def real(self, picture):
        """With the real drawer that paints what is not drawn by hand."""
        picture.real = PictureDrawer()
        return picture

    @staticmethod
    def draw(picture, **changed) -> QImage:
        picture.show_settings(**{**dict(
            position="middle_right", opacity=100, size="medium", area=DEFAULT_AREA,
            tabs=TestThePicture.DOCKED, decoder=True, drawer=True, on_hud=False,
            in_tab=True), **changed})
        return picture.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)

    @staticmethod
    def changed(one: QImage, other: QImage) -> QRectF:
        """The part of two pictures that is not the same, in logical pixels."""
        width, rows = one.bytesPerLine(), []
        a, b = (bytes(image.constBits().asarray(image.sizeInBytes())) for image in (one, other))
        for y in range(one.height()):
            row, was = (data[y * width:(y + 1) * width] for data in (a, b))
            if row != was:
                xs = [x for x in range(one.width()) if row[4 * x:4 * x + 4] != was[4 * x:4 * x + 4]]
                rows.append((y, xs[0], xs[-1]))
        if not rows:
            return QRectF()
        left, right = min(row[1] for row in rows), max(row[2] for row in rows)
        k = one.devicePixelRatio()
        return QRectF(left / k, rows[0][0] / k, (right + 1 - left) / k,
                      (rows[-1][0] + 1 - rows[0][0]) / k)

    @pytest.mark.parametrize("width", [ScreenPicture.LARGEST, ScreenPicture.SMALLEST])
    def test_it_is_on_the_tab_in_the_drawer(self, picture, width):
        picture.set_width(width)
        without = self.draw(picture, in_tab=False)
        there = self.changed(self.draw(picture), without)
        panel = DRAWER_PANEL_WIDTH * width / ScreenPicture.SCREEN_WIDTH
        assert there.left() >= width - panel - 1 and there.width() > panel * .8
        assert picture.height() * .15 < there.top() < picture.height() * .25

    def test_it_is_the_tabs_own_line(self, picture):
        """As the drawer has it: its text, the number at its end and its colors."""
        line = picture._result
        self.draw(picture, theme="drake", watched=("quantainium",), alerts=("glow",))
        assert (line._result.text(), line._note.text()) == ("1 × Quantainium", "3,170")
        assert not line.roomy and ALERT_COLOR in line._result.styleSheet()
        self.draw(picture, theme="drake", watched=("gold",), alerts=("glow",))
        assert OverlayColors.for_theme("drake").accent in line._result.styleSheet()

    @pytest.mark.parametrize("position", ["middle_right", "middle_left", "top_center"])
    def test_it_is_in_a_window_where_undocked_opens_one(self, real, position):
        """Clear of the drawer."""
        picture, place = real, dict(position=position, tabs=self.UNDOCKED, drawer=False)
        there = self.changed(self.draw(picture, **place),
                             self.draw(picture, in_tab=False, **place))
        screen = QApplication.primaryScreen()
        opens = new_window_rect(0, screen, drawer_edge(position))
        k = picture.width() / ScreenPicture.SCREEN_WIDTH
        from_edge = (screen.availableGeometry().right() + 1 - opens.right() - 1
                     if position == "middle_left" else opens.left())
        gap = picture.width() - there.right() if position == "middle_left" else there.left()
        assert gap == pytest.approx(from_edge * k, abs=2)
        assert (there.width(), there.height(), there.top()) == pytest.approx(
            (opens.width() * k, opens.height() * k, opens.top() * k), abs=2)

    def test_it_is_there_with_no_drawer_left_to_draw(self, real):
        """Minerals in its window and every other tab off."""
        picture, gone = real, dict(tabs=(), drawer=True)
        assert not self.changed(self.draw(picture, **gone),
                                self.draw(picture, in_tab=False, **gone)).isEmpty()

    def test_the_drawer_is_open_on_what_was_picked_last(self, picture):
        def opened(**changed) -> str:
            self.draw(picture, **changed)
            return picture._open_tab

        assert opened(theme="drake") == MINERALS                    # both at once, at the start
        assert opened(theme="drake", opacity=60) == MINERALS
        assert opened(theme="origin") == "ship"                     # a theme, for its logo
        assert opened(theme="origin", opacity=60) == "ship"
        assert opened(theme="origin", on_hud=True) == MINERALS     # then Both
        assert opened(theme="origin", on_hud=True, tabs=self.UNDOCKED) == "ship"
        assert opened(theme="origin", on_hud=True, in_tab=False) == "ship"
        assert opened(theme="scle", in_tab=False, tabs=("crafting", LAYOUTS_TAB)) == "crafting"

    def test_the_drawer_is_closed_once_its_minerals_are_in_a_window(self, picture):
        """As undocking a tab leaves it: only its tabs show, at the screen's edge."""
        self.draw(picture, theme="scle", tabs=self.UNDOCKED)
        assert picture._open_tab == "" and picture._drawer and picture.wants_real()
        drawn = picture._real_drawer("right", 1080).deviceIndependentSize().toSize()
        assert drawn == picture._bar.size() * ScreenPicture.TABS_LARGER

    @pytest.mark.parametrize("alerts, larger, green", [
        ((), False, False), (("bigger",), True, False), (("color",), False, True)])
    def test_a_target_has_its_alerts_in_game_too(self, picture, alerts, larger, green):
        """The label on the picture, with the mineral of its number a target."""
        asked, font = [], picture._font
        picture._font = lambda px, real: asked.append(px) or font(px, real)
        in_game = dict(on_hud=True, in_tab=False, tabs=(), drawer=False, alerts=alerts)
        plain = self.draw(picture, **in_game)
        shown = self.draw(picture, watched=("quantainium",), **in_game)
        assert (max(asked[3:]) > max(asked[:3])) == larger
        assert self.changed(plain, shown).isEmpty() != (larger or green)
        spot = QColor(ALERT_COLOR)
        there = any(shown.pixelColor(x, y).green() - max(
            shown.pixelColor(x, y).red(), shown.pixelColor(x, y).blue()) > 60
            for x in range(200, 420) for y in range(100, 160))
        assert spot.green() > 200 and there == green
