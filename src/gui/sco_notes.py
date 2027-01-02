"""The overlay drawer's Notes tab (5.0.0): short notes the player writes to themself,
such as "Refining at CRU-L1", which are there again the next time.

A box to type in and under it the list, the newest note on top. Enter adds a note and
gives the keyboard back to the game. A click on a note puts it in the box to be changed,
its clock starts a timer or ends it, and its X removes it. Each change is saved at once
(``AppSettings.set_sco_notes``).
"""
from __future__ import annotations

import time
from typing import Optional

from PyQt6.QtCore import QDateTime, QLocale, QPointF, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QTreeWidget, QTreeWidgetItem

from src.gui.sco_cards import (
    CARD_GAP, CLOCK_ROLE, CROSS_ROLE, UNDER_ROLE, CardPage, RowDelegate, is_tight, tint,
)
from src.gui.sco_landscape import Lines, Strip, search_room
from src.gui.sco_overlay import DrawerSearch
from src.gui.sco_scale import DrawerTree, StripBox, TreeColumns, colors_of, scale_of
from src.gui.sco_telemetry import CLOCK_TICK_MS, ZERO_WIDTH_SPACE, duration_text
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.sco_scale import scaled_px

# As long as a text from the tablet's page can be (``sco_tablet.MAX_TEXT``).
NOTE_LENGTH = 200
# How wide the box gets in landscape.
BOX_MOST = 400
# The list's columns, and on a note's row which note it is. The line that says there are
# none has no such number.
NOTE, CLOCK, CROSS = 0, 1, 2
_NUMBER = Qt.ItemDataRole.UserRole + 1
# Before a note's text, and over and under it, as ever and in landscape.
BULLET_ROOM, EDGES = 15, (5, 1)
# The bullet's radius and how far in its middle is, and the X and the clock with the room
# each has.
BULLET, BULLET_AT = 2.2, 6
CROSS_SIZE, CROSS_ROOM = 7, 26
CLOCK_SIZE, CLOCK_ROOM = 12, 24
# How much of its color a clock has that is off, and a timer's font against its note's.
CLOCK_OFF, TIMER_SIZE = 128, 0.92
# How much of the accent is behind the note in the box, as a list's picked row has it.
PICKED_ALPHA = 60


def broken(text: str, metrics: QFontMetrics, width: int) -> str:
    """*text* with places to go on to the next line in a word wider than *width*, such as a
    link."""
    return " ".join(ZERO_WIDTH_SPACE.join(word) if metrics.horizontalAdvance(word) > width
                    else word for word in text.split(" "))


def small(font: QFont) -> QFont:
    """*font* as the timer under a note has it."""
    made = QFont(font)
    if made.pixelSize() > 0:
        made.setPixelSize(round(made.pixelSize() * TIMER_SIZE))
    else:
        made.setPointSizeF(made.pointSizeF() * TIMER_SIZE)
    return made


