"""The ASOP tab's own widgets (5.0.0): a card for each ship, the list of
makers to add from, and the game's terminal as In-game Preview shows it. They say
what the user does with them, and the tab (``asop_order_tab.py``) does it.
"""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionButton,
    QStyleOptionToolButton, QStylePainter, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from src.gui.sco_cockpit_page import scaled_picture
from src.gui.string_table_model import STAR_OFF, STAR_ON, star_color
from src.gui.tab_pieces import CARD_COLORS, GOOD, RowButton, edge_color, shade, style_field
from src.gui.theme import blend, get_title_color, is_light
from src.utils.asop_order import maker_name
from src.utils.i18n import tr
from src.utils.resource_path import get_resource_path
from src.utils.sco_themes import LOGOS_DIR, MakerLogo

CARD_HEIGHT, CARD_GAP = 54, 6
LOGO_SIZE, LIST_LOGO_SIZE = QSize(50, 32), QSize(42, 26)
_GRIP_WIDTH, _LOGO_COLUMN = 24, 62
# What a space in front of a name shows as, which could not be seen.
_SPACE_DOT = "·"


def maker_pixmap(logo: MakerLogo, size: QSize) -> QPixmap:
    """A maker's logo within *size*. On a light theme a white one is dark, or has a
    file of its own."""
    palette = QApplication.palette()
    light = is_light(palette)
    own = logo.light if light else ""
    color = (palette.color(QPalette.ColorRole.WindowText).name()
             if light and logo.white and not own else "")
    # Twice as large as it shows, for a screen with more pixels.
    picture = QPixmap(scaled_picture(str(get_resource_path(f"{LOGOS_DIR}/{own or logo.file}")),
                                     size.width() * 2, size.height() * 2, color))
    picture.setDevicePixelRatio(2)
    return picture


def shown_name(text: str) -> str:
    """A ship's name on one line, without the line break one of them ends in."""
    return text.replace("\\n", " ").rstrip()


class Draggable:
    """A widget whose items the mouse can drag: ``dragged`` and ``dropped`` say
    which ship is where on the screen. Not Qt's own drag and drop, which has no
    place to show where a card will go."""

    _pressed_at = None
    _dragging = ""

    def _ship_at(self, pos: QPoint) -> str:
        """The key of the ship to drag from *pos*, "" for none."""
        raise NotImplementedError

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.position().toPoint()

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        if self._pressed_at is None or not event.buttons() & Qt.MouseButton.LeftButton:
            super().mouseMoveEvent(event)
            return
        way = event.position().toPoint() - self._pressed_at
        if not self._dragging and way.manhattanLength() >= QApplication.startDragDistance():
            self._dragging = self._ship_at(self._pressed_at)
        if self._dragging:
            self.dragged.emit(self._dragging, event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        key, self._dragging, self._pressed_at = self._dragging, "", None
        if key:
            self.dropped.emit(key, event.globalPosition().toPoint())
        else:
            super().mouseReleaseEvent(event)


class GroupHead(QLabel):
    """A line over the cards under it: what they are and how many."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "secondary")
        self.setStyleSheet("font-size: 12px;")

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        left, middle = self.sizeHint().width() + 8, self.height() // 2
        QPainter(self).fillRect(left, middle, self.width() - left, 1,
                                QColor(edge_color(QApplication.palette())))


class _Sign:
    """A button whose one sign is in its exact middle. Written as a text it
    stands on a line, which left a star 3 px too low."""

    def _paint_sign(self, option, draw) -> None:
        """*draw* draws the button that *option* has, here without its text."""
        sign, option.text = option.text, ""
        painter = QStylePainter(self)
        draw(painter, option)
        path = QPainterPath()
        path.addText(QPointF(), self.font(), sign)
        path.translate(QRectF(self.rect()).center() - path.boundingRect().center())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(path, self.palette().color(self.foregroundRole()))


class SignButton(_Sign, RowButton):
    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        self._paint_sign(option, lambda painter, button: painter.drawControl(
            QStyle.ControlElement.CE_PushButton, button))


class SignToolButton(_Sign, QToolButton):
    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        self._paint_sign(option, lambda painter, button: painter.drawComplexControl(
            QStyle.ComplexControl.CC_ToolButton, button))


# -- a ship of the player's ---------------------------------------------------

class ShipName(QWidget):
    """A ship's name as the game shows it, with what makes it a favorite in the
    accent color, and under it the game's own name where the player gave it one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.front = self.name = self.stock = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def show_name(self, front: str, name: str, stock: str) -> None:
        self.front, self.name, self.stock = front, name, stock
        self.setToolTip(name if self._is_cut() else "")
        self.update()

    def _fonts(self) -> tuple:
        big, small = QFont(self.font()), QFont(self.font())
        big.setPixelSize(15)
        big.setBold(True)
        small.setPixelSize(12)
        return big, small

    def _is_cut(self) -> bool:
        metrics = self.fontMetrics()
        return metrics.horizontalAdvance(self.front + self.name) * 1.3 > self.width() > 0

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self.setToolTip(self.name if self._is_cut() else "")

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter, palette = QPainter(self), QApplication.palette()
        big, small = self._fonts()
        room = QRect(self.rect())
        if self.stock:
            lower = QRect(room.left(), room.center().y() + 2, room.width(), 16)
            painter.setFont(small)
            painter.setPen(palette.color(
                QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText))
            painter.drawText(lower, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                self.stock, Qt.TextElideMode.ElideRight, lower.width()))
            room.setBottom(room.center().y() + 2)
        painter.setFont(big)
        metrics = painter.fontMetrics()
        group = (QPalette.ColorGroup.Active if self.isEnabled()
                 else QPalette.ColorGroup.Disabled)
        words = palette.color(group, QPalette.ColorRole.WindowText)
        painter.setPen(QColor(get_title_color()) if self.isEnabled() else words)
        front = self.front.replace(" ", _SPACE_DOT)
        painter.drawText(room, Qt.AlignmentFlag.AlignVCenter, front)
        room.setLeft(room.left() + metrics.horizontalAdvance(front))
        painter.setPen(words)
        painter.drawText(room, Qt.AlignmentFlag.AlignVCenter, metrics.elidedText(
            self.name, Qt.TextElideMode.ElideRight, room.width()))


