"""The overlay drawer on a tablet (#654): its cockpit pages and its tabs.

``TabletView`` runs ``src/utils/tablet_server.py``'s server while the overlay
runs with the Overlay tab's Tablet view on, and serves two kinds of page:

* The cockpit (4.1.0, ``sco_cockpit``): a page for each thing the player does,
  in place of the drawer's Ship, Player and Controls tabs. It is handed on with
  every telemetry frame.
* The drawer's other tabs (``BlueprintDrawer.tablet_pages``), read as they
  stand.

Twice a second it reads each of those that a tablet shows, widget by widget
(``widget_node``), and hands that to the server as JSON; the page
(``assets/tablet/``) draws it at the tablet's own size, in portrait or
landscape. A tap or typing on the tablet comes back as an action that is done
to the same widget on the GUI thread (``apply_action``), as a click or typing
in the drawer would be, so the tablet works like the drawer: it searches,
sorts, ticks owned blueprints and builds a craft order. There is one drawer,
so a search typed on the tablet shows in the drawer too.

Reading the widgets, not the data under them, keeps one copy of every
search, sort, translation and reading pick: the tablet shows what the drawer
shows. It reads only Smart Citizen's own windows, and it sends the game
nothing of its own: a tap on a game control is a press on the drawer's own
Controls tab, and does nothing unless the player has Enable game controls on
the tablet view on.
"""

from __future__ import annotations

import logging
import re
import weakref
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPalette, QTextDocument
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractSlider, QBoxLayout, QCheckBox, QComboBox,
    QGridLayout, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QScrollArea,
    QScrollBar, QSizePolicy, QSpinBox, QStackedLayout, QStackedWidget, QTreeWidget, QTreeWidgetItem,
    QWidget,
)

from src.gui.sco_cards import (
    AT_MAIN, AT_SIDE, BARE, PC_ONLY, TABLET_PLACE, CardBox, FoldHeading, is_ruled,
)
from src.gui.sco_cockpit import FOOT, Cockpit
from src.gui.sco_icons import ICONS, SolidPath, svg_path
from src.gui.sco_overlay import DEFAULT_OVERLAY_COLORS, SECTION_ICONS
from src.gui.sco_scale import (
    Blocks, FlatBox, HeadedTree, Panes, TreeColumns, heading_open, is_heading, scale_of,
)
from src.gui.sco_slots import Slot, SlotsLayout, StatLines, Total
from src.gui.sco_telemetry import NOMINAL_COLOR, WARNING_COLOR, day_locale
from src.utils.exec_hangar import LIGHT_GREEN, LIGHT_RED
from src.utils.game_controls import ACTIONS, OFF
from src.utils.i18n import tr
from src.utils.resource_path import get_resource_path
from src.utils.sco_themes import FONTS_DIR, LOGOS_DIR, MAKERS_BY_ID
from src.utils.ship_top_views import SHIP_TOPS_DIR
from src.utils.tablet_server import IMAGE_PATH, PAGE_FILES, TabletServer
from src.gui.wrap_layout import WrapLayout

logger = logging.getLogger(__name__)

# How often the tabs a tablet shows are read again.
PUBLISH_MS = 500
# How soon after a change the cockpit is handed on: long enough for those of
# one press, or of one telemetry frame, to go together.
COCKPIT_SOON_MS = 15
# What a device asks for beside the page it shows, on any page of the cockpit.
COCKPIT_TAB = "cockpit"
# The page's files, by the path they are served at.
PAGE_FOLDER = "assets/tablet"
PAGE_SOURCES = {path: path.lstrip("/") for path in PAGE_FILES if path != "/"}
PAGE_SOURCES["/"] = "index.html"
# The longest text a tablet may type into a box.
MAX_TEXT = 200
# Item check states as the page has them.
_CHECKS = {Qt.CheckState.Unchecked: 0, Qt.CheckState.PartiallyChecked: 1,
           Qt.CheckState.Checked: 2}


