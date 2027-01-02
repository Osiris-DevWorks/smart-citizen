"""The SCO drawer's Minerals > Resolver sub-tab (5.0.0): can the ship's mining
lasers break the rock just scanned, and which heads to fire.

From the top:

- **Rock**: the mass, resistance and instability from the game's scan
  panel, typed in (drawer search boxes, the only widgets here that take the
  keyboard, #523);
- **Gadget**: the one placed on the rock, or None;
- the ship and its loadout, with **Change**: the ship comes from the game's
  telemetry when the player sits in a mining ship, else from the picker;
  the lasers and modules are the player's picks for that ship, else the
  loadout they saved for it in Battlestations (once linked on the Overlay
  tab, 5.0.0), else its stock fit;
- the verdict (Breaks, or Can't break), a bar of the power the lasers have
  against the power the rock needs, and one icon per head: pulsing green
  for each head to fire, red for the rest.

The **Change** page picks the ship, each head's laser and modules, and
whether active modules count as on. The picks are saved per ship in
``AppSettings.SCO_MINING`` with the rock and the gadget.

The maths and the parts are ``src/utils/mining_break.py``.
"""

from __future__ import annotations

import math
import re
from typing import Callable, Optional

from PyQt6.QtCore import QRect, QRectF, QRegularExpression, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegularExpressionValidator
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from src.gui.sco_cards import (
    AT_SIDE, CARD_GAP, CardBox, CardCombo, CardPage, EndTick, card_heading, place_on_tablet,
    set_ruled,
)
from src.gui.sco_landscape import Columns, InnerPages, Room, Squeeze
from src.gui.sco_scale import HALVES_GAP, FlatBox, Plan, StripBox, StripGrid
from src.gui.sco_telemetry import NOMINAL_COLOR, WARNING_COLOR
from src.utils import mining_break as mb
from src.utils.i18n import tr
from src.utils.settings import AppSettings

# How a head icon pulses while it is needed: a step every PULSE_STEP_MS,
# PULSE_STEPS to a whole pulse.
PULSE_STEP_MS = 60
PULSE_STEPS = 18
HEAD_ICON = 34          # the circle's size
HEAD_ROW_GAP = 3        # between two boxes of a loadout
# What the rock boxes take: digits with thousands separators and one decimal
# point, a % after the resistance.
NUMBER_PATTERN = r"[0-9][0-9 ,]{0,9}(\.[0-9]{0,3})?%?"
ROCK_FIELDS = ("mass", "resistance", "instability")
ROCK_GAP = 5            # between two of its boxes


def parse_number(text: str) -> Optional[float]:
    """A rock box's number, None when it holds none."""
    text = re.sub(r"[\s,%]", "", text or "")
    try:
        return float(text) if text else None
    except ValueError:
        return None


def power_text(power: float) -> str:
    return "–" if math.isinf(power) else f"{round(power):,}"


def laser_label(part: Optional[mb.MiningPart]) -> str:
    """A laser's name without the "Mining Laser" every one of them ends in."""
    if part is None:
        return "?"
    return re.sub(r"\s*Mining Laser$", "", part.name)


