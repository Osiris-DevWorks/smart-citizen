"""Tests for src.utils.dataforge_patcher."""
from __future__ import annotations

import errno
import json
import os
import time
from pathlib import Path

import pytest
from lxml import etree as ET

from src.utils import atomic_io
from src.utils.dataforge_patcher import (
    LocstringWorkaround,
    apply_locstring_workarounds,
    apply_patches,
    load_locstring_workarounds,
    patch_targets,
)


def _records_root(tmp_path: Path) -> Path:
    """Create the DataForge records/ layout the patcher expects."""
    root = tmp_path / "dataforge" / "raw" / "libs" / "foundry" / "records"
    root.mkdir(parents=True)
    return root


def _write_patch(patch_dir: Path, subpath: str, body: dict) -> Path:
    p = patch_dir / subpath
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(body), encoding="utf-8")
    return p


_CONTRACT_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<root>
  <Contract debugName="Hockrow_FacilityDelve_P2M4-Stanton4_Repeat">
    <paramOverrides>
      <stringParamOverrides>
        <ContractStringParam param="Title" value="@Hockrow_FacilityDelve_P2M4_Repeat_title" />
        <ContractStringParam param="Description" value="@Hockrow_FacilityDelve_P2M1_Repeat_desc" />
      </stringParamOverrides>
    </paramOverrides>
  </Contract>
  <Contract debugName="UnrelatedContract">
    <paramOverrides>
      <stringParamOverrides>
        <ContractStringParam param="Description" value="@SomeOther_desc" />
      </stringParamOverrides>
    </paramOverrides>
  </Contract>
