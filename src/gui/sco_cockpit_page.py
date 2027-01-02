"""The cockpit's pages as tabs of the overlay drawer (4.1.0), with **Enable
tablet tabs on overlay** on.

``sco_cockpit`` makes a page as a tree of parts, each with its texts. A tablet
draws that tree in its browser (``assets/tablet/cockpit.js``), and ``Canvas`` here,
all of it on one widget: a page is another one with every frame of the game's
telemetry, and has to suit the 340 px drawer as well as a window that fills a
second screen. So the sizes are those of ``assets/tablet/cockpit.css``, each times
``Look.unit``, and a part has two things to say: how tall it is in a given width,
and how it is drawn where it is put.

``CockpitPage`` is the tab: the ship and its modes on top (``Cockpit.strip``), the
page under them, to scroll where it is taller than the drawer, and the line that
says what stopped a press. Like every drawer page nothing here takes the keyboard
(#523). A press goes to the drawer's Controls tab (``sco_controls``), which sends it.
"""
from __future__ import annotations

import math
import time
from functools import lru_cache, partial
from typing import Callable, NamedTuple, Optional

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion,
    QTextLayout,
)
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QScrollArea, QScrollBar, QSizePolicy, QToolTip,
    QVBoxLayout, QWidget,
)

from src.gui.sco_cards import PC_ONLY, GearButton
from src.gui.sco_cockpit import in_a_row
from src.gui.sco_controls import CLICKS
from src.gui.sco_icons import icon_path
from src.gui.sco_scale import scale_of
from src.gui.sco_telemetry import CAUTION_COLOR, NOMINAL_COLOR, SHIELD_COLOR, WARNING_COLOR
from src.utils.i18n import tr
from src.utils.sc_telemetry import LIGHT_MAJOR, LIGHT_MINOR, LIGHT_NOMINAL, LIGHT_OFF
from src.utils.sco_scale import (
    BIG_LINE, DRAWN_STEP, KEY, LAMP, LEAST_DRAWN, LEAST_NAME, cockpit_scale, cockpit_shape,
    keys_across, name_size, scaled_css,
)

# The tablet's 16 px text is the drawer's 12.
TABLET_PX = 1.35
# What is on, low, wrong, and a shield, on a light theme: its own colours are for
# a dark one (tablet.css).
ON_LIGHT = {NOMINAL_COLOR: "#00591f", CAUTION_COLOR: "#7a4a00", WARNING_COLOR: "#a01510",
            SHIELD_COLOR: "#1257a0"}
LEFT, MIDDLE, RIGHT = (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignHCenter,
                       Qt.AlignmentFlag.AlignRight)
_WRAP = Qt.TextFlag.TextWordWrap
# What a page asks for itself: Auto switch, a key on its top line, and the gear under it,
# which picks the readings that show.
FOLLOW, READINGS = "follow", "readings"
# In a row (the drawer in landscape): how large a page's big figures are, and the gap
# between two readings, in cockpit.css's pixels, and a reading beside its name.
ROW_BIG, ROW_GAP, ROW_FACT = 42, 4, 17
# A text whose longest word is wider than its room is drawn smaller, down to this.
SMALLEST_TEXT = 0.6
# The size of the small line under a key's name, as in cockpit.css.
UNDER_TEXT = 12
# A control's choices go under its name before their words get smaller than this.
SMALLEST_CHOICE = 0.8
# How long the mouse is on its way to a key (Places), and how much of the gap round a
# key is part of its place.
SETTLE_S = 0.7
NEAR = 4
# Where a key is in its window: left, top, right and bottom.
Box = tuple[float, float, float, float]
# Chinese and Japanese have no spaces. So many letters are still one word there, and
# more of them a text that goes on to another line anywhere.
UNBROKEN = 8


def _words(text: str) -> list[str]:
    """What of *text* has to stay on one line."""
    parts = []
    for word in text.split() or [""]:
        joined = any("\u2e80" <= letter < "\uac00" for letter in word)
        parts += list(word) if joined and len(word) > UNBROKEN else [word]
    return parts


@lru_cache(maxsize=64)
def _picture(path: str, wide: int, tall: int, color: str = "") -> QPixmap:
    """The picture *path* as large as it goes in so many of a screen's own
    pixels, all of it in *color* where one is given. Made small here and not as
    it is drawn, which skips pixels."""
    picture = QPixmap(path)
    if picture.isNull():
        return picture
    picture = picture.scaled(
        max(wide, 1), max(tall, 1), Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation)
    if color:
        painter = QPainter(picture)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(picture.rect(), QColor(color))
        painter.end()
    return picture


def _draw_picture(painter: QPainter, path: str, room: QRectF,
                  across: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignHCenter,
                  color: str = "") -> float:
    """Draw *path* in *room*, in the middle of its height; how wide it came out."""
    ratio = painter.device().devicePixelRatioF()
    picture = _picture(path, round(room.width() * ratio), round(room.height() * ratio), color)
    if picture.isNull():
        return 0.0
    wide, tall = picture.width() / ratio, picture.height() / ratio
    left = room.x() if across == LEFT else room.center().x() - wide / 2
    painter.drawPixmap(QRectF(left, room.center().y() - tall / 2, wide, tall), picture,
                       QRectF(picture.rect()))
    return wide


@lru_cache(maxsize=64)
def _icon(name: str) -> QPainterPath:
    return icon_path(name)


class Look:
    """The colours, the fonts and the size a page is drawn in."""

    def __init__(self, colors, scale: float = 1.0, compact: bool = False, row: bool = False):
        self.unit = scale / TABLET_PX
        # In the drawer itself a page is for the mouse, and short of height. In landscape
        # it has all of its readings in a *row*, and no height to give away.
        self.compact, self.row = compact, row
        self._colors = colors
        self.heading_scale = (colors.heading_scale if getattr(colors, "heading_font", "")
                              else 1.0)
        self.background, self.text = QColor(colors.background), QColor(colors.text)
        self.accent, self.secondary = QColor(colors.accent), QColor(colors.secondary)
        self.light = self.background.lightnessF() > 0.55
        self.edge, self.soft, self.track = (
            self.faint(self.secondary, much)
            for much in (0.35, 0.07 * getattr(colors, "cards", 1.0), 0.22))
        self.ok, self.warn, self.bad, self.shield = (
            QColor(ON_LIGHT[color] if self.light else color)
            for color in (NOMINAL_COLOR, CAUTION_COLOR, WARNING_COLOR, SHIELD_COLOR))
        self.on_lit = QColor("#ffffff" if self.light else "#111111")
        self._fonts: dict[tuple, QFont] = {}
        # What was measured: most of a page's texts are the same in the next frame.
        self._measured: dict[tuple, tuple] = {}
        # And so are most of its panels (Sheet).
        self.kept: list[Panel] = []

    @staticmethod
    def faint(color: QColor, much: float) -> QColor:
        color = QColor(color)
        color.setAlphaF(much)
        return color

    def font(self, size: float, weight: int = 400, heading: bool = False) -> QFont:
        """The app's font, or for a *heading* the overlay theme's own, at *size*
        of cockpit.css's pixels."""
        key = (round(size * self.unit, 2), weight, heading)
        if key not in self._fonts:
            font = QFont(QGuiApplication.font())
            pixels = size * self.unit
            if heading and getattr(self._colors, "heading_font", ""):
                font.setFamily(self._colors.heading_font)
                font.setItalic(self._colors.heading_italic)
                pixels *= self.heading_scale
                weight = self._colors.heading_weight
            font.setWeight(QFont.Weight(max(1, min(1000, weight))))
            font.setPointSizeF(max(pixels * 0.75, 1.0))     # 96 pixels an inch
            self._fonts[key] = font
        return self._fonts[key]

    def big(self, size: float) -> QFont:
        """The font of the big figures, *size* of cockpit.css's pixels tall in any theme."""
        return self.font(size / self.heading_scale, 700, heading=True)

    @staticmethod
    def big_line(font: QFont) -> float:
        """How high a line of those is. A maker's font can have far taller ones of its own."""
        return font.pointSizeF() / 0.75 * BIG_LINE

    def lines(self, text: str, font: QFont, width: float) -> list[str]:
        """*text* in those as it goes on lines of *width*."""
        return self._measure(self._lines, text, font, max(width, 1))

    def write_big(self, painter: QPainter, room: QRectF, lines: list[str], font: QFont,
                  color: QColor) -> None:
        """*lines* in those in the middle of *room*'s height, each on one as it is."""
        tall = self.big_line(font)
        painter.setFont(font)
        painter.setPen(color)
        y = room.center().y() - tall * len(lines) / 2
        for line in lines:
            painter.drawText(QRectF(room.x(), y, room.width(), tall),
                             int(LEFT | Qt.AlignmentFlag.AlignVCenter
                                 | Qt.TextFlag.TextDontClip | Qt.TextFlag.TextSingleLine), line)
            y += tall

    @staticmethod
    def _lines(text: str, font: QFont, width: float) -> list[str]:
        layout, lines = QTextLayout(text, font), []
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            lines.append(text[line.textStart():line.textStart() + line.textLength()].strip())
        layout.endLayout()
        return lines or [""]

    def _measure(self, what: Callable, *of):
        """What *what* gives for *of* (a text, a font and a width). A font goes by
        which one it is, so it is kept as long as what was measured with it."""
        key = (what.__name__, *(id(part) if isinstance(part, QFont) else part for part in of))
        if key not in self._measured:
            if len(self._measured) > 5000:
                self._measured.clear()
            self._measured[key] = (what(*of), of)
        return self._measured[key][0]

    def fitted(self, text: str, font: QFont, width: float, whole: bool = False,
               least: float = SMALLEST_TEXT) -> QFont:
        """*font*, or as much smaller as the longest word of *text* needs, or the *whole*
        of it on one line, but not under *least* of it."""
        return self._measure(self._fitted, text, font, max(width, 1), whole, least)

    def sized(self, font: QFont, points: float) -> QFont:
        """*font* in another size."""
        return self._measure(self._sized, font, points)

    @staticmethod
    def _sized(font: QFont, points: float) -> QFont:
        other = QFont(font)
        other.setPointSizeF(points)
        return other

    @staticmethod
    def _fitted(text: str, font: QFont, width: float, whole: bool, least: float) -> QFont:
        words, much, fitted = [text] if whole else _words(text), 1.0, font
        for _ in range(5):                      # letters do not shrink evenly
            widest = max(QFontMetricsF(fitted).horizontalAdvance(word) for word in words)
            if widest <= width or much <= least:
                break
            much = max(least, much * width / widest * 0.99)
            fitted = QFont(font)
            fitted.setPointSizeF(font.pointSizeF() * much)
        return fitted

    def text_height(self, text: str, font: QFont, width: float) -> float:
        return self._measure(self._height, text, self.fitted(text, font, width), max(width, 1))

    @staticmethod
    def _height(text: str, font: QFont, width: float) -> float:
        room = QRectF(0, 0, width, 100_000)
        return QFontMetricsF(font).boundingRect(room, int(_WRAP), text).height()

    def text_width(self, text: str, font: QFont) -> float:
        return self._measure(self._width, text, font)

    @staticmethod
    def _width(text: str, font: QFont) -> float:
        return QFontMetricsF(font).horizontalAdvance(text)

    def write(self, painter: QPainter, room: QRectF, text: str, font: QFont, color: QColor,
              across: Qt.AlignmentFlag = LEFT) -> None:
        """*text* in the middle of *room*'s height, wrapped to its width."""
        painter.setFont(self.fitted(text, font, room.width()))
        painter.setPen(color)
        painter.drawText(room, int(across | Qt.AlignmentFlag.AlignVCenter | _WRAP), text)

    def box(self, painter: QPainter, room: QRectF, radius: float, edge: QColor,
            fill: Optional[QColor] = None, corners: str = "all") -> None:
        """A rounded box. *corners* leaves some square, for keys that are joined:
        "first", "mid" or "last"."""
        inner = room.adjusted(0.5, 0.5, -0.5, -0.5)
        left = 2 * radius if corners in ("all", "first") else 0.0
        right = 2 * radius if corners in ("all", "last") else 0.0
        path = QPainterPath(QPointF(inner.x() + left / 2, inner.y()))
        for size, x, y, start in (
                (right, inner.right() - right, inner.y(), 90),
                (right, inner.right() - right, inner.bottom() - right, 0),
                (left, inner.x(), inner.bottom() - left, -90),
                (left, inner.x(), inner.y(), 180)):
            if size:
                path.arcTo(x, y, size, size, start, -90)
            else:
                path.lineTo(x, y)
        path.closeSubpath()
        painter.setPen(QPen(edge, 1))
        painter.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class Part:
    """A part of a page: how tall it is, and how it is drawn where it is put."""

    # It takes what height is left in its panel.
    grows = False

    def __init__(self, look: Look, node: dict, side: str = "left"):
        self.look, self.node = look, node
        self.side = side                        # which side of the instruments it is in
        self.at = QRectF()

    def height(self, width: float) -> float:
        raise NotImplementedError

    def put(self, at: QRectF) -> None:
        self.at = QRectF(at)

    def paint(self, painter: QPainter, canvas) -> None:
        raise NotImplementedError

    def keys(self) -> list:
        """The keys in it."""
        return []


