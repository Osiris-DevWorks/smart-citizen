"""The cockpit's icons (4.1.0), on the 24 by 24 grid of the overlay drawer's own.

Each is the path of an SVG picture, which the tablet's page draws as it is
(``ICONS``) and Qt as ``icon_path``. The other way round, ``svg_path`` gives the
page the icon of a drawer tab, so that a tab looks the same in both.
"""
from __future__ import annotations

import math
import re

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QTransform
from PyQt6.QtWidgets import QWidget

ICONS = {
    # The pages.
    "flight": "M12 3 19 20 12 16 5 20Z",
    "mining": "M12 2.5v6M8.6 4l1.2 2.4M15.4 4l-1.2 2.4M3.5 20.5 6 14.5 10.5 12l5 1.2 5 7.3Z"
              "M10.5 12l1.5 4.5-3 4M12 16.5l3.5-3.3",
    "salvage": "M12 2v4.5a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6M9.9 9.8 5 13.2l1.6 7.3 3.4-1.9"
               "M14.1 9.8l4.9 3.4-1.6 7.3-3.4-1.9",
    "foot": "M7.4 3.5c1.9 0 2.9 2 2.9 4.6 0 1.9-.6 3.4-1 4.9H5.8c-.4-1.5-1.2-3-1.2-4.9"
            " 0-2.7 1-4.6 2.8-4.6ZM5.9 15.6h3.3v1a1.65 1.65 0 0 1-3.3 0Z"
            "M16.6 6.5c1.8 0 2.8 1.9 2.8 4.6 0 1.9-.8 3.4-1.2 4.9h-3.5c-.4-1.5-1-3-1-4.9"
            " 0-2.6 1-4.6 2.9-4.6ZM14.8 18.6h3.3v1a1.65 1.65 0 0 1-3.3 0Z",
    # The controls.
    "gear": "M12 3v8M12 13a4 4 0 1 1 0 8 4 4 0 0 1 0-8Z",
    "lights": "M9 6h3a6 6 0 0 1 0 12H9ZM5 7 2 6M5 12H2M5 17l-3 1",
    "decoupled": "M9 7H7a5 5 0 0 0 0 10h2M15 7h2a5 5 0 0 1 0 10h-2",
    "cruise": "M4 7h6M4 12h15M4 17h6M14 7l5 5-5 5",
    "call": "M12 21V10M8 21h8M12 7v.5M7 11a6 6 0 0 1 0-8M17 11a6 6 0 0 0 0-8",
    "dock": "M4 5v14M20 5v14M4 12h5M20 12h-5M9 9v6M15 9v6",
    "ping": "M12 12h.5M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8Z"
            "M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17Z",
    "hail": "M4 5h16v11H11l-5 4v-4H4Z",
    "vtol": "M4 8h16M7 8v3M17 8v3M7 15v6M5 19l2 2 2-2M17 15v6M15 19l2 2 2-2",
    "wings": "M12 4v16M12 9 3 14M12 9l9 5M12 14l-5 5M12 14l5 5",
    "door": "M6 3h12v18H6ZM15 12v.5",
    "lock": "M6 11h12v9H6ZM8 11V7a4 4 0 0 1 8 0v4",
    "port": "M12 2.8 20 7.4v9.2l-8 4.6-8-4.6V7.4ZM12 8.5a1.9 1.9 0 1 1 0 3.8 1.9 1.9 0 0 1 0-3.8Z"
            "M12 12.3V16",
    "limit": "M4 18a9 9 0 1 1 16 0M12 14l4-5",
    "less": "M5 12h14",
    "more": "M5 12h14M12 5v14",
    "swap": "M4 8h13l-3-3M20 16H7l3 3",
    "module": "M7 4h10l4 6-9 11L3 10ZM3 10h18M9 10l3 11 3-11",
    "scan": "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M8 12h8",
    "eye": "M3 12c4-6 14-6 18 0-4 6-14 6-18 0ZM12 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4Z",
    "engage": "M4 6l8 6-8 6ZM12 6l8 6-8 6Z",
    # In a fight.
    "gimbals": "M7 20V5M4 8l3-3 3 3M17 20V5M14 8l3-3 3 3",
    "staggered": "M5 4v6M9.7 14v6M14.3 4v6M19 14v6",
    "precision": "M4 21 10 13.5M20 21l-6-7.5M12 7a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7ZM12 2v2",
    "fade": "M12 4.5a7.5 7.5 0 0 0 0 15M15.5 5.4l.4.2M18.4 8.2l.2.4M19.5 12v.4M18.4 15.8l-.2.4"
            "M15.5 18.6l-.4.2M12 12h.1",
    "lag": "M15.5 3.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9Z"
           "M5.5 16a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5ZM8.5 15.5 11 13",
    "single": "M12 3.5a3 3 0 1 1 0 6 3 3 0 0 1 0-6ZM6 14a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z"
              "M18 14a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z",
    # Mining and salvage.
    "narrower": "M2.5 12h7M6 8.5 9.5 12 6 15.5M21.5 12h-7M18 8.5 14.5 12l3.5 3.5",
    "wider": "M9.5 12h-7M6 8.5 2.5 12 6 15.5M14.5 12h7M18 8.5l3.5 3.5-3.5 3.5",
    "heads": "M3 12h18M8 7l-5 5 5 5M16 7l5 5-5 5",
    "left": "M20 12H4M10 6l-6 6 6 6",
    "right": "M4 12h16M14 6l6 6-6 6",
    "focus": "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z",
    "fracture": "M12 3 4.5 7.5v8L12 21l7.5-5.5v-8ZM12 3l-2 6 4 3-3.5 4L12 21",
    "disintegrate": "M4 13h7v7H4ZM15 13h1M14.5 17.5h.1M7 9h1M12 8.5h.1M17 8h1M20 12.5h.1"
                    "M14 4h.1M20 4h.1",
    "structural": "M3 7h18M3 17h18M3 17 7.5 7 12 17 16.5 7 21 17",
    # What helps a pilot.
    "gsafe": "M12 3l7.5 3v5c0 5-3.2 8.2-7.5 10-4.3-1.8-7.5-5-7.5-10V6Z"
             "M14.8 9.8a3.4 3.4 0 1 0 .6 3.2h-2.9",
    "esp": "M12 3a2.8 2.8 0 1 1 0 5.6A2.8 2.8 0 0 1 12 3ZM12 8.6V16M5 20.5c0-6 14-6 14 0Z",
    "gravity": "M12 15V4M8 8l4-4 4 4M3 20.5c5-4 13-4 18 0",
    "proximity": "M20 4v16M3 12h9M8.5 8 12.5 12l-4 4M16 8.5v7",
    "visor": "M4 9c4-3 12-3 16 0v4c-3 3-5 3-8 1-3 2-5 2-8-1ZM16 17l4 3",
    "helmet": "M5 18v-6a7 7 0 0 1 14 0v6ZM9 12h10",
    "flashlight": "M9 9h6l-1 11h-4ZM8 5h8l-1 4H9ZM12 2v.5",
    "inventory": "M5 9h14l1 11H4ZM9 9V7a3 3 0 0 1 6 0v2",
    "mobiglas": "M7 5h10v14H7ZM10 9h4M10 12h4M3 9v6M21 9v6",
    "starmap": "M4 6l5-2 6 2 5-2v14l-5 2-6-2-5 2ZM9 4v14M15 6v14",
    # The drawer's own key that picks which readings show.
    "readings": "M21.5 11.1V12.9L18.7 14 18.2 15.3 19.3 18 18 19.3 15.3 18.2 14 18.7 12.9 21.5"
                "H11.1L10 18.7 8.7 18.2 6 19.3 4.7 18 5.8 15.3 5.3 14 2.5 12.9V11.1L5.3 10"
                " 5.8 8.7 4.7 6 6 4.7 8.7 5.8 10 5.3 11.1 2.5H12.9L14 5.3 15.3 5.8 18 4.7 19.3 6"
                " 18.2 8.7 18.7 10ZM12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z",
}
# How many numbers each command of a path takes.
_TAKES = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "A": 7, "Z": 0}


