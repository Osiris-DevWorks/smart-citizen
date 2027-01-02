"""4.1.0 (#715): the overlay's own theme, its ship maker themes and Follow my ship.

The catalogue (``src/utils/sco_themes.py``) is Qt-free; the rest runs on real
widgets offscreen: the drawer, the scan label, the Info tab's maker header,
the overlay's theme rule and the Overlay tab's three rows.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint

from src.gui import sco_overlay as so
from src.gui.sco_overlay import (
    DEFAULT_OVERLAY_COLORS, BlueprintDrawer, OverlayColors, ScanLabelWindow, ScoOverlay,
)
from src.gui.sco_telemetry import (
    STATUS_LIVE, InfoSection, MakerHeader, ShipSection, group_leaves,
)
from src.utils import sco_themes
from src.utils.sc_telemetry import GameInfo, PlayerState, ShipState, TelemetrySnapshot
from src.utils.settings import AppSettings

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _app_theme(monkeypatch, tmp_path):
    """Same as app reads the app's palette; pin it, and keep samples out."""
    monkeypatch.setattr(OverlayColors, "from_theme",
                        classmethod(lambda cls: DEFAULT_OVERLAY_COLORS))
    monkeypatch.setattr("src.gui.sco_overlay.AppSettings.get_sco_samples_dir",
                        staticmethod(lambda: tmp_path / "samples"))
    monkeypatch.setattr(so, "game_in_front", lambda: False)
    monkeypatch.setattr(so, "_mouse_button_held", lambda: False)


# -- the catalogue ------------------------------------------------------------