class _Holder(Part):
    """A part made of others."""

    kids: list[Part]

    def paint(self, painter, canvas) -> None:
        for kid in self.kids:
            kid.paint(painter, canvas)

    def keys(self) -> list:
        return [key for kid in self.kids for key in kid.keys()]

    def every(self):
        """Every part in it, and in those."""
        for kid in self.kids:
            yield kid
            if isinstance(kid, _Holder):
                yield from kid.every()


class Words(Part):
    LOOKS = {"hint": (16, 400), "plain": (16, 400), "mid": (21, 700)}

    def _font(self) -> QFont:
        return self.look.font(*self.LOOKS[self.node["look"]])

    def height(self, width):
        return self.look.text_height(self.node["text"], self._font(), width)

    def paint(self, painter, canvas):
        color = self.look.secondary if self.node["look"] == "hint" else self.look.text
        self.look.write(painter, self.at, self.node["text"], self._font(), color,
                        RIGHT if self.side == "right" else LEFT)


class Fact(Part):
    """A name, and its reading at the other end."""

    GAP = 12

    @property
    def _bold(self) -> QFont:
        """The reading's font."""
        return self.look.font(ROW_FACT if self.look.row else 20, 700)

    def least_width(self) -> float:
        """As narrow as it goes with nothing cut off: its name as small as names get here."""
        look = self.look
        return (max(look.text_width(word, look.font(16)) for word in _words(self.node["name"]))
                * LEAST_DRAWN + look.text_width(self.node["text"], self._bold) + 2
                + self.GAP * look.unit)

    def _split(self, width: float) -> tuple[float, float]:
        """How wide the name is, and the reading."""
        look, gap = self.look, self.GAP * self.look.unit
        name = look.text_width(self.node["name"], look.font(16))
        text = look.text_width(self.node["text"], self._bold) + 1
        if name + gap + text <= width:
            return width - gap - text, text
        # The name wraps before the reading does, but keeps its longest word whole
        # where the reading can wrap for it.
        words = max(look.text_width(word, look.font(16)) for word in _words(self.node["name"]))
        least = max(look.text_width(word, self._bold)
                    for word in _words(self.node["text"])) + 1
        if look.row and self.node["text"].lstrip("-")[:1].isdigit():
            least = text                        # a number and its unit stay together
        text = min(text, width * 0.75, max(least, width - gap - words - 1))
        return width - gap - text, text

    def height(self, width):
        look, (name, text) = self.look, self._split(width)
        return max(look.text_height(self.node["name"], look.font(16), name),
                   look.text_height(self.node["text"], self._bold, text))

    def paint(self, painter, canvas):
        look, at = self.look, self.at
        name, text = self._split(at.width())
        color = {"ok": look.ok, "bad": look.bad}.get(self.node["look"], look.text)
        look.write(painter, QRectF(at.x(), at.y(), name, at.height()), self.node["name"],
                   look.font(16), look.secondary)
        look.write(painter, QRectF(at.right() - text, at.y(), text, at.height()),
                   self.node["text"], self._bold, color, RIGHT)


class Gauge(Part):
    """A level: its name, a bar, and its text."""

    def _columns(self, width: float) -> tuple[float, float]:
        """How wide the name is, and the text."""
        look = self.look
        text = max(look.text_width(self.node["text"], look.font(16, 700)) + 1, 54 * look.unit)
        return width * 0.34, min(text, width * 0.4)

    def height(self, width):
        look = self.look
        return max(look.text_height(self.node["name"], look.font(16), self._columns(width)[0]),
                   look.text_height(self.node["text"], look.font(16, 700),
                                    self._columns(width)[1]))

    def paint(self, painter, canvas):
        look, at, unit = self.look, self.at, self.look.unit
        name, text = self._columns(at.width())
        look.write(painter, QRectF(at.x(), at.y(), name, at.height()), self.node["name"],
                   look.font(16), look.secondary)
        look.write(painter, QRectF(at.right() - text, at.y(), text, at.height()),
                   self.node["text"], look.font(16, 700), look.text, RIGHT)
        tall = 12 * unit
        track = QRectF(at.x() + name + 10 * unit, at.center().y() - tall / 2,
                       at.width() - name - text - 20 * unit, tall)
        if track.width() <= 0:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.track)
        painter.drawRoundedRect(track, tall / 2, tall / 2)
        filled = track.width() * self.node["level"]
        if filled > 0:
            # The same shape, cut off where the level ends.
            painter.save()
            painter.setClipRect(QRectF(track.x(), track.y(), filled, tall),
                                Qt.ClipOperation.IntersectClip)
            painter.setBrush({"warn": look.warn, "bad": look.bad}.get(self.node["look"],
                                                                      look.accent))
            painter.drawRoundedRect(QRectF(track.x(), track.y(), max(filled, tall), tall),
                                    tall / 2, tall / 2)
            painter.restore()


class Figure(Part):
    """A big figure with its unit, over what it is."""

    GAP = 6

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.big = 42.0                         # set by the sheet, which knows its width
        self.breaks = True                      # a long one, but none of the instruments'

    def _fonts(self, width: float) -> tuple[QFont, QFont, float, float, list[str]]:
        """The figure's font and its unit's, as large as the width allows, how
        wide the unit is with its gap, how tall the figure is (one drawn smaller is
        as tall as before, or its digits would move what is under it) and its lines."""
        look, text, unit = self.look, self.node["text"], self._said(width)[0]
        if not self.breaks:
            text = text.replace(" ", "\u00a0")
        small = look.font(22)
        beside = look.text_width(unit, small) + 8 * look.unit if unit else 0.0
        big = look.big(self.big)
        wide = look.text_width(text, big)
        room = max(width - beside, 1)
        if wide > room and " " in text and room < wide * 0.7:
            big = look.fitted(text, big, room)                          # it wraps
            lines = look.lines(text, big, room)
            return big, small, beside, len(lines) * look.big_line(big), lines
        tall = look.big_line(big)
        return look.fitted(text, big, room, whole=True, least=0.45), small, beside, tall, [text]

    def _said(self, width: float) -> tuple[str, str]:
        """Its unit and its name. In a row the name is beside the unit and not under the
        figure, where the three go on one line."""
        look, unit, name = self.look, self.node.get("unit", ""), self.node.get("name", "")
        if look.row and not self.breaks and name:
            both = f"{unit} {name}".strip()
            if (look.text_width(self.node["text"], look.big(self.big)) + 8 * look.unit
                    + look.text_width(both, look.font(22)) <= width):
                return both, ""
        return unit, name

    def height(self, width):
        look, name = self.look, self._said(width)[1]
        *_fonts, tall, _lines = self._fonts(width)
        return tall + (self.GAP * look.unit + look.text_height(name, look.font(16), width)
                       if name else 0)

    def paint(self, painter, canvas):
        look, at = self.look, self.at
        big, small, beside, tall, lines = self._fonts(at.width())
        unit, name = self._said(at.width())
        room = at.width() - beside
        wide = min(max(look.text_width(line, big) for line in lines) + 1, room)
        left = at.right() - wide - beside if self.side == "right" else at.x()
        look.write_big(painter, QRectF(left, at.y(), wide, tall), lines, big, look.text)
        if unit:                                # on the figure's own baseline
            painter.setFont(small)
            painter.setPen(look.secondary)
            metrics = QFontMetricsF(big)
            base = at.y() + (tall - metrics.height()) / 2 + metrics.ascent()
            painter.drawText(QPointF(left + wide + 8 * look.unit, base), unit)
        if name:
            under = tall + self.GAP * look.unit
            look.write(painter, QRectF(at.x(), at.y() + under, at.width(), at.height() - under),
                       name, look.font(16), look.secondary,
                       RIGHT if self.side == "right" else LEFT)


class Jump(Figure):
    """Where a quantum jump goes, and what the drive does at the other end: as large as the
    other figures where its panel has height to spare, and a long name smaller."""

    def _state(self, width: float) -> tuple[str, QFont, float]:
        """What the drive does, its font, in which it goes on one line, and how wide it is."""
        look, most = self.look, width * 0.45
        text = self.node["state"].replace(" ", "\u00a0")
        font = look.fitted(text, look.font(24, 700), most - 1, whole=True)
        return text, font, min(look.text_width(text, font) + 1, most)

    def _room(self, width: float) -> float:
        """How wide the name of where it goes may be."""
        beside = self._state(width)[-1] + 12 * self.look.unit if self.node["state"] else 0
        return max(width - beside, 1)

    def height(self, width):
        """The least it takes: one modest line, or as many small ones as the name needs."""
        look, small = self.look, self.look.big(LEAST_NAME)
        lines = look.lines(self.node["to"], small, self._room(width))
        return max(2, len(lines)) * look.big_line(small)

    def most(self) -> float:
        """And the most: a line of the page's figures."""
        return self.big * BIG_LINE * self.look.unit

    def _name(self, width: float, height: float) -> tuple[QFont, list[str]]:
        """The font of where it goes, as large as goes in *height*, and the name's lines."""
        look, to, room = self.look, self.node["to"], self._room(width)
        height = min(height, self.most())
        size = height / BIG_LINE / look.unit
        big = look.big(size)
        size = name_size(to, lambda text: look.text_width(text, big), room, size)
        while True:                             # letters do not shrink evenly
            size = max(int(size * 2) / 2, LEAST_NAME)       # by halves, for the fonts kept
            font = look.big(size)
            lines = look.lines(to, font, room)
            if size == LEAST_NAME or len(lines) * look.big_line(font) <= height + 0.5:
                return font, lines
            size *= 0.97

    def paint(self, painter, canvas):
        look, at = self.look, self.at
        font, lines = self._name(at.width(), at.height())
        look.write_big(painter, QRectF(at.x(), at.y(), self._room(at.width()), at.height()),
                       lines, font, look.text)
        if self.node["state"]:
            text, font, wide = self._state(at.width())
            look.write(painter, QRectF(at.right() - wide, at.y(), wide, at.height()), text, font,
                       look.secondary, RIGHT)


