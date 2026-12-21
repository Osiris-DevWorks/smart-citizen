"""#661: the Tag Builder's "Max craft-usage codes" dropdown (Commodities).

A long commodity name tag pushes the tractor beam's "[AVG 880Q]" off its one
in-game line on resource crates, so the number of craft-usage codes the tag
lists before "+N" is now the player's pick (1-6 or All, default 4).
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.utils.enhancement_preview import plain  # noqa: E402
from src.utils.tag_builder import (  # noqa: E402
    USAGE_MAX_CODES_CHOICES,
    USAGE_MAX_CODES_DEFAULT,
    TagConfig,
    cap_usage_codes,
    default_config,
    tag_config_fingerprint,
)

pytestmark = pytest.mark.unit

_SIX = ["Armor", "Cooler", "Power Plant", "Quantum Drive", "Radar", "Shield"]


@pytest.fixture(scope="module")
def gen():
    script_path = REPO / "scripts" / "generate_enhancements_ini.py"
    spec = importlib.util.spec_from_file_location("gen_usage_max_codes_test", script_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _usage_on(limit=None):
    cfg = default_config("commodities")
    for e in cfg.elements:
        e.enabled = e.kind == "usage"
        if e.kind == "usage":
            e.style = "med"
    if limit is not None:
        cfg.usage_max_codes = limit
    return cfg


class TestCap:
    def test_default_and_choices(self):
        assert USAGE_MAX_CODES_DEFAULT == 4
        assert USAGE_MAX_CODES_CHOICES == (1, 2, 3, 4, 5, 6, 0)
        assert default_config("commodities").usage_max_codes == 4

    @pytest.mark.parametrize("limit,expected", [
        (1, ["a", "+5"]),
        (2, ["a", "b", "+4"]),
        (6, ["a", "b", "c", "d", "e", "f"]),
        (0, ["a", "b", "c", "d", "e", "f"]),
    ])
    def test_cap_usage_codes(self, limit, expected):
        assert cap_usage_codes(list("abcdef"), limit) == expected


class TestConfigRoundTrip:
    def test_picked_value_survives_json(self):
        cfg = _usage_on(2)
        assert TagConfig.from_json(cfg.to_json()).usage_max_codes == 2
        cfg.usage_max_codes = 0
        assert TagConfig.from_json(cfg.to_json()).usage_max_codes == 0

    def test_default_is_left_out_so_old_stamps_still_match(self):
        """A config saved before #661 has no usage_max_codes; at the default
        the JSON and the fingerprint stay what they were, so upgrading does
        not light Save Tag Changes for every player."""
        cfg = default_config("commodities")
        assert "usage_max_codes" not in cfg.to_dict()
        before = tag_config_fingerprint({"commodities": cfg}, False)
        old = TagConfig.from_dict(cfg.to_dict())
        assert tag_config_fingerprint({"commodities": old}, False) == before
        cfg.usage_max_codes = 2
        assert tag_config_fingerprint({"commodities": cfg}, False) != before

    @pytest.mark.parametrize("bad", [7, -1, "x", None])
    def test_bad_saved_value_falls_back_to_default(self, bad):
        data = default_config("commodities").to_dict()
        data["usage_max_codes"] = bad
        assert TagConfig.from_dict(data).usage_max_codes == USAGE_MAX_CODES_DEFAULT


class TestGenerator:
    def test_commodity_tag_follows_the_config(self, gen):
        tag = gen._commodity_tag(_usage_on(2), crafting=True, collection=False,
                                 usage_keys=_SIX)
        assert tag == "<EM4>[ARM|CL|+4]</EM4>"

    def test_all_shows_every_code(self, gen):
        tag = gen._commodity_tag(_usage_on(0), crafting=True, collection=False,
                                 usage_keys=_SIX)
        assert tag == "<EM4>[ARM|CL|PP|QD|RD|SH]</EM4>"

    def test_default_keeps_four(self, gen):
        tag = gen._commodity_tag(_usage_on(), crafting=True, collection=False,
                                 usage_keys=_SIX)
        assert tag == "<EM4>[ARM|CL|PP|QD|+2]</EM4>"


class TestTagBuilderPage:
    @pytest.fixture
    def page(self, qapp):
        from src.gui.enhancements_tab import _TagBuilderPage
        return _TagBuilderPage("commodities", _usage_on())

    def test_dropdown_lists_the_choices_at_four(self, page):
        from src.utils.i18n import tr
        combo = page.usage_max_combo
        assert [combo.itemData(i) for i in range(combo.count())] == list(USAGE_MAX_CODES_CHOICES)
        assert combo.itemText(combo.count() - 1) == tr("enhancements.tag_usage_max_codes_all")
        assert combo.currentData() == 4
        assert "|+2]" in plain(page.preview.markup())

    def test_picking_two_updates_config_preview_and_dirty(self, page):
        fired = []
        page.config_changed.connect(lambda: fired.append(True))
        page.usage_max_combo.setCurrentIndex(page.usage_max_combo.findData(2))
        assert fired
        assert page.config.usage_max_codes == 2
        assert "Agricium [ARM|CL|+4]" in plain(page.preview.markup())
        page.usage_max_combo.setCurrentIndex(page.usage_max_combo.findData(0))
        assert "Agricium [ARM|CL|PP|QD|RD|SH]" in plain(page.preview.markup())

    def test_reset_goes_back_to_four(self, page):
        page.usage_max_combo.setCurrentIndex(page.usage_max_combo.findData(1))
        page.apply_config(default_config("commodities"))
        assert page.usage_max_combo.currentData() == 4

    def test_other_categories_have_no_dropdown(self, qapp):
        from src.gui.enhancements_tab import _TagBuilderPage
        assert _TagBuilderPage("components", default_config("components")).usage_max_combo is None
