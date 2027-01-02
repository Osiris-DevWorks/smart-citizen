"""The SCO drawer's Earnings tab (5.0.0): what the player earned and spent this
play session, how much that is an hour, and what the money came from and went to.

* ``EarningsSection`` is the tab. It shows an ``earnings.EarningsSummary`` and
  says when the player presses Start or Stop session. From the top: the wallet,
  a card with the net, the time played and its ``SessionGraph``, a tile each for
  what was earned, spent and made an hour, a box with how many missions were
  completed, everything earned or everything spent down a ``MoneyTimeline``
  with a switch over it, and the button beside a gear that opens three settings.
* ``EarningsKeeper`` runs the session for it. ``MainWindow`` hands it each state
  of the telemetry reader (``set_telemetry``) and says when the tab is in use
  (``set_on``); it follows the game log for missions and trades by itself. The
  telemetry recording has no part in it and need not run.

The session is saved with the settings each time money moves and once a minute,
so that closing Smart Citizen in the middle of one loses nothing.
"""
from __future__ import annotations

import logging
import math
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QTransform,
)
from PyQt6.QtWidgets import (
    QBoxLayout, QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QStyledItemDelegate, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.gui.sco_icons import SolidPath, draw_icon, icon_path, path_of
from src.gui.sco_landscape import Columns, Squeeze, Strip
from src.gui.sco_scale import (
    DrawerTree, FlatBox, Panes, StripBox, keep_sizes, scale_of, sub_tab_row,
)
from src.gui.sco_telemetry import (
    _FALLBACK_COLORS, CAUTION_COLOR, DASH, NOMINAL_COLOR, STATUS_LIVE,
    STATUS_MESSAGES, STATUS_OFF, STATUS_WAITING, WARNING_COLOR, _PlainLabel, _repolish,
    _secondary, duration_text, section_style,
)
from src.utils.earnings import (
    CARGO, CLAIM, ENDED, ITEM, MISSION, NONE, RATE_AFTER_S, RUNNING, WAITING, EarningsSummary,
    EarningsTracker, Mission, Payout, Trade,
)
from src.utils.i18n import tr
from src.utils.sco_scale import scaled_css
from src.utils.settings import AppSettings

logger = logging.getLogger(__name__)

EARNINGS_TAB = "earnings"
# Money in, money out and the rate: each its own color, on its tile and the graph.
EARNED_COLOR, SPENT_COLOR, RATE_COLOR = NOMINAL_COLOR, WARNING_COLOR, CAUTION_COLOR
# The net while it is a gain or a loss: as on the tiles, and a darker one that can
# be read on the Light theme's panel.
NET_COLORS = {"up": (EARNED_COLOR, "#0A5224"), "down": (SPENT_COLOR, "#8F1510")}
# Over and under what a tile says: as ever, and in a low drawer (landscape).
TILE_EDGES, LOW_TILE_EDGES = (5, 5), (2, 3)
TILES = {"earned": (EARNED_COLOR, "\u25b2"), "spent": (SPENT_COLOR, "\u25bc"),
         "per_hour": (RATE_COLOR, "")}
# A line's note, on a dark drawer and on a light one.
NOTE_COLORS = CAUTION_COLOR, "#7A4A00"
# From here on a tile has no room for the whole number.
SHORT_FROM = 10_000_000
VALUE_HEIGHT = 20
# The two lists, by the tiles that have their totals.
LISTS = EARNED_LIST, SPENT_LIST = "earned", "spent"
# The box of the missions completed, styled with the tiles.
MISSIONS_BOX = "missions"
# In a short panel the list gives its room up first, down to one row, then the graph.
LIST_LEAST_HEIGHT = 23
GRAPH_HEIGHT, GRAPH_LEAST_HEIGHT = 78, 24
# The room for a line's dot, and what is between two lines.
DOT_ROOM, DOT_RADIUS, ROW_GAP = 26, 5, 12
CARD_NAME, WALLET_NAME, NET_NAME = "scoEarningsCard", "scoEarningsWallet", "scoEarningsNet"
GEAR_NAME, OPTIONS_NAME = "scoEarningsGear", "scoEarningsOptions"
VALUE_NAME, SMALL_NAME, BUTTON_NAME = (
    "scoEarningsValue", "scoEarningsSmall", "scoEarningsButton")


# The game's own sign for its credits (icon_common_currency_uec.svg, the shape its texts have
# before an amount), from its middle out. The game's file has its numbers rounded, and each
# side a little different by that, which shows on a small icon. Here a point is the mean of
# its four mirrored ones, which moves none by more than .2 of the file's 40.
CREDITS_SIGN = (
    "M2.3-8.7C3.25-8.7 4.1-8.48 4.85-8.05L8.2-11.4L10.3-9.3L7.15-6.15"
    "C7.55-5.75 7.9-5.38 8.1-5.1C8.75-4.2 9.1-3 9.1-1.8L9.1 1.8C9.1 3 8.75 4.2 8.1 5.1"
    "C7.9 5.38 7.55 5.75 7.15 6.15L10.3 9.3L8.2 11.4L4.85 8.05C4.1 8.48 3.25 8.7 2.3 8.7"
    "L-2.3 8.7C-3.25 8.7-4.1 8.48-4.85 8.05L-8.2 11.4L-10.3 9.3L-7.15 6.15"
    "C-7.55 5.75-7.9 5.38-8.1 5.1C-8.75 4.2-9.1 3-9.1 1.8L-9.1-1.8C-9.1-3-8.75-4.2-8.1-5.1"
    "C-7.9-5.38-7.55-5.75-7.15-6.15L-10.3-9.3L-8.2-11.4L-4.85-8.05C-4.1-8.48-3.25-8.7-2.3-8.7Z"
    "M-2.35-5.85C-2.75-5.85-3.05-5.75-3.25-5.65C-4.18-5.15-5.5-3.6-6-2.75"
    "C-6.15-2.45-6.2-2.15-6.2-1.75L-6.2 1.75C-6.2 2.15-6.15 2.45-6 2.75"
    "C-5.5 3.6-4.18 5.15-3.25 5.65C-3.05 5.75-2.75 5.85-2.35 5.85L2.35 5.85"
    "C2.75 5.85 3.05 5.75 3.25 5.65C4.18 5.15 5.5 3.6 6 2.75C6.15 2.45 6.2 2.15 6.2 1.75"
    "L6.2-1.75C6.2-2.15 6.15-2.45 6-2.75C5.5-3.6 4.18-5.15 3.25-5.65"
    "C3.05-5.75 2.75-5.85 2.35-5.85Z")
# Its ring, and how wide the whole of it is there and on an icon's 24 by 24 grid.
SIGN_RING, SIGN_WIDE, SIGN_ACROSS = QRectF(-9.1, -8.7, 18.2, 17.4), 22.8, 18


def earnings_icon() -> SolidPath:
    """``CREDITS_SIGN`` in the middle of an icon's grid."""
    place = QTransform().translate(12, 12)
    place.scale(SIGN_ACROSS / SIGN_WIDE, SIGN_ACROSS / SIGN_WIDE)
    return SolidPath(place.map(path_of(CREDITS_SIGN)), place.mapRect(SIGN_RING))


def money(amount: Optional[int], signed: bool = False) -> str:
    if amount is None:
        return DASH
    return f"{amount:+,}" if signed and amount else f"{amount:,}"


def short_money(amount: Optional[int]) -> str:
    """For a tile: 12.6M once the whole number has no room there."""
    if amount is None or abs(amount) < SHORT_FROM:
        return money(amount)
    return f"{amount / 1_000_000:,.1f}M"


def payout_name(payout: Payout, item_name: Callable[[str], str] = lambda _key: "") -> str:
    """What the money came from or went to: the mission, or for a few that were
    handed in together the first of them and how many more, or what was sold or
    bought. An item that has no name is income, or spent, like any other."""
    spent = payout.pay is not None and payout.pay < 0
    if payout.kind == CLAIM:
        return tr("sco.earnings_claim")
    if payout.kind == CARGO:
        return tr("sco.earnings_cargo_bought" if spent else "sco.earnings_cargo_sold")
    if payout.kind == ITEM:
        # A few names of the game end in its sign for a new line.
        item = " ".join(item_name(payout.titles[0]).replace("\\n", " ").split())
        if item:
            return tr("sco.earnings_bought" if spent else "sco.earnings_sold", item=item)
    if payout.kind != MISSION:
        return tr("sco.earnings_unknown_expense" if spent else "sco.earnings_unknown_income")
    names = [title or tr("sco.earnings_unnamed") for title in payout.titles]
    if len(names) == 1:
        return names[0]
    return tr("sco.earnings_and_more", mission=names[0], count=len(names) - 1)


def payout_times(payout: Payout) -> str:
    """When it was accepted and completed or paid, on this PC's clock: 20:58 \u2192 21:34."""
    done, *taken = (datetime.fromtimestamp(at).strftime("%H:%M")
                    for at in (payout.at, payout.taken) if at is not None)
    return f"{taken[0]} \u2192 {done}" if taken else done


def _tint(color: str, alpha: int) -> QColor:
    tint = QColor(color)
    tint.setAlpha(alpha)
    return tint


def _rgba(color: str, alpha: int) -> str:
    tint = QColor(color)
    return f"rgba({tint.red()}, {tint.green()}, {tint.blue()}, {alpha})"


def _picture(shape: QPainterPath, size: int, color: str, grid: int = 1,
             line: float = 0.0) -> QPixmap:
    """*shape*, *grid* units across, *size* pixels large: filled, or drawn with a *line*."""
    picture = QPixmap(size * 2, size * 2)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size * 2 / grid, size * 2 / grid)
    if line:
        painter.strokePath(shape, QPen(QColor(color), line))
    else:
        painter.fillPath(shape, QColor(color))
    painter.end()
    picture.setDevicePixelRatio(2)
    return picture