class ShipCard(Draggable, QFrame):
    """One ship: its maker, its name, its star, Rename and the X."""

    dragged = pyqtSignal(str, QPoint)
    dropped = pyqtSignal(str, QPoint)
    star_clicked = pyqtSignal(str)
    renamed = pyqtSignal(str, str)
    reset_clicked = pyqtSignal(str)
    remove_clicked = pyqtSignal(str)

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("shipCard")
        self.maker, self._favorite, self._movable = None, False, True
        self._shown = None
        self.box: "QLineEdit | None" = None
        grid = self._grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        grid.setColumnMinimumWidth(0, _GRIP_WIDTH)
        grid.setColumnMinimumWidth(1, _LOGO_COLUMN)
        grid.setColumnStretch(2, 1)
        grid.setRowMinimumHeight(0, CARD_HEIGHT - 2)
        self.logo, self.name = QLabel(), ShipName()
        self.star, self.rename_btn, self.remove_btn = SignToolButton(), RowButton(), SignButton()
        self.star.clicked.connect(lambda: self.star_clicked.emit(self.key))
        self.rename_btn.clicked.connect(self.edit)
        self.remove_btn.clicked.connect(lambda: self.remove_clicked.emit(self.key))
        self.actions = QWidget()
        line = QHBoxLayout(self.actions)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        line.addStretch(1)
        line.addWidget(self.rename_btn)
        line.addWidget(self.remove_btn)
        line.addStretch(1)
        grid.addWidget(self.logo, 0, 1, Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.name, 0, 2)
        grid.addWidget(self.star, 0, 3, Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.actions, 0, 4)
        self.retranslate_ui()

    def _ship_at(self, _pos: QPoint) -> str:
        return self.key if self._movable and self.box is None else ""

    def show_ship(self, maker, front: str, name: str, stock: str, movable: bool) -> None:
        """*stock* is the game's own name, "" while it is the one that shows."""
        shown = maker, front, name, stock, movable
        if shown == self._shown:
            return
        self._shown, self.maker = shown, maker
        self._favorite, self._movable = bool(front), movable
        self.name.show_name(front, shown_name(name), shown_name(stock))
        self.setAccessibleName(shown_name(name))
        self.refresh_styles()

    def set_columns(self, star: int, actions: int) -> None:
        """The widths of the columns after the name, those of the headings."""
        self._grid.setColumnMinimumWidth(3, star)
        self._grid.setColumnMinimumWidth(4, actions)

    def set_ghostly(self, on: bool) -> None:
        """Step back while the card is being dragged."""
        for part in (self.logo, self.name, self.star, self.actions):
            part.setEnabled(not on)
        self.setProperty("moving", on)
        self.refresh_styles()

    # -- renaming --

    def edit(self) -> None:
        """Have the name typed on the card."""
        if self.box is not None:
            return
        _maker, _front, name, stock, _movable = self._shown
        self._editor = QWidget()
        rows = QVBoxLayout(self._editor)
        rows.setContentsMargins(0, 9, 14, 9)
        rows.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.box = QLineEdit(shown_name(name))
        style_field(self.box)
        self.box.returnPressed.connect(self.save)
        line.addWidget(self.box, 1)
        self.save_btn, self.cancel_btn = RowButton(), RowButton()
        self.save_btn.clicked.connect(self.save)
        self.cancel_btn.clicked.connect(self.stop_editing)
        line.addWidget(self.save_btn)
        line.addWidget(self.cancel_btn)
        rows.addLayout(line)
        self._note = QLabel()
        self._note.setProperty("role", "secondary")
        self._note.setStyleSheet("font-size: 12px;")
        self._note.setWordWrap(True)
        rows.addWidget(self._note)
        self.reset_btn = None
        if stock:
            line = QHBoxLayout()
            line.setSpacing(10)
            line.addWidget(QLabel(shown_name(stock)))
            self.reset_btn = RowButton()
            self.reset_btn.clicked.connect(lambda: self._done(self.reset_clicked.emit, self.key))
            line.addWidget(self.reset_btn)
            line.addStretch(1)
            rows.addLayout(line)
        for part in (self.name, self.star, self.actions):
            part.hide()
        self._grid.addWidget(self._editor, 0, 2, 1, 3)
        self.retranslate_ui()
        self.refresh_styles()
        self.box.setFocus()
        self.box.selectAll()

    def save(self) -> None:
        self._done(self.renamed.emit, self.key, self.box.text().strip())

    def _done(self, tell, *what) -> None:
        self.stop_editing()
        tell(*what)

    def stop_editing(self) -> None:
        if self.box is None:
            return
        self.box = None
        self._editor.hide()
        self._editor.deleteLater()
        for part in (self.name, self.star, self.actions):
            part.show()
        self.refresh_styles()

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        if event.key() == Qt.Key.Key_Escape and self.box is not None:
            self.stop_editing()
        else:
            super().keyPressEvent(event)

    # -- words and colors --

    def retranslate_ui(self) -> None:
        self.rename_btn.setText(tr("overlay.layout_rename"))
        self.remove_btn.setText("✕")
        self.remove_btn.setToolTip(tr("shader_cache.remove_btn"))
        self.remove_btn.setAccessibleName(tr("shader_cache.remove_btn"))
        if self.box is not None:
            self.save_btn.setText(tr("sco.order_save"))
            self.cancel_btn.setText(tr("citizen_guard.cancel"))
            self._note.setText(tr("asop_order.rename_note"))
            if self.reset_btn is not None:
                self.reset_btn.setText(tr("strings_tab.context_reset_to_original"))
        self._show_star()

    def _show_star(self) -> None:
        words = tr("strings_tab.tip_favorite_remove" if self._favorite
                   else "strings_tab.tip_favorite_add")
        self.star.setText(STAR_ON if self._favorite else STAR_OFF)
        self.star.setToolTip(words)
        self.star.setAccessibleName(words)
        self.star.setStyleSheet(
            "QToolButton { border: none; background: transparent; font-size: 22px;"
            f" color: {star_color(self._favorite).name()}; }}")

    def refresh_styles(self) -> None:
        palette = QApplication.palette()
        accent, edge = get_title_color(), edge_color(palette)
        back = palette.color(QPalette.ColorRole.AlternateBase)
        if self.property("moving"):
            back = QColor(blend(palette.color(QPalette.ColorRole.Window), back, .4))
        around = accent if self.box is not None else edge
        left = f" border-left: 3px solid {accent};" if self._favorite else ""
        self.setStyleSheet(
            f"QFrame#shipCard {{ background: {back.name()}; border: 1px solid {around};{left}"
            " border-radius: 4px; }")
        if self.maker is not None:
            self.logo.setPixmap(maker_pixmap(self.maker, LOGO_SIZE))
        self.setCursor(Qt.CursorShape.OpenHandCursor if self._movable
                       else Qt.CursorShape.ArrowCursor)
        self._show_star()
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        if not self._movable or self.box is not None:
            return
        # The grip: two rows of three dots.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QApplication.palette().color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText))
        for across in (-2, 3):
            for down in (-5, 0, 5):
                painter.drawEllipse(QRectF(_GRIP_WIDTH / 2 + across, self.height() / 2 + down - 1,
                                           2, 2))


