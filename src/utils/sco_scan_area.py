"""Where the overlay's scan decoder looks (4.0.1), without Qt.

The scanner's number sits in the 3D cockpit, so the ship and the field of view
move it and change its size (#546), and other numbers nearby can be read as one
(#592, #650). The player can therefore put a box around the place it shows at on
their screen (the Overlay tab's Set scan area, ``src/gui/sco_scan_area.py``).

A ``ScanArea`` is that box as fractions of the screen Star Citizen is on, so it
still fits after a change of resolution, with how big the digits were when the
box was set. ``AppSettings.get_/set_sco_scan_area`` keep it as text, "" for the
usual place (``SCAN_REGION``).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace

from src.utils.sco_digit_reader import DIGIT_HEIGHT_AT_1600

# Where the scanner's signature readout usually sits, as fractions of the screen
# Star Citizen is on (x, y, w, h). Measured from 2560x1600 Drake Golem screenshots: the
# pin + number sit in a small panel under the cockpit radar screen, top
# centre. In-game checks found the area is the same across cockpits; the box is
# padded for head movement (~115 px between the two samples). The panel is
# part of the 3D cockpit, so a wider field of view draws it smaller and nearer
# the middle of the screen: at max field of view the readout sits about 0.39
# down, so the box reaches 0.45 to keep room for head movement there (#546).
SCAN_REGION = (0.38, 0.28, 0.24, 0.17)

# How big the number's digits can be against the usual ones. Each size reads
# digits from about 0.5 to 1.35 of it (``sco_digit_reader.DIGIT_SCALES``), so
# the three reach 2.5 times the usual: a narrow field of view draws the panel
# larger, and at half as big again the usual size read none of the test crops.
DIGIT_SIZES = (1.0, 1.4, 1.9)

# The room a number takes, in heights of its digits: "15,360" is about 3.6 wide.
NUMBER_WIDTH, NUMBER_HEIGHT = 4.2, 1.3

# The smallest box a number fits in with some room, and the largest, as a share
# of the whole screen: about three times the usual box. A look takes longer the
# bigger the box (19 ms for the usual one at 2560x1440, about 55 ms at this
# size), four times a second, and a bigger box holds more other numbers.
MIN_WIDTH, MIN_HEIGHT = 0.05, 0.035
MAX_SHARE = 0.12


@dataclass(frozen=True)
class ScanArea:
    """A box on the screen, as fractions of it, and the size of its digits."""

    x: float
    y: float
    width: float
    height: float
    digits: float = DIGIT_SIZES[0]

    def rect(self, screen_width: int, screen_height: int) -> tuple[int, int, int, int]:
        """The box in pixels, ``(x, y, width, height)`` from the screen's own
        top-left."""
        return (int(screen_width * self.x), int(screen_height * self.y),
                int(screen_width * self.width), int(screen_height * self.height))


DEFAULT_AREA = ScanArea(*SCAN_REGION)


def fitted(area: ScanArea) -> ScanArea:
    """*area* made usable: no smaller than a number needs, no bigger than a
    look has time for (both sides shrink alike), and wholly on the screen."""
    width = min(max(area.width, MIN_WIDTH), 1.0)
    height = min(max(area.height, MIN_HEIGHT), 1.0)
    if width * height > MAX_SHARE:
        shrink = math.sqrt(MAX_SHARE / (width * height))
        width, height = max(width * shrink, MIN_WIDTH), max(height * shrink, MIN_HEIGHT)
        # One side was already at its smallest: the other takes the rest.
        width, height = min(width, MAX_SHARE / height), min(height, MAX_SHARE / width)
    digits = area.digits if area.digits in DIGIT_SIZES else DIGIT_SIZES[0]
    return ScanArea(min(max(area.x, 0.0), 1.0 - width), min(max(area.y, 0.0), 1.0 - height),
                    width, height, digits)


def dragged(area: ScanArea, edges: frozenset, dx: float, dy: float,
            screen_shape: float = 16 / 9) -> ScanArea:
    """*area* after its *edges* ("left", "right", "top", "bottom"; none for the
    whole box) were dragged by ``(dx, dy)``, in fractions of the screen.

    A box keeps its shape. What is across from the edge or corner held stays
    where it is, and a side that is dragged takes the two beside it along,
    both alike. A corner stays as near the pointer as the shape allows, which
    depends on *screen_shape*, the screen's width over its height."""
    if not edges:
        return fitted(replace(area, x=area.x + dx, y=area.y + dy))
    across, down = edges & {"left", "right"}, edges & {"top", "bottom"}
    # How many times its size the pointer asks for, going by either side.
    by_width = 1 + (dx if "right" in edges else -dx) / area.width
    by_height = 1 + (dy if "bottom" in edges else -dy) / area.height
    if across and down:
        # The pointer's nearest point on the line the corner moves along.
        wide, tall = (area.width * screen_shape) ** 2, area.height ** 2
        times = (by_width * wide + by_height * tall) / (wide + tall)
    else:
        times = by_width if across else by_height
    # Up to the screen's edge on the sides that are held, and to its limits.
    room_across = area.x + area.width if "left" in edges else 1 - area.x if across else 1
    room_down = area.y + area.height if "top" in edges else 1 - area.y if down else 1
    most = min(room_across / area.width, room_down / area.height,
               math.sqrt(MAX_SHARE / (area.width * area.height)))
    least = max(MIN_WIDTH / area.width, MIN_HEIGHT / area.height)
    times = max(min(times, most), least)
    width, height = area.width * times, area.height * times
    return fitted(replace(
        area, width=width, height=height,
        x=area.x + (area.width - width) * (1 if "left" in edges else 0 if across else .5),
        y=area.y + (area.height - height) * (1 if "top" in edges else 0 if down else .5)))