</root>
"""


def _write_target(records: Path, subpath: str, body: str) -> Path:
    target = records / subpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    return target


_P2M4_EDIT = {
    "xpath": ".//Contract[@debugName='Hockrow_FacilityDelve_P2M4-Stanton4_Repeat']//ContractStringParam[@param='Description']",
    "attribute": "value",
    "expected": "@Hockrow_FacilityDelve_P2M1_Repeat_desc",
    "set": "@Hockrow_FacilityDelve_P2M4_Repeat_desc",
}


def test_apply_edit_rewrites_attribute(tmp_path: Path):
    records = _records_root(tmp_path)
    target = _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.edits_applied == 1
    assert report.files_rewritten == 1
    assert "@Hockrow_FacilityDelve_P2M4_Repeat_desc" in target.read_text(encoding="utf-8")
    assert "@Hockrow_FacilityDelve_P2M1_Repeat_desc" not in target.read_text(encoding="utf-8")


def test_apply_edit_is_idempotent(tmp_path: Path):
    records = _records_root(tmp_path)
    _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    first = apply_patches(patches, tmp_path / "dataforge")
    second = apply_patches(patches, tmp_path / "dataforge")

    assert first.edits_applied == 1
    # Second run: value already matches `set`; should be a clean no-op
    assert second.edits_applied == 0
    assert second.edits_idempotent == 1
    assert second.files_rewritten == 0


def test_expected_mismatch_skips_with_warning(tmp_path: Path):
    records = _records_root(tmp_path)
    target = _write_target(records, "contracts/hockrowagency.xml",
                           _CONTRACT_XML.replace("@Hockrow_FacilityDelve_P2M1_Repeat_desc",
                                                 "@UpstreamAlreadyFixed_desc"))
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.edits_applied == 0
    assert report.edits_skipped_mismatch == 1
    assert report.files_rewritten == 0
    # Target stayed as-is
    assert "@UpstreamAlreadyFixed_desc" in target.read_text(encoding="utf-8")


def test_missing_target_file_records_error(tmp_path: Path):
    _records_root(tmp_path)  # records dir exists but target file doesn't
    patches = tmp_path / "patches"
    _write_patch(patches, "missing.patch.json", {
        "target": "does/not/exist.xml",
        "edits": [_P2M4_EDIT],
    })

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.patches_seen == 1
    assert report.files_rewritten == 0
    assert any("does/not/exist.xml" in e for e in report.errors)


def test_missing_patches_dir_returns_empty_report(tmp_path: Path):
    _records_root(tmp_path)
    report = apply_patches(tmp_path / "nope", tmp_path / "dataforge")
    assert report.patches_seen == 0
    assert report.errors == []


def test_no_xpath_match_records_no_match(tmp_path: Path):
    records = _records_root(tmp_path)
    _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [{
            **_P2M4_EDIT,
            "xpath": ".//Contract[@debugName='DoesNotExist']//ContractStringParam[@param='Description']",
        }],
    })

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.edits_no_match == 1
    assert report.edits_applied == 0


def test_unrelated_elements_left_alone(tmp_path: Path):
    records = _records_root(tmp_path)
    target = _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    apply_patches(patches, tmp_path / "dataforge")

    # UnrelatedContract's Description must remain untouched
    assert "@SomeOther_desc" in target.read_text(encoding="utf-8")


def test_malformed_patch_recorded_as_error(tmp_path: Path):
    _records_root(tmp_path)
    patches = tmp_path / "patches"
    (patches).mkdir(parents=True)
    (patches / "bad.patch.json").write_text("{ not valid json", encoding="utf-8")

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.patches_seen == 1
    assert report.errors  # at least one error recorded


# ──────────────────────────────────────────────────────────────────────────────
# The rewrite is atomic: a patched XML is swapped in whole, so a run cut off
# mid-write never leaves a truncated XML that .p4k_mtime still calls fresh.
# ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.regression
def test_a_patched_file_has_the_same_bytes_as_before(tmp_path: Path):
    """The rewrite goes through atomic_writer now, and must keep the bytes
    tree.write(path) wrote, the XML declaration included. ET.tostring would
    not: it declares encoding='utf-8' where tree.write declares 'UTF-8'."""
    records = _records_root(tmp_path)
    xml = _CONTRACT_XML.replace(
        "<root>", '<root>\n  <Note text="Sebastián — Aspirum™" />'
    )
    target = _write_target(records, "contracts/hockrowagency.xml", xml)
    tree = ET.parse(str(target))
    for element in tree.getroot().findall(_P2M4_EDIT["xpath"]):
        element.set(_P2M4_EDIT["attribute"], _P2M4_EDIT["set"])
    expected = tmp_path / "expected.xml"
    tree.write(str(expected), encoding="utf-8", xml_declaration=True)
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.files_rewritten == 1
    assert target.read_bytes() == expected.read_bytes()
    assert target.read_bytes().startswith(b"<?xml version='1.0' encoding='UTF-8'?>")
    assert not list(target.parent.glob(".sc-*.tmp"))


@pytest.mark.regression
def test_a_failed_swap_keeps_the_target_xml_whole(tmp_path: Path, monkeypatch):
    records = _records_root(tmp_path)
    target = _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    old_bytes = target.read_bytes()
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    def disk_full(source, destination):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(atomic_io.os, "replace", disk_full)
    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.files_rewritten == 0
    assert len(report.errors) == 1
    assert "hockrow.patch.json" in report.errors[0]
    assert target.read_bytes() == old_bytes
    assert not list(target.parent.glob(".sc-*.tmp"))


def _leftover_temps(folder: Path) -> tuple[Path, Path]:
    """Two temps a killed run could have left in *folder*: one past the
    sweep's age and one still young enough to be another run's."""
    old = folder / ".sc-deadbeef.tmp"
    young = folder / ".sc-cafef00d.tmp"
    for temp in (old, young):
        temp.write_bytes(b"<root")
    stale = time.time() - atomic_io.STALE_TEMP_AGE_S - 60
    os.utime(old, (stale, stale))
    return old, young


@pytest.mark.regression
@pytest.mark.parametrize("already_patched", [False, True])
def test_a_temp_a_killed_run_left_beside_a_record_is_swept(tmp_path: Path, already_patched):
    """A hard kill between a rewrite's temp and its swap leaves a .sc-*.tmp
    beside the record, which nothing else finds until a re-extraction. The
    next run sweeps an old one, also when the record is already patched and
    is not rewritten (a temp too young at the run that patched it would
    otherwise stay), and leaves a young one alone (#477 review)."""
    records = _records_root(tmp_path)
    body = _CONTRACT_XML
    if already_patched:
        body = body.replace(_P2M4_EDIT["expected"], _P2M4_EDIT["set"], 1)
    target = _write_target(records, "contracts/hockrowagency.xml", body)
    old, young = _leftover_temps(target.parent)
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "contracts/hockrowagency.xml",
        "edits": [_P2M4_EDIT],
    })

    report = apply_patches(patches, tmp_path / "dataforge")

    assert report.files_rewritten == (0 if already_patched else 1)
    assert not old.exists()
    assert young.exists()


# ──────────────────────────────────────────────────────────────────────────────
# Loc-string workarounds
# ──────────────────────────────────────────────────────────────────────────────