class PowerBar(QWidget):
    """The power the lasers have, filled green when it breaks the rock and red
    when not, against a mark at the power needed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.have = 0.0
        self.needed = 0.0
        self.outline = QColor("#6FB5D0")
        self.mark = QColor("#d8e8f0")

    def set_values(self, have: float, needed: float) -> None:
        self.have, self.needed = have, needed
        self.update()

    def _shares(self) -> tuple[float, float]:
        """How far along it the power there is goes, and where the mark is."""
        needed = self.needed if not math.isinf(self.needed) else self.have * 2 or 1
        top = max(self.have, needed) * 1.1 or 1
        return min(self.have / top, 1), min(needed / top, 1)

    def tablet_node(self) -> dict:
        have, needed = self._shares()
        return {"t": "power", "have": have, "needed": needed, "breaks": self.have >= self.needed}

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 1.5, -0.5, -1.5)
        have, needed = self._shares()
        fill = QRectF(rect)
        fill.setWidth(rect.width() * have)
        painter.fillRect(fill, QColor(NOMINAL_COLOR if self.have >= self.needed
                                      else WARNING_COLOR))
        painter.setPen(QPen(self.outline, 1))
        painter.drawRoundedRect(rect, 2, 2)
        x = rect.left() + rect.width() * needed
        painter.setPen(QPen(self.mark, 2))
        painter.drawLine(int(x), 0, int(x), self.height())


class HeadIcon(QWidget):
    """One mining head: a laser in a circle, green and pulsing while this head
    is needed to break the rock, red when not, its name and power under it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.needed = False
        self.phase = 0.0
        self.setFixedHeight(HEAD_ICON + 4)
        self.setMinimumWidth(HEAD_ICON + 4)

    def tablet_node(self) -> dict:
        return {"t": "head", "needed": self.needed}

    def paintEvent(self, event):  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = QColor(NOMINAL_COLOR if self.needed else WARNING_COLOR)
        x = (self.width() - HEAD_ICON) / 2
        circle = QRectF(x, 2, HEAD_ICON, HEAD_ICON)
        fill = QColor(colour)
        # 0.25 at rest, up to 0.6 at the top of a pulse.
        share = 0.25 + (0.35 * (0.5 - 0.5 * math.cos(self.phase * 2 * math.pi))
                        if self.needed else -0.1)
        fill.setAlphaF(share)
        if self.needed:
            glow = QColor(colour)
            glow.setAlphaF(0.5 * (1 - self.phase))
            painter.setPen(QPen(glow, 2))
            grow = 3 * self.phase
            painter.drawEllipse(circle.adjusted(-grow, -grow, grow, grow))
        painter.setBrush(fill)
        painter.setPen(QPen(colour, 2))
        painter.drawEllipse(circle)
        # The laser: a body with a beam out of it.
        c = circle.center()
        path = QPainterPath()
        path.addRect(QRectF(c.x() - 6, c.y() - 4, 7, 8))
        path.moveTo(c.x() - 10, c.y())
        path.lineTo(c.x() - 6, c.y())
        path.moveTo(c.x() + 1, c.y())
        path.lineTo(c.x() + 10, c.y())
        path.moveTo(c.x() + 7, c.y() - 3)
        path.lineTo(c.x() + 10, c.y())
        path.lineTo(c.x() + 7, c.y() + 3)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class RockFields(Plan):
    """What the rock says beside each other in landscape, each box under its name, and
    the gadget on a line under them."""

    def __init__(self, fields: Callable[[], list[tuple[QWidget, QWidget]]]):
        self._fields = fields       # a name and its box each, the gadget's last

    def _tall(self) -> tuple[int, int]:
        fields = self._fields()
        return (max(name.sizeHint().height() for name, _box in fields),
                max(box.sizeHint().height() for _name, box in fields))

    def height_for(self, _width: int) -> int:
        name, box = self._tall()
        return name + 1 + box + ROCK_GAP + box

    def place(self, room: QRect) -> None:
        (*fields, (gadget, choices)), (name_tall, box_tall) = self._fields(), self._tall()
        # As wide as each other, unless a name needs more.
        needs = [name.sizeHint().width() for name, _box in fields]
        rest = room.width() - ROCK_GAP * (len(fields) - 1)
        if max(needs) <= rest // len(fields) or sum(needs) > rest:
            needs = [0] * len(fields)
        x, more = room.x(), (rest - sum(needs)) // len(fields)
        for (name, box), need in zip(fields, needs):
            name.setGeometry(x, room.y(), need + more, name_tall)
            box.setGeometry(x, room.y() + name_tall + 1, need + more, box_tall)
            x += need + more + ROCK_GAP
        y, before = room.y() + name_tall + 1 + box_tall + ROCK_GAP, gadget.sizeHint().width()
        gadget.setGeometry(room.x(), y, before, box_tall)
        choices.setGeometry(room.x() + before + ROCK_GAP, y,
                            room.width() - before - ROCK_GAP, box_tall)


