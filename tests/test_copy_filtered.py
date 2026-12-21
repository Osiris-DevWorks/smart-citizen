"""Copy Filtered gives each of its columns the table's own text.

It wrote the Current Value text under Original Value as well, so the stock text
(the table's Default Value) was never copied. A real MainWindow
(tests/gui_window.py) on a tmp data folder, with one enhanced string, so the
stock and the current text differ, and one string of the user's own.

Help said its shortcut copies the rows in key=value format, in every language.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from src.gui import main_window
from src.gui.string_table_model import COL_CURRENT, COL_CUSTOM, COL_DEFAULT, COL_KEY, COL_STATUS
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]

HEADER = ["Key", "Original Value", "Current Value", "Custom Value", "Status"]
ROOT = Path(__file__).resolve().parents[1]
HELP_FILES = [ROOT / "docs" / "HELP.md", *sorted((ROOT / "languages").glob("*/HELP.md"))]


class _Box:
    """QMessageBox stand-in: records what it is told, shows nothing."""

    said: list = []

    @staticmethod
    def information(_parent, title, text):
        _Box.said.append((title, text))

    warning = information


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, english_ui):
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(main_window, "QMessageBox", _Box)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    _Box.said.clear()
    base = AppSettings.get_base_ini_path()
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text("k_one=Stock one\nk_two=Stock two\n", encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
    enhancements = AppSettings.get_enhancements_dir()
    enhancements.mkdir(parents=True, exist_ok=True)
    (enhancements / AppSettings.ENHANCEMENTS_FILES["ship_descs"]).write_text(
        "k_one=Enhanced one\n", encoding="utf-8")
    user_ini = AppSettings.get_user_ini_path()
    user_ini.write_text("k_two=Mine\n", encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_USER, str(user_ini))
    win.perform_merge_and_reload()
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _copied(window, monkeypatch) -> list[list[str]]:
    copied = []
    monkeypatch.setattr("pyperclip.copy", copied.append)
    window.copy_filtered_btn.click()
    assert len(copied) == 1
    return [line.split("\t") for line in copied[0].split("\n")]


def test_each_column_holds_the_tables_own_text(window, monkeypatch):
    rows = _copied(window, monkeypatch)
    model = window._model
    shown = [[model.index(row, column).data()
              for column in (COL_KEY, COL_DEFAULT, COL_CURRENT, COL_CUSTOM, COL_STATUS)]
             for row in range(model.rowCount())]
    assert rows[0] == HEADER
    assert rows[1:] == shown


def test_the_stock_text_is_under_original_value(window, monkeypatch):
    rows = _copied(window, monkeypatch)
    assert ["k_one", "Stock one", "Enhanced one", "", "Enhanced"] in rows
    assert ["k_two", "Stock two", "Stock two", "Mine", "Modified"] in rows


@pytest.mark.parametrize("help_file", HELP_FILES, ids=lambda f: f.parent.name)
def test_help_says_what_the_shortcut_copies(help_file):
    """Tab-separated columns with a heading row, not key=value."""
    (line,) = [line for line in help_file.read_text(encoding="utf-8").splitlines()
               if "Shift+C**" in line or "Umschalt+C**" in line]
    assert "=" not in line


def test_every_language_has_its_help():
    assert len(HELP_FILES) == 12
    assert "tab-separated columns with a heading row" in HELP_FILES[0].read_text(encoding="utf-8")
