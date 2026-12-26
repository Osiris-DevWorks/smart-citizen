"""Smart Citizen Overlay (SCO): mining scan signature decoding.

Locks the shared RS table in ``src/utils/mining_signatures.py`` and the
``decode_signature`` contract the overlay uses to turn a scanned number into
a deposit type and cluster size.
"""
import pytest

from src.utils.mining_signatures import (
    MINEABLE_RS_VALUES,
    ORE_SIGNATURES,
    SignatureMatch,
    decode_signature,
    parse_signature_text,
)


# The community reference the table is curated from (see the module), written
# out again so a slip in one number fails here and not in a player's scan.
REFERENCE = {
    "quantainium": (3170, 2), "stileron": (3185, 2), "savrillium": (3200, 2),
    "ouratite": (3370, 3), "riccite": (3385, 3), "lindinium": (3400, 3),
    "beryl": (3540, 4), "taranite": (3555, 4), "borase": (3570, 4), "gold": (3585, 4),
    "bexalite": (3600, 4), "laranite": (3825, 5), "aslarite": (3840, 5),
    "titanium": (3855, 5), "tungsten": (3870, 5), "agricium": (3885, 5),
    "torite": (3900, 5), "hephaestanite": (4180, 6), "tin": (4195, 6),
    "quartz": (4210, 6), "corundum": (4225, 6), "copper": (4240, 6),
    "silicon": (4255, 6), "iron": (4270, 6), "aluminium": (4285, 6), "ice": (4300, 6),
}


class TestTable:
    def test_the_table_is_the_community_reference(self):
        assert ORE_SIGNATURES == REFERENCE

    def test_generator_view_matches_ore_bases(self):
        assert MINEABLE_RS_VALUES == {o: b for o, (b, _) in ORE_SIGNATURES.items()}

    def test_generator_imports_the_shared_table(self):
        import importlib.util
        from pathlib import Path

        path = Path(__file__).parent.parent / "scripts" / "generate_enhancements_ini.py"
        spec = importlib.util.spec_from_file_location("gen_for_rs_check", path)
        gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen)
        assert gen.MINEABLE_RS_VALUES is MINEABLE_RS_VALUES

    def test_ship_ores_never_collide_within_their_caps(self):
        seen = {}
        for ore, (base, max_count) in ORE_SIGNATURES.items():
            for n in range(1, max_count + 1):
                assert base * n not in seen, (ore, n, seen.get(base * n))
                seen[base * n] = (ore, n)


class TestDecode:
    @pytest.mark.parametrize("value, expected", [
        (7200, [SignatureMatch("bexalite", 2)]),     # Golem screenshot (g1)
        (10200, [SignatureMatch("lindinium", 3)]),   # Golem screenshot (g2)
        (3170, [SignatureMatch("quantainium", 1)]),
        (25800, [SignatureMatch("ice", 6)]),
    ])
    def test_single_reading(self, value, expected):
        assert decode_signature(value) == expected

    @pytest.mark.parametrize("value, expected", [
        (33000, [SignatureMatch("fps", 11)]),
        (40000, [SignatureMatch("roc", 10), SignatureMatch("salvage", 20)]),
        (48000, [SignatureMatch("roc", 12), SignatureMatch("fps", 16),
                 SignatureMatch("salvage", 24)]),
    ])
    def test_planet_round_numbers(self, value, expected):
        # Read off in-game planet scans; past the chart's 7 / 10 / 15 caps.
        assert decode_signature(value) == expected

    def test_cap_rules_out_oversized_clusters(self):
        # 19200 is 6 x Savrillium on paper, but Savrillium tops out at 2.
        assert decode_signature(19200) == [SignatureMatch("aslarite", 5)]

    @pytest.mark.parametrize("value", [0, -3600, 1234, 3171])
    def test_no_match(self, value):
        assert decode_signature(value) == []


class TestParseText:
    @pytest.mark.parametrize("text, expected", [
        ("7,200", 7200), ("10,200", 10200), (" 3170 ", 3170), ("10.200", 10200),
        ("", None), ("7,2O0", None), ("UNKNOWN", None), ("²", None), ("7,2①0", None),
    ])
    def test_parse(self, text, expected):
        assert parse_signature_text(text) == expected