def earnings_style(colors) -> str:
    """The tab's own look, on top of the telemetry tabs'."""
    tiles = "".join(f"""
        QFrame[tile="{name}"] {{
            background: {_rgba(colors.secondary, 28)}; border: none; border-radius: 5px;
            border-bottom: 2px solid {color};
        }}
        QFrame[tile="{name}"][waits="true"] {{ border-bottom-color: {_rgba(color, 60)}; }}
        QLabel[mark="{name}"] {{ color: {color}; font-size: 9px; }}"""
                    for name, (color, _mark) in TILES.items())
    light = QColor(colors.background).lightness() > 128
    net = "".join(f"""
        QLabel#{NET_NAME}[way="{way}"] {{ color: {pair[light]}; }}"""
                  for way, pair in NET_COLORS.items())
    return section_style(colors) + tiles + net + f"""
        QFrame[tile="{MISSIONS_BOX}"] {{
            background: {_rgba(colors.secondary, 28)}; border: none; border-radius: 5px;
            border-bottom: 2px solid {colors.accent};
        }}
        QFrame#{CARD_NAME} {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 {_rgba(colors.accent, 60)}, stop:1 {_rgba(colors.accent, 12)});
            border: 1px solid {_rgba(colors.accent, 150)}; border-radius: 8px;
        }}
        QLabel#{WALLET_NAME} {{ font-size: 18px; font-weight: bold; }}
        QLabel#{NET_NAME} {{ font-size: 32px; font-weight: bold; }}
        QLabel#{VALUE_NAME} {{ font-size: 15px; font-weight: bold; }}
        QLabel#{VALUE_NAME}[waits="true"] {{
            color: {colors.secondary}; font-size: 13px; font-weight: normal;
        }}
        QLabel#{SMALL_NAME} {{ font-size: 11px; }}
        QPushButton#scoSubTab {{ padding: 3px 4px; }}      /* the two lists, in a narrow column */
        QFrame#{OPTIONS_NAME} {{
            background: {_rgba(colors.secondary, 28)}; border: none; border-radius: 5px;
        }}
        QPushButton#{BUTTON_NAME}, QPushButton#{GEAR_NAME} {{
            color: {colors.accent}; background: {_rgba(colors.accent, 38)}; font-weight: bold;
            border: 1px solid {colors.accent}; border-radius: 4px; padding: 5px 8px;
        }}
        QPushButton#{GEAR_NAME} {{ padding: 0px; }}
        QPushButton#{BUTTON_NAME}:hover, QPushButton#{GEAR_NAME}:hover {{
            background: {_rgba(colors.accent, 80)};
        }}
        QPushButton#{GEAR_NAME}:checked {{ background: {colors.accent}; }}
        QPushButton#{BUTTON_NAME}:disabled {{
            color: {colors.secondary}; background: transparent; border-color: {colors.secondary};
        }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0px 0px 0px 4px; }}
        QScrollBar::handle:vertical {{
            background: {_rgba(colors.accent, 110)}; border-radius: 3px; min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{ background: {_rgba(colors.accent, 200)}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


class CreditsIcon(QWidget):
    """The tab's icon again, in gold, right before an amount as the game has it:
    as tall as the digits of *number* and level with them, whatever its size.
    Drawn, not the font's own sign, which is smaller and another shape."""

    # At each side, for what ``draw_icon`` moves and stretches it.
    ROOM = 1

    def __init__(self, number: QLabel, parent=None):
        super().__init__(parent)
        self._number = number
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        self._number.ensurePolished()
        return QSize(self._number.fontMetrics().capHeight() + 1 + 2 * self.ROOM,
                     self._number.sizeHint().height())

    def set_scale(self, _scale: float) -> None:
        self.updateGeometry()

    def digits(self) -> QRectF:
        """Where it is drawn: beside the digits, in its own coordinates."""
        metrics = self._number.fontMetrics()
        tall = metrics.capHeight() + 1.0
        line = (self.height() - metrics.height()) / 2 + metrics.ascent()
        return QRectF(self.ROOM, line - tall + 0.5, tall, tall)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter, place = QPainter(self), self.digits()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(place.topLeft())
        painter.scale(place.width() / SIGN_ACROSS, place.height() / SIGN_ACROSS)
        painter.translate(*[SIGN_ACROSS / 2 - 12] * 2)          # the grid's empty edge is left out
        draw_icon(painter, earnings_icon(), QPen(QColor(RATE_COLOR)))
        painter.end()


