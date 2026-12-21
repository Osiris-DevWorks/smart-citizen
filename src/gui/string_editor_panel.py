"""The String Editor's editor (4.0.1): the text of the picked row, with room to
write, and how it reads in game.

It shows what it is handed (``show_string``) and says what the user does with
it. The window owns the strings: it takes each change, and hands the string
back here when it changes somewhere else. ``Pop Out`` puts the whole panel in a
window or a side panel of its own (``MainWindow._place_editor_panel``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QPalette, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QValidator,
)
from PyQt6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox,
    QStackedWidget, QStyle, QTextBrowser, QVBoxLayout, QWidget,
)

from src.gui.combo_box import WheelOnlyWithFocus
from src.gui.string_filter_bar import segment_style, show_on
from src.gui.string_preview import TOKEN_COLOR, highlight_color
from src.gui.string_table_model import category_label, status_label
from src.gui.theme import edge_color, host_in_scroll_area, is_light
from src.gui.wrap_layout import WrapLayout
from src.utils.i18n import tr
from src.utils.string_groups import (
    LINE_BREAK, MISSION_TOKEN_RE, PART_DESCRIPTION, PART_NAME, PART_SHORT, PARTS,
)

# The game's two emphasis tags, and the buttons that put them in.
UNDERLINE, HIGHLIGHT = "EM3", "EM4"
# The parts go by their columns' names.
PART_LABELS = {PART_NAME: "strings_tab.col_name", PART_SHORT: "strings_tab.part_short",
               PART_DESCRIPTION: "strings_tab.col_description"}
# A text up to this long, with no line break, is a short one: its box is a few
# lines high, and the default text stands on a line of its own. A longer one
# shows in the box while its button is down.
_SHORT_TEXT = 70
_SHORT_BOX_HEIGHT = 64
# The most of a name that is shown over it.
_TITLE_LENGTH = 90
# The margin on either side, inside the frame.
_SIDE, _BORDER = 16, 1
# The text box gives the focus away for these too, and has it back soon: to its
# own menu, or to another window, to copy what is about to be pasted.
_BACK_SOON = (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason)


@dataclass
class StringView:
    """What the panel shows of one string."""
    title: str                  # its row's name
    category: str
    key: str
    text: str                   # what the game shows, the user's own or not
    default: str                # the stock text
    status: str
    edited: bool                # whether the user has a text of their own for it
    part: str = PART_NAME       # which of *parts* this is
    parts: tuple = ()           # the strings its row has
    favorite: Optional[bool] = None     # None for anything but a ship's name
    order: str = ""
    preview: str = field(default="", repr=False)        # HTML


def _is_short(text: str) -> bool:
    return len(text) <= _SHORT_TEXT and LINE_BREAK not in text


def _headline(text: str) -> str:
    """*text* for the top of the panel: the start of it where it is a whole
    speech, which is what goes for the name of a line a character says."""
    return text if len(text) <= _TITLE_LENGTH else text[:_TITLE_LENGTH].rsplit(" ", 1)[0] + "…"


def _can_wrap(text: str) -> str:
    """*text* for a label that may have to show a key on more than one line: a
    key has no spaces, so it gets places to break that do not show."""
    return text.replace("_", "_\u200b")


class _Codes(QSyntaxHighlighter):
    """The game's codes step back, and what they mark shows as it will."""

    def __init__(self, box: QPlainTextEdit):
        super().__init__(box.document())
        self._box = box

    def highlightBlock(self, text):  # noqa: N802 (Qt's name)
        palette = self._box.palette()
        dim, marked, heading, token = (QTextCharFormat() for _ in range(4))
        dim.setForeground(palette.color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText))
        marked.setForeground(QColor(highlight_color(is_light(palette))))
        marked.setFontWeight(QFont.Weight.Bold)
        heading.setFontUnderline(True)
        token.setForeground(QColor(TOKEN_COLOR))
        token.setFontItalic(True)
        for pattern, style, group in (
                (rf"<{HIGHLIGHT}>(.*?)</{HIGHLIGHT}>", marked, 1),
                (rf"<{UNDERLINE}>(.*?)</{UNDERLINE}>", heading, 1),
                (MISSION_TOKEN_RE, token, 0), (r"</?EM\d>", dim, 0)):
            for found in re.finditer(pattern, text):
                self.setFormat(found.start(group), found.end(group) - found.start(group), style)