class SolidPath(QPainterPath):
    """An icon that is a shape of its own, filled, and not lines. *edges* is the part
    of it whose sides ``draw_icon`` puts on whole pixels."""

    def __init__(self, path: QPainterPath, edges: QRectF):
        super().__init__(path)
        self.edges = edges


def draw_icon(painter: QPainter, icon: QPainterPath, pen: QPen) -> None:
    """*icon* in the color of *pen*: with its lines as *pen* has them, or filled.

    A filled one is moved and stretched by less than a pixel, so that its edges are
    on whole ones. Between two, one side is blurred more than the other, which
    shows on an icon of 11 pixels."""
    if not isinstance(icon, SolidPath):
        painter.setPen(pen)
        painter.drawPath(icon)
        return
    to_pixels = painter.deviceTransform()
    at = to_pixels.mapRect(icon.edges)
    wide, high = (max(1, math.floor(size + .51)) for size in (at.width(), at.height()))
    # Half a pixel always goes up, and so does a hair less: round() goes by even and odd,
    # so the same icon would be a pixel off in the next place.
    left, top = (math.floor(middle - size / 2 + .51) for middle, size in (
        (at.center().x(), wide), (at.center().y(), high)))
    on_pixels = to_pixels.inverted()[0].mapRect(QRectF(left, top, wide, high))
    place = QTransform().translate(on_pixels.x(), on_pixels.y())
    place.scale(on_pixels.width() / icon.edges.width(), on_pixels.height() / icon.edges.height())
    place.translate(-icon.edges.x(), -icon.edges.y())
    painter.fillPath(place.map(icon), pen.color())


