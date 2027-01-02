"""What stands in front of a favorite ship's name, without Qt.

The game's ASOP terminal lists ships by name, so a favorite goes to the top by
what its ``custom_value`` starts with. Since 5.0.0 the ASOP tab writes one
of three things there (``fronts``):

* ``MARKER``: one character, ``*`` by default. The favorites go A to Z.
* ``NUMBER``: ``01-``, ``02-`` and so on, in the player's order.
* ``SPACES``: spaces, which nobody sees. More of them come first.

Reading one back (``split_ship_name``) takes all three whatever is picked, and
the ``*01-`` that older versions wrote (#142), so nothing a player has is lost.

Why the ``-`` after a number: many ships have names that *start with digits*
(300i, 600i, 890 Jump, 85X). Without it ``300i`` was read as number 30, and a
new number chopped the digits off the real name (``*300i`` -> ``*0i``).
"""
from __future__ import annotations

import re
from functools import lru_cache

from src.utils.string_groups import lowered

MARKER, NUMBER, SPACES = "marker", "number", "spaces"
STYLES = (MARKER, NUMBER, SPACES)
# What a marker can be: every visible character that sorts before the letters, but
# no digit, or the 3 of a ship renamed to "300i Mine" would read as one.
MARKERS = tuple(mark for mark in map(chr, range(33, 65)) if not mark.isdigit())

SEPARATOR = "-"
# Two digits, or three from 100 favorites on, and the separator. There are
# fewer than 400 ships, and a name can start with a larger number ("890-Jump").
_NUMBER = r"(?:\d{2}|[0-3]\d{2})" + re.escape(SEPARATOR)


@lru_cache(maxsize=8)
def _front_re(markers: str) -> "re.Pattern":
    marked = f"|[{re.escape(markers)}](?:{_NUMBER})?" if markers else ""
    return re.compile(f" *(?:{_NUMBER}{marked})?")


def split_ship_name(custom_value: str, markers: str) -> tuple:
    """``(whether it is a favorite, what makes it one, the name)`` of a ship's
    *custom_value*. *markers* are the characters that mark one
    (``AppSettings.get_ship_markers``)."""
    end = _front_re(markers).match(custom_value).end()
    return end > 0, custom_value[:end], custom_value[end:]


def is_favorite(custom_value: str, markers: str) -> bool:
    """Whether a ship with that *custom_value* is a favorite."""
    return bool(custom_value) and _front_re(markers).match(custom_value).end() > 0


def sorts_as(text: str) -> str:
    """What the game's list goes by for a ship it shows as *text*."""
    return lowered(text)


def fronts(names: list, style: str, marker: str) -> list:
    """What to put in front of each of *names*, the favorites from the top, so
    that the game lists them in that order. With ``MARKER`` they have to be
    A to Z already, since every one gets the same.

    Spaces are as few as the order needs: names that are in order anyway share
    the same number of them, so most names hardly move to the right."""
    if style == MARKER:
        return [marker] * len(names)
    if style == NUMBER:
        digits = 3 if len(names) > 99 else 2
        return [f"{place:0{digits}d}{SEPARATOR}" for place in range(1, len(names) + 1)]
    spaces, below = [], None
    for name in map(sorts_as, reversed(names)):
        more = below is not None and name > below
        spaces.append((spaces[-1] if spaces else 1) + more)
        below = name
    return [" " * count for count in reversed(spaces)]
