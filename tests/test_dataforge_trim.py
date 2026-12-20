"""The trim of a contract file unforge blew up (src/utils/dataforge_trim.py, #663).

unforge writes every stop a contract's list of excluded stops names in full,
so stops that exclude each other are written once for every order they can
come in: one FTL contract in Star Citizen 5.0.0 made a 4.9 GB file, which
every generation then read. The files here are laid out as unforge writes
them, with a few stops and a small limit.
"""
from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

import pytest
from lxml import etree as ET
from PyQt6.QtCore import Qt

import src.utils.dataforge_trim as trim
from src.gui.workers import EnhancementsGeneratorWorker
from src.utils.pak_extractor import DATAFORGE_RECORDS_SUBPATH
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit, pytest.mark.regression]

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate_enhancements_ini.py"
# The name EnhancementsGeneratorWorker.run loads the generator script under.
_WORKER_MODULE = "generate_enhancements_ini_worker"
_LIMIT = 20_000
_STOPS = ["Pickup_BP1", "Pickup_BP2", "Pickup_BP3", "Dropoff_BP1", "Dropoff_BP2"]


def _stop(name: str, inside: tuple, depth: int, lists: bool) -> list[str]:
    """One stop's lines as unforge writes them, its list holding every other
    stop that is not around it already. ``lists=False`` leaves the list empty,
    which is what the trim has to give."""
    pad = "  " * depth
    out = [f'{pad}<MissionProperty missionVariableName="{name}">', f"{pad}  <value>",
           f"{pad}    <MissionPropertyValue_ScopedLocation>",
           f'{pad}      <locationClassFilter value="{name}-class" />',
           f"{pad}      <otherLocationFilter>"]
    others = [s for s in _STOPS if s != name and s not in inside]
    if lists and others:
        out += [f"{pad}        <LocationCondition_NotLocations>", f"{pad}          <locations>"]
        for other in others:
            out += _stop(other, inside + (name,), depth + 6, True)
        out += [f"{pad}          </locations>", f"{pad}        </LocationCondition_NotLocations>"]
    else:
        out.append(f"{pad}        <LocationCondition_NotLocations />")
    return out + [f"{pad}      </otherLocationFilter>",
                  f"{pad}    </MissionPropertyValue_ScopedLocation>",
                  f"{pad}  </value>", f"{pad}</MissionProperty>"]


def _contract(name: str, stops: list, lists: bool) -> list[str]:
    out = [f'        <CareerContract id="{name}" debugName="{name}">', "          <paramOverrides>",
           "            <stringParamOverrides>",
           f'              <ContractStringParam param="Title" value="@{name}_title" />',
           f'              <ContractStringParam param="Description" value="@{name}_desc" />',
           "            </stringParamOverrides>", "            <propertyOverrides>"]
    for stop in stops:
        out += _stop(stop, (), 7, lists)
    return out + ["            </propertyOverrides>", "          </paramOverrides>",
                  '          <BlueprintRewards blueprintPool="pool" chance="0.5" />',
                  "        </CareerContract>"]


def _contracts(lists: bool = True, newline: str = "\r\n") -> bytes:
    """A contract generator file with the runaway contract between two plain
    ones."""
    out = ['<ContractGenerator.FTL_CareerBoard __type="ContractGenerator">', "  <generators>",
           '    <ContractGeneratorHandler_Career debugName="FTL_CareerBoard_Regional">',
           "      <contracts>"]
    for name, stops in (("Before", _STOPS[:1]), ("Runaway", _STOPS), ("After", [])):
        out += _contract(name, stops, lists and name == "Runaway")
    out += ["      </contracts>", "    </ContractGeneratorHandler_Career>", "  </generators>",
            "</ContractGenerator.FTL_CareerBoard>"]
    return newline.join(out).encode("utf-8")


def _put(records: Path, data: bytes, name: str = "ftl_careerboard.xml") -> Path:
    path = records / "contracts" / "contractgenerator" / "guild" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.fixture(autouse=True)
def _small_limit(monkeypatch):
    assert len(_contracts()) > 10 * _LIMIT > 10 * len(_contracts(lists=False))
    monkeypatch.setattr(trim, "TRIM_OVER_BYTES", _LIMIT)


