"""The overlay drawer's Notes tab (5.0.0): short notes the player writes to themself,
such as "Refining at CRU-L1", which are there again the next time.

A box to type in and under it the list, the newest note on top. Enter adds a note and
gives the keyboard back to the game. A click on a note puts it in the box to be changed,
and its X removes it. Each change is saved at once (``AppSettings.set_sco_notes``).
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPointF, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QTreeWidget, QTreeWidgetItem

from src.gui.sco_cards import CARD_GAP, CROSS_ROLE, CardPage, RowDelegate, is_tight, tint
from src.gui.sco_landscape import Lines, Strip, search_room
from src.gui.sco_overlay import DrawerSearch
from src.gui.sco_scale import DrawerTree, StripBox, TreeColumns, colors_of, scale_of
from src.gui.sco_telemetry import ZERO_WIDTH_SPACE
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.sco_scale import scaled_px

# As long as a text from the tablet's page can be (``sco_tablet.MAX_TEXT``).
NOTE_LENGTH = 200
# How wide the box gets in landscape.
BOX_MOST = 400
# The list's columns, and on a note's row which note it is. The line that says there are
# none has no such number.
NOTE, CROSS = 0, 1
_NUMBER = Qt.ItemDataRole.UserRole + 1
# Before a note's text, and over and under it, as ever and in landscape.
BULLET_ROOM, EDGES = 15, (5, 1)
# The bullet's radius and how far in its middle is, and the X with the room it has.
BULLET, BULLET_AT = 2.2, 6
CROSS_SIZE, CROSS_ROOM = 7, 26
# How much of the accent is behind the note in the box, as a list's picked row has it.
PICKED_ALPHA = 60


def broken(text: str, metrics: QFontMetrics, width: int) -> str:
    """*text* with places to go on to the next line in a word wider than *width*, such as a
    link."""
    return " ".join(ZERO_WIDTH_SPACE.join(word) if metrics.horizontalAdvance(word) > width
                    else word for word in text.split(" "))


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
    """A note after its bullet, on as many lines as it takes, and its X. What the mouse is
    on, one or the other, is in the accent."""

    _WRAP = int(Qt.TextFlag.TextWordWrap)

    def _edge(self) -> int:
        view = self.parent()
        return scaled_px(EDGES[is_tight(view)], scale_of(view))

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        view = self.parent()
        scale = scale_of(view)
        room = scaled_px(CROSS_ROOM, scale)
        if index.column() == CROSS:
            return QSize(room, 0)
        width = max(view.viewport().width() - room - scaled_px(BULLET_ROOM, scale), 1)
        metrics = QFontMetrics(option.font)
        text = metrics.boundingRect(QRect(0, 0, width, 1 << 20), self._WRAP,
                                    broken(index.data(), metrics, width))
        return QSize(0, text.height() + 2 * self._edge())

    def paint(self, painter, option, index) -> None:
        view, rect = self.parent(), option.rect
        scale, colors = scale_of(view), colors_of(view)
        number = index.siblingAtColumn(NOTE).data(_NUMBER)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, tint(colors.accent, PICKED_ALPHA))
        hot = number is not None and bool(option.state & QStyle.StateFlag.State_MouseOver)
        if index.column() == CROSS:
            if number is not None:
                half = CROSS_SIZE * scale / 2
                middle = QPointF(rect.x() + rect.width() / 2, rect.y() + rect.height() / 2)
                painter.setPen(QPen(QColor(colors.accent if hot else colors.secondary), 1.1 * scale,
                                    Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for down in (half, -half):
                    painter.drawLine(middle + QPointF(-half, -down), middle + QPointF(half, down))
            painter.restore()
            return
        metrics, edge = QFontMetrics(option.font), self._edge()
        if number is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.accent))
            painter.drawEllipse(
                QPointF(rect.x() + BULLET_AT * scale, rect.y() + edge + metrics.height() / 2),
                BULLET * scale, BULLET * scale)
        painter.setFont(option.font)
        painter.setPen(QColor(
            colors.secondary if number is None else colors.accent if hot else colors.text))
        room = rect.adjusted(scaled_px(BULLET_ROOM, scale), edge, 0, 0)
        painter.drawText(room, self._WRAP, broken(index.data(), metrics, room.width()))
        painter.restore()


class NoteTree(DrawerTree):
    """One column of the list, with the X of each note in a column of its own."""

    tablet_look = "notes"

    def __init__(self):
        super().__init__(ruled=True)
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setIndentation(0)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        # The one picked row is the note in the box, which ``NotesPage._show`` says, and the
        # mouse is on a note or on its X, never on the row.
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(NoteRows(self))
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(NOTE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(CROSS, QHeaderView.ResizeMode.ResizeToContents)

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
            row = QTreeWidgetItem([note, ""])
            row.setData(NOTE, _NUMBER, number)
            row.setData(CROSS, CROSS_ROLE, True)
            row.setToolTip(NOTE, tr("sco.notes_edit_tip"))
            row.setToolTip(CROSS, tr("sco.notes_remove_tip"))
            self.list.tree.addTopLevelItem(row)
            row.setSelected(number == self._changing)
        if not self._notes:
            self.list.tree.addTopLevelItem(QTreeWidgetItem([tr("sco.notes_none"), ""]))
        self.list.spread()
        for tree, place in zip(self.list.trees, places):
            tree.doItemsLayout()
            tree.verticalScrollBar().setValue(place)

    def _save(self) -> None:
        AppSettings.set_sco_notes(self._notes)

    def _enter(self) -> None:
        """Enter: a new note, or the one in the box as it reads now. An empty box changes
        no note."""
        text = self.box.text().strip()
        new = self._changing is None
        if text:
            if new:
                self._notes.insert(0, text)
            else:
                self._notes[self._changing] = text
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
        else:
            self._change(number)

    def _on_mouse(self) -> None:
        if self._changing is not None:
            self.box.setFocus()

    def _change(self, number: int) -> None:
        if self._changing is None:
            self._draft = self.box.text()
        self._changing, self.box.changing = number, True
        self.box.setText(self._notes[number])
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
