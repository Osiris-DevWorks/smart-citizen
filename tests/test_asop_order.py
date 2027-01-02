"""The ships of the ASOP tab without the tab (5.0.0, ``asop_order``), and how
the settings keep them."""
import pytest
from PyQt6.QtCore import QSettings

from src.utils.asop_order import Fleet, is_fleet_ship, maker_name, maker_of, ships_by_maker
from src.utils.settings import AppSettings
from src.utils.ship_sort_prefix import MARKER, NUMBER, SPACES

pytestmark = pytest.mark.unit

STOCK = {"a": "Anvil Asgard", "g": "Gatac Hyun", "m": "MISC Prospector", "r": "RSI Galaxy"}


def _fleet(owned="", markers="*", style="", usual=MARKER, **texts):
    return Fleet({key: (name, texts.get(key, "")) for key, name in STOCK.items()},
                 owned, markers, style, usual)


class TestReading:
    def test_what_was_changed_before_is_in_the_list_in_its_order(self):
        """With the names an older version numbered, and nothing to write."""
        fleet = _fleet(r="*01-RSI Galaxy", a="*02-My Asgard", g="My Hyun")
        assert (fleet.favorites, fleet.others, fleet.style) == (["r", "a"], ["g"], NUMBER)
        assert (fleet.own_name("a"), fleet.own_name("r")) == ("My Asgard", "")
        assert (fleet.stock("a"), fleet.stock_names()) == ("Anvil Asgard", STOCK)
        assert fleet.changes() == {}

    @pytest.mark.parametrize("text, style", [
        ("*Anvil Asgard", MARKER), ("05-Anvil Asgard", NUMBER), ("*05-Anvil Asgard", NUMBER),
        ("  Anvil Asgard", SPACES)])
    def test_how_they_are_ordered_is_read_off_them(self, text, style):
        assert _fleet(a=text).style == style
        assert _fleet(a=text, style=SPACES).style == SPACES      # what was picked goes first

    def test_a_name_that_starts_with_an_older_versions_marker(self):
        """A digit. It stays whole through a change, with or without a star."""
        fleet = _fleet(markers="*3", a="300i Mine", r="3RSI Galaxy")
        assert (fleet.favorites, fleet.others) == (["r"], ["a"])
        fleet.add_favorite("a")
        fleet.rename("g", "300i Too")
        assert fleet.changes() == {"a": "*300i Mine", "r": "*RSI Galaxy", "g": "300i Too"}
        fleet = Fleet({"o": ("300i", "3300i")}, (), "*3")       # the game's own starts with it
        assert fleet.favorites == ["o"] and fleet.own_name("o") == ""
        fleet.rename("o", "3300i Mine")
        assert fleet.changes() == {"o": "*300i Mine"}

    def test_with_no_favorite_it_is_the_usual_way(self):
        assert _fleet(usual=SPACES).style == SPACES
        assert _fleet(usual=SPACES, a="*Anvil Asgard").style == MARKER

    def test_ships_with_nothing_changed_are_there_when_kept(self):
        fleet = _fleet(owned={"m", "gone"}, r="*RSI Galaxy")
        assert fleet.keys() == ["r", "m"]
        assert "m" in fleet and "r" in fleet and "a" not in fleet

    def test_the_list_as_the_game_has_it(self):
        fleet = _fleet(owned={"g"}, r="  RSI Galaxy", a=" Anvil Asgard")
        assert fleet.in_game() == ["  RSI Galaxy", " Anvil Asgard", "Gatac Hyun"]