class TestCatalogue:
    def test_every_choice_once_same_as_app_first(self):
        assert sco_themes.THEME_CHOICES[0] == sco_themes.SAME_AS_APP
        assert len(set(sco_themes.THEME_CHOICES)) == len(sco_themes.THEME_CHOICES)
        assert sco_themes.NOT_IN_SHIP_CHOICES[0] == sco_themes.NOT_IN_SHIP_OVERLAY
        assert set(sco_themes.APP_THEMES) == set(sco_themes.APP_THEME_COLORS)

    def test_app_theme_colours_match_the_app(self):
        from src.gui import theme

        for theme_id, (_bg, _text, accent, secondary) in sco_themes.APP_THEME_COLORS.items():
            assert theme._TITLE_COLORS[theme_id].lower() == accent.lower()
            assert theme._TAGLINE_COLORS[theme_id].lower() == secondary.lower()

    def test_every_maker_has_its_font_licence_and_logo(self):
        fonts = REPO / sco_themes.FONTS_DIR
        for maker in sco_themes.MAKER_THEMES:
            assert (fonts / maker.font_file).is_file(), maker.font_file
            assert (REPO / sco_themes.LOGOS_DIR / maker.logo_file).is_file(), maker.id
            for colour in (maker.background, maker.text, maker.accent, maker.secondary):
                assert re.fullmatch(r"#[0-9A-Fa-f]{6}", colour)
        licences = list((fonts / "licenses").glob("*-OFL.txt"))
        assert len(licences) == len(sco_themes.font_files())
        for licence in licences:
            assert "SIL OPEN FONT LICENSE" in licence.read_text(encoding="utf-8").upper()

    def test_every_maker_with_a_logo_has_a_theme(self):
        assert [logo.id for logo in sco_themes.MAKER_LOGOS] == list(sco_themes.MAKERS_BY_ID)
        assert {"banu", "gatac", "greycat", "greys", "mirai", "vanduul"} <= set(
            sco_themes.THEME_CHOICES)
        files = {path.name for path in (REPO / sco_themes.LOGOS_DIR).glob("*.png")}
        assert files == {file for logo in sco_themes.MAKER_LOGOS
                         for file in (logo.file, logo.light) if file}

    @pytest.mark.parametrize("maker, accent, font, weight, italic, scale, white", [
        ("banu", "#D4AF37", "Righteous", 400, False, 1.0, True),
        ("gatac", "#9A8CFF", "Orbitron", 600, False, 1.0, True),
        ("greycat", "#FFAA22", "Rajdhani", 700, False, 1.0, False),
        ("greys", "#D98A52", "Stardos Stencil", 700, False, 1.1, True),
        ("mirai", "#FF4D5E", "Exo 2", 800, True, 1.0, True),
        ("vanduul", "#C3C9D2", "Metal Mania", 400, False, 1.15, True),
    ])
    def test_the_looks_picked_in_861(self, maker, accent, font, weight, italic, scale, white):
        look = sco_themes.MAKERS_BY_ID[maker]
        assert (look.accent, look.font_family, look.weight, look.italic, look.heading_scale,
                look.white_logo) == (accent, font, weight, italic, scale, white)

    def test_the_makers_are_listed_a_to_z(self):
        names = [maker.short.replace("'", "").lower() for maker in sco_themes.MAKER_THEMES]
        assert names == sorted(names)

    @pytest.mark.parametrize("maker", sco_themes.MAKER_THEMES, ids=lambda maker: maker.id)
    def test_a_theme_can_be_read_on_its_ground(self, maker):
        def light(color):
            parts = [int(color[at:at + 2], 16) / 255 for at in (1, 3, 5)]
            red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
                                for part in parts)
            return 0.2126 * red + 0.7152 * green + 0.0722 * blue

        # Headings are large and bold and bars are no text, so 3 is enough for those.
        for color, least in ((maker.text, 7), (maker.accent, 3), (maker.secondary, 4.5)):
            contrast = (light(color) + 0.05) / (light(maker.background) + 0.05)
            assert contrast >= least, (color, round(contrast, 1))

    @pytest.mark.parametrize("name, class_name, said, logo", [
        ("MISC Prospector", "MISC_Prospector", "Prospector", "misc"),
        ("C.O. Mustang Alpha", "CNOU_Mustang_Alpha", "Mustang Alpha", "consolidated"),
        ("ARGO MOLE Alliance", "ARGO_MOLE_Battaglia", "MOLE Alliance", "argo"),
        ("Aopoa Khartu-al", "XIAN_Scout", "Khartu-al", "aopoa"),
        ("Gatac Hyun", "GAMA_Hyun", "Hyun", "gatac"),
        ("Grey's Shiv", "GLSN_Shiv", "Shiv", "greys"),
        ("Greycat UTV", "GRIN_UTV", "UTV", "greycat"),
        # The name knows better than the class.
        ("Mirai Fury", "MISC_Fury", "Fury", "mirai"),
        ("Gatac Railen", "XIAN_Railen", "Railen", "gatac"),
        # No maker in front: the whole name, and the logo by the class.
        ("Corsair PYAM Exec", "DRAK_Corsair_PYAM_Exec", "Corsair PYAM Exec", "drake"),
        ("Originator", "ORIG_Originator", "Originator", "origin"),
        ("Vanduul", "VNCL_Scythe", "Vanduul", "vanduul"),
        # Nor in Italian and Chinese, where the class still has to know the maker.
        ("Blade Esperia", "VNCL_Blade", "Blade Esperia", "esperia"),
        ("未来 狂怒", "MISC_Fury", "未来 狂怒", "mirai"),
        # A maker that nobody has heard of.
        ("New Ship", "NEWM_Ship", "New Ship", None), ("", "", "", None),
    ])
    def test_a_ship_beside_its_makers_logo(self, name, class_name, said, logo):
        text, found = sco_themes.name_beside_logo(name, class_name)
        assert (text, found and found.id) == (said, logo)

    def test_no_prefix_is_claimed_twice(self):
        prefixes = [p for logo in sco_themes.MAKER_LOGOS for p in logo.prefixes]
        assert len(prefixes) == len(set(prefixes))

    @pytest.mark.parametrize("class_name, maker", [
        ("MISC_Prospector", "misc"), ("DRAK_Cutlass_Black", "drake"),
        ("AEGS_Gladius", "aegis"), ("RSI_Constellation_Andromeda", "rsi"),
        ("XNAA_SanTokYai", "aopoa"), ("XIAN_Nox", "aopoa"), ("CNOU_Mustang_Alpha", "consolidated"),
        ("misc_prospector", "misc"), (" ORIG_400i ", "origin"),
        # Esperia's copies of Vanduul ships.
        ("VNCL_Blade", "esperia"), ("VNCL_Glaive", "esperia"), ("vncl_stinger", "esperia"),
        ("VNCL_Scythe", "vanduul"), ("BANU_Defender", "banu"), ("GAMA_Railen", "gatac"),
        ("GRIN_ROC", "greycat"), ("GLSN_Shiv", "greys"), ("MRAI_Guardian", "mirai"),
        # Mirai's, not MISC's as the class says.
        ("MISC_Fury", "mirai"), ("MISC_Fury_LX", "mirai"), ("MISC_Razor_EX", "mirai"),
    ])
    def test_maker_for_vehicle(self, class_name, maker):
        assert sco_themes.maker_for_vehicle(class_name).id == maker

    @pytest.mark.parametrize("class_name", ["", "NEWM_Ship", "Prospector"])
    def test_a_maker_with_no_theme(self, class_name):
        assert sco_themes.maker_for_vehicle(class_name) is None


