"""The overlay drawer's tabs on a tablet (#654).

``TabletView`` runs ``src/utils/tablet_server.py``'s server while the overlay
runs with the Overlay tab's Tablet view on. Twice a second it reads each
drawer tab a tablet shows (``BlueprintDrawer.tablet_pages``) as it stands,
widget by widget (``widget_node``), and hands that to the server as JSON; the
page (``assets/tablet/``) draws it at the tablet's own size, in portrait or
landscape. A tap or typing on the tablet comes back as an action that is done
to the same widget on the GUI thread (``apply_action``), as a click or typing
in the drawer would be, so the tablet works like the drawer: it searches,
sorts, ticks owned blueprints and builds a craft order. There is one drawer,
so a search typed on the tablet shows in the drawer too.

Reading the widgets, not the data under them, keeps one copy of every
search, sort, translation and reading pick: the tablet shows what the drawer
shows. It reads only Smart Citizen's own windows and sends the game nothing.
"""

from __future__ import annotations

import logging
import re
import weakref
from pathlib import Path
from typing import Optional

from PyQt6 import sip
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPalette, QTextDocument
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractSlider, QBoxLayout, QCheckBox, QComboBox,
    QGridLayout, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QScrollArea,
    QScrollBar, QSizePolicy, QSpinBox, QStackedLayout, QStackedWidget, QTreeWidget, QTreeWidgetItem,
    QWidget,
)

from src.gui.sco_overlay import DEFAULT_OVERLAY_COLORS
from src.gui.sco_scale import Blocks, Panes, TreeColumns, scale_of
from src.gui.sco_telemetry import (
    CAUTION_COLOR, GEAR_NAME, NOMINAL_COLOR, WARNING_COLOR, LevelBar, MakerHeader, ShieldRose,
    STATE_PARTS_PROPERTY, shield_color,
)
from src.utils.exec_hangar import LIGHT_GREEN, LIGHT_RED
from src.utils.i18n import tr
from src.utils.resource_path import get_resource_path
from src.utils.sc_telemetry import LIGHT_MAJOR, LIGHT_MINOR, LIGHT_NOMINAL, LIGHT_OFF
from src.utils.sco_themes import FONTS_DIR, LOGOS_DIR, MAKERS_BY_ID
from src.utils.ship_top_views import SHIP_TOPS_DIR, top_view_path
from src.utils.tablet_server import IMAGE_PATH, PAGE_FILES, TabletServer

logger = logging.getLogger(__name__)

# How often the tabs a tablet shows are read again.
PUBLISH_MS = 500
# The page's files, by the path they are served at.
PAGE_FOLDER = "assets/tablet"
PAGE_SOURCES = {path: path.lstrip("/") for path in PAGE_FILES if path != "/"}
PAGE_SOURCES["/"] = "index.html"
# The combined view of the three telemetry tabs, a tab of the page's own.
COMBINED_TAB = "combined"
COMBINED_PARTS = ("ship", "player", "info")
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


