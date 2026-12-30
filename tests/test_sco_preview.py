"""The drawer on the Overlay tab's Preview picture (``src/gui/sco_preview.py``): a real one that is
never on a screen, and the picture opened larger."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QPointF, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPixmap
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QScrollArea

from src.gui import sco_preview
from src.gui.overlay_tab import OverlayTab
from src.gui.overlay_tab_widgets import BigPicture, ScreenPicture
from src.gui.sco_cockpit import PAGES
from src.gui.sco_overlay import (
    ALERT_COLOR, LAYOUTS_TAB, MINERALS, SAMPLE_SIGNATURE, SECTION_ICONS, BlueprintDrawer,
    DrawerSize, OverlayColors, panel_alpha,
)
from src.gui.sco_cards import ROW
from src.gui.sco_preview import EARNED, FLIGHT, PictureDrawer
from src.gui.sco_telemetry import STATUS_LIVE
from src.models.string_model import StringEntry
from src.utils import i18n
from src.utils.blueprint_meta import BlueprintItem
from src.utils.mining_catalog import GEMS, CraftingIndex, MineralInfo
from src.utils.mining_signatures import ORE_SIGNATURES, decode_signature
from src.utils.sco_scan_area import DEFAULT_AREA
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window

pytestmark = pytest.mark.unit

PREFIX = AppSettings.SCO_DRAWER_SECTION_PREFIX
LIVING = [name for name in SECTION_ICONS if name != "info"]       # that one has a clock
BLUEPRINTS = {name: BlueprintItem(name, tagged_name=name) for name in (
    "Arrowhead Sniper Rifle", "Coda Pistol", "Gallant Rifle")}


@pytest.fixture(autouse=True)
def _settings_in_tmp(tmp_profile, english_ui):
    return tmp_profile


@pytest.fixture
def windows_font(qapp):
    """The font the app has on Windows. The tests have none, so their texts are boxes and
    their rows are as high as those."""
    path = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts/segoeui.ttf"
    number, before = QFontDatabase.addApplicationFont(str(path)), QApplication.font()
    if number < 0:
        pytest.skip("no Segoe UI here")
    QApplication.setFont(QFont("Segoe UI", 9))
    yield
    QApplication.setFont(before)
    QFontDatabase.removeApplicationFont(number)


def fill(drawer) -> None:
    """What a drawer lists, the ores by the names the scanner knows."""
    drawer.set_items(BLUEPRINTS, {"Coda Pistol"})
    names = {ore.title() for ore in ORE_SIGNATURES}.union(*GEMS.values())
    drawer.set_catalog({name: MineralInfo(name, "Common", ("Yela",)) for name in names},
                       CraftingIndex())


@pytest.fixture
def lent(qapp, monkeypatch):
    """The picture's drawer, for a screen like the tests' one."""
    room = QApplication.primaryScreen().availableGeometry().size()
    monkeypatch.setattr(PictureDrawer, "SCREEN", room)
    drawer = PictureDrawer()
    fill(drawer)
    yield drawer
    drawer.deleteLater()


def set_up(drawer, *tabs, **changed) -> None:
    drawer.set_up(**{**dict(
        tabs=tabs, position="middle_right", size=DrawerSize(),
        colors=OverlayColors.for_theme("scle"), decoder=True, in_tab=True,
        undocked=False, watched=(), alerts=("glow",), telemetry=True, controls=True),
        **changed})


def on_the_game(*painted) -> QImage:
    """Pixmaps, or colors, one over the other, on a green such as the game's."""
    image = QImage(painted[-1].deviceIndependentSize().toSize(), QImage.Format.Format_RGB32)
    image.fill(QColor("#1c5a50"))
    p = QPainter(image)
    for one in painted:
        if isinstance(one, QPixmap):
            p.drawPixmap(0, 0, one)
        else:
            p.fillRect(image.rect(), one)
    p.end()
    return image


def told_apart(one: QImage, other: QImage) -> int:
    """How many pixels differ by more than the rounding of a see-through color."""
    assert one.size() == other.size()
    size = one.sizeInBytes()
    a, b = (bytes(image.constBits().asarray(size)) for image in (one, other))
    return sum(abs(x - y) > 3 for x, y in zip(a, b))