def timer_text(seconds: float) -> str:
    """``12 s``, ``14 min 05 s``, ``2 h 14 min`` or ``1 d 3 h``."""
    hours = int(seconds // 3600)
    return duration_text(int(seconds)) if hours < 24 else f"{hours // 24} d {hours % 24} h"


class NoteBox(DrawerSearch):
    """The box a note is typed in. While one is *changing*, Esc or emptying the box in one
    go leaves that note as it was."""

    left = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.changing = False
        self.setMaxLength(NOTE_LENGTH)

    def clear(self) -> None:
        super().clear()
        if self.changing:
            self.left.emit()

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        if self.changing and event.key() == Qt.Key.Key_Escape:
            self.clear()
            return
        super().keyPressEvent(event)


class NoteRows(RowDelegate):
    """A note after its bullet, on as many lines as it takes, its timer under it, the clock
    and the X. What the mouse is on is in the accent."""

    _WRAP = int(Qt.TextFlag.TextWordWrap)

    def _edge(self) -> int:
        view = self.parent()
        return scaled_px(EDGES[is_tight(view)], scale_of(view))

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        view = self.parent()
        scale = scale_of(view)
        cross, clock = scaled_px(CROSS_ROOM, scale), scaled_px(CLOCK_ROOM, scale)
        if index.column() != NOTE:
            return QSize(cross if index.column() == CROSS else clock, 0)
        width = max(view.viewport().width() - cross - clock - scaled_px(BULLET_ROOM, scale), 1)
        metrics = QFontMetrics(option.font)
        text = metrics.boundingRect(QRect(0, 0, width, 1 << 20), self._WRAP,
                                    broken(index.data(), metrics, width))
        under = QFontMetrics(small(option.font)).height() if index.data(UNDER_ROLE) else 0
        return QSize(0, text.height() + under + 2 * self._edge())

    def paint(self, painter, option, index) -> None:
        view, rect, column = self.parent(), option.rect, index.column()
        scale, colors = scale_of(view), colors_of(view)
        is_note = index.siblingAtColumn(NOTE).data(_NUMBER) is not None
        hot = is_note and bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, tint(colors.accent, PICKED_ALPHA))
        if column == NOTE:
            self._paint_text(painter, option, index, is_note, hot)
        else:
            runs = index.data(CLOCK_ROLE)
            color = QColor(colors.accent if hot or runs else colors.secondary)
            if runs is False and not hot:
                color.setAlpha(CLOCK_OFF)
            painter.setPen(QPen(color, 1.1 * scale, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            middle = QPointF(rect.x() + rect.width() / 2, rect.y() + rect.height() / 2)
            if is_note and column == CLOCK:
                self._paint_clock(painter, middle, CLOCK_SIZE * scale / 2)
            elif is_note:
                self._paint_cross(painter, middle, CROSS_SIZE * scale / 2)
        painter.restore()

    def _paint_text(self, painter, option, index, is_note: bool, hot: bool) -> None:
        view, rect = self.parent(), option.rect
        scale, colors = scale_of(view), colors_of(view)
        metrics, edge = QFontMetrics(option.font), self._edge()
        if is_note:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.accent))
            painter.drawEllipse(
                QPointF(rect.x() + BULLET_AT * scale, rect.y() + edge + metrics.height() / 2),
                BULLET * scale, BULLET * scale)
        room = rect.adjusted(scaled_px(BULLET_ROOM, scale), edge, 0, -edge)
        painter.setFont(option.font)
        painter.setPen(QColor(
            colors.accent if hot else colors.text if is_note else colors.secondary))
        painter.drawText(room, self._WRAP, broken(index.data(), metrics, room.width()))
        if index.data(UNDER_ROLE):
            painter.setFont(small(option.font))
            painter.setPen(QColor(colors.secondary))
            painter.drawText(room, int(Qt.AlignmentFlag.AlignBottom), index.data(UNDER_ROLE))

    @staticmethod
    def _paint_clock(painter, middle: QPointF, half: float) -> None:
        painter.drawEllipse(middle, half, half)
        painter.drawPolyline([middle - QPointF(0, half * 0.55), middle,
                              middle + QPointF(half * 0.4, half * 0.25)])

    @staticmethod
    def _paint_cross(painter, middle: QPointF, half: float) -> None:
        for down in (half, -half):
            painter.drawLine(middle + QPointF(-half, -down), middle + QPointF(half, down))


class NoteTree(DrawerTree):
    """One column of the list, with the clock and the X of each note in columns of their
    own."""

    tablet_look = "notes"

    def __init__(self):
        super().__init__(ruled=True)
        self.setColumnCount(3)
        self.setHeaderHidden(True)
        self.setIndentation(0)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        # The one picked row is the note in the box, which ``NotesPage._show`` says, and the
        # mouse is on a note, its clock or its X, never on the row.
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(NoteRows(self))
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(NOTE, QHeaderView.ResizeMode.Stretch)
        for column in (CLOCK, CROSS):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        """A note takes other lines at another width, and Qt keeps how tall a row was."""
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.scheduleDelayedItemsLayout()