class TestResolveTheme:
    def test_without_follow_my_ship_the_pick_stands(self):
        assert sco_themes.resolve_theme("odw", False, "rsi", "DRAK_Cutlass") == "odw"
        assert sco_themes.resolve_theme("app", False, "overlay", "") == "app"

    def test_follow_my_ship_takes_the_ship_maker(self):
        assert sco_themes.resolve_theme("odw", True, "rsi", "DRAK_Cutlass") == "drake"

    def test_not_in_a_ship(self):
        assert sco_themes.resolve_theme("odw", True, "rsi", "") == "rsi"
        assert sco_themes.resolve_theme("odw", True, "overlay", "") == "odw"
        assert sco_themes.resolve_theme("odw", True, "overlay", "NEWM_Ship") == "odw"

    def test_an_unknown_choice_reads_as_same_as_app(self):
        assert sco_themes.resolve_theme("nope", False, "overlay") == sco_themes.SAME_AS_APP
        assert sco_themes.resolve_theme("misc", True, "nope", "") == "misc"


# -- settings -----------------------------------------------------------------


class TestSettings:
    def test_defaults_and_round_trip(self, tmp_profile):
        assert AppSettings.get_sco_theme() == "app"
        assert AppSettings.get_sco_theme_follow_ship() is False
        assert AppSettings.get_sco_theme_not_in_ship() == "overlay"
        AppSettings.set_sco_theme("drake")
        AppSettings.set_sco_theme_follow_ship(True)
        AppSettings.set_sco_theme_not_in_ship("odw")
        assert AppSettings.get_sco_theme() == "drake"
        assert AppSettings.get_sco_theme_follow_ship() is True
        assert AppSettings.get_sco_theme_not_in_ship() == "odw"

    def test_an_unknown_value_reads_as_the_default(self, tmp_profile):
        AppSettings.settings().setValue(AppSettings.SCO_THEME, "nosuchmaker")
        assert AppSettings.get_sco_theme() == "app"
        AppSettings.set_sco_theme_not_in_ship("nosuchmaker")
        assert AppSettings.get_sco_theme_not_in_ship() == "overlay"

    def test_a_backup_holds_their_defaults(self, tmp_profile):
        defaults = AppSettings.profile_default_values()
        assert defaults[AppSettings.SCO_THEME] == "app"
        assert defaults[AppSettings.SCO_THEME_FOLLOW_SHIP] is False
        assert defaults[AppSettings.SCO_THEME_NOT_IN_SHIP] == "overlay"


# -- the colours --------------------------------------------------------------