class TestChanging:
    def test_the_old_numbers_are_written_the_new_way_by_the_first_change(self):
        fleet = _fleet(r="*01-RSI Galaxy", a="*02-Anvil Asgard")
        fleet.add_favorite("g")
        assert fleet.changes() == {"r": "01-RSI Galaxy", "a": "02-Anvil Asgard",
                                   "g": "03-Gatac Hyun"}

    @pytest.mark.parametrize("key, at, order", [
        ("a", 3, "gma"), ("a", 2, "gam"), ("m", 0, "mag"), ("g", 1, "agm"), ("g", 2, "agm"),
        ("r", 1, "argm")])
    def test_a_ship_goes_to_its_place(self, key, at, order):
        """Counted among the favorites as they are, the one that moves too."""
        fleet = _fleet(a=" Anvil Asgard", g=" Gatac Hyun", m=" MISC Prospector")
        fleet.place(key, at)
        assert "".join(fleet.favorites) == order
        assert [STOCK[key] for key in order] == [name.strip() for name in fleet.in_game()]

    def test_no_favorite_any_more_it_stays_in_the_list(self):
        fleet = _fleet(a="*My Asgard", r="*RSI Galaxy")
        fleet.loosen("a")
        assert fleet.keys() == ["r", "a"] and fleet.changes() == {"a": "My Asgard"}

    def test_removed_it_has_the_games_name_again(self):
        fleet = _fleet(a="*My Asgard", r="*RSI Galaxy")
        fleet.remove("a")
        assert fleet.keys() == ["r"] and fleet.changes() == {"a": ""}

    def test_reset_it_has_the_games_text_and_stays(self):
        fleet = _fleet(a="*My Asgard")
        fleet.reset("a")
        assert fleet.keys() == ["a"] and fleet.changes() == {"a": ""}

    def test_a_new_name_keeps_the_place(self):
        """It was second, and would be last by its new name."""
        fleet = _fleet(r="  RSI Galaxy", a=" Anvil Asgard", g=" Gatac Hyun")
        fleet.rename("a", "Zeus")
        assert fleet.favorites == ["r", "a", "g"]
        assert fleet.in_game() == ["  RSI Galaxy", "  Zeus", " Gatac Hyun"]
        fleet.rename("a", "Anvil Asgard")
        assert fleet.own_name("a") == "" and fleet.changes() == {}

    def test_a_name_makes_a_ship_one_of_the_list_and_a_marker_a_favorite(self):
        fleet = _fleet(r="*RSI Galaxy")
        fleet.rename("g", "My Hyun")
        fleet.rename("m", "*My Prospector")
        assert (fleet.favorites, fleet.others) == (["m", "r"], ["g"])
        assert fleet.changes() == {"g": "My Hyun", "m": "*My Prospector"}
        fleet.rename("a", "Anvil Asgard")       # the one it has
        assert "a" not in fleet

    def test_another_way_to_order_keeps_the_order_but_for_the_marker(self):
        fleet = _fleet(r="  RSI Galaxy", a=" Anvil Asgard")
        fleet.arrange(NUMBER, "*")
        assert fleet.changes() == {"r": "01-RSI Galaxy", "a": "02-Anvil Asgard"}
        fleet.arrange(MARKER, "!")
        assert fleet.favorites == ["a", "r"]
        assert fleet.changes() == {"r": "!RSI Galaxy", "a": "!Anvil Asgard"}