class TestTheTrim:
    @pytest.mark.parametrize("newline", ["\r\n", "\n"])
    @pytest.mark.parametrize("piece", [1, 7, 33, 64, 1000, 4096, 1 << 20])
    def test_it_empties_the_lists_and_changes_nothing_else(self, tmp_path, monkeypatch,
                                                           piece, newline):
        """Whatever size the pieces are read in, so a tag or a closing line
        cut in two by one is still found."""
        path = _put(tmp_path, _contracts(newline=newline))
        monkeypatch.setattr(trim, "_PIECE_BYTES", piece)
        assert trim.trim_contracts(tmp_path) == 1
        assert path.read_bytes() == _contracts(lists=False, newline=newline)

    def test_it_says_what_it_did(self, tmp_path, caplog):
        _put(tmp_path, _contracts())
        with caplog.at_level(logging.INFO):
            trim.trim_contracts(tmp_path)
        assert _warnings(caplog) == []
        said = [r.getMessage() for r in caplog.records]
        assert len(said) == 1 and said[0].startswith("Trimmed ftl_careerboard.xml from ")
        assert f"{len(_STOPS)} lists of excluded stops emptied" in said[0]

    def test_a_second_look_finds_nothing_to_do(self, tmp_path, caplog):
        path = _put(tmp_path, _contracts())
        trim.trim_contracts(tmp_path)
        after = path.stat().st_mtime_ns
        with caplog.at_level(logging.INFO):
            assert trim.trim_contracts(tmp_path) == 0
        assert path.stat().st_mtime_ns == after and not caplog.records

    def test_a_file_under_the_limit_keeps_its_lists(self, tmp_path, monkeypatch):
        whole = _contracts()
        path = _put(tmp_path, whole)
        monkeypatch.setattr(trim, "TRIM_OVER_BYTES", len(whole))
        assert trim.trim_contracts(tmp_path) == 0
        assert path.read_bytes() == whole

    def test_only_contract_generators_are_looked_at(self, tmp_path):
        other = tmp_path / "entities" / "big.xml"
        other.parent.mkdir(parents=True)
        other.write_bytes(_contracts())
        assert trim.trim_contracts(tmp_path) == 0
        assert other.read_bytes() == _contracts()

    def test_a_cache_without_contracts_is_fine(self, tmp_path, caplog):
        with caplog.at_level(logging.INFO):
            assert trim.trim_contracts(tmp_path) == 0
        assert not caplog.records

    def test_the_limit_is_far_above_every_ordinary_contract_file(self):
        """3.2 MB is the largest other one on LIVE 5.0.0."""
        import importlib
        assert importlib.reload(trim).TRIM_OVER_BYTES >= 20 * 3_200_000


class TestAFileItCannotTrimStaysAsItIs:
    def _left_alone(self, tmp_path, caplog, data, why):
        path = _put(tmp_path, data)
        with caplog.at_level(logging.INFO):
            assert trim.trim_contracts(tmp_path) == 0
        assert path.read_bytes() == data
        assert [p.name for p in path.parent.iterdir()] == [path.name], "a temp file was left behind"
        said = _warnings(caplog)
        assert len(said) == 1 and path.name in said[0] and why in said[0]

    def test_one_that_is_big_for_another_reason(self, tmp_path, caplog):
        filler = b"\r\n".join(b'  <Reference value="%d" />' % n for n in range(4000))
        self._left_alone(tmp_path, caplog, b"<A>\r\n" + filler + b"\r\n</A>", "no smaller")

    def test_one_with_no_line_breaks_at_all(self, tmp_path, caplog, monkeypatch):
        """It never holds more than the limit and one piece in memory."""
        monkeypatch.setattr(trim, "_PIECE_BYTES", 1000)
        self._left_alone(tmp_path, caplog, b"<A>" + b"<B />" * 20_000 + b"</A>", "no smaller")

    def test_a_list_that_shares_its_line(self, tmp_path, caplog):
        data = _contracts().replace(b"  <LocationCondition_NotLocations>",
                                    b"<x /><LocationCondition_NotLocations>", 1)
        self._left_alone(tmp_path, caplog, data, "its own line")

    def test_a_list_that_is_never_closed(self, tmp_path, caplog):
        data = _contracts()
        cut = data.index(b"</LocationCondition_NotLocations>\r\n" + b"  " * 10
                         + b"</otherLocationFilter>")
        self._left_alone(tmp_path, caplog, data[:cut], "never closed")

    def test_one_that_would_not_parse_afterwards(self, tmp_path, caplog):
        self._left_alone(tmp_path, caplog, _contracts()[:-5], "would not parse")

    def test_one_windows_will_not_let_it_write(self, tmp_path, caplog, monkeypatch):
        def refused(path, mode):
            raise PermissionError(13, "Access is denied", str(path))

        monkeypatch.setattr(trim, "atomic_writer", refused)
        self._left_alone(tmp_path, caplog, _contracts(), "Access is denied")

    def test_the_others_are_still_trimmed(self, tmp_path, caplog):
        _put(tmp_path, _contracts()[:-5], "a_broken.xml")
        good = _put(tmp_path, _contracts(), "b_good.xml")
        with caplog.at_level(logging.INFO):
            assert trim.trim_contracts(tmp_path) == 1
        assert good.read_bytes() == _contracts(lists=False)

    @pytest.mark.parametrize("asked", [1, 3])
    def test_a_stop_part_way_leaves_it_whole(self, tmp_path, caplog, monkeypatch, asked):
        monkeypatch.setattr(trim, "_PIECE_BYTES", 4096)
        path = _put(tmp_path, _contracts())
        polls = []

        def stop():
            polls.append(1)
            return len(polls) >= asked

        with caplog.at_level(logging.INFO):
            assert trim.trim_contracts(tmp_path, stop) == 0
        assert len(polls) == asked and not caplog.records
        assert path.read_bytes() == _contracts()