class Tile(QFrame):
    """One figure's box, with a line under it in the figure's color. While the
    figure has to be waited for the line fills up (``set_waited``)."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.setProperty("tile", name)
        self._color = TILES[name][0]
        self.waited: Optional[float] = None

    def set_waited(self, share: Optional[float], *with_it: QWidget) -> None:
        """How much of the wait is over, None for no wait. *with_it* take the
        look of a wait too."""
        begins_or_ends = (share is None) != (self.waited is None)
        self.waited = share
        if begins_or_ends:
            for widget in (self, *with_it):
                widget.setProperty("waits", "false" if share is None else "true")
                _repolish(widget)
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        if self.waited is None:
            return
        painter, scale = QPainter(self), scale_of(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inset, thick = 2.0 * scale, 2.0 * scale
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._color))
        painter.drawRoundedRect(
            QRectF(inset, self.height() - thick, (self.width() - 2 * inset) * self.waited, thick),
            thick / 2, thick / 2)
        painter.end()


class SessionGraph(QWidget):
    """The net over the time played: a step up or down for each time money
    moved. A green dot is money that came in, one for a few that came together.
    What was spent has no mark (the user's choice)."""

    LINE, DOT, DOTS_APART = 2.0, 4.0, 6.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colors = _FALLBACK_COLORS
        self._moves: tuple = ()
        self._paid: frozenset = frozenset()
        self._seconds = 0.0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        keep_sizes(self, min_height=GRAPH_LEAST_HEIGHT)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(60, round(GRAPH_HEIGHT * scale_of(self)))

    def set_scale(self, _scale: float) -> None:
        self.updateGeometry()

    def set_colors(self, colors) -> None:
        self._colors = colors
        self.update()

    def set_session(self, summary: EarningsSummary) -> None:
        moves = summary.moves
        paid = frozenset(move for payout in summary.payouts for move in payout.paid)
        if (moves, paid, int(summary.seconds)) != (self._moves, self._paid, int(self._seconds)):
            self._moves, self._paid, self._seconds = moves, paid, summary.seconds
            self.update()

    def steps(self, area: QRectF) -> list:
        """(move, where it starts, where it ends) for each time money moved."""
        totals, total = [0], 0
        for move in self._moves:
            total += move.amount
            totals.append(total)
        top, low = max(totals), min(totals)
        whole = max(self._seconds, *(move.played for move in self._moves), 1.0) \
            if self._moves else max(self._seconds, 1.0)

        def place(played: float, value: int) -> QPointF:
            level = (value - low) / (top - low) if top > low else 0.0
            return QPointF(area.x() + area.width() * played / whole,
                           area.bottom() - area.height() * level)
        return [(None, place(0, 0), place(0, 0)),
                *((move, place(move.played, before), place(move.played, after))
                  for move, before, after in zip(self._moves, totals, totals[1:])),
                (None, place(whole, total), place(whole, total))]

    def dots(self, steps: list, scale: float) -> list:
        """Where money that came in is marked: the last of those close together."""
        found: list = []
        for move, _start, stop in steps:
            if move in self._paid:
                if found and stop.x() - found[-1].x() < self.DOTS_APART * scale:
                    found.pop()
                found.append(stop)
        return found

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale, colors = scale_of(self), self._colors
        edge = (self.DOT + 1.5) * scale
        area = QRectF(self.rect()).adjusted(1, edge, -edge, -edge)
        painter.setPen(QPen(_tint(colors.secondary, 45), 1))
        for share in (0.0, 0.5, 1.0):
            y = area.bottom() - area.height() * share
            painter.drawLine(QPointF(area.x(), y), QPointF(area.right(), y))
        steps = self.steps(area)
        line = QPainterPath(steps[0][1])
        for _move, start, stop in steps[1:]:
            line.lineTo(start)
            line.lineTo(stop)
        under = QPainterPath(line)
        under.lineTo(area.right(), area.bottom())
        under.lineTo(area.bottomLeft())
        under.closeSubpath()
        fill = QLinearGradient(area.topLeft(), area.bottomLeft())
        fill.setColorAt(0, _tint(colors.accent, 95))
        fill.setColorAt(1, _tint(colors.accent, 5))
        painter.fillPath(under, fill)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(
            QColor(colors.accent), self.LINE * scale, Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(line)
        painter.setPen(QPen(QColor(colors.background), 1.5 * scale))
        painter.setBrush(QColor(EARNED_COLOR))
        for dot in self.dots(steps, scale):
            painter.drawEllipse(dot, self.DOT * scale, self.DOT * scale)
        painter.setBrush(QColor(colors.text))
        painter.drawEllipse(steps[-1][2], self.DOT * scale, self.DOT * scale)
        painter.end()


class _MoneyDelegate(QStyledItemDelegate):
    def sizeHint(self, _option, index) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(10, self.parent().row_height(index.siblingAtColumn(0).data() or ""))


class MoneyTimeline(DrawerTree):
    """What came in or went down a line, the newest on top: what it was for, which goes
    on in a second line where it is long, and under it the money and when, and a
    note where a mission's pay is an estimate. The texts are in the rows' three columns,
    which is how a tablet reads them: the note is a line of its own in the name's."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colors = _FALLBACK_COLORS
        self.setColumnCount(3)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setSelectionMode(QTreeWidget.SelectionMode.NoSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setItemDelegate(_MoneyDelegate(self))
        keep_sizes(self, min_height=LIST_LEAST_HEIGHT)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        """No more than its least: it takes the room that is left and scrolls,
        however many lines there are, and the graph keeps its own."""
        return QSize(super().sizeHint().width(), self.minimumHeight())

    def set_colors(self, colors) -> None:
        self._colors = colors
        self.viewport().update()

    def set_scale(self, _scale: float) -> None:
        self.scheduleDelayedItemsLayout()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self.scheduleDelayedItemsLayout()       # the names wrap to its width

    def show_payouts(self, named: list) -> None:
        """Each ``Payout`` with its name."""
        unknown = {tr(f"sco.earnings_unknown_{what}"): tr(f"sco.earnings_unknown_{what}_tip")
                   for what in ("income", "expense")}
        self.clear()
        for payout, name in named:
            tip = name
            if payout.kind == MISSION:
                tip = "\n".join(title or tr("sco.earnings_unnamed") for title in payout.titles)
            elif name in unknown:
                tip = unknown[name]
            if not payout.sure:
                name += "\n" + tr("sco.earnings_estimated")
            row = QTreeWidgetItem([name, money(payout.pay, True), payout_times(payout)])
            for column in range(3):
                row.setToolTip(column, tip)
            self.addTopLevelItem(row)

    def _fonts(self) -> tuple:
        """For a name, the pay, and the times and a note."""
        def font(size: float, bold: bool = False) -> QFont:
            made = QFont(self.font())
            if made.pixelSize() > 0:
                made.setPixelSize(round(made.pixelSize() * size))
            else:
                made.setPointSizeF(made.pointSizeF() * size)
            made.setBold(bold)
            return made
        return font(1.0), font(1.35, True), font(0.92)

    def _heights(self, text: str) -> tuple:
        """How tall a row's name, its pay and its note are."""
        width = self.viewport().width() - round(DOT_ROOM * scale_of(self))
        name, pay, note = map(QFontMetrics, self._fonts())
        room = QRect(0, 0, max(width, 1), 1 << 20)
        (name, tall), (note, low) = (
            (one, metrics.boundingRect(room, int(Qt.TextFlag.TextWordWrap), one).height())
            for one, metrics in zip(text.partition("\n")[::2], (name, note)))
        return tall, pay.height(), low if note else 0

    def row_height(self, text: str) -> int:
        return sum(self._heights(text)) + round(ROW_GAP * scale_of(self))

    def drawRow(self, painter, option, index):  # noqa: N802 (Qt's name)
        text, pay, times = (index.siblingAtColumn(column).data() or "" for column in range(3))
        name, _line, note = text.partition("\n")
        scale, colors, box = scale_of(self), self._colors, option.rect
        fonts = self._fonts()
        left, right = round(DOT_ROOM * scale), self.viewport().width()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = DOT_RADIUS * scale
        dot = QPointF(box.x() + radius + 1, box.y() + QFontMetrics(fonts[0]).height() / 2)
        painter.setPen(QPen(_tint(colors.secondary, 90), 2 * scale))
        gap = radius + 3 * scale
        if index.row() > 0:
            painter.drawLine(QPointF(dot.x(), box.top()), QPointF(dot.x(), dot.y() - gap))
        if index.row() < self.topLevelItemCount() - 1:
            painter.drawLine(QPointF(dot.x(), dot.y() + gap), QPointF(dot.x(), box.bottom() + 1))
        painter.setPen(Qt.PenStyle.NoPen)
        # A mission that no money came with is a ring.
        if pay == DASH:
            painter.setPen(QPen(QColor(EARNED_COLOR), 1.5 * scale))
        else:
            painter.setBrush(QColor(SPENT_COLOR if pay.startswith("-") else EARNED_COLOR))
        painter.drawEllipse(dot, radius, radius)
        tall, high, low = self._heights(text)
        painter.setPen(QColor(colors.text))
        painter.setFont(fonts[0])
        painter.drawText(QRect(left, box.y(), right - left, tall),
                         int(Qt.TextFlag.TextWordWrap), name)
        under = QRect(left, box.y() + tall, right - left, high)
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.setFont(fonts[1])
        painter.drawText(under, int(middle | Qt.AlignmentFlag.AlignLeft), pay)
        painter.setPen(QColor(colors.secondary))
        painter.setFont(fonts[2])
        painter.drawText(under, int(middle | Qt.AlignmentFlag.AlignRight), times)
        painter.setPen(QColor(NOTE_COLORS[QColor(colors.background).lightness() > 128]))
        painter.drawText(QRect(left, box.y() + tall + high, right - left, low),
                         int(Qt.TextFlag.TextWordWrap), note)
        painter.restore()


class EndTick(QCheckBox):
    """A tick box with its name first, which goes on in a second line where it has
    to, and the tick at the end of the line. *lined* has a thin line over it, which
    parts it from the one above."""

    SIZE = 12
    GAP, ROOM = 10, 9           # before the tick, and over and under the name
    NARROWEST = 140
    _FLAGS = int(Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap)

    def __init__(self, lined: bool):
        super().__init__()
        self._lined, self._colors = lined, _FALLBACK_COLORS
        # A tick box's own never gets higher than a line.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_colors(self, colors) -> None:
        self._colors = colors
        self.update()

    def _tick_room(self) -> int:
        return math.ceil((self.GAP + self.SIZE) * scale_of(self))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt's name)
        self.ensurePolished()
        name = self.fontMetrics().boundingRect(
            QRect(0, 0, max(width - self._tick_room(), 1), 1 << 20), self._FLAGS, self.text())
        scale = scale_of(self)
        return max(name.height(), round(self.SIZE * scale)) + round(self.ROOM * scale)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        self.ensurePolished()
        width = self.fontMetrics().horizontalAdvance(self.text()) + 1 + self._tick_room()
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        hint = self.sizeHint()
        return QSize(min(hint.width(), round(self.NARROWEST * scale_of(self))), hint.height())

    def hitButton(self, pos) -> bool:  # noqa: N802 (Qt's name)
        return self.rect().contains(pos)        # all of the line, not the name alone

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale, colors, on = scale_of(self), self._colors, self.isChecked()
        if self._lined:
            painter.fillRect(QRectF(0, 0, self.width(), 1), _tint(colors.secondary, 50))
        painter.setPen(QColor(colors.text))
        painter.drawText(QRect(0, 0, self.width() - self._tick_room(), self.height()),
                         self._FLAGS, self.text())
        size = self.SIZE * scale
        box = QRectF(self.width() - size, (self.height() - size) / 2, size, size)
        painter.setPen(QColor(colors.accent if on else colors.secondary))
        painter.setBrush(QColor(colors.accent) if on else Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 2 * scale, 2 * scale)
        if on:
            painter.setPen(QPen(QColor(colors.background), 1.8 * scale))
            painter.drawPolyline([box.topLeft() + QPointF(x, y) * scale
                                  for x, y in ((3, 6), (5.2, 8.4), (9, 3.4))])


class NetCard(QFrame):
    """The box with the net, which says when it has another size."""

    resized = pyqtSignal()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self.resized.emit()


class EarningsSection(QWidget):
    """The drawer's Earnings page."""

    start_requested = pyqtSignal()
    stop_requested = pyqtSignal()
    # One of its settings was changed, and saved.
    options_changed = pyqtSignal()

    ICON_SIZE, GEAR_SIZE = 10, 15

    def __init__(self, parent=None):
        super().__init__(parent)
        self._status = STATUS_OFF
        self._summary = EarningsSummary()
        # An item sold is told by its name's key (``MainWindow`` has the texts).
        self.item_name: Callable[[str], str] = lambda _key: ""
        self._shown_payouts: Optional[list] = None
        self._colors = _FALLBACK_COLORS

        self._wallet_caption, self._wallet = _secondary(), _PlainLabel(DASH)
        self._wallet.setObjectName(WALLET_NAME)
        self._wallet_sign = CreditsIcon(self._wallet)
        wallet = self._wallet_line = QHBoxLayout()
        wallet.setSpacing(6)
        wallet.addWidget(self._wallet_caption)
        wallet.addStretch()
        wallet.addWidget(self._wallet_sign)
        wallet.addWidget(self._wallet)

        card = self._card = NetCard()
        card.resized.connect(self._lay_net_rate)
        card.setObjectName(CARD_NAME)
        inside = QVBoxLayout(card)
        inside.setContentsMargins(12, 8, 12, 6)
        inside.setSpacing(2)
        self._net_caption, self._time = _secondary(), _PlainLabel()
        top = QHBoxLayout()
        top.addWidget(self._net_caption)
        top.addStretch()
        top.addWidget(self._time)
        self._net = _PlainLabel(DASH)
        self._net.setObjectName(NET_NAME)
        self._message = _PlainLabel()
        self._message.setWordWrap(True)
        self.graph = SessionGraph()
        inside.addLayout(top)
        self._net_sign = CreditsIcon(self._net)
        net = QHBoxLayout()
        net.setSpacing(8)
        net.addWidget(self._net_sign)
        net.addWidget(self._net)
        net.addStretch()
        self._net_rate = _secondary()
        self._net_line = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._net_line.setSpacing(0)
        self._net_line.addLayout(net)
        self._net_line.addWidget(self._net_rate)
        inside.addLayout(self._net_line)
        inside.addWidget(self._message)
        inside.addWidget(self.graph, 1)
        inside.addStretch()                 # with no graph yet the rest stays at the top

        self._captions, self._values, self._tiles = {}, {}, {}
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        for name in TILES:
            tiles.addWidget(self._tile(name), 1)

        # Boxed as the tiles are, so that its number is not taken for the list's.
        self._missions = QFrame()
        self._missions.setProperty("tile", MISSIONS_BOX)
        box = QHBoxLayout(self._missions)
        box.setContentsMargins(8, 4, 8, 4)
        self._missions_caption, self._count = _secondary(), _PlainLabel()
        self._missions_caption.setWordWrap(True)
        self._count.setObjectName(VALUE_NAME)
        box.addWidget(self._missions_caption, 1)
        box.addWidget(self._count)
        self._switch, self._list_buttons = sub_tab_row(self, LISTS, self.show_list)
        self._list = EARNED_LIST
        self._list_buttons[EARNED_LIST].setChecked(True)

        controls = QWidget()
        rows = StripBox(controls)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        rows.addLayout(wallet)
        rows.addWidget(card)
        rows.addLayout(tiles)
        rows.addWidget(self._missions)
        rows.addWidget(self._switch)

        self.tree = MoneyTimeline()
        # The gear's, the shortest name first (as they are in English).
        self.options = QFrame()
        self.options.setObjectName(OPTIONS_NAME)
        self.options.hide()
        self._lies = False                  # in landscape
        self._ticks = self.net_per_hour, self.auto_start, self.track_missions = [
            EndTick(lined=bool(place)) for place in range(3)]
        lines = QVBoxLayout(self.options)
        lines.setContentsMargins(10, 1, 10, 1)
        lines.setSpacing(0)
        for tick in self._ticks:
            lines.addWidget(tick)
        self.auto_start.toggled.connect(
            lambda on: self._save_option(AppSettings.set_sco_earnings_auto_start, on))
        self.track_missions.toggled.connect(
            lambda on: self._save_option(AppSettings.set_sco_earnings_missions, on))
        self.net_per_hour.toggled.connect(
            lambda on: self._save_option(AppSettings.set_sco_earnings_net_per_hour, on))
        self.button = QPushButton()
        self.button.setObjectName(BUTTON_NAME)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._on_pressed)
        self.gear = QPushButton()
        self.gear.setObjectName(GEAR_NAME)
        self.gear.setCheckable(True)
        self.gear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gear.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Ignored)
        keep_sizes(self.gear, width=30)
        self.gear.toggled.connect(self._show_options)
        self._button_line = QHBoxLayout()
        self._button_line.setSpacing(6)
        self._button_line.addWidget(self.button, 1)
        self._button_line.addWidget(self.gear)

        layout = StripBox(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(6)
        self._panes = Panes(controls, self.tree, gap=6)
        layout.addWidget(self._panes, 1)
        layout.addWidget(self.options)
        layout.addLayout(self._button_line)
        for widget in (self.button, self.gear, self.tree, *self._ticks,
                       *self._list_buttons.values()):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)       # #523
        self.refresh_options()
        self.retranslate_ui()

    def strip(self) -> Strip:
        """The tab in the drawer's landscape: the session, what it is made of with what
        starts and ends it, and what came in or went, beside each other."""
        def middle(width: int) -> int:
            # As wide with the button's other word, so that a press moves nothing.
            letters = self.button.fontMetrics().horizontalAdvance
            words = [letters(tr(f"sco.earnings_{way}")) for way in ("start", "stop")]
            return max(170, min(230, round(width * 0.2)), self._button_line.sizeHint().width()
                       + max(words) - letters(self.button.text()))
        session = (
            # From ten million on the net can need more than its share. Its rate goes under it then.
            lambda width: max(230, min(480, round(width * 0.34)), self._card_edges()
                              + self._net_line.itemAt(0).sizeHint().width()),
            [self._wallet_line, self._card])
        tiles = self._tiles.values()
        return Strip(self, Columns(self, [
            session, (middle, [*tiles, self.options, None, self._button_line]),
            (None, [self._missions, self._switch, self.tree])], growing=[self._card, self.tree],
            shells=[self._panes, self._panes.side], squeezes=[
                Squeeze(self._lay_tiles_low,
                        lambda: len(TILES) * (sum(TILE_EDGES) - sum(LOW_TILE_EDGES))),
                Squeeze(self._lay_tiles_flat, lambda: sum(
                    caption.sizeHint().height() for caption in self._captions.values()))]),
            turned=self._turn)

    def _turn(self, lies: bool) -> None:
        self._lies = lies
        self._show_options()

    def _show_options(self) -> None:
        """The gear's settings, in landscape in the tiles' place: it can be too low for both."""
        opened = self.gear.isChecked()
        self.options.setVisible(opened)
        for tile in self._tiles.values():
            tile.setVisible(not (opened and self._lies))

    def _lay_tiles_flat(self, flat: bool) -> None:
        """Each tile's figure beside its name, or under it as ever."""
        for tile in self._tiles.values():
            tile.layout().lay_flat(flat)
            tile.layout().setStretch(0, int(flat))
            tile.layout().setSpacing(4 if flat else 0)

    def _lay_tiles_low(self, low: bool) -> None:
        top, bottom = LOW_TILE_EDGES if low else TILE_EDGES
        for tile in self._tiles.values():
            tile.layout().setContentsMargins(8, top, 6, bottom)

    def _tile(self, name: str) -> QFrame:
        tile = self._tiles[name] = Tile(name)
        inside = FlatBox(tile)
        inside.setContentsMargins(8, TILE_EDGES[0], 6, TILE_EDGES[1])
        inside.setSpacing(0)
        caption, value = _secondary(), _PlainLabel(DASH)
        caption.setObjectName(SMALL_NAME)
        value.setObjectName(VALUE_NAME)
        keep_sizes(value, height=VALUE_HEIGHT)      # the same with the smaller words of a wait
        self._captions[name], self._values[name] = caption, value
        top = QHBoxLayout()
        top.setSpacing(2)
        top.addWidget(caption)
        top.addStretch()
        if TILES[name][1]:
            mark = _PlainLabel(TILES[name][1])
            mark.setProperty("mark", name)
            top.addWidget(mark)
        inside.addLayout(top)
        inside.addWidget(value)
        return tile

    # -- what is shown --------------------------------------------------------

    def show_earnings(self, status: str, summary: EarningsSummary) -> None:
        """The telemetry reader's status, and how the session stands."""
        self._status, self._summary = status, summary
        self._draw()

    def message_text(self) -> str:
        """What the player has to know, or do, for the figures to move."""
        state = self._summary.state
        if self._status == STATUS_WAITING and state == WAITING:
            return tr("sco.earnings_paused")
        key = STATUS_MESSAGES.get(self._status)
        if key:
            return tr(key)
        if state in (NONE, ENDED):
            return tr("sco.earnings_press_start")
        return tr("sco.earnings_paused") if state == WAITING else ""

    @property
    def _running(self) -> bool:
        return self._summary.state in (RUNNING, WAITING)

    def _draw(self) -> None:
        summary = self._summary
        begun = summary.state != NONE
        message = self.message_text()
        self._message.setText(message)
        self._message.setVisible(bool(message))
        self._wallet.setText(money(summary.wallet))
        self._net.setText(money(summary.net, True) if begun else DASH)
        way = "" if not begun or not summary.net else "up" if summary.net > 0 else "down"
        if way != self._net.property("way"):
            self._net.setProperty("way", way)
            _repolish(self._net)
        # No sign before a dash.
        self._wallet_sign.setVisible(summary.wallet is not None)
        self._net_sign.setVisible(begun)
        self._time.setText(duration_text(summary.seconds) if begun else "")
        self.graph.setVisible(begun)
        self.graph.set_session(summary)
        kept = summary.net_per_hour if self.net_per_hour.isChecked() else None
        self._net_rate.setVisible(kept is not None)
        self._net_rate.setText(tr("sco.earnings_net_rate", amount=short_money(kept)))
        self._net_rate.setToolTip(money(kept))
        self._lay_net_rate()
        for name, amount in (("earned", summary.earned), ("spent", summary.spent),
                             ("per_hour", summary.per_hour)):
            self._values[name].setText(short_money(amount if begun else None))
            whole = money(amount) if begun and amount is not None else ""
            self._tiles[name].setToolTip("\n".join(filter(None, (
                whole, tr("sco.earnings_per_hour_tip") if name == "per_hour" else ""))))
        self._show_wait()
        self._draw_button()
        self._show_rows()

    def _net_line_width(self) -> int:
        """What the net and its rate take beside each other."""
        rate = 0 if self._net_rate.isHidden() else self._net_rate.sizeHint().width()
        return self._net_line.itemAt(0).sizeHint().width() + (rate and rate + 8)

    def _card_edges(self) -> int:
        """How much of the card's width is its frame and its margins."""
        inside = self._card.layout().contentsMargins()
        return (self._card.width() - self._card.contentsRect().width()
                + inside.left() + inside.right())

    def _lay_net_rate(self) -> None:
        """Beside the net, or under it where the drawer has no room for both."""
        fits = self._net_line_width() <= self._card.width() - self._card_edges()
        self._net_line.setDirection(QBoxLayout.Direction.LeftToRight if fits
                                    else QBoxLayout.Direction.TopToBottom)

    def _show_wait(self) -> None:
        """Until an hour's earnings can be told, how long that takes yet."""
        waits = self._running and self._summary.per_hour is None
        if waits:
            left = RATE_AFTER_S - self._summary.seconds
            self._values["per_hour"].setText(
                tr("sco.earnings_per_hour_in", n=max(1, math.ceil(left / 60))))
        self._tiles["per_hour"].set_waited(
            min(self._summary.seconds / RATE_AFTER_S, 1.0) if waits else None,
            self._values["per_hour"])

    def _draw_button(self) -> None:
        self.button.setText(tr(
            "sco.earnings_stop" if self._running else "sco.earnings_start"))
        # Without telemetry there is nothing to count, but a session can still be ended.
        self.button.setEnabled(self._running or self._status != STATUS_OFF)
        look = (self._running, self.button.isEnabled(), self._colors, scale_of(self))
        if look == getattr(self, "_button_look", None):
            return
        self._button_look = look
        colors, scale = self._colors, scale_of(self)
        shape = QPainterPath()
        if self._running:
            shape.addRect(0.1, 0.1, 0.8, 0.8)
        else:
            shape.moveTo(0.1, 0.0)
            shape.lineTo(1.0, 0.5)
            shape.lineTo(0.1, 1.0)
            shape.closeSubpath()
        size = round(self.ICON_SIZE * scale)
        self.button.setIcon(QIcon(_picture(
            shape, size, colors.accent if self.button.isEnabled() else colors.secondary)))
        self.button.setIconSize(QSize(size, size))
        size = round(self.GEAR_SIZE * scale)
        gear = QIcon(_picture(icon_path("readings"), size, colors.accent, 24, 1.8))
        gear.addPixmap(_picture(icon_path("readings"), size, colors.background, 24, 1.8),
                       state=QIcon.State.On)
        self.gear.setIcon(gear)
        self.gear.setIconSize(QSize(size, size))

    def show_list(self, name: str) -> None:
        """One of the two ``LISTS``. The tab opens on what was earned."""
        self._list = name
        self._list_buttons[name].setChecked(True)
        self._show_rows()
        self.tree.scrollToTop()

    def _show_rows(self) -> None:
        self._missions.setVisible(self.track_missions.isChecked())
        self._count.setText(
            money(self._summary.missions if self._summary.state != NONE else None))
        named = [(payout, payout_name(payout, self.item_name))
                 for payout in (self._summary.payouts if self._list == EARNED_LIST
                                else self._summary.spending)]
        # Asked five times a second: a list drawn anew each time would never let
        # itself be scrolled.
        if named != self._shown_payouts:
            self._shown_payouts = named
            self.tree.show_payouts(named)

    # -- what the player does -------------------------------------------------

    def _on_pressed(self) -> None:
        (self.stop_requested if self._running else self.start_requested).emit()

    def _save_option(self, save: Callable[[bool], None], on: bool) -> None:
        save(on)
        self._draw()
        self.options_changed.emit()

    def refresh_options(self) -> None:
        """The settings as they are saved."""
        for tick, on in ((self.auto_start, AppSettings.get_sco_earnings_auto_start()),
                         (self.track_missions, AppSettings.get_sco_earnings_missions()),
                         (self.net_per_hour, AppSettings.get_sco_earnings_net_per_hour())):
            tick.blockSignals(True)
            tick.setChecked(on)
            tick.blockSignals(False)

    # -- its look -------------------------------------------------------------

    def set_scale(self, scale: float) -> None:
        """Its look for a tab drawn *scale* times as large."""
        self.setStyleSheet(scaled_css(earnings_style(self._colors), scale))
        self._draw_button()

    def apply_colors(self, colors) -> None:
        self._colors = colors
        self.graph.set_colors(colors)
        self.tree.set_colors(colors)
        for tick in self._ticks:
            tick.set_colors(colors)
        self.set_scale(scale_of(self))

    def retranslate_ui(self) -> None:
        self._wallet_caption.setText(tr("sco.earnings_wallet"))
        self._net_caption.setText(tr("sco.earnings_net"))
        for name, caption in self._captions.items():
            caption.setText(tr(f"sco.earnings_{name}"))
        self._missions_caption.setText(tr("sco.earnings_missions_done"))
        for name, button in self._list_buttons.items():
            button.setText(tr(f"sco.earnings_{name}"))
        self.auto_start.setText(tr("sco.earnings_auto_start"))
        self.track_missions.setText(tr("sco.earnings_track_missions"))
        self.net_per_hour.setText(tr("sco.earnings_net_per_hour"))
        self.gear.setToolTip(tr("overlay.drawer_settings"))
        self.gear.setAccessibleName(tr("overlay.drawer_settings"))
        self._shown_payouts = None              # an unnamed one is worded anew
        self._draw()