class TestThePaintedDrawer:
    @pytest.mark.parametrize("language, theme", [("english", "scle"), ("german", "drake")])
    def test_every_tab_looks_as_a_real_drawers_does(self, lent, language, theme):
        """The user: "the preview should show how it really looks". Both go through the tabs
        one after the other."""
        i18n.set_language(language)
        lent.retranslate_ui()
        colors, matches = OverlayColors.for_theme(theme), decode_signature(SAMPLE_SIGNATURE)
        ground = QColor(colors.background)
        ground.setAlpha(panel_alpha(70))
        real = BlueprintDrawer()
        fill(real)
        real.set_panel_alpha(panel_alpha(70))
        real.apply_colors(colors)
        real.set_position("middle_right")
        real.set_controls_allowed(True, False)
        real.set_watched({"quantainium"})
        real.note_scan(SAMPLE_SIGNATURE, matches, True)
        real.last_scan.show_scan(SAMPLE_SIGNATURE, matches, True)
        real.last_scan.show()
        real.set_telemetry(STATUS_LIVE, FLIGHT)
        real.earnings.show_earnings(STATUS_LIVE, EARNED)
        real.set_sections(LIVING)
        set_up(lent, *LIVING, colors=colors, watched={"quantainium"})
        differ = {}
        for name in LIVING:
            real.show_docked()
            real.open_section(name)
            for _ in range(10):
                QApplication.processEvents()
            shown = real.grab().copy(real._panel.geometry())
            differ[name] = told_apart(on_the_game(shown),
                                      on_the_game(ground, lent.panel(name, 1)))
        assert differ == dict.fromkeys(LIVING, 0)

    def test_it_never_comes_up_on_the_screen(self, lent, monkeypatch):
        """Shown as far as Qt knows, or its pages would stay empty, and hidden after."""
        while_painted = []
        settle = PictureDrawer._settle
        monkeypatch.setattr(PictureDrawer, "_settle", staticmethod(lambda window: (
            while_painted.append((window.isVisible(), window.testAttribute(
                Qt.WidgetAttribute.WA_DontShowOnScreen))), settle(window))))
        set_up(lent, MINERALS, "ship")
        lent.panel("ship", 1)
        set_up(lent, "ship", undocked=True)
        lent.window_of(MINERALS, 1)
        assert set(while_painted) == {(True, True)}
        assert not lent.isVisible() and not lent._detached[MINERALS].isVisible()

    def test_it_saves_no_setting(self, lent, monkeypatch):
        """The player's order, layouts and windows are their own drawer's to save."""
        saved = []
        monkeypatch.setattr(AppSettings.settings(), "setValue",
                            lambda key, value: saved.append(key))
        for undocked in (False, True, False):
            for position in AppSettings.SCO_DRAWER_POSITIONS:
                set_up(lent, *SECTION_ICONS, LAYOUTS_TAB, undocked=undocked, position=position)
            for name in (*SECTION_ICONS, LAYOUTS_TAB):
                if not (undocked and name == MINERALS):
                    lent.panel(name, 1)
        fill(lent)
        PictureDrawer().deleteLater()
        assert saved == []
        # A window that took another size than it was given says so, as one the player resized.
        set_up(lent, "crafting", undocked=True)
        window = lent._detached[MINERALS]
        window.resize(430, 520)
        window._settled()
        assert saved == []

    def test_it_is_as_large_as_on_a_1080p_screen(self, qapp):
        drawer = PictureDrawer()
        for position, size in (("middle_right", QSize(340, 756)),
                               ("top_center", QSize(960, 270))):    # in landscape
            set_up(drawer, *SECTION_ICONS, position=position)
            for sharp in (1, 2):
                panel = drawer.panel(MINERALS, sharp)
                assert panel.deviceIndependentSize().toSize() == size
                assert panel.devicePixelRatio() == sharp
        drawer.deleteLater()

    def test_it_waits_for_the_scroll_bars(self, windows_font, monkeypatch):
        """Qt hides one by a queued call. Painted before that, Controls had a bar over its
        buttons, in German in Drake's font, after a look at the tabs before it."""
        i18n.set_language("german")
        drawer, names = PictureDrawer(), list(SECTION_ICONS)
        for name in names[:names.index("controls") + 1]:
            set_up(drawer, name, colors=OverlayColors.for_theme("drake"))
            seen = []
            monkeypatch.setattr(drawer, "hide", lambda name=name, seen=seen: seen.extend(
                bar.isVisible() for bar in (area.verticalScrollBar() for area in
                                            drawer._section_pages[name].findChildren(QScrollArea))
                if bar.maximum() == 0))
            drawer.panel(name, 1)
            assert not any(seen), name
        assert seen == [False]
        drawer.deleteLater()

    @pytest.mark.parametrize("watched, color", [((), "accent"), (("quantainium",), "target")])
    def test_the_result_in_the_drawer_and_in_a_window(self, lent, watched, color):
        said = {}
        for undocked in (False, True):
            set_up(lent, "crafting", undocked=undocked, watched=watched)
            shown = lent.last_scan
            assert shown.roomy == undocked and shown._result.text() == "1 × Quantainium"
            said[undocked] = shown._result.styleSheet()
        colors = OverlayColors.for_theme("scle")
        wanted = ALERT_COLOR if color == "target" else colors.accent
        assert all(wanted in sheet for sheet in said.values())
        assert lent.window_of(MINERALS, 1).size() == QSize(340, 520)
        set_up(lent, MINERALS, in_tab=False)
        assert lent.last_scan.isHidden() and not lent.is_detached(MINERALS)

    def test_what_the_games_telemetry_says(self, lent):
        """A flight in the ship whose cockpit the picture shows, or that it is off."""
        def texts() -> str:
            return " ".join(label.text() for label in lent.ship.findChildren(QLabel)
                            if label.isVisibleTo(lent.ship))

        set_up(lent, "ship")
        assert "Hyun" in texts()
        set_up(lent, "ship", telemetry=False)
        assert "Hyun" not in texts() and "Enable game telemetry" in texts()

    def test_the_cockpits_pages_are_filled(self, lent):
        set_up(lent, *PAGES)
        for name in PAGES:
            assert not lent.panel(name, 1).isNull()
            assert lent._cockpit[name].canvas._part is not None


