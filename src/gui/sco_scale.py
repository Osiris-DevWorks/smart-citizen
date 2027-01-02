"""Draws the overlay's tabs larger, and in more columns, where there is room.

The Overlay tab's Scale tabs with window size when undocked: a drawer tab in a
window of its own (``sco_detach.DetachedSectionWindow``) grows with that window
instead of staying the size it has in the 340 px drawer. ``PageFit`` does it, for
one page in one window. The sizes are worked out Qt-free in
``src/utils/sco_scale.py``.

What a page is made of says how it fills a window:

* ``Blocks``: a telemetry tab's groups of readings, in as many columns as let
  them be drawn largest.
* ``TreeColumns``: a tree whose rows run on in more columns.
* ``ListColumns``: the same for a plain list.
* ``Panes``: controls over what they are for, or beside it in a wide window.
* ``StripBox``: a page's own column, which in the drawer's landscape is laid out by a
  plan (``sco_landscape.py``).

In the drawer, and with the option off, each is one column with nothing beside
it, and draws what its widgets would by themselves. The tablet view reads them
the same whatever a window shows (``sco_tablet.py``).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Callable, Iterable, NamedTuple, Optional, Sequence

from PyQt6 import sip
from PyQt6.QtCore import (
    QCoreApplication, QEvent, QObject, QPointF, QRect, QSize, Qt, QTimer, pyqtSignal,
)
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QButtonGroup, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLayout, QListView, QListWidget, QPushButton, QScrollArea, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QToolButton, QTreeView, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWIDGETSIZE_MAX, QWidget,
)

from src.utils.sco_scale import (
    BASE_WIDTH, LARGEST_SCALE, MOST_COLUMNS, SCALE_STEP, best_columns, columns_across,
    columns_for, least_scale, run_height, scaled_px, split_blocks, window_scale,
)

# The gap between two blocks under each other, between two columns, and between the
# two halves of one block.
BLOCK_GAP, COLUMN_GAP, HALVES_GAP = 8, 8, 24
# How wide a column of blocks is at the drawer's size: the drawer's own panel
# without its margins.
BLOCK_WIDTH = 318
# The least a column of a tree or a list takes and the gap to the next, and the
# controls beside a list, as wide as they are over it in the drawer.
LIST_WIDTH, LIST_GAP, SIDE_WIDTH = 280, 12, BLOCK_WIDTH
# The least room, at the drawer's size, that puts the controls beside the list.
BESIDE_WIDTH = SIDE_WIDTH + LIST_WIDTH + COLUMN_GAP
# A tab that got smaller for a group that came up (a quantum jump) grows back
# only once there has been room for this long, so its size never pumps.
GROW_BACK_MS = 5000
# How solid a thin line between two rows is, of the theme's secondary color.
RULE_ALPHA = 42
# The arrow of what opens, and the room a button has for one.
ARROW, ARROW_ROOM = 8, 16

# Properties: how large a window's frame is drawn, what a widget or a layout has
# at the drawer's size, and the sizes given by ``keep_sizes``.
_SCALE, _BASE, _SIZES = "scoScale", "scoBase", "scoSizes"
# And the theme's colors, for what is drawn by hand.
_COLORS = "scoColors"
# Until a theme is applied: the drawer's own default.
FALLBACK_COLORS = SimpleNamespace(
    background="#0d1826", text="#d8e8f0", accent="#4FD7E8", secondary="#6FB5D0")
_SETTERS = {"width": "setFixedWidth", "height": "setFixedHeight",
            "min_width": "setMinimumWidth", "min_height": "setMinimumHeight",
            "max_height": "setMaximumHeight"}


def sub_tab_row(parent: Optional[QWidget], modes, pick, label: Optional[QLabel] = None
                ) -> tuple:
    """A row of joined buttons, one per mode in *modes*, *pick(mode)* on a click: the
    row and ``{mode: button}``. *label* goes before them, for what is picked there."""
    row_widget = QWidget(parent)
    row = QHBoxLayout(row_widget)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    if label is not None:
        label.setProperty("role", "secondary")
        row.addWidget(label)
        row.addSpacing(6)
    group = QButtonGroup(row_widget)
    buttons: dict[str, QPushButton] = {}
    for mode in modes:
        button = QPushButton(row_widget)
        button.setObjectName("scoSubTab")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        button.clicked.connect(lambda _checked, m=mode: pick(m))
        group.addButton(button)
        row.addWidget(button, 1)
        buttons[mode] = button
    show_sub_tabs(buttons, modes)
    return row_widget, buttons


def show_sub_tabs(buttons: dict, modes) -> None:
    """Only the buttons of *modes* in a row of joined ones, its two ends rounded
    (drawer_panel_style)."""
    for mode, button in buttons.items():
        button.setVisible(mode in modes)
        edge = "first" if mode == modes[0] else "last" if mode == modes[-1] else "mid"
        if button.property("edge") != edge:
            button.setProperty("edge", edge)
            button.style().unpolish(button)
            button.style().polish(button)


def set_colors_in(root: QWidget, colors) -> None:
    """The theme's *colors* for everything in *root* that draws itself."""
    root.setProperty(_COLORS, colors)


