"""**ASOP** (5.0.0): the player's ships as the in-game ASOP terminal lists
them, to put in order and rename.

On the left are their ships (``asop_order.Fleet``): the favorites in the player's
order and the others A to Z, each on a card. On the right is every ship there is,
to add from. The window hands the tab a fleet (``set_fleet``), the tab changes it
and says so (``fleet_changed``), and the window writes what came of it to the
strings, which are the one place a ship's name and its place are kept.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QToolTip,
    QVBoxLayout, QWidget,
)

from src.gui.asop_order_widgets import (
    CARD_GAP, GroupHead, MakerList, ShipCard, SignToolButton, TerminalPreview, shown_name,
)
from src.gui.enhancements_widgets import JoinedButtons
from src.gui.tab_pieces import (
    GOOD, IDLE, WAITING, RowButton, RowPicker, StatusCard, edge_color, style_card_button,
    style_field, wrapped_tip,
)
from src.gui.theme import get_title_color, host_in_scroll_area
from src.utils.asop_order import Fleet, maker_of
from src.utils.i18n import tr
from src.utils.ship_sort_prefix import MARKER, MARKERS, NUMBER, SPACES

# How long Undo is there after a ship is removed.
UNDO_MS = 8000
# While a ship is dragged this near the top or bottom of the list, it scrolls.
_SCROLL_NEAR, _SCROLL_STEP, _SCROLL_EVERY_MS = 40, 12, 16
_BUTTON_WIDTH = 210
_STYLES = ((MARKER, "asop_order.style_marker"), (NUMBER, "asop_order.style_number"),
           (SPACES, "asop_order.style_spaces"))


class AsopOrderTab(QWidget):
    """The tab (see the module's docstring)."""

    # It shows, and wants the ships as they are now (``set_fleet``).
    wanted = pyqtSignal()
    # The player changed ``fleet``.
    fleet_changed = pyqtSignal()
    # The card's Apply Enhancements, which is the toolbar's.
    apply_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fleet = Fleet({}, (), "*")
        self._makers: list = []
        self._logos: dict = {}          # key: its maker's logo
        self._words: dict = {}          # the game's own texts for the preview
        self._cards: "dict[str, ShipCard]" = {}
        self._shown: list = []          # what is in the list now, from the top
        self._apply_due: Optional[bool] = None
        self._removed = None            # what Undo brings back
        self._drop_at = None            # a place among the favorites, "others" or None
        self._dragged_to = QPoint()
        self._preview: Optional[TerminalPreview] = None

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(16, 12, 16, 10)
        page.setSpacing(10)
        page.addWidget(self._build_card())
        page.addLayout(self._build_order_row())
        columns = QHBoxLayout()
        columns.setSpacing(12)
        columns.addWidget(self._build_list(), 1)
        columns.addWidget(self._build_makers())
        page.addLayout(columns, 1)
        self._content = content

        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.setInterval(UNDO_MS)
        self._undo_timer.timeout.connect(self.forget_removed)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(_SCROLL_EVERY_MS)
        self._scroll_timer.timeout.connect(self._scroll_along)

        self.retranslate_ui()
        self.refresh_styles()
        host_in_scroll_area(self, content)

    # -- building --------------------------------------------------------------

    def _build_card(self) -> StatusCard:
        self._card = StatusCard()
        self._card_title, self._card_line = QLabel(), QLabel()
        self._card_title.setStyleSheet("font-weight: bold; font-size: 16px;")
        self._card_line.setProperty("role", "secondary")
        for label in (self._card_title, self._card_line):
            label.setWordWrap(True)
            self._card.words.addWidget(label)
        self.apply_btn = RowButton(_BUTTON_WIDTH)
        self.apply_btn.clicked.connect(self.apply_requested.emit)
        self._card.buttons.addWidget(self.apply_btn)
        return self._card

    def _build_order_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        # In-game Preview is right under Apply Enhancements, which the card's
        # margin and its edge keep off the side.
        row.setContentsMargins(0, 0, self._card.layout().contentsMargins().right() + 1, 0)
        self._order_label = QLabel()
        self.style_buttons = JoinedButtons([(style, "") for style, _key in _STYLES])
        self.style_buttons.picked.connect(self._on_style_picked)
        self.style_buttons.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.marker_picker = RowPicker()
        for marker in MARKERS:
            self.marker_picker.addItem(marker, userData=marker)
        self.marker_picker.activated.connect(self._on_marker_picked)
        self.help_btn = SignToolButton()
        self.help_btn.setText("?")
        self.help_btn.setFixedSize(22, 22)
        # A click shows it at once, which a pointer at rest does after a while.
        self.help_btn.clicked.connect(lambda: QToolTip.showText(
            self.help_btn.mapToGlobal(self.help_btn.rect().bottomRight()),
            self.help_btn.toolTip(), self.help_btn))
        self.preview_btn = RowButton(_BUTTON_WIDTH)
        self.preview_btn.clicked.connect(self.open_preview)
        for widget in (self._order_label, self.style_buttons, self.marker_picker, self.help_btn):
            row.addWidget(widget)
        row.addStretch(1)
        row.addWidget(self.preview_btn)
        return row

    def _build_list(self) -> QFrame:
        self._list_panel = panel = QFrame()
        panel.setObjectName("asopPanel")
        rows = QVBoxLayout(panel)
        rows.setContentsMargins(1, 1, 1, 1)
        rows.setSpacing(0)
        self._heads = QFrame()
        self._heads.setObjectName("asopHeads")
        line = QHBoxLayout(self._heads)
        line.setSpacing(0)
        self._head_vehicle, self._head_star, self._head_actions = QLabel(), QLabel(), QLabel()
        for label in (self._head_star, self._head_actions):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        line.addWidget(self._head_vehicle, 1)
        line.addWidget(self._head_star)
        line.addWidget(self._head_actions)
        rows.addWidget(self._heads)

        self._ships = QWidget()
        self._ship_rows = QVBoxLayout(self._ships)
        self._ship_rows.setContentsMargins(8, 6, 8, 8)
        self._ship_rows.setSpacing(CARD_GAP)
        self._favorites_head, self._others_head, self._empty = GroupHead(), GroupHead(), QLabel()
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        self._empty.setMinimumHeight(160)
        self._empty.setProperty("role", "secondary")
        self._ship_rows.addStretch(1)
        self._drop_line = QFrame(self._ships)
        self._drop_line.hide()
        self._ghost = QLabel(self)
        self._ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._ghost.hide()
        self._area = QScrollArea()
        self._area.setWidgetResizable(True)
        self._area.setFrameShape(QFrame.Shape.NoFrame)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Always, so that the cards stay under their headings.
        self._area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._area.setMinimumHeight(220)
        self._area.viewport().setAutoFillBackground(False)
        self._ships.setAutoFillBackground(False)
        self._area.setWidget(self._ships)
        rows.addWidget(self._area, 1)

        self._undo_bar = QFrame(panel)
        self._undo_bar.setObjectName("asopUndo")
        line = QHBoxLayout(self._undo_bar)
        line.setContentsMargins(16, 7, 10, 7)
        line.setSpacing(14)
        self._undo_label, self.undo_btn = QLabel(), RowButton()
        self.undo_btn.clicked.connect(self._on_undo)
        line.addWidget(self._undo_label)
        line.addWidget(self.undo_btn)
        self._undo_bar.hide()
        return panel

    def _build_makers(self) -> QFrame:
        self._maker_panel = panel = QFrame()
        panel.setObjectName("asopPanel")
        panel.setFixedWidth(372)
        rows = QVBoxLayout(panel)
        rows.setContentsMargins(1, 10, 1, 1)
        rows.setSpacing(8)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        line = QHBoxLayout()
        line.setContentsMargins(10, 0, 10, 0)
        line.addWidget(self.search)
        rows.addLayout(line)
        self.maker_list = MakerList()
        self.maker_list.add_clicked.connect(self._on_add)
        self.maker_list.dragged.connect(self._on_dragged)
        self.maker_list.dropped.connect(self._on_dropped)
        self._nothing_found = QLabel()
        self._nothing_found.setProperty("role", "secondary")
        self._nothing_found.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._nothing_found.setWordWrap(True)
        self._nothing_found.hide()
        rows.addWidget(self._nothing_found)
        rows.addWidget(self.maker_list, 1)
        return panel

    def tour_target(self) -> QWidget:
        return self._content

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self.wanted.emit()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._place_undo()

    # -- what it shows ----------------------------------------------------------

    def set_fleet(self, fleet: Fleet, makers: list, words: Optional[dict] = None) -> None:
        """Show *fleet*, and every ship there is, *makers* (``ships_by_maker``).
        *words* are the game's own texts for its terminal."""
        self.fleet = fleet
        if words is not None:
            self._words = words
        if makers != self._makers:
            self._makers = makers
            self._logos = {key: logo for logo, keys in makers for key in keys}
        self._render()

    def _logo_of(self, key: str):
        if key not in self._logos:      # a ship that is not offered
            self._logos[key] = maker_of(key, self.fleet.stock(key))
        return self._logos[key]

    def _render(self) -> None:
        fleet, movable = self.fleet, self.fleet.style != MARKER
        self._ships.setUpdatesEnabled(False)
        try:
            keys = fleet.keys()
            for key in set(self._cards).difference(keys):
                card = self._cards.pop(key)
                card.hide()
                card.deleteLater()
            for key in keys:
                card = self._cards.get(key) or self._new_card(key)
                card.show_ship(
                    self._logo_of(key), fleet.front(key), fleet.name(key),
                    fleet.stock(key) if fleet.own_name(key) else "",
                    movable or not fleet.front(key))
            self._line_up([self._favorites_head, *map(self._cards.get, fleet.favorites),
                           self._others_head, *map(self._cards.get, fleet.others)]
                          if keys else [self._empty])
        finally:
            self._ships.setUpdatesEnabled(True)
        self._show_counts()
        self.style_buttons.set_current(fleet.style)
        self.marker_picker.setCurrentIndex(self.marker_picker.findData(fleet.marker))
        self.marker_picker.setVisible(fleet.style == MARKER)
        self.maker_list.show_makers(self._makers, fleet.stock_names(), set(keys))

    def _new_card(self, key: str) -> ShipCard:
        card = self._cards[key] = ShipCard(key, self._ships)
        card.set_columns(*self._columns)
        card.star_clicked.connect(self._on_star)
        card.renamed.connect(self._on_renamed)
        card.reset_clicked.connect(lambda ship: self._on_renamed(ship, ""))
        card.remove_clicked.connect(self._on_remove)
        card.dragged.connect(self._on_dragged)
        card.dropped.connect(self._on_dropped)
        return card

    def _line_up(self, widgets: list) -> None:
        """Have just *widgets* in the list, in that order."""
        if widgets == self._shown:
            return
        for widget in self._shown:
            self._ship_rows.removeWidget(widget)
            if widget not in widgets:
                widget.hide()
        for at, widget in enumerate(widgets):
            self._ship_rows.insertWidget(at, widget)
            widget.show()
        self._shown = widgets

    def _show_counts(self) -> None:
        self._favorites_head.setText(
            tr("asop_order.favorites_head", count=len(self.fleet.favorites)))
        self._others_head.setText(tr("asop_order.others_head", count=len(self.fleet.others)))

    def set_apply_due(self, due: "bool | None") -> None:
        """Whether Apply Enhancements has something to write, as the toolbar's
        button shows it. None while the window is still finding out."""
        if due != self._apply_due:
            self._apply_due = due
            self._show_card()

    def _show_card(self) -> None:
        due = self._apply_due
        if due is None:
            look, title = IDLE, tr("tabs.asop_order")
        elif due:
            look, title = WAITING, tr("dialogs.unapplied_changes_title")
        else:
            look, title = GOOD, tr("toolbar.apply_disabled_tooltip")
        self._card.set_look(look)
        self._card_title.setText(title)
        self._card_line.setText(tr("asop_order.apply_line"))
        self._card_line.setVisible(bool(due))
        self.apply_btn.setEnabled(bool(due))
        self.apply_btn.setToolTip(wrapped_tip(tr(
            "toolbar.apply_enabled_tooltip" if due else "toolbar.apply_disabled_tooltip")))
        style_card_button(self.apply_btn, lit=bool(due))
        # Both as wide as the wider one, in a language where that is not enough.
        buttons = self.apply_btn, self.preview_btn
        for button in buttons:
            button.setMinimumWidth(max(one.sizeHint().width() for one in buttons))

    # -- what the player does ---------------------------------------------------

    def _changed(self) -> None:
        """The window takes the change, and hands back what came of it."""
        fleet = self.fleet
        self.fleet_changed.emit()
        if self.fleet is fleet:
            self._render()

    def _on_star(self, key: str) -> None:
        if self.fleet.front(key):
            self.fleet.loosen(key)
        else:
            self.fleet.add_favorite(key)
        self._changed()

    def _on_add(self, key: str) -> None:
        self.fleet.loosen(key)
        self._changed()

    def _on_renamed(self, key: str, name: str) -> None:
        self.fleet.rename(key, name)
        self._changed()

    def _on_remove(self, key: str) -> None:
        fleet = self.fleet
        place = fleet.favorites.index(key) if fleet.front(key) else None
        self._removed = key, fleet.own_name(key), place
        self._undo_label.setText(tr("asop_order.removed", ship=shown_name(fleet.name(key))))
        fleet.remove(key)
        self._changed()
        self._undo_bar.show()
        self._place_undo()
        self._undo_timer.start()

    def _on_undo(self) -> None:
        """The ship is back where it was, whatever was changed since."""
        key, name, place = self._removed
        self.forget_removed()
        self.fleet.loosen(key)
        self.fleet.rename(key, name)
        if place is not None:
            self.fleet.place(key, min(place, len(self.fleet.favorites)))
        self._changed()

    def forget_removed(self) -> None:
        """There is no Undo any more: its time is up, or other strings were loaded,
        which can be another channel's."""
        self._removed = None
        self._undo_timer.stop()
        self._undo_bar.hide()

    def _place_undo(self) -> None:
        bar, panel = self._undo_bar, self._list_panel
        bar.adjustSize()
        bar.move((panel.width() - bar.width()) // 2, panel.height() - bar.height() - 14)
        bar.raise_()

    def _on_style_picked(self, style: str) -> None:
        self.fleet.arrange(style, self.fleet.marker)
        self._changed()

    def _on_marker_picked(self, _index: int) -> None:
        self.fleet.arrange(MARKER, self.marker_picker.currentData())
        self._changed()

    def _on_search(self, text: str) -> None:
        self.maker_list.find(text.lower().split())
        found = not text.strip() or self.maker_list.has_results()
        self._nothing_found.setVisible(not found)

    def open_preview(self) -> None:
        """The game's own terminal, with the ships as it will list them."""
        if self._preview is None:
            self._preview = TerminalPreview(self)
        self._preview.show_ships(self.fleet.in_game(), self._words)
        self._preview.open_over(self.window())

    # -- dragging ----------------------------------------------------------------

    def _on_dragged(self, key: str, pos: QPoint) -> None:
        if self._ghost.isHidden():
            self._ghost.setText(shown_name(self.fleet.name(key)))
            self._ghost.adjustSize()
            self._ghost.show()
            self._ghost.raise_()
            if key in self._cards:
                self._cards[key].set_ghostly(True)
            self._scroll_timer.start()
        self._dragged_to = pos
        self._ghost.move(self.mapFromGlobal(pos) + QPoint(12, -self._ghost.height() // 2))
        self._show_drop_place()

    def _show_drop_place(self) -> None:
        """Where the ship would go, if it were let go now."""
        view = self._area.viewport()
        self._drop_line.hide()
        if not view.rect().adjusted(0, -10, 0, 10).contains(view.mapFromGlobal(self._dragged_to)):
            self._drop_at = None
            return
        y = self._ships.mapFromGlobal(self._dragged_to).y()
        cards = [self._cards[key] for key in self.fleet.favorites]
        if self.fleet.keys() and y >= self._others_head.geometry().center().y():
            self._drop_at = "others"
            return
        self._drop_at = next((at for at, card in enumerate(cards)
                              if y < card.geometry().center().y()), len(cards))
        if self._drop_at < len(cards):
            line = cards[self._drop_at].geometry().top() - CARD_GAP // 2
        elif cards:
            line = cards[-1].geometry().bottom() + 1 + CARD_GAP // 2
        else:
            line = self._favorites_head.geometry().bottom() + 2 if self.fleet.keys() else 8
        margins = self._ship_rows.contentsMargins()
        self._drop_line.setGeometry(
            margins.left(), line - 1,
            self._ships.width() - margins.left() - margins.right(), 3)
        self._drop_line.show()
        self._drop_line.raise_()

    def _scroll_along(self) -> None:
        view = self._area.viewport()
        y, bar = view.mapFromGlobal(self._dragged_to).y(), self._area.verticalScrollBar()
        before = bar.value()
        if y < _SCROLL_NEAR:
            bar.setValue(before - _SCROLL_STEP)
        elif y > view.height() - _SCROLL_NEAR:
            bar.setValue(before + _SCROLL_STEP)
        if bar.value() != before:
            self._show_drop_place()

    def _on_dropped(self, key: str, pos: QPoint) -> None:
        self._dragged_to = pos
        self._show_drop_place()
        self._scroll_timer.stop()
        self._ghost.hide()
        self._drop_line.hide()
        if key in self._cards:
            self._cards[key].set_ghostly(False)
        at, self._drop_at = self._drop_at, None
        before = self.fleet.keys(), list(self.fleet.favorites)
        if at is None or key not in self.fleet.stock_names():
            return      # off the list, or strings without that ship were loaded meanwhile
        if at == "others":
            self.fleet.loosen(key)
        else:
            self.fleet.place(key, at)
        if (self.fleet.keys(), self.fleet.favorites) != before:
            self._changed()

    # -- words and colors ----------------------------------------------------------

    def retranslate_ui(self) -> None:
        self._order_label.setText(tr("asop_order.order_label"))
        for style, key in _STYLES:
            self.style_buttons.set_text(style, tr(key))
        self.marker_picker.setToolTip(tr("asop_order.style_marker"))
        self.marker_picker.setAccessibleName(tr("asop_order.style_marker"))
        names = {style: f"<b>{tr(key)}</b>" for style, key in _STYLES}
        lines = "<br>".join((tr("asop_order.tip_marker", marker=names[MARKER]),
                             tr("asop_order.tip_number", number=names[NUMBER]),
                             tr("asop_order.tip_spaces", spaces=names[SPACES])))
        # In a table, or Qt makes rich text a narrow box of many short lines.
        self.help_btn.setToolTip(
            f"<table width='620'><tr><td><p>{tr('asop_order.tip_top')}</p><p>{lines}</p>"
            f"<p>{tr('asop_order.tip_everywhere')}</p></td></tr></table>")
        self.preview_btn.setText(tr("asop_order.preview_btn"))
        self.apply_btn.setText(tr("toolbar.apply_btn"))
        self._head_vehicle.setText(tr("asop_order.head_vehicle"))
        self._head_star.setText(tr("asop_order.head_favorite"))
        self._head_actions.setText(tr("asop_order.head_actions"))
        self._empty.setText(tr("asop_order.empty"))
        self.search.setPlaceholderText(tr("asop_order.search_placeholder"))
        self._nothing_found.setText(tr("asop_order.nothing_found"))
        self.undo_btn.setText(tr("strings_tab.undo"))
        if self._removed is not None:
            self.forget_removed()       # its line is in the old language
        for card in self._cards.values():
            card.retranslate_ui()
        self.maker_list.retranslate_ui()
        self._show_counts()
        self._show_card()
        self._fit_columns()

    def _fit_columns(self) -> None:
        """The columns after the name, as wide as the heading and the buttons
        need in this language."""
        sample = ShipCard("")
        bold = self._head_star.font()
        bold.setBold(True)
        metrics = QFontMetrics(bold)
        # Their letters stand a pixel apart.
        star, actions = (metrics.horizontalAdvance(label.text()) + len(label.text()) + 24
                         for label in (self._head_star, self._head_actions))
        self._columns = max(star, 92), max(actions, sample.actions.sizeHint().width() + 20, 148)
        sample.deleteLater()
        self._head_star.setFixedWidth(self._columns[0])
        self._head_actions.setFixedWidth(self._columns[1])
        for card in self._cards.values():
            card.set_columns(*self._columns)

    def refresh_styles(self) -> None:
        palette, accent = QApplication.palette(), get_title_color()
        edge, back = edge_color(palette), palette.alternateBase().color().name()
        for panel in (self._list_panel, self._maker_panel):
            panel.setStyleSheet(
                f"QFrame#asopPanel {{ border: 1px solid {edge}; border-radius: 5px; }}")
        self._heads.setStyleSheet(
            f"QFrame#asopHeads {{ border: none; border-bottom: 1px solid {accent}; }}"
            f" QLabel {{ color: {accent}; font-weight: bold; letter-spacing: 1px; }}")
        bar = self._area.verticalScrollBar().sizeHint().width()
        self._heads.layout().setContentsMargins(20, 8, 8 + bar, 7)
        self.help_btn.setStyleSheet(
            f"QToolButton {{ border: 1px solid {accent}; border-radius: 11px; color: {accent};"
            " font-weight: bold; background: transparent; }")
        self._drop_line.setStyleSheet(f"background: {accent}; border-radius: 1px;")
        for name, widget in (("QFrame#asopUndo", self._undo_bar), ("QLabel", self._ghost)):
            widget.setStyleSheet(
                f"{name} {{ background: {back}; border: 1px solid {accent}; border-radius: 4px; }}")
        self._ghost.setContentsMargins(14, 7, 14, 7)
        style_field(self.search)
        self._card.refresh_styles()
        self.style_buttons.refresh_styles()
        for card in self._cards.values():
            card.refresh_styles()
        self.maker_list.refresh_styles()
        self._show_card()
