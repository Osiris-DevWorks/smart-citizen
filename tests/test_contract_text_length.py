"""#624: the generator names a text the game would cut off, and a contract
text past half of what the game shows.

The Contracts app shows about 16,384 characters of one text, each line break
counted as one, and cuts the rest off with no error (measured in game on
2026-11-27). On Star Citizen 5.0.0 the longest contract text the generator
writes is 4,834 characters at 8 ships per type, and its longest text of all,
the Mining Compendium journal entry, is 14,046. These tests pin:

* the game's count: each ``\\n`` escape in an INI value is one character,
* ``write_ini`` logs one WARNING after the write for each text past 16,384,
  in any file, and with ``contract_texts`` for each text past 8,192, naming
  the key, the file and the length,
* a text at either line logs nothing, and every text is written whole,
* the count is of the text as written, a translated section label included,
* the real ``main()`` holds the mission texts to 8,192 and the other files
  to 16,384.
"""
from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("lxml")

from src.utils.pak_extractor import DATAFORGE_RECORDS_SUBPATH  # noqa: E402

pytestmark = [pytest.mark.unit, pytest.mark.regression]

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate_enhancements_ini.py"
MISSIONS_INI = "mission_rewards_enhancements.ini"
SHIPS_INI = "ships_desc_enhancements.ini"
JOURNAL_INI = "journal_enhancements.ini"


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location(
        "generate_enhancements_ini_text_length_test", SCRIPT
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(spec.name, None)


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def _past_the_limit(key: str, file: str, length: int) -> str:
    return f"{key} in {file} is {length:,} characters, and the game shows at most 16,384"


def _past_half(key: str, file: str, length: int) -> str:
    return f"{key} in {file} is {length:,} characters, over half of the 16,384 the game shows"


class TestTheGamesCount:
    def test_each_line_break_is_one_character(self, gen):
        assert gen.shown_length("") == 0
        assert gen.shown_length("Hiya,") == 5
        assert gen.shown_length("\\n") == 1
        assert gen.shown_length("Hiya,\\n\\nLooking") == len("Hiya,\n\nLooking")

    def test_the_limit_and_the_contract_mark(self, gen):
        assert gen.GAME_TEXT_LIMIT == 16_384
        assert gen.CONTRACT_TEXT_MARK == 8_192


class TestWriteIni:
    def test_a_text_past_the_limit_is_named_in_any_file(self, gen, tmp_path, caplog):
        entries = {"Journal_Long": "a" * 16_385, "Journal_Short": "short"}
        path = tmp_path / JOURNAL_INI
        gen.write_ini(path, entries)
        assert _warnings(caplog) == [_past_the_limit("Journal_Long", JOURNAL_INI, 16_385)]
        assert gen.parse_ini(path) == entries   # written whole

    def test_a_text_at_the_limit_is_not(self, gen, tmp_path, caplog):
        gen.write_ini(tmp_path / JOURNAL_INI, {"Journal_Long": "a" * 16_384})
        assert _warnings(caplog) == []

    def test_other_files_are_not_held_to_half(self, gen, tmp_path, caplog):
        """The Mining Compendium is 14,046 characters on 5.0.0, past half of
        the limit, and it is no contract text."""
        gen.write_ini(tmp_path / JOURNAL_INI, {"Journal_Long": "a" * 14_046})
        assert _warnings(caplog) == []

    def test_line_breaks_count_as_one_character(self, gen, tmp_path, caplog):
        at_the_limit = "a" * 16_380 + "\\n" * 4      # 16,388 characters in the file
        gen.write_ini(tmp_path / JOURNAL_INI, {"k": at_the_limit})
        assert _warnings(caplog) == []
        gen.write_ini(tmp_path / JOURNAL_INI, {"k": at_the_limit + "\\n"})
        assert _warnings(caplog) == [_past_the_limit("k", JOURNAL_INI, 16_385)]

    def test_a_contract_text_past_half_is_named(self, gen, tmp_path, caplog):
        entries = {"a_desc": "a" * 8_192, "b_desc": "b" * 8_193, "c_title": "C"}
        path = tmp_path / MISSIONS_INI
        gen.write_ini(path, entries, contract_texts=True)
        assert _warnings(caplog) == [_past_half("b_desc", MISSIONS_INI, 8_193)]
        assert gen.parse_ini(path) == entries   # written whole

    def test_a_contract_text_past_the_limit_gets_the_limit_line_alone(
        self, gen, tmp_path, caplog
    ):
        gen.write_ini(tmp_path / MISSIONS_INI, {"a_desc": "a" * 16_385}, contract_texts=True)
        assert _warnings(caplog) == [_past_the_limit("a_desc", MISSIONS_INI, 16_385)]

    def test_the_lines_follow_the_write_in_key_order(self, gen, tmp_path, caplog):
        caplog.set_level(logging.INFO)
        path = tmp_path / MISSIONS_INI
        entries = {"z_desc": "z" * 16_400, "m_desc": "m" * 9_000, "a_title": "A"}
        gen.write_ini(path, entries, contract_texts=True)
        assert [r.getMessage() for r in caplog.records] == [
            f"Written 3 entries -> {path}",
            _past_half("m_desc", MISSIONS_INI, 9_000),
            _past_the_limit("z_desc", MISSIONS_INI, 16_400),
        ]

    def test_the_count_is_of_the_text_as_written(self, gen, tmp_path, caplog, monkeypatch):
        """write_ini swaps a translated section label in as it writes the
        line, so the count takes the translation."""
        label = "--- STATS ---"
        translated = "--- " + "W" * 24 + " ---"     # 32 characters against 13
        monkeypatch.setitem(gen._TEXT, label, translated)
        path = tmp_path / JOURNAL_INI
        gen.write_ini(path, {"k": label + "a" * (16_384 - len(label))})
        assert gen.parse_ini(path)["k"].startswith(translated)
        assert _warnings(caplog) == [_past_the_limit("k", JOURNAL_INI, 16_384 + 19)]


def _contract_generator(name: str) -> str:
    return f"""\
<ContractGenerator>
  <ContractGeneratorHandler_Career debugName="Test_Handler">
    <CareerContract debugName="{name}">
      <ContractStringParam param="Title" value="@{name}_title" />
      <ContractStringParam param="Description" value="@{name}_desc" />
    </CareerContract>
  </ContractGeneratorHandler_Career>
</ContractGenerator>
"""


class TestMain:
    def test_mission_texts_are_held_to_half_and_the_rest_to_the_limit(
        self, gen, tmp_path, caplog
    ):
        """The real main(). A contract whose stock description is 8,200
        characters gets its mission details added and is named, a ship text
        past half is not, and a ship text past the limit is."""
        forge_dir = tmp_path / "forge"
        contractgen = forge_dir / DATAFORGE_RECORDS_SUBPATH / "contracts" / "contractgenerator"
        contractgen.mkdir(parents=True)
        (contractgen / "contracts.xml").write_text(_contract_generator("long"), encoding="utf-8")
        base_ini = tmp_path / "base.ini"
        base_ini.write_text(
            "long_title=A Title\nlong_desc=" + "a" * 8_200 + "\n", encoding="utf-8"
        )
        ships = {"vehicle_Desc_Half": "s" * 8_193, "vehicle_Desc_Past": "s" * 16_385}

        with patch.object(gen, "_run_gen_ships", return_value=dict(ships)), \
             patch.object(gen, "build_controller_lookup", return_value={}), \
             patch.object(gen, "build_armor_lookup", return_value={}):
            gen.main(
                base_ini, forge_dir, categories={"mission_rewards", "ship_descs"},
                max_workers=1,
            )

        desc = gen.parse_ini(tmp_path / MISSIONS_INI)["long_desc"]
        assert desc.startswith("a" * 8_200) and "MISSION DETAILS" in desc
        assert _warnings(caplog) == [
            _past_the_limit("vehicle_Desc_Past", SHIPS_INI, 16_385),
            _past_half("long_desc", MISSIONS_INI, len(desc) - desc.count("\\n")),
        ]
