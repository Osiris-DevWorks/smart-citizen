"""How large an overlay tab is drawn for the room it has, and in how many columns.

Qt-free maths behind the Overlay tab's Scale tabs with window size when
undocked. The drawer is made for a panel 340 px wide, so a tab in a window of its
own or on a tablet left most of a bigger window empty. With the option on:

* A tab made of blocks (Ship, Player, Info) is laid out in as many columns as
  let it be drawn largest, and is then drawn that large (``best_columns``), so
  it fills the window whatever its shape.
* A tab that is a list (Crafting, Item Search, Commodity) is drawn as large as
  the window is against the one a tab gets when it is dragged off the drawer
  (``window_scale``), since there is always more of a list to show. Minerals has
  a length of its own, so its rows are fitted as blocks are.

``src/gui/sco_scale.py`` does it to the drawer's widgets, and
``assets/tablet/tablet.js`` does the same for a tablet.
"""

from __future__ import annotations

import re
from typing import Sequence

# The window a tab gets when it is dragged off the drawer: there it is drawn as
# large as in the drawer (``sco_detach.DETACHED_DEFAULT_SIZE``).
BASE_WIDTH, BASE_HEIGHT = 340, 520
# The smallest and largest a tab is drawn, against the drawer. It is drawn
# smaller than in the drawer only in a window smaller than the base one. The largest
# is what fills an 8K screen: with 4 most tabs stopped growing on a 4K one.
SMALLEST_SCALE, LARGEST_SCALE = 0.8, 12.0
# Scales go by steps, so that dragging a window's corner does not style every
# widget again for each pixel.
SCALE_STEP = 0.05
# The most columns a tab's blocks are laid in.
MOST_COLUMNS = 4

_CSS_FONT = re.compile(r"font-size:\s*([\d.]+)(px|pt)")
_CSS_LENGTH = re.compile(r"(radius:\s*)?(?<![\w.#-])(\d+(?:\.\d+)?)px")
# A pixel in points: Windows' own 96 to an inch, which Qt keeps on every screen.
_PX_IN_PT = 0.75


def stepped(scale: float, least: float = SMALLEST_SCALE) -> float:
    """*scale* down to a whole step, so what was measured to fit still does,
    and never under *least* or over ``LARGEST_SCALE``."""
    steps = int(scale / SCALE_STEP + 1e-6)
    return round(min(max(steps * SCALE_STEP, least), LARGEST_SCALE), 2)


def window_scale(width: float, height: float) -> float:
    """How large a list is drawn in a window of this size."""
    return stepped(min(width / BASE_WIDTH, height / BASE_HEIGHT))


def least_scale(width: float, height: float) -> float:
    """The least a tab made of blocks is drawn at in a window of this size: as
    in the drawer, and smaller only where the window is smaller than the base
    one. What does not fit then scrolls."""
    return min(1.0, window_scale(width, height))


def run_height(heights: Sequence[float], run: Sequence[int], gap: float) -> float:
    """How tall the blocks *run* names are, one under another."""
    return sum(heights[i] for i in run) + gap * max(len(run) - 1, 0)


def split_blocks(heights: Sequence[float], columns: int, gap: float = 0) -> list[list[int]]:
    """Blocks of these *heights*, in reading order, cut into at most *columns*
    runs so that the tallest is as short as it can be: each run's indexes. A
    search cuts over a thousand rows on every key, so it never tries every way
    to cut them."""
    whole = list(range(len(heights)))
    if columns <= 1 or len(heights) < 2:
        return [whole]

    def within(limit: float) -> tuple[list[list[int]], float]:
        """As few runs as go within *limit*, and how tall the tallest is."""
        runs, height, tallest = [[0]], heights[0], heights[0]
        for i in range(1, len(heights)):
            if height + gap + heights[i] <= limit:
                runs[-1].append(i)
                height += gap + heights[i]
            else:
                runs.append([i])
                height = heights[i]
            tallest = max(tallest, height)
        return runs, tallest

    # One block can be no shorter than it is, and all of them always go in one
    # run. In between, half of what is left goes with every look, and a cut that
    # does is held to its own tallest run, so it ends on that height exactly.
    low, high = max(heights), run_height(heights, whole, gap)
    best, _tallest = within(low)
    if len(best) <= columns:
        return best
    best = [whole]
    while high - low > 1e-6:
        runs, tallest = within((low + high) / 2)
        if len(runs) <= columns:
            best, high = runs, tallest
        else:
            low = (low + high) / 2
    return best


def best_columns(heights: Sequence[float], gap: float, column: float, between: float,
                 width: float, height: float, least: float = 1.0,
                 around: tuple[float, float] = (0, 0)) -> tuple[int, float]:
    """How many columns let blocks of these *heights* be drawn largest in a
    window *width* by *height*, and how large: ``(columns, scale)``.

    Each block's height is its own at the drawer's size, *column* wide, with
    *gap* between two in a column and *between* from one column to the next.
    *around* is what else the window holds, across and down, which grows with
    the blocks. Never smaller than *least*: where nothing fits, the blocks go
    in as many columns as the width takes at that size, and scroll.
    """
    best = (1, 0.0)
    for columns in range(1, min(MOST_COLUMNS, max(len(heights), 1)) + 1):
        across = width / (columns * column + (columns - 1) * between + around[0])
        if columns > 1 and across < least:
            break
        runs = split_blocks(heights, columns, gap)
        tallest = max(run_height(heights, run, gap) for run in runs) + around[1]
        scale = min(across, height / tallest if tallest > 0 else LARGEST_SCALE, LARGEST_SCALE)
        if scale > best[1] + 1e-6:
            best = (len(runs), scale)
    return best[0], stepped(best[1], least)


def rows_each(rows: int, columns: int) -> int:
    """How many rows the longest of *columns* takes."""
    return -(-rows // max(columns, 1))


def columns_across(width: float, column: float, between: float,
                   most: int = MOST_COLUMNS) -> int:
    """How many columns of at least *column* fit in *width*, 1 at least."""
    return max(1, min(most, int((width + between) // (column + between))))


def columns_for(rows: int, room: int, most: int) -> int:
    """How many columns a list of *rows* runs on in, with *room* for so many
    rows in each: no more than it needs, so a short list stays one."""
    return max(1, min(most, rows_each(rows, max(room, 1))))


def scaled_px(length: float, scale: float) -> int:
    """A length in whole pixels, never less than one for a line that has to
    show."""
    return max(1, round(length * scale)) if length > 0 else round(length * scale)


def scaled_css(css: str, scale: float) -> str:
    """The style sheet *css* with every length *scale* times as long. Font
    sizes become points, which Qt takes with a fraction, so text grows by every
    step and its usual size can be read back from it. A corner's radius goes
    down to a whole pixel: Qt draws a square corner for one a hair over half
    the box, which made the round lights square at some sizes."""
    if scale == 1:
        return css

    def font(match: re.Match) -> str:
        points = float(match.group(1)) * (_PX_IN_PT if match.group(2) == "px" else 1)
        return f"font-size: {points * scale:.3f}pt"

    def length(match: re.Match) -> str:
        corner, size = match.group(1), float(match.group(2))
        if corner:
            return f"{corner}{int(size * scale + 1e-6)}px"
        return f"{scaled_px(size, scale)}px"

    return _CSS_LENGTH.sub(length, _CSS_FONT.sub(font, css))