class TestOverlayColors:
    def test_a_maker_theme(self):
        colors = OverlayColors.for_theme("drake")
        assert (colors.background, colors.accent) == ("#1A1210", "#E8403A")
        assert colors.heading_font == "Teko" and colors.maker_name == "Drake Interplanetary"
        assert colors.logo == "assets/sco_logos/drake.png"

    def test_app_themes_have_no_heading_font(self):
        assert OverlayColors.for_theme("odw") == OverlayColors(
            *sco_themes.APP_THEME_COLORS["odw"])
        assert OverlayColors.for_theme("odw").heading_css() == "font-weight: bold;"
        assert OverlayColors.for_theme("app") == DEFAULT_OVERLAY_COLORS

    def test_heading_css(self, qapp):
        misc = OverlayColors.for_theme("misc").heading_css()
        assert '"Exo 2"' in misc and "italic" in misc and "800" in misc
        assert "font-size" not in misc
        drake = OverlayColors.for_theme("drake").heading_css(10.0)
        assert "font-size: 14.0pt" in drake

    def test_the_drawer_wears_the_heading_font(self, qapp):
        drawer = BlueprintDrawer()
        drawer.apply_colors(OverlayColors.for_theme("rsi"))
        assert '"Michroma"' in drawer._panel.styleSheet()
        assert "#00D4FF" in drawer._panel.styleSheet()
        drawer.apply_colors(OverlayColors.for_theme("odw"))
        assert "Michroma" not in drawer._panel.styleSheet()

    def test_the_scan_label_follows_the_theme(self, qapp):
        label = ScanLabelWindow()
        label.set_colors(OverlayColors.for_theme("argo"))
        label.show_text("1 × Gold", QPoint(300, 300))
        assert "#FF8753" in label._label.styleSheet()
        label.watched, label._alerts = True, {"color"}
        label._restyle()
        assert so.ALERT_COLOR in label._label.styleSheet()     # alerts keep their colour
        label.hide()


# -- the Ship tab's maker header ---------------------------------------------


def _snapshot(ship_name="Prospector", class_name="MISC_Prospector"):
    ship = ShipState(name=ship_name, class_name=class_name) if ship_name else None
    return TelemetrySnapshot(ship, PlayerState(name="Osiris"), GameInfo(state="in_game"))


class TestShipHeader:
    def test_hidden_in_an_app_theme(self, qapp):
        ship = ShipSection()
        ship.apply_colors(OverlayColors.for_theme("scle"))
        assert not ship._maker.isVisibleTo(ship)

    def test_a_maker_theme_shows_its_logo_and_name_on_ship(self, qapp):
        ship = ShipSection()
        ship.apply_colors(OverlayColors.for_theme("misc"))
        ship.set_status(STATUS_LIVE)
        ship.set_state(_snapshot())
        assert ship._maker.isVisibleTo(ship)
        assert ship._maker.name.text() == "MISC"
        assert not ship._maker.logo.pixmap().isNull()
        layout = ship._body.blocks[0].layout()
        assert layout.itemAt(0).widget() is ship._maker      # on top

    def test_it_shows_with_the_theme_when_nothing_else_does_there(self, qapp):
        """With every reading over the bars hidden its block is hidden too,
        and stayed so until the game's next frame."""
        ship = ShipSection()
        ship.set_hidden_readings({leaf for group in ("header", "speed", "shields")
                                  for leaf in group_leaves("ship", group)})
        ship.set_status(STATUS_LIVE)
        ship.set_state(_snapshot())
        block = ship._body.blocks[0]
        assert block.isHidden()
        ship.apply_colors(OverlayColors.for_theme("misc"))
        assert ship._maker.isVisibleTo(ship) and not block.isHidden()
        ship.apply_colors(OverlayColors.for_theme("scle"))
        assert block.isHidden()

    def test_info_has_no_maker_header(self, qapp):
        info = InfoSection()
        info.apply_colors(OverlayColors.for_theme("misc"))
        assert not hasattr(info, "_maker")

    def test_a_wide_logo_is_held_to_the_width(self, qapp):
        """Argo's logo is a strip: by height alone it filled the panel."""
        from src.gui.sco_telemetry import MAKER_LOGO_HEIGHT, MAKER_LOGO_WIDTH

        ship = ShipSection()
        for maker in sco_themes.MAKER_THEMES:
            ship.apply_colors(OverlayColors.for_theme(maker.id))
            size = ship._maker.logo.pixmap().deviceIndependentSize()
            assert size.width() <= MAKER_LOGO_WIDTH + 1, maker.id
            assert size.height() <= MAKER_LOGO_HEIGHT + 1, maker.id


