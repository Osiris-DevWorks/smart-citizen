"""4.0.1: a translated text names the app's tabs, columns and tags as the app does.

"Set it on the Config tab" helps nobody whose tab reads 設定. Until 4.0.1 many
of the app's messages and translated documents kept the English name, or an
older one, where the app shows that language's own.

Only a wrong name that is there fails here. A text that has not caught up with
a changed English one does not, since the languages are brought up to date
before a release (languages/TRANSLATIONS.md), and a human translation is left
alone, since only a human changes one.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.utils import i18n
from tests.test_turkish_activation import _leaves

pytestmark = pytest.mark.unit

LANGUAGES = Path(__file__).resolve().parent.parent / "languages"
DOCS = ("HELP.md", "ABOUT.md", "LEGAL.md", "FAQ.md")

# How each language writes "the X tab": the tab's name before or after this
# word, with a space, a hyphen, quotes or bold between them.
BEFORE, AFTER = "before", "after"
TAB_WORD = {
    "german": (BEFORE, r"Tabs?(?![a-z])"),
    "french": (AFTER, r"[Oo]nglets?"),
    "italian": (AFTER, r"[Ss]ched[ae]"),
    "spanish": (AFTER, r"[Pp]estañas?"),
    "portuguese_br": (AFTER, r"(?<!\w)[Aa]bas?"),
    "russian": (AFTER, r"[Вв]кладк\w*"),
    "turkish": (BEFORE, r"[Ss]ekme"),
    "japanese": (BEFORE, "タブ"),
    "korean": (BEFORE, "탭"),
    "chinese": (BEFORE, "标签页|选项卡"),
    "chinese_traditional": (BEFORE, "標籤頁|分頁|選項卡"),
}
BETWEEN = r"[-\s*„“”\"«»「」『』]*"


def _texts(language: str) -> dict:
    """{key: leaf} for every text in the language's ui.json."""
    return dict(_leaves(json.loads((LANGUAGES / language / "ui.json").read_text(encoding="utf-8"))))


def _renamed(language: str, *prefixes: str) -> dict:
    """{English name: the language's own} for the labels under these keys,
    without those the language shows in English."""
    own = _texts(language)
    names = {i18n._leaf_value(leaf): i18n._leaf_value(own.get(key, {}))
             for key, leaf in _texts("english").items() if key.startswith(prefixes)}
    return {name: shown for name, shown in names.items()
            if shown and shown.casefold() != name.casefold()}


def _lines(language: str, doc: str) -> list:
    """(where, line) for each line of the language's copy of a document."""
    folder = LANGUAGES.parent / "docs" if language == "english" else LANGUAGES / language
    text = (folder / doc).read_text(encoding="utf-8")
    return [(f"{doc}:{number}", line) for number, line in enumerate(text.splitlines(), 1)]


def test_every_translated_language_is_checked():
    """A new language needs its word for "tab" in TAB_WORD."""
    assert set(TAB_WORD) == {path.parent.name for path in LANGUAGES.glob("*/ui.json")} - {"english"}


@pytest.mark.parametrize("language", TAB_WORD)
def test_no_text_sends_the_user_to_a_tab_by_its_english_name(language):
    """The app's tabs and the overlay drawer's, in the app's messages and tour
    and in the documents."""
    names = _renamed(language, "tabs.", "sco.section_")
    assert "Enhancements" in names  # every language renames this one
    any_name = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    side, word = TAB_WORD[language]
    named_tab = re.compile(rf"(?<![A-Za-z])({any_name}){BETWEEN}(?:{word})" if side == BEFORE
                           else rf"(?:{word}){BETWEEN}({any_name})(?![A-Za-z])")

    texts = [(key, leaf["at"]) for key, leaf in _texts(language).items() if not leaf["ht"]]
    for doc in DOCS:
        texts += _lines(language, doc)
    wrong = [f"  {where}: {found[0]!r}, the app shows {names[found[1]]!r}"
             for where, text in texts for found in named_tab.finditer(text)]
    assert not wrong, "tabs under a name the app does not show:\n" + "\n".join(wrong)


@pytest.mark.parametrize("language", ["english", *TAB_WORD])
def test_no_text_calls_a_document_in_the_more_menu_a_tab(language):
    """FAQ and Legal were tabs until 4.0.1. About was too, but several
    languages give the overlay drawer's Info tab the same name."""
    texts = [(key, i18n._leaf_value(leaf)) for key, leaf in _texts(language).items()]
    names = [dict(texts)[f"tabs.{name}"] for name in ("faq", "legal")]
    for doc in DOCS:
        texts += _lines(language, doc)
    any_name = "|".join(map(re.escape, names))
    side, word = TAB_WORD.get(language, (BEFORE, r"[Tt]ab(?![a-z])"))
    named_tab = re.compile(rf"(?:{any_name}){BETWEEN}(?:{word})" if side == BEFORE
                           else rf"(?:{word}){BETWEEN}(?:{any_name})")
    wrong = [f"  {where}: {found[0]!r}" for where, text in texts
             for found in named_tab.finditer(text)]
    assert not wrong, "still called a tab:\n" + "\n".join(wrong)


@pytest.mark.parametrize("language", TAB_WORD)
def test_help_lists_the_string_editors_names_as_it_shows_them(language):
    """Help's lists of the columns, the statuses and the categories."""
    names = _renamed(language, "strings_tab.col_", "strings_tab.status_", "filters.category_")
    assert "Custom Value" in names  # every language renames this one
    # Also a tick box on the Enhancements tab, in English in every language,
    # and that is the one Help lists.
    names.pop("Medical Consumables", None)
    wrong = [f"  {where}: {item[1]!r}, the app shows {names[item[1]]!r}"
             for where, line in _lines(language, "HELP.md")
             if (item := re.match(r"\s*- \*\*(.+?)\*\*", line)) and item[1] in names]
    assert not wrong, "names the app does not show:\n" + "\n".join(wrong)


@pytest.mark.parametrize("language", TAB_WORD)
def test_a_tag_keeps_the_name_the_game_shows(language):
    """The tags the app puts in the game, such as [Owned], are in English in
    every language. Korean and both Chinese told players to look for their own
    word for that one. Not a link's words, nor what Help says the preview shows
    for one of the game's own codes."""
    def tags(text):
        return set() if "~mission(" in text else set(re.findall(r"\[[^\[\]]+\](?!\()", text))

    english = [(LANGUAGES.parent / "assets" / "tutorial.json").read_text(encoding="utf-8")]
    english += [i18n._leaf_value(leaf) for leaf in _texts("english").values()]
    english += [line for doc in DOCS for _where, line in _lines("english", doc)]
    known = set().union(*map(tags, english))
    assert "[Owned]" in known

    texts = [(key, leaf["at"]) for key, leaf in _texts(language).items() if not leaf["ht"]]
    for doc in DOCS:
        texts += _lines(language, doc)
    wrong = [f"  {where}: {' '.join(sorted(tags(text) - known))}"
             for where, text in texts if tags(text) - known]
    assert not wrong, "tags no game shows:\n" + "\n".join(wrong)
