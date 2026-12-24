"""Log tab: what Smart Citizen has done since it started, a line each.

From the top (4.0.1): a card that says whether anything went wrong, with the
buttons that hand the log on; which lines the list shows, a search, and how it
runs; the list; and the folder that exported logs and crash reports are in. The
Qt-free half, an entry and what it is about, is ``src/utils/session_log.py``.

The list keeps every line whatever it shows, so a filter or a search can be
taken off again, and Copy Log and Export always hand on all of it.
"""
from __future__ import annotations

import html
import logging
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import (
    QEvent, QObject, QPointF, QSize, Qt, QTimer, QUrl, pyqtSignal,
)
from PyQt6.QtGui import (
    QAction, QBrush, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPainterPath,
    QPalette, QPen, QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QStyledItemDelegate, QToolTip, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from src.gui.theme import (
    get_button_color, get_button_text_color, get_title_color, host_in_scroll_area,
)
from src.utils.i18n import tr
from src.utils.session_log import (
    MAX_ENTRIES, MODULE_TABS, LogEntry, clock, entry_from, entry_tab, entry_text, split_message,
    take_early_log,
)
from src.utils.settings import AppSettings

# The list's columns. CODE shows only with Technical details.
WHEN, TAB, CODE, MESSAGE = range(4)
WHEN_WIDTH, CODE_WIDTH = 128, 260
ROW_HEIGHT, ICON_SIZE = 23, 15
LIST_HEIGHT = 160                    # the least it may be squeezed to
SEARCH_WIDTH = (100, 340)            # the least and the most
COPIED_MS = 2000                     # how long Copy Log keeps its tick
# What a line is: the filter button that shows it, its mark and its color.
PLAIN, WARNING, ERROR = 0, logging.WARNING, logging.ERROR
FILTERS = {PLAIN: "show_all", WARNING: "show_warnings", ERROR: "show_errors"}
# The card's dot, and a problem's mark. Each has a darker twin for a light theme.
DOT_SIZE = 16
COLORS = {PLAIN: ("#5CFF8A", "#2e8b50"), WARNING: ("#ffb74d", "#9c4a00"),
          ERROR: ("#FF5C5C", "#b3261e")}
# The card's edge and fill, and a problem's row in the list.
CARD = {PLAIN: ("#359f5b", "rgba(60, 170, 100, 26)"),
        WARNING: ("#8a6a34", "rgba(255, 183, 77, 22)"),
        ERROR: ("#a34343", "rgba(255, 92, 92, 24)")}
ROW_TINT = {WARNING: QColor(255, 183, 77, 24), ERROR: QColor(255, 92, 92, 38)}


def _kind(entry: LogEntry) -> int:
    return ERROR if entry.level >= ERROR else WARNING if entry.level >= WARNING else PLAIN


def _draw_error(path: QPainterPath) -> None:
    path.addEllipse(QPointF(12, 12), 9, 9)
    for x1, x2 in ((8.7, 15.3), (15.3, 8.7)):
        path.moveTo(x1, 8.7)
        path.lineTo(x2, 15.3)


def _draw_warning(path: QPainterPath) -> None:
    path.moveTo(12, 3.2)
    path.lineTo(21.5, 20)
    path.lineTo(2.5, 20)
    path.closeSubpath()
    for top, bottom in ((9.5, 14.2), (17, 17.2)):
        path.moveTo(12, top)
        path.lineTo(12, bottom)


def _draw_tick(path: QPainterPath) -> None:
    path.moveTo(4.5, 12.5)
    path.lineTo(10, 18)
    path.lineTo(19.5, 6.5)


def _icon(draw=None, color: str = "", size: int = ICON_SIZE, pen: float = 1.8) -> QIcon:
    """*draw*'s shape, on a 24 by 24 grid, in *color*. An empty one when there
    is none, so that a line with no mark starts where the others do."""
    ratio = 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    if draw is not None:
        path = QPainterPath()
        draw(path)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size * ratio / 24, size * ratio / 24)
        p.setPen(QPen(QColor(color), pen, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.end()
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)


class _LogEmitter(QObject):
    """Bridge between the stdlib logging system and Qt signals.

    Lives on the main thread; the handler posts entries to it via a signal
    so Qt's event loop delivers them safely regardless of which thread logs.
    """
    entry_logged = pyqtSignal(object)   # a LogEntry


class _QtLogHandler(logging.Handler):
    """logging.Handler that forwards records to a _LogEmitter signal."""

    def __init__(self, emitter: _LogEmitter):
        super().__init__()
        self._emitter = emitter

    def emit(self, record: logging.LogRecord):
        try:
            self._emitter.entry_logged.emit(entry_from(record))
        except Exception:
            self.handleError(record)


class _CutLineTips(QStyledItemDelegate):
    """Shows a line in full to someone who points at it, when it is cut off."""

    def helpEvent(self, event, view, option, index):  # noqa: N802 (Qt's name)
        if event is None or event.type() != QEvent.Type.ToolTip or not index.isValid():
            return super().helpEvent(event, view, option, index)
        text = index.data() or ""
        if self.sizeHint(option, index).width() > view.visualRect(index).width():
            # As rich text, which wraps: a plain tip is one line however long.
            QToolTip.showText(event.globalPos(),
                              f"<p style='white-space: pre-wrap'>{html.escape(text)}</p>", view)
        else:
            QToolTip.hideText()
        return True


class LogTab(QWidget):
    """Tab showing a live stream of application log output."""

    def __init__(self):
        super().__init__()
        # Every line and its row, oldest first.
        self._rows: deque[tuple[LogEntry, QTreeWidgetItem]] = deque()
        # The list keeps to its end. Scrolling up leaves it, a new line goes back.
        self._at_end = True
        # Lines come in bursts: what they change is brought up to date once
        # the burst is in.
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._refresh)
        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(COPIED_MS)
        self._copied_timer.timeout.connect(self._untick)
        self.setup_ui()
        for entry in take_early_log():
            self._append(entry)
        self._emitter = _LogEmitter()
        self._handler = _QtLogHandler(self._emitter)
        self._emitter.entry_logged.connect(self._append)
        logging.getLogger().addHandler(self._handler)

    # ── UI ────────────────────────────────────────────────────────────────────

    def setup_ui(self):
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(16, 12, 16, 10)
        page.setSpacing(10)
        page.addWidget(self._build_card())
        page.addLayout(self._build_tools())
        page.addWidget(self._build_list(), 1)
        self._folder_btn = QPushButton()
        self._folder_btn.clicked.connect(self._open_folder)
        page.addWidget(self._folder_btn, 0, Qt.AlignmentFlag.AlignRight)
        host_in_scroll_area(self, content)
        self.refresh_styles()
        self.retranslate_ui()

    def _build_card(self) -> QFrame:
        self._card = QFrame()
        self._card.setObjectName("logStatus")
        row = QHBoxLayout(self._card)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(14)
        self._dot = QLabel()
        self._dot.setFixedSize(DOT_SIZE, DOT_SIZE)
        row.addWidget(self._dot)
        self._status = QLabel()
        self._status.setStyleSheet("font-weight: bold; font-size: 16px;")
        row.addWidget(self._status, 1)
        self._export_btn = QPushButton()
        self._export_btn.setMinimumSize(130, 42)
        self._export_btn.clicked.connect(self._export)
        row.addWidget(self._export_btn)
        self._copy_btn = QPushButton()
        self._copy_btn.setMinimumHeight(42)
        self._copy_btn.clicked.connect(self._copy_log)
        row.addWidget(self._copy_btn)
        return self._card

    def _build_tools(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        buttons = QHBoxLayout()
        buttons.setSpacing(0)
        self._filters: dict[int, QPushButton] = {}
        for kind in FILTERS:
            button = self._filters[kind] = QPushButton()
            button.setCheckable(True)
            button.setChecked(kind == PLAIN)
            # Not clicked: a screen reader switches one on without a click.
            button.toggled.connect(lambda _on, k=kind: self._pick_filter(k))
            buttons.addWidget(button)
        row.addLayout(buttons)
        self._search = QLineEdit()
        self._search.setClearButtonEnabled(True)
        self._search.setMinimumWidth(SEARCH_WIDTH[0])
        self._search.setMaximumWidth(SEARCH_WIDTH[1])
        self._search.textChanged.connect(self._show_lines)
        row.addWidget(self._search, 1)
        row.addStretch(1)
        self._autoscroll_cb = QCheckBox()
        self._autoscroll_cb.setChecked(True)
        self._autoscroll_cb.toggled.connect(self._follow)
        row.addWidget(self._autoscroll_cb)
        row.addSpacing(6)
        self._technical_cb = QCheckBox()
        self._technical_cb.toggled.connect(self._on_technical_toggled)
        row.addWidget(self._technical_cb)
        row.addSpacing(6)
        self._clear_btn = QPushButton()
        self._clear_btn.clicked.connect(self._clear)
        row.addWidget(self._clear_btn)
        return row

    def _build_list(self) -> QTreeWidget:
        """A row a line. What else a message says, and an error's code, are
        folded under it, a row each."""
        view = self._view = QTreeWidget()
        view.setColumnCount(MESSAGE + 1)
        view.setHeaderHidden(True)
        view.setUniformRowHeights(True)
        # A step of the scroll bar is a row (see _drop_oldest).
        view.setVerticalScrollMode(QTreeWidget.ScrollMode.ScrollPerItem)
        view.setIndentation(16)
        view.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        view.setMinimumHeight(LIST_HEIGHT)
        view.setItemDelegate(_CutLineTips(view))
        view.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        view.itemExpanded.connect(self._show_unfolded)
        view.verticalScrollBar().valueChanged.connect(self._note_place)
        header = view.header()
        # A line too long for the window ends in "…" and shows in full when
        # pointed at, so nothing here scrolls sideways.
        header.setStretchLastSection(True)
        for column in (WHEN, TAB, CODE):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
        view.setColumnWidth(WHEN, WHEN_WIDTH)
        view.setColumnWidth(CODE, CODE_WIDTH)
        view.setColumnHidden(CODE, True)
        self._copy_lines = QAction(view)
        self._copy_lines.setShortcut(QKeySequence.StandardKey.Copy)
        self._copy_lines.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self._copy_lines.triggered.connect(self._copy_selected)
        view.addAction(self._copy_lines)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        return view

    # ── Retranslation and theme ───────────────────────────────────────────────

    def retranslate_ui(self) -> None:
        """Re-apply tr() to every text-bearing widget after a language switch."""
        for widget, key in ((self._export_btn, "export_btn"), (self._copy_btn, "copy_btn"),
                            (self._autoscroll_cb, "auto_scroll_check"),
                            (self._technical_cb, "technical_check"), (self._clear_btn, "clear_btn"),
                            (self._folder_btn, "open_folder_btn")):
            widget.setText(tr(f"log.{key}"))
        for widget, key in ((self._export_btn, "export_tooltip"), (self._copy_btn, "copy_tooltip"),
                            (self._autoscroll_cb, "auto_scroll_tooltip"),
                            (self._technical_cb, "technical_tooltip"),
                            (self._clear_btn, "clear_tooltip"),
                            (self._folder_btn, "open_folder_tooltip")):
            widget.setToolTip(tr(f"log.{key}"))
        self._search.setPlaceholderText(tr("log.search"))
        self._copy_lines.setText(tr("sco.order_copy"))
        # The tabs go by their own names here, and the column by the longest.
        self._tab_names = {tab: tr(f"tabs.{tab}") for tab in MODULE_TABS}
        self._tab_names[""] = AppSettings.APP_NAME
        metrics = self._view.fontMetrics()
        self._view.setColumnWidth(
            TAB, max(metrics.horizontalAdvance(name) for name in self._tab_names.values()) + 24)
        for entry, item in self._rows:
            item.setText(TAB, self._tab_names[entry_tab(entry)])
        self._fit_buttons()
        self._show_lines()                  # the search reads the tabs' names
        self._refresh()

    def _fit_buttons(self) -> None:
        """Room for the tick Copy Log shows and for the longest count on each
        filter, so that nothing on the tab moves as they come and go."""
        icon = self._copy_btn.icon()
        widths = []
        for shown in (QIcon(), self._tick):
            self._copy_btn.setIcon(shown)
            widths.append(self._copy_btn.sizeHint().width())
        self._copy_btn.setIcon(icon)
        self._copy_btn.setMinimumWidth(max(150, *widths))
        for kind, button in self._filters.items():
            button.setText(self._filter_text(kind, MAX_ENTRIES))
            button.setMinimumWidth(button.sizeHint().width())

    def refresh_styles(self) -> None:
        """Re-apply the theme's colors (MainWindow calls this after a live
        theme swap, with its toolbar buttons)."""
        edge, accent = self._blend(.25), get_title_color()
        base = self.palette().color(QPalette.ColorRole.Base)
        sheet = base.lighter(112) if self._on_light() else base.darker(125)
        self._view.setStyleSheet(
            f"QTreeWidget {{ background: {sheet.name()}; border: 1px solid {edge};"
            f" border-radius: 3px; font-size: 12px; }}"
            f" QTreeWidget::item {{ height: {ROW_HEIGHT}px; }}")
        self._search.setStyleSheet(
            f"QLineEdit {{ border: 1px solid {edge}; border-radius: 3px; padding: 4px 8px; }}"
            f" QLineEdit:focus {{ border-color: {accent}; }}")
        button = self.palette().color(QPalette.ColorRole.Button).name()
        for kind, chip in self._filters.items():
            left, right = 4 * (kind == PLAIN), 4 * (kind == ERROR)
            chip.setStyleSheet(
                f"QPushButton {{ padding: 4px 14px; background: {button}; border: 1px solid {edge};"
                f" border-top-left-radius: {left}px; border-bottom-left-radius: {left}px;"
                f" border-top-right-radius: {right}px; border-bottom-right-radius: {right}px;"
                f"{'' if kind == PLAIN else ' border-left: none;'} }}"
                f" QPushButton:checked {{ background: {get_button_color('open')};"
                f" color: {get_button_text_color()}; font-weight: bold; }}")
        big = "font-weight: bold; font-size: 14px; padding: 8px 18px;"
        self._export_btn.setStyleSheet(big)
        self._copy_btn.setStyleSheet(f"background-color: {get_button_color('open')};"
                                     f" color: {get_button_text_color()}; {big}")
        self._tick = _icon(_draw_tick, get_button_text_color(), 16, 3)
        self._clear_btn.setStyleSheet("padding: 4px 12px;")
        self._folder_btn.setStyleSheet("padding: 4px 12px;")
        self._marks = {PLAIN: _icon(), WARNING: _icon(_draw_warning, self._color(WARNING)),
                       ERROR: _icon(_draw_error, self._color(ERROR))}
        for entry, item in self._rows:
            self._color_row(entry, item)
        self._show_card()

    def _on_light(self) -> bool:
        return self.palette().color(QPalette.ColorRole.Window).lightness() > 128

    def _blend(self, share: float) -> str:
        """The color *share* of the way from the window's background to its
        text, which can be seen on every theme."""
        back, text = (self.palette().color(role).getRgb()[:3] for role in (
            QPalette.ColorRole.Window, QPalette.ColorRole.WindowText))
        return QColor(*(round(b + (t - b) * share) for b, t in zip(back, text))).name()

    def _color(self, kind: int) -> str:
        return COLORS[kind][self._on_light()]

    def _color_row(self, entry: LogEntry, item: QTreeWidgetItem) -> None:
        kind, quiet = _kind(entry), QBrush(QColor(self._blend(.6)))
        item.setIcon(WHEN, self._marks[kind])
        item.setForeground(WHEN, quiet)
        item.setForeground(CODE, quiet)
        item.setForeground(TAB, QBrush(QColor(self._color(kind) if kind else get_title_color())))
        if entry.level < logging.INFO:
            item.setForeground(MESSAGE, quiet)
        if kind:
            for column in range(MESSAGE + 1):
                item.setBackground(column, QBrush(ROW_TINT[kind]))
        for i in range(item.childCount()):
            item.child(i).setForeground(MESSAGE, quiet)

    # ── Lines coming in ───────────────────────────────────────────────────────

    def remove_handler(self):
        """Call on app close to avoid logging to a destroyed widget."""
        logging.getLogger().removeHandler(self._handler)

    def _append(self, entry: LogEntry) -> None:
        item = QTreeWidgetItem(
            [clock(entry.created), self._tab_names[entry_tab(entry)], entry.name, entry.message])
        if _kind(entry):
            font = item.font(MESSAGE)
            font.setBold(True)
            item.setFont(MESSAGE, font)
        for line in entry.details.splitlines():
            more = QTreeWidgetItem(["", "", "", line])
            more.setFont(MESSAGE, QFont("Consolas", 9))
            more.setFlags(Qt.ItemFlag.ItemIsEnabled)     # picked with its line
            item.addChild(more)
        self._color_row(entry, item)
        self._rows.append((entry, item))
        self._view.addTopLevelItem(item)
        if not self._shows(entry):
            item.setHidden(True)
        while len(self._rows) > MAX_ENTRIES:
            self._drop_oldest()
        self._follow()

    def _drop_oldest(self) -> None:
        """With Auto-scroll off, what is being read stays where it is: the list
        goes back by the rows that leave above it."""
        _entry, item = self._rows.popleft()
        rows = 0 if item.isHidden() else 1 + item.childCount() * item.isExpanded()
        # Qt goes to the row it makes current in place of one that leaves.
        self._view.setAutoScroll(False)
        self._view.takeTopLevelItem(0)
        self._view.setAutoScroll(True)
        if not self._autoscroll_cb.isChecked():
            bar = self._view.verticalScrollBar()
            bar.setValue(bar.value() - rows)

    def _clear(self):
        self._rows.clear()
        self._view.clear()
        self._refresh()

    # ── What the list shows ───────────────────────────────────────────────────

    def _pick_filter(self, kind: int) -> None:
        """Warnings and Errors can both be on. All is neither."""
        on = {k for k, button in self._filters.items() if k and kind and button.isChecked()}
        for k, button in self._filters.items():
            button.blockSignals(True)
            button.setChecked(k in on if k else not on)
            button.blockSignals(False)
        self._show_lines()

    def _on_technical_toggled(self, on: bool) -> None:
        self._view.setColumnHidden(CODE, not on)
        self._show_lines()

    def _listed(self, entry: LogEntry) -> bool:
        """Every line but a debug one, which is a technical detail. Only a
        start with ``--debug`` writes those."""
        return entry.level >= logging.INFO or self._technical_cb.isChecked()

    def _shows(self, entry: LogEntry) -> bool:
        if not self._listed(entry):
            return False
        if not self._filters[PLAIN].isChecked():
            kind = _kind(entry)
            if not (kind and self._filters[kind].isChecked()):
                return False
        wanted = self._search.text().strip().casefold()
        if not wanted:
            return True
        seen = [clock(entry.created), self._tab_names[entry_tab(entry)], entry.message,
                entry.details]
        if self._technical_cb.isChecked():
            seen.append(entry.name)
        return wanted in "\n".join(seen).casefold()

    def _show_lines(self) -> None:
        """Show the lines the filters, the search and Technical details ask for.
        A picked one stays in view, so that what led to an error is there once
        Errors is off again."""
        for entry, item in self._rows:
            item.setHidden(not self._shows(entry))
        self._at_end = True
        self._refresh()
        picked = self._view.currentItem()
        if picked is not None and picked.isSelected():
            self._bring(picked)

    def show_error(self, message: str) -> None:
        """Bring the error that says *message* into view and pick it, past any
        filter or search that hides it (an error box's Show Log). A failure often
        logs a second error after the one its box shows. The newest error stands
        in for one that is no longer in the list."""
        errors = [(entry, item) for entry, item in reversed(self._rows) if _kind(entry) == ERROR]
        if not errors:
            return
        said, _rest = split_message(message)
        error = next((item for entry, item in errors if entry.message == said), errors[0][1])
        if error.isHidden():
            self._search.clear()
            self._pick_filter(PLAIN)
        self._view.setCurrentItem(error)
        self._bring(error)

    def _show_unfolded(self, item: QTreeWidgetItem) -> None:
        """What opened under *item* comes into view, as much as fits with it:
        the newest line is the last row, so it opened below the list's edge."""
        self._view.scrollToItem(item.child(item.childCount() - 1))
        self._bring(item)

    def _bring(self, item: QTreeWidgetItem) -> None:
        """Bring *item* into view. The list stays there until a new line comes."""
        self._view.scrollToItem(item)
        self._note_place()

    def _note_place(self) -> None:
        bar = self._view.verticalScrollBar()
        self._at_end = bar.value() == bar.maximum()

    def _follow(self) -> None:
        """Go to the newest line, when Auto-scroll is on."""
        self._at_end = True
        self._refresh_soon()

    # ── The card, the counts and the end of the list ──────────────────────────

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._refresh_soon()             # once the list has its size

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._refresh_soon()

    def _refresh_soon(self) -> None:
        if not self._refresh_timer.isActive():
            self._refresh_timer.start(0)

    def _refresh(self) -> None:
        self._refresh_timer.stop()
        for kind, button in self._filters.items():
            button.setText(self._filter_text(kind, self._number_of(kind)))
        self._show_card()
        if self._at_end and self._autoscroll_cb.isChecked() and self.isVisible():
            self._view.scrollToBottom()

    def _number_of(self, kind: int) -> int:
        """How many lines a filter button stands for."""
        return sum(1 for entry, _item in self._rows
                   if self._listed(entry) and (kind == PLAIN or _kind(entry) == kind))

    @staticmethod
    def _filter_text(kind: int, number: int) -> str:
        return f"{tr(f'log.{FILTERS[kind]}')}  {number}"

    def _show_card(self) -> None:
        found = Counter(_kind(entry) for entry, _item in self._rows)
        worst = ERROR if found[ERROR] else WARNING if found[WARNING] else PLAIN
        edge, fill = CARD[worst]
        self._card.setStyleSheet("QFrame#logStatus { border-radius: 6px;"
                                 f" border: 1px solid {edge}; background: {fill}; }}")
        self._dot.setStyleSheet(
            f"border-radius: {DOT_SIZE // 2}px; background: {self._color(worst)};")
        self._status.setText(
            tr("log.status_problems", errors=found[ERROR], warnings=found[WARNING]) if worst
            else tr("log.status_ok"))

    # ── Handing the log on ────────────────────────────────────────────────────

    def log_text(self) -> str:
        """Everything the tab holds, as Copy Log copies it (Send Feedback)."""
        return self._log_text()

    def _log_text(self) -> str:
        return "\n".join(entry_text(entry) for entry, _item in self._rows if self._listed(entry))

    def _copy_log(self) -> None:
        QApplication.clipboard().setText(self._log_text())
        self._copy_btn.setIcon(self._tick)
        self._copied_timer.start()

    def _untick(self) -> None:
        """Not a lambda: the timer of a tab that is gone would still call it,
        with its variables cleared, and that ends the program."""
        self._copy_btn.setIcon(QIcon())

    def _copy_selected(self) -> None:
        """The lines picked in the list, each with what is folded under it."""
        picked = [entry_text(entry) for entry, item in self._rows
                  if item.isSelected() and not item.isHidden()]
        if picked:
            QApplication.clipboard().setText("\n".join(picked))

    def _export(self):
        # Default to the canonical logs/ directory under user data so manual
        # exports land alongside any auto-written crash dumps. The dialog
        # still lets the user redirect elsewhere; passing a full path as the
        # default ``dir`` argument opens the dialog there instead of in the
        # OS-default / last-used location.
        default_name = f"smart_citizen_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        default_path = str(AppSettings.get_logs_dir() / default_name)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("log.export_title"), default_path,
            "Log files (*.log);;Text files (*.txt);;All files (*)"
        )
        if not path:
            return
        try:
            Path(path).write_text(self._log_text(), encoding="utf-8")
        except Exception as e:
            QMessageBox.critical(self, tr("log.export_failed_title"), str(e))

    def _open_folder(self) -> None:
        """The folder that exported logs and crash reports are in, made if it
        is not there yet."""
        try:
            folder = AppSettings.get_logs_dir()
        except OSError as e:
            QMessageBox.critical(self, tr("dialogs.error_title"), str(e))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
