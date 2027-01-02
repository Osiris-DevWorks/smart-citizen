"""The SCO drawer's Ship, Player and Info tabs (#636), fed by the game's
telemetry feed.

Three drawer sections, each a tab of ``sco_overlay.SECTION_ICONS`` with its
own switch on the Overlay tab, and detachable like the others (#631):

* ``ShipSection``: the ship the player sits in: name and master mode, speed
  and G, shields round the ship, hull, fuel and boost bars, the warning
  lights, what state it is in (flying or landed, gear, lights, doors,
  countermeasures), a quantum travel group (destination, arrival, distance
  left, spool and calibration) while one is under way, and its power
  switches.
* ``PlayerSection``: the character's name and what they are doing (operator
  mode), wallet, where the player is, the contract they track, the vitals,
  the body and what is outside.
* ``InfoSection``: a world clock (this PC's time, then two cities in each of
  four regions) and the Executive Hangars' open or closed state with its
  countdown and five lights (``src/utils/exec_hangar.py``), both read without
  the feed; then how the game runs (state and mode, FPS and frame time, GPU
  time and video memory, ping and loss, server FPS and hitches, shard; all
  but the state need the game's Debug Info switch on),
  Smart Citizen's own state (channel, language, whether the strings are
  applied, the telemetry reader) and how old the UEX data and the
  enhancements are.

``MainWindow`` hands them the reader's status (``set_status``, one of the
``STATUS_*``) and each new state (``set_state``, a
``sc_telemetry.TelemetrySnapshot`` or None). Until the feed is read each tab
says why and what to do; anything the game does not send shows a dash.

The reader is ``workers.GameTelemetryWorker`` and the decoding is Qt-free in
``src/utils/sc_telemetry.py``. Like every drawer page, nothing here takes the
keyboard (#523): the widgets are labels and bars.

This module imports nothing from ``sco_overlay``, which imports it for the
icons and sections: colours come in through ``apply_colors``.
"""
from __future__ import annotations

import math
import re
import time
from html import escape as html_escape
from typing import Callable, Optional

from PyQt6.QtCore import (
    QDateTime, QLocale, QPoint, QPointF, QRectF, Qt, QTimer, QTimeZone, pyqtSignal,
)
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
)
from PyQt6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.gui.sco_cards import (
    AT_WIDE, BARE, CARD_GAP, PC_ONLY, Card, CardBox, EndTickDelegate, GearButton, card_heading,
    cards_style, place_on_tablet, set_ruled,
)
from src.gui.sco_landscape import Readings, Strip
from src.gui.sco_scale import (
    FALLBACK_COLORS, Blocks, DrawerTree, StripBox, draw_at, font_css, keep_sizes, lay_out_now,
    scale_of, scale_widgets, set_colors_in,
)
from src.utils import exec_hangar
from src.utils.battlestations import MISSILE, gun_range
from src.utils.exec_hangar import HangarTiming, countdown_text, hangar_state
from src.utils.i18n import current_language, tr
from src.utils.resource_path import get_resource_path
from src.utils.sc_telemetry import (
    LIGHT_MAJOR, LIGHT_MINOR, LIGHT_NOMINAL, LIGHT_OFF, POWER_SYSTEMS, VITAL_BARS,
    TelemetrySnapshot,
)
from src.utils.sco_scale import scaled_css, window_scale
from src.utils.ship_top_views import top_view_path

# What a row of a card has in the drawer, beside its tab's scroll bar, and the gap
# between two columns of the Ship tab's power systems.
DRAWER_ROOM = 288
POWER_GAP = 8
# Over and under what is in a card, under its heading and between two of its rows. A
# row of the list a gear opens, and how far one sits in there.
EDGE, HEAD_GAP, ROW_GAP, PICK_ROW, PICK_STEP = 6, 4, 3, 22, 13
# A player's name longer than this gets places to break (``breakable``), and so
# does a part of one, at a character that takes no room.
NAME_PART_LENGTH = 12
ZERO_WIDTH_SPACE = "\u200b"

# The reader's state, as MainWindow hands it on: the Overlay tab's switch is
# off, the reader waits for the game, frames are coming in, or grpcio could
# not be loaded. Two more for a game that runs but whose feed cannot be used:
# Star Citizen has run a while and serves no feed (the game version has none,
# or the game was started before the switch), or the feed answers in a form
# this version cannot read (the game's telemetry changed).
STATUS_OFF = "off"
STATUS_WAITING = "waiting"
STATUS_LIVE = "live"
STATUS_NO_READER = "no_reader"
STATUS_NO_FEED = "no_feed"
STATUS_UNREADABLE = "unreadable"
# Star Citizen 5.0 refused every telemetry passphrase there was.
STATUS_REFUSED = "passphrase"
STATUSES = (STATUS_OFF, STATUS_WAITING, STATUS_LIVE, STATUS_NO_READER,
            STATUS_NO_FEED, STATUS_UNREADABLE, STATUS_REFUSED)
# The statuses that say why there is nothing, by the message they show.
STATUS_MESSAGES = {
    STATUS_OFF: "sco.telemetry_off",
    STATUS_NO_READER: "sco.telemetry_no_reader",
    STATUS_WAITING: "sco.telemetry_waiting_game",
    STATUS_NO_FEED: "sco.telemetry_no_feed",
    STATUS_UNREADABLE: "sco.telemetry_unreadable",
    STATUS_REFUSED: "sco.telemetry_passphrase",
}


# What a readout shows when the game sent nothing for it.
DASH = "—"

# A readout's colour by how it stands: all well, take care, act now. A level
# is drawn in the theme's accent down to CAUTION_LEVEL, then in these.
NOMINAL_COLOR = "#5CFF8A"
CAUTION_COLOR = "#E8B84F"
# A healthy shield face, the same in every theme (#715's maker themes gave
# Drake and Aegis a red accent, which read as a weak shield).
SHIELD_COLOR = "#64B5F6"
WARNING_COLOR = "#E85F4F"
CAUTION_LEVEL = 0.5
WARNING_LEVEL = 0.25
LIGHTS_PER_ROW = 5
# The ship's level bars, by the ShipState field. A bar's label is the text
# sco.telemetry_level_<field>.
LEVEL_BARS = ("hull", "hydrogen_fuel", "quantum_fuel", "boost")
# The Info tab's heading for the app's own state: its name, never translated.
APP_NAME = "Smart Citizen"
# How often the Info tab's data ages are worded again while it shows.
AGE_REFRESH_MS = 30_000
# The world clock and the hangar countdown move on every second while the
# Info tab shows.
CLOCK_TICK_MS = 1000
# A hangar timing older than exec_hangar.MAX_AGE_S asks MainWindow to read
# the site again at most this often (MainWindow throttles failures itself).
HANGAR_ASK_EVERY_S = 60

# The world clock, as on the Righteous Kill site: two cities a region, each
# by its IANA zone (QTimeZone reads Windows' own zone data, so summer time
# follows the place).
WORLD_CLOCK = (
    ("na", (("los_angeles", b"America/Los_Angeles"), ("new_york", b"America/New_York"))),
    ("eu", (("london", b"Europe/London"), ("berlin", b"Europe/Berlin"))),
    ("asia", (("singapore", b"Asia/Singapore"), ("tokyo", b"Asia/Tokyo"))),
    ("au", (("perth", b"Australia/Perth"), ("sydney", b"Australia/Sydney"))),
)

# The weekday's language follows the app's, the time's format Windows'.
_DAY_LOCALES = {
    "english": "en_US", "chinese": "zh_CN", "chinese_traditional": "zh_TW",
    "french": "fr_FR", "german": "de_DE", "italian": "it_IT", "japanese": "ja_JP",
    "korean": "ko_KR", "portuguese_br": "pt_BR", "russian": "ru_RU",
    "spanish": "es_ES", "turkish": "tr_TR",
}

# The style sheet's object names.
BIG_NAME = "scoTelemetryBig"
COUNTDOWN_NAME = "scoHangarCountdown"
REGION_NAME = "scoClockRegion"
SMALL_NAME = "scoClockDetail"
TITLE_NAME = "scoTelemetryTitle"
HEADING_NAME = "scoTelemetryHeading"
MAKER_NAME = "scoMakerName"
# The maker logo's height on the Info tab (#715), in logical pixels.
MAKER_LOGO_HEIGHT = 40
# A wide logo (Argo's is a strip) is held to this, or it filled the panel.
MAKER_LOGO_WIDTH = 100


def fit_logo(width: int, height: int, box_width: float, box_height: float) -> tuple:
    """A logo's size inside the box, its shape kept."""
    scale = min(box_width / max(width, 1), box_height / max(height, 1))
    return width * scale, height * scale


# -- the tab icons, on the drawer icons' 24-unit grid ------------------------

def ship_icon() -> QPainterPath:
    """A ship from above, nose up: swept wings and twin tail fins."""
    path = QPainterPath()
    points = ((12, 2.5), (14.2, 9), (21, 14.5), (21, 17), (14, 15.5), (13.2, 19),
              (15.5, 21), (8.5, 21), (10.8, 19), (10, 15.5), (3, 17), (3, 14.5), (9.8, 9))
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.closeSubpath()
    path.moveTo(12, 6.5)
    path.lineTo(12, 10)
    return path


def player_icon() -> QPainterPath:
    """A person: head and shoulders."""
    path = QPainterPath()
    path.addEllipse(QPointF(12, 7), 3.6, 3.6)
    path.moveTo(4.5, 21)
    path.cubicTo(4.5, 15.5, 8, 12.8, 12, 12.8)
    path.cubicTo(16, 12.8, 19.5, 15.5, 19.5, 21)
    path.closeSubpath()
    return path


def info_icon() -> QPainterPath:
    """An "i" in a circle."""
    path = QPainterPath()
    path.addEllipse(QPointF(12, 12), 9, 9)
    path.moveTo(12, 11)
    path.lineTo(12, 17)
    path.addEllipse(QPointF(12, 7.5), 0.6, 0.6)
    return path


# -- small helpers ----------------------------------------------------------

def level_color(level: float, colors) -> str:
    """A level's colour: the theme's accent while it is healthy, then the
    caution colour, then the warning colour."""
    if level >= CAUTION_LEVEL:
        return colors.accent
    return CAUTION_COLOR if level >= WARNING_LEVEL else WARNING_COLOR


def shield_color(level: float, colors) -> str:
    """A shield face's colour: the shield blue while it is healthy, in every
    theme, then the caution colour, then the warning colour."""
    if level >= CAUTION_LEVEL:
        return SHIELD_COLOR
    return level_color(level, colors)


def percent(level: Optional[float]) -> str:
    return DASH if level is None else f"{round(level * 100)} %"


def number(value: Optional[float], digits: int = 0, unit: str = "") -> str:
    """*value* to *digits* places with its unit, or a dash."""
    if value is None:
        return DASH
    text = f"{value:,.{digits}f}"
    return f"{text} {unit}" if unit else text