def page_files() -> dict[str, bytes]:
    """The page's files as the server serves them."""
    files = {}
    for served, name in PAGE_SOURCES.items():
        with open(get_resource_path(f"{PAGE_FOLDER}/{name}"), "rb") as handle:
            files[served] = handle.read()
    assert set(files) == set(PAGE_FILES)
    return files


# The files a tablet may ask for after IMAGE_PATH (ships' top views, makers'
# logos and their themes' heading fonts): a folder under the app's resources
# by its name there, and the type its files are served as.
IMAGE_FOLDERS = {"ship_tops": (SHIP_TOPS_DIR, ".webp", "image/webp"),
                 "sco_logos": (LOGOS_DIR, ".png", "image/png"),
                 "fonts": (FONTS_DIR, ".ttf", "font/ttf")}
_IMAGE_NAME = re.compile(r"([a-z_]+)/([A-Za-z0-9_-]+)(\.[a-z]+)")


def image_url(folder: str, path) -> str:
    """The page's address for the file *path* in IMAGE_FOLDERS' *folder*."""
    return f"{IMAGE_PATH}{folder}/{Path(path).name}"


def tablet_image(name: str) -> Optional[tuple[bytes, str]]:
    """The file *name* (``ship_tops/x.webp``) and its type, or None for a
    name that is not one of IMAGE_FOLDERS' files."""
    match = _IMAGE_NAME.fullmatch(name)
    if match is None or match.group(1) not in IMAGE_FOLDERS:
        return None
    folder, suffix, kind = IMAGE_FOLDERS[match.group(1)]
    if match.group(3) != suffix:
        return None
    path = Path(get_resource_path(folder)) / f"{match.group(2)}{suffix}"
    if not path.is_file():
        return None
    return path.read_bytes(), kind


@lru_cache(maxsize=1)
def page_icons() -> dict:
    """The page's icons, as the paths of SVG pictures by their names: the
    cockpit's, and the drawer's own for its tabs."""
    return {**{name: svg_path(make()) for name, make in SECTION_ICONS.items()}, **ICONS}


@lru_cache(maxsize=1)
def solid_icons() -> list[str]:
    """Which of ``page_icons`` are filled, and not lines."""
    return [name for name, make in SECTION_ICONS.items() if isinstance(make(), SolidPath)]


def heading_font(colors) -> Optional[dict]:
    """A maker theme's heading font as the page loads it, None otherwise."""
    maker = MAKERS_BY_ID.get(getattr(colors, "maker_id", ""))
    if maker is None:
        return None
    return {"family": maker.font_family, "url": image_url("fonts", maker.font_file),
            "weight": maker.weight, "italic": maker.italic, "scale": maker.heading_scale}


def tab_color(colors) -> str:
    """The open tab's name on the page. It stands on some of the accent color (``--lit`` in
    tablet.js) and has that color itself, or the text's in a theme where nobody could read
    it."""
    accent, background = (QColor(color).getRgbF()[:3]
                          for color in (colors.accent, colors.background))

    def light(color) -> float:
        red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
                            for part in color)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    on = light([one * 0.3 + other * 0.7 for one, other in zip(accent, background)])
    low, high = sorted((light(accent), on))
    return colors.accent if (high + 0.05) / (low + 0.05) > 3.5 else colors.text


def plain_text(label: QLabel) -> str:
    """A label's text as it reads, rich text included."""
    text = label.text()
    rich = (label.textFormat() == Qt.TextFormat.RichText
            or (label.textFormat() == Qt.TextFormat.AutoText and Qt.mightBeRichText(text)))
    if not rich:
        return text
    document = QTextDocument()
    document.setHtml(text)
    return document.toPlainText()


def _font_px(widget: QWidget) -> float:
    font = widget.font()
    if font.pixelSize() > 0:
        return float(font.pixelSize())
    return font.pointSizeF() * 96 / 72


def label_look(label: QLabel, colors) -> dict:
    """How ``section_style`` draws a hangar light, as the page draws it: a
    round dot. Empty for a plain label."""
    hangar = label.property("hangar")
    if not hangar:
        return {}
    fill = {LIGHT_GREEN: NOMINAL_COLOR, LIGHT_RED: WARNING_COLOR}.get(str(hangar))
    return {"dot": {"fill": fill, "edge": fill or colors.secondary}}