# How much of the grid ``clear_icon`` takes with its line, and how thick that is.
CLEAR_HIGH, CLEAR_LINE = 8.9, 1.7


def clear_icon() -> QPainterPath:
    """An X, at the end of a box that it empties: as small as a small letter of the
    text beside it, not as large as the other icons."""
    path = QPainterPath()
    low = 12 - (CLEAR_HIGH - CLEAR_LINE) / 2
    high = 24 - low
    for start, end in (((low, low), (high, high)), ((high, low), (low, high))):
        path.moveTo(*start)
        path.lineTo(*end)
    return path


def draw_clear(button: QWidget, color: QColor) -> None:
    """Paint *button*, at the end of the box it is in, with the X (``clear_icon``) as high
    as a small letter of the box's text and in the exact middle of the box's height. The
    box's frame is on whole pixels, so its middle is on one or between two, and the X has
    as much room over it as under it at every scaling of the screen."""
    box = button.parentWidget()
    painter = QPainter(button)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    to_pixels = painter.deviceTransform()
    frame = to_pixels.mapRect(QRectF(box.rect().translated(-button.pos())))
    across = to_pixels.mapRect(QRectF(button.rect())).center().x()
    middle = (math.floor(frame.top() + .5) + math.floor(frame.bottom() + .5)) / 2
    painter.translate(to_pixels.inverted()[0].map(QPointF(math.floor(2 * across + .5) / 2, middle)))
    scale = QFontMetricsF(box.font()).xHeight() / CLEAR_HIGH
    painter.scale(scale, scale)
    painter.translate(-12, -12)
    painter.setPen(QPen(color, CLEAR_LINE, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawPath(clear_icon())


def icon_path(name: str) -> QPainterPath:
    """The icon *name* of ``ICONS`` for a painter."""
    return path_of(ICONS[name])


def path_of(svg: str) -> QPainterPath:
    """The path of an SVG picture for a painter."""
    path = QPainterPath()
    words = re.findall(r"[A-Za-z]|-?\d*\.?\d+", svg)
    command = "M"
    while words:
        if words[0].isalpha():
            command = words.pop(0)
        kind = command.upper()
        numbers = [float(words.pop(0)) for _ in range(_TAKES[kind])]
        here = path.currentPosition()
        # A small letter counts from where the last one ended.
        x, y = (here.x(), here.y()) if command.islower() else (0.0, 0.0)
        if kind == "M":
            path.moveTo(x + numbers[0], y + numbers[1])
            command = "l" if command.islower() else "L"     # more of them are lines
        elif kind == "L":
            path.lineTo(x + numbers[0], y + numbers[1])
        elif kind == "H":
            path.lineTo(x + numbers[0], here.y())
        elif kind == "V":
            path.lineTo(here.x(), y + numbers[0])
        elif kind == "C":
            path.cubicTo(*(number + (y if i % 2 else x) for i, number in enumerate(numbers)))
        elif kind == "A":
            _arc_to(path, numbers[0], numbers[1], bool(numbers[3]), bool(numbers[4]),
                    x + numbers[5], y + numbers[6])
        else:
            path.closeSubpath()
    return path


def _arc_to(path: QPainterPath, rx: float, ry: float, large: bool, clockwise: bool,
            x: float, y: float) -> None:
    """A part of an ellipse from where *path* is to (*x*, *y*), the way SVG names
    one: by its two ends, the *large* or the small part, and which way round."""
    here = path.currentPosition()
    # Half the way between the ends, in radii: there the ellipse is a circle.
    dx, dy = (here.x() - x) / 2 / rx, (here.y() - y) / 2 / ry
    half = math.hypot(dx, dy)
    away = math.sqrt(max(0.0, 1 / half ** 2 - 1)) * (-1 if large == clockwise else 1)
    cx, cy = away * dy, -away * dx
    start = math.degrees(math.atan2(dy - cy, dx - cx))
    turn = (math.degrees(math.atan2(-dy - cy, -dx - cx)) - start) % 360
    if not clockwise:
        turn -= 360
    middle_x, middle_y = (here.x() + x) / 2 + cx * rx, (here.y() + y) / 2 + cy * ry
    # Qt counts the other way round.
    path.arcTo(QRectF(middle_x - rx, middle_y - ry, 2 * rx, 2 * ry), -start, -turn)


def svg_path(path: QPainterPath) -> str:
    """*path* as an SVG picture's."""
    said, points = [], []
    for i in range(path.elementCount()):
        element = path.elementAt(i)
        kind = element.type
        if kind == QPainterPath.ElementType.MoveToElement:
            said.append(f"M{element.x:g} {element.y:g}")
        elif kind == QPainterPath.ElementType.LineToElement:
            said.append(f"L{element.x:g} {element.y:g}")
        else:                                   # a curve comes as three points
            points.append(f"{element.x:.5g} {element.y:.5g}")
            if len(points) == 3:
                said.append("C" + " ".join(points))
                points = []
    return "".join(said)
