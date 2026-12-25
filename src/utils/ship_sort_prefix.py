"""Pure helpers for ship-name sort prefixes (favorite marker + sort-order number).

Smart Citizen lets a user mark a ship as a favorite (a configurable prefix,
default ``*``) and assign it a two-digit sort-order number. Both ride in the
ship's ``custom_value`` so they prepend to the in-game display name and control
ASOP ordering: the favorite prefix comes first, then the zero-padded number, a
``-`` separator, and the name (e.g. ``*05-Avenger``). The number is zero-padded
to two digits so ASOP's lexicographic sort orders ``01 < 02 < ... < 10``
correctly (issue #142).

Why the ``-`` separator: many Star Citizen ships have names that *start with
two digits* (300i, 600i, 890 Jump, 100i, 85X, 990, 125a, ...). Without a
separator, the parser cannot tell a user-assigned sort number from a ship whose
name simply begins with digits, so ``300i`` was misread as order ``30`` and
editing that order chopped the leading digits off the real name (``*300i`` ->
``*0i``). Requiring the order token to be ``two digits + "-"`` makes the value
self-describing: a bare numeric name has no separator, so it is never read as an
order, and its digits are never stripped.

Qt-free so it can be unit-tested without a QApplication.
"""
from __future__ import annotations

import re

# Separator between the sort-order number and the rest of the name. Visible
# in-game (e.g. ``05-Avenger``); chosen so a ship name that starts with digits
# can't be mistaken for an order token.
SEPARATOR = "-"

# A sort-order token is exactly two leading digits FOLLOWED BY the separator,
# sitting after any favorite prefix. A name like "300i" or "890 Jump" has no
# separator after its leading digits, so it is correctly read as "no order".
_ORDER_RE = re.compile(r"(\d{2})" + re.escape(SEPARATOR))

# Validates/normalizes a raw order value supplied by the spin box (the number
# itself, with no separator).
_TWO_DIGITS = re.compile(r"\d{2}")

ORDER_NONE = ""


def split_ship_name(custom_value: str, favorite_prefix: str) -> tuple:
    """``(whether it is a favorite, its two-digit order or "", the name)`` of a
    ship's *custom_value*.

    Skips a leading favorite prefix first, then reads a ``NN-`` order token.
    The separator is required, so a ship whose name starts with digits (300i,
    890 Jump) has no order, and its digits stay in its name.
    """
    favorite = bool(favorite_prefix) and custom_value.startswith(favorite_prefix)
    name = custom_value[len(favorite_prefix):] if favorite else custom_value
    m = _ORDER_RE.match(name)
    if m is None:
        return favorite, ORDER_NONE, name
    return favorite, m.group(1), name[m.end():]


def _join_ship_name(
    favorite: bool, order: str, name: str, original_value: str, favorite_prefix: str,
) -> str:
    """The custom value of a ship with that star, number and name: the stock
    name when it has none of its own, and "" when nothing distinguishes the
    result from the stock value, so the row's status returns to Unmodified.
    Mirrors ``toggle_favorite``'s collapse rule.

    The favorite prefix (when present) stays first; the order number and its
    ``-`` separator sit between it and the name, so we never produce
    ``01*Avenger``.
    """
    result = (f"{favorite_prefix if favorite else ''}"
              f"{order + SEPARATOR if order else ''}{name or original_value}")
    return "" if result == original_value else result


def get_order(custom_value: str, favorite_prefix: str) -> str:
    """Return the two-digit sort-order prefix on *custom_value*, or "" (see
    ``split_ship_name``)."""
    return split_ship_name(custom_value, favorite_prefix)[1]


def set_order(
    custom_value: str,
    original_value: str,
    favorite_prefix: str,
    order: str,
) -> str:
    """Return *custom_value* with its sort-order set to *order* ("" clears it)."""
    favorite, _order, name = split_ship_name(custom_value, favorite_prefix)
    order = order or ORDER_NONE
    if order and not _TWO_DIGITS.fullmatch(order):
        # Normalize any stray input to a zero-padded two-digit string.
        order = f"{int(order):02d}"
    return _join_ship_name(favorite, order, name, original_value, favorite_prefix)


def set_ship_name(
    custom_value: str,
    original_value: str,
    favorite_prefix: str,
    name: str,
) -> str:
    """Return *custom_value* with *name* for its name ("" for the stock one),
    its star and its number kept. A star or a number in front of *name*, the
    way the game has them, is the ship's and not part of the name."""
    favorite, order, _name = split_ship_name(custom_value, favorite_prefix)
    typed_favorite, typed_order, name = split_ship_name(name, favorite_prefix)
    return _join_ship_name(favorite or typed_favorite, typed_order or order, name,
                           original_value, favorite_prefix)