# The frames that are a card of their own look: a line of an order, and Earnings' net.
NET_CARD = "scoEarningsCard"
CARD_FRAMES = "scoOrderCard", NET_CARD


class Snapshot:
    """One tab read as nodes, with every widget and item a node names by its
    ``id``, so an action can find it again."""

    def __init__(self, colors=None):
        self.targets: dict[str, object] = {}
        self._colors = colors or DEFAULT_OVERLAY_COLORS
        self._scale = 1.0

    def name(self, thing, owner: Optional[QWidget] = None) -> str:
        """The id a node gives *thing*: a widget, or an item of *owner*."""
        key = str(id(thing))
        self.targets[key] = (thing, owner, 0) if owner is not None else thing
        return key

    def name_cell(self, item, owner: QWidget, column: int) -> str:
        """The id of *item*'s check box in *column*."""
        key = f"{id(item)}:{column}"
        self.targets[key] = (item, owner, column)
        return key

    # -- widgets --------------------------------------------------------------

    def page_node(self, page: QWidget) -> Optional[dict]:
        """A drawer section as the page draws it, whether or not the drawer
        shows it now (the stack hides every section but one)."""
        page.ensurePolished()
        if page.layout() is None:
            return None
        # A tab drawn larger in a window of its own (sco_scale) reads as it is
        # in the drawer: the tablet has a size of its own.
        self._scale = scale_of(page)
        node = self.layout_node(page.layout())
        if node is None or "blocks" in node:
            return node
        return {"t": "col", "kids": self._parts(node)}

    def _parts(self, node: dict, place: str = "") -> list[dict]:
        """The parts of a tab, in the drawer's order, whatever columns they are in there.
        Each that has a place of its own on the page says so (``TABLET_PLACE``)."""
        place = node.get("at", place)
        if node["t"] == "col":
            return [part for kid in node["kids"] for part in self._parts(kid, place)]
        return [{**node, "at": place} if place else node]

    def widget_node(self, widget: QWidget) -> Optional[dict]:
        """*widget* as the page draws it, None when it shows nothing."""
        if (widget is None or sip.isdeleted(widget) or widget.isHidden()
                or widget.property(PC_ONLY)):
            return None
        return self._placed(self._widget_node(widget), widget)

    @staticmethod
    def _placed(node: Optional[dict], part) -> Optional[dict]:
        place = part.property(TABLET_PLACE)
        return {**node, "at": place} if node is not None and place else node

    def _widget_node(self, widget: QWidget) -> Optional[dict]:
        widget.ensurePolished()
        if hasattr(widget, "tablet_node"):              # one that draws itself
            return widget.tablet_node()
        if isinstance(widget, QLabel):
            return self._label(widget)
        if isinstance(widget, QCheckBox):
            return {"t": "check", "id": self.name(widget), "text": widget.text(),
                    "on": widget.isChecked(), "enabled": widget.isEnabled()}
        if isinstance(widget, QAbstractButton):
            return self._button(widget)
        if isinstance(widget, QLineEdit):
            if widget.echoMode() != QLineEdit.EchoMode.Normal:
                return None
            return {"t": "edit", "id": self.name(widget), "text": widget.text(),
                    "hint": widget.placeholderText(), "enabled": widget.isEnabled()}
        if isinstance(widget, QComboBox):
            return {"t": "combo", "id": self.name(widget), "index": widget.currentIndex(),
                    "items": [widget.itemText(i) for i in range(widget.count())],
                    "hint": widget.placeholderText(), "enabled": widget.isEnabled(),
                    "tip": widget.toolTip()}
        if isinstance(widget, QScrollBar):
            return None
        if isinstance(widget, QAbstractSlider):
            return {"t": "slider", "id": self.name(widget), "value": widget.value(),
                    "min": widget.minimum(), "max": widget.maximum(),
                    "step": max(1, widget.singleStep()), "enabled": widget.isEnabled()}
        if isinstance(widget, QSpinBox):
            return {"t": "slider", "id": self.name(widget), "value": widget.value(),
                    "min": widget.minimum(), "max": widget.maximum(),
                    "step": max(1, widget.singleStep()), "enabled": widget.isEnabled(),
                    "spin": True}
        if isinstance(widget, Blocks):
            return self._blocks(widget)
        if isinstance(widget, TreeColumns):
            return self._tree(*widget.trees)
        if isinstance(widget, QTreeWidget):
            return self._tree(widget)
        if isinstance(widget, QListWidget):
            return self._list(widget)
        if isinstance(widget, QStackedWidget):
            return self.widget_node(widget.currentWidget())
        if isinstance(widget, QScrollArea):
            return self.widget_node(widget.widget())
        if widget.layout() is not None:
            node = self.layout_node(widget.layout())
            name, tile = widget.objectName(), widget.property("tile")
            if node is not None and (name in CARD_FRAMES or tile):
                return {"t": "card", "kids": node["kids"] if node["t"] == "col" else [node],
                        "tile": tile or "", "main": name == NET_CARD}
            return node
        return None

    def layout_node(self, layout: QLayout) -> Optional[dict]:
        return self._placed(self._layout_node(layout), layout)

    def _layout_node(self, layout: QLayout) -> Optional[dict]:
        if isinstance(layout, CardBox) and not layout.bare:
            kids = [self._item_node(layout.itemAt(i)) for i in range(layout.count())]
            kids = [kid for kid in kids if kid is not None]
            return {"t": "card", "kids": kids, "headed": layout.headed, "ruled": layout.ruled,
                    "main": layout.main} if kids else None
        if isinstance(layout, SlotsLayout):
            return self._slots(layout)
        if isinstance(layout, QStackedLayout):
            return self.widget_node(layout.currentWidget())
        if isinstance(layout, QGridLayout):
            cells, stretch = [], []
            for i in range(layout.count()):
                node = self._item_node(layout.itemAt(i))
                if node is not None:
                    row, column, rows, columns = layout.getItemPosition(i)
                    cells.append({"r": row, "c": column, "rs": rows, "cs": columns, "n": node})
            if not cells:
                return None
            stretch = [layout.columnStretch(c) for c in range(layout.columnCount())]
            return {"t": "grid", "cells": cells, "stretch": stretch, "ruled": is_ruled(layout)}
        row = (isinstance(layout, WrapLayout) or isinstance(layout, QBoxLayout)
               and not isinstance(layout, FlatBox)
               and layout.direction() in (QBoxLayout.Direction.LeftToRight,
                                          QBoxLayout.Direction.RightToLeft))
        kids = []
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if isinstance(item.widget(), Panes):
                # One under the other, each part with which of them it is in: the page
                # puts them beside each other for itself.
                for place, pane in ((AT_SIDE, item.widget().side),
                                    (AT_MAIN, item.widget().main)):
                    node = self.widget_node(pane)
                    for part in self._parts(node) if node is not None else ():
                        kids.append({"at": place, **part})
                continue
            if row and item.spacerItem() is not None:
                policy = item.spacerItem().sizePolicy().horizontalPolicy()
                if (policy.value & QSizePolicy.PolicyFlag.ExpandFlag.value
                        or (isinstance(layout, QBoxLayout) and layout.stretch(i))):
                    kids.append({"t": "grow"})
                continue
            node = self._item_node(item)
            if node is not None:
                kids.append(node)
        shown = [kid for kid in kids if kid["t"] != "grow"]
        if not shown:
            return None
        if len(kids) == 1:
            return kids[0]
        return {"t": "row" if row else "col", "kids": kids}

    def _slots(self, layout: SlotsLayout) -> Optional[dict]:
        """An item's slots on Craft. The page puts as many beside each other as it
        has room for, whatever a window here shows."""
        kids = []
        for part in layout.parts:
            if isinstance(part, Slot):
                kids.append(self._slot(part))
            elif isinstance(part, Total):
                if not part.heading.isHidden():
                    kids.append({"t": "slot", "head": part.heading.text(),
                                 "stats": self._stats(part.stats)})
            else:
                kids.append(self.widget_node(part))
        kids = [kid for kid in kids if kid is not None]
        return {"t": "slots", "kids": kids} if kids else None

    def _slot(self, slot: Slot) -> dict:
        """A slot, with all that the page needs to say a quality and show where the
        bar will land while a finger still drags it."""
        slot.name.ensurePolished()
        bar = slot.bar
        return {"t": "slot", "name": slot.name.text(), "quality": slot.quality.text(),
                "px": round(_font_px(slot.name) / self._scale, 1),
                "id": self.name(bar), "value": bar.value(), "min": bar.minimum(),
                "max": bar.maximum(), "enabled": bar.isEnabled(),
                "marks": [step for step in bar.steps() if bar.minimum() <= step <= bar.maximum()],
                "texts": {str(value): text for value, text in slot.quality.texts.items()},
                "plain": tr("sco.order_quality", quality="{}"),
                "stats": self._stats(slot.stats),
                "tick": self.widget_node(slot.tick), "note": self.widget_node(slot.note)}

    @staticmethod
    def _stats(lines: StatLines) -> list[list]:
        return [list(stat) for stat in lines.stats]

    def _blocks(self, blocks: Blocks) -> Optional[dict]:
        """A telemetry tab's blocks, one under another, with where each starts
        and which one it is: the page lays them out for its own screen, whatever
        a window here shows. A box that comes and goes stays one node."""
        kids, starts = [], []
        for number, block in enumerate(blocks.blocks):
            node = self.widget_node(block)
            if node is None:
                continue
            starts.append([len(kids), number])
            kids.extend(node["kids"] if node["t"] == "col" and block not in blocks.boxed
                        else [node])
        return {"t": "col", "kids": kids, "blocks": starts} if kids else None

    def _item_node(self, item) -> Optional[dict]:
        if item.widget() is not None:
            return self.widget_node(item.widget())
        if item.layout() is not None:
            return self.layout_node(item.layout())
        return None

    def _label(self, label: QLabel) -> Optional[dict]:
        text = plain_text(label)
        hangar = label.property("hangar")
        if not text.strip() and not hangar:
            return None
        node = {"t": "label", "text": text,
                "color": label.palette().color(QPalette.ColorRole.WindowText).name(),
                "px": round(_font_px(label) / self._scale, 1), "bold": label.font().bold(),
                "wrap": label.wordWrap()}
        look = label_look(label, self._colors)
        if look:
            node.update(look)
        if label.alignment() & Qt.AlignmentFlag.AlignRight:
            node["right"] = True
        if label.objectName():
            node["name"] = label.objectName()
        return node

    def _button(self, button: QAbstractButton) -> Optional[dict]:
        text = button.text() or button.toolTip()
        if not text.strip():
            return None
        node = {"t": "button", "id": self.name(button), "text": text,
                "checkable": button.isCheckable(), "on": button.isChecked(),
                "enabled": button.isEnabled(), "name": button.objectName(),
                "tip": button.toolTip(), "icon": getattr(button, "tablet_icon", "")}
        if isinstance(button, FoldHeading):
            node["open"] = button.is_open
        return node

    def _item_texts(self, item: QTreeWidgetItem, columns: int) -> list[str]:
        return [item.text(c) for c in range(columns)]

    def _tree_item(self, tree: QTreeWidget, item: QTreeWidgetItem, columns: int) -> Optional[dict]:
        if item.isHidden():
            return None
        node = {"id": self.name(item, tree), "text": self._item_texts(item, columns),
                "open": item.isExpanded()}
        if item.isSelected():
            node["picked"] = True
        if is_heading(item):
            node["heading"] = True
            if heading_open(item) is not None:
                node["folds"], node["open"] = True, heading_open(item)
        checks, check_ids = {}, {}
        for column in range(columns):
            if item.data(column, Qt.ItemDataRole.CheckStateRole) is not None:
                checks[str(column)] = _CHECKS.get(item.checkState(column), 0)
                check_ids[str(column)] = self.name_cell(item, tree, column)
        if checks:
            node["checks"], node["checkIds"] = checks, check_ids
        foreground = item.data(0, Qt.ItemDataRole.ForegroundRole)
        if foreground is not None:
            node["color"] = item.foreground(0).color().name()
        if item.font(0).bold():
            node["bold"] = True
        kids = [self._tree_item(tree, item.child(i), columns) for i in range(item.childCount())]
        kids = [kid for kid in kids if kid is not None]
        if kids:
            node["kids"] = kids
        return node

    def _tree(self, *trees: QTreeWidget) -> dict:
        """A tree, or one whose rows run on in more columns (``TreeColumns``)."""
        tree = trees[0]
        headed = isinstance(tree, HeadedTree)
        columns = tree.columnCount() - headed           # its last one is a margin
        header = tree.headerItem()
        heads = ([header.text(c) for c in range(columns)]
                 if not tree.isHeaderHidden() and header is not None else [])
        items = [self._tree_item(part, part.topLevelItem(i), columns)
                 for part in trees for i in range(part.topLevelItemCount())]
        hidden = [c for c in range(columns) if tree.isColumnHidden(c)]
        return {"t": "tree", "id": self.name(tree), "heads": heads, "hidden": hidden,
                "headed": headed, "items": [item for item in items if item is not None],
                "bare": bool(tree.property(BARE)), "look": getattr(tree, "tablet_look", "")}

    def _list(self, view: QListWidget) -> dict:
        items = []
        for i in range(view.count()):
            item: QListWidgetItem = view.item(i)
            if item.isHidden():
                continue
            node = {"id": self.name(item, view), "text": [item.text()]}
            if item.data(Qt.ItemDataRole.CheckStateRole) is not None:
                node["checks"] = {"0": _CHECKS.get(item.checkState(), 0)}
                node["checkIds"] = {"0": self.name_cell(item, view, 0)}
            if item.data(Qt.ItemDataRole.ForegroundRole) is not None:
                node["color"] = item.foreground().color().name()
            items.append(node)
        return {"t": "tree", "id": self.name(view), "heads": [], "hidden": [], "items": items,
                "flat": True}


