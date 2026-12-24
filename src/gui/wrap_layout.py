"""A row of widgets that goes on to the next line where the width runs out."""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtWidgets import QLayout


def _grows(item) -> bool:
    return bool(item.expandingDirections() & Qt.Orientation.Horizontal)


def _least_width(item) -> int:
    return (item.minimumSize() if _grows(item) else item.sizeHint()).width()


class WrapLayout(QLayout):
    """Widgets side by side in one line, or in as many as it takes, so that a
    narrow window hides none of them. Each stands in the middle of its line.
    Those that expand share what their line has left, as wide as each other
    where their texts let them."""

    def __init__(self, parent=None, gap: Optional[int] = 8, line_gap: Optional[int] = 6):
        """*gap* None is that of the layout it is in, *line_gap* None the same
        as *gap*."""
        super().__init__(parent)
        self._items: list = []
        self._line_gap = line_gap
        if gap is not None:
            self.setSpacing(gap)
        self.setContentsMargins(0, 0, 0, 0)

    # -- what QLayout asks for -----------------------------------------------

    def addItem(self, item):  # noqa: N802 (Qt's name)
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):  # noqa: N802 (Qt's name)
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):  # noqa: N802 (Qt's name)
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802 (Qt's name)
        return Qt.Orientation(0)

    def hasHeightForWidth(self):  # noqa: N802 (Qt's name)
        return True

    def heightForWidth(self, width):  # noqa: N802 (Qt's name)
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect):  # noqa: N802 (Qt's name)
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self):  # noqa: N802 (Qt's name)
        """All of them on one line."""
        sizes = [item.sizeHint() for item in self._items if not item.isEmpty()]
        return QSize(sum(s.width() for s in sizes) + self.spacing() * max(len(sizes) - 1, 0),
                     max((s.height() for s in sizes), default=0))

    def minimumSize(self):  # noqa: N802 (Qt's name)
        """The widest alone on a line."""
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        return size

    # -- the lines -----------------------------------------------------------

    def _lines(self, room: int) -> list[list]:
        """What goes on each line, *room* wide."""
        lines, taken = [[]], 0
        for item in self._items:
            if item.isEmpty():
                continue
            width = _least_width(item)
            if lines[-1] and taken + width > room:
                lines.append([])
                taken = 0
            taken += width + self.spacing()
            lines[-1].append(item)
        return lines

    def _widths(self, line: list, room: int) -> list[int]:
        """How wide each on *line* gets."""
        widths = [_least_width(item) for item in line]
        growing = [i for i, item in enumerate(line) if _grows(item)]
        room -= self.spacing() * (len(line) - 1) + sum(
            width for i, width in enumerate(widths) if i not in growing)
        # The one that needs the most first: more than its share leaves the
        # others less.
        growing.sort(key=lambda i: widths[i], reverse=True)
        for done, i in enumerate(growing):
            widths[i] = max(widths[i], room // (len(growing) - done))
            room -= widths[i]
        return widths

    def _place(self, rect: QRect, move: bool) -> int:
        """Lay the widgets out from *rect*'s top left, as wide as it is, and
        return the height that takes."""
        gap = self.spacing()
        line_gap = gap if self._line_gap is None else self._line_gap
        y = rect.y()
        for line in self._lines(rect.width()):
            height = max((item.sizeHint().height() for item in line), default=0)
            x = rect.x()
            for item, width in zip(line, self._widths(line, rect.width())):
                size = QSize(width, item.sizeHint().height())
                if move:
                    item.setGeometry(QRect(QPoint(x, y + (height - size.height()) // 2), size))
                x += width + gap
            y += height + line_gap
        return y - line_gap - rect.y()
