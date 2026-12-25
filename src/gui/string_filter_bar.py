"""The String Editor's filters (4.0.1), all of them always in view.

The search box with the texts it looks in, a button for each category, a tick
for each state, favorites and blueprint missions, each with how many rows it
holds. A narrow window puts them on more lines and hides none. The full table
has two more of its own here (``set_view``), and its boxes under the headings.

What they are set to is ``filters()``, a ``entry_filter.StringFilters``, and
``changed`` says when to read it again.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPointF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
    QWidget,
)

from src.gui.string_table_model import category_label, status_filter_label
from src.gui.theme import edge_color, get_title_color
from src.gui.wrap_layout import WrapLayout
from src.utils.entry_filter import (
    ALL_CATEGORIES, SEARCH_CURRENT, SEARCH_CUSTOM, SEARCH_DEFAULT, SEARCH_KEY, STATUSES, Matches,
    StringFilters,
)
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.string_groups import category_place

# The texts a search looks in go by their columns' names.
SEARCH_IN = {SEARCH_KEY: "strings_tab.col_key", SEARCH_DEFAULT: "strings_tab.col_default_value",
             SEARCH_CURRENT: "strings_tab.col_current_value",
             SEARCH_CUSTOM: "strings_tab.col_custom_value"}
# How long after the last key a search starts.
SEARCH_DELAY_MS = 300
# A category button's corners, and the height its label lines up with.
_BUTTON_RADIUS, _LINE_HEIGHT = 13, 28


def show_on(button: QPushButton, text: str) -> None:
    """Put *text* on a button whose style turns it bold while it is checked, and
    make it wide enough for that at any time."""
    button.setText(text)
    button.ensurePolished()
    bold = QFont(button.font())
    bold.setBold(True)
    button.setMinimumWidth(0)
    button.setMinimumWidth(
        button.sizeHint().width() + QFontMetrics(bold).horizontalAdvance(text)
        - button.fontMetrics().horizontalAdvance(text))


def segment_style(palette: QPalette, first: bool, last: bool) -> str:
    """The style of one of a row of joined buttons, the checked one filled."""
    accent, back = get_title_color(), palette.color(QPalette.ColorRole.Window).name()
    left, right = (4 if first else 0), (4 if last else 0)
    return (f"QPushButton {{ border: 1px solid {edge_color(palette)}; padding: 5px 13px;"
            f" background: transparent;"
            f" border-top-left-radius: {left}px; border-bottom-left-radius: {left}px;"
            f" border-top-right-radius: {right}px; border-bottom-right-radius: {right}px; }}"
            f" QPushButton:hover, QPushButton:focus {{ border-color: {accent}; }}"
            f" QPushButton:checked {{ background: {accent}; color: {back}; font-weight: bold; }}")


def _search_icon(color: str) -> QIcon:
    pix = QPixmap(36, 36)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(1.5, 1.5)
    p.setPen(QPen(QColor(color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawEllipse(QPointF(10, 10), 6.5, 6.5)
    p.drawLine(QPointF(15, 15), QPointF(21, 21))
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def _with_count(text: str, count: Optional[int]) -> str:
    return text if count is None else f"{text}  {count:,}"


class StringFilterBar(QWidget):
    """The filters (see the module's docstring)."""

    changed = pyqtSignal()
    clear_requested = pyqtSignal()
    # One of AppSettings.STRING_VIEWS, picked here.
    view_picked = pyqtSignal(str)
    group_sort_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._counts: Optional[Matches] = None
        self._view = AppSettings.STRING_VIEW_LIST
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self.changed)

        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(9)
        page.addLayout(self._search_row())
        self._frame = QFrame()
        self._frame.setObjectName("stringFilters")
        rows = QVBoxLayout(self._frame)
        rows.setContentsMargins(12, 7, 12, 7)
        rows.setSpacing(6)
        self._category_label, self._status_label = QLabel(), QLabel()
        rows.addLayout(self._category_row())
        rows.addLayout(self._tick_row())
        page.addWidget(self._frame)

        self.set_categories(())
        self.refresh_styles()
        self.retranslate_ui()
        self.set_view(self._view)

    # -- what there is -------------------------------------------------------

    def _search_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(16)
        self.search_box = QLineEdit()
        self.search_box.setObjectName("stringSearch")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.setMinimumWidth(180)
        self._search_action = self.search_box.addAction(
            QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.search_box.textChanged.connect(lambda _text: self._search_timer.start())
        # Enter searches at once.
        self.search_box.returnPressed.connect(self._search_now)
        row.addWidget(self.search_box, 1)

        holder = QWidget()
        ticks = WrapLayout(holder, gap=12)
        self._search_in_label = QLabel()
        ticks.addWidget(self._search_in_label)
        self.search_in = {}
        for name in SEARCH_IN:
            self.search_in[name] = self._tick(ticks, checked=True)
        row.addWidget(holder, 0, Qt.AlignmentFlag.AlignVCenter)

        switch = QHBoxLayout()
        switch.setSpacing(0)
        self._view_group = QButtonGroup(self)
        self.view_buttons = {}
        for view in AppSettings.STRING_VIEWS:
            button = self.view_buttons[view] = QPushButton()
            button.setCheckable(True)
            self._view_group.addButton(button)
            button.clicked.connect(lambda _on, v=view: self._pick_view(v))
            switch.addWidget(button)
        row.addLayout(switch)
        return row

    def _category_row(self) -> QHBoxLayout:
        holder = QWidget()
        self._category_line = WrapLayout(holder, gap=7)
        self._category_group = QButtonGroup(self)
        self.category_buttons: dict = {}
        self.clear_filters_btn = QPushButton()
        self.clear_filters_btn.clicked.connect(self.clear_requested)
        row = self._labelled(self._category_label, holder)
        row.addWidget(self.clear_filters_btn, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _tick_row(self) -> QHBoxLayout:
        holder = QWidget()
        line = WrapLayout(holder, gap=16)
        self.status_checks = {status: self._tick(line, checked=True) for status in STATUSES}
        self._separators = [self._separator(line)]
        self.favorites_only_check = self._tick(line)
        self._separators.append(self._separator(line))
        # #156: isolate blueprint missions. BP Titles keeps missions whose title
        # is tagged [BP]/[BP?]; BP Descriptions those whose text has a POTENTIAL
        # BLUEPRINTS section. Checking both shows either.
        self.bp_titles_check = self._tick(line)
        self.bp_descs_check = self._tick(line)
        # The full table's own. #329: narrows it to ONLY ship/vehicle name rows
        # -- the exact set the favorite prefix + ASOP sort-order mechanism
        # reads. The list has a row for each ship, so there Ships does this.
        #
        # The label reads "Ship/Vehicle Names Only", NOT "Ship & Vehicle ...":
        # Qt reads "&" in a widget label as a mnemonic marker, so the ampersand
        # is swallowed and the following letter renders underlined. Same
        # applies to any translation of this key.
        self._separators.append(self._separator(line))
        self.ship_vehicle_names_only_check = self._tick(line)
        self.grouped_sort_btn = QPushButton()
        self.grouped_sort_btn.clicked.connect(self.group_sort_requested)
        line.addWidget(self.grouped_sort_btn)
        return self._labelled(self._status_label, holder)

    @staticmethod
    def _labelled(label: QLabel, holder: QWidget) -> QHBoxLayout:
        """A line of filters with its name in front, level with the first."""
        label.setMinimumHeight(_LINE_HEIGHT)
        holder.layout().setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(label, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(holder, 1)
        return row

    def _tick(self, line: WrapLayout, checked: bool = False) -> QCheckBox:
        tick = QCheckBox()
        tick.setChecked(checked)
        tick.setMinimumHeight(_LINE_HEIGHT)
        tick.toggled.connect(lambda _on: self.changed.emit())
        line.addWidget(tick)
        return tick

    @staticmethod
    def _separator(line: WrapLayout) -> QFrame:
        separator = QFrame()
        separator.setFixedSize(QSize(1, 16))
        line.addWidget(separator)
        return separator

    def set_categories(self, categories) -> None:
        """A button for each of *categories* in their order, after one for all
        of them. The picked one stays picked while it is still there."""
        in_order = [ALL_CATEGORIES, *sorted(
            categories, key=lambda c: (category_place(c), category_label(c).lower()))]
        if in_order == list(self.category_buttons):
            return
        picked = self.category()
        for button in self.category_buttons.values():
            self._category_group.removeButton(button)
            self._category_line.removeWidget(button)
            button.setParent(None)
            button.deleteLater()
        self.category_buttons = {}
        for category in in_order:
            button = self.category_buttons[category] = QPushButton()
            button.setCheckable(True)
            button.setProperty("none", False)
            button.setToolTip(tr("filters.category_tooltip"))
            button.clicked.connect(lambda _on: self.changed.emit())
            self._category_group.addButton(button)
            self._category_line.addWidget(button)
        self.category_buttons.get(picked, self.category_buttons[ALL_CATEGORIES]).setChecked(True)
        self._show_texts()

    # -- what they are set to ------------------------------------------------

    def category(self) -> str:
        return next((name for name, button in self.category_buttons.items() if button.isChecked()),
                    ALL_CATEGORIES)

    def filters(self, columns: tuple = ()) -> StringFilters:
        """What the filters are set to, with the full table's own *columns*."""
        full_table = self._view == AppSettings.STRING_VIEW_TABLE
        return StringFilters(
            text=self.search_box.text(),
            fields=frozenset(name for name, tick in self.search_in.items() if tick.isChecked()),
            category=self.category(),
            statuses=frozenset(name for name, tick in self.status_checks.items()
                               if tick.isChecked()),
            favorites_only=self.favorites_only_check.isChecked(),
            bp_titles_only=self.bp_titles_check.isChecked(),
            bp_descs_only=self.bp_descs_check.isChecked(),
            ship_vehicle_names_only=full_table and self.ship_vehicle_names_only_check.isChecked(),
            columns=tuple(columns) if full_table else (),
        )

    def clear(self) -> None:
        """Every filter back to showing everything, announced once."""
        was = self.blockSignals(True)
        self.search_box.clear()
        for tick in (*self.search_in.values(), *self.status_checks.values()):
            tick.setChecked(True)
        for tick in (self.favorites_only_check, self.bp_titles_check, self.bp_descs_check,
                     self.ship_vehicle_names_only_check):
            tick.setChecked(False)
        self.category_buttons[ALL_CATEGORIES].setChecked(True)
        self.blockSignals(was)
        self._search_now()

    def _search_now(self) -> None:
        self._search_timer.stop()
        self.changed.emit()

    # -- the two views -------------------------------------------------------

    def set_view(self, view: str) -> None:
        """Show *view* as the one picked, with the filters it has."""
        self._view = view
        self.view_buttons[view].setChecked(True)
        for widget in (self._separators[-1], self.ship_vehicle_names_only_check,
                       self.grouped_sort_btn):
            widget.setVisible(view == AppSettings.STRING_VIEW_TABLE)

    def _pick_view(self, view: str) -> None:
        if view != self._view:
            self.set_view(view)
            self.view_picked.emit(view)

    # -- how many rows each holds --------------------------------------------

    def set_counts(self, counts: Optional[Matches]) -> None:
        """Show how many rows each filter holds, or no numbers for None."""
        self._counts = counts
        self._show_texts()

    def _show_texts(self) -> None:
        counts = self._counts
        for name, button in self.category_buttons.items():
            text = tr("filters.status_all") if name == ALL_CATEGORIES else category_label(name)
            count = None if counts is None else (
                sum(counts.categories.values()) if name == ALL_CATEGORIES
                else counts.categories[name])
            if button.property("none") != (count == 0):     # greyed out, and still there to click
                button.setProperty("none", count == 0)
                button.style().unpolish(button)
                button.style().polish(button)
            show_on(button, _with_count(text, count))
        for name, tick in self.status_checks.items():
            tick.setText(_with_count(status_filter_label(name),
                                     None if counts is None else counts.statuses[name]))
        for tick, key, name in (
                (self.favorites_only_check, "filters.favorites_only", "favorites"),
                (self.bp_titles_check, "filters.bp_titles_only", "bp_titles"),
                (self.bp_descs_check, "filters.bp_descs_only", "bp_descs")):
            tick.setText(_with_count(tr(key), None if counts is None else getattr(counts, name)))

    # -- words and colors ----------------------------------------------------

    def retranslate_ui(self) -> None:
        self.search_box.setPlaceholderText(tr("filters.search_placeholder"))
        self._search_in_label.setText(tr("filters.search_in"))
        for name, tick in self.search_in.items():
            tick.setText(tr(SEARCH_IN[name]))
        for view, button in self.view_buttons.items():
            show_on(button, tr(f"filters.view_{view}"))
        self._category_label.setText(tr("filters.category_label"))
        self._status_label.setText(tr("filters.status_label"))
        self.clear_filters_btn.setText(tr("filters.clear_filters_btn"))
        self.clear_filters_btn.setToolTip(tr("filters.clear_filters_tooltip"))
        self.ship_vehicle_names_only_check.setText(tr("filters.ship_vehicle_names_only"))
        self.grouped_sort_btn.setText(tr("filters.group_sort_btn"))
        for widget, key in ((self.favorites_only_check, "favorites_only"),
                            (self.bp_titles_check, "bp_titles_only"),
                            (self.bp_descs_check, "bp_descs_only"),
                            (self.ship_vehicle_names_only_check, "ship_vehicle_names_only"),
                            (self.grouped_sort_btn, "group_sort"),
                            *((tick, "status") for tick in self.status_checks.values()),
                            *((b, "category") for b in self.category_buttons.values())):
            widget.setToolTip(tr(f"filters.{key}_tooltip"))
        # The two names take the same room, so their filters line up.
        labels = self._category_label, self._status_label
        for label in labels:
            label.setMinimumWidth(max(each.sizeHint().width() for each in labels))
        self._show_texts()

    def refresh_styles(self) -> None:
        """The theme's colors (again, after a live theme swap)."""
        palette = self.palette()
        accent, edge = get_title_color(), edge_color(palette)
        back, text = (palette.color(role).name() for role in (
            QPalette.ColorRole.Window, QPalette.ColorRole.WindowText))
        dim = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText).name()
        self._frame.setStyleSheet(
            f"QFrame#stringFilters {{ border: 1px solid {edge}; border-radius: 6px; }}"
            f" QFrame#stringFilters > QLabel {{ color: {accent}; font-weight: bold; }}")
        self.search_box.setStyleSheet(
            f"QLineEdit {{ font-size: 15px; padding: 6px 5px; border: 2px solid {accent};"
            f" border-radius: 5px; background: palette(base); }}")
        self._search_action.setIcon(_search_icon(accent))
        # One sheet for all the buttons, so that new ones have it too.
        self._category_line.parentWidget().setStyleSheet(
            f"QPushButton {{ border: 1px solid {edge}; border-radius: {_BUTTON_RADIUS}px;"
            f" padding: 4px 12px; font-size: 12px; background: transparent; color: {text}; }}"
            f" QPushButton[none=\"true\"] {{ color: {dim}; }}"
            f" QPushButton:hover, QPushButton:focus {{ border-color: {accent}; }}"
            f" QPushButton:checked {{ background: {accent}; border-color: {accent}; color: {back};"
            f" font-weight: bold; }}")
        buttons = list(self.view_buttons.values())
        for button in buttons:
            button.setStyleSheet(
                segment_style(palette, button is buttons[0], button is buttons[-1]))
        for separator in self._separators:
            separator.setStyleSheet(f"background: {edge};")