def apply_action(targets: dict, action: dict) -> bool:
    """Do *action* (from the page) to the widget or item it names in
    *targets* (a ``Snapshot``'s), as a click or typing in the drawer would.
    Returns whether it did anything."""
    target = targets.get(action.get("path"))
    kind, value = action.get("kind"), action.get("value")
    if target is None:
        return False
    if isinstance(target, tuple):
        thing, owner, column = target
        if sip.isdeleted(owner) or not owner.isEnabled():
            return False
        if isinstance(thing, QTreeWidgetItem):
            if kind == "check":
                state = thing.checkState(column)
                thing.setCheckState(column, Qt.CheckState.Unchecked
                                    if state == Qt.CheckState.Checked else Qt.CheckState.Checked)
                return True
            if kind == "click":
                owner.setCurrentItem(thing, column)
                owner.itemClicked.emit(thing, column)
                return True
        if isinstance(thing, QListWidgetItem):
            if kind == "check":
                thing.setCheckState(Qt.CheckState.Unchecked
                                    if thing.checkState() == Qt.CheckState.Checked
                                    else Qt.CheckState.Checked)
                return True
            if kind == "click":
                owner.setCurrentItem(thing)
                owner.itemClicked.emit(thing)
                return True
        return False
    widget = target
    if sip.isdeleted(widget) or not widget.isEnabled() or widget.isHidden():
        return False
    if isinstance(widget, QLineEdit):
        if kind == "text" and isinstance(value, str):
            widget.setText(value[:MAX_TEXT])
            return True
        if kind == "submit":
            widget.returnPressed.emit()
            return True
    elif isinstance(widget, QAbstractButton) and kind == "click":
        widget.click()
        return True
    elif isinstance(widget, QComboBox) and kind == "index":
        if isinstance(value, int) and 0 <= value < widget.count():
            widget.setCurrentIndex(value)
            widget.activated.emit(value)
            return True
    elif isinstance(widget, (QAbstractSlider, QSpinBox)) and kind == "value":
        if isinstance(value, (int, float)):
            widget.setValue(int(value))
            if isinstance(widget, QAbstractSlider):
                widget.sliderReleased.emit()
            return True
    return False


