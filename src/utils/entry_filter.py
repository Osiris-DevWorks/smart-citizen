"""Which strings the String Editor shows, and how many each filter holds.

Extracted from MainWindow so this logic can be tested independently of Qt. The
list and the full table (4.0.1) share it: a row of the list is a
``string_groups.StringGroup``, a row of the table one string.
"""

import logging
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from src.gui.string_table_model import (
    NUM_COLUMNS, STATUS_FILTER_KEYS, category_label, status_label,
)
from src.models.string_model import (
    CATEGORY_MISSIONS, StringEntry, is_favoritable_ship,
)
from src.utils.owned_items import has_bp_section
from src.utils.ship_sort_prefix import get_order
from src.utils.string_groups import lowered, search_words

logger = logging.getLogger(__name__)

ALL_CATEGORIES = "All"
STATUSES = tuple(STATUS_FILTER_KEYS)
# A row of several strings has the state that says the most.
_STATUS_RANK = {"Modified": 0, "New": 1, "Enhanced": 2, "Unmodified": 3}

# What a search looks in: the texts of the table's four text columns.
SEARCH_KEY, SEARCH_DEFAULT, SEARCH_CURRENT, SEARCH_CUSTOM = "key", "default", "current", "custom"
SEARCH_FIELDS = (SEARCH_KEY, SEARCH_DEFAULT, SEARCH_CURRENT, SEARCH_CUSTOM)


@dataclass(frozen=True)
class StringFilters:
    """What the String Editor's filters are set to.

    Attributes:
        text: The search box. A row holds every word of it, in any order, in
            the texts *fields* names.
        fields: Which of ``SEARCH_FIELDS`` are searched.
        category: The one category to show, or ``ALL_CATEGORIES``.
        statuses: The states to show.
        favorites_only: Only favourited ship/vehicle NAME rows -- i.e. a row
            must satisfy is_favoritable_ship AND carry the favorite prefix on
            its custom_value. The ship-row half was added in #329: previously
            any row whose custom_value merely started with the prefix passed,
            so a non-Ships row a user had happened to start with "*" showed up
            as a "favourite" it could never actually have been (the star
            column never rendered for it, and neither the star click nor the
            context menu would toggle it).
        bp_titles_only: Mission titles carrying the [BP] / [BP?] blueprint tag
            (#156).
        bp_descs_only: Mission descriptions with a POTENTIAL BLUEPRINTS section
            (#156). With both set a row passes if it matches EITHER (blueprint
            titles OR bodies).
        ship_vehicle_names_only: The full table's own. ONLY ship/vehicle name
            rows (vehicle_Name*, Wikelo *_VehicleName) -- every other row is
            hidden, including ship description rows and every non-Ships
            category (#329). Narrows the table to exactly the rows the
            favorite / ASOP sort-order mechanism reads.
        columns: The full table's own, the text in each column's box in column
            order. Empty strings mean "no filter for this column".
    """
    text: str = ""
    fields: frozenset = frozenset(SEARCH_FIELDS)
    category: str = ALL_CATEGORIES
    statuses: frozenset = frozenset(STATUSES)
    favorites_only: bool = False
    bp_titles_only: bool = False
    bp_descs_only: bool = False
    ship_vehicle_names_only: bool = False
    columns: tuple = ()


@dataclass
class Matches:
    """The rows to show, as indices, with how many strings are on them, and for
    each filter how many rows there would be with it, every other filter left
    as it is."""
    shown: list = field(default_factory=list)
    strings: int = 0
    categories: Counter = field(default_factory=Counter)
    statuses: Counter = field(default_factory=Counter)
    favorites: int = 0
    bp_titles: int = 0
    bp_descs: int = 0


# The filters a row can fail and still count for the others of its kind.
_CATEGORY, _STATUS, _FAVORITES, _BLUEPRINTS = "category", "status", "favorites", "blueprints"


def filter_strings(
    entries: list[StringEntry],
    default_values: dict[str, str],
    filters: StringFilters,
    favorite_prefix: str,
    bp_header: "str | None" = None,
    groups: Optional[list] = None,
) -> Matches:
    """Return the rows that pass all of *filters*, in order.

    Args:
        entries: The full list of StringEntry objects.
        default_values: Mapping of key → stock base.ini value (for the
            Default Value text).
        filters: What the filters are set to.
        favorite_prefix: The prefix that marks a row as a favourite.
        bp_header: The user's actual configured "blueprints" mission header
            (#353), e.g. AppSettings.get_mission_headers()["blueprints"].
            Without it, a renamed header is never recognized here either.
        groups: The list's rows. Without it every string is a row, as in the
            full table.
    """
    words = search_words(filters.text)
    column_tests = _column_tests(filters.columns, default_values, favorite_prefix)
    blueprints = filters.bp_titles_only or filters.bp_descs_only
    found = Matches()
    for row, (category, strings) in enumerate(_rows(entries, groups)):
        failed = None       # one filter may fail and the row still counts for the rest of its kind
        if filters.category not in (ALL_CATEGORIES, category):
            failed = _CATEGORY
        status = row_status(strings)
        if status not in filters.statuses:
            if failed:
                continue
            failed = _STATUS
        favorite = any(e.custom_value.startswith(favorite_prefix) and is_favoritable_ship(e)
                       for e in strings)
        if filters.favorites_only and not favorite:
            if failed:
                continue
            failed = _FAVORITES
        is_bp_title = is_bp_desc = False
        if category == CATEGORY_MISSIONS:
            is_bp_title, is_bp_desc = _blueprint_mission(strings, bp_header)
        if blueprints and not (filters.bp_titles_only and is_bp_title
                               or filters.bp_descs_only and is_bp_desc):
            if failed:
                continue
            failed = _BLUEPRINTS
        if filters.ship_vehicle_names_only and not any(map(is_favoritable_ship, strings)):
            continue
        if column_tests and not all(text in value(e) for value, text in column_tests
                                    for e in strings):
            continue
        if words and not _has_words(strings, words, filters.fields, default_values):
            continue
        if failed is None:
            found.shown.append(row)
            found.strings += len(strings)
        if failed in (None, _CATEGORY):
            found.categories[category] += 1
        if failed in (None, _STATUS):
            found.statuses[status] += 1
        if favorite and failed in (None, _FAVORITES):
            found.favorites += 1
        if failed in (None, _BLUEPRINTS):
            found.bp_titles += is_bp_title
            found.bp_descs += is_bp_desc
    return found


