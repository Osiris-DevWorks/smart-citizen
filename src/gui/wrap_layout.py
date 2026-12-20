"""A row of widgets that goes on to the next line where the width runs out."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtWidgets import QLayout


class WrapLayout(QLayout):
    """Widgets side by side in one line, or in as many as it takes, so that a
    narrow window hides none of them. Each stands in the middle of its line."""

    def __init__(self, parent=None, gap: int = 8, line_gap: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._gap, self._line_gap = gap, line_gap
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
        return QSize(sum(s.width() for s in sizes) + self._gap * max(len(sizes) - 1, 0),
                     max((s.height() for s in sizes), default=0))

    def minimumSize(self):  # noqa: N802 (Qt's name)
        """The widest alone on a line."""
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        return size

    # -- the lines -----------------------------------------------------------

    def _place(self, rect: QRect, move: bool) -> int:
        """Lay the widgets out from *rect*'s top left, as wide as it is, and
        return the height that takes."""
        lines, width = [[]], 0
        for item in self._items:
            if item.isEmpty():
                continue
            size = item.sizeHint()
            if lines[-1] and width + self._gap + size.width() > rect.width():
                lines.append([])
                width = 0
            width += size.width() + (self._gap if lines[-1] else 0)
            lines[-1].append((item, size))
        y = rect.y()
        for line in lines:
            height = max((size.height() for _item, size in line), default=0)
            x = rect.x()
            for item, size in line:
                if move:
                    item.setGeometry(QRect(QPoint(x, y + (height - size.height()) // 2), size))
                x += size.width() + self._gap
            y += height + self._line_gap
        return y - self._line_gap - rect.y()