# -- the Overlay tab's Preview picture -------------------------------------


class TestPreviewPicture:
    def _picture(self, theme, tabs=("minerals", "ship"), telemetry=True):
        from src.gui.overlay_tab_widgets import ScreenPicture

        picture = ScreenPicture()
        self._show(picture, theme, tabs, telemetry)
        return picture

    @staticmethod
    def _show(picture, theme, tabs, telemetry=True):
        from src.utils.sco_scan_area import DEFAULT_AREA

        picture.show_settings(position="middle_right", opacity=70,
                              size=AppSettings.SCO_LABEL_SIZE_DEFAULT,
                              area=DEFAULT_AREA, tabs=tabs, decoder=True, drawer=True,
                              theme=theme, telemetry=telemetry)

    def test_a_maker_theme_opens_the_ship_tab(self, qapp):
        assert self._picture("drake")._open_tab == "ship"
        assert self._picture("odw")._open_tab == "minerals"
        assert self._picture("drake", tabs=("minerals",))._open_tab == "minerals"
        # That tab has no logo without the game's telemetry.
        assert self._picture("drake", telemetry=False)._open_tab == "minerals"

    def test_its_ship_tab_has_the_makers_logo(self, qapp):
        """The real tab, once a real drawer paints it (``sco_preview``)."""
        from src.gui.sco_preview import PictureDrawer

        picture = self._picture("argo")
        assert picture.wants_real() and picture._panel.isNull()
        picture.real = PictureDrawer()
        self._show(picture, "argo", ("minerals", "ship"))
        assert not picture.wants_real() and not picture._panel.isNull()
        header = picture.real.ship.findChild(MakerHeader)
        assert header.isVisibleTo(picture.real.ship) and picture.real.colors.maker_id == "argo"


# -- the overlay's rule -------------------------------------------------------


class TestScoOverlayTheme:
    def test_set_theme_and_follow_my_ship(self, qapp):
        overlay = ScoOverlay()
        overlay.set_theme("odw", False, "overlay")
        assert overlay.theme_shown() == "odw"
        assert overlay.drawer._colors == OverlayColors.for_theme("odw")
        overlay.set_theme("odw", True, "rsi")
        assert overlay.theme_shown() == "rsi"
        overlay.set_vehicle("DRAK_Cutlass_Black")
        assert overlay.drawer._colors.maker_id == "drake"
        assert overlay.label._colors.maker_id == "drake"
        overlay.set_vehicle("")
        assert overlay.drawer._colors.maker_id == "rsi"

    def test_the_same_theme_is_not_applied_again(self, qapp, monkeypatch):
        overlay = ScoOverlay()
        overlay.set_theme("odw", True, "overlay")
        calls = []
        monkeypatch.setattr(overlay.drawer, "apply_colors", calls.append)
        for _ in range(5):
            overlay.set_vehicle("NEWM_Ship")          # no theme: still odw
        overlay.set_theme("odw", True, "overlay")
        assert calls == []


# -- the Overlay tab ----------------------------------------------------------


class TestOverlayTabRows:
    def test_rows_save_and_grey_out(self, qapp, tmp_profile):
        from src.gui.overlay_tab import OverlayTab

        tab = OverlayTab()
        emitted = []
        tab.options_changed.connect(lambda: emitted.append(1))
        assert tab._theme_combo.currentData() == "app"
        assert tab._theme_combo.currentText() == "Same as app"
        assert tab._theme_combo.itemText(tab._theme_combo.findData("drake")) == "Drake"
        assert not tab._not_in_ship_combo.isEnabled()
        tab._theme_combo.setCurrentIndex(tab._theme_combo.findData("drake"))
        assert AppSettings.get_sco_theme() == "drake"
        assert tab._picture._theme == "drake"
        tab._follow_ship.setChecked(True)
        assert AppSettings.get_sco_theme_follow_ship() is True
        assert tab._not_in_ship_combo.isEnabled()
        tab._not_in_ship_combo.setCurrentIndex(tab._not_in_ship_combo.findData("odw"))
        assert AppSettings.get_sco_theme_not_in_ship() == "odw"
        assert len(emitted) == 3