def duration_text(seconds: Optional[float]) -> str:
    """``45 s``, ``3 min 20 s`` or ``2 h 05 min``, or a dash."""
    if seconds is None:
        return DASH
    whole = max(0, int(round(seconds)))
    if whole < 60:
        return f"{whole} s"
    minutes, secs = divmod(whole, 60)
    if minutes < 60:
        return f"{minutes} min {secs:02d} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def distance_text(metres: Optional[float]) -> str:
    """A distance in m, km, Mm or Gm, whichever reads best, or a dash."""
    if metres is None:
        return DASH
    for unit, size, digits in (("Gm", 1e9, 2), ("Mm", 1e6, 1), ("km", 1e3, 1)):
        if abs(metres) >= size:
            return number(metres / size, digits, unit)
    return number(metres, 0, "m")


def vital_label(name: str) -> str:
    """A vital's label in the player's language (sco.telemetry_vital_<name>),
    or its name as the game gives it when the app has no word for it."""
    key = f"sco.telemetry_vital_{name}"
    text = tr(key)
    return name if text == key else text


def age_text(stamp: Optional[float], now: Optional[float] = None) -> str:
    """How long ago *stamp* (seconds since the epoch) was, or a dash."""
    if not stamp:
        return DASH
    seconds = max(0.0, (time.time() if now is None else now) - stamp)
    minutes = int(seconds // 60)
    if minutes < 1:
        return tr("sco.telemetry_age_now")
    if minutes < 60:
        return tr("sco.telemetry_age_minutes", count=minutes)
    hours = minutes // 60
    if hours < 48:
        return tr("sco.telemetry_age_hours", count=hours)
    return tr("sco.telemetry_age_days", count=hours // 24)


def utc_offset_text(seconds: int) -> str:
    """``UTC+1``, ``UTC-8``, ``UTC+5:30`` or ``UTC``."""
    if not seconds:
        return "UTC"
    sign = "+" if seconds > 0 else "-"
    hours, minutes = divmod(abs(int(seconds)) // 60, 60)
    return f"UTC{sign}{hours}:{minutes:02d}" if minutes else f"UTC{sign}{hours}"


def day_locale() -> QLocale:
    """The locale the weekday is named in: the app's language."""
    name = _DAY_LOCALES.get(current_language())
    return QLocale(name) if name else QLocale.system()


def clock_time_text(moment: QDateTime) -> str:
    """The time of day the way Windows is set to show it (12 or 24 hours)."""
    return QLocale.system().toString(moment.time(), QLocale.FormatType.ShortFormat)


def clock_detail_text(moment: QDateTime) -> str:
    """``Wed · UTC+1``: the weekday there and how far it is from UTC."""
    day = day_locale().dayName(moment.date().dayOfWeek(), QLocale.FormatType.ShortFormat)
    return f"{day} · {utc_offset_text(moment.offsetFromUtc())}"


def zone_time(zone_id: bytes, utc: QDateTime) -> Optional[QDateTime]:
    """*utc* in the zone, or None when Windows does not know the zone."""
    zone = QTimeZone(zone_id)
    return utc.toTimeZone(zone) if zone.isValid() else None


def heading_css(colors, points: float = 0.0) -> str:
    """A heading's font in the overlay theme (#715): bold in the app's font,
    or a maker theme's own (``OverlayColors.heading_css``)."""
    css = getattr(colors, "heading_css", None)
    return css(points) if css is not None else "font-weight: bold;"


def section_style(colors) -> str:
    """The readouts' own look, on top of the drawer panel's."""
    pill = "border-radius: 3px; font-size: 9px; font-weight: bold; padding: 1px 4px;"
    return f"""
        QLabel#{BIG_NAME} {{ font-size: 24px; font-weight: bold; }}
        QLabel#{TITLE_NAME} {{ font-size: 14px; {heading_css(colors, 10.5)} }}
        QLabel#{COUNTDOWN_NAME} {{ color: {CAUTION_COLOR}; font-weight: bold; }}
        QLabel#{REGION_NAME} {{ color: {colors.accent}; font-size: 10px; font-weight: bold; }}
        QLabel#{SMALL_NAME} {{ font-size: 10px; }}
        QLabel[hangar="{exec_hangar.LIGHT_GREEN}"] {{
            background: {NOMINAL_COLOR}; border: 1px solid {NOMINAL_COLOR}; border-radius: 6px;
        }}
        QLabel[hangar="{exec_hangar.LIGHT_RED}"] {{
            background: {WARNING_COLOR}; border: 1px solid {WARNING_COLOR}; border-radius: 6px;
        }}
        QLabel[hangar="{exec_hangar.LIGHT_EMPTY}"] {{
            background: transparent; border: 1px solid {colors.secondary}; border-radius: 6px;
        }}
        QLabel#{HEADING_NAME} {{ color: {colors.accent}; {heading_css(colors)} }}
        QLabel#{MAKER_NAME} {{ color: {colors.accent}; font-size: 15px; {heading_css(colors, 11)} }}
        QLabel[light="{LIGHT_OFF}"] {{
            color: {colors.secondary}; border: 1px solid {colors.secondary}; {pill}
        }}
        QLabel[light="{LIGHT_NOMINAL}"] {{
            color: {NOMINAL_COLOR}; border: 1px solid {NOMINAL_COLOR}; {pill}
        }}
        QLabel[light="{LIGHT_MINOR}"] {{
            color: {colors.background}; background: {CAUTION_COLOR};
            border: 1px solid {CAUTION_COLOR}; {pill}
        }}
        QLabel[light="{LIGHT_MAJOR}"] {{
            color: {colors.background}; background: {WARNING_COLOR};
            border: 1px solid {WARNING_COLOR}; {pill}
        }}
        QLabel[tag="mode"] {{
            color: {colors.accent}; border: 1px solid {colors.accent}; {pill}
        }}
        QLabel[power="on"] {{ color: {NOMINAL_COLOR}; }}
        QLabel[power="off"] {{ color: {colors.secondary}; }}
    """


class LevelBar(QWidget):
    """A thin bar for one level: a dim track with the level filled in, in the
    level's colour (``level_color``). None draws the track alone."""

    HEIGHT = 6
    SHORTEST = 36

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level: Optional[float] = None
        self._colors = FALLBACK_COLORS
        keep_sizes(self, height=self.HEIGHT, min_width=self.SHORTEST)

    def set_level(self, level: Optional[float]) -> None:
        self.level = None if level is None else min(max(float(level), 0.0), 1.0)
        self.update()

    def set_colors(self, colors) -> None:
        self._colors = colors
        self.update()

    def fill_color(self) -> str:
        return level_color(self.level or 0.0, self._colors)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        whole = QRectF(self.rect())
        radius = whole.height() / 2
        track = QColor(self._colors.secondary)
        track.setAlpha(70)
        painter.setBrush(track)
        painter.drawRoundedRect(whole, radius, radius)
        if self.level:
            filled = QRectF(whole)
            filled.setWidth(max(whole.height(), whole.width() * self.level))
            painter.setBrush(QColor(self.fill_color()))
            painter.drawRoundedRect(filled, radius, radius)
        painter.end()


class ShieldRose(QWidget):
    """The ship from above inside its shield faces: one arc a face the game
    sends (front, back, left and right for four), each fading as the face
    drains, with its percent beside it. A healthy face is drawn in the shield
    blue in every theme (a red maker accent read as a weak shield), and a low
    one in the caution and warning colours. The ship is its own top view
    (``ship_top_views``), or an arrow for a ship with none."""

    SIZE = 178                                  # the ring's widest diameter
    SMALLEST = 110                              # ... and its narrowest
    LOWEST = 96                                 # ... and in a low drawer (landscape)
    GAP = 14                                    # degrees between two arcs
    PAD = 16                                    # room above and below for a percent
    PEN = 8
    LABEL_WIDTH = 54                            # room beside the ring for a percent

    def __init__(self, parent=None):
        super().__init__(parent)
        self.faces: tuple = ()
        self._colors = FALLBACK_COLORS
        self.class_name = ""
        self.top_view = QPixmap()
        self._scale = 1.0
        self._largest = 0
        self.set_largest(self.SIZE)

    def set_largest(self, diameter: int) -> None:
        """Draw the ring no wider than *diameter*, for a drawer with less height."""
        diameter = max(self.LOWEST, min(self.SIZE, diameter))
        if diameter != self._largest:
            self._largest = diameter
            keep_sizes(self, height=diameter + 2 * self.PAD,
                       min_width=self.SMALLEST + 2 * self.LABEL_WIDTH)
            self.update()

    def set_faces(self, faces) -> None:
        self.faces = tuple(min(max(float(face), 0.0), 1.0) for face in faces)
        self.update()

    def set_colors(self, colors) -> None:
        self._colors = colors
        self.update()

    def set_scale(self, scale: float) -> None:
        """Draw everything *scale* times as large (``sco_scale``)."""
        self._scale = scale
        self.update()

    def set_ship(self, class_name: str) -> None:
        """Show the top view of the ship *class_name* names, or the arrow."""
        class_name = class_name or ""
        if class_name == self.class_name:
            return
        self.class_name = class_name
        path = top_view_path(class_name)
        self.top_view = QPixmap(str(path)) if path is not None else QPixmap()
        self.update()

    def arcs(self) -> list[tuple[float, float]]:
        """Each face's arc as (start, span) in degrees, counter-clockwise from
        three o'clock. Four faces sit front (up), back, left and right."""
        count = len(self.faces)
        if not count:
            return []
        span = 360 / count - self.GAP
        return [(centre - span / 2, span) for centre in self._centres()]

    def _centres(self) -> tuple[float, ...]:
        count = len(self.faces)
        if count == 4:
            return (90, 270, 180, 0)
        return tuple(90 - index * 360 / count for index in range(count))

    def _diameter(self) -> float:
        """The ring's own, at the drawer's size."""
        return max(min(self.SMALLEST, self._largest), min(
            self._largest, self.width() / self._scale - 2 * self.LABEL_WIDTH))

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Drawn at the drawer's size, on a painter that makes it larger.
        painter.scale(self._scale, self._scale)
        size = self._diameter()
        centre = QPointF(self.width() / self._scale / 2, self.height() / self._scale / 2)
        radius = (size - 2 * self.PEN) / 2
        ring = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
        track = QColor(self._colors.text)
        track.setAlphaF(0.10)
        painter.setPen(QPen(track, self.PEN))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(ring)
        for (start, span), face in zip(self.arcs(), self.faces):
            colour = QColor(shield_color(face, self._colors))
            colour.setAlphaF(0.3 + 0.7 * face)
            pen = QPen(colour, self.PEN)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(ring, round(start * 16), round(span * 16))
        inner = size - 52
        if not self.top_view.isNull():
            view = self.top_view
            scale = min(inner / view.width(), inner / view.height())
            width, height = view.width() * scale, view.height() * scale
            painter.drawPixmap(QRectF(centre.x() - width / 2, centre.y() - height / 2,
                                      width, height), view, QRectF(view.rect()))
        else:
            k = inner / 46
            hull = QPolygonF([centre + QPointF(0, -12 * k), centre + QPointF(8 * k, 10 * k),
                              centre + QPointF(0, 5 * k), centre + QPointF(-8 * k, 10 * k)])
            painter.setPen(QPen(QColor(self._colors.text), 2))
            painter.drawPolygon(hull)
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() / self._scale * 0.85)
        painter.setFont(font)
        out = radius + self.PEN / 2 + 4
        for angle, face in zip(self._centres(), self.faces):
            spot = _label_spot(centre, out, angle, self.LABEL_WIDTH, self.PAD)
            painter.setPen(QColor(shield_color(face, self._colors)))
            painter.drawText(spot, Qt.AlignmentFlag.AlignCenter, percent(face))
        painter.end()


def _label_spot(centre: QPointF, out: float, angle: float, width: float,
                height: float) -> QRectF:
    """The box a face's percent sits in, just outside the ring at *angle*."""
    radians = math.radians(angle)
    dx, dy = math.cos(radians), -math.sin(radians)
    x = centre.x() + dx * (out + width / 2 * abs(dx))
    y = centre.y() + dy * (out + height / 2 * abs(dy))
    return QRectF(x - width / 2, y - height / 2, width, height)


def _repolish(widget: QWidget) -> None:
    """Apply the style sheet again after a dynamic property changed."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)


class _PlainLabel(QLabel):
    """A label that never reads its text as HTML. The telemetry tabs show
    names the feed sends (ship, location, shard), and any program on the PC
    could serve that port, so its text is shown as it is."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)


def power_across() -> int:
    """How many power systems the Ship tab puts side by side: two, or one in a
    language whose words need more for two than the drawer has. In Spanish,
    French and Portuguese they took the tab's whole right side out of it.
    Measured in the app's own font, so a window that is wider, or drawn larger,
    shows them as the drawer does."""
    width = QFontMetrics(QGuiApplication.font()).horizontalAdvance
    names = [width(tr(f"sco.telemetry_power_{name}")) for name in POWER_SYSTEMS]
    states = max(width(tr("sco.telemetry_on")), width(tr("sco.telemetry_off_state")))
    needs = max(names[::2]) + max(names[1::2]) + 2 * states + 3 * POWER_GAP
    return 2 if needs <= DRAWER_ROOM else 1


def breakable(name: str) -> str:
    """A player's *name* with places to go on to the next line (zero-width
    spaces): after its underscores and dashes, and anywhere in a longer part.
    It is one word, and a long one took the tab's right side out of the
    drawer."""
    if len(name) <= NAME_PART_LENGTH:
        return name
    parts = re.split(r"(?<=[_-])", name)
    return ZERO_WIDTH_SPACE.join(
        ZERO_WIDTH_SPACE.join(part) if len(part) > NAME_PART_LENGTH else part for part in parts)


def _secondary(text: str = "") -> QLabel:
    label = _PlainLabel(text)
    label.setProperty("role", "secondary")
    return label


class _Readouts:
    """A grid of rows, each a caption on the left and its value on the right,
    keyed by name so they can be filled and worded again."""

    def __init__(self, names, caption_key: Callable[[str], str]):
        self.layout = QGridLayout()
        self.layout.setHorizontalSpacing(10)
        self.layout.setVerticalSpacing(ROW_GAP)
        self.layout.setColumnStretch(1, 1)
        set_ruled(self.layout)
        self._caption_key = caption_key
        self.captions: dict[str, QLabel] = {}
        self.values: dict[str, QLabel] = {}
        for row, name in enumerate(names):
            caption, value = _secondary(), _PlainLabel(DASH)
            value.setWordWrap(True)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.layout.addWidget(caption, row, 0)
            self.layout.addWidget(value, row, 1)
            self.captions[name] = caption
            self.values[name] = value

    def retranslate(self) -> None:
        for name, caption in self.captions.items():
            caption.setText(tr(self._caption_key(name)))

    def set(self, name: str, text: str) -> None:
        self.values[name].setText(text or DASH)


class MakerHeader(QWidget):
    """A maker theme's header (#715), on top of the Ship tab: its logo and
    name. Hidden in the app themes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 2)
        row.setSpacing(10)
        self.logo = _PlainLabel()
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name = _PlainLabel()
        self.name.setObjectName(MAKER_NAME)
        self.name.setWordWrap(True)          # a wide font's long name
        names.addWidget(self.name)
        row.addLayout(names, 1)
        self.logo_file = ""
        self.hide()

    def set_colors(self, colors) -> bool:
        """Shows the theme's maker, or hides while it has none. True when
        it shows."""
        maker = getattr(colors, "maker_id", "")
        self.setVisible(bool(maker))
        if not maker:
            return False
        self.name.setText(colors.maker_name)
        if colors.logo != self.logo_file:
            self.logo_file = colors.logo
            self.logo.setPixmap(self._logo_pixmap(colors.logo))
        return True

    def set_scale(self, _scale: float) -> None:
        """The logo again, for the size its page is drawn at (``sco_scale``)."""
        if self.logo_file:
            self.logo.setPixmap(self._logo_pixmap(self.logo_file))

    def _logo_pixmap(self, logo: str) -> QPixmap:
        """The logo within MAKER_LOGO_WIDTH by MAKER_LOGO_HEIGHT, times the
        page's scale, sharp on this screen."""
        pixmap = QPixmap(str(get_resource_path(logo)))
        if pixmap.isNull():
            return pixmap
        ratio = self.devicePixelRatioF()
        times = ratio * scale_of(self)
        width, height = fit_logo(pixmap.width(), pixmap.height(),
                                 MAKER_LOGO_WIDTH * times, MAKER_LOGO_HEIGHT * times)
        pixmap = pixmap.scaled(round(width), round(height),
                               Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        pixmap.setDevicePixelRatio(ratio)
        return pixmap


class _TelemetrySection(QWidget):
    """What the three tabs share: a message line that says why there is
    nothing to show, over a scroll area of cards, and under them the gear that
    picks which readings show (4.0.0)."""

    # The tab's name in READINGS (and SECTION_ICONS).
    TAB = ""

    # The player changed which readings show, through this tab's gear: the
    # whole hidden set, every tab's ids included.
    readings_changed = pyqtSignal(object)
    # The list the gear opens is closed again.
    picker_closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.status = STATUS_OFF
        self.snapshot: Optional[TelemetrySnapshot] = None
        self._colors = FALLBACK_COLORS
        self._hidden: frozenset = frozenset()
        # The widgets that show with a reading (or a group: with any of its
        # readings), and the lists the gear opened: over the tab, or in it.
        self._parts: dict[str, list[QWidget]] = {}
        self._popup: Optional[ReadingsPopup] = None
        self._picks: Optional[ReadingsPicks] = None
        outer = StripBox(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(CARD_GAP)
        self._message = _secondary()
        self._message.setWordWrap(True)
        outer.addWidget(self._message)
        self._gear = GearButton()
        self._gear.setProperty(PC_ONLY, True)   # what it opens can be a popup, on the PC
        self._gear.clicked.connect(self._on_gear)
        self._gear.setToolTip(tr("sco.readings_choose"))
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        # The readings, in the blocks a wide window lays out side by side.
        self._body = Blocks()
        self._scroll.setWidget(self._body)
        outer.addWidget(self._scroll, 1)
        outer.addStretch()                      # under the message, which is there without them
        self._foot = QHBoxLayout()
        self._foot.addStretch()
        self._foot.addWidget(self._gear)
        outer.addLayout(self._foot)
        self._bars: list[LevelBar] = []
        self._roses: list[ShieldRose] = []

    def strip(self) -> Strip:
        """The tab in the drawer's landscape."""
        return Strip(self, Readings(self, self._message, self._gear, self._scroll, self._body),
                     turned=self._turned)

    def _turned(self, _lies: bool) -> None:
        """In landscape or no longer: the gear opens its list elsewhere."""
        self._show_picks(False)

    def block(self, boxed: bool = False, **look) -> CardBox:
        """A new card under the last one: the layout its readings go in. It
        shows while any of them does. *look*: what is not as with the others."""
        card = Card(**{"headed": True, "ruled": True, "spacing": HEAD_GAP, "over": EDGE,
                       "under": EDGE, **look})
        self._body.add_block(card, boxed)
        return card.box

    def group(self, **look) -> tuple[QWidget, CardBox]:
        """A card that shows only while it has something, which ``fill``
        says: its box and the layout to fill."""
        box = self.block(boxed=True, **look)
        return box.parentWidget(), box

    @staticmethod
    def heading(layout) -> QLabel:
        label = _PlainLabel()
        label.setObjectName(HEADING_NAME)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def bar_grid(self, names, caption_key: Callable[[str], str], layout):
        """One row a level: its label, the bar, its figure."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(ROW_GAP)
        grid.setColumnStretch(1, 1)
        set_ruled(grid)
        captions, bars, figures = {}, {}, {}
        for row, name in enumerate(names):
            caption, bar, figure = _secondary(), LevelBar(), _PlainLabel(DASH)
            figure.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            keep_sizes(figure, min_width=40)
            grid.addWidget(caption, row, 0)
            grid.addWidget(bar, row, 1)
            grid.addWidget(figure, row, 2)
            captions[name], bars[name], figures[name] = caption, bar, figure
            self._bars.append(bar)
        layout.addLayout(grid)
        return captions, bars, figures, caption_key

    # -- what MainWindow calls ---------------------------------------------

    def set_status(self, status: str) -> None:
        self.status = status if status in STATUSES else STATUS_OFF
        self.refresh()

    def set_state(self, snapshot: Optional[TelemetrySnapshot]) -> None:
        self.snapshot = snapshot
        self.refresh()

    def set_scale(self, scale: float) -> None:
        """The readouts' look for a tab drawn *scale* times as large."""
        self.setStyleSheet(scaled_css(section_style(self._colors), scale))

    def apply_colors(self, colors) -> None:
        self._colors = colors
        self.set_scale(scale_of(self))
        for widget in self._bars + self._roses:
            widget.set_colors(colors)
        if self._popup is not None:
            self._popup.apply_colors(colors)

    def retranslate_ui(self) -> None:
        self._gear.setToolTip(tr("sco.readings_choose"))
        for picks in self._opened():
            picks.retranslate_ui()
        self.refresh()

    # -- which readings show ------------------------------------------------

    def _opened(self) -> list:
        """The lists the gear opened so far."""
        return [picks for picks in (self._popup, self._picks) if picks is not None]

    def set_hidden_readings(self, hidden) -> None:
        """The readings hidden (``reading_id``s of any tab; this one reads
        its own)."""
        hidden = frozenset(hidden)
        for picks in self._opened():
            picks.tree.set_hidden(hidden)
        if hidden == self._hidden:
            return
        self._hidden = hidden
        self.refresh()

    @property
    def hidden_readings(self) -> frozenset:
        return self._hidden

    def picked(self, group: str, row: str = "") -> bool:
        """Whether a reading shows; a group shows while any of its readings
        does."""
        if row:
            return reading_id(self.TAB, group, row) not in self._hidden
        return any(leaf not in self._hidden for leaf in group_leaves(self.TAB, group))

    def register(self, group: str, row: str, *widgets: QWidget) -> None:
        """*widgets* show with that reading (with the group when *row* is "")."""
        self._parts.setdefault(reading_id(self.TAB, group, row), []).extend(widgets)

    def register_rows(self, group: str, *by_row: dict) -> None:
        """Each row's widgets in *by_row* (dicts keyed by row) show with it."""
        for widgets in by_row:
            for row, widget in widgets.items():
                self.register(group, row, widget)

    def all_hidden(self) -> bool:
        return all(leaf in self._hidden for leaf in tab_leaves(self.TAB))

    def _apply_picks(self) -> None:
        for name, widgets in self._parts.items():
            tab, group, *row = name.split(".")
            shown = self.picked(group, row[0] if row else "")
            for widget in widgets:
                widget.setVisible(shown)
        self._body.sync_shown()

    def _on_gear(self, on: bool) -> None:
        """This tab's readings to tick: over the gear, in the tab itself. A list of its
        own over the tab has them where that would leave the readings no room: in
        landscape, and in a window that draws them as large as they fit."""
        apart = self.layout().plan is not None or getattr(self.window(), "scaling", False)
        self._show_picks(on and not apart)
        if on and apart:
            self._gear.setChecked(True)
            self.open_picker()

    def _show_picks(self, on: bool) -> None:
        if on and self._picks is None:
            self._picks = ReadingsPicks(self.TAB)
            self._picks.tree.changed.connect(self._on_picked)
            self.layout().insertWidget(self.layout().indexOf(self._foot), self._picks)
            scale_widgets(self._picks, scale_of(self))
        if self._picks is not None:
            self._picks.tree.set_hidden(self._hidden)
            self._picks.setVisible(on)
        self._gear.setChecked(on)

    def _on_popup_closed(self) -> None:
        self._gear.setChecked(False)
        self.picker_closed.emit()

    def open_picker(self, corner: Optional[QPoint] = None,
                    beside: Optional[QWidget] = None) -> None:
        """This tab's readings to tick, in a list of their own under the gear, or over
        it where the screen ends. A page of the cockpit shows them for its own gear,
        whose *corner* on the desktop that is and the widget it is on (*beside*)."""
        if self._popup is None:
            self._popup = ReadingsPopup(self.TAB, self._gear)
            self._popup.apply_colors(self._colors)
            self._popup.tree.changed.connect(self._on_picked)
            self._popup.closed.connect(self._on_popup_closed)
        self._popup.tree.set_hidden(self._hidden)
        self._popup.retranslate_ui()
        # As large as the tab, but no taller than its window, down to the size
        # it has in the drawer.
        beside = beside or self
        window = beside.window()
        draw_at(self._popup, max(1.0, min(
            scale_of(beside), window_scale(window.width(), window.height()))))
        lay_out_now(self._popup)
        width = self._popup.minimumWidth()
        self._popup.resize(width, self._popup.layout().totalHeightForWidth(width))
        gear = 0 if corner else self._gear.height()
        corner = corner or self._gear.mapToGlobal(self._gear.rect().bottomRight())
        screen, y = beside.screen().availableGeometry(), corner.y() + 2
        if y + self._popup.height() > screen.bottom() + 1:
            y = max(screen.top(), corner.y() - 1 - gear - self._popup.height())
        self._popup.move(corner.x() - self._popup.width(), y)
        self._popup.show()

    def _on_picked(self, hidden) -> None:
        self.set_hidden_readings(hidden)
        self.readings_changed.emit(self._hidden)

    # -- what each tab fills -----------------------------------------------

    def message_text(self) -> str:
        """Why there is nothing to show, or "" when there is."""
        key = STATUS_MESSAGES.get(self.status)
        return tr(key) if key else ""

    def refresh(self) -> None:
        message = self.message_text()
        if not message and self.all_hidden():
            message = tr("sco.readings_all_hidden")
        self._message.setText(message)
        self._message.setVisible(bool(message))
        self._scroll.setVisible(not message)
        if not message:
            self.fill()
            self._apply_picks()

    def fill(self) -> None:  # pragma: no cover - each tab has its own
        raise NotImplementedError

    @property
    def message(self) -> str:
        """The message line's text while it shows, else ""."""
        return self._message.text() if not self._message.isHidden() else ""


class ShipSection(_TelemetrySection):
    """The ship the player is in."""

    TAB = "ship"
    STATE_PARTS = ("landed", "gear", "lights", "doors", "decoys", "noise")
    QUANTUM_ROWS = ("arrives", "distance")
    QUANTUM_BARS = ("spool", "calibration")
    QUANTUM_UNDER_WAY = ("aligning", "traveling", "cooldown")
    # The Loadout group (5.0.0): the loadout Battlestations has for the hull.
    LOADOUT_ROWS = ("guns", "missiles", "shield", "hull")
    # Each row's two readouts, laid out in two columns as Power is.
    LOADOUT_CELLS = {"guns": ("dps", "range"), "missiles": ("missiles", "salvo"),
                     "shield": ("shield", "regen"), "hull": ("hull", "armor")}

    def __init__(self, parent=None):
        super().__init__(parent)
        head = self.block(headed=False, ruled=False, spacing=2)
        self._maker = MakerHeader()
        head.addWidget(self._maker)
        top = QHBoxLayout()
        self._name = _PlainLabel()
        self._name.setObjectName(TITLE_NAME)
        self._name.setWordWrap(True)
        top.addWidget(self._name, 1)
        self._mode = _PlainLabel()
        self._mode.setProperty("tag", "mode")
        self._mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self._mode, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(top)

        flight = QHBoxLayout()
        speed_box = QVBoxLayout()
        speed_box.setSpacing(0)
        self._speed = _PlainLabel(DASH)
        self._speed.setObjectName(BIG_NAME)
        speed_box.addWidget(self._speed)
        self._speed_caption = _secondary()
        speed_box.addWidget(self._speed_caption)
        flight.addLayout(speed_box)
        flight.addStretch()
        shields_box = QVBoxLayout()
        shields_box.setSpacing(0)
        shields_box.addStretch()
        self._shields = _PlainLabel(DASH)
        self._shields.setObjectName(TITLE_NAME)
        self._shields.setAlignment(Qt.AlignmentFlag.AlignRight)
        shields_box.addWidget(self._shields)
        self._shields_caption = _secondary()
        self._shields_caption.setAlignment(Qt.AlignmentFlag.AlignRight)
        shields_box.addWidget(self._shields_caption)
        shields_box.addStretch()
        flight.addLayout(shields_box)
        head.addLayout(flight)
        self._rose = ShieldRose()
        self._roses.append(self._rose)
        head.addWidget(self._rose)
        self.register("header", "name", self._name)
        self.register("speed", "speed", self._speed)
        self.register("speed", "", self._speed_caption)
        self.register("shields", "total", self._shields, self._shields_caption)

        self._levels = self.bar_grid(LEVEL_BARS, lambda name: f"sco.telemetry_level_{name}",
                                     self.block())
        self.register_rows("levels", *self._levels[:3])

        self._lights_box, lights = self.group()
        self._lights_heading = self.heading(lights)
        self._lights_grid = QGridLayout()
        self._lights_grid.setSpacing(4)
        lights.addLayout(self._lights_grid)
        self._lights: dict[str, QLabel] = {}

        state = self.block()
        self._state_heading = self.heading(state)
        self._state = _PlainLabel(DASH)
        self._state.setWordWrap(True)
        state.addWidget(self._state)
        self.register("state", "", self._state_heading, self._state)

        self._quantum_box, quantum = self.group()
        self._quantum_heading = self.heading(quantum)
        self._quantum = _Readouts(self.QUANTUM_ROWS, lambda name: f"sco.telemetry_quantum_{name}")
        quantum.addLayout(self._quantum.layout)
        self._quantum_bars = self.bar_grid(
            self.QUANTUM_BARS, lambda name: f"sco.telemetry_quantum_{name}", quantum)
        self.register_rows("quantum", self._quantum.captions, self._quantum.values,
                           *self._quantum_bars[:3])

        power = self.block()
        self._power_heading = self.heading(power)
        self._power_grid = QGridLayout()
        self._power_grid.setHorizontalSpacing(POWER_GAP)
        self._power_grid.setVerticalSpacing(ROW_GAP)
        self._power: dict[str, tuple[QLabel, QLabel]] = {}
        self._power_across = 0
        for name in POWER_SYSTEMS:
            caption, value = _secondary(), _PlainLabel(DASH)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._power[name] = (caption, value)
            self.register("power", name, caption, value)
        power.addLayout(self._power_grid)
        self.register("power", "", self._power_heading)

        self._loadout = None
        self._link_color = ""
        self._loadout_box, loadout = self.group()
        self._loadout_heading = self.heading(loadout)
        self._loadout_source = _secondary()
        self._loadout_source.setWordWrap(True)
        loadout.addWidget(self._loadout_source)
        # Fixed words with a link, never a name from Battlestations: those go
        # in plain labels.
        self._loadout_hint = QLabel()
        self._loadout_hint.setObjectName(LOADOUT_HINT_NAME)
        self._loadout_hint.setTextFormat(Qt.TextFormat.RichText)
        self._loadout_hint.setOpenExternalLinks(True)
        self._loadout_hint.setWordWrap(True)
        self._loadout_hint.setProperty("role", "secondary")
        loadout.addWidget(self._loadout_hint)
        self._loadout_grid = QGridLayout()
        self._loadout_grid.setHorizontalSpacing(10)
        self._loadout_grid.setVerticalSpacing(2)
        self._loadout_cells: dict[str, tuple[QLabel, QLabel]] = {}
        for row, name in enumerate(self.LOADOUT_ROWS):
            for column, cell in enumerate(self.LOADOUT_CELLS[name]):
                caption, value = _secondary(), _PlainLabel(DASH)
                self._loadout_grid.addWidget(caption, row, column * 2)
                self._loadout_grid.addWidget(value, row, column * 2 + 1)
                self._loadout_cells[cell] = (caption, value)
        loadout.addLayout(self._loadout_grid)
        loadout.addSpacing(6)
        self._weapons_caption = _secondary()
        loadout.addWidget(self._weapons_caption)
        self._weapons_grid = QGridLayout()
        self._weapons_grid.setHorizontalSpacing(10)
        self._weapons_grid.setVerticalSpacing(ROW_GAP)
        self._weapons_grid.setColumnStretch(0, 1)
        set_ruled(self._weapons_grid)
        loadout.addLayout(self._weapons_grid)
        self._weapon_labels: list[QLabel] = []

        self.refresh()

    def strip(self) -> Strip:
        return Strip(self, Readings(self, self._message, self._gear, self._scroll, self._body,
                                    fit=self._fit_ring), turned=self._turned)

    def _turned(self, lies: bool) -> None:
        super()._turned(lies)
        if not lies:
            self._rose.set_largest(self._rose.SIZE)

    def _fit_ring(self, height: int) -> None:
        """The shield ring as large as *height* leaves room for under the speed."""
        if not self._rose.isHidden():
            head = self._body.blocks[0].layout().sizeHint().height() - self._rose.height()
            self._rose.set_largest(height - head - 2 * self._rose.PAD)

    def set_loadout(self, loadout) -> None:
        """The loadout Battlestations has for the hull the player is in
        (``battlestations.ShipLoadout``), or None to show none."""
        if loadout == self._loadout:
            return
        self._loadout = loadout
        self.refresh()

    def apply_colors(self, colors) -> None:
        super().apply_colors(colors)
        self._maker.set_colors(colors)
        self._link_color = colors.accent
        self._body.sync_shown()                 # it can be all that shows there
        self.refresh()

    def message_text(self) -> str:
        message = super().message_text()
        if message:
            return message
        if self.snapshot is None or self.snapshot.ship is None:
            return tr("sco.telemetry_no_ship")
        return ""

    def fill(self) -> None:
        # Only called once message_text() found a ship.
        assert self.snapshot is not None and self.snapshot.ship is not None
        ship = self.snapshot.ship
        self._name.setText(" ".join(part for part in (ship.manufacturer, ship.name) if part)
                           or ship.class_name or DASH)
        self._mode.setText((ship.master_mode or "").upper())
        self._mode.setVisible(bool(ship.master_mode) and self.picked("header", "mode"))
        speed = number(ship.speed, 0, "m/s")
        # The caption under the speed names what it shows (#681): the speed's
        # own unit is already on the big figure, so an "m/s" here read as the
        # G-force's unit.
        g_force = ship.g_force if self.picked("speed", "g_force") else None
        if g_force is not None:
            speed_caption = tr("sco.telemetry_g_force", g=f"{g_force:.1f}")
        elif self.picked("speed", "speed"):
            speed_caption = tr("sco.readings_speed")
        else:
            speed_caption = DASH
        top = self._top_speed_text(ship)
        if top:
            speed_caption = top if speed_caption == DASH else f"{speed_caption}\n{top}"
        self._speed.setText(speed)
        self._speed_caption.setText(speed_caption)
        self._shields.setText(percent(ship.shields))
        self._shields_caption.setText(self._shield_caption(ship))
        self._rose.set_faces(ship.shield_faces)
        self._rose.set_ship(ship.class_name)
        self._rose.setVisible(bool(ship.shield_faces) and self.picked("shields", "faces"))
        captions, bars, figures, caption_key = self._levels
        for name in LEVEL_BARS:
            level = getattr(ship, name)
            captions[name].setText(tr(caption_key(name)))
            bars[name].set_level(level)
            figures[name].setText(percent(level))
        self._fill_loadout()
        self._lights_heading.setText(tr("sco.telemetry_lights"))
        self._fill_lights(ship.lights)
        self._state_heading.setText(tr("sco.telemetry_ship_state"))
        shown = [part for part in self.STATE_PARTS if self.picked("state", part)]
        self._state.setText(self.state_text(ship, shown))
        self._fill_quantum(ship)
        self._power_heading.setText(tr("sco.telemetry_power"))
        powered = dict(ship.power)
        for name, (caption, value) in self._power.items():
            caption.setText(tr(f"sco.telemetry_power_{name}"))
            on = powered.get(name)
            value.setText(DASH if on is None else tr("sco.telemetry_on" if on else
                                                     "sco.telemetry_off_state"))
            state = "" if on is None else ("on" if on else "off")
            if value.property("power") != state:
                value.setProperty("power", state)
                _repolish(value)

    def refresh(self) -> None:
        self._place_power(power_across())
        super().refresh()

    def _place_power(self, across: int) -> None:
        """*across* of the power systems on each row. One to a row reads as the
        other readouts do, its word at the right edge."""
        if across == self._power_across:
            return
        self._power_across = across
        set_ruled(self._power_grid, across == 1)
        for column in range(1, 4, 2):           # the words' own
            self._power_grid.setColumnStretch(column, int(column < 2 * across))
        for index, (caption, value) in enumerate(self._power.values()):
            row, column = divmod(index, across)
            for part, label in enumerate((caption, value)):
                self._power_grid.removeWidget(label)
                self._power_grid.addWidget(label, row, column * 2 + part)

    @classmethod
    def state_text(cls, ship, shown=None) -> str:
        """The ship's state in a line: flying or landed, gear, lights, doors,
        countermeasures (quantum travel has its own group). Only the
        ``STATE_PARTS`` in *shown* (all when None)."""
        shown = set(cls.STATE_PARTS if shown is None else shown)
        parts = []
        if "landed" in shown and ship.landed is not None:
            parts.append(tr("sco.telemetry_landed" if ship.landed else "sco.telemetry_flying"))
        if "gear" in shown and ship.gear in ("deployed", "deploying"):
            parts.append(tr("sco.telemetry_gear_down"))
        elif "gear" in shown and ship.gear in ("retracted", "retracting"):
            parts.append(tr("sco.telemetry_gear_up"))
        if "lights" in shown and ship.lights_on is not None:
            parts.append(tr("sco.telemetry_lights_on" if ship.lights_on
                            else "sco.telemetry_lights_off"))
        if "doors" in shown and ship.doors_locked is not None:
            parts.append(tr("sco.telemetry_doors_locked" if ship.doors_locked
                            else "sco.telemetry_doors_unlocked"))
        if "decoys" in shown and ship.decoys is not None:
            parts.append(tr("sco.telemetry_decoys", count=ship.decoys))
        if "noise" in shown and ship.noise is not None:
            parts.append(tr("sco.telemetry_noise", count=ship.noise))
        return "  ·  ".join(parts) or DASH

    @classmethod
    def quantum_heading(cls, ship) -> str:
        """``Quantum travel → Hurston``: what the drive does, and where to."""
        if ship.quantum_state not in cls.QUANTUM_UNDER_WAY:
            return tr("sco.telemetry_quantum_drive")
        text = tr(f"sco.telemetry_quantum_{ship.quantum_state}")
        if ship.quantum_destination and ship.quantum_state != "cooldown":
            text += f" → {ship.quantum_destination}"
        return text

    def _top_speed_text(self, ship) -> str:
        """``of 226 SCM``: the loadout's top speed in the mode flown (NAV in
        NAV mode, else SCM), or "" without one."""
        loadout = self._loadout
        if loadout is None or not self.picked("speed", "top"):
            return ""
        nav = (ship.master_mode or "").casefold() == "nav"
        top = loadout.nav if nav else loadout.scm
        if top is None:
            return ""
        return tr("sco.telemetry_top_speed", speed=number(top), mode="NAV" if nav else "SCM")

    def _shield_caption(self, ship) -> str:
        """``Shields`` over ``4,320 / 6,000 HP`` with the loadout's shield
        pool, else ``Shields``."""
        name = tr("sco.telemetry_shields")
        loadout = self._loadout
        if loadout is None or loadout.shield_hp is None or ship.shields is None \
                or not self.picked("shields", "hp"):
            return name
        pool = tr("sco.telemetry_shield_hp", now=number(loadout.shield_hp * ship.shields),
                  most=number(loadout.shield_hp))
        return f"{name}\n{pool}"

    def _fill_loadout(self) -> None:
        """The Loadout group: the saved loadout's name or Stock fit, the
        totals and one line per weapon. Hidden without an answer."""
        loadout = self._loadout
        shown = loadout is not None and self.picked("loadout")
        self._loadout_box.setVisible(shown)
        if not shown:
            return
        self._loadout_heading.setText(tr("sco.loadout_heading"))
        if loadout.saved:
            source = tr("sco.loadout_saved", name=loadout.name or tr("sco.loadout_unnamed"))
        else:
            source = tr("sco.loadout_stock")
        self._loadout_source.setText(source)
        self._loadout_source.setVisible(self.picked("loadout", "source"))
        hint = not loadout.saved and self.picked("loadout", "source")
        self._loadout_hint.setVisible(hint)
        if hint:
            self._loadout_hint.setText(
                f'<a href="{html_escape(loadout.build_url())}" '
                f'style="color: {self._link_color or "inherit"};">'
                f'{html_escape(tr("sco.loadout_hint"))}</a>')
        reach = gun_range(loadout)
        values = {
            "dps": number(loadout.gun_dps) if loadout.guns else "",
            "range": distance_text(reach) if reach else "",
            "missiles": str(loadout.missiles) if loadout.missiles else "",
            "salvo": number(loadout.missile_salvo) if loadout.missiles else "",
            "shield": tr("sco.loadout_hp", hp=number(loadout.shield_hp))
            if loadout.shield_hp is not None else "",
            "regen": tr("sco.loadout_regen_value", regen=number(loadout.shield_regen))
            if loadout.shield_hp is not None and loadout.shield_regen is not None else "",
            "hull": tr("sco.loadout_hp", hp=number(loadout.hull_hp))
            if loadout.hull_hp is not None else "",
            "armor": number(loadout.armor_hp) if loadout.armor_hp is not None else "",
        }
        for name in self.LOADOUT_ROWS:
            picked = self.picked("loadout", name)
            for cell in self.LOADOUT_CELLS[name]:
                caption, value = self._loadout_cells[cell]
                caption.setText(tr(f"sco.loadout_{cell}"))
                value.setText(values[cell])
                cell_shown = picked and bool(values[cell])
                caption.setVisible(cell_shown)
                value.setVisible(cell_shown)
        weapons = loadout.weapons if self.picked("loadout", "weapons") else ()
        self._weapons_caption.setVisible(bool(weapons))
        self._weapons_caption.setText(tr("sco.readings_loadout_weapons"))
        self._fill_weapons(weapons)

    def _fill_weapons(self, weapons) -> None:
        """One line a weapon: ``2× S3 CF-337 Panther Repeater`` and its range
        (a missile's lock range), its alpha and magazine in the tooltip; the
        labels made again only when the count changes."""
        needed = len(weapons) * 2
        while len(self._weapon_labels) < needed:
            name, reach = _secondary(), _PlainLabel()
            name.setWordWrap(True)
            reach.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            row = len(self._weapon_labels) // 2
            self._weapons_grid.addWidget(name, row, 0)
            self._weapons_grid.addWidget(reach, row, 1)
            self._weapon_labels.extend((name, reach))
        for index, label in enumerate(self._weapon_labels):
            label.setVisible(index < needed)
        for row, weapon in enumerate(weapons):
            name, reach = self._weapon_labels[row * 2: row * 2 + 2]
            size = f"S{weapon.size} " if weapon.size else ""
            name.setText(tr("sco.loadout_weapon", count=weapon.count, size=size,
                            name=weapon.name))
            text = distance_text(weapon.range) if weapon.range else ""
            if text and weapon.kind == MISSILE:
                text = tr("sco.loadout_lock", range=text)
            reach.setText(text)
            tip = tr("sco.loadout_alpha", alpha=number(weapon.alpha))
            if weapon.ammo:
                tip = f"{tip} · {tr('sco.loadout_ammo', rounds=number(weapon.ammo))}"
            name.setToolTip(tip)
            reach.setToolTip(tip)

    def _fill_quantum(self, ship) -> None:
        """The quantum group, while a jump is spooling, under way or cooling
        down."""
        spooling = bool(ship.quantum_spool)
        shown = ((ship.quantum_state in self.QUANTUM_UNDER_WAY or spooling)
                 and self.picked("quantum"))
        self._quantum_box.setVisible(shown)
        if not shown:
            return
        self._quantum_heading.setText(self.quantum_heading(ship))
        self._quantum.retranslate()
        traveling = ship.quantum_state == "traveling"
        self._quantum.set("arrives", duration_text(ship.quantum_eta_s) if traveling else "")
        self._quantum.set("distance", distance_text(ship.quantum_distance_m))
        captions, bars, figures, caption_key = self._quantum_bars
        for name in self.QUANTUM_BARS:
            level = getattr(ship, f"quantum_{name}")
            captions[name].setText(tr(caption_key(name)))
            bars[name].set_level(level)
            figures[name].setText(percent(level))

    def _fill_lights(self, lights) -> None:
        names = [name for name, _ in lights]
        if list(self._lights) != names:
            for label in self._lights.values():
                self._lights_grid.removeWidget(label)
                label.deleteLater()
            self._lights = {}
            for index, name in enumerate(names):
                label = _PlainLabel(name)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                row, column = divmod(index, LIGHTS_PER_ROW)
                self._lights_grid.addWidget(label, row, column)
                self._lights[name] = label
        for name, state in lights:
            label = self._lights[name]
            if label.property("light") != state:
                label.setProperty("light", state)
                _repolish(label)
        self._lights_box.setVisible(bool(lights) and self.picked("lights"))


class PlayerSection(_TelemetrySection):
    """The player: wallet, where they are, vitals, body and outside."""

    TAB = "player"

    WHERE_ROWS = ("where", "zone", "seat")
    CONTRACT_ROWS = ("from", "now", "done", "ends")
    BODY_ROWS = ("heart_rate", "body_temperature", "gravity", "crime_stat")
    OUTSIDE_ROWS = ("air", "temperature", "radiation")

    def __init__(self, parent=None):
        super().__init__(parent)
        head = self.block(headed=False, ruled=False, spacing=0, main=True)
        self._maker = MakerHeader()
        head.addWidget(self._maker)
        top, names = QHBoxLayout(), QVBoxLayout()
        names.setSpacing(2)
        self._name = _PlainLabel()
        self._name.setObjectName(TITLE_NAME)
        self._name.setWordWrap(True)
        names.addWidget(self._name)
        self._wallet_caption = _secondary()
        names.addWidget(self._wallet_caption)
        top.addLayout(names, 1)
        self._mode = _PlainLabel()
        self._mode.setProperty("tag", "mode")
        self._mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self._mode, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(top)
        self._wallet = _PlainLabel(DASH)
        self._wallet.setObjectName(BIG_NAME)
        head.addWidget(self._wallet)
        self._where = _Readouts(self.WHERE_ROWS, lambda name: f"sco.telemetry_{name}")
        self.block(headed=False).addLayout(self._where.layout)
        self._contract_box, contract = self.group()
        self._contract_heading = self.heading(contract)
        self._contract_title = _PlainLabel()
        self._contract_title.setWordWrap(True)
        contract.addWidget(self._contract_title)
        self._contract = _Readouts(self.CONTRACT_ROWS,
                                   lambda name: f"sco.telemetry_contract_{name}")
        contract.addLayout(self._contract.layout)
        vitals = self.block()
        self._vitals_heading = self.heading(vitals)
        self._vitals = self.bar_grid(VITAL_BARS, lambda name: f"sco.telemetry_vital_{name}",
                                     vitals)
        body = self.block()
        self._body_heading = self.heading(body)
        self._body_rows = _Readouts(self.BODY_ROWS, lambda name: f"sco.telemetry_{name}")
        body.addLayout(self._body_rows.layout)
        outside = self.block()
        self._outside_heading = self.heading(outside)
        self._outside = _Readouts(self.OUTSIDE_ROWS, lambda name: f"sco.telemetry_{name}")
        outside.addLayout(self._outside.layout)
        self.register("wallet", "", self._wallet, self._wallet_caption)
        for group, rows in (("where", self._where), ("body", self._body_rows),
                            ("outside", self._outside)):
            self.register_rows(group, rows.captions, rows.values)
        self.register_rows("contract", *({name: widgets[name] for name in ("from", "now")}
                                         for widgets in (self._contract.captions,
                                                         self._contract.values)))
        self.register_rows("vitals", *self._vitals[:3])
        for group, heading in (("vitals", self._vitals_heading), ("body", self._body_heading),
                               ("outside", self._outside_heading)):
            self.register(group, "", heading)
        self.refresh()

    def message_text(self) -> str:
        message = super().message_text()
        if message:
            return message
        if self.snapshot is None or self.snapshot.player is None:
            return tr("sco.telemetry_waiting_player")
        return ""

    def fill(self) -> None:
        # Only called once message_text() found the player.
        assert self.snapshot is not None and self.snapshot.player is not None
        player = self.snapshot.player
        self._name.setText(breakable(player.name))
        self._name.setVisible(bool(player.name) and self.picked("header", "name"))
        mode = player.operator_mode
        self._mode.setText(tr(f"sco.telemetry_operator_{mode}").upper() if mode else "")
        self._mode.setVisible(bool(mode) and self.picked("header", "mode"))
        self._fill_contract(player.contract, self.snapshot.game_time_ms)
        self._wallet.setText(DASH if player.wallet is None else f"{player.wallet:,} aUEC")
        self._wallet_caption.setText(tr("sco.telemetry_wallet"))
        for rows in (self._where, self._body_rows, self._outside):
            rows.retranslate()
        self._where.set("where", " › ".join(player.location))
        if player.armistice:
            zone = tr("sco.telemetry_armistice")
        else:
            zone = player.jurisdiction
        self._where.set("zone", zone)
        self._where.set("seat", player.seat)
        self._vitals_heading.setText(tr("sco.telemetry_vitals"))
        captions, bars, figures, _key = self._vitals
        levels = dict(player.vitals)
        for name in VITAL_BARS:
            captions[name].setText(vital_label(name))
            bars[name].set_level(levels.get(name))
            figures[name].setText(percent(levels.get(name)))
        self._body_heading.setText(tr("sco.telemetry_body"))
        self._body_rows.set("heart_rate", number(player.heart_rate, 0, "bpm"))
        self._body_rows.set("body_temperature", number(player.body_temperature, 1, "°C"))
        self._body_rows.set("gravity", number(player.gravity, 2, "G"))
        self._body_rows.set("crime_stat", number(player.crime_stat))
        self._outside_heading.setText(tr("sco.telemetry_outside"))
        if player.breathable is None:
            air = DASH
        else:
            air = tr("sco.telemetry_breathable" if player.breathable
                     else "sco.telemetry_not_breathable")
        self._outside.set("air", air)
        self._outside.set("temperature", number(player.outside_temperature, 0, "°C"))
        self._outside.set("radiation", number(player.radiation, 2))

    def _fill_contract(self, contract, game_time_ms: Optional[int]) -> None:
        """The tracked contract, hidden while none is tracked."""
        self._contract_box.setVisible(contract is not None and self.picked("contract"))
        if contract is None:
            return
        self._contract_heading.setText(tr("sco.telemetry_contract"))
        self._contract_title.setText(contract.title or DASH)
        self._contract.retranslate()
        self._contract.set("from", contract.giver)
        self._contract.set("now", contract.objective)
        if contract.total:
            done = tr("sco.telemetry_contract_progress",
                      done=contract.done or 0, total=contract.total)
        else:
            done = ""
        self._contract.set("done", done)
        ends = ""
        if contract.ends_at_ms:
            now_ms = game_time_ms or time.time() * 1000
            ends = duration_text((contract.ends_at_ms - now_ms) / 1000)
        self._contract.set("ends", ends)
        for name in ("done", "ends"):
            shown = self._contract.values[name].text() != DASH and self.picked("contract", name)
            self._contract.captions[name].setVisible(shown)
            self._contract.values[name].setVisible(shown)


class InfoSection(_TelemetrySection):
    """How the game runs, Smart Citizen's own state and how old its data is.
    The two lower groups show whatever the reader's state, so the tab never
    only says telemetry is off."""

    TAB = "info"
    CLOCK_ROWS = ("local",) + tuple(region for region, _cities in WORLD_CLOCK)
    GAME_ROWS = ("state", "fps", "gpu", "ping", "server_fps", "shard")
    APP_ROWS = ("channel", "language", "applied", "reader")
    AGE_ROWS = ("uex_prices", "uex_shops", "enhancements")
    HANGAR_ROWS = ("countdown", "next", "then", "synced")

    # The hangar timing is older than exec_hangar.MAX_AGE_S (or built in):
    # MainWindow reads the site again.
    hangar_sync_wanted = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hangar_timing: HangarTiming = exec_hangar.BUILTIN
        self._hangar_asked_at = 0.0
        self._build_clock(self.block())
        self._build_hangar(self.block())
        game = self.block()
        self._game_heading = self.heading(game)
        self._game_message = _secondary()
        self._game_message.setWordWrap(True)
        game.addWidget(self._game_message)
        self._game = _Readouts(self.GAME_ROWS, lambda name: f"sco.telemetry_{name}")
        game.addLayout(self._game.layout)
        app = self.block()
        self._app_heading = self.heading(app)
        self._app = _Readouts(self.APP_ROWS, lambda name: f"sco.telemetry_{name}")
        app.addLayout(self._app.layout)
        ages = self.block()
        self._age_heading = self.heading(ages)
        self._ages = _Readouts(self.AGE_ROWS, lambda name: f"sco.telemetry_{name}")
        ages.addLayout(self._ages.layout)
        self._channel = ""
        self._language = ""
        self._applied: Optional[bool] = None
        self._stamps: dict[str, Optional[float]] = {}
        self._age_timer = QTimer(self)
        self._age_timer.setInterval(AGE_REFRESH_MS)
        self._age_timer.timeout.connect(self._fill_ages)
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(CLOCK_TICK_MS)
        self._clock_timer.timeout.connect(self._tick)
        for group, heading, rows in (("game", self._game_heading, self._game),
                                     ("app", self._app_heading, self._app),
                                     ("ages", self._age_heading, self._ages),
                                     ("hangar", self._hangar_heading, self._hangar)):
            self.register(group, "", heading)
            self.register_rows(group, rows.captions, rows.values)
        self.register("hangar", "", self._hangar_state, *self._hangar_lights)
        self.refresh()

    def _build_clock(self, block: CardBox) -> None:
        """This PC's time big, then two cities in each region."""
        place_on_tablet(AT_WIDE, block)
        self._clock_heading = self.heading(block)
        local = QHBoxLayout()
        self._local_time = _PlainLabel(DASH)
        self._local_time.setObjectName(BIG_NAME)
        local.addWidget(self._local_time)
        local.addStretch()
        local_side = QVBoxLayout()
        local_side.setSpacing(0)
        self._local_caption = _secondary()
        self._local_detail = _secondary()
        self._local_detail.setObjectName(SMALL_NAME)
        for label in (self._local_caption, self._local_detail):
            label.setAlignment(Qt.AlignmentFlag.AlignRight)
            local_side.addWidget(label)
        local.addLayout(local_side)
        block.addLayout(local)
        self.register("clock", "", self._clock_heading)
        self.register("clock", "local", self._local_time, self._local_caption,
                      self._local_detail)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(ROW_GAP)
        grid.setColumnStretch(1, 1)
        set_ruled(grid)
        self._regions: dict[str, QLabel] = {}
        self._cities: dict[str, tuple[QLabel, QLabel, QLabel]] = {}
        row = 0
        for region, cities in WORLD_CLOCK:
            caption = _PlainLabel()
            caption.setObjectName(REGION_NAME)
            grid.addWidget(caption, row, 0, 1, 3)
            self._regions[region] = caption
            self.register("clock", region, caption)
            row += 1
            for city, _zone in cities:
                name, detail, clock = _secondary(), _secondary(), _PlainLabel(DASH)
                detail.setObjectName(SMALL_NAME)
                clock.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                grid.addWidget(name, row, 0)
                grid.addWidget(detail, row, 1)
                grid.addWidget(clock, row, 2)
                self._cities[city] = (name, detail, clock)
                self.register("clock", region, name, detail, clock)
                row += 1
        block.addLayout(grid)

    def _build_hangar(self, block: CardBox) -> None:
        """Open or Closed with the five lights, then when it changes."""
        self._hangar_heading = self.heading(block)
        top = QHBoxLayout()
        self._hangar_state = _PlainLabel(DASH)
        self._hangar_state.setObjectName(TITLE_NAME)
        top.addWidget(self._hangar_state)
        top.addStretch()
        self._hangar_lights: list[QLabel] = []
        for _ in range(exec_hangar.LIGHT_COUNT):
            light = _PlainLabel()
            keep_sizes(light, width=12, height=12)
            light.setProperty("hangar", exec_hangar.LIGHT_EMPTY)
            top.addWidget(light)
            self._hangar_lights.append(light)
        block.addLayout(top)
        self._hangar = _Readouts(self.HANGAR_ROWS, lambda name: "")
        self._hangar.values["countdown"].setObjectName(COUNTDOWN_NAME)
        block.addLayout(self._hangar.layout)

    def set_hangar_timing(self, timing: HangarTiming) -> None:
        """The values the hangar timer counts from (exec_hangar.load_timing)."""
        self._hangar_timing = timing
        self._fill_hangar()

    @property
    def hangar_timing(self) -> HangarTiming:
        return self._hangar_timing

    def set_app_state(self, channel: str, language: str, applied: Optional[bool]) -> None:
        """The channel and language in use, and whether the game has the
        strings applied (None: not known yet)."""
        self._channel, self._language, self._applied = channel, language, applied
        self.refresh()

    def set_data_ages(self, uex_prices: Optional[float], uex_shops: Optional[float],
                      enhancements: Optional[float]) -> None:
        """When each was fetched or generated, in seconds since the epoch."""
        self._stamps = {"uex_prices": uex_prices, "uex_shops": uex_shops,
                        "enhancements": enhancements}
        self._fill_ages()

    def message_text(self) -> str:
        return ""                               # always has something to show

    def fill(self) -> None:
        for rows in (self._game, self._app, self._ages):
            rows.retranslate()
        self._clock_heading.setText(tr("sco.clock_heading"))
        self._local_caption.setText(tr("sco.clock_local"))
        for region, cities in WORLD_CLOCK:
            self._regions[region].setText(tr(f"sco.clock_region_{region}"))
            for city, _zone in cities:
                self._cities[city][0].setText(tr(f"sco.clock_city_{city}"))
        self._hangar_heading.setText(tr("sco.hangar_heading"))
        self._fill_clock()
        self._fill_hangar()
        self._game_heading.setText(tr("sco.telemetry_game"))
        reader_message = super().message_text()
        note = reader_message
        game = self.snapshot.game if self.snapshot is not None and not reader_message else None
        if not note and game is not None and game.fps is None and game.ping_ms is None:
            # The game sends these only with its Debug Info switch on.
            note = tr("sco.telemetry_debug_tip")
        self._game_message.setText(note)
        self._game_message.setVisible(bool(note) and self.picked("game"))
        for name, text in self.game_texts(game).items():
            self._game.set(name, text)
        self._app_heading.setText(APP_NAME)
        self._app.set("channel", self._channel)
        self._app.set("language", self._language)
        if self._applied is None:
            applied = ""
        else:
            applied = tr("sco.telemetry_applied_yes" if self._applied
                         else "sco.telemetry_applied_no")
        self._app.set("applied", applied)
        self._app.set("reader", tr(f"sco.telemetry_status_{self.status}"))
        self._age_heading.setText(tr("sco.telemetry_data_age"))
        self._fill_ages()

    @staticmethod
    def game_texts(game) -> dict[str, str]:
        """Each game row's text ("" shows a dash)."""
        if game is None:
            return {name: "" for name in InfoSection.GAME_ROWS}
        state = tr(f"sco.telemetry_state_{game.state}") if game.state else ""
        if game.game_mode:
            state = f"{state} · {game.game_mode}" if state else game.game_mode
        fps = number(game.fps) if game.fps is not None else ""
        if fps and game.frame_ms is not None:
            fps += f" · {game.frame_ms:.1f} ms"
        gpu = number(game.gpu_ms, 1, "ms") if game.gpu_ms is not None else ""
        if game.vram_used_mb is not None:
            vram = f"{game.vram_used_mb:,}"
            if game.vram_budget_mb:
                vram += f" / {game.vram_budget_mb:,}"
            vram += " MB"
            gpu = f"{gpu} · {vram}" if gpu else vram
        ping = number(game.ping_ms, 0, "ms") if game.ping_ms is not None else ""
        if ping and game.packet_loss:
            ping += " · " + tr("sco.telemetry_packet_loss", percent=f"{game.packet_loss:.1f}")
        server = number(game.server_fps) if game.server_fps is not None else ""
        if server and game.server_hitches:
            server += " · " + tr("sco.telemetry_hitches", count=game.server_hitches)
        return {"state": state, "fps": fps, "gpu": gpu, "ping": ping,
                "server_fps": server, "shard": game.shard}

    def _fill_ages(self) -> None:
        for name in self.AGE_ROWS:
            self._ages.set(name, age_text(self._stamps.get(name)))

    def _fill_clock(self, utc: Optional[QDateTime] = None) -> None:
        utc = QDateTime.currentDateTimeUtc() if utc is None else utc
        local = utc.toLocalTime()
        self._local_time.setText(clock_time_text(local))
        self._local_detail.setText(clock_detail_text(local))
        for _region, cities in WORLD_CLOCK:
            for city, zone in cities:
                _name, detail, clock = self._cities[city]
                moment = zone_time(zone, utc)
                detail.setText(clock_detail_text(moment) if moment is not None else "")
                clock.setText(clock_time_text(moment) if moment is not None else DASH)

    def _fill_hangar(self, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        state = hangar_state(self._hangar_timing, now)
        self._hangar_state.setText(tr("sco.hangar_open" if state.is_open
                                      else "sco.hangar_closed"))
        for light, value in zip(self._hangar_lights, state.lights):
            if light.property("hangar") != value:
                light.setProperty("hangar", value)
                _repolish(light)
        captions = (("sco.hangar_closes_in", "sco.hangar_closes_at", "sco.hangar_then_opens_at")
                    if state.is_open else
                    ("sco.hangar_opens_in", "sco.hangar_opens_at", "sco.hangar_then_closes_at"))
        then = state.opens_at if state.is_open else state.closes_at
        for name, key in zip(self.HANGAR_ROWS, captions):
            self._hangar.captions[name].setText(tr(key))
        self._hangar.set("countdown", countdown_text(state.next_change - now))
        self._hangar.set("next", clock_time_text(QDateTime.fromSecsSinceEpoch(
            int(round(state.next_change)))))
        self._hangar.set("then", clock_time_text(QDateTime.fromSecsSinceEpoch(
            int(round(then)))))
        self._hangar.captions["synced"].setText(tr("sco.hangar_synced"))
        timing = self._hangar_timing
        if timing.built_in:
            synced = tr("sco.hangar_builtin")
        else:
            synced = tr("sco.hangar_synced_value", source=exec_hangar.SOURCE_SITE,
                        age=age_text(timing.fetched_at, now))
        self._hangar.set("synced", synced)

    def _ask_for_hangar_sync(self, now: Optional[float] = None) -> None:
        """Ask MainWindow to read the site when the timing is stale."""
        now = time.time() if now is None else now
        fetched = self._hangar_timing.fetched_at
        if fetched and 0 <= now - fetched < exec_hangar.MAX_AGE_S:
            return
        if now - self._hangar_asked_at < HANGAR_ASK_EVERY_S:
            return
        self._hangar_asked_at = now
        self.hangar_sync_wanted.emit()

    def _tick(self) -> None:
        self._fill_clock()
        self._fill_hangar()
        self._ask_for_hangar_sync()

    def tick(self) -> None:
        """Move the clock and the hangar timer on while the tab is not
        showing, for the tablet view (#654), which reads it then too."""
        self._fill_ages()
        self._tick()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._fill_ages()
        self._tick()
        self._age_timer.start()
        self._clock_timer.start()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        super().hideEvent(event)
        self._age_timer.stop()
        self._clock_timer.stop()


# -- which readings each tab shows (4.0.0) ------------------------------------

# The one rich-text label on the telemetry tabs: fixed words and a link built
# here, never text from the game or Battlestations.
LOADOUT_HINT_NAME = "loadout_hint"


def _rows(names, key: Callable[[str], str]) -> tuple:
    return tuple((name, key(name)) for name in names)


# Each tab's readings the player can hide: its groups in the order the tab
# shows them, each with its label's tr() key and its readings (row, label key).
# A group with no rows is one reading. The ids (reading_id) are what
# AppSettings.SCO_HIDDEN_READINGS stores, so a name here never changes.
_NAME_MODE = (("name", "sco.readings_name"), ("mode", "sco.readings_mode"))
READINGS = {
    "ship": (
        ("header", "sco.readings_name_mode", _NAME_MODE),
        ("speed", "sco.readings_speed", (("speed", "sco.readings_speed"),
                                         ("g_force", "sco.readings_g_force"),
                                         ("top", "sco.readings_top_speed"))),
        ("shields", "sco.telemetry_shields", (("total", "sco.readings_shield_total"),
                                              ("faces", "sco.readings_shield_faces"),
                                              ("hp", "sco.readings_shield_hp"))),
        ("levels", "sco.readings_levels",
         _rows(LEVEL_BARS, lambda name: f"sco.telemetry_level_{name}")),
        ("lights", "sco.telemetry_lights", ()),
        ("state", "sco.telemetry_ship_state",
         _rows(ShipSection.STATE_PARTS, lambda name: f"sco.readings_state_{name}")),
        ("quantum", "sco.telemetry_quantum_drive",
         _rows(ShipSection.QUANTUM_ROWS + ShipSection.QUANTUM_BARS,
               lambda name: f"sco.telemetry_quantum_{name}")),
        ("power", "sco.telemetry_power",
         _rows(POWER_SYSTEMS, lambda name: f"sco.telemetry_power_{name}")),
        ("loadout", "sco.loadout_heading",
         (("source", "sco.readings_loadout_source"),)
         + _rows(ShipSection.LOADOUT_ROWS, lambda name: f"sco.loadout_{name}")
         + (("weapons", "sco.readings_loadout_weapons"),)),
    ),
    "player": (
        ("header", "sco.readings_name_mode", _NAME_MODE),
        ("wallet", "sco.telemetry_wallet", ()),
        ("where", "sco.readings_where",
         _rows(PlayerSection.WHERE_ROWS, lambda name: f"sco.telemetry_{name}")),
        ("contract", "sco.telemetry_contract",
         _rows(PlayerSection.CONTRACT_ROWS, lambda name: f"sco.telemetry_contract_{name}")),
        ("vitals", "sco.telemetry_vitals",
         _rows(VITAL_BARS, lambda name: f"sco.telemetry_vital_{name}")),
        ("body", "sco.telemetry_body",
         _rows(PlayerSection.BODY_ROWS, lambda name: f"sco.telemetry_{name}")),
        ("outside", "sco.telemetry_outside",
         _rows(PlayerSection.OUTSIDE_ROWS, lambda name: f"sco.telemetry_{name}")),
    ),
    "info": (
        ("clock", "sco.clock_heading",
         (("local", "sco.clock_local"),)
         + _rows(InfoSection.CLOCK_ROWS[1:], lambda name: f"sco.clock_region_{name}")),
        ("hangar", "sco.hangar_heading",
         _rows(InfoSection.HANGAR_ROWS[:3], lambda name: f"sco.readings_hangar_{name}")
         + (("synced", "sco.hangar_synced"),)),
        ("game", "sco.telemetry_game",
         _rows(InfoSection.GAME_ROWS, lambda name: f"sco.telemetry_{name}")),
        ("app", "", _rows(InfoSection.APP_ROWS, lambda name: f"sco.telemetry_{name}")),
        ("ages", "sco.telemetry_data_age",
         _rows(InfoSection.AGE_ROWS, lambda name: f"sco.telemetry_{name}")),
    ),
}


def reading_id(tab: str, group: str, row: str = "") -> str:
    """``ship.levels.boost``, or ``ship.lights`` for a group that is one
    reading (``ship.levels`` names the group in register)."""
    return f"{tab}.{group}.{row}" if row else f"{tab}.{group}"


def _groups(tab: str) -> dict:
    return {group: rows for group, _key, rows in READINGS.get(tab, ())}


def group_leaves(tab: str, group: str) -> tuple:
    """The ids of the readings a group holds (the group's own for one with no
    rows)."""
    rows = _groups(tab).get(group, ())
    if not rows:
        return (reading_id(tab, group),)
    return tuple(reading_id(tab, group, row) for row, _key in rows)


def tab_leaves(tab: str) -> tuple:
    return tuple(leaf for group in _groups(tab) for leaf in group_leaves(tab, group))


def reading_label(key: str) -> str:
    """A reading's label: its text, the app's name for the Info tab's own
    group (key ""), or the key's last word when the language has no text
    (a vital the game names, as vital_label)."""
    if not key:
        return APP_NAME
    text = tr(key)
    return key.rsplit("_", 1)[-1].capitalize() if text == key else text


class ReadingsTree(DrawerTree):
    """One tab's readings to tick: a box a group, opened for its readings.
    A group's box ticks or clears them all, and shows half-ticked while only
    some show. ``changed`` carries the whole hidden set (other tabs' ids kept)."""

    changed = pyqtSignal(object)

    def __init__(self, tab: str, parent=None, ruled: bool = False):
        super().__init__(parent, ruled)
        self.tab = tab
        self._hidden: frozenset = frozenset()
        self._filling = False
        self.setHeaderHidden(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)                 # #523
        self._items: dict[str, QTreeWidgetItem] = {}
        self._keys: dict[str, str] = {}
        checkable = Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
        for group, key, rows in READINGS[tab]:
            item = QTreeWidgetItem()
            flags = checkable | (Qt.ItemFlag.ItemIsAutoTristate if rows else Qt.ItemFlag(0))
            item.setFlags(flags)
            self.addTopLevelItem(item)
            name = reading_id(tab, group)
            self._items[name], self._keys[name] = item, key
            for row, row_key in rows:
                child = QTreeWidgetItem(item)
                child.setFlags(checkable)
                name = reading_id(tab, group, row)
                self._items[name], self._keys[name] = child, row_key
        self.retranslate_ui()
        self.set_hidden(frozenset(), force=True)
        self.itemChanged.connect(self._on_item_changed)

    def retranslate_ui(self) -> None:
        for name, item in self._items.items():
            item.setText(0, reading_label(self._keys[name]))

    def set_hidden(self, hidden, force: bool = False) -> None:
        hidden = frozenset(hidden)
        if hidden == self._hidden and not force:
            return
        self._hidden = hidden
        self._filling = True
        try:
            for leaf in tab_leaves(self.tab):
                state = Qt.CheckState.Unchecked if leaf in hidden else Qt.CheckState.Checked
                self._items[leaf].setCheckState(0, state)
        finally:
            self._filling = False

    @property
    def hidden(self) -> frozenset:
        return self._hidden

    def show_all(self) -> None:
        """Tick every reading of this tab."""
        self.set_hidden(self._hidden - set(tab_leaves(self.tab)))
        self.changed.emit(self._hidden)

    def _on_item_changed(self, _item, _column) -> None:
        if self._filling:
            return
        mine = set(tab_leaves(self.tab))
        unticked = {leaf for leaf in mine
                    if self._items[leaf].checkState(0) == Qt.CheckState.Unchecked}
        hidden = frozenset((self._hidden - mine) | unticked)
        if hidden != self._hidden:
            self._hidden = hidden
            self.changed.emit(hidden)


class ReadingsPicks(Card):
    """What a tab's gear opens: the tab's ReadingsTree under a title, with
    Show all."""

    def __init__(self, tab: str):
        super().__init__(headed=True, spacing=HEAD_GAP, over=EDGE, under=8)
        self.setProperty(PC_ONLY, True)
        self.title = card_heading()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.box.addWidget(self.title)
        self.tree = ReadingsTree(tab, ruled=True)
        self.tree.setProperty(BARE, True)
        self.tree.setIndentation(PICK_STEP)
        self.tree.setItemDelegate(EndTickDelegate(self.tree, PICK_ROW))
        # As high as what is open in it, where there is room for that.
        self.tree.setSizeAdjustPolicy(ReadingsTree.SizeAdjustPolicy.AdjustToContents)
        self.box.addWidget(self.tree)
        row = QHBoxLayout()
        self._show_all = QPushButton()
        self._show_all.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._show_all.clicked.connect(self.tree.show_all)
        row.addWidget(self._show_all)
        row.addStretch()
        self.box.addLayout(row)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.title.setText(tr("sco.readings_title", tab=tr(f"overlay.drawer_{self.tree.tab}")))
        self._show_all.setText(tr("sco.readings_show_all"))
        self.tree.retranslate_ui()


class ReadingsPopup(QFrame):
    """The same in a popup, for a tab with no room for it: a click elsewhere closes it,
    one on its *gear* too."""

    closed = pyqtSignal()

    def __init__(self, tab: str, gear: QWidget):
        super().__init__(None, Qt.WindowType.Popup)
        self._css, self._gear = "", gear
        self.setObjectName("scoReadingsPopup")
        keep_sizes(self, width=280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 7, 7, 7)
        self.picks = ReadingsPicks(tab)
        self.tree = self.picks.tree
        keep_sizes(self.tree, min_height=320)
        layout.addWidget(self.picks)

    def retranslate_ui(self) -> None:
        self.picks.retranslate_ui()

    def apply_colors(self, colors) -> None:
        set_colors_in(self, colors)
        self._css = cards_style(colors) + f"""
            QFrame#scoReadingsPopup {{ background: {colors.background};
                                       border: 1px solid {colors.accent}; border-radius: 4px; }}
            QTreeWidget {{ color: {colors.text}; }}
            QTreeWidget::item:selected {{ background: transparent; color: {colors.text}; }}
            QPushButton {{ color: {colors.text}; background: transparent; padding: 2px 8px;
                           border: 1px solid {colors.secondary}; border-radius: 4px; }}
        """
        self.set_scale(scale_of(self))

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        """A press beside it goes on to what is there, but one on its gear would open it
        again."""
        on_gear = self._gear.isVisible() and self._gear.rect().contains(
            self._gear.mapFromGlobal(event.globalPosition().toPoint()))
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, on_gear)
        super().mousePressEvent(event)

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        super().hideEvent(event)
        self.closed.emit()

    def set_scale(self, scale: float) -> None:
        """Its look beside a tab drawn *scale* times as large (``sco_scale``)."""
        self.setStyleSheet(font_css(scale) + scaled_css(self._css, scale))
