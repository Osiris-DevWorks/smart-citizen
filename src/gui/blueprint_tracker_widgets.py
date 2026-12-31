"""The Blueprint Tracker tab's own widgets (4.0.1): the card with its ring, the two
lists and the steps a first start shows. Like ``tab_pieces``, they say nothing by
themselves: the tab sets every text.
"""
from __future__ import annotations

from typing import Callable, Iterable

from PyQt6.QtCore import QPointF, QRectF, QSignalBlocker, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX, QAbstractItemView, QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout,
    QLabel, QLayout, QListWidget, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate,
    QStyleOptionButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.gui.tab_pieces import edge_color, shade, style_card_button
from src.gui.theme import get_title_color


class WideButton(QPushButton):
    """A button at least *least* px wide, and wider where its text needs it in
    some language: a plain minimum width lets a layout cut the text off."""

    def __init__(self, least: int, parent=None):
        super().__init__(parent)
        self._least = least

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return super().sizeHint().expandedTo(QSize(self._least, 0))

    def text_width(self) -> int:
        """The width its own text needs, whatever its least width."""
        return super().sizeHint().width()

    def set_least(self, least: int) -> None:
        """Another least width, for a button as wide as another one. Only a
        change: Qt lays the page out again after each one."""
        if least != self._least:
            self._least = least
            self.updateGeometry()


def search_icon(color: str) -> QIcon:
    """A magnifying glass, on the 24 by 24 grid of the overlay's icons."""
    size, ratio = 16, 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * ratio / 24, size * ratio / 24)
    p.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawEllipse(QPointF(10, 10), 6, 6)
    p.drawLine(QPointF(14.5, 14.5), QPointF(20, 20))
    p.end()
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


# -- the card -----------------------------------------------------------------

class ProgressRing(QWidget):
    """How much is done: a ring filled that far, around its percent."""

    SIZE, PEN = 48, 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self._done, self._total = 0, 0
        self.setFixedSize(self.SIZE, self.SIZE)

    def set_progress(self, done: int, total: int) -> None:
        self._done, self._total = done, total
        self.update()

    def percent(self) -> int:
        """0 only with none done and 100 only with all of them: the rounding
        never says either too soon."""
        if not self._done:
            return 0
        if self._done >= self._total:
            return 100
        return min(99, max(1, round(100 * self._done / self._total)))

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        palette = QApplication.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        inset = self.PEN / 2 + 1
        ring = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        p.setPen(QPen(QColor(edge_color(palette)), self.PEN))
        p.drawEllipse(ring)
        percent = self.percent()
        if percent:
            p.setPen(QPen(QColor(get_title_color()), self.PEN, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            # From the top, clockwise, in sixteenths of a degree.
            p.drawArc(ring, 90 * 16, -round(360 * 16 * percent / 100))
        font = self.font()
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        p.setPen(palette.color(QPalette.ColorRole.WindowText))
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), f"{percent}%")


class ProgressCard(QFrame):
    """The card on top of the tab: the ring, the words beside it (``words``) and
    the buttons (``buttons``), on a tint of the theme's accent."""

    TINT = ("#4FD7E8", "#1a73c7")               # the second for a light theme

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("progressCard")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 9, 18, 9)
        row.setSpacing(14)
        self.ring = ProgressRing()
        row.addWidget(self.ring)
        self.words = QVBoxLayout()
        self.words.setSpacing(2)
        row.addLayout(self.words, 1)
        self.buttons = QHBoxLayout()
        row.addLayout(self.buttons)

    def refresh_styles(self) -> None:
        """The theme's colors, again after a theme swap."""
        # The app's palette: the card's own gives its tint as the window color
        # once it has one, and so read a dark theme as a light one.
        palette = QApplication.palette()
        tint = QColor(shade(self.TINT, palette))
        self.setStyleSheet(
            f"QFrame#progressCard {{ border: 1px solid {edge_color(palette)}; border-radius: 6px;"
            f" background: rgba({tint.red()}, {tint.green()}, {tint.blue()}, 26); }}")


class SeenCheckBox(QCheckBox):
    """A tick box whose box can be seen while it is empty: the style's own edge
    is a shade of the page behind it."""

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        if option.state & QStyle.StateFlag.State_KeyboardFocusChange \
                and option.state & QStyle.StateFlag.State_HasFocus:
            return                              # the style's own edge shows the focus
        box = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        p = QPainter(self)
        p.setPen(QColor(edge_color(QApplication.palette(), .6 if self.isEnabled() else .25)))
        p.drawRect(box.adjusted(0, 0, -1, -1))


# -- the lists ----------------------------------------------------------------

class BlueprintRow(QTreeWidgetItem):
    """One blueprint in a list: the *texts* of its columns, the *keys* they sort
    by (a size is a number, and so is how many missions) and its hover text."""

    def __init__(self, name: str, texts: "list[str]", keys: tuple, tip: str):
        super().__init__(texts)
        self._keys = keys
        # The bare name, whatever the column shows (#221): every filter, move
        # and saved list goes by it.
        self.setData(0, Qt.ItemDataRole.UserRole, name)
        for column in range(len(texts)):
            self.setToolTip(column, tip)

    def name(self) -> str:
        return self.data(0, Qt.ItemDataRole.UserRole)

    def __lt__(self, other) -> bool:
        column = self.treeWidget().sortColumn()
        return self._keys[column] < other._keys[column]