@pytest.fixture(scope="module")
def gen_module():
    spec = importlib.util.spec_from_file_location("generate_enhancements_ini_trim_test", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_the_generator_reads_the_same_contracts_either_way(gen_module, tmp_path):
    """What makes emptying the lists safe. If a generator step ever reads
    inside them, this fails, and the trim has to keep what it needs."""
    scanned = [
        gen_module.scan_contract_generators(
            tmp_path, blueprint_pools={"pool": ["Item"]}, template_lookup={},
            roots=[ET.fromstring(_contracts(lists=lists))])
        for lists in (True, False)
    ]
    assert scanned[0] == scanned[1]
    assert {"Before_title", "Runaway_title", "After_title"} <= set(scanned[0][0])


class TestTheGeneratorWorker:
    """A cache an older version extracted still holds the file."""

    @pytest.fixture
    def cache(self, tmp_profile, monkeypatch):
        AppSettings.set_cache_dir(tmp_profile / "cache")
        leaf = AppSettings.get_dataforge_cache_leaf()
        path = _put(leaf / DATAFORGE_RECORDS_SUBPATH, _contracts())
        seen = []
        script = tmp_profile / "stand_in_generator.py"
        script.write_text("def main(base_ini, forge_dir, **kwargs):\n    pass\n", encoding="utf-8")
        real = importlib.util.spec_from_file_location
        monkeypatch.setattr(
            importlib.util, "spec_from_file_location",
            lambda name, location=None, *a, **k: real(
                name, script if name == _WORKER_MODULE else location, *a, **k))
        monkeypatch.setitem(sys.modules, _WORKER_MODULE, None)

        def apply_patches(patch_root, forge_dir, **kwargs):
            from src.utils.dataforge_patcher import PatchReport
            seen.append(path.read_bytes())
            return PatchReport()

        monkeypatch.setattr("src.utils.dataforge_patcher.apply_patches", apply_patches)
        return path, seen

    @staticmethod
    def _run(worker) -> list:
        finished = []
        worker.finished.connect(finished.append, Qt.ConnectionType.DirectConnection)
        worker.start()
        assert worker.wait(60000), "the generator worker did not finish"
        return finished

    def test_it_trims_before_anything_opens_the_file(self, cache, qapp):
        path, seen_by_the_patches = cache
        assert self._run(EnhancementsGeneratorWorker(tag_configs={})) == [True]
        assert seen_by_the_patches == [_contracts(lists=False)]
        assert path.read_bytes() == _contracts(lists=False)

    def test_a_stop_during_the_trim_ends_the_run_quietly(self, cache, qapp, monkeypatch, caplog):
        path, seen_by_the_patches = cache
        worker = EnhancementsGeneratorWorker(tag_configs={})

        def stopped_meanwhile(records_dir, should_cancel):
            worker.requestInterruption()
            assert should_cancel()
            return 0

        monkeypatch.setattr(trim, "trim_contracts", stopped_meanwhile)
        with caplog.at_level(logging.WARNING):
            assert self._run(worker) == [False]
        assert worker.stopped and seen_by_the_patches == [] and not caplog.records
        assert path.read_bytes() == _contracts()
