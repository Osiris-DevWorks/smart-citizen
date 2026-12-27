"""The SCO drawer's Citizen's Watch tab (own branch): where Smart Citizen
players on this shard were attacked, as a map of plain rings or a list.

- **Map** (first): the star system in the middle, its planets and stations
  on rings, each a dot in its level's colour. A click on one zooms to it:
  its moons and stations round it; **‹** goes back. Places only by name,
  since the feed has no positions.
- **List**: every place with reports, worst first: level, danger score,
  attacks, how long ago the last, the ships hit.
- Over both: the shard, the time range and Players only, and under them the
  colours' meaning and how old the map is.

The data is ``citizens_watch.DangerMap``, which MainWindow fetches every
10 s while the tab is switched on (``set_map``); the levels follow the
player's severity choice (Overlay tab). Every name on it came from the
server and is set as plain text, never as rich text.
"""
from __future__ import annotations

import math
import time
from typing import Optional

from PyQt6.QtCore import QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolTip,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.gui.combo_box import NarrowComboBox
from src.gui.sco_scale import DrawerTree, keep_sizes
from src.utils import citizens_watch as cw
from src.utils import danger_score as ds
from src.utils.i18n import tr
from src.utils.settings import AppSettings

SUB_MAP, SUB_LIST = "map", "list"
SUB_TABS = (SUB_MAP, SUB_LIST)
# The map's sizes, in logical px.
MAP_LEAST_HEIGHT = 220
DOT_RADIUS = 7
CENTRE_RADIUS = 11
HIT_SLACK = 6
# Planets on one ring up to this many, then two.
ONE_RING_MAX = 8
# How often the levels are worked out again as the reports age.
REDRAW_MS = 15_000
SHIPS_SHOWN = 3


