"""5.0.0: the Ship tab's Loadout group, from Battlestations' readout of the
hull flown (``battlestations.ship_loadout`` and ``ShipSection.set_loadout``)."""
import pytest

from src.gui import sco_telemetry as gt
from src.gui.sco_telemetry import ShipSection
from src.utils import battlestations as bs
from src.utils.i18n import tr
from src.utils.sc_telemetry import ShipState, TelemetrySnapshot

# Battlestations' stock answer for a Gladius (5.0.0 readout v2, ranges added).
GLADIUS = {
    "vehicle_id": "AEGS_Gladius", "slug": "gladius", "source": "stock", "loadout_name": None,
    "readout": {
        "v": 2, "vehicle_id": "AEGS_Gladius",
        "weapons": [
            {"name": "CF-337 Panther Repeater", "size": 3, "kind": "gun", "alpha": 117.6,
             "ammo": None, "range": 1924},
            {"name": "Mantis GT-220 Gatling", "size": 3, "kind": "gun", "alpha": 41,
             "ammo": 4314, "range": 2398},
            {"name": "CF-337 Panther Repeater", "size": 3, "kind": "gun", "alpha": 117.6,
             "ammo": None, "range": 1924},
            {"name": "Ignite II Missile", "size": 2, "kind": "missile", "alpha": 3528,
             "ammo": None, "range": 10000},
            {"name": "Arrester III Missile", "size": 3, "kind": "missile", "alpha": 7840,
             "ammo": None, "range": 25000},
        ],
        "guns": {"count": 3, "alpha": 276.3, "dps": 2941},
        "ordnance": {"count": 2, "alpha": 11368, "max_salvo": 11368},
        "shield": {"hp": 6336, "regen": 1204, "quadrant": True},
        "armor": {"armor_hp": 3300, "hull_hp": 6110},
        "performance": {"scm": 226, "boost": 500, "nav": 1193},
    },
}
SAVED = dict(GLADIUS, source="loadout", loadout_name="Bounty Hunter")
SHIP = ShipState(name="Gladius", manufacturer="Aegis", class_name="AEGS_Gladius",
                 master_mode="scm", speed=187.0, shields=0.5)

pytestmark = [pytest.mark.unit]


class TestShipLoadout:
    def test_reads_the_totals_and_groups_the_weapons(self):
        loadout = bs.ship_loadout(GLADIUS)
        assert not loadout.saved and loadout.name == ""
        assert (loadout.guns, loadout.gun_dps, loadout.missiles) == (3, 2941, 2)
        assert (loadout.shield_hp, loadout.hull_hp, loadout.armor_hp) == (6336, 6110, 3300)
        assert (loadout.scm, loadout.nav) == (226, 1193)
        lines = [(w.count, w.size, w.kind, w.name, w.range) for w in loadout.weapons]
        assert lines == [
            (2, 3, bs.GUN, "CF-337 Panther Repeater", 1924),
            (1, 3, bs.GUN, "Mantis GT-220 Gatling", 2398),
            (1, 3, bs.MISSILE, "Arrester III Missile", 25000),
            (1, 2, bs.MISSILE, "Ignite II Missile", 10000),
        ]
        assert loadout.weapons[1].ammo == 4314

    def test_gun_range_is_the_shortest_gun(self):
        assert bs.gun_range(bs.ship_loadout(GLADIUS)) == 1924

    def test_an_older_readout_has_no_range(self):
        readout = dict(GLADIUS["readout"], weapons=[
            {k: v for k, v in w.items() if k != "range"} for w in GLADIUS["readout"]["weapons"]])
        loadout = bs.ship_loadout(dict(GLADIUS, readout=readout))
        assert bs.gun_range(loadout) is None
        assert all(w.range is None for w in loadout.weapons)

    def test_saved_loadout_keeps_its_name(self):
        loadout = bs.ship_loadout(SAVED)
        assert loadout.saved and loadout.name == "Bounty Hunter"

    def test_build_url_opens_the_crucible_on_the_ship(self):
        assert bs.ship_loadout(GLADIUS).build_url() == bs.WEB_URL + "/crucible/ship/gladius"

    @pytest.mark.parametrize("answer", [None, "x", {}, {"readout": {"v": 2}}])
    def test_no_readout_is_no_loadout(self, answer):
        assert bs.ship_loadout(answer) is None


@pytest.fixture
def ship(qapp, english_ui):
    section = ShipSection()
    section.set_status(gt.STATUS_LIVE)
    section.set_state(TelemetrySnapshot(SHIP, None, None))
    yield section
    section.deleteLater()


class TestLoadoutGroup:
    def test_hidden_without_a_loadout(self, ship):
        assert ship._loadout_box.isHidden()
        assert ship._shields_caption.text() == tr("sco.telemetry_shields")

    def test_stock_fit_with_the_save_hint(self, ship):
        ship.set_loadout(bs.ship_loadout(GLADIUS))
        assert not ship._loadout_box.isHidden()
        assert ship._loadout_source.text() == tr("sco.loadout_stock")
        assert not ship._loadout_hint.isHidden()
        assert "/crucible/ship/gladius" in ship._loadout_hint.text()
        cells = {name: value.text() for name, (_caption, value) in ship._loadout_cells.items()}
        assert cells == {"dps": "2,941", "range": "1.9 km", "missiles": "2", "salvo": "11,368",
                         "shield": "6,336 HP", "regen": "1,204/s", "hull": "6,110 HP",
                         "armor": "3,300"}

    def test_weapon_lines_show_range_and_lock_range(self, ship):
        ship.set_loadout(bs.ship_loadout(GLADIUS))
        labels = ship._weapon_labels
        rows = [(labels[i].text(), labels[i + 1].text()) for i in range(0, 8, 2)]
        assert rows[0] == ("2× S3 CF-337 Panther Repeater", "1.9 km")
        assert rows[2] == ("1× S3 Arrester III Missile", tr("sco.loadout_lock", range="25.0 km"))
        assert "4,314" in labels[2].toolTip()

    def test_saved_loadout_name_and_no_hint(self, ship):
        ship.set_loadout(bs.ship_loadout(SAVED))
        assert ship._loadout_source.text() == tr("sco.loadout_saved", name="Bounty Hunter")
        assert ship._loadout_hint.isHidden()

    def test_shield_pool_and_top_speed(self, ship):
        ship.set_loadout(bs.ship_loadout(GLADIUS))
        assert ship._shields_caption.text().splitlines() == [
            tr("sco.telemetry_shields"), tr("sco.telemetry_shield_hp", now="3,168", most="6,336")]
        assert tr("sco.telemetry_top_speed", speed="226", mode="SCM") in ship._speed_caption.text()

    def test_the_gear_hides_the_group_and_its_rows(self, ship):
        ship.set_loadout(bs.ship_loadout(GLADIUS))
        ship.set_hidden_readings({"ship.loadout.guns", "ship.shields.hp"})
        caption, value = ship._loadout_cells["dps"]
        assert caption.isHidden() and value.isHidden()
        assert ship._shields_caption.text() == tr("sco.telemetry_shields")
        ship.set_hidden_readings(set(gt.group_leaves("ship", "loadout")))
        assert ship._loadout_box.isHidden()

    def test_a_loadout_name_is_never_read_as_html(self, ship):
        ship.set_loadout(bs.ship_loadout(dict(SAVED, loadout_name="<b>x</b>")))
        assert ship._loadout_source.textFormat() != gt.Qt.TextFormat.RichText