class TestThePicture:
    """The one on the page, and the larger one."""

    @pytest.fixture
    def tab(self, qapp):
        made = OverlayTab()
        made.resize(1900, 800)
        yield made
        if made._big_picture is not None:
            made._big_picture.close()
        made.hide()
        made.deleteLater()

    @staticmethod
    def pump() -> None:
        for _ in range(5):
            QApplication.processEvents()

    @staticmethod
    def click(picture, at=None) -> None:
        QTest.mouseClick(picture, Qt.MouseButton.LeftButton, pos=at or QPoint(
            picture.width() // 2, picture.height() * 2 // 3))

    @staticmethod
    def undock_the_result(tab) -> None:
        tab._result_place_combo.setCurrentIndex(1)
        tab._places[PREFIX + MINERALS].setCurrentIndex(1)
        AppSettings.set_sco_detached_tabs('{"tabs": {"minerals": [0, 0, 340, 520]}}')
        tab.refresh_layouts()

    def test_a_start_builds_no_drawer(self, tab):
        """Most see the drawer as it comes, open on Minerals, and a real one takes a third
        of a second."""
        tab.show()
        self.pump()
        tab._transparency_slider.set_opacity(40)
        assert tab._picture_drawer is None and tab._picture._panel.isNull()

    @pytest.mark.parametrize("change", ["another tab", "result in a window"])
    def test_another_tab_is_painted_once_the_page_shows(self, tab, change):
        if change == "another tab":
            tab._checks[PREFIX + MINERALS].setChecked(False)
        else:
            self.undock_the_result(tab)
        self.pump()
        assert tab._picture_drawer is None                  # nobody sees it yet
        tab.show()
        self.pump()
        picture = tab._picture
        assert tab._picture_drawer is picture.real is not None
        assert picture._panel.isNull() == (change != "another tab")
        assert picture._window.isNull() == (change == "another tab")

    def test_it_lists_what_the_players_does_and_only_when_asked(self, tab):
        asked = []
        tab.fill_wanted.connect(asked.append)
        tab.show()
        self.click(tab._picture)
        assert asked == [tab._picture_drawer]
        tab._transparency_slider.set_opacity(40)
        assert len(asked) == 1
        tab.refill_picture()                                # a load, or a blueprint owned
        assert len(asked) == 2
        tab.hide()
        tab.refill_picture()                                # the larger one still shows
        assert len(asked) == 3
        tab._big_picture.close()
        tab.refill_picture()
        tab.refill_picture()
        assert len(asked) == 3                              # nobody sees either
        tab.show()
        assert len(asked) == 4

    def test_a_change_in_the_drawer_paints_it_once_and_only_where_it_shows(self, tab):
        """The drawer's Settings tab (5.0.0). Each tick there painted it, 0.3 s of the game's
        overlay standing still, with nobody looking."""
        tab.show()
        tab._build_picture_drawer()
        painted, paint = [], tab._picture.show_settings
        tab._picture.show_settings = lambda **now: painted.append(now["theme"]) or paint(**now)
        for look in ("rsi", "drake"):
            AppSettings.set_sco_theme(look)
            tab.refresh_settings()
        assert painted == [] and tab._theme_combo.currentData() == "drake"
        tab._picture_later.timeout.emit()                   # still running: a change came since
        assert painted == []
        tab._picture_later.stop()
        tab._draw_late_picture()
        assert painted == ["drake"]
        tab.hide()
        AppSettings.set_sco_theme("odw")
        tab.refresh_settings()
        tab._picture_later.stop()
        tab._draw_late_picture()
        assert painted == ["drake"]                         # nobody sees it
        tab.show()
        assert painted == ["drake", "odw"]
        tab.showMinimized()
        AppSettings.set_sco_theme("light")
        tab.refresh_settings()
        tab._picture_later.stop()
        tab._draw_late_picture()
        assert painted == ["drake", "odw"] and tab._picture_later.isActive()     # looks again
        tab.showNormal()
        tab._picture_later.stop()
        tab._draw_late_picture()
        assert painted == ["drake", "odw", "light"]

    def test_a_click_opens_it_larger_and_another_closes_it(self, tab, monkeypatch):
        tab.show()
        self.click(tab._picture)
        large = tab._big_picture
        assert large.isVisible() and large.windowTitle() == "Preview"
        assert large.picture.width() > tab._picture.width()
        assert not large.picture._panel.isNull()
        self.click(large.picture)                           # the second of a double click
        assert large.isVisible()
        monkeypatch.setattr(QApplication, "doubleClickInterval", staticmethod(lambda: 0))
        self.click(large.picture)
        assert not large.isVisible()
        QTest.keyClick(tab._picture, Qt.Key.Key_Return)
        assert tab._big_picture is large and large.isVisible()
        QTest.keyClick(large, Qt.Key.Key_Escape)
        assert not large.isVisible()

    def test_a_click_off_the_larger_one_only_closes_it(self, tab, monkeypatch):
        """What is there is not clicked, or a feature could go off by it."""
        tab.show()
        self.pump()                                         # the rows go to their places
        self.click(tab._picture)
        large, check = tab._big_picture, tab._checks[AppSettings.SCO_DRAWER]
        window, beside = tab.window().windowHandle(), check.mapTo(tab.window(), QPoint(8, 8))
        large.move(tab.window().mapToGlobal(beside) + QPoint(40, 0))

        def click_there():
            """In the window, as Windows does it, and let go a moment later."""
            QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=beside)
            self.pump()
            QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=beside)

        click_there()
        assert large.isVisible() and check.isChecked()      # the second of a double click
        monkeypatch.setattr(QApplication, "doubleClickInterval", staticmethod(lambda: 0))
        click_there()
        assert not large.isVisible() and check.isChecked()
        # Without it the box would be clicked too, on Windows but not here.
        assert large.testAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        click_there()
        assert not check.isChecked()

    def test_the_arrow_keys_pick_a_spot_on_the_larger_one(self, tab):
        tab.show()
        self.click(tab._picture)
        QTest.keyClick(tab.window().windowHandle(), Qt.Key.Key_Left)
        assert AppSettings.get_sco_drawer_position() == "middle_left"
        assert tab._big_picture.isVisible()

    def test_it_stays_open_while_an_undocked_tab_is_drawn_again(self, tab):
        """Any ordinary window that shows closes an open popup, and the one with
        Minerals shows to be painted."""
        self.undock_the_result(tab)
        tab.show()
        self.click(tab._picture)
        large = tab._big_picture
        assert large.isVisible() and not large.picture._window.isNull()
        self.click(large.picture, large.picture._spot("top_left").toPoint())
        tab._theme_combo.setCurrentIndex(tab._theme_combo.findData("drake"))
        assert large.isVisible()

    def test_a_spot_picked_in_either_moves_both(self, tab):
        tab.show()
        self.click(tab._picture)
        large = tab._big_picture.picture
        self.click(large, large._spot("top_left").toPoint())
        assert tab._big_picture.isVisible()                 # a pick is no click beside them
        assert AppSettings.get_sco_drawer_position() == "top_left"
        assert tab._picture._position == large._position == "top_left"
        self.click(tab._picture, tab._picture._spot("bottom_right").toPoint())
        assert tab._picture._position == large._position == "bottom_right"

    def test_the_larger_one_follows_the_settings_while_it_shows(self, tab):
        tab.show()
        self.click(tab._picture)
        large = tab._big_picture.picture
        tab._transparency_slider.set_opacity(35)
        tab._on_watched_picked({"gold"})
        assert large._opacity == 35 and large._watched == {"gold"} == tab._picture._watched
        tab._big_picture.close()
        tab._transparency_slider.set_opacity(80)
        assert large._opacity == 35
        self.click(tab._picture)
        assert large._opacity == 80

    def test_transparency_styles_no_drawer_again(self, tab, monkeypatch):
        """Each step of its slider took over a tenth of a second."""
        tab.show()
        self.click(tab._picture)
        styled = []
        monkeypatch.setattr(PictureDrawer, "apply_colors", lambda _drawer, colors: styled.append(1))
        for percent in (30, 45, 60):
            tab._transparency_slider.set_opacity(percent)
        assert styled == []
        # Over 80% its cards fade too, which waits until the slider rests.
        tab._transparency_slider.set_opacity(5)
        assert styled == [] and tab._picture._opacity == 5
        tab._picture_later.stop()
        tab._draw_late_picture()
        assert styled
        styled.clear()
        tab._theme_combo.setCurrentIndex(tab._theme_combo.findData("drake"))
        assert styled

    def test_with_the_drawer_off_it_still_opens(self, tab):
        """It has no circles then, so a click where one was opens it too."""
        tab.show()
        tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
        assert tab._picture_hint.text() == "Click the picture to enlarge it."
        spot = tab._picture._spot("top_left").toPoint()
        assert tab._picture.spot_at(QPointF(spot)) is None
        self.click(tab._picture, spot)
        assert tab._big_picture.isVisible()
        assert AppSettings.get_sco_drawer_position() == "middle_right"
        tab._checks[AppSettings.SCO_DRAWER].setChecked(True)
        assert tab._picture_hint.text().startswith("Select drawer position by clicking")
        assert tab._picture_hint.text().endswith("Click the picture to enlarge it.")

    def test_a_press_let_go_elsewhere_opens_nothing(self, qapp):
        picture, heard = ScreenPicture(), []
        picture.clicked.connect(lambda: heard.append(1))
        beside, left = QPoint(300, 230), Qt.MouseButton.LeftButton
        QTest.mousePress(picture, left, pos=beside)
        QTest.mouseRelease(picture, left, pos=QPoint(-40, 230))
        QTest.mouseClick(picture, Qt.MouseButton.RightButton, pos=beside)
        picture.show_settings(position="middle_right", opacity=70, size="medium",
                              area=DEFAULT_AREA, tabs=(MINERALS,), decoder=True, drawer=True)
        self.click(picture, picture._spot("top_left").toPoint())      # nor one on a circle
        assert picture._position == "top_left" and heard == []
        self.click(picture)
        assert heard == [1]

    @pytest.mark.parametrize("room, width", [
        ((2560, 1392), 1920), ((3840, 2112), 1920), ((1920, 1032), None), ((1366, 720), None),
        ((1080, 1872), 1032)])
    def test_it_is_as_large_as_the_screen_has_room_for(self, qapp, room, width):
        """Up to a 1080p screen's own size, where all of it is as large as in game. No
        title bar takes any of it, and some of the screen shows on every side: its
        lowest part was under the taskbar on a TV."""
        large, room = BigPicture(), QRect(QPoint(100, 40), QSize(*room))
        large.open_on(SimpleNamespace(availableGeometry=lambda: room))
        shown = large.picture.size()
        assert shown.height() == round(shown.width() * 9 / 16)
        assert width is None or shown.width() == width
        assert large.frameGeometry() == large.geometry() == QRect(large.pos(), shown)
        assert large.windowFlags() & Qt.WindowType.WindowType_Mask == Qt.WindowType.Popup
        around = room.adjusted(24, 24, -24, -24)
        assert around.contains(large.geometry())
        # As far from one side as from the other, and to the edge of that room on two.
        assert abs((large.geometry().center() - room.center()).manhattanLength()) <= 1
        assert width == 1920 or min(around.width() - shown.width(),
                                    around.height() - shown.height()) <= 1
        large.close()
        large.deleteLater()

    def test_the_larger_one_has_everything_at_its_real_size(self, qapp):
        """The tabs, the outline and the texts that are larger than life on the page."""
        small, large = ScreenPicture(), ScreenPicture(largest=ScreenPicture.SCREEN_WIDTH)
        large.set_width(ScreenPicture.SCREEN_WIDTH)
        for picture in (small, large):
            picture.show_settings(position="middle_right", opacity=70, size="medium",
                                  area=DEFAULT_AREA, tabs=(MINERALS, "crafting"), decoder=True,
                                  drawer=True)
        wide = {picture: picture._real_drawer("right", 1080).deviceIndependentSize().width()
                for picture in (small, large)}
        assert wide[large] == 340 + 22 and wide[small] == 340 + 28
        assert small._font(10.5, 12).pixelSize() == 10 and large._font(10.5, 12).pixelSize() == 12

    @pytest.mark.parametrize("ratio, sharp", [(1, 1), (1.5, 2), (2, 2), (3, 3)])
    def test_it_is_sharp_on_a_scaled_display(self, qapp, monkeypatch, ratio, sharp):
        """A 1920 px wide one on a display at 150 % has 2880 pixels to fill."""
        picture = ScreenPicture(largest=ScreenPicture.SCREEN_WIDTH)
        picture.set_width(ScreenPicture.SCREEN_WIDTH)
        monkeypatch.setattr(picture, "devicePixelRatioF", lambda: ratio)
        real = picture._blank(QSize(340, 100))
        assert picture._sharp() == sharp == real.devicePixelRatio()
        assert picture._small(real).width() == round(340 * ratio)

    @pytest.mark.parametrize("in_tab", [False, True])
    def test_minerals_drawn_by_hand_looks_like_the_real_one(self, windows_font, monkeypatch,
                                                            in_tab):
        """Until there is a real drawer to paint it, with a scroll bar where that has one."""
        screen = 1080 if in_tab else 1300
        monkeypatch.setattr(PictureDrawer, "SCREEN", QSize(1920, screen))
        picture = ScreenPicture(largest=ScreenPicture.SCREEN_WIDTH)
        picture.set_width(ScreenPicture.SCREEN_WIDTH)
        images = []
        for real in (None, PictureDrawer()):
            if real is not None:
                fill(real)
            picture.real = real
            picture.show_settings(position="middle_right", opacity=100, size="medium",
                                  area=DEFAULT_AREA, tabs=(MINERALS, "crafting"), decoder=True,
                                  drawer=True, theme="scle", on_hud=not in_tab, in_tab=in_tab,
                                  watched={"gold"}, alerts=("glow",))
            images.append(on_the_game(picture._real_drawer("right", screen)))
        tree = picture.real._mineral_tree
        assert bool(tree.verticalScrollBar().maximum()) == in_tab
        far = told_apart(*images)
        assert far < images[0].sizeInBytes() / 200
        # The boxes and the scroll bar are where that has them.
        view = tree.viewport()
        top = view.mapTo(picture.real._panel, QPoint()).y()
        for y in range(top, top + view.height()):
            line = QRect(22 + 285, y, 45, 1)
            assert told_apart(*(image.copy(line) for image in images)) <= 4 * 6, y
        # The tick at Gold is drawn too: the box at the end of its row, past the tabs.
        picture.real = None
        accent = OverlayColors.for_theme("scle").accent
        row = 1 + sorted(ORE_SIGNATURES).index("gold")          # under its heading
        for watched in ((), ("gold",)):
            picture.show_settings(position="middle_right", opacity=100, size="medium",
                                  area=DEFAULT_AREA, tabs=(MINERALS, "crafting"), decoder=True,
                                  drawer=True, theme="scle", watched=watched)
            shown = on_the_game(picture._real_drawer("right", 1300))
            # Under the sub-tabs, the search and the scan decoder's card. Beside its mark.
            under = 11 + picture._sub_tabs.height() + 8 + 24 + 8 + 32 + 8 + 4
            box = shown.pixelColor(22 + 311, under + row * ROW + ROW // 2 - 3)
            assert (box == QColor(accent)) == bool(watched)


class TestOnTheRealWindow:
    @pytest.fixture
    def window(self, qapp, tmp_path, monkeypatch):
        win = build_main_window(tmp_path, monkeypatch, "advanced")
        win.overlay_tab.show()
        try:
            yield win
        finally:
            if win.overlay_tab._big_picture is not None:
                win.overlay_tab._big_picture.close()
            retire_main_window(win)

    def test_it_lists_the_players_own(self, window, monkeypatch):
        """Their blueprints and the minerals of their base.ini, with no overlay started,
        nothing fetched, and their crafting order neither loaded nor saved."""
        base = AppSettings.get_base_ini_leaf(AppSettings.DEFAULT_LANGUAGE)
        monkeypatch.setattr("src.utils.mining_catalog.read_compendium", lambda path: (
            {"Hadanite": MineralInfo("Hadanite", "Rare", ("Yela",))} if path == base else {}))
        orders = []
        monkeypatch.setattr(AppSettings, "get_sco_order", staticmethod(
            lambda: orders.append("read") or ""))
        monkeypatch.setattr(AppSettings, "set_sco_order", staticmethod(orders.append))
        window._blueprint_meta = dict(BLUEPRINTS)
        AppSettings.set_owned_items({"Coda Pistol"})
        window.overlay_tab._open_big_picture()
        drawer = window.overlay_tab._picture_drawer
        assert set(drawer._meta) == set(BLUEPRINTS) and drawer._owned == {"Coda Pistol"}
        assert list(drawer._minerals) == ["Hadanite"]
        assert window._sco_overlay is None and orders == []
        for name in ("commodity", "finder", "info"):
            drawer.set_sections([name])
            drawer.panel(name, 1)
        assert (window._uex_shop_worker, window._uex_commodity_worker, window._hangar_worker,
                window._uex_distance_worker) == (None,) * 4

    def test_a_change_of_the_owned_set_reaches_it(self, window):
        window._blueprint_meta = dict(BLUEPRINTS)
        window.entries = [StringEntry("item_NameCoda", "global", "Gear", "Coda Pistol", "",
                                      "Unmodified")]
        tab = window.overlay_tab
        tab._open_big_picture()
        asked = []
        tab.fill_wanted.connect(asked.append)
        AppSettings.set_owned_items({"Gallant Rifle"})
        window._recompute_owned()
        assert asked and tab._picture_drawer._owned == {"Gallant Rifle"}


def test_the_flight_is_one_the_game_could_send():
    """Every name in it is one the reader knows."""
    from src.utils import sc_telemetry as sc

    ship, player, game = FLIGHT.ship, FLIGHT.player, FLIGHT.game
    assert ship.master_mode in sc.MASTER_MODES.values()
    assert ship.quantum_state in sc.QUANTUM_STATES.values()
    assert ship.gear in sc.DEPLOYMENT.values()
    assert player.operator_mode in sc.OPERATOR_MODES.values()
    assert player.locomotion in sc.LOCOMOTION.values()
    assert player.crew_role in sc.CREW_ROLES.values()
    assert game.state in sc.GAME_STATES.values()
    assert {name for name, _level in player.vitals} == set(sc.VITAL_BARS)
    assert sco_preview.__doc__