class TestTheShipsThereAre:
    NAMES = {
        "vehicle_NameAEGS_Gladius": "Aegis Gladius",
        "vehicle_NameAEGS_Gladius_short": "Gladius",
        "vehicle_NameKRIG_Stingray_Short": "Stingray",
        "vehicle_NameDRAK_Corsair_PYAM_Exec": "Corsair PYAM Exec",
        "vehicle_NameMisc_Fury": "Mirai Fury",
        "TheCollector_ShipMod_Nox_VehicleName": "Aopoa Nox Wikelo Special",
        "TheCollector_ShipMod_Nox_VehicleNameShort": "Nox WS",
        "vehicle_DescAEGS_Gladius": "A light fighter.",
        "vehicle_NameComingSoon": "Coming Soon",
        "vehicle_NameEA_GroundRadar": "Radar Dish",
        "vehicle_NameRSI_Aurora_Mk2_Cargo_Module": "Aurora Mk II TS Module",
        "vehicle_NameDRAK_Command_Module": "Drake Command Module",
        "vehicle_NameORIG_890Jump_Hijacked": "Origin 890 Jump",
        "vehicle_NameORIG_890Jump": "Origin 890 Jump",
        "vehicle_NameVNCL_Scythe": "Vanduul Scythe",
        "vehicle_NameVNCL_Kingship": "Vanduul Kingship",
        "vehicle_NameRSI_Empty": "",
    }

    def test_what_a_player_can_own_under_its_maker(self):
        found = {maker_name(maker): [self.NAMES[key] for key in keys]
                 for maker, keys in ships_by_maker(self.NAMES)}
        assert found == {
            "Aegis Dynamics": ["Aegis Gladius"], "Aopoa": ["Aopoa Nox Wikelo Special"],
            "Drake Interplanetary": ["Corsair PYAM Exec"], "Mirai": ["Mirai Fury"],
            "Origin Jumpworks": ["Origin 890 Jump"], "Vanduul": ["Vanduul Scythe"]}
        assert list(found) == sorted(found, key=str.lower)
        assert [is_fleet_ship(key) for key in list(self.NAMES)[:3]] == [True, False, False]

    @pytest.mark.parametrize("key, maker", [
        ("vehicle_NameAEGS_Gladius", "aegis"), ("vehicle_NameMISC_Razor_EX", "mirai"),
        ("vehicle_NameXIAN_Railen", "gatac"), ("vehicle_NameXIAN_Nox", "aopoa")])
    def test_the_maker_without_its_name_in_front(self, key, maker):
        """As another language can have it."""
        assert maker_of(key, "剑圣").id == maker


class TestKept:
    @pytest.fixture(autouse=True)
    def store(self, tmp_path, monkeypatch):
        shared = QSettings(str(tmp_path / "reg.ini"), QSettings.Format.IniFormat)
        monkeypatch.setattr(AppSettings, "settings", staticmethod(lambda: shared))
        return shared

    def test_each_channel_has_its_own(self):
        AppSettings.set_active_channel("LIVE")
        AppSettings.set_asop_ships(["b", "a"])
        AppSettings.set_asop_style(SPACES)
        AppSettings.set_ship_marker("!")
        AppSettings.set_active_channel("PTU")
        assert (AppSettings.get_asop_ships(), AppSettings.get_asop_style()) == (set(), "")
        assert AppSettings.get_ship_markers() == "*"
        AppSettings.set_active_channel("LIVE")
        assert (AppSettings.get_asop_ships(), AppSettings.get_asop_style()) == ({"a", "b"}, SPACES)
        assert AppSettings.get_ship_markers() == "!*"

    # A digit is none to pick any more, so its ships get the usual one.
    @pytest.mark.parametrize("old, markers", [("+", "+*"), (" ", "*"), ("", "*"), ("3", "*3")])
    def test_the_marker_of_an_older_version_still_counts(self, store, old, markers):
        store.setValue(AppSettings.FAVORITE_PREFIX, old)
        assert AppSettings.get_ship_markers() == markers

    @pytest.mark.parametrize("raw", ["", "no list", "{}", "[1, null]"])
    def test_a_list_that_is_none_reads_as_empty(self, store, raw):
        store.setValue(f"{AppSettings.ASOP_SHIPS}/{AppSettings.get_active_channel()}", raw)
        assert AppSettings.get_asop_ships() == set()

    def test_backups_and_smart_sync_have_them(self):
        """Without a default: an import of an older one must not empty the list."""
        AppSettings.set_asop_ships(["a"])
        key = f"{AppSettings.ASOP_SHIPS}/{AppSettings.get_active_channel()}"
        assert AppSettings.export_all_values()[key] == '["a"]'
        assert not key.startswith(AppSettings.SMART_SYNC_LOCAL_PREFIXES)
        assert key not in AppSettings.SMART_SYNC_LOCAL_KEYS
        assert not any(k.startswith(AppSettings.ASOP_PREFIX)
                       for k in AppSettings.profile_default_values())
