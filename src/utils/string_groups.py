"""The rows of the String Editor's list (4.0.1), Qt-free.

The full table has a row for every string. The list has one for each thing: a
ship, an item or a mission with its name and its description together, and a
string that belongs to nothing else on a row of its own. Every string is in
exactly one row.
"""
from __future__ import annotations

import re
from typing import Optional

from src.models.string_model import CATEGORY_MISSIONS, CATEGORY_SHIPS

# The strings a row can hold, in the order the editor offers them.
PART_NAME, PART_SHORT, PART_DESCRIPTION = "name", "short", "description"
PARTS = (PART_NAME, PART_SHORT, PART_DESCRIPTION)

# The loc-string line break: a backslash and an n, two characters that
# global.ini holds as they are and the game draws as a new line.
LINE_BREAK = "\\n"
# What the game puts something else in the place of, "~mission(Name)" or
# "~mission(Name|Address)", with the name on its own as group 1.
MISSION_TOKEN_RE = re.compile(r"~mission\(([^|)]+)(?:\|[^)]*)?\)")

_SHORT_SUFFIX = "_short"
_CATEGORY_OTHER = "Other"

# The order the categories come in. One added later comes last.
_CATEGORY_ORDER = (CATEGORY_SHIPS, "Ship Items", "Gear", CATEGORY_MISSIONS, "Commodities",
                   "Medical Consumables", "Journal", _CATEGORY_OTHER)
# Lines that characters say: a third of all strings, and seldom what a search
# is after, so they come behind the rest of Other.
_SPOKEN_PREFIXES = ("pu_", "ph_", "dlg_")

_EMPHASIS_RE = re.compile(r"</?EM\d>")
_HIGHLIGHT_RE = re.compile(r"<EM4>(.*?)</EM4>", re.DOTALL)


class StringGroup:
    """One row: its strings as indices into the entries, None where it has no
    such string. ``title`` is another row's, the title of a mission description
    that has none of its own (``_borrow_titles``), only there to be shown."""

    __slots__ = (*PARTS, "title", "category")

    def __init__(self):
        self.name: Optional[int] = None
        self.short: Optional[int] = None
        self.description: Optional[int] = None
        self.title: Optional[int] = None
        self.category = ""

    def parts(self) -> list:
        """``(part, entry index)`` for each string the row holds."""
        return [(part, idx) for part in PARTS if (idx := getattr(self, part)) is not None]

    def indices(self) -> list:
        return [idx for _part, idx in self.parts()]

    def main(self) -> int:
        """The string the row goes by: its name, or the first it has."""
        return self.parts()[0][1]


def group_strings(entries: list, sort_keys: list, title_descriptions=None) -> list:
    """The rows for *entries*, each with its ``_group_sort_key`` in *sort_keys*.

    *title_descriptions* is the generator's record of which descriptions each
    blueprint mission's title belongs to (``MISSION_BLUEPRINT_DESCS_FILE``).
    """
    rows: list = []
    by_key: dict = {}

    def place(key: str, part: str, idx: int) -> None:
        row = by_key.get(key)
        if row is None:
            row = by_key[key] = StringGroup()
            rows.append(row)
        elif getattr(row, part) is not None:
            # One more of a kind the row already has: a row of its own.
            row = StringGroup()
            rows.append(row)
        setattr(row, part, idx)

    plain = []
    for idx, (entry, (key, is_description)) in enumerate(zip(entries, sort_keys)):
        if key == entry.key.lower():
            plain.append((key, idx))        # no name or description marker in it
        elif is_description:
            place(key, PART_DESCRIPTION, idx)
        elif key.endswith(_SHORT_SUFFIX):
            place(key[:-len(_SHORT_SUFFIX)], PART_SHORT, idx)
        else:
            place(key, PART_NAME, idx)
    # A plain key is the name of what has a description beside it ("X" and
    # "X_desc"), unless a marked one ("X_title") is. Short forms go last, when
    # what they are short for has its row.
    plain.sort(key=lambda item: item[0].endswith(_SHORT_SUFFIX))
    for key, idx in plain:
        long_form = key[:-len(_SHORT_SUFFIX)] if key.endswith(_SHORT_SUFFIX) else None
        if long_form in by_key:
            place(long_form, PART_SHORT, idx)
        else:
            place(key, PART_NAME, idx)

    for row in rows:
        categories = [entries[idx].category for idx in row.indices()]
        row.category = next((c for c in categories if c != _CATEGORY_OTHER), categories[0])
    _borrow_titles(rows, entries, title_descriptions or {})
    return rows