def colors_of(widget: Optional[QWidget]):
    while widget is not None:
        colors = widget.property(_COLORS)
        if colors is not None:
            return colors
        widget = widget.parentWidget()
    return FALLBACK_COLORS


def is_light_theme(colors) -> bool:
    """Whether a theme's ground is a light one, on which a bright color can hardly be read."""
    return QColor(colors.background).lightness() > 128


def scale_of(widget: Optional[QWidget]) -> float:
    """How large *widget* is drawn, against the drawer: 1 there."""
    while widget is not None:
        scale = widget.property(_SCALE)
        if scale:
            return float(scale)
        widget = widget.parentWidget()
    return 1.0


def font_css(scale: float) -> str:
    """The app's font for a window drawn *scale* times as large, to start its
    style sheet with: a font set on a window does not reach the widgets a style
    sheet covers."""
    if scale == 1:
        return ""
    points = QGuiApplication.font().pointSizeF()
    points = points if points > 0 else 9.0
    return (f"QWidget {{ font-size: {points * scale:.3f}pt; }}\n"
            f"QToolTip {{ font-size: {points:.3f}pt; }}\n"        # a window of its own
            "QListWidget::item, QTreeWidget::item { padding: 0px; }\n")


def keep_sizes(widget: QWidget, **sizes: int) -> None:
    """Give *widget* a set size (``_SETTERS``' names) that grows with it."""
    widget.setProperty(_SIZES, sizes)
    _apply_sizes(widget, 1.0)


def _apply_sizes(widget: QWidget, scale: float) -> None:
    for name, length in (widget.property(_SIZES) or {}).items():
        getattr(widget, _SETTERS[name])(scaled_px(length, scale))


def _scale_layouts(layouts: Iterable[QLayout], scale: float) -> None:
    layouts = list(layouts)
    # All of them are read before any is changed: a row with no spacing of its
    # own answers with the one of the layout it is in.
    for layout in layouts:
        if scale != 1 and layout.property(_BASE) is None:
            margins = layout.contentsMargins()
            layout.setProperty(_BASE, [
                margins.left(), margins.top(), margins.right(), margins.bottom(),
                *([layout.horizontalSpacing(), layout.verticalSpacing()]
                  if isinstance(layout, QGridLayout) else [layout.spacing()])])
    for layout in layouts:
        base = layout.property(_BASE)
        if base is None:
            continue                            # never drawn at another size
        left, top, right, bottom, *gaps = (round(length * scale) for length in base)
        layout.setContentsMargins(left, top, right, bottom)
        if isinstance(layout, QGridLayout):
            layout.setHorizontalSpacing(gaps[0])
            layout.setVerticalSpacing(gaps[1])
        else:
            layout.setSpacing(gaps[0])


def lay_out_rows(view: QAbstractItemView) -> None:
    """Have *view* measure its rows again. The call that waits until it is drawn is a protected
    one, which PyQt on Linux, where the reviews run, refuses for a list that Qt made, as a
    drop-down's is. That one measures them at once."""
    if sip.ispycreated(view):
        view.scheduleDelayedItemsLayout()
    else:
        view.doItemsLayout()


def scale_widgets(root: QWidget, scale: float) -> None:
    """Give everything in *root* its size for a window drawn *scale* times as
    large as the drawer. A widget with a look of its own (a style sheet, or
    drawn by itself) has a ``set_scale`` that gives it that look again.
    Whatever is made later, on a page already scaled, is handed here by its
    maker. Fonts come with the window's style sheet (``font_css``)."""
    _scale_layouts(root.findChildren(QLayout), scale)
    for widget in (root, *root.findChildren(QWidget)):
        _apply_sizes(widget, scale)
        if isinstance(widget, QAbstractItemView):
            lay_out_rows(widget)        # its rows go by the scale, not the font alone
        if isinstance(widget, QTreeView):
            base = widget.property(_BASE)
            if base is None:
                base = widget.indentation()
                widget.setProperty(_BASE, base)
            widget.setIndentation(round(base * scale))
        if hasattr(type(widget), "set_scale"):
            widget.set_scale(scale)


def draw_at(root: QWidget, scale: float) -> None:
    """``scale_widgets`` for a window's own frame, or a window by itself:
    everything in it can ask ``scale_of``, now and later."""
    root.setProperty(_SCALE, scale)
    scale_widgets(root, scale)


def lay_out_now(root: QWidget) -> None:
    """Lay out everything in *root* at once, the innermost first, rather than
    when the event loop is back: until then a layout answers with old sizes."""
    kind = QEvent.Type.LayoutRequest.value
    for widget in reversed(root.findChildren(QWidget)):
        QCoreApplication.sendPostedEvents(widget, kind)
    QCoreApplication.sendPostedEvents(root, kind)
    if root.layout() is not None:
        root.layout().activate()


def draw_arrow(painter: QPainter, x: float, y: float, scale: float, down: bool,
               color: str) -> None:
    """The arrow of what opens, pointing *down* while it is open, round (*x*,
    *y*): the style draws its own at one size and in one color only."""
    long, short = ARROW / 2 * scale, ARROW / 4 * scale
    points = ([(-long, -short), (long, -short), (0, short)] if down
              else [(-short, -long), (short, 0), (-short, long)])
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPolygon(QPolygonF([QPointF(x + dx, y + dy) for dx, dy in points]))
    painter.restore()