class _RowDelegate(QStyledItemDelegate):
    """Rows tall enough to click, and the columns after the name dimmed."""

    HEIGHT, DIM = 22, .62

    def initStyleOption(self, option, index):  # noqa: N802 (Qt's name)
        super().initStyleOption(option, index)
        if index.column():
            text = option.palette.color(QPalette.ColorRole.Text)
            text.setAlphaF(self.DIM)
            option.palette.setColor(QPalette.ColorRole.Text, text)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt's name)
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), self.HEIGHT))
        return size


def _between(value: int, least: int, most: int) -> int:
    return min(max(value, least), most)


class BlueprintList(QTreeWidget):
    """One of the two lists: a row for each blueprint, sorted by the heading
    clicked last, the name to start with."""

    NAME, TYPE, MISSIONS = range(3)
    # The columns' widths, least and most: the missions take a share of the
    # list, the type what the name's first NAME_WIDTH px leave, the name the
    # rest. The type's most is its longest text in Russian, the longest of all.
    NAME_WIDTH, TYPE_WIDTH = 200, (84, 272)
    MISSIONS_SHARE, MISSIONS_WIDTH = .24, (64, 240)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: "dict[str, BlueprintRow]" = {}
        self.setColumnCount(3)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(True)
        self.setAllColumnsShowFocus(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setItemDelegate(_RowDelegate(self))
        self.setMinimumSize(240, 120)
        header = self.header()
        header.setSectionsMovable(False)
        # The last one stretches, but Qt never makes it narrower than it was
        # last set to.
        header.resizeSection(self.MISSIONS, self.MISSIONS_WIDTH[0])
        # The columns follow the list's width until the player drags one.
        self._fits, self._fitting = True, False
        header.sectionResized.connect(self._on_section_resized)
        self.setSortingEnabled(True)
        self.sortByColumn(self.NAME, Qt.SortOrder.AscendingOrder)

    def rows(self) -> "list[BlueprintRow]":
        """Every row, from the top."""
        return [self.topLevelItem(i) for i in range(self.topLevelItemCount())]

    def shown(self) -> "list[BlueprintRow]":
        """The rows no filter hides."""
        return [row for row in self.rows() if not row.isHidden()]

    def picked_names(self) -> "list[str]":
        """The names of the picked rows that show (#374 review). Hiding a row
        does not take its pick away, so one picked before a filter hid it must
        not be moved: Remove would silently take a blueprint out of Owned that
        the player can no longer see. It stays picked for when the filter goes."""
        return [row.name() for row in self.shown() if row.isSelected()]

    def pick(self, names: Iterable[str]) -> None:
        """Pick the rows of *names* and no others, the first of them in view."""
        wanted = set(names)
        rows = [row for row in self.shown() if row.name() in wanted]
        with QSignalBlocker(self):              # told once, not row by row
            self.clearSelection()
            for row in rows:
                row.setSelected(True)
        self.itemSelectionChanged.emit()
        if rows:
            self.scrollToItem(rows[0], QAbstractItemView.ScrollHint.PositionAtCenter)

    def show_names(self, names: "set[str]", make: "Callable[[str], BlueprintRow]",
                   passes: "Callable[[str], bool]", anew: bool = False) -> None:
        """Hold exactly *names*: what is no longer wanted goes, what is new is
        made by *make* and hidden unless it *passes*, and every other row stays
        as it is, so the list keeps its place and what is picked in it. *anew*
        makes every row again, for rows that would now read differently."""
        if not anew and names == self._rows.keys():
            return
        picked: "set[str]" = set()
        with QSignalBlocker(self):              # told once, not row by row
            if anew:
                picked = {name for name, row in self._rows.items() if row.isSelected()}
                self.clear()
                self._rows = {}
            self.setSortingEnabled(False)       # and sorted once
            for name in self._rows.keys() - names:
                self.takeTopLevelItem(self.indexOfTopLevelItem(self._rows.pop(name)))
            new = {name: make(name) for name in names - self._rows.keys()}
            self.addTopLevelItems(list(new.values()))
            self._rows.update(new)
            self.setSortingEnabled(True)
            for name in picked & names:
                self._rows[name].setSelected(True)
            self.filter(passes)
        self.itemSelectionChanged.emit()

    def filter(self, passes: "Callable[[str], bool]") -> None:
        """Hide the rows whose names *passes* turns down."""
        for row in self.rows():
            row.setHidden(not passes(row.name()))

    # -- the widths of the columns ---------------------------------------------

    def _on_section_resized(self, column: int, _old: int, _new: int) -> None:
        # The last one only takes what the others leave.
        if column != self.MISSIONS and not self._fitting:
            self._fits = False

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        if not self._fits:
            return
        room = self.viewport().width()
        missions = _between(round(room * self.MISSIONS_SHARE), *self.MISSIONS_WIDTH)
        kind = _between(room - self.NAME_WIDTH - missions, *self.TYPE_WIDTH)
        self._fitting = True
        self.header().resizeSection(self.NAME, room - kind - missions)
        self.header().resizeSection(self.TYPE, kind)
        self._fitting = False


# -- what is in Owned and not counted -----------------------------------------

class NameList(QWidget):
    """A heading, a line about the names under it, and the names."""

    ROW, ROWS = 17, (3, 8)                      # px a row, and how many show

    def __init__(self, parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.heading, self.about = QLabel(), QLabel()
        self.heading.setStyleSheet("font-weight: bold;")
        self.about.setProperty("role", "secondary")
        for label in (self.heading, self.about):
            label.setWordWrap(True)
            # No taller than its lines: room to spare is the list's.
            policy = label.sizePolicy()
            policy.setVerticalPolicy(QSizePolicy.Policy.Fixed)
            label.setSizePolicy(policy)
            column.addWidget(label)
        self.names = QListWidget()
        self.names.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        column.addWidget(self.names, 1)
        column.addStretch()                     # what a short list does not take

    def show_names(self, names: Iterable[str]) -> None:
        """Hold *names*, A to Z. With none, none of this shows."""
        names = sorted(names, key=str.lower)
        self.names.clear()
        self.names.addItems(names)
        self.names.setStyleSheet(
            f"QListWidget {{ border: 1px solid {edge_color(QApplication.palette())}; }}")
        # As tall as its names, and only a long list grows with the box.
        height = self.ROW * _between(len(names), *self.ROWS) + 8
        self.names.setMinimumHeight(height)
        self.names.setMaximumHeight(height if len(names) <= self.ROWS[1] else QWIDGETSIZE_MAX)
        self.setVisible(bool(names))

    def picked(self) -> "list[str]":
        return [item.text() for item in self.names.selectedItems()]


class UnlistedDialog(QDialog):
    """The owned blueprints the card does not count: the ones no mission gives
    and, with a button that takes them out of Owned, the names no item has."""

    remove_requested = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(520)
        column = QVBoxLayout(self)
        column.setSpacing(14)
        column.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)    # _fit does it
        self.no_mission, self.unknown = NameList(), NameList()
        self.no_mission.names.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for part in (self.no_mission, self.unknown):
            column.addWidget(part, 1)
        row = QHBoxLayout()
        self.remove, self.close_button = QPushButton(), QPushButton()
        for button in (self.remove, self.close_button):
            button.setStyleSheet("padding: 4px 16px;")
        # Enter closes. Nothing is taken out of Owned but by its own button.
        self.remove.setAutoDefault(False)
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.accept)
        self.remove.clicked.connect(lambda: self.remove_requested.emit(self.unknown.picked()))
        self.unknown.names.itemSelectionChanged.connect(self._refresh_remove)
        row.addWidget(self.remove)
        row.addStretch()
        row.addWidget(self.close_button)
        column.addLayout(row)
        # Not on the first list, which would show its first name as if picked.
        self.close_button.setFocus()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._fit()                             # each part has its own font only now

    def show_names(self, no_mission: Iterable[str], unknown: Iterable[str]) -> None:
        self.no_mission.show_names(no_mission)
        self.unknown.show_names(unknown)
        self.remove.setVisible(bool(unknown))
        self._refresh_remove()
        if self.isVisible():
            self._fit()

    def _fit(self) -> None:
        """As tall as what shows needs at this width, and never less: Qt's own
        least height is for a far narrower box, whose lines wrap more."""
        self.layout().activate()
        height = self.layout().totalHeightForWidth(self.width())
        self.setMinimumHeight(height)
        self.resize(self.width(), height)

    def _refresh_remove(self) -> None:
        self.remove.setEnabled(bool(self.unknown.picked()))


