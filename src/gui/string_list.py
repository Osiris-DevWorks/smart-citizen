"""The String Editor's list (4.0.1): a ship, an item or a mission on each row,
with its name and its description.

``StringListModel`` holds the rows (``string_groups.StringGroup``) and which of
them show; the window picks those (``entry_filter.filter_strings``) and hands
them over with the words searched for (``set_rows``). It reads the entries live
and never changes one: the window does, and says so (``notify_entry_changed``).
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QRect, Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView, QFrame, QHeaderView, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableView,
)

from src.gui.string_preview import highlight_color
from src.gui.string_table_model import (
    STAR_OFF, STAR_ON, category_label, star_color, status_color, status_label, widest_text,
)
from src.gui.theme import blend, get_title_color, is_light
from src.models.string_model import is_favoritable_ship
from src.utils.entry_filter import STATUSES, row_status
from src.utils.i18n import tr
from src.utils.ship_sort_prefix import get_order, split_ship_name
from src.utils.string_groups import (
    IN_DESCRIPTION, PART_DESCRIPTION, best_match_key, found_in, lowered, marked_text, plain_text,
)

LIST_STAR, LIST_ORDER, LIST_NAME, LIST_DESCRIPTION, LIST_CATEGORY, LIST_STATUS = range(6)
_HEADER_KEYS = ("strings_tab.col_star", "strings_tab.col_order", "strings_tab.col_name",
                "strings_tab.col_description", "strings_tab.col_category", "strings_tab.col_status")

# What the rows are sorted by when no heading is picked.
SORT_BEST, SORT_NAME, SORT_KEY = "best", "name", "key"
SORTS = (SORT_BEST, SORT_NAME, SORT_KEY)

# Where the game highlights a name, as (start, end) pairs of the shown text.
MARKS_ROLE = Qt.ItemDataRole.UserRole + 1
ROW_HEIGHT = 30
# How much of the text's color is left in what is there only to tell rows apart.
_DIMMED = .62
# The least of a description in front of the first word found in it.
_WORDS_BEFORE = 34


def entry_text(entry, favorite_prefix: str) -> str:
    """What the game shows for *entry*: the user's own text, or the one under
    it. A ship's star and sort number have columns of their own, so its name
    comes without them."""
    if not entry.custom_value:
        return entry.original_value
    if is_favoritable_ship(entry):
        return split_ship_name(entry.custom_value, favorite_prefix)[2] or entry.original_value
    return entry.custom_value


class StringListModel(QAbstractTableModel):
    """The rows (see the module's docstring)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list = []
        self._groups: list = []
        self._prefix = "*"
        self._rows: list = []                   # the groups that show, in order
        self._row_of: dict = {}                 # a group's row
        self._group_of: dict = {}               # an entry's group
        self._borrowers: dict = {}              # a title's entry to the groups that go by it
        self._names: dict = {}                  # a group's shown name, once asked for
        self._everything: Optional[list] = None     # every group, best match first with no search
        self.words: list = []
        self._sort, self._column, self._descending = SORT_BEST, None, False

    # -- what it holds -------------------------------------------------------

    def set_source(self, entries: list, groups: list, favorite_prefix: str) -> None:
        """Everything there is (after a load). Nothing shows until ``set_rows``."""
        self.beginResetModel()
        self._entries, self._groups, self._prefix = entries, groups, favorite_prefix
        self._group_of, self._borrowers = {}, {}
        for number, group in enumerate(groups):
            for idx in group.indices():
                self._group_of[idx] = number
            if group.title is not None:
                self._borrowers.setdefault(group.title, []).append(number)
        self._rows, self._row_of, self._names, self._everything = [], {}, {}, None
        self.endResetModel()

    def set_rows(self, groups: list, words: list) -> None:
        """Show *groups* (their numbers), found by searching for *words*."""
        self.layoutAboutToBeChanged.emit()
        self.words = words
        self._rows = groups
        self._sort_rows()
        self.layoutChanged.emit()

    @property
    def groups(self) -> list:
        """Every row there is, shown or not."""
        return self._groups

    def group_at(self, row: int):
        """The ``StringGroup`` on *row*, or None past the last."""
        return self._groups[self._rows[row]] if 0 <= row < len(self._rows) else None

    def group_of_entry(self, idx: int):
        number = self._group_of.get(idx)
        return None if number is None else self._groups[number]

    def row_of_entry(self, idx: int) -> Optional[int]:
        """The row that holds entry *idx*, None while it does not show."""
        return self._row_of.get(self._group_of.get(idx))

    def shown_entries(self) -> list:
        """The entry indices of every string that shows, row by row."""
        return [idx for number in self._rows for idx in self._groups[number].indices()]

    def name_of_entry(self, idx: int) -> str:
        """The name of the row that holds entry *idx*."""
        return self._name(self._group_of[idx])[0]

    def found_in_description(self, group) -> bool:
        """Whether the words searched for are not all in the row's name, and
        its description has the rest."""
        number = self._group_of[group.main()]
        return bool(self.words) and found_in(
            self._name(number)[0], self._description(number), self.words) == IN_DESCRIPTION

    def notify_entry_changed(self, idx: int) -> None:
        """Entry *idx* has another text: its row shows it, where it stands."""
        self._everything = None
        for number in (self._group_of.get(idx), *self._borrowers.get(idx, ())):
            self._names.pop(number, None)
            row = self._row_of.get(number)
            if row is not None:
                self.dataChanged.emit(self.index(row, 0), self.index(row, self.columnCount() - 1))

    def notify_texts_changed(self) -> None:
        """Any of the texts may be another: every row shows its own again."""
        self._names, self._everything = {}, None
        if self._rows:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self._rows) - 1, self.columnCount() - 1))

    # -- the order -----------------------------------------------------------

    def sort_by(self, how: str) -> None:
        """One of ``SORTS``, in place of a heading."""
        self._sort, self._column = how, None
        self._sorted_again()

    def sort(self, column: int, order=Qt.SortOrder.AscendingOrder) -> None:
        """By a heading. The star and the number put what has one first."""
        self._column, self._descending = column, order == Qt.SortOrder.DescendingOrder
        self._sorted_again()

    def _sorted_again(self) -> None:
        self.layoutAboutToBeChanged.emit()
        self._sort_rows()
        self.layoutChanged.emit()

    def _sort_rows(self) -> None:
        if self._column is not None:
            first = self._column_key(self._column)
            self._rows.sort(key=lambda number: (first(number), self._name(number)[0].lower()),
                            reverse=self._descending)
            # What has nothing there comes last, either way round.
            self._rows.sort(key=lambda number: first(number) == "")
        elif self._sort == SORT_NAME:
            self._rows.sort(key=lambda number: self._name(number)[0].lower())
        elif self._sort == SORT_KEY:
            self._rows.sort(key=lambda number: self._main(number).key.lower())
        elif self.words:
            self._rows.sort(key=lambda number: self._best_key(number, self.words))
        else:
            # The same for every filter, so it is worked out once.
            if self._everything is None:
                self._everything = sorted(range(len(self._groups)),
                                          key=lambda number: self._best_key(number, []))
            shown = set(self._rows)
            self._rows = [number for number in self._everything if number in shown]
        self._row_of = {number: row for row, number in enumerate(self._rows)}

    def _best_key(self, number: int, words: list) -> tuple:
        group, main = self._groups[number], self._main(number)
        return best_match_key(
            self._name(number)[0], self._description(number) if words else "", words,
            group.category, main.key, self._is_favorite(main), self._order(main))

    def _column_key(self, column: int):
        """What a heading sorts by, for a group's number. Rows with the same go
        by name."""
        return {
            LIST_STAR: lambda number: not self._is_favorite(self._main(number)),
            LIST_ORDER: lambda number: self._order(self._main(number)),
            LIST_NAME: lambda number: self._name(number)[0].lower(),
            LIST_DESCRIPTION: lambda number: self._description(number).lower(),
            LIST_CATEGORY: lambda number: category_label(self._groups[number].category).lower(),
            LIST_STATUS: lambda number: status_label(self._status(number)).lower(),
        }[column]

    # -- what a row shows ----------------------------------------------------

    def _main(self, number: int):
        return self._entries[self._groups[number].main()]

    def _name(self, number: int) -> tuple:
        """``(text, where it is highlighted, whether it is the row's own)``. A
        mission description with no title of its own goes by the one it shows
        under. With no name at all, or an empty one, a row goes by its key."""
        if number not in self._names:
            group = self._groups[number]
            own = group.name if group.name is not None else group.short
            named, text, marks = own if own is not None else group.title, "", []
            if named is not None:
                text, marks = marked_text(entry_text(self._entries[named], self._prefix))
            self._names[number] = (text or self._main(number).key, marks,
                                   bool(text) and own is not None)
        return self._names[number]

    def _description(self, number: int) -> str:
        idx = self._groups[number].description
        return "" if idx is None else plain_text(entry_text(self._entries[idx], self._prefix))

    def _status(self, number: int) -> str:
        return row_status([self._entries[idx] for idx in self._groups[number].indices()])

    def _is_favorite(self, entry) -> bool:
        return is_favoritable_ship(entry) and split_ship_name(entry.custom_value, self._prefix)[0]

    def _order(self, entry) -> str:
        return get_order(entry.custom_value, self._prefix) if is_favoritable_ship(entry) else ""

    def _around_the_find(self, text: str) -> str:
        """*text* from a little before the first word searched for, when that is
        too far along to be seen."""
        small = lowered(text)
        at = min((found for word in self.words if (found := small.find(word)) >= 0), default=0)
        if at <= _WORDS_BEFORE + 10:
            return text
        # From a word's start, where there is one to see in front of it: Chinese
        # and Japanese have hardly any spaces.
        start = at - _WORDS_BEFORE
        return "…" + text[text.find(" ", start, at) + 1 or start:]

    # -- QAbstractTableModel -------------------------------------------------

    def rowCount(self, _parent=QModelIndex()):  # noqa: N802 (Qt's name)
        return len(self._rows)

    def columnCount(self, _parent=QModelIndex()):  # noqa: N802 (Qt's name)
        return len(_HEADER_KEYS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return tr(_HEADER_KEYS[section])
        if role == Qt.ItemDataRole.TextAlignmentRole and section not in (LIST_STAR, LIST_ORDER):
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        number, column = self._rows[index.row()], index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return self._text(number, column)
        if role == MARKS_ROLE:
            return self._name(number)[1] if column == LIST_NAME else []
        if role == Qt.ItemDataRole.TextAlignmentRole and column in (LIST_STAR, LIST_ORDER):
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ForegroundRole:
            if column == LIST_STATUS:
                return status_color(self._status(number))
            if column == LIST_STAR:
                return star_color(self._is_favorite(self._main(number)))
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip(number, column)
        return None

    def is_dimmed(self, index) -> bool:
        """What is there to tell rows apart, and is not their own name."""
        column = index.column()
        return (column in (LIST_DESCRIPTION, LIST_CATEGORY)
                or column == LIST_NAME and not self._name(self._rows[index.row()])[2])

    def _text(self, number: int, column: int) -> str:
        main = self._main(number)
        if column == LIST_STAR:
            if not is_favoritable_ship(main):
                return ""
            return STAR_ON if self._is_favorite(main) else STAR_OFF
        if column == LIST_ORDER:
            return self._order(main)
        if column == LIST_NAME:
            return self._name(number)[0]
        if column == LIST_DESCRIPTION:
            return self._around_the_find(self._description(number))
        if column == LIST_CATEGORY:
            return category_label(self._groups[number].category)
        return status_label(self._status(number))

    def _tooltip(self, number: int, column: int) -> Optional[str]:
        main = self._main(number)
        if column == LIST_NAME:
            return "\n".join(self._entries[idx].key for idx in self._groups[number].indices())
        if column == LIST_STAR and is_favoritable_ship(main):
            return tr("strings_tab.tip_favorite_remove" if self._is_favorite(main)
                      else "strings_tab.tip_favorite_add")
        if column == LIST_ORDER and is_favoritable_ship(main):
            return tr("strings_tab.tip_sort_order")
        return None

    def part_for_cell(self, index) -> str:
        """Which of its row's strings a cell is about: the description in its
        own column, the one the row goes by everywhere else."""
        parts = [part for part, _idx in self.group_at(index.row()).parts()]
        return (PART_DESCRIPTION if index.column() == LIST_DESCRIPTION
                and PART_DESCRIPTION in parts else parts[0])

    def entry_for_cell(self, index) -> int:
        """The entry a cell is about (``part_for_cell``)."""
        return getattr(self.group_at(index.row()), self.part_for_cell(index))

    def whole_text(self, index) -> str:
        """What a cell shows, however much of it fits."""
        if index.column() == LIST_DESCRIPTION:
            return self._description(self._rows[index.row()])
        return self.data(index) or ""

    def retranslate(self) -> None:
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)
        self.notify_texts_changed()