def opened(page: QWidget) -> None:
    """A tablet opened *page*: what the drawer does when it shows it (ask
    for prices, list the saved orders), done by each part's
    ``tablet_opened``, since the drawer may be closed."""
    for part in (page, *page.findChildren(QWidget)):
        if hasattr(type(part), "tablet_opened"):
            part.tablet_opened()


# The tab name a tap on Safe Citizen's pop-up is sent with.
SAFE_CITIZEN_TAB = "safe_citizen"


class TabletView(QObject):
    """The tablet view while it runs: the server and the reading of the
    drawer's tabs. Built by MainWindow, which starts and stops it with the
    overlay."""

    # An action from the server's thread, done on the GUI thread, and a tab
    # a device opened.
    _action_arrived = pyqtSignal(object)
    _tab_opened = pyqtSignal()
    # How many devices are watching, when that changes.
    watching_changed = pyqtSignal(int)

    def __init__(self, drawer, parent=None):
        super().__init__(parent)
        self._drawer = weakref.ref(drawer)
        self._targets: dict[str, dict] = {}
        self._server = TabletServer(page_files(), self._action_arrived.emit,
                                    images=tablet_image, on_opened=self._tab_opened.emit)
        self._action_arrived.connect(self._take_action, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(PUBLISH_MS)
        self._timer.timeout.connect(self.publish)
        self._tab_opened.connect(self.publish, Qt.ConnectionType.QueuedConnection)
        # The cockpit does not wait for that: it shows a telemetry frame, and
        # what a press did, as soon as the drawer does.
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(COCKPIT_SOON_MS)
        self._soon.timeout.connect(self._publish_cockpit)
        drawer.fed.connect(self._cockpit_changed)
        drawer.controls_changed.connect(self._cockpit_changed)
        self._cockpit_pages: list[str] = []     # while a device shows one of them
        self._watching = 0
        self._shown_tabs: set[str] = set()
        self._safe_citizen = None

    def set_safe_citizen(self, controller) -> None:
        """Safe Citizen (``src/gui/safe_citizen.py``): its pop-up goes in the
        meta as ``safe``, and a tap on its tab ``SAFE_CITIZEN_TAB`` goes to it."""
        self._safe_citizen = controller

    @property
    def running(self) -> bool:
        return self._server.running

    def start(self, port: Optional[int] = None) -> str:
        """Start serving; returns the address. Raises OSError when no port
        is free."""
        if port is None:
            self._server.start()
        else:
            self._server.start(port)
        self.publish()
        self._timer.start()
        return self._server.address()

    def stop(self) -> None:
        self._timer.stop()
        self._soon.stop()
        self._server.stop()
        self._targets.clear()
        self._watching = 0
        self._shown_tabs = set()
        self._cockpit_pages = []

    def address(self) -> str:
        return self._server.address()

    def watching(self) -> int:
        return self._server.watching() if self.running else 0

    def meta(self) -> dict:
        """What the page shows around the tabs: their names, those of the
        cockpit first, their icons, the colours and the texts."""
        drawer = self._drawer()
        colors = drawer.colors
        safe = self._safe_citizen.tablet_meta() if self._safe_citizen is not None else None
        return {"tabs": [{"name": name, "label": tr(f"sco.section_{name}"), "cockpit": cockpit}
                         for cockpit, names in ((True, drawer.cockpit_pages()),
                                                (False, drawer.tablet_pages())) for name in names],
                "safe": safe,
                "icons": page_icons(),
                "solid": solid_icons(),
                "colors": {"background": colors.background, "text": colors.text,
                           "accent": colors.accent, "secondary": colors.secondary,
                           "tab": tab_color(colors)},
                "font": heading_font(colors),
                # Scale tabs with window size when undocked: so does the page.
                "scale": drawer.scale_with_window,
                "language": day_locale().bcp47Name(),       # what it hyphenates by
                "texts": {"title": "Smart Citizen", "lost": tr("sco.tablet_lost"),
                          "none": tr("sco.tablet_no_tabs"),
                          "fullscreen": tr("sco.tablet_fullscreen"),
                          "zoom_in": tr("sco.tablet_zoom_in"),
                          "zoom_out": tr("sco.tablet_zoom_out"),
                          "follow": tr("sco.cockpit_follow"),
                          "follow_tip": tr("sco.cockpit_follow_tip")}}

    def publish(self) -> None:
        """Read the tabs a tablet shows and hand them to the server."""
        drawer = self._drawer()
        if drawer is None or not self.running:
            return
        watching = self._server.watching()
        if watching != self._watching:
            self._watching = watching
            self.watching_changed.emit(watching)
        tabs = drawer.tablet_pages()
        self._server.set_meta(self.meta())
        asked = self._server.wanted_tabs()
        wanted = asked & set(tabs)
        # All the pages of the cockpit while a device shows one, so that the next
        # one it goes to is there already.
        self._cockpit_pages = drawer.cockpit_pages() if COCKPIT_TAB in asked else []
        pages = {COCKPIT_TAB, *self._cockpit_pages} if self._cockpit_pages else set()
        self._server.keep(wanted | pages)
        for gone in set(self._targets) - wanted:
            del self._targets[gone]
        for name in wanted - self._shown_tabs:
            opened(tabs[name])
        self._shown_tabs = wanted
        self._publish_cockpit()
        for name in wanted:
            page = tabs[name]
            if hasattr(page, "tick") and not page.isVisible():
                page.tick()                     # the clock runs while it shows
            snapshot = Snapshot(drawer.colors)
            node = snapshot.page_node(page)
            self._targets[name] = snapshot.targets
            self._server.publish(name, node)

    def _cockpit_changed(self) -> None:
        if self._cockpit_pages and self.running and not self._soon.isActive():
            self._soon.start()

    def _publish_cockpit(self) -> None:
        drawer = self._drawer()
        if drawer is None or not self.running or not self._cockpit_pages:
            return
        cockpit = Cockpit(drawer, drawer.tablet_may_press(), image_url)
        for name in self._cockpit_pages:
            self._server.publish(name, cockpit.page(name))
        # After them, or a page asked for in between would find its size for the ones before.
        self._server.publish(COCKPIT_TAB, {
            "doing": drawer.doing, "apart": drawer.doing_apart, "note": cockpit.note,
            "afresh": drawer.drawn_afresh,
            "ship": cockpit.strip("flight"), FOOT: cockpit.strip(FOOT)})

    def _take_action(self, action: dict) -> None:
        drawer, tab = self._drawer(), action.get("tab")
        if drawer is None:
            return
        if tab == SAFE_CITIZEN_TAB:
            if self._safe_citizen is not None:
                self._safe_citizen.tablet_action(action.get("path", ""))
            self.publish()
            return
        if tab == COCKPIT_TAB:
            if not self._server.late(action):   # this PC can be the one that was busy
                self._take_press(drawer, action)
        # Asked again here, not only when the page was drawn: a page left open
        # still names the widgets of a tab a tablet may no longer have.
        elif tab in drawer.tablet_pages() and apply_action(self._targets.get(tab, {}), action):
            self.publish()

    @staticmethod
    def _take_press(drawer, action: dict) -> None:
        """A tap on a game control, ``gear:down``. It goes to the game, so
        whether a tablet may is asked with each one. One that takes back what is lit
        says what that was, ``operator:off:mining``. Or one on the line that says what
        stopped the last, which closes it."""
        if not drawer.tablet_may_press():
            return
        if action["kind"] == "close":
            drawer.controls.close_note()
            return
        control, _, choice = action["path"].partition(":")
        choice, _, lit = choice.partition(":")
        known = choice in ACTIONS.get(control, {}) or (control, choice) == ("operator", OFF)
        if action["kind"] != "press" or not known:
            return
        if lit and drawer.controls.showing(control) != lit:
            return                              # the ship went on to another by itself
        drawer.controls.by_tablet = True        # it took no focus from the game
        try:
            drawer.controls.press(control, choice)
        finally:
            drawer.controls.by_tablet = False