class DrawerTree(QTreeWidget):
    """A drawer tree, with its rows' arrows as large as the text beside them. *ruled*
    has a thin line between two rows."""

    def __init__(self, parent=None, ruled: bool = False):
        super().__init__(parent)
        self._ruled = ruled

    def drawRow(self, painter, option, index):  # noqa: N802 (Qt's name)
        super().drawRow(painter, option, index)
        if self._ruled and (index.row() or index.parent().isValid()):
            line = QColor(colors_of(self).secondary)
            line.setAlpha(RULE_ALPHA)
            painter.fillRect(QRect(option.rect.topLeft(), QSize(
                self.viewport().width(), max(1, round(scale_of(self))))), line)

    def drawBranches(self, painter, rect, index):  # noqa: N802 (Qt's name)
        if self.model().hasChildren(index):
            self._draw_row_arrow(painter, rect, self.isExpanded(index))

    def _draw_row_arrow(self, painter: QPainter, rect: QRect, down: bool) -> None:
        """In the middle of the row's own step in, the last one of *rect*."""
        draw_arrow(painter, rect.right() + 1 - self.indentation() / 2,
                   rect.y() + rect.height() / 2, scale_of(self), down, colors_of(self).secondary)


# On a heading, and on one that folds whether the rows after it show.
_HEADING = Qt.ItemDataRole.UserRole + 100
_HEADING_OPEN = Qt.ItemDataRole.UserRole + 101


def set_heading(row: QTreeWidgetItem, open_now: Optional[bool]) -> None:
    """Make *row* a heading of a ``HeadedTree``, with an arrow for the rows
    after it, or one that folds nothing (None). What a click on it does is the
    list's to say."""
    row.setData(0, _HEADING, True)
    row.setData(0, _HEADING_OPEN, open_now)


def is_heading(row: QTreeWidgetItem) -> bool:
    return bool(row.data(0, _HEADING))


def heading_open(row: Optional[QTreeWidgetItem]) -> Optional[bool]:
    """Whether the rows after a heading show. None for a row that folds none."""
    return row.data(0, _HEADING_OPEN) if row is not None else None


class HeadedTree(DrawerTree):
    """A drawer tree with headings (``set_heading``). They are rows of the list
    like those they are for, which would else all be in one column of a wide
    window. An empty column as wide as a step in, before the others and counted
    after them, moves every row in, and a heading is drawn over it."""

    def __init__(self, columns: int):
        super().__init__()
        self._margin = columns
        self.setColumnCount(columns + 1)
        self.setTreePosition(0)
        header = self.header()
        header.moveSection(self._margin, 0)
        header.setSectionResizeMode(self._margin, QHeaderView.ResizeMode.Fixed)
        header.setMinimumSectionSize(1)                 # a step in is less than Qt's own
        self.setIndentation(self.indentation())

    def setIndentation(self, step: int) -> None:  # noqa: N802 (Qt's name)
        super().setIndentation(step)
        self.header().resizeSection(self._margin, step)

    def sizeHintForColumn(self, column: int) -> int:  # noqa: N802 (Qt's name)
        """No narrower than Qt would have a column be, which only the margin is."""
        header = self.header()
        around = header.style().pixelMetric(QStyle.PixelMetric.PM_HeaderMargin, None, header)
        return max(super().sizeHintForColumn(column),
                   header.fontMetrics().maxWidth() + 2 * around)

    def drawRow(self, painter, option, index):  # noqa: N802 (Qt's name)
        if not index.data(_HEADING):
            super().drawRow(painter, option, index)
            return
        # The name goes out by the step, what is beside it stays where it is.
        end, step = self.columnViewportPosition(0) + self.columnWidth(0), self.indentation()
        row = option.rect
        for left, right, out in ((row.left(), end - step, step), (end, row.right() + 1, 0)):
            painter.save()
            painter.setClipRect(QRect(left, row.top(), right - left, row.height()),
                                Qt.ClipOperation.IntersectClip)
            painter.translate(-out, 0)
            super().drawRow(painter, option, index)
            painter.restore()

    def drawBranches(self, painter, rect, index):  # noqa: N802 (Qt's name)
        opened = index.data(_HEADING_OPEN)
        if opened is None:
            super().drawBranches(painter, rect, index)
        else:
            self._draw_row_arrow(painter, rect, opened)


