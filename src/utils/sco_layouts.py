"""Detached SCO drawer tabs and their saved layouts (#631), without Qt.

A drawer tab dragged off the drawer becomes a window of its own. Which tabs
are out, and where and how big each window is, is the *detached state*: the
drawer keeps it in settings (``AppSettings.get_/set_sco_detached_tabs``) so a
restart puts the windows back. A *layout* is a named copy of that state
(``AppSettings.get_/set_sco_tab_layouts``), switched to in one click from the
drawer's Layouts tab or the Overlay tab. Both are this PC's own: the rects
are in this PC's screen coordinates, so Smart Sync never shares them and a
settings backup brings them back only when asked (#747).

Rects are ``(x, y, width, height)`` in Qt's logical desktop coordinates.
``tile_rects`` and ``column_rects`` are the two arrangements, worked out on a
screen's work area.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Optional

Rect = tuple[int, int, int, int]

# How the detached windows were last placed: the drawer's Tile or Single
# column, or by hand ("free": dragged, resized, or detached one by one).
ARRANGE_TILE = "tile"
ARRANGE_COLUMN = "column"
ARRANGE_FREE = "free"
ARRANGE_MODES = (ARRANGE_TILE, ARRANGE_COLUMN)
ARRANGEMENTS = ARRANGE_MODES + (ARRANGE_FREE,)
# A layout's name: what the player typed, trimmed, at most this long.
LAYOUT_NAME_MAX = 40
# Past any desktop there is. Qt raises on a number that is far larger, and a
# saved one would then stop every start (a backup is a file from anywhere).
LARGEST_PX = 100_000


@dataclass
class DetachedTabs:
    """Which drawer sections are out and their windows' rects, and how they
    were last arranged (an ``ARRANGEMENTS`` value) on which screen (its Qt
    name, "" for the game's screen). *full* names the windows that fill
    their screen; a rect is always the window's size outside full screen."""

    tabs: dict[str, Rect] = field(default_factory=dict)
    arrangement: str = ARRANGE_FREE
    screen: str = ""
    full: set[str] = field(default_factory=set)

    def to_dict(self) -> dict:
        data = {"tabs": {name: list(rect) for name, rect in self.tabs.items()},
                "arrangement": self.arrangement, "screen": self.screen}
        full = sorted(name for name in self.full if name in self.tabs)
        if full:
            data["full"] = full
        return data

    @staticmethod
    def from_dict(data, known: Optional[set] = None) -> "DetachedTabs":
        """Read back what ``to_dict`` wrote, skipping anything malformed and,
        when *known* is given, any section not in it (one a later version
        dropped). Never raises."""
        if not isinstance(data, dict):
            return DetachedTabs()
        tabs: dict[str, Rect] = {}
        raw_tabs = data.get("tabs")
        if isinstance(raw_tabs, dict):
            for name, rect in raw_tabs.items():
                if known is not None and name not in known:
                    continue
                parsed = _rect(rect)
                if parsed is not None:
                    tabs[str(name)] = parsed
        arrangement = data.get("arrangement")
        if arrangement not in ARRANGEMENTS:
            arrangement = ARRANGE_FREE
        screen = data.get("screen")
        raw_full = data.get("full")
        full = ({name for name in raw_full if isinstance(name, str) and name in tabs}
                if isinstance(raw_full, list) else set())
        return DetachedTabs(tabs, arrangement, screen if isinstance(screen, str) else "", full)


@dataclass
class TabLayout:
    name: str
    state: DetachedTabs


def _rect(value) -> Optional[Rect]:
    """Four whole numbers with a positive width and height, none past
    ``LARGEST_PX``, else None."""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        x, y, w, h = (int(v) for v in value)
    except (TypeError, ValueError, OverflowError):      # a backup's "Infinity" is a number too
        return None
    if w <= 0 or h <= 0 or max(abs(x), abs(y), w, h) > LARGEST_PX:
        return None
    return (x, y, w, h)


def parse_detached(raw: str, known: Optional[set] = None) -> DetachedTabs:
    """The detached state saved as JSON text; empty for nothing or junk."""
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        data = {}
    return DetachedTabs.from_dict(data, known)


def dump_detached(state: DetachedTabs) -> str:
    return json.dumps(state.to_dict())


def layout_name(text: str) -> str:
    """A layout name as saved: trimmed, inner runs of spaces made one, cut
    to ``LAYOUT_NAME_MAX``. "" means no name."""
    return " ".join(str(text or "").split())[:LAYOUT_NAME_MAX].strip()


def parse_layouts(raw: str, known: Optional[set] = None) -> list[TabLayout]:
    """The saved layouts, in the order they were saved. Malformed entries and
    a second layout under a name already read are skipped."""
    try:
        data = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        data = []
    layouts: list[TabLayout] = []
    if not isinstance(data, list):
        return layouts
    for entry in data:
        if not isinstance(entry, dict):
            continue
        name = layout_name(entry.get("name", ""))
        if not name or find_layout(layouts, name) is not None:
            continue
        layouts.append(TabLayout(name, DetachedTabs.from_dict(entry.get("state"), known)))
    return layouts


def dump_layouts(layouts: list[TabLayout]) -> str:
    return json.dumps([{"name": layout.name, "state": layout.state.to_dict()}
                       for layout in layouts])


def find_layout(layouts: list[TabLayout], name: str) -> Optional[TabLayout]:
    """The layout called *name*, matched without regard to case."""
    wanted = layout_name(name).casefold()
    return next((layout for layout in layouts if layout.name.casefold() == wanted), None)


def with_layout(layouts: list[TabLayout], layout: TabLayout) -> list[TabLayout]:
    """*layouts* with *layout* saved: in its old place when one by that name
    is there (keeping the new spelling), else at the end."""
    out = list(layouts)
    old = find_layout(out, layout.name)
    if old is None:
        out.append(layout)
    else:
        out[out.index(old)] = layout
    return out


def without_layout(layouts: list[TabLayout], name: str) -> list[TabLayout]:
    old = find_layout(layouts, name)
    return [layout for layout in layouts if layout is not old]


def renamed_layout(layouts: list[TabLayout], old_name: str, new_name: str) -> list[TabLayout]:
    """*layouts* with the one called *old_name* now called *new_name*. A
    layout already called *new_name* (another one) is replaced by it."""
    old = find_layout(layouts, old_name)
    new_name = layout_name(new_name)
    if old is None or not new_name:
        return list(layouts)
    taken = find_layout(layouts, new_name)
    out = []
    for layout in layouts:
        if layout is old:
            out.append(TabLayout(new_name, old.state))
        elif layout is not taken:
            out.append(layout)
    return out


def tile_rects(area: Rect, count: int, gap: int) -> list[Rect]:
    """*count* rects in an even grid filling *area*, *gap* apart and from its
    edges, row by row. As many columns as rows or one more, so a wide screen
    gets wide windows: 2 side by side, 3 and 4 in two rows, 5 and 6 in three
    columns."""
    if count <= 0:
        return []
    x, y, width, height = area
    columns = math.ceil(math.sqrt(count))
    rows = math.ceil(count / columns)
    cell_w = max(1, (width - gap * (columns + 1)) // columns)
    cell_h = max(1, (height - gap * (rows + 1)) // rows)
    return [(x + gap + (i % columns) * (cell_w + gap),
             y + gap + (i // columns) * (cell_h + gap),
             cell_w, cell_h) for i in range(count)]


def column_rects(area: Rect, count: int, width: int, gap: int, side: str) -> list[Rect]:
    """*count* rects stacked down one edge of *area* ("left" or "right"),
    each *width* wide (at most the area's), sharing its height, *gap* apart
    and from its edges."""
    if count <= 0:
        return []
    x, y, area_w, area_h = area
    width = max(1, min(width, area_w - 2 * gap))
    cell_h = max(1, (area_h - gap * (count + 1)) // count)
    left = x + gap if side == "left" else x + area_w - gap - width
    return [(left, y + gap + i * (cell_h + gap), width, cell_h) for i in range(count)]