# -- the first start ----------------------------------------------------------

class StartStep(QFrame):
    """One thing to do on a first start: its number, what it does and the
    button that does it. The one to press next is lit."""

    def __init__(self, number: str, lit: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("startStep")
        self._lit = lit
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 14, 20, 14)
        row.setSpacing(18)
        self.number = QLabel(number)
        self.number.setFixedSize(34, 34)
        self.number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.number)
        self.about = QLabel()
        self.about.setWordWrap(True)
        row.addWidget(self.about, 1)
        self.button = WideButton(250)
        row.addWidget(self.button)
        self.refresh_styles()

    def refresh_styles(self) -> None:
        """The theme's colors, again after a theme swap."""
        palette = QApplication.palette()
        back, text = (palette.color(role).name() for role in (
            QPalette.ColorRole.Window, QPalette.ColorRole.WindowText))
        edge = get_title_color() if self._lit else edge_color(palette)
        self.setStyleSheet(
            f"QFrame#startStep {{ border: 1px solid {edge}; border-radius: 6px; }}")
        fill, ink = (edge, back) if self._lit else ("transparent", text)
        self.number.setStyleSheet(
            f"background: {fill}; color: {ink}; border: 1px solid {edge}; border-radius: 17px;"
            " font-weight: bold; font-size: 15px;" if self.number.text() else "")
        style_card_button(self.button, self._lit)