class EarningsKeeper(QObject):
    """Runs the session, saves it and shows the tab how it stands."""

    SAVE_EVERY_S = 60.0
    # How often it looks whether the player has been away for too long, which
    # a feed that has gone silent never says.
    BREAK_CHECK_MS = 30_000

    def __init__(self, parent=None, log_path: Callable[[], Optional[Path]] = lambda: None,
                 clock: Callable[[], float] = time.time,
                 item_name: Callable[[str], str] = lambda _key: ""):
        super().__init__(parent)
        self._log_path = log_path
        self._item_name = item_name
        self._clock = clock
        self._section: Optional[EarningsSection] = None
        self._tracker: Optional[EarningsTracker] = None
        self._on = False
        self._status = STATUS_OFF
        self._saved_at = 0.0
        self._auto_start = self._missions = False
        self._worker = None
        self._break_timer = QTimer(self)
        self._break_timer.timeout.connect(self._end_after_a_break)

    def attach(self, section: EarningsSection) -> None:
        """The overlay's own tab, once there is one."""
        self._section = section
        section.item_name = self._item_name
        section.start_requested.connect(self.start)
        section.stop_requested.connect(self.stop)
        section.options_changed.connect(self._read_options)

    @property
    def tracker(self) -> EarningsTracker:
        if self._tracker is None:
            self._tracker = EarningsTracker(AppSettings.get_sco_earnings_session())
        return self._tracker

    def set_on(self, on: bool) -> None:
        """Whether the overlay runs with the tab in it."""
        if on == self._on:
            return
        self._on = on
        if on:
            self._end_after_a_break()       # the last one can be from days ago
            self._read_options()
        else:
            self._sync()
            self._save()

    def set_telemetry(self, status: str, snapshot) -> None:
        """The reader's status and its state, five times a second."""
        self._status = status
        if not self._on:
            return
        now = self._clock()
        ran = self.tracker.running
        moved = self.tracker.see(snapshot if status == STATUS_LIVE else None, now,
                                 self._auto_start)
        if self.tracker.running != ran:
            logger.info("SCO: earnings session %s", "ended" if ran else "started at login")
            self._sync()
        if moved or self.tracker.running and now - self._saved_at >= self.SAVE_EVERY_S:
            self._save()
        self._show()

    def start(self) -> None:
        self.tracker.start(self._clock())
        logger.info("SCO: earnings session started")
        self._after_a_press()

    def stop(self) -> None:
        self.tracker.stop(self._clock())
        logger.info("SCO: earnings session stopped")
        self._after_a_press()

    def change_channel(self) -> None:
        """Another channel, so another wallet and another Game.log."""
        self._stop_worker()
        self.tracker.another_channel()
        self._save()
        self._sync()

    def _after_a_press(self) -> None:
        self._sync()
        self._save()                # with what the log had yet as its reader went
        self._show()

    def _end_after_a_break(self) -> None:
        if self.tracker.end_after_a_break(self._clock()):
            logger.info("SCO: earnings session ended")
            self._after_a_press()

    def _read_options(self) -> None:
        self._auto_start = AppSettings.get_sco_earnings_auto_start()
        self._missions = AppSettings.get_sco_earnings_missions()
        if not self._missions:
            self._stop_worker()     # what was finished until now still counts
        if self.tracker.track_missions(self._missions, self._clock()):
            self._save()
        self._sync()
        self._show()

    def _save(self) -> None:
        self._saved_at = self._clock()
        if self._tracker is not None:
            AppSettings.set_sco_earnings_session(self._tracker.dump())

    def _show(self) -> None:
        if self._section is not None:
            self._section.show_earnings(
                self._status, self.tracker.summary(self._missions))

    # -- the missions and trades in Game.log ----------------------------------

    def _sync(self) -> None:
        """While a session runs, follow the log and see that it ends in time."""
        running = self._on and self.tracker.running
        if running and not self._break_timer.isActive():
            self._break_timer.start(self.BREAK_CHECK_MS)
        if not running:
            self._break_timer.stop()
            self._stop_worker()
        elif self._worker is None:
            path = self._log_path()
            if path is None:
                return
            from src.gui.workers import MissionLogWorker
            from src.utils.pak_extractor import DATAFORGE_ITEMS_FILE
            worker = self._worker = MissionLogWorker(
                path, AppSettings.get_dataforge_cache_leaf() / DATAFORGE_ITEMS_FILE)
            worker.log_read.connect(lambda w=worker: self._on_log(w))
            worker.start()

    def _stop_worker(self) -> None:
        """Let go of the log, with all that it has until now."""
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.requestInterruption()
            worker.wait()
            self._add(worker.take())
            worker.deleteLater()

    def _add(self, found: list) -> bool:
        traded = self.tracker.add_trades(one for one in found if isinstance(one, Trade))
        done = self.tracker.add_missions(one for one in found if isinstance(one, Mission))
        return traded or done

    def _on_log(self, worker) -> None:
        if worker is self._worker and self._add(worker.take()):
            self._save()
            self._show()