def heading_font(colors) -> Optional[dict]:
    """A maker theme's heading font as the page loads it, None otherwise."""
    maker = MAKERS_BY_ID.get(getattr(colors, "maker_id", ""))
    if maker is None:
        return None
    return {"family": maker.font_family, "url": image_url("fonts", maker.font_file),
            "weight": maker.weight, "italic": maker.italic, "scale": maker.heading_scale}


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
    """How ``section_style`` draws a label marked by a property, as the page
    draws it: a warning light or the mode as a pill, a hangar light as a
    round dot. Empty for a plain label."""
    hangar = label.property("hangar")
    if hangar:
        fill = {LIGHT_GREEN: NOMINAL_COLOR, LIGHT_RED: WARNING_COLOR}.get(str(hangar))
        return {"dot": {"fill": fill, "edge": fill or colors.secondary}}
    light = label.property("light")
    if light:
        edges = {LIGHT_OFF: colors.secondary, LIGHT_NOMINAL: NOMINAL_COLOR,
                 LIGHT_MINOR: CAUTION_COLOR, LIGHT_MAJOR: WARNING_COLOR}
        edge = edges.get(str(light), colors.secondary)
        filled = str(light) in (LIGHT_MINOR, LIGHT_MAJOR)
        return {"pill": {"edge": edge, "fill": edge if filled else None}}
    if label.property("tag"):
        return {"pill": {"edge": colors.accent, "fill": None}}
    return {}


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
        return self.layout_node(page.layout())

    def widget_node(self, widget: QWidget) -> Optional[dict]:
        """*widget* as the page draws it, None when it shows nothing."""
        if widget is None or sip.isdeleted(widget) or widget.isHidden():
            return None
        widget.ensurePolished()
        if isinstance(widget, LevelBar):
            level = widget.level
            return {"t": "bar", "level": level, "color": widget.fill_color()}
        if isinstance(widget, ShieldRose):
            colors = widget._colors
            node = {"t": "rose", "arcs": [
                [start, span, face, shield_color(face, colors)]
                for (start, span), face in zip(widget.arcs(), widget.faces)],
                "color": colors.text}
            top = top_view_path(widget.class_name)
            if top is not None:
                node["top"] = image_url("ship_tops", top)
            return node
        if isinstance(widget, MakerHeader):
            node = {"t": "maker", "name": widget.name.text(),
                    "color": widget.name.palette().color(QPalette.ColorRole.WindowText).name()}
            if widget.logo_file:
                node["logo"] = image_url("sco_logos", widget.logo_file)
            return node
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
                    "enabled": widget.isEnabled(), "tip": widget.toolTip()}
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
            if node is not None and widget.objectName() == "scoOrderCard":
                node = {"t": "card", "kids": [node]}
            return node
        return None

    def layout_node(self, layout: QLayout) -> Optional[dict]:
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
            return {"t": "grid", "cells": cells, "stretch": stretch}
        row = (isinstance(layout, QBoxLayout)
               and layout.direction() in (QBoxLayout.Direction.LeftToRight,
                                          QBoxLayout.Direction.RightToLeft))
        kids, panes = [], None
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if isinstance(item.widget(), Panes):
                # One under the other, with where each starts and the last
                # ends: the page puts them beside each other for itself.
                panes = [len(kids)]
                for pane in (item.widget().side, item.widget().main):
                    kids.extend(self._pane_kids(pane))
                    panes.append(len(kids))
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
        node = {"t": "row" if row else "col", "kids": kids}
        if panes is not None:
            node["panes"] = panes
        return node

    def _pane_kids(self, pane: QWidget) -> list[dict]:
        """What is in one of a tab's panes: a tree, or a column of its own."""
        node = self.widget_node(pane)
        if node is None:
            return []
        plain = pane.layout() is not None and not isinstance(pane, (QTreeWidget, TreeColumns))
        return node["kids"] if plain and node["t"] == "col" else [node]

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
        parts = label.property(STATE_PARTS_PROPERTY)
        if parts:                       # the ship's state: icons on a tablet
            return {"t": "states", "items": [
                {"icon": icon, "text": text, "count": count} for icon, text, count in parts]}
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
        if button.objectName() == GEAR_NAME:      # its popup would open on the PC
            return None
        text = button.text() or button.toolTip()
        if not text.strip():
            return None
        return {"t": "button", "id": self.name(button), "text": text,
                "checkable": button.isCheckable(), "on": button.isChecked(),
                "enabled": button.isEnabled(), "name": button.objectName(),
                "tip": button.toolTip()}

    def _item_texts(self, item: QTreeWidgetItem, columns: int) -> list[str]:
        return [item.text(c) for c in range(columns)]

    def _tree_item(self, tree: QTreeWidget, item: QTreeWidgetItem, columns: int) -> Optional[dict]:
        if item.isHidden():
            return None
        node = {"id": self.name(item, tree), "text": self._item_texts(item, columns),
                "open": item.isExpanded()}
        if item.isSelected():
            node["picked"] = True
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
        columns = tree.columnCount()
        header = tree.headerItem()
        heads = ([header.text(c) for c in range(columns)]
                 if not tree.isHeaderHidden() and header is not None else [])
        items = [self._tree_item(part, part.topLevelItem(i), columns)
                 for part in trees for i in range(part.topLevelItemCount())]
        hidden = [c for c in range(columns) if tree.isColumnHidden(c)]
        return {"t": "tree", "id": self.name(tree), "heads": heads, "hidden": hidden,
                "items": [item for item in items if item is not None]}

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


