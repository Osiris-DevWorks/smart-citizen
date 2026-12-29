"""Which overlay settings a settings backup's settings.json carries (#658).

It carries every setting but a short list of this PC's own
(AppSettings.PROFILE_EXCLUDE_KEYS), and Smart Sync shares what it carries
less its own list. Some overlay settings are on that list on purpose: the Read
game telemetry switch (turning it on writes three lines into the game's
user.cfg, #636), the telemetry passphrase pasted on the Overlay tab (a key to
this PC's game, #636), and the detached tabs, the saved tab layouts and the
Arrange screen and mode (window places in this PC's screen coordinates,
#631), and the Tablet view switch (it opens a port on this PC, #654).
#658 found them missing from a backup, and Help's Export / Import Settings
section has named them in every language since. #747 has them in a file of
their own in the zip, all but the passphrase, and Import Settings asks before
it brings one back (tests/test_one_pc_backup.py). What this file holds to is
that none comes back without being asked for.

A new overlay setting travels in a backup by itself. One added to the list
makes the first test fail until it is added to THIS_PCS_OWN here, and to the
Help sentence in every language.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.utils import settings_profile
from src.utils.json_settings import JsonSettings
from src.utils.settings import AppSettings

pytestmark = [pytest.mark.unit, pytest.mark.regression]

REPO = Path(__file__).resolve().parent.parent

# The overlay settings no import brings back unasked.
THIS_PCS_OWN = {
    AppSettings.SCO_EARNINGS_SESSION,       # one evening's play on this PC
    AppSettings.SCO_READ_TELEMETRY,
    AppSettings.SCO_TELEMETRY_PASSPHRASE,
    AppSettings.SCO_TABLET_VIEW,
    AppSettings.SCO_GAME_CONTROLS,
    AppSettings.SCO_TABLET_CONTROLS,
    AppSettings.SCO_DETACHED_TABS,
    AppSettings.SCO_TAB_LAYOUTS,
    AppSettings.SCO_ARRANGE_SCREEN,
    AppSettings.SCO_ARRANGE_MODE,
    AppSettings.SCO_DRAWER_SCREEN,
    AppSettings.SCO_SCAN_AREA,
}


def _overlay_keys() -> set[str]:
    """Every overlay setting's key: the "sco/" names AppSettings declares,
    the on-off switches among them."""
    keys = {value for name, value in vars(AppSettings).items()
            if name.isupper() and isinstance(value, str) and value.startswith("sco/")}
    keys |= {key for key, _default in AppSettings.SCO_OPTION_SETTING.values()}
    return keys


def test_a_backup_carries_every_overlay_setting_but_this_pcs_own(tmp_path, monkeypatch):
    """Every overlay setting stored with a value of its own, then the real
    export, the zip, and the real import into an empty profile: all of them
    come back but this PC's own, which the empty profile does not have."""
    monkeypatch.setattr(AppSettings, "_backend", JsonSettings(tmp_path / "before.json"))
    keys = _overlay_keys()
    assert THIS_PCS_OWN <= keys
    assert len(keys) > len(THIS_PCS_OWN) + 20    # the switches and the rest were found
    stored = {key: f"value of {key}" for key in keys}
    for key, value in stored.items():
        AppSettings.settings().setValue(key, value)

    backup = tmp_path / "settings.zip"
    settings_profile.write_profile_zip(
        backup, settings=AppSettings.export_all_values(), overrides={},
        app_version="4.0.1", source_mode=settings_profile.SOURCE_MODE_PORTABLE)
    profile = settings_profile.read_profile_zip(backup)
    monkeypatch.setattr(AppSettings, "_backend", JsonSettings(tmp_path / "after.json"))
    AppSettings.import_values(profile.settings)

    came_back = {key for key in keys if AppSettings.settings().value(key) == stored[key]}
    assert keys - came_back == THIS_PCS_OWN
    assert not THIS_PCS_OWN & set(AppSettings.smart_sync_settings_values())


def _ui_text(language: str, path: str) -> str:
    node = json.loads((REPO / "languages" / language / "ui.json").read_text(encoding="utf-8"))
    for part in path.split("."):
        node = node[part]
    return node.get("ht") or node.get("at") if isinstance(node, dict) else node


def _help_files() -> dict[str, Path]:
    files = {"english": REPO / "docs" / "HELP.md"}
    files.update({path.parent.name: path
                  for path in sorted((REPO / "languages").glob("*/HELP.md"))})
    return files


def _export_import_section(help_file: Path) -> str:
    """The text of Help's Export / Import Settings section (## 13.)."""
    lines = help_file.read_text(encoding="utf-8").splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("## 13."))
    end = next(n for n in range(start + 1, len(lines)) if lines[n].startswith("## "))
    return "\n".join(lines[start:end])


def test_every_help_names_them_in_its_export_import_section():
    """In each language, with the switch named as that language's Overlay
    tab names it."""
    files = _help_files()
    assert len(files) == 12
    for language, help_file in files.items():
        for switch in ("overlay.read_telemetry", "overlay.tablet_view"):
            label = _ui_text(language, switch)
            assert f"**{label}**" in _export_import_section(help_file), (language, switch)
    english = _export_import_section(files["english"])
    for words in ("telemetry passphrase", "detached tab windows", "saved layouts"):
        assert words in english