class OrderBox(WheelOnlyWithFocus, QSpinBox):
    """A ship's number, "01" to "99", or "" for none, which is a 0 or an empty
    box. Each key counts at once, as it does in the text box. A ship can have 00
    too: it shows, and the arrows pass it by. The full table's # column opens
    one as well (``workers.OrderSpinBoxDelegate``)."""

    _NONE = -1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setRange(self._NONE, 99)
        self.setSpecialValueText(" ")       # what _NONE shows

    def order(self) -> str:
        return "" if self.value() == self._NONE else f"{self.value():02d}"

    def set_order(self, order: str) -> None:
        self.setValue(int(order) if order else self._NONE)

    def textFromValue(self, value):  # noqa: N802 (Qt's name)
        return str(value) if value else "00"

    def valueFromText(self, text):  # noqa: N802 (Qt's name)
        digits = text.strip()
        return self._NONE if digits in ("", "0") else int(digits)

    def validate(self, text, pos):
        digits = text.strip()
        fits = not digits or digits.isdecimal() and len(digits) <= 2
        return (QValidator.State.Acceptable if fits else QValidator.State.Invalid), text, pos

    def stepBy(self, steps):  # noqa: N802 (Qt's name)
        number = max(self.value(), 0) + steps
        self.setValue(number if number > 0 else self._NONE)
        self.selectAll()


class _Sharing:
    """A box that asks for the least height it can do with, so the layout counts
    that much for it. What height there is beyond is shared out."""

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self.minimumSizeHint().expandedTo(self.minimumSize())


class _TextBoxes(_Sharing, QStackedWidget):
    """The box to write in, and behind it the one with the stock text."""


class _Preview(_Sharing, QTextBrowser):
    """How the string reads in game."""