class StringListDelegate(QStyledItemDelegate):
    """Names and descriptions with the words searched for in the theme's color,
    and what the game highlights in its blue."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ""
        opt.widget.style().drawControl(
            QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        box = opt.rect.adjusted(5, 0, -5, 0)
        shown = opt.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, box.width())
        painter.save()
        painter.setFont(opt.font)
        x = box.left()
        for part, color in self._colored(shown, opt, index):
            painter.setPen(color)
            painter.drawText(QRect(x, box.top(), box.width(), box.height()),
                             int(Qt.AlignmentFlag.AlignVCenter), part)
            x += opt.fontMetrics.horizontalAdvance(part)
        painter.restore()

    @staticmethod
    def _colored(shown: str, opt, index) -> list:
        """*shown* in pieces, each with its color. A picked row keeps one color:
        it has the theme's highlight behind it."""
        palette = opt.palette
        if opt.state & QStyle.StateFlag.State_Selected:
            return [(shown, palette.color(QPalette.ColorRole.HighlightedText))]
        model, plain = index.model(), palette.color(QPalette.ColorRole.Text)
        if model.is_dimmed(index):
            plain = QColor(blend(palette.color(QPalette.ColorRole.Base), plain, _DIMMED))
        colors = [plain] * len(shown)
        marked, found = QColor(highlight_color(is_light(palette))), QColor(get_title_color())
        for start, end in index.data(MARKS_ROLE) or []:
            for i in range(start, min(end, len(shown))):
                colors[i] = marked
        small = lowered(shown)
        for word in model.words:
            at = small.find(word)
            while at >= 0:
                for i in range(at, at + len(word)):
                    colors[i] = found
                at = small.find(word, at + len(word))
        parts, start = [], 0
        for i in range(1, len(shown) + 1):
            if i == len(shown) or colors[i] != colors[start]:
                parts.append((shown[start:i], colors[start]))
                start = i
        return parts