def row_status(strings) -> str:
    """The state a row of *strings* shows: the one that says the most."""
    if len(strings) == 1:
        return strings[0].status
    return min((e.status for e in strings), key=lambda s: _STATUS_RANK.get(s, 9))


def _rows(entries, groups):
    """``(category, its strings)`` for each row."""
    if groups is None:
        return ((entry.category, (entry,)) for entry in entries)
    return ((group.category, [entries[idx] for idx in group.indices()]) for group in groups)


def _has_words(strings, words, fields, default_values) -> bool:
    """Every one of *words* somewhere in the *fields* of *strings*."""
    texts = []
    for entry in strings:
        if SEARCH_KEY in fields:
            texts.append(entry.key)
        if SEARCH_CURRENT in fields:
            texts.append(entry.original_value)
        if SEARCH_DEFAULT in fields:
            default = default_values.get(entry.key, "")
            # The same text on most rows: look in it once.
            if SEARCH_CURRENT not in fields or default != entry.original_value:
                texts.append(default)
        if SEARCH_CUSTOM in fields and entry.custom_value:
            texts.append(entry.custom_value)
    text = lowered("\n".join(texts))
    return all(word in text for word in words)


def _blueprint_mission(strings, bp_header) -> tuple:
    """Whether a mission's strings have a blueprint title and a blueprint
    description (#156). [BP]/[BP?] tags live on title rows; the POTENTIAL
    BLUEPRINTS header lives on description rows. The effective value (user
    override if any, else the merged baseline that carries the enhancement) is
    what's shown, so test that.

    #354: both halves are gated to Missions entries, here and in the caller.
    The desc gate is the reported bug -- a commodity's independently-renameable
    "Blueprint Data" header can collide with the blueprints header, so
    has_bp_section matched a crafting-material summary and fabricated unownable
    items (see blueprint_meta.py's matching gate). The title gate is the same
    reasoning applied to the same question: "[BP" only means "blueprint
    mission" on a mission title, and leaving one half ungated invites the next
    reader to assume the asymmetry was load-bearing when it was an oversight.
    """
    values = [e.custom_value or e.original_value for e in strings
              if e.category == CATEGORY_MISSIONS]
    return any("[BP" in v for v in values), any(has_bp_section(v, bp_header) for v in values)


def _column_tests(column_filters, default_values, favorite_prefix) -> list:
    """``(the column's text of an entry, the text to find in it)`` for each
    column box with something in it."""
    # Validate column indices once. Stale filters (e.g. after a column layout
    # change) would cause IndexError inside the per-entry loop below; drop
    # them here and log once instead.
    valid_col_filters: list[tuple[int, str]] = []
    bad_indices: list[int] = []
    for i, t in enumerate(column_filters):
        if not t:
            continue
        if i < NUM_COLUMNS:
            valid_col_filters.append((i, t))
        else:
            bad_indices.append(i)
    if bad_indices:
        logger.warning(
            "Column filter indices out of range for %d-column table — skipped: %s",
            NUM_COLUMNS,
            bad_indices,
        )

    # Per-column value getters. Indices match the COL_* constants in
    # string_table_model. Closures over default_values / favorite_prefix —
    # safe because both are parameters, not loop variables.
    _col_getters = (
        lambda e: lowered(category_label(e.category)),
        lambda e: lowered(e.key),
        lambda e: lowered(default_values.get(e.key, "")),
        lambda e: lowered(e.original_value),
        lambda e: (
            "★"
            if is_favoritable_ship(e) and e.custom_value.startswith(favorite_prefix)
            else ""
        ),
        lambda e: (
            get_order(e.custom_value, favorite_prefix)
            if is_favoritable_ship(e) else ""
        ),
        lambda e: lowered(e.custom_value),
        lambda e: lowered(status_label(e.status)),
        # COL_OWNED (#157): the owned star isn't text-filterable from here (the
        # owned set lives on the model), so this getter just keeps the tuple
        # aligned with NUM_COLUMNS for the drift guard. Blueprint filtering is
        # covered by the dedicated BP filters (#156).
        lambda e: "",
    )
    return [(_col_getters[i], t) for i, t in valid_col_filters]