def _minutes_text(minutes: float) -> str:
    minutes = max(0, int(round(minutes)))
    if minutes < 60:
        return tr("sco.watch_minutes", n=minutes)
    return tr("sco.watch_hours", n=minutes // 60)


def place_summary(danger: cw.DangerMap, node, severity, view, now) -> dict:
    """A place's line: level, score, attacks in view, last attack, ships."""
    hits = danger.hits(node, now, view)
    level = cw.node_level(danger, node, severity, now)
    ships = []
    for hit in sorted(hits, key=lambda h: h.ago):
        name = hit.ship.split("_", 1)[-1].replace("_", " ") if hit.ship else ""
        if name and name not in ships:
            ships.append(name)
    return {"level": level, "score": cw.node_score(danger, node, severity, now),
            "count": len(hits), "last": min((h.ago for h in hits), default=None),
            "ships": ships[:SHIPS_SHOWN], "unconfirmed": node.unconfirmed if node else False}


class WatchMap(QWidget):
    """The rings. ``picked(path)`` when a place with places under it is clicked."""

    picked = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(MAP_LEAST_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self._centre: Optional[tuple] = None        # (name, level)
        self._around: list[dict] = []                 # name, path, level, line, deeper
        self._spots: list[tuple[QPointF, dict]] = []
        self._text = QColor("#E0E0E0")

    def set_places(self, centre, around, text_color: QColor) -> None:
        self._centre, self._around, self._text = centre, around, text_color
        self.update()

    def _layout(self) -> list[tuple[QPointF, float, dict]]:
        middle = QPointF(self.width() / 2, self.height() / 2)
        out = []
        count = len(self._around)
        rings = 1 if count <= ONE_RING_MAX else 2
        room = min(self.width(), self.height()) / 2 - 22
        for index, place in enumerate(self._around):
            ring = 0 if rings == 1 else index % 2
            on_ring = math.ceil(count / rings)
            step = index if rings == 1 else index // 2
            radius = room * (0.62 if rings == 1 else (0.48 if ring == 0 else 0.9))
            angle = -math.pi / 2 + 2 * math.pi * step / max(1, on_ring) + (
                math.pi / max(1, on_ring) if ring else 0)
            out.append((QPointF(middle.x() + radius * math.cos(angle),
                                middle.y() + radius * math.sin(angle)), radius, place))
        return out

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = QPointF(self.width() / 2, self.height() / 2)
        ring_pen = QPen(QColor(self._text))
        ring_pen.setColor(QColor(self._text.red(), self._text.green(), self._text.blue(), 60))
        laid = self._layout()
        painter.setPen(ring_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for radius in sorted({round(r, 1) for _p, r, _d in laid}):
            painter.drawEllipse(middle, radius, radius)
        font = QFont(self.font())
        painter.setFont(font)
        metrics = painter.fontMetrics()
        if self._centre is not None:
            name, level = self._centre
            painter.setPen(QPen(QColor(ds.LEVEL_COLORS[level]), 2))
            painter.setBrush(QColor(ds.LEVEL_COLORS[level]).darker(250))
            painter.drawEllipse(middle, CENTRE_RADIUS, CENTRE_RADIUS)
            painter.setPen(self._text)
            width = metrics.horizontalAdvance(name)
            painter.drawText(QPointF(middle.x() - width / 2,
                                     middle.y() + CENTRE_RADIUS + metrics.ascent() + 2), name)
        self._spots = []
        for point, _radius, place in laid:
            color = QColor(ds.LEVEL_COLORS[place["level"]])
            if place["level"] != ds.LEVEL_QUIET:
                glow = QColor(color)
                glow.setAlpha(70)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(point, DOT_RADIUS * 1.9, DOT_RADIUS * 1.9)
            painter.setPen(QPen(color.darker(160), 1))
            painter.setBrush(color)
            painter.drawEllipse(point, DOT_RADIUS, DOT_RADIUS)
            if place["deeper"]:
                painter.setPen(QPen(color, 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(point, DOT_RADIUS + 3, DOT_RADIUS + 3)
            painter.setPen(self._text)
            name = metrics.elidedText(place["name"], Qt.TextElideMode.ElideRight, 110)
            width = metrics.horizontalAdvance(name)
            x = min(max(2, point.x() - width / 2), self.width() - width - 2)
            painter.drawText(QPointF(x, point.y() + DOT_RADIUS + metrics.ascent() + 3), name)
            self._spots.append((point, place))
        painter.end()

    def _spot_at(self, pos) -> Optional[dict]:
        for point, place in self._spots:
            if math.hypot(point.x() - pos.x(), point.y() - pos.y()) <= DOT_RADIUS + HIT_SLACK:
                return place
        return None

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        place = self._spot_at(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if place and place["deeper"]
                       else Qt.CursorShape.ArrowCursor)
        if place:
            QToolTip.showText(event.globalPosition().toPoint(), place["line"], self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        place = self._spot_at(event.position())
        if place and place["deeper"] and event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(place["path"])
        super().mousePressEvent(event)

    def spots(self) -> list[dict]:
        """What is drawn round the middle, for tests."""
        return list(self._around)


class WatchSection(QWidget):
    """The drawer's Citizen's Watch page. ``refresh_requested`` asks
    MainWindow for the map now (shown, or a tablet opened it)."""

    refresh_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.danger: Optional[cw.DangerMap] = None
        self._error = ""
        self._location: tuple = ()
        self.shard = ""
        self._zoom: tuple = ()
        self._severity = ds.DEFAULT_SEVERITY
        state = AppSettings.get_citizens_watch()
        self._sub = state["sub_tab"] if state["sub_tab"] in SUB_TABS else SUB_MAP
        self._view = cw.View(state["range_min"] if state["range_min"] in cw.RANGE_CHOICES
                             else 60, bool(state["players_only"]))

        self._tabs = {}
        tabs_row = QHBoxLayout()
        for name in SUB_TABS:
            button = self._tabs[name] = QPushButton()
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _c, n=name: self._show_sub(n))
            tabs_row.addWidget(button, 1)
        self._range = NarrowComboBox()
        self._range.activated.connect(self._on_range)
        self._players = QPushButton()
        self._players.setCheckable(True)
        self._players.setCursor(Qt.CursorShape.PointingHandCursor)
        self._players.clicked.connect(self._on_players)
        filters = QHBoxLayout()
        filters.addWidget(self._range, 1)
        filters.addWidget(self._players, 1)
        self._shard_line = self._secondary()
        self._back = QPushButton("‹")
        self._back.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back.setFixedWidth(28)
        self._back.clicked.connect(self._zoom_out)
        self._title = QLabel()
        self._title.setTextFormat(Qt.TextFormat.PlainText)
        title_row = QHBoxLayout()
        title_row.addWidget(self._back)
        title_row.addWidget(self._title, 1)

        self.map = WatchMap()
        self.map.picked.connect(self._zoom_in)
        self.tree = DrawerTree()
        self.tree.setColumnCount(3)
        self.tree.setRootIsDecorated(False)
        self.tree.setWordWrap(True)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        keep_sizes(self.tree, min_height=60)
        self._pages = QStackedWidget()
        map_page = QWidget()
        map_rows = QVBoxLayout(map_page)
        map_rows.setContentsMargins(0, 0, 0, 0)
        map_rows.addLayout(title_row)
        map_rows.addWidget(self.map, 1)
        self._pages.addWidget(map_page)
        self._pages.addWidget(self.tree)
        self._legend = self._secondary()
        self._note = self._secondary()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(5)
        layout.addLayout(tabs_row)
        layout.addLayout(filters)
        layout.addWidget(self._shard_line)
        layout.addWidget(self._pages, 1)
        layout.addWidget(self._legend)
        layout.addWidget(self._note)
        for widget in self.findChildren(QWidget):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._timer = QTimer(self)
        self._timer.setInterval(REDRAW_MS)
        self._timer.timeout.connect(self.render)
        self.retranslate_ui()

    @staticmethod
    def _secondary() -> QLabel:
        label = QLabel()
        label.setProperty("role", "secondary")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    # --- what MainWindow hands it -------------------------------------------

    def set_map(self, danger: Optional[cw.DangerMap], error: str = "") -> None:
        self.danger, self._error = danger, error
        self.render()

    def set_severity(self, severity: ds.Severity) -> None:
        self._severity = severity
        self.render()

    def severity(self) -> ds.Severity:
        return self._severity

    def set_here(self, location: tuple, shard: str) -> None:
        location = cw.clean_place(location or ())
        if (location, shard) != (self._location, self.shard):
            self._location, self.shard = location, shard
            self.render()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._timer.start()
        self.refresh_requested.emit()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        self._timer.stop()
        super().hideEvent(event)

    def tablet_opened(self) -> None:
        self.refresh_requested.emit()

    # --- the player's choices -------------------------------------------------

    def _show_sub(self, name: str) -> None:
        self._sub = name
        AppSettings.set_citizens_watch(sub_tab=name)
        self.render()

    def _on_range(self, _index: int) -> None:
        minutes = self._range.currentData()
        if minutes in cw.RANGE_CHOICES:
            self._view = cw.View(minutes, self._view.players_only)
            AppSettings.set_citizens_watch(range_min=minutes)
            self.render()

    def _on_players(self, on: bool) -> None:
        self._view = cw.View(self._view.range_min, bool(on))
        AppSettings.set_citizens_watch(players_only=bool(on))
        self.render()

    def _zoom_in(self, path) -> None:
        self._zoom = tuple(path)
        self.render()

    def _zoom_out(self) -> None:
        self._zoom = self._zoom[:-1] if len(self._zoom) > 1 else ()
        self.render()

    # --- texts ------------------------------------------------------------------

    def retranslate_ui(self) -> None:
        for name, button in self._tabs.items():
            button.setText(tr(f"sco.watch_tab_{name}"))
        self._range.clear()
        for minutes in cw.RANGE_CHOICES:
            self._range.addItem(tr(f"sco.watch_range_{minutes}"), minutes)
        self._range.setCurrentIndex(cw.RANGE_CHOICES.index(self._view.range_min)
                                    if self._view.range_min in cw.RANGE_CHOICES else 1)
        self._players.setText(tr("sco.watch_players_only"))
        self._players.setToolTip(tr("sco.watch_players_only_tip"))
        self._back.setToolTip(tr("sco.watch_back"))
        self._legend.setText(tr("sco.watch_legend"))
        item = self.tree.headerItem()
        for column, key in enumerate(("place", "level", "score")):
            item.setText(column, tr(f"sco.watch_col_{key}"))
        self.render()

    def level_text(self, level: str) -> str:
        return tr(f"sco.watch_level_{level}")

    def _line(self, name: str, info: dict) -> str:
        lines = [tr("sco.watch_place_line", place=name, level=self.level_text(info["level"]),
                    score=f"{info['score']:.1f}")]
        if info["count"]:
            lines.append(tr("sco.watch_attacks", n=info["count"],
                            ago=_minutes_text(info["last"])))
        else:
            lines.append(tr("sco.watch_no_attacks"))
        if info["ships"]:
            lines.append(tr("sco.watch_ships", ships=", ".join(info["ships"])))
        if info["unconfirmed"]:
            lines.append(tr("sco.watch_unconfirmed"))
        return "\n".join(lines)

    # --- drawing ------------------------------------------------------------------

    def _system(self) -> tuple:
        """The path the map is centred on: the zoom, else the player's star
        system, else the system with the most reports."""
        if self._zoom:
            return self._zoom
        if self._location:
            return self._location[:1]
        if self.danger is not None and self.danger.roots:
            return (max(self.danger.roots.values(), key=lambda n: len(n.reports)).name,)
        return ()

    def render(self) -> None:
        for name, button in self._tabs.items():
            button.setChecked(name == self._sub)
        self._players.setChecked(self._view.players_only)
        self._pages.setCurrentIndex(SUB_TABS.index(self._sub))
        now = time.time()
        danger = self.danger
        if self.shard:
            self._shard_line.setText(tr("sco.watch_shard", shard=self.shard))
        else:
            self._shard_line.setText(tr("sco.watch_no_shard"))
        if danger is not None and danger.paused:
            note = tr("sco.watch_paused")
        elif danger is None:
            note = tr("sco.watch_unavailable") if self._error else tr("sco.watch_loading")
        else:
            note = tr("sco.watch_updated", ago=_minutes_text(danger.minutes_since_built(now)))
        self._note.setText(note)
        self._render_map(danger, now)
        self._render_list(danger, now)

    def _render_map(self, danger, now) -> None:
        path = self._system()
        self._back.setVisible(bool(self._zoom))
        color = self.palette().color(self.foregroundRole())
        if not path:
            self._title.setText(tr("sco.watch_no_reports"))
            self.map.set_places(None, [], color)
            return
        node = danger.find(path) if danger is not None else None
        level = cw.node_level(danger, node, self._severity, now) if node else ds.LEVEL_QUIET
        self._title.setText(" › ".join(path))
        around = []
        for child in sorted((node.children.values() if node else ()), key=lambda n: n.name):
            info = place_summary(danger, child, self._severity, self._view, now)
            if self._view.players_only and not info["count"] and info["level"] != "quiet":
                continue
            around.append({"name": child.name, "path": child.path, "level": info["level"],
                           "line": self._line(child.name, info), "deeper": bool(child.children)})
        self.map.set_places((path[-1], level), around, color)

    def _render_list(self, danger, now) -> None:
        self.tree.clear()
        if danger is None or danger.paused:
            return
        rows = []
        for node in danger.all_places():
            info = place_summary(danger, node, self._severity, self._view, now)
            if not info["count"]:
                continue
            rows.append((node, info))
        rank = {level: i for i, level in enumerate(reversed(ds.LEVELS))}
        rows.sort(key=lambda row: (rank[row[1]["level"]], -row[1]["score"]))
        if not rows:
            item = QTreeWidgetItem([tr("sco.watch_no_reports")])
            self.tree.addTopLevelItem(item)
            item.setFirstColumnSpanned(True)
            return
        here = tuple(n.casefold() for n in self._location)
        for node, info in rows:
            name = node.name
            if here and tuple(n.casefold() for n in node.path) == here[:len(node.path)] \
                    and len(node.path) == len(here):
                name = tr("sco.watch_you_are_here", place=name)
            item = QTreeWidgetItem([name, self.level_text(info["level"]),
                                    f"{info['score']:.1f}"])
            item.setForeground(1, QColor(ds.LEVEL_COLORS[info["level"]]))
            item.setToolTip(0, self._line(" › ".join(node.path), info))
            self.tree.addTopLevelItem(item)


def watch_icon():
    """An eye: Citizen's Watch."""
    from PyQt6.QtGui import QPainterPath
    path = QPainterPath()
    path.moveTo(2, 12)
    path.quadTo(12, 2, 22, 12)
    path.quadTo(12, 22, 2, 12)
    path.addEllipse(QPointF(12, 12), 3.5, 3.5)
    return path