def test_patch_targets_names_the_records_patches_change(tmp_path: Path):
    """In lower case, as the generator compares them, wherever the patch file
    is. One apply_patches could not read either changes nothing."""
    assert patch_targets(tmp_path / "missing") == frozenset()
    _write_patch(tmp_path, "a/one.patch.json", {"target": "Entities/SCItem/One.xml", "edits": []})
    _write_patch(tmp_path, "two.patch.json", {"target": "contracts/two.xml"})
    _write_patch(tmp_path, "no_target.patch.json", {"edits": []})
    _write_patch(tmp_path, "a_number.patch.json", {"target": 3})
    (tmp_path / "broken.patch.json").write_text("{", encoding="utf-8")
    (tmp_path / "a_list.patch.json").write_text("[]", encoding="utf-8")
    (tmp_path / "not_a_patch.json").write_text('{"target": "x.xml"}', encoding="utf-8")
    assert patch_targets(tmp_path) == {"entities/scitem/one.xml", "contracts/two.xml"}


def test_load_workarounds_from_patch_json(tmp_path: Path):
    patches = tmp_path / "patches"
    _write_patch(patches, "hockrow.patch.json", {
        "target": "dummy.xml",
        "edits": [_P2M4_EDIT],
        "locstring_workarounds": [
            {
                "description": "merge P2M4 onto P2M1",
                "target": "Hockrow_FacilityDelve_P2M1_Repeat_desc",
                "append_from": "Hockrow_FacilityDelve_P2M4_Repeat_desc",
                "separator": "\\n\\n<EM3>sep</EM3>\\n",
            }
        ],
    })

    ws = load_locstring_workarounds(patches)

    assert len(ws) == 1
    assert ws[0].target == "Hockrow_FacilityDelve_P2M1_Repeat_desc"
    assert ws[0].append_from == "Hockrow_FacilityDelve_P2M4_Repeat_desc"
    assert ws[0].separator == "\\n\\n<EM3>sep</EM3>\\n"
    assert ws[0].patch_source == "hockrow.patch.json"


def test_load_workarounds_skips_malformed(tmp_path: Path):
    patches = tmp_path / "patches"
    _write_patch(patches, "a.patch.json", {
        "target": "x.xml",
        "edits": [],
        "locstring_workarounds": [
            {"target": "k1", "append_from": "k2"},        # valid
            {"target": "k3"},                              # missing append_from
            {"append_from": "k4"},                         # missing target
        ],
    })

    ws = load_locstring_workarounds(patches)

    assert len(ws) == 1
    assert ws[0].target == "k1"


def test_load_workarounds_missing_dir_returns_empty(tmp_path: Path):
    assert load_locstring_workarounds(tmp_path / "nope") == []


def test_apply_workaround_appends_content():
    entries = {
        "P2M1_desc": "Energy anomaly flavor text. POTENTIAL BLUEPRINTS\\n- A\\n- B",
        "P2M4_desc": "Power usage flavor text. POTENTIAL BLUEPRINTS\\n- C\\n- D",
    }
    ws = [LocstringWorkaround(target="P2M1_desc", append_from="P2M4_desc", separator="||SEP||")]

    applied = apply_locstring_workarounds(entries, ws)

    assert applied == 1
    assert entries["P2M1_desc"].endswith("||SEP||Power usage flavor text. POTENTIAL BLUEPRINTS\\n- C\\n- D")
    # Source key is unchanged
    assert entries["P2M4_desc"] == "Power usage flavor text. POTENTIAL BLUEPRINTS\\n- C\\n- D"


def test_a_patch_with_no_edits_is_an_error(tmp_path: Path):
    records = _records_root(tmp_path)
    _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    patches = tmp_path / "patches"
    _write_patch(patches, "empty.patch.json", {"target": "contracts/hockrowagency.xml",
                                               "edits": []})
    report = apply_patches(patches, tmp_path / "dataforge")
    assert any("missing target or edits" in e for e in report.errors)


@pytest.mark.parametrize("left_out", ["xpath", "attribute", "set"])
def test_an_edit_missing_a_field_changes_nothing(tmp_path: Path, left_out):
    records = _records_root(tmp_path)
    target = _write_target(records, "contracts/hockrowagency.xml", _CONTRACT_XML)
    before = target.read_bytes()
    patches = tmp_path / "patches"
    edit = {k: v for k, v in _P2M4_EDIT.items() if k != left_out}
    _write_patch(patches, "hockrow.patch.json", {"target": "contracts/hockrowagency.xml",
                                                 "edits": [edit]})
    report = apply_patches(patches, tmp_path / "dataforge")
    assert (report.edits_no_match, report.edits_applied) == (1, 0)
    assert target.read_bytes() == before
