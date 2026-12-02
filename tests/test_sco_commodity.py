"""The SCO drawer's Commodity section (#630, ``src/gui/sco_commodity.py``),
offscreen with settings in ``tmp_profile``: the not-available line, the three
lists, the telemetry hand-over, the distance requests and the saved state."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.gui.sco_commodity import CommoditySection  # noqa: E402
from src.utils import uex_commodities as uc  # noqa: E402
from src.utils.i18n import tr  # noqa: E402
from src.utils.settings import AppSettings  # noqa: E402
from tests.test_uex_commodities import NOW, PRICES, TERMINALS, VEHICLES  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def section(qapp, tmp_profile):
    widget = CommoditySection()
    widget.set_data(uc.build_commodity_data(PRICES, TERMINALS, VEHICLES, NOW))
    yield widget
    widget.deleteLater()


def _groups(section):
    tree = section.tree
    groups = []
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        groups.append((top.text(0), [top.child(j).text(0) for j in range(top.childCount())]))
    return groups


def test_the_not_available_line_shows_until_telemetry_gives_a_value(section):
    section.show()
    assert section._no_telemetry.isVisible()
    assert section._no_telemetry.text() == tr("sco.commodity_no_telemetry")
    section.set_telemetry(wallet=5000)
    assert not section._no_telemetry.isVisible()
    assert section._tags["wallet"].isVisible() and not section._tags["here"].isVisible()
    section.set_telemetry()
    assert section._no_telemetry.isVisible()


def test_no_commodity_says_how_to_start(section):
    assert _groups(section) == [(tr("sco.commodity_start"), [])]


def test_picking_a_commodity_lists_routes_buys_and_sells(section):
    section._commodity.pick("Laranite")
    groups = _groups(section)
    assert [title for title, _ in groups] == [
        tr("sco.commodity_routes_per_scu"), tr("sco.commodity_buy"), tr("sco.commodity_sell")]
    assert groups[1][1][0].startswith("Ruin Station")
    assert groups[2][1][0] == "Area 18 TDD"
    assert AppSettings.get_sco_commodity()["commodity"] == "Laranite"


def test_telemetry_values_win_over_the_players_own(section):
    section._commodity.pick("Laranite")
    section._ship.pick("Drake Cutlass Black")
    section.set_telemetry(ship="MISC Hull C")
    assert section.ship().name == "MISC Hull C"
    assert section._ship.search.isReadOnly()
    section.set_telemetry()
    assert section.ship().name == "Drake Cutlass Black"


def test_distances_are_asked_once_for_the_rows_shown(section):
    asked = []
    section.distances_wanted.connect(asked.append)
    section._commodity.pick("Laranite")
    section._here.pick(section.data.terminals[1].label())
    wanted = set().union(*asked)
    assert {uc.pair(1, 2), uc.pair(1, 3), uc.pair(1, 4)} <= wanted
    count = len(asked)
    section.render()
    assert len(asked) == count
    section.set_distances({uc.pair(1, 3): 12.5})
    rows = [section.tree.topLevelItem(1).child(j) for j in range(2)]
    assert "12" in " ".join(row.text(2) for row in rows)


def test_refresh_asks_again(section):
    forced = []
    section.refresh_requested.connect(forced.append)
    section._refresh.click()
    assert forced == [True]


def test_state_is_restored(qapp, tmp_profile):
    AppSettings.set_sco_commodity({"commodity": "Laranite", "hold": uc.HOLD_FULL,
                                   "sort": uc.SORT_NEAREST, "wallet": 900})
    widget = CommoditySection()
    assert widget._hold_buttons[uc.HOLD_FULL].isChecked()
    assert widget._sort_buttons[uc.SORT_NEAREST].isChecked()
    assert widget._wallet.text() == "900"
    widget.deleteLater()


def test_the_drawer_has_a_commodity_tab_and_its_own_switch(qapp, tmp_profile):
    from src.gui.sco_overlay import SECTION_ICONS, BlueprintDrawer
    assert list(SECTION_ICONS)[-1] == "commodity"
    assert AppSettings.SCO_DRAWER_SECTION_PREFIX + "commodity" in AppSettings.SCO_OPTION_SETTING
    drawer = BlueprintDrawer()
    asked = []
    drawer.commodity_refresh_requested.connect(asked.append)
    drawer.open_section("commodity")
    assert drawer._sections.currentWidget() is drawer.commodity
    drawer.commodity._refresh.click()
    assert True in asked
    drawer.deleteLater()
