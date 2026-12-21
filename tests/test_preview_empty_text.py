"""The preview's "(empty)", for a string with no text, in the app's language.

It was English in every language. A language switch words a preview already
on screen again, since no load has to follow one. The window tests build a real
MainWindow (tests/gui_window.py) on a tmp data folder.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.gui.main_window import _render_preview_html
from src.gui.string_table_model import COL_CUSTOM, COL_KEY
from src.utils.i18n import set_language
from src.utils.settings import AppSettings
from tests.gui_window import build_main_window, retire_main_window

pytestmark = [pytest.mark.unit, pytest.mark.regression]

LANGUAGES = Path(__file__).resolve().parents[1] / "languages"


def test_an_empty_string_says_so_in_the_apps_language(english_ui):
    assert ">(empty)</em>" in _render_preview_html("k", "")
    set_language("german")
    shown = _render_preview_html("k", "")
    assert ">(leer)</em>" in shown and "(empty)" not in shown


def test_every_language_has_its_own_text():
    """English in ``ht``, and an AI text in ``at`` with an empty ``ht`` in every
    other language, as languages/TRANSLATIONS.md asks."""
    english = json.loads((LANGUAGES / "english" / "ui.json").read_text(encoding="utf-8"))
    assert english["strings_tab"]["preview_empty"] == {"ht": "(empty)", "at": ""}
    others = [ui for ui in sorted(LANGUAGES.glob("*/ui.json")) if ui.parent.name != "english"]
    assert len(others) == 11
    for ui in others:
        leaf = json.loads(ui.read_text(encoding="utf-8"))["strings_tab"]["preview_empty"]
        assert leaf["ht"] == "" and leaf["at"].strip() not in ("", "(empty)"), ui.parent.name


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, slot_errors, english_ui):
    win = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    monkeypatch.setattr(win, "_refresh_apply_dirty_after_reload", lambda: None)
    base = AppSettings.get_base_ini_path()
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text("k_blank=\nk_text=Some text\n", encoding="utf-8")
    AppSettings.set_source_path(AppSettings.SOURCE_GLOBAL, str(base))
    win.perform_merge_and_reload()
    try:
        yield win
        assert slot_errors == []
    finally:
        retire_main_window(win)


def _pick(window, key):
    model = window._model
    row = next(r for r in range(model.rowCount()) if model.index(r, COL_KEY).data() == key)
    window.table.setCurrentIndex(model.index(row, COL_KEY))


def _shown(window) -> list[str]:
    """The preview's lines: the key, then the text."""
    return window.preview_pane.toPlainText().splitlines()


def test_a_language_switch_words_the_preview_again(window):
    _pick(window, "k_blank")
    assert _shown(window) == ["k_blank", "(empty)"]
    set_language("german")
    window.retranslate_ui()
    assert _shown(window) == ["k_blank", "(leer)"]


def test_the_preview_still_follows_the_row_picked(window):
    _pick(window, "k_text")
    assert _shown(window) == ["k_text", "Some text"]
    _pick(window, "k_blank")
    assert _shown(window) == ["k_blank", "(empty)"]


def test_an_edit_to_the_row_picked_shows_at_once(window):
    _pick(window, "k_text")
    model = window._model
    row = window.table.currentIndex().row()
    assert model.setData(model.index(row, COL_CUSTOM), "Mine")
    assert _shown(window) == ["k_text", "Mine"]
    assert model.setData(model.index(row, COL_CUSTOM), "")
    assert _shown(window) == ["k_text", "Some text"]