class ArrowButton(QToolButton):
    """A button that opens and closes something, with an arrow as large as the
    text beside it."""

    # What the arrow, a picture, is drawn again for: another theme, or a screen with
    # another scaling.
    _DRAWN_FOR = (QEvent.Type.StyleChange, QEvent.Type.PaletteChange,
                  QEvent.Type.DevicePixelRatioChange)

    def __init__(self, open_now: bool, parent=None):
        super().__init__(parent)
        self.setAutoRaise(True)
        self._open = open_now
        self.set_scale(scale_of(self))

    def set_open(self, open_now: bool) -> None:
        self._open = open_now
        self.set_scale(scale_of(self))

    def event(self, event):
        done = super().event(event)
        if event.type() in self._DRAWN_FOR:
            self.set_scale(scale_of(self))
        return done

    def set_scale(self, scale: float) -> None:
        side, ratio = scaled_px(ARROW_ROOM, scale), self.devicePixelRatioF()
        pixmap = QPixmap(round(side * ratio), round(side * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        draw_arrow(painter, side / 2, side / 2, scale, self._open, colors_of(self).secondary)
        painter.end()
        self.setIconSize(QSize(side, side))
        self.setIcon(QIcon(pixmap))


class Plan:
    """What a ``StripBox`` asks of whatever lays it out instead (``sco_landscape.py``)."""

    # The widgets inside the page whose own layout stands still meanwhile.
    shells: Sequence[QWidget] = ()

    def start(self) -> None:
        """The page is laid out by this plan from now on."""

    def stop(self) -> None:
        """And no longer: everything it changed is as it was."""

    def place(self, room: QRect) -> None:
        """Give every part its place in *room*."""

    def height_for(self, _width: int) -> int:
        """How tall it is this wide. -1: as tall as the room it gets."""
        return -1


# The plan of a widget whose parts are placed by the page around it.
SHELL = Plan()


class _Planned:
    """A layout that hands its room to its ``plan`` while it has one. It keeps all it
    holds, in its order, which is what the tablet view reads."""

    plan: Optional[Plan] = None

    def set_plan(self, plan: Optional[Plan]) -> None:
        self.plan = plan
        self.invalidate()

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 (Qt's names from here on)
        if self.plan is None:
            super().setGeometry(rect)
            return
        QLayout.setGeometry(self, rect)
        self.plan.place(self.contentsRect())

    def minimumSize(self) -> QSize:  # noqa: N802
        return super().minimumSize() if self.plan is None else QSize()

    def sizeHint(self) -> QSize:  # noqa: N802
        return super().sizeHint() if self.plan is None else QSize()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return (super().hasHeightForWidth() if self.plan is None
                else self.plan.height_for(BLOCK_WIDTH) >= 0)

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        if self.plan is None:
            return super().heightForWidth(width)
        margins = self.contentsMargins()
        return (self.plan.height_for(width - margins.left() - margins.right())
                + margins.top() + margins.bottom())


class StripBox(_Planned, QBoxLayout):
    """A page's column, or whatever its plan makes of it."""

    def __init__(self, parent=None):
        super().__init__(QBoxLayout.Direction.TopToBottom, parent)


class FlatBox(QBoxLayout):
    """A column whose parts go beside each other where a page is low. The tablet view
    reads it as the column it is all along."""

    def __init__(self, parent=None):
        super().__init__(QBoxLayout.Direction.TopToBottom, parent)

    def lay_flat(self, flat: bool) -> None:
        self.setDirection(QBoxLayout.Direction.LeftToRight if flat
                          else QBoxLayout.Direction.TopToBottom)


class StripGrid(_Planned, QGridLayout):
    """The same for a grid."""


class Blocks(QWidget):
    """Groups of readings, each a block of its own: one under another, as in the
    drawer, or in columns side by side, read down each column in turn."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # In reading order. One in ``boxed`` shows and hides by itself, any
        # other shows while something in it does (``sync_shown``).
        self.blocks: list[QWidget] = []
        self.boxed: set[QWidget] = set()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(COLUMN_GAP)
        self._columns: list[QVBoxLayout] = []
        # The blocks in each column, by their place in ``blocks``.
        self._runs: list[list[int]] = [[]]
        self._new_column()

    def _new_column(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(BLOCK_GAP)
        column.addStretch()
        self._row.addLayout(column, 1)
        self._columns.append(column)
        return column

    def add_block(self, block: QWidget, boxed: bool = False) -> None:
        """*block* under the last one."""
        self._runs[-1].append(len(self.blocks))
        self.blocks.append(block)
        if boxed:
            self.boxed.add(block)
        column = self._columns[len(self._runs) - 1]
        column.insertWidget(column.count() - 1, block)      # before the stretch

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        """In all of the width there is. The first time it shows Qt can give it another
        size while it is told of the one before, and then never tells its layout."""
        super().showEvent(event)
        self._row.setGeometry(self.rect())

    def sync_shown(self) -> None:
        """Hide a block with nothing showing in it, or its gap would stay."""
        for block in self.blocks:
            if block not in self.boxed:
                kids = block.findChildren(
                    QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                block.setVisible(any(not kid.isHidden() for kid in kids))

    def shown(self) -> list[int]:
        """The blocks that show, by their place in ``blocks``."""
        return [i for i, block in enumerate(self.blocks) if not block.isHidden()]

    def least_width(self) -> int:
        """How wide the widest block that shows has to be: a long word in some
        language can take more than the drawer has."""
        return max((self.blocks[i].minimumSizeHint().width() for i in self.shown()), default=0)

    def heights(self, width: int) -> list[int]:
        """How tall each block that shows is, *width* wide."""
        blocks = [self.blocks[i] for i in self.shown()]
        return [block.heightForWidth(width) if block.hasHeightForWidth()
                else block.sizeHint().height() for block in blocks]

    @property
    def columns(self) -> int:
        return len(self._runs)

    def set_columns(self, columns: int, heights: Optional[list[int]] = None) -> None:
        """Lay the blocks in *columns*, evened out by their *heights* (those of
        the blocks that show). Hidden ones go with the one before them."""
        shown = self.shown()
        if columns <= 1 or heights is None or len(heights) != len(shown):
            runs = [list(range(len(self.blocks)))]
        else:
            starts = [shown[run[0]] for run in
                      split_blocks(heights, columns, BLOCK_GAP * scale_of(self)) if run]
            starts[0] = 0
            runs = [list(range(first, last))
                    for first, last in zip(starts, starts[1:] + [len(self.blocks)])]
        if runs == self._runs:
            return
        self._runs = runs
        while len(self._columns) < len(runs):
            _scale_layouts([self._new_column()], scale_of(self))
        for number, column in enumerate(self._columns):
            run = runs[number] if number < len(runs) else []
            for place, i in enumerate(run):
                column.insertWidget(place, self.blocks[i])
            self._row.setStretch(number, 1 if run else 0)


class Panes(QWidget):
    """A tab's controls and what they are for: the controls on top, as in the
    drawer, or beside it where the window is wide."""

    def __init__(self, side: QWidget, main: QWidget, gap: int, parent=None):
        super().__init__(parent)
        self.side, self.main = side, main
        self._gap = gap
        self._look = (False, 1.0)               # beside, and at what scale
        self._box = StripBox(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(gap)
        self._box.addWidget(side)
        self._box.addWidget(main, 1)

    @property
    def beside(self) -> bool:
        return self._look[0]

    def set_beside(self, beside: bool) -> None:
        scale = scale_of(self)
        if (beside, scale) == self._look:
            return                              # Qt lays out again for any setSpacing
        self._look = (beside, scale)
        self._box.setDirection(QBoxLayout.Direction.LeftToRight if beside
                               else QBoxLayout.Direction.TopToBottom)
        self._box.setAlignment(self.side, Qt.AlignmentFlag.AlignTop if beside
                               else Qt.AlignmentFlag(0))
        self._box.setSpacing(round((COLUMN_GAP if beside else self._gap) * scale))
        width = scaled_px(SIDE_WIDTH, scale)
        self.side.setMinimumWidth(width if beside else 0)
        self.side.setMaximumWidth(width if beside else QWIDGETSIZE_MAX)


class TreeColumns(QWidget):
    """A tree whose rows run on in more columns where there is room and they
    need it. ``tree`` is the one that is filled and read: before that, ``clear``
    or ``gather`` brings its rows back, and ``spread`` deals them out after.
    *make_tree* makes each column's tree, its signals connected."""

    # A list whose rows should all show (``usual_rows``) was filled again.
    refilled = pyqtSignal()

    def __init__(self, make_tree: Callable[[], QTreeWidget], parent=None):
        super().__init__(parent)
        # How many rows it has with nothing searched for, where they should all
        # show at once (``PageFit``). 0 for one that is as long as its search.
        self.usual_rows = 0
        # How tall a row was when there last was one, and at what scale.
        self._last_row = (0, 1.0)
        self._make_tree = make_tree
        self._most, self._rows, self._by_rows = 1, 0, False
        # Whether it takes all the columns there is room for, or what its rows need.
        self._fill = False
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(LIST_GAP)
        self.tree = make_tree()
        self.trees = [self.tree]
        self._row.addWidget(self.tree, 1)

    @property
    def columns(self) -> int:
        """How many columns the rows are in now."""
        return sum(not tree.isHidden() for tree in self.trees)

    def set_most(self, most: int, fill: bool = False) -> None:
        """There is room for *most* columns now: deal the rows out again where
        that changes how many they take. With *fill* they take all of them, as in
        the drawer's landscape, where a list is wide and low."""
        anew = fill and (most, fill) != (self._most, self._fill)
        self._most, self._fill = most, fill
        if anew or not fill and self._wanted() != self.columns:
            self.gather()
            self.spread(self._by_rows)

    def _wanted(self) -> int:
        if self._most == 1 or self._fill:
            return self._most
        room = self.tree.viewport().height() // max(self.row_height(), 1)
        return columns_for(self._rows, room, self._most)

    def row_height(self) -> int:
        """How tall a row is now, or would be while a search leaves none. In a
        list that should all show it is the tallest one: a heading has no tick
        box, which can be taller than the text."""
        scale, rows = scale_of(self), self.tree.topLevelItemCount()
        if rows:
            look_at = range(rows if self.usual_rows else 1)
            self._last_row = (max(map(self.tree.sizeHintForRow, look_at)), scale)
        height, drawn_at = self._last_row
        return round(height * scale / drawn_at)

    def clear(self) -> None:
        for tree in self.trees:
            tree.clear()

    def gather(self) -> None:
        """Every row in ``tree``, in order, as they stand."""
        for tree in self.trees[1:]:
            while tree.topLevelItemCount():
                _move_row(tree, self.tree)

    def spread(self, by_rows: bool = False) -> None:
        """Deal the rows out over the columns, the first ones in the first. With
        *by_rows* what shows under them counts too, for a list that opens its
        rows itself."""
        count = self.tree.topLevelItemCount()
        self._by_rows = by_rows
        heights = [_rows_showing(self.tree.topLevelItem(i), by_rows) for i in range(count)]
        self._rows = sum(heights)
        runs = split_blocks(heights, self._wanted())
        self._keep_headings(runs, heights)
        while len(self.trees) < len(runs):
            tree = self._make_tree()
            self.trees.append(tree)
            self._row.addWidget(tree, 1)
            scale_widgets(tree, scale_of(self))
        for number, tree in enumerate(self.trees[1:], 1):
            tree.setVisible(number < len(runs))
            for _ in runs[number] if number < len(runs) else ():
                _move_row(self.tree, tree, len(runs[0]))
        if self.usual_rows:
            self.refilled.emit()

    def _keep_headings(self, runs: list[list[int]], heights: list[int]) -> None:
        """Take a heading that ends one of *runs* over to the rows it is for,
        where the next one has room for it."""
        most = max((sum(heights[i] for i in run) for run in runs), default=0)
        for run, after in zip(runs, runs[1:]):
            if (len(run) > 1 and heading_open(self.tree.topLevelItem(run[-1]))
                    and sum(heights[i] for i in after) < most):
                after.insert(0, run.pop())


def _rows_showing(item: Optional[QTreeWidgetItem], opened: bool = True) -> int:
    """How many rows it takes: none while it is hidden, and what shows under
    it only with *opened*."""
    if item is None or item.isHidden():
        return 0
    kids = item.childCount() if opened and item.isExpanded() else 0
    return 1 + sum(_rows_showing(item.child(i)) for i in range(kids))


def _open_rows(item: QTreeWidgetItem) -> Iterable[QTreeWidgetItem]:
    if item.isExpanded():
        yield item
    for i in range(item.childCount()):
        yield from _open_rows(item.child(i))


def _move_row(source: QTreeWidget, target: QTreeWidget, place: int = 0) -> None:
    """The row at *place* of *source* to the end of *target*, open as it was
    (a tree forgets what was open in a row that leaves it, but not that the
    row is hidden)."""
    item = source.topLevelItem(place)
    opened = list(_open_rows(item)) if item is not None else []
    item = source.takeTopLevelItem(place)
    if item is not None:
        target.addTopLevelItem(item)
        for row in opened:
            row.setExpanded(True)


class _CellDelegate(QStyledItemDelegate):
    """Each row is as wide as its cell of a list in columns. By itself it is as
    wide as its text beside a check box of the style's size, so with a larger
    one the text was cut."""

    def sizeHint(self, option, index):  # noqa: N802 (Qt's name)
        return QSize(self.parent().cell, super().sizeHint(option, index).height())


class ListColumns(QListWidget):
    """A list that runs on in more columns, read across, where there is room and
    it needs them. ``settle`` works that out again after it was filled."""

    def __init__(self, parent=None, rows: Optional[QStyledItemDelegate] = None,
                 cells: Optional[QStyledItemDelegate] = None):
        """*rows* draws its rows in one column, and *cells* in more, each as wide as
        its cell. It never scrolls sideways, so they keep a long name inside."""
        super().__init__(parent)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._most = 1
        self.columns = 1
        self.cell = 0                   # how wide a column is, 0 while there is but one
        self._settling = False
        self._plain, self._cells = rows or self.itemDelegate(), cells or _CellDelegate(self)
        for delegate in (self._plain, self._cells):
            delegate.setParent(self)
        self.setItemDelegate(self._plain)

    def set_most(self, most: int) -> None:
        self._most = most
        self.settle()

    def settle(self) -> None:
        if self._settling or self._most == self.columns == 1:
            return
        # A scroll bar that came or went for the new columns would resize the
        # list, which would ask again from in here.
        self._settling = True
        try:
            self._settle()
        finally:
            self._settling = False

    def _settle(self) -> None:
        row = self._row_height()
        room = self.maximumViewportSize()               # without the scroll bars
        columns = columns_for(self.count(), room.height() // row, self._most)
        wide = columns > 1
        self.setItemDelegate(self._cells if wide else self._plain)
        if columns != self.columns:
            self.columns = columns
            self.setFlow(QListView.Flow.LeftToRight if wide else QListView.Flow.TopToBottom)
            self.setWrapping(wide)
            self.setResizeMode(QListView.ResizeMode.Adjust if wide else QListView.ResizeMode.Fixed)
        # Qt lays wrapped rows out beside the scroll bar whether it shows or
        # not, one as wide as the style's own, and starts a new line for a row
        # that would end right at the edge.
        width = room.width() - max(self.verticalScrollBar().sizeHint().width(),
                                   self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))
        cell = (width - 1) // columns if wide else 0
        if cell != self.cell:
            self.cell = cell
            self.scheduleDelayedItemsLayout()

    def _row_height(self) -> int:
        """How tall a row of one line is, whatever its cell is now."""
        if not self.count():
            return 1
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        return max(self._plain.sizeHint(option, self.model().index(0, 0)).height(), 1)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        # Qt keeps each row as tall as it was, where its name may take more lines now.
        if self.columns == 1 and event.size().width() != event.oldSize().width():
            self.scheduleDelayedItemsLayout()
        self.settle()


class _Taken(NamedTuple):
    """What a page takes, measured in pixels as it is drawn: how tall each of
    its parts is, how wide a column of them, and what the window holds around
    them across and down. The gap between two parts and between two columns are
    the drawer's own. *bar* is what a scroll bar takes from the columns once
    not everything fits."""

    heights: list[int]
    gap: int
    column: int
    between: int
    across: int
    down: int
    bar: int = 0


class PageFit(QObject):
    """Keeps *page* as large as the window it is in has room for.

    *frame* is what the window shows, *page* and its title included, and
    *restyle* gives it its look for a scale. ``set_on`` turns this on and off.
    ``fit`` works everything out at once, for the window as it is now, and
    ``later`` once the event loop is back, after something in it changed."""

    def __init__(self, window: QWidget, frame: QWidget, page: QWidget,
                 restyle: Callable[[float], None]):
        super().__init__(window)
        self.on = False
        self.scale = 1.0
        self._window, self._frame, self._page = window, frame, page
        self._restyle = restyle
        # A telemetry tab's blocks, and what they scroll in.
        self._blocks: Optional[Blocks] = page.findChild(Blocks)
        self._area: Optional[QScrollArea] = page.findChild(QScrollArea)
        # What the page took at each scale it was drawn at as it is now. What
        # fits at another scale is worked out from the one it has, which whole
        # pixels put a little off, so without this two scales could each send
        # the tab to the other.
        self._drawn: dict[float, _Taken] = {}
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(0)
        self._soon.timeout.connect(self._readings_changed)
        self._grow_back = QTimer(self)
        self._grow_back.setSingleShot(True)
        self._grow_back.setInterval(GROW_BACK_MS)
        self._grow_back.timeout.connect(self.fit)
        self._lists = page.findChildren(TreeColumns)
        if self._blocks is not None:
            self._blocks.installEventFilter(self)
        for columns in self._lists:
            columns.refilled.connect(self.later)

    def set_on(self, on: bool) -> None:
        if on != self.on:
            self.on = on
            self.fit()

    def later(self) -> None:
        if self.on:
            self._soon.start()

    def release(self) -> None:
        """The page goes back to the drawer: as it was there."""
        self._soon.stop()
        self._grow_back.stop()
        if self._blocks is not None:
            self._blocks.removeEventFilter(self)
        while self._lists:
            self._lists.pop().refilled.disconnect(self.later)
        self.on = False
        self._draw(1.0)
        self._arrange()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.LayoutRequest:
            self.later()                        # a reading came, went or changed
        return False

    # -- working it out ------------------------------------------------------

    def fit(self) -> None:
        """Draw the page as large as fits in the window, in the columns that
        suit its shape."""
        if not self._window.isVisible() or sip.isdeleted(self._page):
            return                              # its showEvent asks again
        self._grow_back.stop()
        if self.on:
            self._fill()
        else:
            self._draw(1.0)
            self._arrange()

    def _readings_changed(self) -> None:
        """What shows in the blocks changed, the window did not: smaller, or in
        other columns, at once where it no longer fits, but larger only once
        there has been room for ``GROW_BACK_MS``."""
        if not (self.on and self._window.isVisible()) or sip.isdeleted(self._page):
            return
        if not self._shows_blocks():
            self.fit()
            return
        _columns, scale, _scrolls = self._best(self._measure())
        if scale < self.scale or not self._blocks_fit():
            self.fit()
        elif scale == self.scale:
            self._grow_back.stop()
        elif not self._grow_back.isActive():
            self._grow_back.start()

    def _shows_blocks(self) -> bool:
        """A telemetry tab hides its blocks while it only says why there is
        nothing to show."""
        return (self._blocks is not None and self._blocks.isVisibleTo(self._window)
                and bool(self._blocks.shown()))

    def _blocks_fit(self) -> bool:
        viewport = self._blocks.parentWidget()
        return self._blocks.heightForWidth(viewport.width()) <= viewport.height()

    def _draw(self, scale: float) -> None:
        """Everything in the window *scale* times as large as in the drawer."""
        if scale == self.scale:
            return
        self.scale = scale
        self._restyle(scale)
        draw_at(self._frame, scale)

    def _fill(self) -> None:
        """Draw the page at the scale that suits it, look again there, and go
        on until that says the same. A page made for one size of window
        (``sco_cockpit_page``) says itself how large it is in this one."""
        scale_in = getattr(self._page, "scale_in", None)
        if scale_in is not None:
            self._draw(scale_in(self._window.width(), self._window.height()))
            return
        for _ in range(20):                     # two or three, but never for ever
            lay_out_now(self._frame)
            taken = self._measure()
            if taken is None:                   # there is always more of it to show
                self._draw(window_scale(self._window.width(), self._window.height()))
                lay_out_now(self._frame)
                break
            columns, scale, scrolls = self._best(taken)
            settled = scale == self.scale
            self._draw(scale)
            if self._shows_blocks():
                self._blocks.set_columns(columns, taken.heights)
                self._let_it_scroll(scrolls)
            if settled:
                break
        if not self._shows_blocks():
            self._arrange()

    def _arrange(self) -> None:
        """How many columns the lists have room for, and whether the controls
        are beside theirs."""
        width = self._window.width() / self.scale if self.on else 0
        if self._blocks is not None:
            self._blocks.set_columns(1)
            self._let_it_scroll(True)
        for panes in self._page.findChildren(Panes):
            panes.set_beside(width >= BESIDE_WIDTH)
        for kind in (TreeColumns, ListColumns):
            for columns in self._page.findChildren(kind):
                columns.set_most(columns_across(width, LIST_WIDTH, LIST_GAP))

    def _let_it_scroll(self, on: bool) -> None:
        """A scroll bar beside the blocks where they need one, as in the drawer
        (*on*), or none at all, for as long as they are drawn to fit. One that
        came and went with the sizes tried made each of them a new one every
        time it was looked at, and two sent the tab to each other without end.
        Qt also keeps one standing while a text beside it needs another line."""
        self._area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if on else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def _measure(self) -> Optional[_Taken]:
        """What the page takes as it is drawn now: its blocks, or the rows of a
        list that should all show. None for any other list."""
        width, height, scale = self._window.width(), self._window.height(), self.scale
        if self._shows_blocks():
            # Without the scroll bar, which may show now but not once they fit.
            room = self._area.maximumViewportSize()
            margins = self._blocks.layout().contentsMargins()
            # A block that needs more than its share would take it from the one
            # beside it, whose texts then wrap into more lines than were counted.
            column = max(round(BLOCK_WIDTH * scale), self._blocks.least_width())
            return _Taken(self._blocks.heights(column), BLOCK_GAP, column, COLUMN_GAP,
                          width - room.width() + margins.left() + margins.right(),
                          height - room.height(),
                          self._area.verticalScrollBar().sizeHint().width())
        for columns in self._page.findChildren(TreeColumns):
            row = columns.row_height() if columns.usual_rows else 0
            if row > 0:
                across, column = width - columns.width(), round(LIST_WIDTH * scale)
                # What is over it, where that fits in the drawer, fits here too:
                # in a tall window it was drawn so large that the scan decoder's
                # name was cut off in some languages.
                over = self._least_over(columns)
                if over <= round(BASE_WIDTH * scale) - across:
                    column = max(column, over)
                return _Taken([row] * columns.usual_rows, 0, column, LIST_GAP, across,
                              height - columns.tree.viewport().height())
        return None

    def _least_over(self, columns: TreeColumns) -> int:
        """How wide the rows beside its list have to be: those of the page it is
        on, which is a sub-tab's on Minerals (5.0.0), not the tab's whole page."""
        holder = columns.parentWidget()
        rows = holder.layout() if holder is not None and holder.layout() else self._page.layout()
        return max((rows.itemAt(i).minimumSize().width() for i in range(rows.count())
                    if rows.itemAt(i).widget() is not columns), default=0)

    def _best(self, taken: _Taken) -> tuple[int, float, bool]:
        """The columns and the scale that suit the page as it is now, and whether
        it scrolls there."""
        width, height = self._window.width(), self._window.height()
        if self._drawn.get(self.scale) != taken:
            # Something else shows than when the others were measured.
            if self.scale in self._drawn:
                self._drawn.clear()
            self._drawn[self.scale] = taken
        least = least_scale(width, height)

        def work_out(across: int) -> tuple[int, float]:
            """The same for a window this wide, by what the page takes now."""
            return best_columns(
                [each / self.scale for each in taken.heights], taken.gap,
                taken.column / self.scale, taken.between, across, height, least,
                (taken.across / self.scale, taken.down / self.scale))

        columns, worked_out = work_out(width)
        # A list's rows are whole pixels, and its font grows by whole points,
        # so they can stay as tall for a step or two: what one scale took says
        # too little of the next. One step over what was worked out is worth a
        # look, or a window came back from a large size at another scale than
        # it started at (Minerals on Windows, 5.0.0).
        # Only where it is as wide as that, though: what is over the list, the
        # scan decoder's name, holds it back in some languages.
        top = worked_out
        up = round(worked_out + SCALE_STEP, 2)
        wide = (columns * taken.column + (columns - 1) * taken.between + taken.across)
        if (self._blocks is None and up <= LARGEST_SCALE and up not in self._drawn
                and wide / self.scale * up <= width):
            top = up
        # The one it is drawn at now is never left for a smaller one while it
        # fits. One it was not drawn at yet is worth a look up to *top*, and
        # not above.
        scale = max(top, self.scale)
        while scale >= least:
            if scale in self._drawn:
                fitting = self._fitting(scale, columns, width, height)
            else:
                fitting = columns if scale <= top else 0
            if fitting:
                return fitting, scale, False
            scale = round(scale - SCALE_STEP, 2)
        # Nothing fits, so it scrolls, in the columns that go beside the bar.
        return work_out(width - taken.bar)[0], least, True

    def _fitting(self, scale: float, columns: int, width: int, height: int) -> int:
        """In how many columns the page fits at *scale*, by what it took when it
        was drawn at it: *columns* if it does in those, 0 where it fits in
        none."""
        taken = self._drawn[scale]
        gap, between = round(taken.gap * scale), round(taken.between * scale)
        for count in (columns, *range(1, MOST_COLUMNS + 1)):
            runs = split_blocks(taken.heights, count, gap)
            wide = len(runs) * taken.column + (len(runs) - 1) * between + taken.across
            tall = max(run_height(taken.heights, run, gap) for run in runs) + taken.down
            if wide <= width and tall <= height:
                return count
        return 0
