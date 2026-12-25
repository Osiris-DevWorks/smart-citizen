"""4.1.0: the ship top views inside the SCO Ship tab's shield ring. The
lookup from the telemetry's class name (``ship_top_views``), the bundled
pictures, the shield blue that stays the same in every theme, and the ring
drawing the ship, or the arrow for a ship with none."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.gui import sco_telemetry as gt
from src.gui.sco_telemetry import SHIELD_COLOR, ShieldRose, shield_color
from src.utils import ship_top_views
from src.utils.ship_top_views import SHIP_TOPS_DIR, top_view_name, top_view_path

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).parent.parent
NAMES = {"drak_cutlass_black", "aegs_gladius", "misc_prospector"}


class TestLookup:
    def test_an_exact_name_in_any_case(self):
        assert top_view_name("DRAK_Cutlass_Black", NAMES) == "drak_cutlass_black"

    def test_a_longer_name_takes_its_class(self):
        assert top_view_name("AEGS_Gladius_PU_AI_123", NAMES) == "aegs_gladius"

    def test_never_shorter_than_maker_and_model(self):
        assert top_view_name("AEGS", {"aegs"}) == ""
        assert top_view_name("DRAK_Vulture", NAMES) == ""

    def test_nothing_for_nothing(self):
        assert top_view_name("", NAMES) == ""
        assert top_view_name(None, NAMES) == ""  # type: ignore[arg-type]


class TestBundled:
    def test_the_pictures_are_bundled(self):
        files = list((REPO / SHIP_TOPS_DIR).glob("*.webp"))
        assert len(files) > 150
        assert all(path.name == path.name.lower() for path in files)

    def test_a_known_ship_has_one(self):
        ship_top_views._bundled_names.cache_clear()
        path = top_view_path("DRAK_Cutlass_Black")
        assert path is not None and path.is_file()
        assert top_view_path("XXXX_No_Such_Ship") is None


COLORS = SimpleNamespace(accent="#E0352B", text="#FFFFFF")


class TestShieldColor:
    def test_healthy_is_shield_blue_whatever_the_accent(self):
        assert shield_color(1.0, COLORS) == SHIELD_COLOR
        assert shield_color(gt.CAUTION_LEVEL, COLORS) == SHIELD_COLOR

    def test_low_faces_keep_the_caution_and_warning_colours(self):
        assert shield_color(0.3, COLORS) == gt.CAUTION_COLOR
        assert shield_color(0.1, COLORS) == gt.WARNING_COLOR


class TestRose:
    def test_loads_the_ship_and_falls_back_to_the_arrow(self, qapp):
        rose = ShieldRose()
        rose.set_ship("DRAK_Cutlass_Black")
        assert not rose.top_view.isNull()
        rose.set_ship("XXXX_No_Such_Ship")
        assert rose.top_view.isNull()

    def test_paints_at_any_width(self, qapp):
        rose = ShieldRose()
        rose.set_ship("DRAK_Cutlass_Black")
        rose.set_faces((1.0, 0.6, 0.3, 0.1))
        for width in (rose.minimumWidth(), 320, 600):
            rose.resize(width, rose.height())
            assert not rose.grab().isNull()

    def test_it_is_bigger_than_before(self, qapp):
        rose = ShieldRose()
        assert rose.height() >= 200
