"""The GUI layout tests' languages are real languages with a UI translation."""

import json
from pathlib import Path

import pytest

from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

LANGUAGES_DIR = Path(__file__).resolve().parent.parent / "languages"


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_each_layout_language_has_a_ui_translation(language):
    ui = json.loads((LANGUAGES_DIR / language / "ui.json").read_text(encoding="utf-8"))
    assert set(ui) - {"_comment"}


def test_french_is_still_the_longest_text():
    def length(path):
        return len(path.read_text(encoding="utf-8"))
    longest = max(LANGUAGES_DIR.glob("*/ui.json"), key=length)
    assert longest.parent.name in LAYOUT_LANGUAGES, (
        f"{longest.parent.name} now has the longest UI text: put it in LAYOUT_LANGUAGES")