class TabletView(QObject):
    """The tablet view while it runs: the server and the reading of the
    drawer's tabs. Built by MainWindow, which starts and stops it with the
    overlay."""

    # An action from the server's thread, done on the GUI thread.
    _action_arrived = pyqtSignal(object)
    # How many devices are watching, when that changes.
    watching_changed = pyqtSignal(int)

    def __init__(self, drawer, parent=None):
        super().__init__(parent)
        self._drawer = weakref.ref(drawer)
        self._targets: dict[str, dict] = {}
        self._server = TabletServer(page_files(), self._action_arrived.emit,
                                    images=tablet_image)
        self._action_arrived.connect(self._take_action, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(PUBLISH_MS)
        self._timer.timeout.connect(self.publish)
        self._watching = 0
        self._shown_tabs: set[str] = set()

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
        self._server.stop()
        self._targets.clear()
        self._watching = 0
        self._shown_tabs = set()

    def address(self) -> str:
        return self._server.address()

    def watching(self) -> int:
        return self._server.watching() if self.running else 0

    def meta(self, pages: dict) -> dict:
        drawer = self._drawer()
        colors = drawer.colors
        tabs = [{"name": name, "label": tr(f"sco.section_{name}")} for name in pages]
        parts = [name for name in COMBINED_PARTS if name in pages]
        if len(parts) > 1:
            tabs.append({"name": COMBINED_TAB,
                         "label": " + ".join(tr(f"sco.section_{name}") for name in parts),
                         "parts": parts})
        return {"tabs": tabs,
                "colors": {"background": colors.background, "text": colors.text,
                           "accent": colors.accent, "secondary": colors.secondary},
                "font": heading_font(colors),
                # Scale tabs with window size when undocked: so does the page.
                "scale": drawer.scale_with_window,
                "texts": {"title": "Smart Citizen", "lost": tr("sco.tablet_lost"),
                          "none": tr("sco.tablet_no_tabs"),
                          "fullscreen": tr("sco.tablet_fullscreen"),
                          "zoom_in": tr("sco.tablet_zoom_in"),
                          "zoom_out": tr("sco.tablet_zoom_out")}}

    def publish(self) -> None:
        """Read the tabs a tablet shows and hand them to the server."""
        drawer = self._drawer()
        if drawer is None or not self.running:
            return
        watching = self._server.watching()
        if watching != self._watching:
            self._watching = watching
            self.watching_changed.emit(watching)
        pages = drawer.tablet_pages()
        self._server.set_meta(self.meta(pages))
        wanted = self._server.wanted_tabs() & set(pages)
        for name in wanted - self._shown_tabs:
            opened(pages[name])
        self._shown_tabs = wanted
        for name in wanted:
            page = pages[name]
            if hasattr(page, "tick") and not page.isVisible():
                page.tick()                     # the clock runs while it shows
            snapshot = Snapshot(drawer.colors)
            node = snapshot.page_node(page)
            self._targets[name] = snapshot.targets
            self._server.publish(name, node)

    def _take_action(self, action: dict) -> None:
        tab = action.get("tab")
        if apply_action(self._targets.get(tab, {}), action):
            self.publish()