class StringEditorPanel(QFrame):
    """The panel (see the module's docstring)."""

    # What the text box holds now, in the game's form.
    text_edited = pyqtSignal(str)
    reset_requested = pyqtSignal()
    part_picked = pyqtSignal(str)
    favorite_toggled = pyqtSignal()
    order_picked = pyqtSignal(str)
    copy_key_requested = pyqtSignal()
    pop_out_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stringEditor")
        self._view: Optional[StringView] = None
        self._filling = False               # a box is being filled, not edited
        self._popped_out = False
        content = QWidget()
        rows = QVBoxLayout(content)
        rows.setContentsMargins(_SIDE, 11, _SIDE, 11)
        rows.setSpacing(7)
        self._build_heading(rows)
        self._build_text_box(rows)
        self._build_below_text(rows)
        self._build_preview(rows)
        # The scroll area around it takes the focus with a click on anything that
        # does not want it, unless it finds it here already.
        content.setFocusProxy(self.text)
        # In a low window it scrolls, as the other tabs do, and keeps its boxes
        # high enough to work with. Never sideways: see _fit_width.
        host_in_scroll_area(self, content).setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.refresh_styles()
        self.retranslate_ui()

    def sizeHint(self):  # noqa: N802 (Qt's name)
        """It scrolls, so it asks for no more height than the strings beside it
        do, or the whole window would scroll before it does."""
        return QSize(super().sizeHint().width(), self.minimumSizeHint().height())

    # -- what there is -------------------------------------------------------

    @staticmethod
    def _button(pressed) -> QPushButton:
        button = QPushButton()
        button.clicked.connect(lambda _on: pressed())
        return button

    @staticmethod
    def _heading() -> QLabel:
        label = QLabel()
        label.setStyleSheet("font-weight: bold;")
        return label

    @staticmethod
    def _game_text() -> QLabel:
        """A label for a text of the game's: shown as it is, on as many lines as
        it takes, and never the reason the panel is as wide as it is."""
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        return label

    def _build_heading(self, rows: QVBoxLayout) -> None:
        """The row's name, then this string's category and key."""
        self.title, self.key_label = self._game_text(), self._game_text()
        self.title.setStyleSheet("font-weight: bold; font-size: 17px;")
        self.key_label.setStyleSheet("font-size: 12px;")
        self.key_label.setProperty("role", "secondary")
        self.pop_out_btn = self._button(self.pop_out_requested.emit)
        self.copy_key_btn = self._button(self.copy_key_requested.emit)
        for label, button in ((self.title, self.pop_out_btn), (self.key_label, self.copy_key_btn)):
            line = QHBoxLayout()
            line.addWidget(label, 1)
            line.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
            rows.addLayout(line)

        self._parts_row = QWidget()
        line = QHBoxLayout(self._parts_row)
        line.setContentsMargins(0, 2, 0, 2)
        line.setSpacing(0)
        group = QButtonGroup(self)
        self.part_buttons = {}
        for part in PARTS:
            button = self.part_buttons[part] = QPushButton()
            button.setCheckable(True)
            button.clicked.connect(lambda _on, p=part: self.part_picked.emit(p))
            group.addButton(button)
            line.addWidget(button)
        line.addStretch()
        rows.addWidget(self._parts_row)

    def _build_text_box(self, rows: QVBoxLayout) -> None:
        self._text_label = self._heading()
        rows.addWidget(self._text_label)
        self.text, self.default_box = QPlainTextEdit(), QPlainTextEdit()
        self.default_box.setReadOnly(True)
        self._codes = [_Codes(box) for box in (self.text, self.default_box)]
        self.text.setTabChangesFocus(True)
        self.text.textChanged.connect(self._on_text_changed)
        self.text.undoAvailable.connect(lambda _can: self._sync_buttons())
        self.text.selectionChanged.connect(self._sync_buttons)
        self.text.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.text.customContextMenuRequested.connect(self._show_text_menu)
        self.text.installEventFilter(self)
        self._boxes = _TextBoxes()
        self._boxes.setMinimumHeight(_SHORT_BOX_HEIGHT)
        for box in (self.text, self.default_box):
            self._boxes.addWidget(box)
        rows.addWidget(self._boxes, 4)

    def _build_below_text(self, rows: QVBoxLayout) -> None:
        """What can be done with the text: marks on the left, going back on the
        right, on more lines where they do not fit on one. Then the stock text,
        and for a ship its star and its number."""
        self.underline_btn = self._button(lambda: self.wrap_selection(UNDERLINE))
        self.highlight_btn = self._button(lambda: self.wrap_selection(HIGHLIGHT))
        self.default_btn = QPushButton()
        self.default_btn.setCheckable(True)
        self.default_btn.toggled.connect(self._show_default_box)
        self.undo_btn = self._button(self.text.undo)
        # These go on with the text, so a click on one leaves the focus there
        # (see the content's focus proxy).
        for button in (self.underline_btn, self.highlight_btn, self.undo_btn):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.reset_btn = self._button(self.reset_requested.emit)
        self._tools = tools = QHBoxLayout()
        tools.setSpacing(6)
        for buttons in ((self.underline_btn, self.highlight_btn),
                        (self.default_btn, self.undo_btn, self.reset_btn)):
            if tools.count():
                tools.addStretch(1)
            holder = QWidget()
            line = WrapLayout(holder, gap=6)
            for button in buttons:
                line.addWidget(button)
            tools.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)
        rows.addLayout(tools)

        self._default_row = QWidget()
        line = QHBoxLayout(self._default_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        self._default_label = QLabel()
        self._default_label.setProperty("role", "secondary")
        self.default_text = self._game_text()
        self.default_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        line.addWidget(self._default_label, 0, Qt.AlignmentFlag.AlignTop)
        line.addWidget(self.default_text, 1)
        rows.addWidget(self._default_row)

        self._ship_row = QWidget()
        line = WrapLayout(self._ship_row, gap=12)
        self.favorite_btn = self._button(self.favorite_toggled.emit)
        line.addWidget(self.favorite_btn)
        self._order_label = QLabel()
        line.addWidget(self._order_label)
        self.order_box = OrderBox()
        self.order_box.setMinimumWidth(64)
        self.order_box.valueChanged.connect(self._on_order_changed)
        line.addWidget(self.order_box)
        rows.addWidget(self._ship_row)

    def _build_preview(self, rows: QVBoxLayout) -> None:
        self._preview_label = self._heading()
        rows.addWidget(self._preview_label)
        self.preview = _Preview()
        self.preview.setOpenExternalLinks(False)
        self.preview.setMinimumHeight(_SHORT_BOX_HEIGHT)
        rows.addWidget(self.preview, 7)
        self.status = QLabel()
        self.status.setProperty("role", "secondary")
        rows.addWidget(self.status)

    # -- what it shows -------------------------------------------------------

    def show_string(self, view: Optional[StringView]) -> None:
        """Show *view*, or that nothing is picked. The text box is left alone,
        and so is what it can undo, while that string's text stays as it was:
        the user may be typing there."""
        before, self._view = self._view, view
        if view is None or before is None or view.key != before.key:
            self.default_btn.setChecked(False)
            self._boxes.setMaximumHeight(
                _SHORT_BOX_HEIGHT if view is not None and _is_short(view.text) else 16777215)
            self._fill(self.text, view.text if view else "")
        elif view.text not in (before.text, self._text()):
            self._fill(self.text, view.text)
        self.key_label.setText(
            _can_wrap(f"{category_label(view.category)}   ·   {view.key}") if view else "")
        self._show_parts()
        self._show_rest()

    def update_string(self, view: StringView) -> None:
        """The user has typed, and *view* is what came of it: show all of it but
        the text, which is in the box already."""
        self._view = view
        self._show_rest()

    def _show_rest(self) -> None:
        view = self._view
        self.title.setText(
            _can_wrap(_headline(view.title)) if view else tr("strings_tab.no_row_selected"))
        # Not over a string that is empty, or that the user has just emptied.
        self.text.setPlaceholderText("" if view else tr("strings_tab.editor_placeholder"))
        self._show_default_text()
        self._ship_row.setVisible(view is not None and view.favorite is not None)
        if view is None:
            self.preview.clear()
            self.status.clear()
        else:
            self.status.setText(status_label(view.status))
            bar = self.preview.verticalScrollBar()
            at = bar.value()
            self.preview.setHtml(view.preview)
            bar.setValue(at)
            self.favorite_btn.setText(tr("strings_tab.context_remove_favorite" if view.favorite
                                         else "strings_tab.context_add_favorite"))
            if self.order_box.order() != view.order:        # not over a 0 being typed
                self._filling = True
                self.order_box.set_order(view.order)
                self._filling = False
        self._sync_buttons()

    def _show_parts(self) -> None:
        parts = self._view.parts if self._view else ()
        self._parts_row.setVisible(len(parts) > 1)
        for part, button in self.part_buttons.items():
            button.setVisible(part in parts)
            if part in parts:
                button.setChecked(part == self._view.part)
                button.setStyleSheet(
                    segment_style(self.palette(), part == parts[0], part == parts[-1]))

    def _show_default_text(self) -> None:
        """The stock text where it is not what shows: a short one on its line, a
        longer one behind its button. One the game does not have is neither."""
        view = self._view
        default = view.default if view is not None and view.default != view.text else ""
        short = bool(default) and _is_short(default)
        self._default_row.setVisible(short)
        self.default_text.setText(default if short else "")
        self.default_btn.setVisible(bool(default) and not short)
        if self.default_btn.isHidden():
            self.default_btn.setChecked(False)

    def set_popped_out(self, out: bool) -> None:
        """In a window of its own it needs no frame, and no button to get there."""
        self._popped_out = out
        self._done_typing()
        self.pop_out_btn.setVisible(not out)
        self.refresh_styles()

    # -- the text box --------------------------------------------------------

    def _text(self) -> str:
        """What is in the box, in the game's form. Not its toPlainText(), which
        gives plain spaces for the no-break ones that mission texts indent
        their lists with."""
        block, lines = self.text.document().firstBlock(), []
        while block.isValid():
            lines += block.text().split("\u2028")       # Shift+Enter's line break
            block = block.next()
        return LINE_BREAK.join(lines)

    def _fill(self, box: QPlainTextEdit, text: str) -> None:
        """Put *text* in *box*, with nothing to undo."""
        self._filling = True
        box.setPlainText(text.replace(LINE_BREAK, "\n"))
        self._filling = False

    def replace_text(self, text: str) -> None:
        """Put *text* in the box as the user would, so Undo brings back what
        was there."""
        cursor = self.text.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text.replace(LINE_BREAK, "\n"))

    def _on_text_changed(self) -> None:
        if not self._filling and self._view is not None:
            self.text_edited.emit(self._text())

    def _show_default_box(self, on: bool) -> None:
        """The stock text in place of the box to write in, while its button is
        down."""
        if on:
            self._fill(self.default_box, self._view.default)
        self._boxes.setCurrentWidget(self.default_box if on else self.text)
        self._show_text_label()
        self._sync_buttons()

    def _show_text_label(self) -> None:
        self._text_label.setText(tr("strings_tab.col_default_value" if self.default_btn.isChecked()
                                    else "strings_tab.col_custom_value"))

    def wrap_selection(self, tag: str) -> None:
        """Wrap the current selection in <tag>...</tag>."""
        cursor = self.text.textCursor()
        if not cursor.hasSelection():
            return
        # QTextCursor.selectedText() returns U+2029 for paragraph breaks;
        # normalize back to newlines so wrapping multi-line selections
        # preserves their structure.
        selected = cursor.selectedText().replace("\u2029", "\n")
        cursor.insertText(f"<{tag}>{selected}</{tag}>")

    def _show_text_menu(self, pos) -> None:
        """Right-click menu: standard edit actions plus the two marks."""
        menu = self.text.createStandardContextMenu()
        menu.addSeparator()
        for key, tag in (("context_underline", UNDERLINE), ("context_highlight", HIGHLIGHT)):
            action = menu.addAction(tr(f"strings_tab.{key}"))
            action.setEnabled(self.text.textCursor().hasSelection())
            action.triggered.connect(lambda _on, t=tag: self.wrap_selection(t))
        menu.exec(self.text.viewport().mapToGlobal(pos))

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if (watched is self.text and event.type() == QEvent.Type.FocusOut
                and event.reason() not in _BACK_SOON):
            self._done_typing()
        return super().eventFilter(watched, event)

    def _done_typing(self) -> None:
        """Show in the text box what came of what was typed there, which is not
        always the same. Emptied, the box clears the user's own text, and the
        game shows the one under it. A star or a number typed with a ship's name
        is the ship's, and has its own button or box. Undo still brings back
        what was there, with one click after the key that emptied the box."""
        if self._view is None or self._text() == self._view.text:
            return
        cursor = self.text.textCursor()
        self._filling = True
        cursor.joinPreviousEditBlock()
        self.replace_text(self._view.text)
        cursor.endEditBlock()
        self._filling = False

    def _on_order_changed(self, _number: int) -> None:
        if not self._filling:
            self.order_picked.emit(self.order_box.order())

    def _sync_buttons(self) -> None:
        picked = self._view is not None
        writing = picked and not self.default_btn.isChecked()
        self.text.setEnabled(picked)
        self.copy_key_btn.setEnabled(picked)
        for button in (self.underline_btn, self.highlight_btn):
            button.setEnabled(writing and self.text.textCursor().hasSelection())
        self.undo_btn.setEnabled(writing and self.text.document().isUndoAvailable())
        self.reset_btn.setEnabled(writing and self._view.edited)

    # -- words and colors ----------------------------------------------------

    def retranslate_ui(self) -> None:
        for widget, key in (
                (self.pop_out_btn, "pop_out"), (self.copy_key_btn, "context_copy_key"),
                (self.underline_btn, "editor_underline_btn"),
                (self.highlight_btn, "editor_highlight_btn"),
                (self.default_btn, "col_default_value"), (self._default_label, "col_default_value"),
                (self.undo_btn, "undo"), (self.reset_btn, "context_reset_to_original"),
                (self._order_label, "col_order"), (self._preview_label, "preview_label")):
            widget.setText(tr(f"strings_tab.{key}"))
        for part, button in self.part_buttons.items():
            # In its style, whose padding counts. _show_parts rounds the corners.
            button.setStyleSheet(segment_style(self.palette(), True, True))
            show_on(button, tr(PART_LABELS[part]))
        self.underline_btn.setToolTip(tr("strings_tab.editor_underline_tooltip"))
        self.highlight_btn.setToolTip(tr("strings_tab.editor_highlight_tooltip"))
        for widget in (self._order_label, self.order_box):
            widget.setToolTip(tr("strings_tab.tip_sort_order"))
        self.preview.setPlaceholderText(tr("strings_tab.preview_placeholder"))
        self._show_text_label()
        self._fit_width()
        self.show_string(self._view)

    def _fit_width(self) -> None:
        """No narrower than what cannot go on to another line in this language,
        shown just now or not, and the bar a low window scrolls it by."""
        def widest(*buttons):
            return max(button.sizeHint().width() for button in buttons)

        favorite = 0
        for key in ("context_remove_favorite", "context_add_favorite"):
            self.favorite_btn.setText(tr(f"strings_tab.{key}"))
            favorite = max(favorite, widest(self.favorite_btn))
        needed = max(
            sum(button.minimumWidth() for button in self.part_buttons.values()), favorite,
            widest(self.underline_btn, self.highlight_btn) + self._tools.spacing() * 2
            + widest(self.default_btn, self.undo_btn, self.reset_btn))
        self.setMinimumWidth(
            needed + 2 * (_SIDE + _BORDER)
            + self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))

    def refresh_styles(self) -> None:
        """The theme's colors (again, after a live theme swap)."""
        palette = self.palette()
        edge = "transparent" if self._popped_out else edge_color(palette)
        self.setStyleSheet(
            f"QFrame#stringEditor {{ border: {_BORDER}px solid {edge}; border-radius: 6px; }}")
        # The box to write in stands out from the ones to read: the lighter of
        # the table's two row colors.
        base, alternate = (palette.color(role) for role in (
            QPalette.ColorRole.Base, QPalette.ColorRole.AlternateBase))
        canvas = base if base.lightness() >= alternate.lightness() else alternate
        self.text.setStyleSheet(f"QPlainTextEdit {{ background-color: {canvas.name()}; }}")
        self._show_parts()
        for codes in self._codes:
            codes.rehighlight()