class HeadColumns(Plan):
    """A loadout's heads side by side, each with its boxes under each other."""

    WIDEST = 340

    def __init__(self, heads: Callable[[], list[list[tuple[QWidget, QWidget]]]]):
        self._heads = heads

    def height_for(self, _width: int) -> int:
        return max((self._tall(rows) for rows in self._heads()), default=0)

    @staticmethod
    def _tall(rows: list) -> int:
        return sum(box.sizeHint().height() + HEAD_ROW_GAP for _label, box in rows) - HEAD_ROW_GAP

    def place(self, room: QRect) -> None:
        heads = self._heads()
        count = max(len(heads), 1)
        wide = min((room.width() - HALVES_GAP * (count - 1)) // count, self.WIDEST)
        for number, rows in enumerate(heads):
            x, y = room.x() + number * (wide + HALVES_GAP), room.y()
            names = max(label.sizeHint().width() for label, _box in rows)
            for label, box in rows:
                tall = box.sizeHint().height()
                label.setGeometry(x, y, names, tall)
                box.setGeometry(x + names + 6, y, wide - names - 6, tall)
                y += tall + HEAD_ROW_GAP


class BreakSection(QWidget):
    """The Resolver sub-tab: the rock, the gadget, the ship's lasers and whether
    they break it."""

    # The ship whose loadout it shows changed (its telemetry class name), so
    # MainWindow can ask Battlestations for the loadout saved for it.
    ship_shown = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bs_loadouts: dict = {}    # ship class name -> Battlestations loadout
        self._shown_ship = ""
        from src.gui.sco_overlay import DrawerSearch  # the drawer's own box
        self._parts = mb.MiningParts()
        self._vehicle = ""
        self._state = AppSettings.get_sco_mining()
        self._heads: list = []          # (HeadIcon, QLabel) a head
        self._heads_flat = False        # their names beside them, in a low landscape
        self._pulse_step = 0
        self._pulse = QTimer(self)
        self._pulse.setInterval(PULSE_STEP_MS)
        self._pulse.timeout.connect(self._on_pulse)

        self._stack = QStackedWidget(self)
        # -- the main page --
        main = CardPage()
        self._rock_title = card_heading(main)
        self._field_labels: dict = {}
        self._fields: dict = {}
        validator = QRegularExpressionValidator(QRegularExpression(NUMBER_PATTERN), self)
        rock = self._rock_grid = StripGrid()
        rock.setHorizontalSpacing(8)
        rock.setVerticalSpacing(ROCK_GAP)
        rock.setContentsMargins(0, 2, 0, 3)
        rock.setColumnStretch(0, 2)
        rock.setColumnStretch(1, 3)
        set_ruled(rock)
        saved_rock = self._state.get("rock")
        saved_rock = saved_rock if isinstance(saved_rock, dict) else {}
        for row, name in enumerate(ROCK_FIELDS):
            label = QLabel(main)
            label.setProperty("role", "secondary")
            box = DrawerSearch(main)
            box.setValidator(validator)
            box.setText(str(saved_rock.get(name, "")))
            box.textChanged.connect(self._on_rock_changed)
            rock.addWidget(label, row, 0)
            rock.addWidget(box, row, 1)
            self._field_labels[name] = label
            self._fields[name] = box
        self._gadget_label = QLabel(main)
        self._gadget = self._combo(main)
        self._gadget.currentIndexChanged.connect(self._on_gadget_changed)
        rock.addWidget(self._gadget_label, len(ROCK_FIELDS), 0)
        rock.addWidget(self._gadget, len(ROCK_FIELDS), 1)
        self._ship_label = card_heading(main)
        self._change_btn = self._button(main)
        self._change_btn.clicked.connect(lambda: self._stack.setCurrentIndex(1))
        ship_row = QHBoxLayout()
        ship_row.addWidget(self._ship_label, 1)
        ship_row.addWidget(self._change_btn)
        self._loadout_label = QLabel(main)
        self._loadout_label.setProperty("role", "secondary")
        self._loadout_label.setWordWrap(True)
        self._verdict = QLabel(main)
        self._verdict.setWordWrap(True)
        self._bar = PowerBar(main)
        self._need_label = QLabel(main)
        self._need_label.setProperty("role", "secondary")
        self._have_label = QLabel(main)
        self._have_label.setProperty("role", "secondary")
        numbers = QHBoxLayout()
        numbers.addWidget(self._need_label)
        numbers.addStretch()
        numbers.addWidget(self._have_label)
        self._hint = QLabel(main)
        self._hint.setProperty("role", "secondary")
        self._hint.setWordWrap(True)
        self._heads_row = QHBoxLayout()
        self._heads_row.setSpacing(6)
        main_layout = self._main_layout = StripBox(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(CARD_GAP)
        self._rock_card = CardBox(headed=True, spacing=2)
        self._rock_card.addWidget(self._rock_title)
        self._rock_card.addLayout(rock)
        self._ship_card = CardBox(headed=True, spacing=3)
        self._ship_card.addLayout(ship_row)
        self._ship_card.addWidget(self._loadout_label)
        self._verdict_card = CardBox(spacing=5)
        self._verdict_card.addWidget(self._verdict)
        self._verdict_card.addWidget(self._bar)
        self._verdict_card.addLayout(numbers)
        self._verdict_card.addWidget(self._hint)
        self._verdict_card.addLayout(self._heads_row)
        place_on_tablet(AT_SIDE, self._rock_card, self._ship_card)
        for card in (self._rock_card, self._ship_card, self._verdict_card):
            main_layout.addLayout(card)
        main_layout.addStretch()

        # -- the loadout page --
        picker = CardPage()
        self._picker_title = card_heading(picker)
        self._done_btn = self._button(picker)
        self._done_btn.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        title_row = QHBoxLayout()
        title_row.addWidget(self._picker_title, 1)
        title_row.addWidget(self._done_btn)
        self._ship_pick_label = QLabel(picker)
        self._ship_pick = self._combo(picker)
        self._ship_pick.currentIndexChanged.connect(self._on_ship_picked)
        self._head_grid = StripGrid()
        self._head_grid.setHorizontalSpacing(6)
        self._head_grid.setVerticalSpacing(HEAD_ROW_GAP)
        self._head_grid.setColumnStretch(1, 1)
        self._head_grid.addWidget(self._ship_pick_label, 0, 0)
        self._head_grid.addWidget(self._ship_pick, 0, 1)
        self._pick_widgets: list = []
        self._active_on = EndTick(picker)
        self._active_on.setChecked(bool(self._state.get("active_on", True)))
        self._active_on.toggled.connect(self._on_active_toggled)
        self._stock_btn = self._button(picker)
        self._stock_btn.clicked.connect(self._use_stock)
        stock_row = QHBoxLayout()
        stock_row.addWidget(self._stock_btn)
        stock_row.addStretch()
        self._picker_note = QLabel(picker)
        self._picker_note.setProperty("role", "secondary")
        self._picker_note.setWordWrap(True)
        picker_layout = StripBox(picker)
        picker_layout.setContentsMargins(0, 0, 0, 0)
        picker_layout.setSpacing(CARD_GAP)
        loadout = CardBox(headed=True, spacing=5)
        loadout.addLayout(title_row)
        loadout.addLayout(self._head_grid)
        loadout.addWidget(self._active_on)
        loadout.addLayout(stock_row)
        picker_layout.addLayout(loadout)
        picker_layout.addWidget(self._picker_note)
        picker_layout.addStretch()

        self._stack.addWidget(main)
        self._stack.addWidget(picker)
        layout = StripBox(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)
        self.retranslate_ui()

    def landscape(self) -> InnerPages:
        """Its pages in the drawer's landscape: the rock at the left, the ship and
        whether it breaks it at the right, and a loadout under the tab's own line."""
        main = self._stack.widget(0)
        rock, ship, breaks = self._rock_card, self._ship_card, self._verdict_card

        def wide(width: int) -> int:
            return max(280, min(440, round(width * 0.38)))
        # With a long loadout in a low drawer the heads' names go beside their icons,
        # and then the ship under the rock.
        verdict = Columns(
            main, [(wide, [rock]), (None, [ship, breaks])],
            squeezes=[Squeeze(self._lay_heads_flat, self._heads_saved)],
            lower=[(wide, [rock, ship]), (None, [breaks])])
        return InnerPages(
            flow=[[self._picker_title], [self._ship_pick_label, Room(self._ship_pick, 100, 200)]],
            tucked=[[self._done_btn]], over=[self._head_grid],
            under=[self._active_on, self._stock_btn, self._picker_note],
            shells=[self._stack, main, self._stack.widget(1)], plans=[(main, verdict)])

    def side_by_side(self) -> list[tuple[QLayout, Plan]]:
        """And what the rock says, and a loadout's lasers, side by side."""
        fields = [(self._field_labels[name], self._fields[name]) for name in ROCK_FIELDS]
        fields.append((self._gadget_label, self._gadget))
        return [(self._rock_grid, RockFields(lambda: fields)),
                (self._head_grid, HeadColumns(self._heads_picked))]

    def _lay_heads_flat(self, flat: bool) -> None:
        """Each head's name beside its icon, or under it as ever."""
        self._heads_flat = flat
        for _icon, label in self._heads:
            label.parentWidget().layout().lay_flat(flat)

    def _heads_saved(self) -> int:
        """How much height the heads' names save beside their icons."""
        return max((min(icon.height(), label.sizeHint().height())
                    for icon, label in self._heads), default=0)

    def _heads_picked(self) -> list[list[tuple[QWidget, QWidget]]]:
        """A list for each head on the loadout page: its laser's and its modules' names
        and boxes."""
        grid, heads = self._head_grid, []
        for laser_box, module_boxes in self._pick_widgets:
            rows = (grid.getItemPosition(grid.indexOf(box))[0]
                    for box in (laser_box, *module_boxes))
            heads.append([(grid.itemAtPosition(row, 0).widget(),
                           grid.itemAtPosition(row, 1).widget()) for row in rows])
        return heads

    # -- building blocks --------------------------------------------------

    @staticmethod
    def _combo(parent) -> QComboBox:
        combo = CardCombo(parent)
        combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        view = combo.view()
        if view is not None:
            view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return combo

    @staticmethod
    def _button(parent) -> QPushButton:
        button = QPushButton(parent)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    # -- what MainWindow and the drawer hand it ------------------------------

    def set_parts(self, parts: mb.MiningParts) -> None:
        """The lasers, modules and gadgets there are (``read_mining_parts``)."""
        self._parts = parts
        self._fill_gadgets()
        self._fill_picker()
        self.refresh()

    def parts(self) -> mb.MiningParts:
        return self._parts

    def shown_hull(self) -> str:
        """The class name ``ship_shown`` last gave."""
        return self._shown_ship

    def set_vehicle(self, class_name: str) -> None:
        """The ship the player sits in, from the telemetry ("" for none)."""
        class_name = class_name or ""
        if class_name == self._vehicle:
            return
        old = self.ship()
        self._vehicle = class_name
        if self.ship() != old:
            self._fill_picker()
            self.refresh()

    # -- state ------------------------------------------------------------

    def ship(self) -> mb.MiningShip:
        """The ship whose lasers count: the one the player sits in when it is
        a mining ship, else the one picked last."""
        flying = mb.ship_for(self._vehicle)
        if flying is not None:
            return flying
        return mb.SHIPS_BY_CLASS.get(self._state.get("ship", ""),
                                     mb.SHIPS_BY_CLASS[mb.DEFAULT_SHIP])

    def _loadouts(self) -> dict:
        loadouts = self._state.get("loadouts")
        return loadouts if isinstance(loadouts, dict) else {}

    def loadout(self) -> list:
        """The ship's heads: the player's own picks, else the loadout saved in
        Battlestations, else stock."""
        ship = self.ship()
        saved = self._loadouts().get(ship.class_name)
        if saved is None:
            saved = self._bs_loadouts.get(ship.class_name)
        return mb.fit_loadout(ship, saved, self._parts)

    def has_battlestations_loadout(self) -> bool:
        return self.ship().class_name in self._bs_loadouts

    def set_battlestations_loadout(self, class_name: str, loadout: Optional[list]) -> None:
        """The loadout the player saved in Battlestations for the ship
        *class_name* (``battlestations.mining_loadout``), None for none."""
        ship = mb.ship_for(class_name)
        if ship is None:
            return
        if loadout:
            self._bs_loadouts[ship.class_name] = loadout
        else:
            self._bs_loadouts.pop(ship.class_name, None)
        if ship == self.ship():
            self._fill_picker()
            self.refresh()

    def clear_battlestations(self) -> None:
        """Forget every Battlestations loadout (the account was unlinked)."""
        if self._bs_loadouts:
            self._bs_loadouts = {}
            self._fill_picker()
            self.refresh()

    def is_own_loadout(self) -> bool:
        return self.ship().class_name in self._loadouts()

    def _save(self) -> None:
        self._state["rock"] = {name: box.text() for name, box in self._fields.items()}
        AppSettings.set_sco_mining(self._state)

    def _set_loadout(self, heads: Optional[list]) -> None:
        loadouts = dict(self._loadouts())
        if heads is None:
            loadouts.pop(self.ship().class_name, None)
        else:
            loadouts[self.ship().class_name] = heads
        self._state["loadouts"] = loadouts
        self._save()

    # -- the controls -----------------------------------------------------

    def _on_rock_changed(self, _text: str = "") -> None:
        self._save()
        self.refresh()

    def _on_gadget_changed(self, _index: int) -> None:
        key = self._gadget.currentData() or ""
        if key != self._state.get("gadget", ""):
            self._state["gadget"] = key
            self._save()
        self.refresh()

    def _on_active_toggled(self, on: bool) -> None:
        self._state["active_on"] = on
        self._save()
        self.refresh()

    def _on_ship_picked(self, _index: int) -> None:
        class_name = self._ship_pick.currentData()
        if not class_name or class_name == self._state.get("ship"):
            return
        self._state["ship"] = class_name
        self._save()
        self._fill_picker()
        self.refresh()

    def _on_part_picked(self) -> None:
        """A laser or module picked: save the whole loadout of this ship, and
        fit the module boxes to a new laser's slots."""
        heads = []
        for laser_box, module_boxes in self._pick_widgets:
            heads.append({"laser": laser_box.currentData() or "",
                          "modules": [box.currentData() or "" for box in module_boxes]})
        fitted = mb.fit_loadout(self.ship(), heads, self._parts)
        self._set_loadout(fitted)
        if [len(h["modules"]) for h in fitted] != [len(m) for _l, m in self._pick_widgets]:
            self._fill_picker()
        self._picker_note.setText(tr("sco.break_own_loadout"))
        self.refresh()

    def _use_stock(self) -> None:
        self._set_loadout(None)
        self._fill_picker()
        self.refresh()

    # -- filling ----------------------------------------------------------

    def _fill_gadgets(self) -> None:
        self._gadget.blockSignals(True)
        self._gadget.clear()
        self._gadget.addItem(tr("sco.break_no_gadget"), "")
        for gadget in self._parts.gadget_list():
            change = round((gadget.resistance_factor - 1) * 100)
            text = gadget.name if not change else tr(
                "sco.break_gadget_resistance", name=gadget.name, change=f"{change:+d}%")
            self._gadget.addItem(text, gadget.key)
        index = self._gadget.findData(self._state.get("gadget", ""))
        self._gadget.setCurrentIndex(max(index, 0))
        self._gadget.blockSignals(False)

    def _fill_picker(self) -> None:
        """The loadout page for the ship: its laser and module boxes."""
        ship = self.ship()
        self._ship_pick.blockSignals(True)
        self._ship_pick.clear()
        for each in mb.MINING_SHIPS:
            self._ship_pick.addItem(each.name, each.class_name)
        self._ship_pick.setCurrentIndex(self._ship_pick.findData(ship.class_name))
        # The telemetry's ship wins while the player sits in it.
        self._ship_pick.setEnabled(mb.ship_for(self._vehicle) is None)
        self._ship_pick.blockSignals(False)
        for row in range(self._head_grid.rowCount() - 1, 0, -1):
            for col in range(self._head_grid.columnCount()):
                item = self._head_grid.itemAtPosition(row, col)
                if item is not None and item.widget() is not None:
                    widget = item.widget()
                    self._head_grid.removeWidget(widget)
                    widget.hide()
                    widget.deleteLater()
        self._pick_widgets = []
        row = 1
        loadout = self.loadout()
        for index, ((size, _stock), head) in enumerate(zip(ship.heads, loadout)):
            label = QLabel(tr("sco.break_head_n", n=index + 1) if len(ship.heads) > 1
                           else tr("sco.break_head"))
            laser_box = self._combo(None)
            for laser in self._parts.lasers_for(size):
                laser_box.addItem(laser_label(laser), laser.key)
            laser_box.setCurrentIndex(max(laser_box.findData(head["laser"]), 0))
            laser_box.currentIndexChanged.connect(self._on_part_picked)
            self._head_grid.addWidget(label, row, 0)
            self._head_grid.addWidget(laser_box, row, 1)
            row += 1
            module_boxes = []
            for slot, module in enumerate(head["modules"]):
                slot_label = QLabel(tr("sco.break_module_n", n=slot + 1))
                slot_label.setProperty("role", "secondary")
                box = self._combo(None)
                box.addItem(tr("sco.break_no_module"), "")
                for part in self._parts.module_list():
                    box.addItem(tr("sco.break_active_module", name=part.name)
                                if part.active else part.name, part.key)
                box.setCurrentIndex(max(box.findData(module), 0))
                box.currentIndexChanged.connect(self._on_part_picked)
                self._head_grid.addWidget(slot_label, row, 0)
                self._head_grid.addWidget(box, row, 1)
                module_boxes.append(box)
                row += 1
            self._pick_widgets.append((laser_box, module_boxes))
        self._picker_title.setText(tr("sco.break_loadout_title", ship=ship.name))
        self._picker_note.setText(self._whose_loadout())
        self._stock_btn.setText(tr("sco.break_use_battlestations")
                                if self.has_battlestations_loadout()
                                else tr("sco.break_use_stock"))

    def _whose_loadout(self) -> str:
        if self.is_own_loadout():
            return tr("sco.break_own_loadout")
        if self.has_battlestations_loadout():
            return tr("sco.break_battlestations_loadout")
        return tr("sco.break_stock_loadout")

    def _set_head_icons(self, count: int) -> None:
        while len(self._heads) > count:
            icon, label = self._heads.pop()
            icon.deleteLater()
            label.parentWidget().deleteLater()
        while len(self._heads) < count:
            cell = QWidget(self)
            icon = HeadIcon(cell)
            label = QLabel(cell)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            box = FlatBox(cell)
            box.lay_flat(self._heads_flat)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(1)
            box.addWidget(icon)
            box.addWidget(label)
            self._heads_row.addWidget(cell, 1)
            self._heads.append((icon, label))

    # -- the result -------------------------------------------------------

    def rock(self) -> dict:
        return {name: parse_number(box.text()) for name, box in self._fields.items()}

    def plan(self) -> Optional[mb.BreakPlan]:
        """The verdict for the rock typed in, None while its mass or
        resistance is missing or there are no lasers."""
        rock = self.rock()
        if not self._parts or not rock["mass"] or rock["resistance"] is None:
            return None
        active_on = self._active_on.isChecked()
        heads = [mb.head_stats(head, self._parts, active_on) for head in self.loadout()]
        gadget = self._parts.gadgets.get(self._state.get("gadget", ""))
        return mb.break_plan(rock["mass"], rock["resistance"], heads,
                             gadget.resistance_factor if gadget else 1.0)

    def refresh(self) -> None:
        ship = self.ship()
        loadout = self.loadout()
        self._ship_label.setText(ship.name)
        lasers = [laser_label(self._parts.lasers.get(h["laser"])) for h in loadout]
        modules = [self._parts.modules[m].name for h in loadout for m in h["modules"]
                   if m in self._parts.modules]
        summary = ", ".join(lasers + modules)
        source = tr("sco.break_from_telemetry") if mb.ship_for(self._vehicle) else ""
        whose = self._whose_loadout()
        # The hull Battlestations is asked about: the variant the player
        # sits in, else the ship picked.
        hull = self._vehicle if mb.ship_for(self._vehicle) == ship else ship.class_name
        if hull != self._shown_ship:
            self._shown_ship = hull
            self.ship_shown.emit(hull)
        self._loadout_label.setText(" · ".join(t for t in (summary, whose, source) if t))

        active_on = self._active_on.isChecked()
        heads = [mb.head_stats(head, self._parts, active_on) for head in loadout]
        self._set_head_icons(len(heads))
        plan = self.plan()
        shown = plan is not None
        for widget in (self._bar, self._need_label, self._have_label):
            widget.setVisible(shown)
        if not self._parts:
            self._verdict.setText(tr("sco.break_no_parts"))
            self._verdict.setStyleSheet("")
        elif plan is None:
            self._verdict.setText(tr("sco.break_type_rock"))
            self._verdict.setStyleSheet("")
        else:
            if plan.breaks:
                text = (tr("sco.break_breaks") if len(heads) == 1 else
                        tr("sco.break_breaks_heads", n=len(plan.heads), total=len(heads)))
            else:
                text = tr("sco.break_cannot")
            self._verdict.setText(text)
            self._verdict.setStyleSheet(
                f"color: {NOMINAL_COLOR if plan.breaks else WARNING_COLOR};"
                " font-weight: bold; font-size: 13pt;")
            self._bar.set_values(plan.have, plan.needed)
            self._need_label.setText(tr("sco.break_need", power=power_text(plan.needed)))
            self._have_label.setText(tr("sco.break_have", power=power_text(plan.have)))
        hint = ""
        if plan is not None and not plan.breaks:
            hint = tr("sco.break_too_resistant" if math.isinf(plan.needed)
                      else "sco.break_cannot_hint")
        self._hint.setText(hint)
        self._hint.setVisible(bool(hint))
        for index, ((icon, label), stats) in enumerate(zip(self._heads, heads)):
            icon.needed = bool(plan and index in plan.heads)
            name = (tr("sco.break_head_n", n=index + 1) if len(heads) > 1
                    else lasers[index])
            label.setText(f"{name}\n{power_text(stats.power)}")
            icon.update()
        self._sync_pulse()

    # -- the pulse --------------------------------------------------------

    def _sync_pulse(self) -> None:
        wanted = self.isVisible() and any(icon.needed for icon, _ in self._heads)
        if wanted and not self._pulse.isActive():
            self._pulse.start()
        elif not wanted:
            self._pulse.stop()

    def _on_pulse(self) -> None:
        self._pulse_step = (self._pulse_step + 1) % PULSE_STEPS
        for icon, _label in self._heads:
            if icon.needed:
                icon.phase = self._pulse_step / PULSE_STEPS
                icon.update()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._sync_pulse()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        super().hideEvent(event)
        self._pulse.stop()

    def retranslate_ui(self) -> None:
        self._rock_title.setText(tr("sco.break_rock"))
        for name, label in self._field_labels.items():
            label.setText(tr(f"sco.break_{name}"))
        self._gadget_label.setText(tr("sco.break_gadget"))
        self._change_btn.setText(tr("sco.break_change"))
        self._done_btn.setText(tr("sco.break_done"))
        self._ship_pick_label.setText(tr("sco.break_ship"))
        self._active_on.setText(tr("sco.break_active_on"))
        self._active_on.setToolTip(tr("sco.break_active_on_hint"))
        self._fill_gadgets()
        self._fill_picker()
        self.refresh()