class Lamps(Part):
    """Small lights with a word each."""

    grows = True

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        # In one row beside something else, as tall as that is: a gun's, or the modes
        # over a page.
        self.inline = False

    def _across(self, width: float) -> int:
        look, gap = self.look, LAMP.gap * self.look.unit
        if self.inline:
            return self.node["across"] or len(self.node["lamps"])
        if self.node.get("across"):
            fitting = int((width + gap) / (LAMP.least * look.unit + gap))
            return max(1, min(self.node["across"], fitting))
        least, room = (0, 14) if look.row else (110, 20)
        least = max(least * look.unit, max(
            look.text_width(word, look.font(14, 700)) for text, _state in self.node["lamps"]
            for word in _words(text)) + room * look.unit)
        return max(1, min(len(self.node["lamps"]), int((width + gap) / (least + gap))))

    def natural_width(self) -> float:
        """Side by side, each as wide as the widest one needs."""
        look, count = self.look, len(self.node["lamps"])
        widest = max(look.text_width(text, look.font(14, 700))
                     for text, _state in self.node["lamps"])
        return count * (widest + 18 * look.unit) + LAMP.gap * look.unit * (count - 1)

    def _row(self, width: float) -> float:
        look, across = self.look, self._across(width)
        cell = (width - LAMP.gap * look.unit * (across - 1)) / across - 14 * look.unit
        text = max(look.text_height(text, look.font(14, 700), cell)
                   for text, _state in self.node["lamps"])
        least = 0 if self.inline else (30 if look.compact else LAMP.short) * look.unit
        return max(text + 6 * look.unit, least)

    def height(self, width):
        rows = -(-len(self.node["lamps"]) // self._across(width))
        return rows * self._row(width) + (rows - 1) * LAMP.gap * self.look.unit

    def grid(self) -> tuple[int, int]:
        """How many go side by side where it is, and in how many rows."""
        count, across, unit = len(self.node["lamps"]), self._across(self.at.width()), self.look.unit
        if not self.inline:
            across = keys_across(count, across, self.at.width() / unit, self.at.height() / unit,
                                 LAMP)
        return across, -(-count // across)

    def paint(self, painter, canvas):
        look, at, unit = self.look, self.at, self.look.unit
        (across, rows), gap = self.grid(), LAMP.gap * look.unit
        wide = (at.width() - gap * (across - 1)) / across
        tall = (at.height() - gap * (rows - 1)) / rows
        if not self.inline:
            tall = min(tall, LAMP.tall * unit)
        top = at.center().y() - (rows * (tall + gap) - gap) / 2
        colors = {LIGHT_OFF: (look.edge, None, look.faint(look.secondary, 0.6)),
                  LIGHT_NOMINAL: (look.ok, None, look.ok),
                  LIGHT_MINOR: (look.warn, look.warn, look.on_lit),
                  LIGHT_MAJOR: (look.bad, look.bad, look.on_lit)}
        # All in one size, as the longest word can be.
        font = min((look.fitted(text, look.font(14, 700), wide - 14 * unit)
                    for text, _state in self.node["lamps"]), key=QFont.pointSizeF)
        for i, (text, state) in enumerate(self.node["lamps"]):
            row, column = divmod(i, across)
            cell = QRectF(at.x() + column * (wide + gap), top + row * (tall + gap), wide, tall)
            edge, fill, color = colors.get(state, colors[LIGHT_OFF])
            look.box(painter, cell, 6 * unit, edge, fill)
            look.write(painter, cell.adjusted(7 * unit, 0, -7 * unit, 0), text, font, color,
                       MIDDLE)


class Gun(Part):
    """The guns of a kind: how many, their name, and whether they have power and are ready."""

    def _lamps(self) -> Lamps:
        lamps = Lamps(self.look, {"lamps": self.node["lamps"], "across": len(self.node["lamps"])})
        lamps.inline = True
        return lamps

    def _name(self, width: float) -> float:
        return width - 38 * self.look.unit - self._lamps().natural_width() - 10 * self.look.unit

    def least_width(self) -> float:
        """As wide as the longest word of its name needs."""
        look = self.look
        return max(look.text_width(word, look.font(16, 700)) for word in _words(
            self.node["name"])) + self._lamps().natural_width() + 49 * look.unit

    def height(self, width):
        look, lamps = self.look, self._lamps()
        return max(look.text_height(self.node["name"], look.font(16, 700), self._name(width)),
                   lamps.height(lamps.natural_width())) + 8 * look.unit

    def paint(self, painter, canvas):
        look, at, unit, lamps = self.look, self.at, self.look.unit, self._lamps()
        name, wide = self._name(at.width()), lamps.natural_width()
        look.write(painter, QRectF(at.x(), at.y(), 30 * unit, at.height()), self.node["number"],
                   look.font(16), look.secondary)
        look.write(painter, QRectF(at.x() + 38 * unit, at.y(), name, at.height()),
                   self.node["name"], look.font(16, 700), look.text)
        tall = lamps.height(wide)
        lamps.put(QRectF(at.right() - wide, at.center().y() - tall / 2, wide, tall))
        lamps.paint(painter, canvas)


class Tape(Part):
    """The heading on a tape that turns under a mark."""

    STEP = 5                                    # pixels a degree
    POINTS = {0: "N", 90: "E", 180: "S", 270: "W"}

    def height(self, width):
        return 62 * self.look.unit

    def paint(self, painter, canvas):
        look, at, unit = self.look, self.at, self.look.unit
        heading, middle = self.node["at"], at.center().x()
        reach = at.width() / 2 / (self.STEP * unit)
        painter.save()
        painter.setClipRect(at, Qt.ClipOperation.IntersectClip)
        for degrees in range(5 * math.ceil((heading - reach - 8) / 5),
                             int(heading + reach + 8), 5):
            x = middle + (degrees - heading) * self.STEP * unit
            # Fainter towards the ends, so that no figure is cut off there.
            shown = min(1.0, max(0.0, (at.width() / 2 - abs(x - middle)) / (at.width() * 0.14)))
            color = look.faint(look.secondary, shown)
            named = degrees % 15 == 0
            painter.fillRect(QRectF(x - unit * (1 if named else 0.5),
                                    at.y() + (22 if named else 28) * unit,
                                    unit * (2 if named else 1), (14 if named else 8) * unit), color)
            if named:
                on = degrees % 360
                look.write(painter, QRectF(x - 30 * unit, at.y(), 60 * unit, 18 * unit),
                           self.POINTS.get(on, f"{on:03d}"), look.font(14, 700), color, MIDDLE)
        painter.restore()
        mark = QPainterPath(QPointF(middle, at.y() + 37 * unit))
        mark.lineTo(middle + 6 * unit, at.y() + 44 * unit)
        mark.lineTo(middle - 6 * unit, at.y() + 44 * unit)
        mark.closeSubpath()
        painter.fillPath(mark, look.accent)
        look.write(painter, QRectF(at.x(), at.y() + 44 * unit, at.width(), 18 * unit),
                   f"{round(heading) % 360:03d}", look.font(18, 700), look.text, MIDDLE)


class Rose(Part):
    """The shields round the ship from above, bow up: an arc a face, as much of it
    lit as is left."""

    grows = True
    WIDE, TALL, UP, RING, PEN = 300, 236, 118, 84, 12
    TEXT = 122, 106                             # a percent's middle, across and down: clear of it

    def height(self, width):
        # No taller than its own shape needs in this width. In a row it takes what is left.
        return min((110 if self.look.row else 170 if self.look.compact else 190) * self.look.unit,
                   width * self.TALL / self.WIDE)

    def paint(self, painter, canvas):
        look, at, node = self.look, self.at, self.node
        size = min(at.width() / self.WIDE, at.height() / self.TALL)
        middle = QPointF(at.center().x(), at.center().y() + (self.UP - self.TALL / 2) * size)
        ring = QRectF(middle.x() - self.RING * size, middle.y() - self.RING * size,
                      2 * self.RING * size, 2 * self.RING * size)
        ship = QRectF(middle.x() - 66 * size, middle.y() - 66 * size, 132 * size, 132 * size)
        if not (node["top"] and _draw_picture(painter, node["top"], ship)) and node["total"]:
            look.write(painter, ring, node["total"], look.font(36 * size / look.unit, 700),
                       look.text, MIDDLE)
        span = 360 / len(node["faces"]) - 18
        font = look.font(17 * size / look.unit, 700)
        for level, text, low, angle in node["faces"]:
            # Qt counts from three o'clock and the other way round.
            start = 90 - (angle - span / 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for color, much in ((look.track, 1.0), (
                    {"warn": look.warn, "bad": look.bad}.get(low, look.shield), level)):
                if much > 0:
                    pen = QPen(color, self.PEN * size)
                    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                    painter.setPen(pen)
                    painter.drawArc(ring, round(start * 16), round(-span * much * 16))
            turn = math.radians(angle)
            x = middle.x() + self.TEXT[0] * size * math.sin(turn)
            y = middle.y() - self.TEXT[1] * size * math.cos(turn)
            look.write(painter, QRectF(x - 40 * size, y - 12 * size, 80 * size, 24 * size), text,
                       font, look.text, MIDDLE)


class Key(Part):
    """A game control, or one of the page's own. One in a block can have a small line
    ("under") below its name. A "disabled" one is greyed out and takes no press."""

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.corners = "all"
        self.size = 16
        self.tile = False                       # its icon over its name
        self.pad = 6                            # beside its name, in cockpit.css's pixels
        self.points = 0.0                       # the size of its name (even_out), 0 for its own
        self.icon = 0.0                         # and of its icon, where it has room to spare

    @staticmethod
    def even_out(keys: list) -> None:
        """Names that stand together are all as large as the longest can be."""
        for key in keys:
            room = key.at.width() - 2 * key.pad * key.look.unit
            key.points = key.look.fitted(key.name, key.look.font(key.size, 600), room).pointSizeF()
        least = min((key.points for key in keys), default=0.0)
        for key in keys:
            key.points = least

    @property
    def name(self) -> str:
        return self.node["name"]

    @property
    def ident(self) -> str:
        """What a mouse button that went down on it has to be let go on, to
        tell it from any other."""
        return ":".join((self.node.get("act") or self.node["control"],
                         self.node.get("choice", "")))

    @property
    def under(self) -> str:
        return self.node.get("under", "")

    @property
    def disabled(self) -> bool:
        return self.node.get("disabled", False)

    def _under_height(self, width: float) -> float:
        look = self.look
        return look.text_height(self.under, look.font(UNDER_TEXT), width) if self.under else 0.0

    def _icon_size(self) -> float:
        return (22 if self.look.compact else 26) * self.look.unit

    def height(self, width):
        look, unit = self.look, self.look.unit
        pad = (4 if look.compact else 6) * unit
        icon = self.node.get("icon")
        if not self.name:
            return self._icon_size() + 2 * pad
        text = (look.text_height(self.name, look.font(self.size, 600), width - 12 * unit)
                + self._under_height(width - 12 * unit))
        if icon and self.tile and not self.node.get("wide"):
            return text + self._icon_size() + (3 if look.compact else 5) * unit + 2 * pad
        return max(text, self._icon_size() if icon else 0) + 2 * pad

    def least_width(self) -> float:
        """As wide as its longest word needs, for a wide one with its icon beside that."""
        look, icon = self.look, 0.0
        if self.node.get("wide") and self.node.get("icon"):
            icon = self._icon_size() + 5 * look.unit
        return max(look.text_width(word, look.font(self.size, 600))
                   for word in _words(self.name)) + 14 * look.unit + icon

    def paint(self, painter, canvas):
        look, at, unit = self.look, self.at, self.look.unit
        on, held, over = self.node.get("on"), canvas.held == self.ident, canvas.over == self.ident
        quiet = on and self.node.get("quiet")   # on, but nothing of the ship's
        fill = look.track if held and not on or quiet else look.accent if on else None
        edge = look.accent if on or held or over else look.edge
        color = look.accent if quiet else look.background if on else look.text
        if self.disabled:
            fill, edge, color = look.track if on else None, look.edge, look.secondary
        look.box(painter, at, (8 if look.compact else 10) * unit, edge, fill, self.corners)
        font, icon = look.font(self.size, 600), self.node.get("icon")
        if 0 < self.points < font.pointSizeF():
            font = look.sized(font, self.points)
        room = at.adjusted(self.pad * unit, 0, -self.pad * unit, 0)
        if not icon:
            look.write(painter, room, self.name, font, color, MIDDLE)
            return
        size = max(self.icon, self._icon_size())
        gap = (3 if look.compact else 5) * unit
        if self.tile and not self.node.get("wide") and self.name:
            text, under = (look.text_height(self.name, font, room.width()),
                           self._under_height(room.width()))
            top = at.center().y() - (size + gap + text + under) / 2
            self._draw_icon(painter, icon, at.center().x() - size / 2, top, size, color)
            name = QRectF(room.x(), top + size + gap, room.width(), text)
            look.write(painter, name, self.name, font, color, MIDDLE)
            if under:
                look.write(painter, QRectF(room.x(), name.bottom(), room.width(), under),
                           self.under, look.font(UNDER_TEXT), color, MIDDLE)
            return
        text = min(look.text_width(self.name, font) + 2, room.width() - size - gap)
        left = at.center().x() - (size + (gap + text if self.name else 0)) / 2
        self._draw_icon(painter, icon, left, at.center().y() - size / 2, size, color)
        if self.name:
            look.write(painter, QRectF(left + size + gap, at.y(), text, at.height()), self.name,
                       font, color, MIDDLE)

    @staticmethod
    def _draw_icon(painter: QPainter, name: str, x: float, y: float, size: float,
                   color: QColor) -> None:
        painter.save()
        painter.translate(x, y)
        painter.scale(size / 24, size / 24)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(_icon(name))
        painter.restore()

    def keys(self):
        return [self]


class Keys(_Holder):
    """A block of keys, as many side by side as their longest word leaves room for,
    or fewer in more rows (``keys_across``)."""

    grows = True

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.kids = [Key(look, key) for key in node["keys"]]
        for key in self.kids:
            key.tile = True

    def _rows(self, width: float, height: float = 0) -> list[list[Key]]:
        """The keys in rows, a wide one by itself. With no *height* given in as
        few as go."""
        unit, gap = self.look.unit, KEY.gap * self.look.unit
        plain = [key for key in self.kids if not key.node.get("wide")]
        rows = [[key] for key in self.kids if key.node.get("wide")]
        if plain:
            least = max((80 if self.look.compact else 92) * unit,
                        max(key.least_width() for key in plain))
            fitting = max(1, int((width + gap) / (least + gap)))
            # The wide ones take as much as a row of the others.
            few = len(rows) + math.ceil(len(plain) / fitting)
            room = height - len(rows) * ((height + gap) / few)
            self._across = keys_across(len(plain), fitting, width / unit, room / unit)
            rows += [plain[i:i + self._across] for i in range(0, len(plain), self._across)]
        return rows

    def _row_height(self, rows: list, width: float) -> float:
        gap = KEY.gap * self.look.unit
        least = (42 if self.look.compact else 58) * self.look.unit
        for row in rows:
            across = 1 if row[0].node.get("wide") else self._across
            cell = (width - gap * (across - 1)) / across
            least = max(least, max(key.height(cell) for key in row))
        return least

    def height(self, width):
        rows = self._rows(width)
        return (len(rows) * self._row_height(rows, width)
                + (len(rows) - 1) * KEY.gap * self.look.unit)

    def put(self, at):
        super().put(at)
        gap, rows = KEY.gap * self.look.unit, self._rows(at.width(), at.height())
        if len(rows) * self._row_height(rows, at.width()) + gap * (len(rows) - 1) > at.height() + 1:
            rows = self._rows(at.width())
        # The rows stay together, in the middle of a tall panel.
        tall = min((at.height() - gap * (len(rows) - 1)) / len(rows),
                   max(KEY.tall * self.look.unit, self._row_height(rows, at.width())))
        top = at.center().y() - (len(rows) * (tall + gap) - gap) / 2
        for number, row in enumerate(rows):
            across = 1 if row[0].node.get("wide") else self._across
            wide = (at.width() - gap * (across - 1)) / across
            y = top + number * (tall + gap)
            for column, key in enumerate(row):
                key.put(QRectF(at.x() + column * (wide + gap), y, wide, tall))
        # What they are taller than their names need goes to their icons.
        plain = [key for key in self.kids if not key.node.get("wide")]
        spare = tall - max((key.height(key.at.width()) for key in plain), default=tall)
        for key in self.kids:
            key.icon = min(KEY.icon * self.look.unit, key._icon_size() + max(spare, 0))


class Joined(_Holder):
    """A control's choices side by side, as one."""

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.kids = [Key(look, key) for key in node["keys"]]
        for i, key in enumerate(self.kids):
            key.corners = ("all" if len(self.kids) == 1 else "first" if not i
                           else "last" if i == len(self.kids) - 1 else "mid")
            key.pad = 4

    def shrinks_to(self, width: float) -> float:
        """How large its longest word can be in *width*, 1 for as large as it is."""
        look = self.look
        widest = max(look.text_width(word, look.font(key.size, 600))
                     for key in self.kids for word in _words(key.name))
        room = width / len(self.kids) - 2 * self.kids[0].pad * look.unit
        return min(1.0, room / widest) if widest > 0 else 1.0

    def height(self, width):
        least = (36 if self.look.compact else 52) * self.look.unit
        return max(least, max(key.height(width / len(self.kids)) for key in self.kids))

    def put(self, at):
        super().put(at)
        wide = at.width() / len(self.kids)
        for i, key in enumerate(self.kids):
            key.put(QRectF(at.x() + i * wide, at.y(), wide + (1 if i < len(self.kids) - 1 else 0),
                           at.height()))
        Key.even_out(self.kids)


class Row(_Holder):
    """A control's name, and its choices beside it, or under it where they would be
    too small to read."""

    GAP = 10

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.joined = Joined(look, node)
        self.kids = [self.joined]
        # The rows it is in a stack with: their names are as wide as each other, so
        # that the choices line up, and all of them have those beside or under.
        self.several = [self]

    def _name(self, width: float) -> float:
        look = self.look
        widest = max(look.text_width(row.node["name"], look.font(16)) for row in self.several)
        return min(widest + 1, width * 0.45)

    def _under(self, width: float) -> bool:
        beside = width - self._name(width) - self.GAP * self.look.unit
        return min(row.joined.shrinks_to(beside) for row in self.several) < SMALLEST_CHOICE

    def _name_height(self, width: float) -> float:
        return self.look.text_height(self.node["name"], self.look.font(16), width)

    def height(self, width):
        look = self.look
        if self._under(width):
            return self._name_height(width) + 4 * look.unit + self.joined.height(width)
        name = self._name(width)
        return max(self.joined.height(width - name - self.GAP * look.unit),
                   self._name_height(name))

    def put(self, at):
        super().put(at)
        if self._under(at.width()):
            tall = self.joined.height(at.width())
            self.joined.put(QRectF(at.x(), at.bottom() - tall, at.width(), tall))
            return
        left = self._name(at.width()) + self.GAP * self.look.unit
        tall = self.joined.height(at.width() - left)
        self.joined.put(QRectF(at.x() + left, at.center().y() - tall / 2, at.width() - left, tall))

    def paint(self, painter, canvas):
        look, at = self.look, self.at
        room = (QRectF(at.x(), at.y(), at.width(), self._name_height(at.width()))
                if self._under(at.width())
                else QRectF(at.x(), at.y(), self._name(at.width()), at.height()))
        look.write(painter, room, self.node["name"], look.font(16), look.secondary)
        super().paint(painter, canvas)


class Stack(_Holder):
    """Parts one under another, spread over the height there is."""

    grows = True

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.kids = [make(look, kid, side) for kid in node["kids"]]
        rows = [kid for kid in self.kids if isinstance(kid, Row)]
        for row in rows:
            row.several = rows

    def _gap(self) -> float:
        return (ROW_GAP if self.look.row else 8 if self.look.compact else 12) * self.look.unit

    def height(self, width):
        return sum(kid.height(width) for kid in self.kids) + self._gap() * (len(self.kids) - 1)

    def put(self, at):
        super().put(at)
        heights = [kid.height(at.width()) for kid in self.kids]
        left = max(at.height() - sum(heights) - self._gap() * (len(self.kids) - 1), 0)
        for i, kid in enumerate(self.kids):
            if isinstance(kid, Jump):           # what is left is its first
                more = min(left, max(kid.most() - heights[i], 0))
                heights[i] += more
                left -= more
        each = left / (len(self.kids) + 1)
        y = at.y() + each
        for kid, tall in zip(self.kids, heights):
            kid.put(QRectF(at.x(), y, at.width(), tall))
            y += tall + self._gap() + each


class Column(Stack):
    """One side of the instruments: its parts in the middle of the height, or for
    the ship's own side with the shields as tall as there is room for."""

    def __init__(self, look, parts: list, side: str):
        super().__init__(look, {"kids": parts}, side)

    def _gap(self) -> float:
        return (ROW_GAP if self.look.row else 8 if self.look.compact else 14) * self.look.unit

    def put(self, at):
        self.at = QRectF(at)
        heights = [kid.height(at.width()) for kid in self.kids]
        left = max(at.height() - sum(heights) - self._gap() * (len(self.kids) - 1), 0)
        roses = [i for i, kid in enumerate(self.kids) if isinstance(kid, Rose)]
        for i in roses:
            heights[i] += left / len(roses)
        y = at.y() + (0 if roses else left / 2)
        for kid, tall in zip(self.kids, heights):
            kid.put(QRectF(at.x(), y, at.width(), tall))
            y += tall + self._gap()


class Instruments(_Holder):
    """Three columns of readings with the ship in the middle, or on a narrow page
    the ship on top and the two others under it."""

    grows = True

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.narrow = False                     # set by the sheet
        self.kids = [Column(look, parts, name) for name, parts in
                     zip(("left", "middle", "right"), node["sides"]) if parts]
        for figure in (kid for column in self.kids for kid in column.kids):
            if isinstance(figure, Figure):
                figure.breaks = False           # "85 %" did, before its sign

    def _split(self) -> tuple[Optional[Column], list[Column]]:
        """The ship's column on a line of its own, and the others."""
        middle = next((kid for kid in self.kids if kid.side == "middle"), None)
        if not self.narrow or middle is None or len(self.kids) == 1:
            return None, self.kids
        return middle, [kid for kid in self.kids if kid is not middle]

    def height(self, width):
        gap = 18 * self.look.unit
        over, beside = self._split()
        each = (width - gap * (len(beside) - 1)) / len(beside)
        tall = max(kid.height(each) for kid in beside)
        return tall + (over.height(width) + gap / 2 if over is not None else 0)

    def put(self, at):
        super().put(at)
        gap, y = 18 * self.look.unit, at.y()
        over, beside = self._split()
        each = (at.width() - gap * (len(beside) - 1)) / len(beside)
        tall = max(kid.height(each) for kid in beside)
        if over is not None:
            top = at.height() - tall - gap / 2
            over.put(QRectF(at.x(), y, at.width(), top))
            y += top + gap / 2
        else:
            tall = at.height()
        for i, kid in enumerate(beside):
            high = kid.height(each) if over is not None else tall
            kid.put(QRectF(at.x() + i * (each + gap), y, each, high))


class Beside(_Holder):
    """Two parts beside each other where both have room, else one under the other."""

    grows = True
    GAP, UNDER, LEAST, LEAST_IN_ROW = 24, 12, 240, 120

    def _across(self, width: float) -> bool:
        least = self.LEAST_IN_ROW if self.look.row else self.LEAST
        return width >= (2 * least + self.GAP) * self.look.unit

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.kids = [make(look, kid) for kid in node["kids"]]

    def height(self, width):
        unit = self.look.unit
        if self._across(width):
            return max(kid.height((width - self.GAP * unit) / 2) for kid in self.kids)
        return sum(kid.height(width) for kid in self.kids) + self.UNDER * unit

    def put(self, at):
        super().put(at)
        unit = self.look.unit
        if self._across(at.width()):
            wide = (at.width() - self.GAP * unit) / 2
            for i, kid in enumerate(self.kids):
                kid.put(QRectF(at.x() + i * (wide + self.GAP * unit), at.y(), wide, at.height()))
            return
        heights = [kid.height(at.width()) for kid in self.kids]
        left, y = max(at.height() - sum(heights) - self.UNDER * unit, 0) / 2, at.y()
        for kid, tall in zip(self.kids, heights):
            kid.put(QRectF(at.x(), y, at.width(), tall + left))
            y += tall + left + self.UNDER * unit


PARTS = {"words": Words, "fact": Fact, "gauge": Gauge, "figure": Figure, "jump": Jump,
         "lamps": Lamps, "gun": Gun, "tape": Tape, "rose": Rose, "keys": Keys, "joined": Joined,
         "row": Row, "stack": Stack, "beside": Beside, "instruments": Instruments}


def make(look: Look, node: dict, side: str = "left") -> Part:
    return PARTS[node["t"]](look, node, side)


class Panel(_Holder):
    """A box with a title round some parts."""

    def __init__(self, look, node, side="left"):
        super().__init__(look, node, side)
        self.kids = [make(look, kid) for kid in node["kids"]]
        pads = (10, 8, 12, 8) if look.compact else (14, 10, 14, 14)
        if look.row:                            # the small lights' line has the least
            small = not node["title"] and all(kid["t"] == "lamps" for kid in node["kids"])
            pads = (10, 4, 12, 4) if small else (10, 6, 12, 6)
        self.left, self.top, self.right, self.bottom = (pad * look.unit for pad in (
            pads[0], pads[1], pads[0], pads[3]))
        self.gap = (ROW_GAP if look.row else 8 if look.compact else 10) * look.unit
        self._figures = [part for part in self.every() if isinstance(part, Figure)]
        # Those that have its place by turns: never drawn, but it leaves the room they need.
        self.instead = [Panel(look, one) for one in node.get("instead", ())]
        self._big = 0.0
        self._tall: dict[tuple, float] = {}     # how tall it is, by its width and theirs

    def set_big(self, big: float) -> None:
        """How large its big figures are."""
        if big != self._big:
            self._big = big
            for figure in self._figures:
                figure.big = big

    def least_width(self) -> float:
        """As wide as its keys and its guns need."""
        return max((part.least_width() for part in self.every() if isinstance(part, (Key, Gun))),
                   default=0.0) + self.left + self.right

    def facts_width(self) -> float:
        """As wide as one with a stack of readings and nothing else needs, 0 for another."""
        kids = self.kids[0].kids if [type(kid) for kid in self.kids] == [Stack] else []
        if not kids or not all(isinstance(kid, Fact) for kid in kids):
            return 0.0
        return max(kid.least_width() for kid in kids) + self.left + self.right

    def _title(self, width: float) -> tuple[float, float]:
        """How tall the title is, and how wide what is beside it."""
        look, title, aside = self.look, self.node["title"], self.node["aside"]
        if not title:
            return 0.0, 0.0
        beside = min(look.text_width(aside, look.font(14)) + 1, width * 0.6) if aside else 0.0
        return max(look.text_height(title, look.font(16, 700, True), width - beside - self.gap),
                   look.text_height(aside, look.font(14), beside) if aside else 0.0), beside

    def height(self, width):
        if (width, self._big) not in self._tall:
            inner = width - self.left - self.right
            title, _beside = self._title(inner)
            parts = [kid.height(inner) for kid in self.kids] + ([title] if title else [])
            self._tall[width, self._big] = (sum(parts) + self.gap * (len(parts) - 1)
                                            + self.top + self.bottom)
        return self._tall[width, self._big]

    def put(self, at):
        super().put(at)
        inner = at.width() - self.left - self.right
        title, _beside = self._title(inner)
        y = at.y() + self.top + (title + self.gap if title else 0)
        heights = [kid.height(inner) for kid in self.kids]
        left = max(at.bottom() - self.bottom - y - sum(heights)
                   - self.gap * (len(self.kids) - 1), 0)
        growing = [i for i, kid in enumerate(self.kids) if kid.grows and not (
            i and isinstance(self.kids[i - 1], Rose) or isinstance(kid, Lamps)
            and i < len(self.kids) - 1)]
        for i in growing:
            heights[i] += left / len(growing)
        for i, (kid, tall) in enumerate(zip(self.kids, heights)):
            if not growing and i and i == len(self.kids) - 1:
                y += left                       # the last line at the bottom
            kid.put(QRectF(at.x() + self.left, y, inner, tall))
            y += tall + self.gap

    def paint(self, painter, canvas):
        look, at = self.look, self.at
        look.box(painter, at, 10 * look.unit, look.edge, look.soft)
        inner = at.width() - self.left - self.right
        title, beside = self._title(inner)
        if title:
            row = QRectF(at.x() + self.left, at.y() + self.top, inner, title)
            look.write(painter, row.adjusted(0, 0, -beside - (self.gap if beside else 0), 0),
                       self.node["title"], look.font(16, 700, True), look.accent)
            if beside:
                look.write(painter, QRectF(row.right() - beside, row.y(), beside, title),
                           self.node["aside"], look.font(14), look.secondary, RIGHT)
        super().paint(painter, canvas)
        for above, kid in zip(self.kids, self.kids[1:]):
            if isinstance(above, Gun):          # a line under each gun
                y = kid.at.y() - self.gap / 2
                painter.setPen(QPen(look.edge, 1))
                painter.drawLine(QPointF(kid.at.x(), y), QPointF(kid.at.right(), y))


class Line(NamedTuple):
    """A line of a page (``sco_cockpit.line``)."""

    grows: float
    shares: bool
    first: int
    panels: list[Panel]


class Sheet(_Holder):
    """A page: its panels in lines beside each other on a wide one, or under each
    other, the half ones two to a line, or on a narrow page one and the late ones last."""

    def __init__(self, look, node, lying: bool, narrow: bool):
        super().__init__(look, node)
        self.lying, self.narrow = lying, narrow
        self.gap = (8 if look.compact else 10) * look.unit
        self._lines = self._made(in_a_row(node["lines"]) if look.row else node["lines"])
        self.kids = [one for line in self._lines for one in line.panels]
        for part in self.every():
            if isinstance(part, Instruments):
                part.narrow = narrow
        look.kept = list(self.kids)

    def _made(self, lines: list) -> list[Line]:
        return [Line(line["grows"], line["shares"], line["first"],
                     [self._panel(one) for one in line["panels"]]) for line in lines]

    def _panel(self, node: dict) -> Panel:
        """The one of the frame before where it is the same: most are."""
        for i, panel in enumerate(self.look.kept):
            if panel.node == node:
                return self.look.kept.pop(i)
        return Panel(self.look, node)

    def set_width(self, width: float) -> None:
        """The big figures go by how wide the page is."""
        big = (ROW_BIG if self.look.row else min(
            max(width / self.look.unit * 0.062 * self.look.heading_scale, 42), 104))
        for panel in self.kids:
            panel.set_big(big)

    @staticmethod
    def _turned(panels: list[Panel]) -> list[Panel]:
        """*panels*, but with the others that have the last place on a page by turns in it. A
        page leaves the room that either needs, so that what is beside it stays where it is as
        the ship goes from SCM to NAV and back."""
        for i, one in enumerate(panels):
            if one.instead:
                return panels[:i] + one.instead
        return panels

    # -- upright: rows of one or two panels --

    def _ways(self) -> list[list[list[Panel]]]:
        """The rows, and those with what has the last place by turns where that is more panels:
        a page with fewer keeps the room for them. Not in the drawer, where it scrolls."""
        other = self._turned(self.kids)
        more = not self.narrow and len(other) > len(self.kids)
        return [self._rows(some) for some in ((self.kids, other) if more else (self.kids,))]

    def _row_talls(self, rows: list[list[Panel]], width: float) -> list[float]:
        return [max(one.height((width - self.gap * (len(row) - 1)) / len(row)) for one in row)
                for row in rows]

    def _rows(self, panels: list[Panel]) -> list[list[Panel]]:
        if self.narrow:
            return [[one] for one in sorted(panels, key=lambda one: one.node["late"])]
        halves = [one for one in panels if one.node["half"]]
        # The one that has none beside it, and makes the most of a whole line.
        alone = max(reversed(halves), key=lambda one: sum(
            len(part.kids) for part in one.kids if isinstance(part, Keys)),
            default=None) if len(halves) % 2 else None
        rows, waiting = [], None
        for one in panels:
            if not one.node["half"] or one is alone:
                rows.append([one])
            elif waiting is None:
                waiting = [one]
                rows.append(waiting)
            else:
                waiting.append(one)
                waiting = None
        return rows

    # -- lying down: lines of panels --

    def _rooms(self, panels: list[Panel], width: float) -> list[tuple[Panel, float]]:
        """Each of a line's panels with how wide it is there. One in the place of several has the
        gaps between them too."""
        places = [wide if isinstance(wide, list) else [wide]
                  for wide in (one.node["wide"] for one in panels)]
        whole = width - self.gap * (sum(map(len, places)) - 1)
        each = whole / sum(map(sum, places))
        rooms = [each * sum(place) + self.gap * (len(place) - 1) for place in places]
        # In a narrow row one with nothing but readings, the power, takes what those need from
        # the others: it has the least, and lost the ends of its words.
        short = {i: one.facts_width() for i, one in enumerate(panels)
                 if self.look.row and one.facts_width() > rooms[i]}
        if short:
            left = sum(room for i, room in enumerate(rooms) if i not in short)
            share = 1 - sum(need - rooms[i] for i, need in short.items()) / left
            rooms = [short.get(i, room * share) for i, room in enumerate(rooms)]
        return list(zip(panels, rooms))

    def _fitting(self, lines: list[Line], width: float) -> list[Line]:
        """A line of several goes on two where one of its panels is too narrow for its longest
        word: in German, in a window that is only just wide enough to have them side by side.
        Or where one that has its place by turns would be."""
        found = []
        for line in lines:
            tight = 0 < line.first < len(line.panels) and any(
                len(some) > 2 and one.least_width() > room
                for some in (line.panels, self._turned(line.panels))
                for one, room in self._rooms(some, width))
            found += [line._replace(panels=some) for some in (
                (line.panels[:line.first], line.panels[line.first:]) if tight
                else (line.panels,))]
        return found

    def _line_height(self, panels: list[Panel], width: float) -> float:
        return max(one.height(room) for some in (panels, self._turned(panels))
                   for one, room in self._rooms(some, width))

    def _talls(self, lines: list[Line], at: QRectF) -> list[float]:
        """How tall each line is: as tall as it needs, with its part of what is left. Those that
        share have their part of all that they take together, but for one that needs more."""
        talls = [self._line_height(line.panels, at.width()) for line in lines]
        left = max(at.height() - sum(talls) - self.gap * (len(lines) - 1), 0)
        shared = [i for i, line in enumerate(lines) if line.shares]
        if not shared:
            whole = sum(line.grows for line in lines)
            return [tall + (left * line.grows / whole if whole else 0)
                    for tall, line in zip(talls, lines)]
        left += sum(talls[i] for i in shared)
        while shared:
            each = left / sum(lines[i].grows for i in shared)
            more = [i for i in shared if talls[i] > lines[i].grows * each]
            if not more:
                for i in shared:
                    talls[i] = lines[i].grows * each
                break
            left -= sum(talls[i] for i in more)
            shared = [i for i in shared if i not in more]
        return talls

    def _put_lines(self, at: QRectF) -> None:
        lines = self._fitting(self._lines, at.width())
        y = at.y()
        for line, tall in zip(lines, self._talls(lines, at)):
            x = at.x()
            for one, wide in self._rooms(line.panels, at.width()):
                one.put(QRectF(x, y, wide, tall))
                x += wide + self.gap
            y += tall + self.gap

    def height(self, width):
        self.set_width(width)
        if self.lying:
            lines = self._fitting(self._lines, width)
            tall = (sum(self._line_height(line.panels, width) for line in lines)
                    + self.gap * (len(lines) - 1))
        else:
            tall = max(sum(self._row_talls(rows, width)) + self.gap * (len(rows) - 1)
                       for rows in self._ways())
        self.set_width(self.at.width())         # it is drawn as wide as it was put
        return tall

    def put(self, at):
        super().put(at)
        self.set_width(at.width())
        if self.lying:
            self._put_lines(at)
            return
        ways = self._ways()
        talls = [self._row_talls(rows, at.width()) for rows in ways]
        over = [at.height() - sum(some) - self.gap * (len(some) - 1) for some in talls]
        # In the drawer they keep their own height, over the room that is left.
        each = 0 if self.narrow else max(min(over), 0) / max(map(len, ways))
        rows, same = ways[0], [row in ways[-1] for row in ways[0]]
        # The rows that are the same with either are as tall with either. The others have the rest.
        rest = max(over[0] - each * sum(same), 0) / max(same.count(False), 1)
        y = at.y()
        for row, tall, both in zip(rows, talls[0], same):
            tall += each if both else rest
            wide = (at.width() - self.gap * (len(row) - 1)) / len(row)
            for i, one in enumerate(row):
                one.put(QRectF(at.x() + i * (wide + self.gap), y, wide, tall))
            y += tall + self.gap


class Strip(_Holder):
    """What is over a page: the ship or the place, the ship's modes, and the page's
    own keys. On one line where there is room, or with the modes under it."""

    def __init__(self, look, node, narrow: bool):
        super().__init__(look, node)
        self.narrow = narrow
        self.title = node["title"]
        self.gap = (6 if look.compact else 10) * look.unit
        self.tall = (34 if look.compact else 44) * look.unit
        self.tools = [Key(look, key) for key in node["tools"]]
        for key in self.tools:
            key.size = 14
        self.modes = [make(look, part) for part in node["modes"]]
        for part in self.modes:
            if isinstance(part, Lamps):
                part.inline = True
        # SCM and NAV, which not every vehicle has, as one, and the operator modes
        # each by itself.
        self.operator: list[Key] = []
        for part in list(self.modes):
            if isinstance(part, Joined) and part.kids[0].node["control"] == "operator":
                self.modes.remove(part)
                self.operator = part.kids
        for key in self.operator:
            key.corners, key.size = "all", 14
        self.kids = [*self.modes, *self.operator, *self.tools]

    def _tool_widths(self) -> list[float]:
        look = self.look
        return [max(look.text_width(key.name, look.font(key.size, 600)) + 18 * look.unit,
                    self.tall) for key in self.tools]

    def _logo_room(self) -> tuple[float, float]:
        """How wide and tall the maker's logo may be, 0 for none."""
        unit = self.look.unit
        return (56 * unit, min(36 * unit, self.tall)) if self.title and self.title["logo"] else (
            0.0, 0.0)

    def _title_width(self) -> float:
        if not self.title:
            return 0.0
        look, logo = self.look, self._logo_room()[0]
        text = max(look.text_width(self.title["text"], look.font(16, 700, True)),
                   look.text_width(self.title["small"], look.font(13)))
        return min(logo + (10 * look.unit if logo else 0) + text + 2, 240 * look.unit)

    def _operator_least(self) -> float:
        """How wide the operator modes are on one line."""
        gap = 6 * self.look.unit
        return (sum(key.least_width() for key in self.operator)
                + gap * (len(self.operator) - 1)) if self.operator else 0.0

    def _beside(self, part: Part) -> float:
        """How wide one of the modes is beside the title."""
        return part.natural_width() if isinstance(part, Lamps) else 150 * self.look.unit

    def _modes_beside(self, width: float) -> bool:
        """Whether all of it goes on one line."""
        taken = (self._title_width() + self.gap + sum(self._tool_widths())
                 + self.gap * len(self.tools) + sum(self._beside(part) for part in self.modes)
                 + self.gap + self._operator_least())
        return not self.narrow and taken <= width

    def _across(self, width: float) -> int:
        """The operator modes to a line, under the title. Where it takes several none is
        left by itself: four are two by two."""
        count = max(1, len(self.operator))
        room = width - (self._mode_width(width) + self.gap if self.modes else 0)
        return count if self._operator_least() <= room else 2 if count == 4 else 3

    def _mode_width(self, width: float) -> float:
        return min(150 * self.look.unit, width * 0.32)

    def height(self, width):
        if not self.kids and not self.title:
            return 0.0
        if self._modes_beside(width) or not (self.modes or self.operator):
            return self.tall
        rows = -(-len(self.operator) // self._across(width)) if self.operator else 1
        return self.tall + rows * (self.tall + 6 * self.look.unit)

    def put(self, at):
        super().put(at)
        x = at.right()
        for key, wide in reversed(list(zip(self.tools, self._tool_widths()))):
            key.put(QRectF(x - wide, at.y(), wide, self.tall))
            x -= wide + self.gap
        small = 6 * self.look.unit
        if self._modes_beside(at.width()):
            left = at.x() + (self._title_width() + self.gap if self.title else 0)
            for part in self.modes:
                wide = self._beside(part)
                part.put(QRectF(left, at.y(), wide, self.tall))
                left += wide + self.gap
            spare = max(x - left - self._operator_least(), 0) / max(len(self.operator), 1)
            for key in self.operator:
                wide = key.least_width() + spare
                key.put(QRectF(left, at.y(), wide, self.tall))
                left += wide + small
            return
        y, left, wide = at.y() + self.tall + small, at.x(), self._mode_width(at.width())
        across = self._across(at.width())
        rows = -(-len(self.operator) // across) if self.operator else 1
        for part in self.modes:
            only = wide if self.operator else at.width()
            part.put(QRectF(left, y, only, rows * (self.tall + small) - small))
            left += only + self.gap
        each = (at.right() - left - small * (across - 1)) / across
        for i, key in enumerate(self.operator):
            row, column = divmod(i, across)
            key.put(QRectF(left + column * (each + small), y + row * (self.tall + small), each,
                           self.tall))
        Key.even_out(self.operator)

    def paint(self, painter, canvas):
        super().paint(painter, canvas)
        if not self.title:
            return
        look, unit, at = self.look, self.look.unit, self.at
        end = min([key.at.x() for key in self.kids if key.at.y() == at.y()] or [at.right()])
        x, (wide, tall) = at.x(), self._logo_room()
        if wide:
            # A white one is drawn dark on a light background.
            color = look.text.name() if look.light and self.title["white"] else ""
            x += _draw_picture(painter, self.title["logo"], QRectF(
                x, at.y() + (self.tall - tall) / 2, wide, tall), LEFT, color) + 10 * unit
        room, big, little = end - self.gap - x, look.font(16, 700, True), look.font(13)
        text, small = self.title["text"], self.title["small"]
        under = QFontMetricsF(little).height() if small else 0.0
        first = QRectF(x, at.y(), room, self.tall - under)
        # One line, drawn smaller where it has to be.
        font = QFont(big)
        wide = look.text_width(text, big)
        if wide > room > 0:
            font.setPointSizeF(big.pointSizeF() * max(SMALLEST_TEXT, room / wide))
        painter.setFont(font)
        painter.setPen(look.text)
        metrics = QFontMetricsF(font)
        painter.drawText(first, int(LEFT | Qt.AlignmentFlag.AlignVCenter), metrics.elidedText(
            text, Qt.TextElideMode.ElideRight, room))
        if small:
            painter.setFont(little)
            painter.setPen(look.secondary)
            painter.drawText(QRectF(x, first.bottom(), room, under), int(
                LEFT | Qt.AlignmentFlag.AlignVCenter), QFontMetricsF(little).elidedText(
                    small, Qt.TextElideMode.ElideRight, room))


def _around(at: QRectF) -> QRect:
    """The whole pixels that a part drawn at *at* touches."""
    return at.toAlignedRect().adjusted(-1, -1, 1, 1)


def steadiest(moves: list[float]) -> int:
    """Which of the keys keeps the most of them where they are as a page is drawn again, for
    how far each has moved by itself. The first one where several do. (Also in taps.js.)"""
    return max(range(len(moves)),
               key=lambda i: sum(abs(moves[i] - other) < 1 for other in moves))


class Places:
    """Where the player saw a page's keys, now and in the last ``SETTLE_S``. For so
    long the mouse is on its way, and where another key stood it was meant for that
    one: Auto switch opened another page, or a line came up over the keys, and All power
    may be there now. A tablet has the same (Fingers in taps.js)."""

    def __init__(self) -> None:
        self._now: dict[str, Box] = {}
        self._stood: list[tuple[float, dict[str, Box]]] = []    # until when, and where

    def sees(self, at: float, keys: dict[str, Box]) -> None:
        """At the time *at* they stand as in *keys*."""
        if keys != self._now:
            lately = [one for one in self._stood if at - one[0] < SETTLE_S]
            self._stood, self._now = [*lately, (at, self._now)], keys

    def scrolled(self, keys: dict[str, Box]) -> None:
        """The player scrolled the page: they look where they want to now. What had
        changed by itself still counts, since the wheel can have been turning yet as
        Auto switch opened the page."""
        self._now = keys

    def takes_over(self, other: "Places") -> None:
        """Auto switch opened the page in the place of the *other* one, which is what
        the player sees until this one is painted."""
        self._stood, self._now = list(other._stood), other._now

    def another(self, ident: str, x: float, y: float, at: float) -> bool:
        """Whether another key than *ident* stood there a moment ago."""
        for until, keys in self._stood:
            there = [one for one, (left, top, right, bottom) in keys.items()
                     if left - NEAR < x < right + NEAR and top - NEAR < y < bottom + NEAR]
            if at - until < SETTLE_S and there and ident not in there:
                return True
        return False


class Canvas(QWidget):
    """One drawing of parts, and the mouse on its keys. *make* gives its part for
    a ``Look`` and a tree, for a page of the shape ``cockpit_shape`` finds."""

    # A key was pressed: its part of the tree. As the button goes down, not once
    # it is let go.
    key_pressed = pyqtSignal(dict)
    # A click anywhere on it.
    used = pyqtSignal()

    def __init__(self, make_part: Callable, parent=None):
        super().__init__(parent)
        self._make = make_part
        self._colors = None
        self._look: Optional[Look] = None
        self._tree: Optional[dict] = None
        self._part: Optional[Part] = None
        self._shape = cockpit_shape(1, 1)
        self.over = ""                          # the key under the pointer
        self.held = ""                          # the one the mouse button went down on
        # Told as it is painted, and asked whether the mouse at a point was on its way to
        # another key than the one there now (Places).
        self.looked: Callable[[], None] = lambda: None
        self.another: Callable[[str, QPointF], bool] = lambda ident, position: False
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)                     # #523
        self.setMouseTracking(True)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    # -- what it draws --

    def show_tree(self, tree: Optional[dict]) -> None:
        """A frame comes five times a second beside a game, and changes a panel or
        two: only those are made and painted again."""
        if tree == self._tree:
            return
        self._tree, before = tree, self._places()
        self._remake()
        now = self._places()
        if not before or not now:
            self.update()
            return
        changed = QRegion()
        for places, others in ((before, now), (now, before)):
            for panel, at in places.items():
                if others.get(panel) != at:
                    changed += _around(at)
        self.update(changed)

    def _places(self) -> dict:
        """Where each panel of a page is."""
        return ({panel: QRectF(panel.at) for panel in self._part.kids}
                if isinstance(self._part, Sheet) else {})

    def set_colors(self, colors) -> None:
        self._colors, self._look = colors, None
        self._remake()
        self.update()

    def set_scale(self, _scale: float) -> None:
        """Its window is drawn at another scale (``sco_scale``)."""
        self._remake()
        self.update()

    def set_shape(self, shape) -> None:
        """How the page stands in its window, a ``cockpit_shape``."""
        if shape != self._shape:
            self._shape, self._look = shape, None
            self._remake()
            self.update()

    def _remake(self) -> None:
        self._part = None
        if self._tree is not None and self._colors is not None:
            scale = scale_of(self) * self._shape.drawn
            size = (scale / TABLET_PX, self._shape.compact)
            if self._look is None or (self._look.unit, self._look.compact) != size:
                self._look = Look(self._colors, scale, self._shape.compact, self._shape.row)
            self._part = self._make(self._look, self._tree, self._shape)
        self.updateGeometry()
        self._put()

    def _put(self) -> None:
        if self._part is not None and self.width() > 0:
            self._part.put(QRectF(self.rect()))

    def too_tall(self, height: int, *widths: int) -> bool:
        """Whether it takes more than that at one of these widths."""
        return (self._part is not None and height > 0
                and any(self.heightForWidth(width) > height for width in widths))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt's name)
        return math.ceil(self._part.height(width)) if self._part is not None else 0

    def sizeHint(self):  # noqa: N802 (Qt's name)
        size = super().sizeHint()
        size.setHeight(self.heightForWidth(max(self.width(), 1)))
        return size

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._put()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        if self._part is None:
            return
        self.looked()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for part in self._part.kids if isinstance(self._part, Sheet) else [self._part]:
            if event.region().intersects(_around(part.at)):
                part.paint(painter, self)
        painter.end()

    # -- the mouse --

    def keys(self) -> list[Key]:
        return self._part.keys() if self._part is not None else []

    def _key_at(self, position: QPointF) -> Optional[Key]:
        return next((key for key in self.keys() if key.at.contains(position)), None)

    def _works_at(self, position: QPointF) -> Optional[Key]:
        """The key there that takes a press."""
        key = self._key_at(position)
        return None if key is None or key.disabled else key

    def event(self, event):
        """What one of the page's own keys does, as a tooltip."""
        if event.type() == QEvent.Type.ToolTip:
            key = self._key_at(QPointF(event.pos()))
            QToolTip.showText(event.globalPos(), key.node.get("tip", "") if key else "", self)
            return True
        return super().event(event)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        key = self._works_at(event.position())
        if (event.button() == Qt.MouseButton.LeftButton and key is not None
                and not self.another(key.ident, event.position())):
            self.held = key.ident
            self.update()
            self.key_pressed.emit(key.node)
        self.used.emit()

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        key = self._works_at(event.position())
        over = key.ident if key is not None else ""
        if over != self.over:
            self.over = over
            self.setCursor(Qt.CursorShape.PointingHandCursor if over
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        self.let_go()

    def let_go(self) -> None:
        if self.held:
            self.held = ""
            self.update()

    def leaveEvent(self, event):  # noqa: N802 (Qt's name)
        super().leaveEvent(event)
        if self.over:
            self.over = ""
            self.update()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        self.over = self.held = ""
        super().hideEvent(event)


class Note(QWidget):
    """What stopped the last press, over the page's end: it moves no key. A click that
    was on its way to one as it came goes through it. A later one closes it, and
    presses nothing that is under it. Nor does the next one there for a moment: a
    double click is one on the line. A tablet has the same (Note in taps.js)."""

    # Clicked away.
    closed = pyqtSignal()
    # A click on it or on where it was, which goes no further.
    used = pyqtSignal()

    def __init__(self, bar: QScrollBar, parent=None):
        super().__init__(parent)
        self._bar = bar                         # the page's, for the wheel over it
        self.solid = False                      # it takes the clicks
        self._line = QLabel()
        self._line.setTextFormat(Qt.TextFormat.PlainText)
        self._line.setWordWrap(True)
        self._line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._line)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(round(SETTLE_S * 1000))
        self._soon.timeout.connect(self._settle)
        self.hide()

    def dress(self, css: str) -> None:
        self._line.setStyleSheet(css)

    def text(self) -> str:
        return self._line.text()

    def says(self, text: str) -> None:
        """The app's word now, "" for none."""
        if text == self.text():
            return
        self._line.setText(text)
        self._line.setVisible(bool(text))
        if text and self.solid:                 # it goes on taking the clicks
            self._soon.stop()
        else:
            self._soon.start()
        self.setVisible(bool(text) or self.solid)

    def _take(self, clicks: bool) -> None:
        self.solid = clicks
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not clicks)

    def _settle(self) -> None:
        self._take(bool(self.text()))
        self.setVisible(self.solid)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        """It comes up, by itself or with its page."""
        super().showEvent(event)
        self._take(False)
        self._soon.start()

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        if self.text():
            self.closed.emit()
        self.used.emit()

    def wheelEvent(self, event):  # noqa: N802 (Qt's name)
        QApplication.sendEvent(self._bar, event)


class CockpitPage(QWidget):
    """A page of the cockpit as a drawer tab (see the module's docstring).
    *name* is one of ``sco_cockpit.PAGES``."""

    # A game control was pressed: which one, and the choice.
    pressed = pyqtSignal(str, str)
    # A click anywhere on the page, whether it sends anything or not.
    used = pyqtSignal()
    # One of the page's own keys: FOLLOW or READINGS.
    asked = pyqtSignal(str)
    # The line that says what stopped a press was clicked away.
    note_closed = pyqtSignal()
    # It shows now, and has to be filled.
    shown = pyqtSignal()

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.clock: Callable[[], float] = time.monotonic
        self._places = Places()
        self._by_hand = False                   # the player is scrolling it
        self._rests = 0                         # how far down it was as it last had anything
        self._colors = None
        # How it is drawn to fit: closer together, and how large beside what its window is, 0
        # for one that scrolls all the same. What the last frame found (_crowd), and for a
        # window of which size, none where it is to be found afresh.
        self._closer, self._drawn = self._found = False, 1.0
        self._found_for = QSize()
        self._gave = 0                          # how tall it was as it was found to scroll
        self._shape = cockpit_shape(1, 1)
        self._lies = False                      # in the docked drawer's landscape (lie)
        self.strip = Canvas(lambda look, tree, shape: Strip(look, tree, not shape.lying))
        self.canvas = Canvas(lambda look, tree, shape: Sheet(look, tree, shape.lying,
                                                             shape.narrow))
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)              # #523
        self._scroll.setWidget(self.canvas)
        self._scroll.verticalScrollBar().installEventFilter(self)
        self._scroll.verticalScrollBar().actionTriggered.connect(self._on_scrolling)
        self._scroll.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self._message = QLabel()
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)
        self._message.setProperty("role", "secondary")
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)
        self._top, self._foot = QHBoxLayout(), QHBoxLayout()
        self._top.addWidget(self.strip, 1)
        layout.addLayout(self._top)
        layout.addWidget(self._message, 1)      # either has all the room, or the gear grew
        layout.addWidget(self._scroll, 1)
        # Where the other tabs have theirs. What it opens keeps the focus.
        self.gear = GearButton()
        self.gear.setProperty(PC_ONLY, True)
        self.gear.clicked.connect(lambda: self.asked.emit(READINGS))
        self._foot.addStretch()
        self._foot.addWidget(self.gear)
        layout.addLayout(self._foot)
        self.note = Note(self._scroll.verticalScrollBar(), self)
        self.note.closed.connect(self.note_closed)
        self.note.used.connect(self.used)
        for canvas in (self.strip, self.canvas):
            canvas.key_pressed.connect(self._on_key)
            canvas.looked = self._look
            canvas.another = partial(self._another, canvas)
            canvas.used.connect(self.used)

    def lie(self, on: bool) -> None:
        """In the docked drawer's landscape, or no longer: all of its readings in one row,
        and its gear beside the keys of its first line, where it takes no height."""
        if on == self._lies:
            return
        self._lies = on
        (self._top if on else self._foot).addWidget(self.gear)      # and off the other
        self._found = False, 1.0                # how the other way up fitted says nothing
        self._keep_to_it()

    # -- what it shows --

    def show_page(self, cockpit, tools: list) -> None:
        """Fill it from a ``sco_cockpit.Cockpit``. *tools* are the page's own keys."""
        self.gear.setToolTip(tr("sco.readings_choose"))
        page = cockpit.page(self.name, turns=True)
        says, silent = page.get("says", ""), bool(self.message)
        bar, before = self._scroll.verticalScrollBar(), self._boxes(self.canvas)
        if not silent:
            self._rests = bar.value()
        self.strip.show_tree({**cockpit.strip(self.name), "tools": tools})
        self.canvas.show_tree(page if not says else None)
        self._message.setText(says)
        self._message.setVisible(bool(says))
        self._scroll.setVisible(not says)
        self._crowd()
        if silent and not says:                 # the game was gone for a moment
            self._settle()
            bar.setValue(self._rests)
        elif bar.value():
            self._keep_in_place(before)
        if cockpit.note != self.note.text():
            self.note.says(cockpit.note)
            self._place_note(self.note.solid)

    def _keep_in_place(self, before: dict[str, Box]) -> None:
        """A page that is scrolled down keeps its keys where they are as a line over
        them, or one of them, comes or goes: the most of those that can be seen.
        *before* is where they stood."""
        top, bottom = self._view()
        self._settle()
        after = self._boxes(self.canvas)
        stay = sorted((box[1], box[0], ident) for ident, box in before.items()
                      if ident in after and box[3] > top)
        # With none of them in sight the next one under it.
        moves = [after[ident][1] - was for was, _left, ident in
                 [key for key in stay if key[0] < bottom] or stay[:1]]
        if moves:
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.value() + round(moves[steadiest(moves)]))

    def _settle(self) -> None:
        """What is over the page, and the page in its scroll area, get their new heights
        only as they hear of this."""
        self.layout().activate()
        QApplication.sendEvent(self._scroll, QEvent(QEvent.Type.LayoutRequest))

    def _on_scrolling(self, _action: int) -> None:
        """The wheel, or the mouse on the scroll bar. Past the end it moves nothing."""
        self._look()                            # Auto switch can have just opened it
        bar = self._scroll.verticalScrollBar()
        self._by_hand = bar.sliderPosition() != bar.value()

    def _on_scrolled(self) -> None:
        if self._by_hand:
            self._by_hand = False
            self._places.scrolled(self.standing())

    def _look(self) -> None:
        """The player sees it as it is now."""
        self._places.sees(self.clock(), self.standing())

    def _another(self, canvas: Canvas, ident: str, position: QPointF) -> bool:
        self._look()                            # it may have moved since it was painted
        at = position + QPointF(canvas.mapTo(self.window(), QPoint(0, 0)))
        return self._places.another(ident, at.x(), at.y(), self.clock())

    def standing(self) -> dict[str, Box]:
        """The keys that can be seen now, each as much of it as shows. In the window
        and not on the page: a line over all of the drawer's tabs moves that too."""
        seen, (top, bottom) = self._boxes(self.strip), self._view()
        for ident, (left, high, right, low) in self._boxes(self.canvas).items():
            if high < bottom and low > top:
                seen[ident] = (left, max(high, top), right, min(low, bottom))
        return seen

    def _boxes(self, canvas: Canvas) -> dict[str, Box]:
        """Each key of *canvas*, scrolled away or not."""
        off, boxes = canvas.mapTo(self.window(), QPoint(0, 0)), {}
        for key in canvas.keys():
            left, top, right, bottom = key.at.getCoords()
            boxes[key.ident] = (left + off.x(), top + off.y(), right + off.x(), bottom + off.y())
        return boxes

    def _view(self) -> tuple[int, int]:
        """Where what the page has room for starts and ends."""
        view = self._scroll.viewport()
        top = view.mapTo(self.window(), QPoint(0, 0)).y()
        return top, top + view.height()

    def takes_over(self, other: "CockpitPage") -> None:
        """Auto switch opened it in the place of *other*, under the player's pointer."""
        self._places.takes_over(other._places)

    @property
    def message(self) -> str:
        """Why it shows nothing, else ""."""
        return self._message.text()

    def afresh(self) -> None:
        """What is on it changed for good: another language or ship, readings picked with
        the gear, the controls on or off. How it is drawn to fit is found again with the
        next frame, as on a new page. It stays for what the game brings and takes, such as a
        contract, or the page would come and go with that."""
        self._found_for = QSize()

    def apply_colors(self, colors) -> None:
        self._colors = colors                   # and another font, perhaps
        self.set_scale(scale_of(self))
        for canvas in (self.strip, self.canvas):
            canvas.set_colors(colors)

    def set_scale(self, scale: float) -> None:
        """Its shape, and the look of the note and the scroll bar, for a window
        drawn *scale* times as large."""
        self.afresh()
        self._keep_to_it()
        if self._colors is None:
            return
        color = Look(self._colors).warn.name()
        self.note.dress(scaled_css(
            f"color: {color}; background: {self._colors.background}; border: 1px solid {color};"
            " border-radius: 7px; padding: 8px 14px; font-weight: bold;", scale))
        # A thin one, so that the page keeps its width.
        self._scroll.verticalScrollBar().setStyleSheet(scaled_css(f"""
            QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0px; }}
            QScrollBar::handle:vertical {{
                background: {self._colors.secondary}; border-radius: 3px; min-height: 24px;
                margin-left: 3px;
            }}
            QScrollBar::handle:vertical:hover {{ background: {self._colors.accent}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
        """, scale))
        self._place_note()

    def _place_note(self, keeps: bool = False) -> None:
        """*keeps*: with all of the place it has, for a click that is on its way there."""
        if not self.note.text():
            return                              # nor does one that goes let go of it yet
        most = round(self.width() * 0.92)
        self.note.setMaximumWidth(most)
        size = self.note.sizeHint()
        wide = min(size.width(), most)
        tall = max(self.note.heightForWidth(wide), size.height())
        under = 0 if self._lies else self.gear.sizeHint().height() + self.layout().spacing()
        at = QRect((self.width() - wide) // 2, self.height() - under - tall - 8, wide, tall)
        self.note.setGeometry(at.united(self.note.geometry()) if keeps else at)
        self.note.raise_()

    # -- its place --

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._keep_to_it()
        self._place_note()

    @staticmethod
    def scale_in(width: int, height: int) -> float:
        """How large it is drawn in a window of its own of this size, with Scale
        tabs with window size when undocked on (``sco_scale.PageFit``)."""
        return cockpit_scale(width, height)

    def _take_shape(self) -> None:
        scale = scale_of(self)
        shape = cockpit_shape(self.width() / scale, self.height() / scale)
        if self._closer:
            shape = shape._replace(compact=True)
        if self._lies:
            shape = shape._replace(compact=True, row=True)
        self._shape = shape
        self.gear.lay_low(shape.compact)
        self.strip.set_shape(shape)
        self.canvas.set_shape(shape._replace(drawn=self._drawn or 1.0))

    def _crowd(self) -> None:
        """With each frame. In a window of another size than the last frame's the page is as
        ever before it is made to fit, and stays as that has it. One that scrolls all the
        same is tried again once there is less on it than as that was found, or it went on
        scrolling after a jump for as long as the player was in that ship."""
        if self.size() != self._found_for:
            before, self._found_for = (self._closer, self._drawn), QSize(self.size())
            self._closer, self._drawn = False, 1.0
            if before != (False, 1.0):
                self._take_shape()
        elif not self._drawn and self.canvas.heightForWidth(self.width()) < self._gave - 1:
            self._drawn = 1.0
        self._fit()
        self._found = self._closer, self._drawn

    def _keep_to_it(self) -> None:
        """As its window is dragged, or drawn at another scale, the page is as the last
        frame had it, but for what it takes to fit: found afresh each time it went back and
        forth between two looks, and left alone a scroll bar came up until the next frame."""
        self._closer, self._drawn = self._found
        self._take_shape()
        self._fit()

    def _fit(self) -> None:
        """A page with a little more on it than its window has room for, in a
        language of long words or with a contract, is drawn closer together
        instead of scrolling. And where that is not enough a little smaller,
        as much as it takes, but not in the drawer. Not even at its smallest, it scrolls
        at its usual size. But one that was smaller already stays as small as it goes: a
        line more, as a jump begins, had all of it larger at once."""
        if not self._shape.compact and self._too_tall():
            self._closer = True
            self._take_shape()
        was = self._drawn
        while self._drawn and not self._shape.narrow and self._too_tall():
            smaller = round(self._drawn - DRAWN_STEP, 2)
            if smaller < LEAST_DRAWN and was < 1:
                break
            self._drawn = smaller if smaller >= LEAST_DRAWN else 0
            self._take_shape()
            if not self._drawn:
                self._gave = self.canvas.heightForWidth(self.width())

    def _too_tall(self) -> bool:
        """Whether the page takes more than it has between its strip and its gear, as worked
        out here: its layout has that only a moment after a new one. With the scroll bar's
        part of the width too, or that would stay for what it takes itself."""
        layout, wide, gear = self.layout(), self.width(), self.gear.sizeHint()
        around, gap = layout.contentsMargins(), layout.spacing()
        height = self.height() - around.top() - around.bottom() - gap
        if self._lies:
            height -= max(gear.height(), self.strip.heightForWidth(
                wide - gear.width() - self._top.spacing()))
        else:
            height -= self.strip.heightForWidth(wide) + gap + gear.height()
        return self.canvas.too_tall(
            height, wide, wide - self._scroll.verticalScrollBar().sizeHint().width())

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._take_shape()
        self._places = Places()                 # they know where to go on one they opened
        self.shown.emit()

    # -- a press --

    def _on_key(self, key: dict) -> None:
        if "act" in key:
            self.asked.emit(key["act"])
        elif "ends" in key:
            self.pressed.emit(key["control"], key["ends"][0 if key["on"] else 1])
        else:
            again = key.get("on") and key.get("again")
            self.pressed.emit(key["control"], again or key["choice"])

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        """Beside the page."""
        self.used.emit()
        super().mousePressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's name)
        if event.type() in CLICKS:
            self.used.emit()                    # on the scroll bar
        return super().eventFilter(watched, event)

    def let_go(self) -> None:
        """The list its gear opened is closed. It had the mouse, and the click
        beside it that closed it went to nobody."""
        self.gear.setChecked(False)
        self.used.emit()