def centred_on(x: float, y: float, like: ScanArea, digits: float) -> ScanArea:
    """A box of *like*'s size with ``(x, y)`` in its middle."""
    return fitted(replace(like, x=x - like.width / 2, y=y - like.height / 2, digits=digits))


def search_pieces(screen_width: int, screen_height: int) -> list[ScanArea]:
    """The whole screen in pieces the size of the usual box, the nearest to it
    first, for finding a number that could be anywhere. They overlap by as much
    as the biggest number takes, so one is always whole in some piece."""
    digit = DIGIT_HEIGHT_AT_1600 / 1600 * DIGIT_SIZES[-1]
    room = NUMBER_WIDTH * digit * screen_height / screen_width, NUMBER_HEIGHT * digit

    def starts(size: float, overlap: float) -> list[float]:
        steps = math.ceil((1 - size) / (size - overlap))
        return [(1 - size) * i / steps for i in range(steps + 1)]

    usual = DEFAULT_AREA
    pieces = [replace(usual, x=x, y=y) for y in starts(usual.height, room[1])
              for x in starts(usual.width, room[0])]
    # Distances as the eye sees them: a screen is wider than it is tall.
    return sorted(pieces, key=lambda piece: math.hypot(
        (piece.x - usual.x) * screen_width, (piece.y - usual.y) * screen_height))


def dump_area(area: ScanArea, default: ScanArea = DEFAULT_AREA) -> str:
    """The text ``AppSettings`` keeps, "" for the usual place (*default*)."""
    if area == default:
        return ""
    return json.dumps([round(v, 5) for v in (area.x, area.y, area.width, area.height)]
                      + [area.digits])


def parse_area(text: str, default: ScanArea = DEFAULT_AREA) -> ScanArea:
    """Read back what ``dump_area`` wrote. The usual place (*default*) for ""
    or anything that is not four numbers and a digit size. Never raises."""
    try:
        values = json.loads(text) if text else None
        x, y, width, height, digits = (float(v) for v in values)
    except (TypeError, ValueError, OverflowError):
        return default
    if not all(math.isfinite(v) for v in (x, y, width, height)) or width <= 0 or height <= 0:
        return default
    return fitted(ScanArea(x, y, width, height, digits))
