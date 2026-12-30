"""The SCO Resolver sub-tab's maths and parts (5.0.0, ``src/utils/mining_break.py``):
the base.ini descriptions read as lasers, modules and gadgets, a loadout
fitted to a ship, and whether the heads break a rock."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.utils import mining_break as mb  # noqa: E402

pytestmark = [pytest.mark.unit]

# Real Star Citizen LIVE descriptions, cut short after the numbers.
BASE_INI = "\n".join([
    "item_Mining_MiningLaser_Greycat_Default_S1=Arbor MH1 Mining Laser",
    "item_Mining_MiningLaser_Greycat_Default_S1_Desc=Manufacturer: Greycat Industrial\\n"
    "Item Type: Mining Laser \\nSize: 1\\n\\nOptimal Range: 60m\\nMaximum Range: 180m\\n\\n"
    "Mining Laser Power: 189 - 1890\\nExtraction Laser Power: 1850\\n\\nModule Slots: 1\\n\\n"
    "Laser Instability: -35%\\nResistance: +25%\\n\\nThe Arbor MH1 ...",
    "item_Mining_MiningLaser_Greycat_Default_S2=Arbor MH2 Mining Laser",
    "item_Mining_MiningLaser_Greycat_Default_S2_Desc=Manufacturer: Greycat Industrial\\n"
    "Item Type: Mining Laser \\nSize: 2\\n\\nMining Laser Power: 480 - 2400\\n\\n"
    "Module Slots: 2\\n\\nResistance: +25%\\n\\nThe Arbor MH2 ...",
    "item_Mining_MiningLaser_Drake_Default_S0=Pitman Mining Laser",
    "item_Mining_MiningLaser_Drake_Default_S0_Desc=Manufacturer: Drake Interplanetary\\n"
    "Item Type: Mining Laser \\nSize: 1\\n\\nMining Laser Power: 3150\\n\\nModule Slots: 2\\n \\n"
    "Resistance: +25 %\\nLaser Instability: +35 %\\n\\nBespoke to the Drake Golem ...",
    # A hand-held laser: its power is a share, so it is no ship laser.
    "item_Mining_MiningLaser_Hand_Desc=Item Type: Mining Laser\\nMining Laser Power: 110%",
    "item_Mining_MiningLaser_Hand=Hand Laser",
    "item_Mining_Modules_Passive_Rieger_MK3=Rieger-C3 Module",
    "item_Mining_Modules_Passive_Rieger_MK3_Desc=Manufacturer: Shubin Interstellar\\n"
    "Item Type: Mining Module (Passive)\\n\\nMining Laser Power: 125%\\n\\n"
    "Optimal Charge Window Size: -1%\\n\\nThe Rieger-C3 ...",
    "item_Mining_Consumable_Brandt=Brandt Module",
    "item_Mining_Consumable_Brandt_Desc=Manufacturer: Shubin Interstellar\\n"
    "Item Type: Mining Module (Active)\\n\\nShatter Damage: -30%\\nMining Laser Power: 135%\\n\\n"
    "Resistance: +15%\\n\\nDuration: 60 seconds\\nUses: 5\\n\\nStrategically ...",
    # A newer module, named by its key with _Name on the end.
    "item_Mining_Modules_Passive_Clearcut_Name=Clearcut Module",
    "item_Mining_Modules_Passive_Clearcut_Desc=Item Type: Mining Module (Passive)\\n"
    "Resistance: -10%",
    # Built into a vehicle, and described as a ship's module is.
    "item_Mining_Modules_VehicleMod_ARGOGeo_Name=ATLS GEO Module",
    "item_Mining_Modules_VehicleMod_ARGOGeo_Desc=Manufacturer: Argo Astronautics\\n"
    "Item Type: Mining Module (Passive)\\n\\nThis bespoke mining module ...",
    "item_Mining_Modules_VehicleMod_ROCds_Name=ROC Module",
    "item_Mining_Modules_VehicleMod_ROCds_Desc=Manufacturer: Greycat Industrial\\n"
    "Item Type: Mining Module (Passive)\\n\\nThis bespoke mining module ...",
    "item_Mining_Gadget_Gadget4=Sabir",
    "item_Mining_Gadget_Gadget4_Desc=Manufacturer: Shubin Interstellar\\n"
    "Item Type: Mining Gadget\\n\\n"
    "Optimal Charge Window Size: +50%\\nResistance: -50%\\n\\nInstability: +15%\\n\\nMake that ...",
    "unrelated_key=Not a mining part",
]) + "\n"


@pytest.fixture
def parts(tmp_path):
    path = tmp_path / "base.ini"
    path.write_text(BASE_INI, encoding="utf-8")
    return mb.read_mining_parts(path)


def test_the_descriptions_read_as_lasers_modules_and_gadgets(parts):
    assert set(parts.lasers) == {mb.STOCK_S1_ARBOR, mb.STOCK_S2_ARBOR, mb.STOCK_PITMAN}
    mh1 = parts.lasers[mb.STOCK_S1_ARBOR]
    assert (mh1.name, mh1.size, mh1.power, mh1.min_power, mh1.slots) == (
        "Arbor MH1 Mining Laser", 1, 1890, 189, 1)
    assert mh1.resistance_factor == pytest.approx(1.25)
    pitman = parts.lasers[mb.STOCK_PITMAN]
    assert (pitman.power, pitman.slots) == (3150, 2)
    assert pitman.resistance_factor == pytest.approx(1.25)   # "+25 %" with a space

    rieger = parts.modules["item_Mining_Modules_Passive_Rieger_MK3"]
    assert rieger.power_factor == pytest.approx(1.25) and not rieger.active
    brandt = parts.modules["item_Mining_Consumable_Brandt"]
    assert brandt.power_factor == pytest.approx(1.35) and brandt.active
    assert brandt.resistance_factor == pytest.approx(1.15)
    clearcut = parts.modules["item_Mining_Modules_Passive_Clearcut"]
    assert clearcut.name == "Clearcut Module"
    assert clearcut.resistance_factor == pytest.approx(0.9)

    assert parts.gadgets["item_Mining_Gadget_Gadget4"].resistance_factor == pytest.approx(0.5)


def test_names_come_from_the_selected_language_where_it_has_them(tmp_path):
    english = tmp_path / "en.ini"
    english.write_text(BASE_INI, encoding="utf-8")
    other = tmp_path / "fr.ini"
    other.write_text("item_Mining_Gadget_Gadget4=Sabir FR\n", encoding="utf-8")
    parts = mb.read_mining_parts(english, other)
    assert parts.gadgets["item_Mining_Gadget_Gadget4"].name == "Sabir FR"
    assert parts.lasers[mb.STOCK_PITMAN].name == "Pitman Mining Laser"


def test_a_missing_file_reads_as_no_parts(tmp_path):
    assert not mb.read_mining_parts(tmp_path / "missing.ini")


def test_ship_for_takes_variants_and_nothing_else():
    assert mb.ship_for("ARGO_MOLE_Carbon_Edition").class_name == "ARGO_MOLE"
    assert mb.ship_for("MISC_Prospector").class_name == "MISC_Prospector"
    assert mb.ship_for("ARGO_MOLEX") is None
    assert mb.ship_for("AEGS_Gladius") is None
    assert mb.ship_for("") is None


def test_the_hyun_mines_and_the_golem_ox_does_not():
    hyun = mb.ship_for("GAMA_Hyun")
    assert hyun.name == "Gatac Hyun" and hyun.heads == ((1, mb.STOCK_S1_ARBOR),)
    assert mb.ship_for("DRAK_Golem_Collector_Indust").class_name == "DRAK_Golem"
    # The hauler: a tractor beam and no laser.
    assert mb.ship_for("DRAK_Golem_OX") is None
    assert mb.ship_for("DRAK_Golem_OX_PU_AI_CIV") is None


def test_a_vehicles_own_module_is_no_ship_module(parts):
    assert parts.modules and not [p.name for p in parts.module_list()
                                  if "GEO" in p.name or "ROC" in p.name]


def test_the_golem_keeps_its_pitman(parts):
    """Its mount cannot be changed, whatever was picked for it before."""
    golem, hyun = mb.SHIPS_BY_CLASS["DRAK_Golem"], mb.SHIPS_BY_CLASS["GAMA_Hyun"]
    assert [laser.key for laser in mb.lasers_of(golem, 0, parts)] == [mb.STOCK_PITMAN]
    assert {laser.key for laser in mb.lasers_of(hyun, 0, parts)} == {
        mb.STOCK_PITMAN, mb.STOCK_S1_ARBOR}
    saved = [{"laser": mb.STOCK_S1_ARBOR, "modules": ["item_Mining_Modules_Passive_Rieger_MK3"],
              "crafted": 1.2}]
    assert mb.fit_loadout(golem, saved, parts) == [
        {"laser": mb.STOCK_PITMAN, "modules": ["item_Mining_Modules_Passive_Rieger_MK3", ""]}]
    assert mb.fit_loadout(hyun, saved, parts)[0]["laser"] == mb.STOCK_S1_ARBOR
    picked = [{"laser": mb.STOCK_PITMAN, "modules": []}]            # not the one it comes with
    assert mb.fit_loadout(hyun, picked, parts)[0]["laser"] == mb.STOCK_PITMAN


def test_fit_loadout_keeps_a_right_sized_laser_and_trims_modules(parts):
    mole = mb.SHIPS_BY_CLASS["ARGO_MOLE"]
    saved = [
        # A size 1 laser on a size 2 head goes back to stock.
        {"laser": mb.STOCK_S1_ARBOR, "modules": []},
        # Too many modules for two slots, one unknown.
        {"laser": mb.STOCK_S2_ARBOR, "modules": ["item_Mining_Modules_Passive_Rieger_MK3",
                                                 "gone", "item_Mining_Consumable_Brandt"]},
    ]
    fitted = mb.fit_loadout(mole, saved, parts)
    assert len(fitted) == 3
    assert fitted[0] == {"laser": mb.STOCK_S2_ARBOR, "modules": ["", ""]}
    assert fitted[1] == {"laser": mb.STOCK_S2_ARBOR,
                         "modules": ["item_Mining_Modules_Passive_Rieger_MK3", ""]}
    assert fitted[2] == {"laser": mb.STOCK_S2_ARBOR, "modules": ["", ""]}
    assert mb.fit_loadout(mole, "junk", parts) == fitted[2:] * 3


def test_head_stats_multiply_and_count_active_modules_only_while_on(parts):
    head = {"laser": mb.STOCK_PITMAN, "modules": ["item_Mining_Modules_Passive_Rieger_MK3",
                                                  "item_Mining_Consumable_Brandt"]}
    on = mb.head_stats(head, parts, active_on=True)
    assert on.power == pytest.approx(3150 * 1.25 * 1.35)
    assert on.resistance_factor == pytest.approx(1.25 * 1.15)
    off = mb.head_stats(head, parts, active_on=False)
    assert off.power == pytest.approx(3150 * 1.25)
    assert off.resistance_factor == pytest.approx(1.25)
    assert mb.head_stats({"laser": "gone"}, parts, True) == mb.Head(0.0, 1.0)


def test_a_crafted_laser_keeps_its_bonus_only_while_it_is_fitted(parts):
    prospector = mb.SHIPS_BY_CLASS["MISC_Prospector"]
    crafted = [{"laser": mb.STOCK_S1_ARBOR, "modules": [], "crafted": 1.2}]
    fitted = mb.fit_loadout(prospector, crafted, parts)
    assert fitted[0]["crafted"] == 1.2
    assert mb.head_stats(fitted[0], parts, True).power == pytest.approx(1890 * 1.2)
    # A laser that does not fit goes back to stock, without the bonus.
    mole = mb.SHIPS_BY_CLASS["ARGO_MOLE"]
    assert "crafted" not in mb.fit_loadout(mole, crafted, parts)[0]


def test_power_needed_is_the_community_formula():
    # 10,000 kg at 30% with a +25% laser: R_eff 0.375.
    assert mb.power_needed(10000, 30, 1.25) == pytest.approx(10000 * 0.2 / 0.625)
    assert mb.power_needed(10000, 80, 1.25) == math.inf


def test_break_plan_fires_the_fewest_strongest_heads():
    heads = [mb.Head(1000, 1.0), mb.Head(3000, 1.0), mb.Head(2000, 1.0)]
    # 10,000 kg at 0%: 2,000 needed, the 3,000 head alone breaks it.
    plan = mb.break_plan(10000, 0, heads)
    assert plan.breaks and plan.heads == (1,) and plan.have == 3000
    # 20,000 kg: 4,000 needed, the two strongest.
    plan = mb.break_plan(20000, 0, heads)
    assert plan.breaks and plan.heads == (1, 2)
    # 40,000 kg: 8,000 needed, all three are 6,000.
    plan = mb.break_plan(40000, 0, heads)
    assert not plan.breaks and plan.heads == () and plan.have == 6000
    assert plan.needed == pytest.approx(8000)


def test_a_gadget_and_more_heads_multiply_the_resistance():
    heads = [mb.Head(2000, 1.25), mb.Head(2000, 1.25)]
    alone = mb.break_plan(10000, 40, heads[:1])
    # 1.25 x 0.4 = 0.5: 4,000 needed, 2,000 there.
    assert not alone.breaks and alone.needed == pytest.approx(4000)
    sabir = mb.break_plan(10000, 40, heads[:1], gadget_factor=0.5)
    # 0.25: 2,667 needed.
    assert sabir.needed == pytest.approx(10000 * 0.2 / 0.75) and not sabir.breaks
    both = mb.break_plan(10000, 40, heads)
    # Two heads: 1.5625 x 0.4 = 0.625, 5,333 needed, 4,000 there.
    assert both.needed == pytest.approx(10000 * 0.2 / 0.375) and not both.breaks