class StringListView(QTableView):
    """The list itself. The star, the number and the category show only where
    they say something (``show_columns``)."""

    def __init__(self, model: StringListModel, parent=None):
        super().__init__(parent)
        self.setModel(model)
        delegate = StringListDelegate(self)
        for column in (LIST_NAME, LIST_DESCRIPTION, LIST_CATEGORY):
            self.setItemDelegateForColumn(column, delegate)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setTabKeyNavigation(False)         # Tab goes on to the editor
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        header.setMinimumSectionSize(24)
        for column in range(model.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(LIST_NAME, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(LIST_DESCRIPTION, QHeaderView.ResizeMode.Stretch)
        header.sectionResized.connect(self._on_column_resized)
        self._name_width = 0            # the user's own, once they have dragged it
        self._placing = False
        self.fit_columns()

    def show_columns(self, ships: bool, category: bool) -> None:
        """The star and the sort number while *ships* show, and the category
        while there is more than one."""
        self.setColumnHidden(LIST_STAR, not ships)
        self.setColumnHidden(LIST_ORDER, not ships)
        self.setColumnHidden(LIST_CATEGORY, not category)
        self._place_name()

    def fit_columns(self, categories=()) -> None:
        """The narrow columns as wide as the longest text they can show, in
        this language."""
        self.setColumnWidth(LIST_STAR, 34)
        self.setColumnWidth(LIST_ORDER, 34)
        for column, texts in ((LIST_STATUS, map(status_label, STATUSES)),
                              (LIST_CATEGORY, map(category_label, categories))):
            heading = self.model().headerData(column, Qt.Orientation.Horizontal)
            self.setColumnWidth(column, widest_text(self, [heading, *texts]))
        self._place_name()

    def name_width(self) -> int:
        """The width the user has given the names, or 0."""
        return self._name_width

    def set_name_width(self, width: int) -> None:
        """Give the names *width*, or with 0 the one they have by themselves."""
        self._name_width = width
        if width:
            self._placing = True
            self.setColumnWidth(LIST_NAME, width)
            self._placing = False
        self._place_name()

    def _place_name(self) -> None:
        """The names' column: a good third of what the narrow ones leave, until
        the user has dragged it."""
        if self._name_width:
            return
        narrow = sum(self.columnWidth(column) for column in range(self.model().columnCount())
                     if column not in (LIST_NAME, LIST_DESCRIPTION))
        self._placing = True
        self.setColumnWidth(LIST_NAME, max(140, round((self.viewport().width() - narrow) * .4)))
        self._placing = False

    def _on_column_resized(self, column: int, _old: int, new: int) -> None:
        if column == LIST_NAME and not self._placing:
            self._name_width = new

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._place_name()