# -- the makers and their ships ------------------------------------------------

KEY_ROLE = Qt.ItemDataRole.UserRole
OWNED_ROLE = Qt.ItemDataRole.UserRole + 1


class _AddDelegate(QStyledItemDelegate):
    """The second column: a + to click, or a tick for a ship in the list."""

    def paint(self, painter, option, index):
        if index.data(KEY_ROLE) is None:
            super().paint(painter, option, index)
            return
        palette, owned = option.palette, index.data(OWNED_ROLE)
        button = QRectF(0, 0, 24, 20)
        button.moveCenter(QRectF(option.rect).center())
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not owned:
            painter.setPen(QColor(edge_color(QApplication.palette())))
            painter.setBrush(palette.color(QPalette.ColorRole.Button))
            painter.drawRoundedRect(button, 3, 3)
        good = shade(CARD_COLORS[GOOD], QApplication.palette())
        painter.setPen(QPen(QColor(good if owned else get_title_color()), 1.8,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        at = button.center()
        path = QPainterPath()
        if owned:
            path.moveTo(at.x() - 4.5, at.y())
            path.lineTo(at.x() - 1.5, at.y() + 3.5)
            path.lineTo(at.x() + 4.5, at.y() - 3.5)
        else:
            path.moveTo(at.x() - 4, at.y())
            path.lineTo(at.x() + 4, at.y())
            path.moveTo(at.x(), at.y() - 4)
            path.lineTo(at.x(), at.y() + 4)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.restore()


class MakerList(Draggable, QTreeWidget):
    """Every ship there is, under its maker. A click on a + adds one, as Enter
    and a double click do, and so does dragging it to the list."""

    dragged = pyqtSignal(str, QPoint)
    dropped = pyqtSignal(str, QPoint)
    add_clicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setIconSize(LIST_LOGO_SIZE)
        self.setIndentation(16)
        self.setUniformRowHeights(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setExpandsOnDoubleClick(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(20)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(1, 44)
        self.setItemDelegateForColumn(1, _AddDelegate(self))
        self.itemClicked.connect(self._on_clicked)
        self.itemActivated.connect(lambda item, _column: self._add(item))
        self._makers: list = []
        self._words: list = []
        self._open: set = set()
        self._ships: dict = {}          # key: its item

    def _ship_at(self, pos: QPoint) -> str:
        item = self.itemAt(pos)
        return (item.data(1, KEY_ROLE) or "") if item and not item.data(1, OWNED_ROLE) else ""

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        # A tree picks the rows that a held button passes over.
        if self._pressed_at is not None and self._ship_at(self._pressed_at) or self._dragging:
            Draggable.mouseMoveEvent(self, event)
        else:
            QTreeWidget.mouseMoveEvent(self, event)

    def _on_clicked(self, item, column: int) -> None:
        if item.data(1, KEY_ROLE) is None:
            item.setExpanded(not item.isExpanded())
        elif column == 1:
            self._add(item)

    def _add(self, item) -> None:
        key = item.data(1, KEY_ROLE)
        if key is not None and not item.data(1, OWNED_ROLE):
            self.add_clicked.emit(key)

    def show_makers(self, makers: list, names: dict, owned) -> None:
        """*makers* as ``asop_order.ships_by_maker`` has them, the game's own
        *names* by key, and the keys that are *owned*."""
        catalog = [(logo, [(key, shown_name(names[key])) for key in keys])
                   for logo, keys in makers]
        if catalog != self._makers:
            self._makers = catalog
            self._fill()
        for key, item in self._ships.items():
            have = key in owned
            if item.data(1, OWNED_ROLE) != have:
                item.setData(1, OWNED_ROLE, have)
                item.setToolTip(1, "" if have else tr("asop_order.add_tooltip"))
                item.setForeground(0, self.palette().brush(
                    QPalette.ColorGroup.Disabled if have else QPalette.ColorGroup.Active,
                    QPalette.ColorRole.Text))

    def _fill(self) -> None:
        if not self._words:
            self._keep_open()
        self.clear()
        self._ships = {}
        for logo, ships in self._makers:
            top = QTreeWidgetItem([maker_name(logo), str(len(ships))])
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            top.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)
            top.setData(0, Qt.ItemDataRole.UserRole, logo.id)
            top.setSizeHint(0, QSize(0, 34))
            self.addTopLevelItem(top)
            for key, name in ships:
                item = QTreeWidgetItem([name, ""])
                item.setData(1, KEY_ROLE, key)
                item.setToolTip(0, name)
                item.setSizeHint(0, QSize(0, 26))
                top.addChild(item)
                self._ships[key] = item
        self.refresh_styles()
        self._find()

    def _keep_open(self) -> None:
        for top in map(self.topLevelItem, range(self.topLevelItemCount())):
            maker = top.data(0, Qt.ItemDataRole.UserRole)
            (self._open.add if top.isExpanded() else self._open.discard)(maker)

    def find(self, words: list) -> None:
        """Show the ships with all of *words* in their name or their maker's."""
        if not self._words:
            self._keep_open()
        self._words = words
        self._find()

    def has_results(self) -> bool:
        return any(not self.topLevelItem(i).isHidden() for i in range(self.topLevelItemCount()))

    def _find(self) -> None:
        for row, (logo, ships) in enumerate(self._makers):
            top, found = self.topLevelItem(row), 0
            for at, (_key, name) in enumerate(ships):
                text = f"{name} {maker_name(logo)}".lower()
                here = all(word in text for word in self._words)
                top.child(at).setHidden(not here)
                found += here
            top.setHidden(not found)
            top.setText(1, str(found))
            top.setExpanded(bool(found) if self._words else logo.id in self._open)

    def retranslate_ui(self) -> None:
        for item in self._ships.values():
            item.setToolTip(1, "" if item.data(1, OWNED_ROLE) else tr("asop_order.add_tooltip"))

    def refresh_styles(self) -> None:
        # On the page's own color. A style sheet would turn the scroll bar black.
        palette = QPalette(QApplication.palette())
        palette.setColor(QPalette.ColorRole.Base, palette.color(QPalette.ColorRole.Window))
        self.setPalette(palette)
        for row, (logo, _ships) in enumerate(self._makers):
            # All icons the same width, or the names would not line up.
            picture, whole = maker_pixmap(logo, LIST_LOGO_SIZE), QPixmap(LIST_LOGO_SIZE * 2)
            whole.fill(Qt.GlobalColor.transparent)
            whole.setDevicePixelRatio(2)
            size = picture.deviceIndependentSize()
            painter = QPainter(whole)
            painter.drawPixmap(round((LIST_LOGO_SIZE.width() - size.width()) / 2),
                               round((LIST_LOGO_SIZE.height() - size.height()) / 2), picture)
            painter.end()
            self.topLevelItem(row).setIcon(0, QIcon(whole))


# -- the game's terminal --------------------------------------------------------

_YELLOW, _ORANGE, _SCREEN = QColor("#d8cb35"), QColor("#dd9a33"), QColor("#c98520")
_DARK, _INK, _FRAME = QColor("#1a120d"), QColor("#33200a"), QColor("#6d594a")
_TITLE, _ROW_LINE = QColor("#e4f0f0"), QColor("#8d5c14")
# The columns the terminal has, each with the game's own key of its heading, or
# only a text of ours, and its width.
_COLUMNS = (("ShipSelector_Vehicle", "vehicle", 222), ("ShipSelector_Location", "location", 118),
            ("", "info", 110), ("ShipSelector_Status", "status", 120), ("", "focus", 124),
            ("", "cargo", 80), ("ShipSelector_Crew", "crew", 76), ("", "actions", 116))
_TITLE_KEY = "ShipSelector_Header_Main"
GAME_KEYS = frozenset({_TITLE_KEY, *(key for key, _text, _width in _COLUMNS if key)})
# What the game has where it does not know.
_NOTHING = "--"
_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


def _terminal_font(size: int, spacing: float, bold: bool = False) -> QFont:
    font = QFont("Bahnschrift")
    font.setPixelSize(size)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


def _cells(height: int, indent: int, top: int = 0):
    """The place of each column in a row, the first one's text *indent* in."""
    left = 0
    for column, (_key, _text, width) in enumerate(_COLUMNS):
        in_by = 0 if column else indent
        yield column, QRect(left + in_by, top, width - in_by - (0 if column else 8), height)
        left += width


class _TerminalEdge(QWidget):
    """The dark band over the list, with the terminal's name and the headings,
    and the one under it. The window moves by the upper one."""

    HEADS = 31
    _TOP = ((1, 22, 20, 3, 142, 3), (192, 2, 200, 9, 192, 16), (200, 9, 212, 9),
            (218, 6, 256, 6), (218, 10, 312, 10), (280, 6, 290, 6), (294, 6, 304, 6),
            (308, 6, 312, 6))
    _BOTTOM = ((1, 1, 8, 7, 1, 13), (8, 7, 94, 7))

    def __init__(self, top: bool, parent=None):
        super().__init__(parent)
        self._is_top, self.title, self.heads, self._grabbed = top, "", [], None
        self.setFixedHeight(92 + self.HEADS if top else 34)
        if top:
            self.setCursor(Qt.CursorShape.SizeAllCursor)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lines = QPen(_YELLOW, 2)
        painter.setPen(lines)
        if not self._is_top:
            self._draw(painter, self._BOTTOM, 42, 10, 1)
            self._draw(painter, self._BOTTOM, self.width() - 42, 10, -1)
            painter.fillRect(0, 2, self.width(), 1, _YELLOW)
            return
        self._draw(painter, self._TOP, 14, 14, 1)
        painter.setPen(_TITLE)
        painter.setFont(_terminal_font(25, 2.5, bold=True))
        painter.drawText(QRect(40, 40, self.width() - 120, 34), _LEFT, self.title)
        at = self.height() - self.HEADS
        for line in (at, self.height() - 1):
            painter.fillRect(0, line, self.width(), 1, _YELLOW)
        painter.setPen(_ORANGE)
        painter.setFont(_terminal_font(15, 1.5, bold=True))
        for column, cell in _cells(self.HEADS, 16, at):
            painter.drawText(cell, Qt.AlignmentFlag.AlignCenter if column else _LEFT,
                             self.heads[column] if self.heads else "")

    @staticmethod
    def _draw(painter, strokes, left: int, top: int, way: int) -> None:
        path = QPainterPath()
        for stroke in strokes:
            points = list(zip(stroke[::2], stroke[1::2]))
            path.moveTo(left + way * points[0][0], top + points[0][1])
            for x, y in points[1:]:
                path.lineTo(left + way * x, top + y)
        painter.drawPath(path)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        if self._is_top:
            self._grabbed = event.globalPosition().toPoint() - self.window().pos()

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        if self._grabbed is not None:
            self.window().move(event.globalPosition().toPoint() - self._grabbed)

    def mouseReleaseEvent(self, _event):  # noqa: N802 (Qt's name)
        self._grabbed = None


class _TerminalRows(QWidget):
    """The ships, a row each. What the app does not know of them is "--"."""

    HEIGHT = 79

    def __init__(self, parent=None):
        super().__init__(parent)
        self.texts: list = []

    def show_texts(self, texts: list) -> None:
        self.texts = texts
        self.setMinimumHeight(len(texts) * self.HEIGHT)
        self.setAccessibleName("\n".join(texts))
        self.update()

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        painter, seen = QPainter(self), event.rect()
        painter.fillRect(seen, _SCREEN)
        painter.setFont(_terminal_font(14, 1))
        painter.setPen(_INK)
        first, last = seen.top() // self.HEIGHT, seen.bottom() // self.HEIGHT + 1
        for row, text in list(enumerate(self.texts))[first:last]:
            for column, cell in _cells(self.HEIGHT - 1, 25, row * self.HEIGHT):
                if column:
                    painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, _NOTHING)
                else:
                    painter.drawText(cell, int(_LEFT) | int(Qt.TextFlag.TextWordWrap), text)
            painter.fillRect(0, (row + 1) * self.HEIGHT - 1, self.width(), 1, _ROW_LINE)


class TerminalPreview(QWidget):
    """The in-game ASOP terminal with the player's ships. It is a popup: its X,
    Esc and a click off it close it, and that click does nothing else."""

    SIZE, _EDGE, _ROUND = QSize(1002, 590), 9, 12

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(*[self._EDGE + 2] * 4)
        rows.setSpacing(0)
        self.top = _TerminalEdge(True)
        self.close_btn = SignButton(parent=self.top)
        self.close_btn.setText("✕")
        self.close_btn.setFixedSize(36, 36)
        self.close_btn.setStyleSheet(
            f"QPushButton {{ background: {_YELLOW.name()}; color: {_DARK.name()}; border: none;"
            " border-radius: 2px; font-size: 18px; }")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        rows.addWidget(self.top)
        self.list = _TerminalRows()
        self._area = QScrollArea()
        self._area.setFrameShape(QFrame.Shape.NoFrame)
        self._area.setWidgetResizable(True)
        self._area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical { background: #4a3312; width: 14px; }"
            f" QScrollBar::handle:vertical {{ background: {_YELLOW.name()}; min-height: 30px; }}"
            " QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            " QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }")
        self._area.verticalScrollBar().setSingleStep(24)
        self._area.setWidget(self.list)
        rows.addWidget(self._area, 1)
        rows.addWidget(_TerminalEdge(False))

    def show_ships(self, texts: list, words: dict) -> None:
        """*texts* are the ships' names from the top, as the game shows them, and
        *words* the game's own texts by key (``GAME_KEYS``)."""
        self.top.title = (words.get(_TITLE_KEY) or tr("asop_order.terminal_title")).upper()
        self.top.heads = [(words.get(key) or tr(f"asop_order.terminal_{text}")).upper()
                          for key, text, _width in _COLUMNS]
        self.top.update()
        self.setWindowTitle(tr("asop_order.preview_btn"))
        self.close_btn.setToolTip(tr("config.dupe_close_btn"))
        self.close_btn.setAccessibleName(tr("config.dupe_close_btn"))
        self.list.show_texts([text.replace("\\n", "") for text in texts])
        self._area.verticalScrollBar().setValue(0)

    def open_over(self, window: QWidget) -> None:
        """Show it in the middle of *window*, wholly on its screen."""
        screen = window.screen().availableGeometry()
        self.resize(self.SIZE.boundedTo(screen.size()))
        place = QRect(QPoint(), self.size())
        place.moveCenter(window.frameGeometry().center())
        place.moveLeft(max(screen.left(), min(place.left(), screen.right() - place.width() + 1)))
        place.moveTop(max(screen.top(), min(place.top(), screen.bottom() - place.height() + 1)))
        self.move(place.topLeft())
        self.show()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter, half = QPainter(self), self._EDGE / 2
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(_DARK)
        painter.setPen(QPen(_FRAME, self._EDGE))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(half, half, -half, -half),
                                self._ROUND, self._ROUND)

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        # In the middle of the dark band, which begins 2 px before its widget,
        # and as far from the side.
        room = (self.top.height() - self.top.HEADS - 2 - self.close_btn.height()) // 2
        self.close_btn.move(
            self.width() - 2 * (self._EDGE + 2) - self.close_btn.width() - room, room)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        """One off it, which Qt hands to an open popup, only closes it. Without
        the attribute, which Qt takes back at every press, what is there would be
        clicked too."""
        if not self.rect().contains(event.position().toPoint()):
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
            self.close()