class NotesPage(CardPage):
    """The Notes tab: a box and the list of notes under it."""

    # A note was entered, so the keyboard can go back to where it came from.
    entered = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._notes = AppSettings.get_sco_notes()
        # The note in the box, by its place in the list, and what was typed before it.
        self._changing: Optional[int] = None
        self._draft = ""
        self.box = NoteBox(self)
        self.box.returnPressed.connect(self._enter)
        self.box.left.connect(self._leave)
        self.list = TreeColumns(self._new_tree, self)
        self._seconds = QTimer(self)
        self._seconds.setInterval(CLOCK_TICK_MS)
        self._seconds.timeout.connect(self.tick)
        layout = StripBox(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_GAP)
        layout.addWidget(self.box)
        layout.addWidget(self.list, 1)
        self.retranslate_ui()

    def strip(self) -> Strip:
        """The tab in the drawer's landscape."""
        return Strip(self, Lines(self, [[search_room(self.box, BOX_MOST)]], mains=[self.list]))

    def _new_tree(self) -> QTreeWidget:
        tree = NoteTree()
        tree.itemClicked.connect(self._on_clicked)
        # A mouse click only, and after that: a tablet's tap sends itemClicked alone, and
        # nobody types on the PC then.
        tree.clicked.connect(self._on_mouse)
        return tree

    def retranslate_ui(self) -> None:
        self.box.setPlaceholderText(tr("sco.notes_add"))
        self._show()

    def load_saved(self) -> None:
        """The notes as they are saved now. Each change here saves all of them, so those
        that Import Settings brought back have to be here before the next."""
        self._notes = AppSettings.get_sco_notes()
        if self._changing is None:
            self._show()
        else:
            self._leave()

    def _show(self) -> None:
        """The list as the notes are now, as far down as it was."""
        places = [tree.verticalScrollBar().value() for tree in self.list.trees]
        self.list.clear()
        for number, note in enumerate(self._notes):
            row = QTreeWidgetItem([note["text"]])
            row.setData(NOTE, _NUMBER, number)
            row.setData(CLOCK, CLOCK_ROLE, "started" in note)
            row.setToolTip(CLOCK, self._clock_tip(note))
            self._set_timer(row, note)
            row.setData(CROSS, CROSS_ROLE, True)
            row.setToolTip(NOTE, tr("sco.notes_edit_tip"))
            row.setToolTip(CROSS, tr("sco.notes_remove_tip"))
            self.list.tree.addTopLevelItem(row)
            row.setSelected(number == self._changing)
        if not self._notes:
            self.list.tree.addTopLevelItem(QTreeWidgetItem([tr("sco.notes_none")]))
        self.list.spread()
        for tree, place in zip(self.list.trees, places):
            tree.doItemsLayout()
            tree.verticalScrollBar().setValue(place)

    @staticmethod
    def _clock_tip(note: dict) -> str:
        if "started" not in note:
            return tr("sco.notes_timer_tip")
        started = QDateTime.fromSecsSinceEpoch(int(note["started"]))
        return tr("sco.notes_started", when=QLocale.system().toString(
            started, QLocale.FormatType.ShortFormat))

    @staticmethod
    def _set_timer(row: QTreeWidgetItem, note: dict) -> None:
        if "started" in note:
            row.setData(NOTE, UNDER_ROLE, timer_text(time.time() - note["started"]))

    def tick(self) -> None:
        """The timers as they are now, asked for by a tablet too while the tab does not
        show."""
        for tree in self.list.trees:
            for place in range(tree.topLevelItemCount()):
                row = tree.topLevelItem(place)
                if row.data(NOTE, _NUMBER) is not None:
                    self._set_timer(row, self._notes[row.data(NOTE, _NUMBER)])

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self.tick()
        self._seconds.start()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        super().hideEvent(event)
        self._seconds.stop()

    def _save(self) -> None:
        AppSettings.set_sco_notes(self._notes)

    def _enter(self) -> None:
        """Enter: a new note, or the one in the box as it reads now. An empty box changes
        no note."""
        text = self.box.text().strip()
        new = self._changing is None
        if text:
            if new:
                self._notes.insert(0, {"text": text})
            else:
                self._notes[self._changing]["text"] = text
            self._save()
        self._leave()
        if text and new:
            self.list.tree.verticalScrollBar().setValue(0)
        # Or a key pressed in the drawer later would still be typed in it.
        self.box.clearFocus()
        self.entered.emit()

    def _leave(self) -> None:
        """No note is being changed any more: the box has what was typed in it before."""
        self._changing, self.box.changing = None, False
        self.box.setText(self._draft)
        self._draft = ""
        self._show()

    def _on_clicked(self, row: QTreeWidgetItem, column: int) -> None:
        number = row.data(NOTE, _NUMBER)
        if number is None:
            return
        if column == CROSS:
            self._remove(number)
        elif column == NOTE:
            self._change(number)
        elif column == CLOCK:
            self._on_clock(self._notes[number])

    def _on_clock(self, note: dict) -> None:
        """Start the note's timer at 0, or end the one that runs."""
        if "started" in note:
            del note["started"]
        else:
            note["started"] = time.time()
        self._save()
        self._show()

    def _on_mouse(self) -> None:
        if self._changing is not None:
            self.box.setFocus()

    def _change(self, number: int) -> None:
        if self._changing is None:
            self._draft = self.box.text()
        self._changing, self.box.changing = number, True
        self.box.setText(self._notes[number]["text"])
        self._show()

    def _remove(self, number: int) -> None:
        del self._notes[number]
        self._save()
        if self._changing == number:
            self._leave()
            return
        if self._changing is not None and self._changing > number:
            self._changing -= 1
        self._show()