def _borrow_titles(rows: list, entries: list, title_descriptions: dict) -> None:
    """Give each mission description on a row of its own the title it shows
    under: the one the generator recorded for it, or else the one whose key is
    the same up to ``_desc`` ("X_desc_03" under "X_title_001"). Nothing looser:
    a wrong title would be worse than none."""
    alone = [row for row in rows if row.category == CATEGORY_MISSIONS
             and row.name is None and row.short is None]
    if not alone:
        return
    titles = {entry.key.lower(): idx for idx, entry in enumerate(entries)
              if entry.category == CATEGORY_MISSIONS and "_title" in entry.key.lower()}
    recorded: dict = {}
    for title, descriptions in title_descriptions.items():
        for description in descriptions:
            recorded.setdefault(description.lower(), title.lower())
    for row in alone:
        key = entries[row.description].key.lower()
        stem, marker, ending = key.rpartition("_desc")
        candidates = [recorded.get(key)]
        if marker:
            candidates += [f"{stem}_title{ending}", f"{stem}_title_001", f"{stem}_title"]
        row.title = next((titles[c] for c in candidates if c in titles), None)


# -- the text a row shows ---------------------------------------------------------


def plain_text(value: str) -> str:
    """*value* on one line without the game's codes: no emphasis tags, a mission
    token as its name in brackets (as the preview has it), line breaks as
    spaces."""
    return marked_text(value)[0]


def marked_text(value: str) -> tuple:
    """``plain_text`` of *value*, and where the game highlights it (its EM4
    parts) as ``(start, end)`` pairs."""
    if "<" not in value:
        return _one_line(value).strip(), []
    text, marks = "", []
    for i, piece in enumerate(_HIGHLIGHT_RE.split(value)):      # odd pieces are EM4
        piece = _one_line(_EMPHASIS_RE.sub("", piece))
        if not text or text.endswith(" "):
            piece = piece.lstrip()
        if i % 2 and piece.strip():
            marks.append((len(text), len(text) + len(piece.rstrip())))
        text += piece
    return text.rstrip(), marks


def _one_line(value: str) -> str:
    if "~" in value:
        value = MISSION_TOKEN_RE.sub(r"[\1]", value)
    if LINE_BREAK in value:
        value = value.replace(LINE_BREAK, " ")
    return re.sub(r"\s+", " ", value) if "  " in value or "\t" in value or "\n" in value else value


# -- which row comes first --------------------------------------------------------


def lowered(text: str) -> str:
    """*text* in small letters, as a search compares it and a column sorts it,
    and as long as it was. The Turkish İ, I, ı and i all count as i. Python
    makes the small form of İ two characters, an i and a dot above it, which
    hid it from a search for i and put what follows in another place. It
    makes I a dotted i, while the Turkish small form of I is the dotless ı,
    which kept the two apart."""
    return text.replace("İ", "i").lower().replace("ı", "i")


def search_words(text: str) -> list:
    """What a search looks for: every word of it, in any order."""
    return lowered(text).split()


# Where a row holds the words searched for (``found_in``).
IN_NAME, IN_DESCRIPTION, ELSEWHERE = range(3)


def found_in(name: str, description: str, words: list) -> int:
    """Where a search finds *words*: all of them in *name*, all of them in that
    and *description*, or only in the key or the default text."""
    name = lowered(name)
    if all(word in name for word in words):
        return IN_NAME
    both = f"{name} {lowered(description)}"
    return IN_DESCRIPTION if all(word in both for word in words) else ELSEWHERE


def category_place(category: str) -> int:
    """Where *category* comes among the others."""
    return (_CATEGORY_ORDER.index(category) if category in _CATEGORY_ORDER
            else len(_CATEGORY_ORDER))


def best_match_key(name: str, description: str, words: list, category: str, key: str,
                   favorite: bool = False, order: str = "") -> tuple:
    """Sort key for a search, best match first: the words in the name, then in
    the description, then only in the key or the default text. Within each by
    category, favorites first in their order, and where the words are in the
    name the shortest, which has the least besides them. With no search it is
    by category, favorites first, then A to Z. *order* is what a favorite goes
    by, its name as the game shows it."""
    name, spoken = lowered(name), key.lower().startswith(_SPOKEN_PREFIXES)
    place = len(_CATEGORY_ORDER) + 1 if spoken else category_place(category)
    ship = (not favorite, order or "~")
    where = found_in(name, description, words)
    length = len(name) if words and where == IN_NAME else 0
    return (where, place, *ship, length, name)
