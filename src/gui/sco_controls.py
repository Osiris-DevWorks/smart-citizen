"""The SCO drawer's Controls tab (4.1.0): controls that go to the game.

``ControlsSection`` is a drawer section like Ship, Player and Info, after Player
and detachable like them. It shows only while **Enable game controls** is on,
and has two faces, by where the feed says the player is:

* In a ship: SCM or NAV, the landing gear, the headlights, the operator mode
  and the power (all of it, and the weapons, the engines and the shields). In
  mining or salvage mode that mode's own controls show under it.
* On foot: the visor, the helmet, the flashlight, the inventory, mobiGlas, the
  starmap and the emotes.

What a press does:

* It shows at once, as the button goes down, and goes out with
  ``control_pressed``. ``MainWindow._press_game_control`` hands it to the
  reader, and ``answered`` brings back what the game said. Nothing else sends
  one: a new frame (``set_state``) only redraws.
* A control the feed has a reading for (``game_controls.STATED``) shows how the
  ship stands, whoever moved it, and what was pressed only until the ship
  follows. When the game says no, or nothing comes of it in ``CHANGE_WAIT_S``,
  it goes back to the ship and a line under the controls says so, unless the
  player had it so (``_is_no_refusal``). The log then has how the ship stood.
* Mining, Salvage and Refuel show in a ship with the gear (``modes_of``).
* An operator mode of the other master mode is not sent. The line says which
  one it needs. A press on Scanning, Mining, Salvage or Refuel while the ship is
  in it leaves it (``game_controls.OFF_AGAIN``).
* A click anywhere on the tab says ``used``, whether it sends anything or not:
  nothing here takes the keyboard, so the game gets its focus back
  (``ScoOverlay``). A tablet's tap took none (``by_tablet``).

The line is under the controls, and has its place there even while it says
nothing: one that made room for itself would move the controls a finger may
already be on its way to. The cockpit's pages (``sco_cockpit``) press the same
controls, in the drawer and, while Enable game controls on the tablet view is on,
on a tablet. Like every drawer page nothing here takes the keyboard (#523).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import QEvent, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainterPath
from PyQt6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy,
)

from src.gui.sco_cards import set_ruled
from src.gui.sco_landscape import Readings, Strip
from src.gui.sco_scale import scale_of
from src.gui.sco_telemetry import (
    CAUTION_COLOR, _PlainLabel, _secondary, _TelemetrySection, heading_css, section_style,
)
from src.utils.game_controls import (
    ACTIONS, AND_THEN, CIG_BUGS, FRAME_LATE_S, IN_FLIGHT, MODE_OF, MODES, NO_CONTROL, OFF,
    OFF_AGAIN, POWER_READINGS, STATED, TOGGLED, ControlState, control_state, modes_of,
    needed_mode, on_foot, pressed_again,
)
from src.utils.i18n import tr
from src.utils.sco_scale import scaled_css

logger = logging.getLogger(__name__)

# Any press of a mouse button. Qt has another name for the second of two quick ones.
CLICKS = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
# How long the ship gets to follow a press before the tab says the game refused.
CHANGE_WAIT_S = 4.0
# And the rest of a press (``game_controls.AND_THEN``): a ship that is only starting takes
# its time, and is asked again meanwhile (``GameTelemetryWorker.REST_AGAIN_S``).
REST_WAIT_S = 7.0
# The game takes the same action again only after 200 ms, so a second press
# before that is the first one, twice.
REPEAT_S = 0.2
# And a double click on one with the same action for both ways (``TOGGLED``) is one press:
# asked for again (``game_controls.read_answer``) it would go back a moment later.
TOGGLED_S = 0.3
# The controls of the ship's power.
POWER = ("power", *POWER_READINGS)
# From when on a frame says whether the ship followed (``_Wait.counts_from``).
ANY_FRAME, NONE_YET = float("-inf"), float("inf")
# How long the line under the controls stays.
NOTE_MS = 6000
# The most buttons side by side in a block of them, the gap between them, and
# the room a name needs over its usual width where it goes bold once it is lit.
TILE_COLUMNS = 4
TILE_GAP = 4
BOLD_ROOM = 8
# The least room a control's choices take beside its name.
CHOICES_WIDTH = 170

# The controls in rows: above the operator modes, under them, and in salvage.
FLIGHT_ROWS = ("mode", "gear", "lights")
POWER_ROWS = ("power", "weapons", "engines", "shields")
SALVAGE_ROWS = ("salvage_gimbal", "salvage_spacing", "salvage_axis")

CAPTIONS = {
    "mode": "sco.controls_master_mode",
    "gear": "sco.readings_state_gear",
    "lights": "sco.controls_headlights",
    "power": "sco.controls_all_power",
    "weapons": "sco.telemetry_power_weapons",
    "engines": "sco.telemetry_power_engines",
    "shields": "sco.telemetry_shields",
    "salvage_focus": "sco.controls_salvage_focus",
    "salvage_modifier": "sco.controls_salvage_modifier",
    "salvage_gimbal": "sco.controls_salvage_gimbal",
    "salvage_spacing": "sco.controls_salvage_spacing",
    "salvage_axis": "sco.controls_salvage_axis",
}
# The master modes by the game's own short names, in every language.
MODE_NAMES = {"scm": "SCM", "nav": "NAV"}
# The choices whose name is the same on every control.
CHOICES = {"up": "sco.controls_up", "down": "sco.controls_down",
           "on": "sco.telemetry_on", "off": "sco.telemetry_off_state",
           "left": "sco.controls_left", "right": "sco.controls_right",
           "switch": "sco.controls_switch", "reset": "sco.controls_reset"}
SIGNS = {"less": "−", "more": "+"}
# The other controls' choices: the start of their names' keys.
NAMED = {"operator": "sco.telemetry_operator_", "mining": "sco.controls_mining_",
         "salvage_focus": "sco.controls_salvage_", "salvage_modifier": "sco.controls_salvage_",
         "foot": "sco.controls_foot_", "emote": "sco.emote_"}

# The style sheet's names: a choice in a row (the drawer's joined sub-tabs), a
# button in a block, and the line that says what stopped a press.
CHOICE_NAME = "scoSubTab"
TILE_NAME = "scoControlTile"
NOTE_NAME = "scoControlNote"
# What the line says while it is hidden: a line's height, which no text at all
# would not have.
NO_NOTE = "\u00a0"


def choice_name(control: str, choice: str) -> str:
    """What a control's choice is called."""
    if control == "mode":
        return MODE_NAMES[choice]
    if control == "mining_module":
        return tr("sco.controls_module", number=choice)
    if choice in SIGNS:
        return SIGNS[choice]
    return tr(CHOICES[choice] if choice in CHOICES else NAMED[control] + choice)


def controls_icon() -> QPainterPath:
    """Three sliders."""
    path = QPainterPath()
    for x, knob in ((5, 9), (12, 15), (19, 8)):
        path.moveTo(x, 4)
        path.lineTo(x, 20)
        path.moveTo(x - 2.5, knob)
        path.lineTo(x + 2.5, knob)
    return path


def controls_style(colors) -> str:
    """The controls' own look, on top of the drawer panel's sub-tabs."""
    # A maker theme's font is on every button, as it is on the sub-tabs.
    font = heading_css(colors) if getattr(colors, "heading_font", "") else ""
    lit = f"""
            background: {colors.accent}; color: {colors.background};
            border-color: {colors.accent};"""
    return f"""
        QPushButton#{CHOICE_NAME}, QPushButton#{TILE_NAME} {{ padding: 4px 4px; }}
        QPushButton#{CHOICE_NAME}[edge="only"], QPushButton#{TILE_NAME} {{ border-radius: 3px; }}
        QPushButton#{TILE_NAME} {{ {font} }}
        QPushButton#{TILE_NAME}:checked, QPushButton#{TILE_NAME}:checked:hover {{
            {lit} {heading_css(colors)}
        }}
        QPushButton#{TILE_NAME}:pressed, QPushButton#{CHOICE_NAME}:pressed {{ {lit} }}
        QLabel#{NOTE_NAME} {{
            color: {CAUTION_COLOR}; border: 1px solid {CAUTION_COLOR}; border-radius: 3px;
            padding: 5px 8px;
        }}
    """


class ControlButton(QPushButton):
    """A button that is lit when the tab says so. Qt's own flip on a click
    would show a press the tab did not take, and unlight what the ship is on."""

    def event(self, event) -> bool:
        """Qt has a greyed button keep a click to itself. This one leaves it to the
        tab, or the game would not get back the focus the click took from it."""
        if event.type() in CLICKS and not self.isEnabled():
            return False
        return super().event(event)

    def nextCheckState(self) -> None:  # noqa: N802 (Qt's name)
        pass

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        """A button held down is one press. Qt's own would say ``pressed``
        again each time the pointer slides off it and back on."""
        event.accept()


class TileLayout(QLayout):
    """A block of buttons, each as wide as the next, as many side by side as
    the longest name leaves room for. Drawn larger (``sco_scale``) it has the
    same columns, since the names grow with it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(TILE_GAP)

    def sort_by_name(self) -> None:
        self._items.sort(key=lambda item: item.widget().text().casefold())
        self.invalidate()

    def _shown(self) -> list:
        """Those that show: a mode the ship has no gear for leaves no gap."""
        return [item for item in self._items if not item.isEmpty()]

    def _tile(self) -> QSize:
        """The room a button takes, one that gets lit with its name in bold."""
        room = QSize()
        for item in self._shown():
            hint, button = item.sizeHint(), item.widget()
            if button.isCheckable():
                hint.setWidth(hint.width() + round(BOLD_ROOM * scale_of(button)))
            room = room.expandedTo(hint)
        return room

    def columns(self, width: int) -> int:
        """How many buttons go side by side in *width*."""
        gap = self.spacing()
        fitting = (width + gap) // max(1, self._tile().width() + gap)
        return max(1, min(TILE_COLUMNS, fitting))

    # -- what Qt asks a layout --------------------------------------------------

    def addItem(self, item) -> None:  # noqa: N802 (Qt's names from here on)
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        rows = -(-len(self._shown()) // self.columns(width))
        return rows * (self._tile().height() + self.spacing()) - self.spacing()

    def minimumSize(self) -> QSize:  # noqa: N802
        return self._tile()

    def sizeHint(self) -> QSize:  # noqa: N802
        return self._tile()

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        columns, gap, height = self.columns(rect.width()), self.spacing(), self._tile().height()
        # Shared out to the pixel, so that the last one ends where the rows do.
        edges = [rect.x() + round(n * (rect.width() + gap) / columns) for n in range(columns + 1)]
        for place, item in enumerate(self._shown()):
            row, column = divmod(place, columns)
            item.setGeometry(QRect(edges[column], rect.y() + row * (height + gap),
                                   edges[column + 1] - edges[column] - gap, height))


@dataclass
class _Wait:
    """A press the ship has not followed yet."""

    choice: str
    # When it went out, None while it is held back for the game's focus.
    since: Optional[float]
    answered: bool = False      # the game took it
    off: bool = False           # the game's option that takes controls is off
    # All power's, the controls that change with it, but for one pressed since (one that was
    # switched off since changes nothing about All Off).
    parts: tuple = ()
    # Until then a frame that has the ship on it can be from before both this press and one the
    # other way just before it. Only the power has such, and none counts before the game's answer.
    counts_from: float = ANY_FRAME
    # One that has it off it ends that, but for On, Off and On again: that can be from before
    # the first one.
    sure: bool = True


class ControlsSection(_TelemetrySection):
    """The game controls (see the module's docstring)."""

    TAB = "controls"

    # The player pressed a control: which one, and the choice (``ACTIONS``).
    control_pressed = pyqtSignal(str, str)
    # Something the tab shows changed, for a tablet that shows it too.
    changed = pyqtSignal()
    # The player clicked on the tab, on this PC.
    used = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gear.hide()                       # no readings to pick here
        self._states: dict[str, ControlState] = {}
        self._waiting: dict[str, _Wait] = {}
        # When each choice of POWER was last pressed, went out or was taken.
        self._power_at: dict[tuple, float] = {}
        self.by_tablet = False                  # a tablet's tap is being done now
        # The button of the last press that was sent, and when.
        self._last = ("", "", 0.0)
        # The operator mode the ship is in without one of ``OFF_AGAIN``, by its master
        # mode: in SCM Flight without guns, in NAV Flight with Quantum put away.
        self._at_rest: dict[str, str] = {}
        self._drawn: tuple = ()
        self._clock = time.monotonic
        self._captions: dict[str, QLabel] = {}
        self._buttons: dict[str, dict[str, QPushButton]] = {}
        self._by_name: list[TileLayout] = []
        self._on_foot = False

        # Each a block of its own (``Blocks``), which a wide window puts side by
        # side. ``fill`` says which of them show.
        self._ship_blocks, self._foot_blocks = [], []
        self._add_rows(self._part(self._ship_blocks), FLIGHT_ROWS)
        operator = self._part(self._ship_blocks)
        self._operator_heading = self.heading(operator)
        self._add_tiles(operator, "operator")
        # What the ship's mode brings with it, by the operator mode's name.
        self._mode_boxes, self._mode_headings = {}, {}
        for mode in ("mining", "salvage"):
            boxes = []
            layout = self._part(boxes)
            self._mode_boxes[mode] = boxes[0]
            self._mode_headings[mode] = self.heading(layout)
            if mode == "mining":
                self._add_tiles(layout, "mining")
                self._add_tiles(layout, "mining_module")
            else:
                for control in ("salvage_focus", "salvage_modifier"):
                    self._captions[control] = _secondary()
                    layout.addWidget(self._captions[control])
                    self._add_tiles(layout, control)
                self._add_rows(layout, SALVAGE_ROWS)
        power = self._part(self._ship_blocks)
        self._power_heading = self.heading(power)
        self._add_rows(power, POWER_ROWS)
        self._add_tiles(self._part(self._foot_blocks), "foot")
        emotes = self._part(self._foot_blocks)
        self._emotes_heading = self.heading(emotes)
        self._by_name.append(self._add_tiles(emotes, "emote"))

        self._note = _PlainLabel(NO_NOTE)
        self._note.setObjectName(NOTE_NAME)
        self._note.setWordWrap(True)
        policy = self._note.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self._note.setSizePolicy(policy)
        self._note.hide()
        # Under what scrolls, so that it shows wherever the tab stands.
        self.layout().addWidget(self._note)
        self._scroll.verticalScrollBar().installEventFilter(self)

        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(NOTE_MS)
        self._note_timer.timeout.connect(self._drop_note)
        # A feed that stands still settles nothing by itself.
        self._wait_timer = QTimer(self)
        self._wait_timer.setSingleShot(True)
        self._wait_timer.setInterval(round(CHANGE_WAIT_S * 1000) + 100)
        self._wait_timer.timeout.connect(self._give_up)
        self.retranslate_ui()

    # -- building -----------------------------------------------------------

    def strip(self) -> Strip:
        return Strip(self, Readings(self, self._message, self._gear, self._scroll, self._body,
                                    under=[self._note]))

    def _part(self, blocks: list) -> QLayout:
        """A new block, put in *blocks* too: the layout to fill."""
        box, layout = self.group(ruled=False, spacing=TILE_GAP + 2)
        blocks.append(box)
        return layout

    def _add_rows(self, layout, controls) -> None:
        """A row a control: its name, and its choices joined."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        set_ruled(grid)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(1, CHOICES_WIDTH)
        for row, control in enumerate(controls):
            caption = self._captions[control] = _secondary()
            caption.setWordWrap(True)
            grid.addWidget(caption, row, 0)
            line = QHBoxLayout()
            line.setSpacing(0)
            buttons = self._buttons[control] = {}
            for choice in ACTIONS[control]:
                button = buttons[choice] = self._button(control, choice, CHOICE_NAME)
                edge = "last" if len(buttons) > 1 else "first"
                button.setProperty("edge", edge if len(ACTIONS[control]) > 1 else "only")
                line.addWidget(button, 1)
            grid.addLayout(line, row, 1)
        layout.addLayout(grid)

    def _add_tiles(self, layout, control: str) -> TileLayout:
        """A block of buttons, one a choice."""
        tiles, buttons = TileLayout(), {}
        self._buttons[control] = buttons
        for choice in MODES if control == "operator" else ACTIONS[control]:
            buttons[choice] = self._button(control, choice, TILE_NAME)
            tiles.addWidget(buttons[choice])
        layout.addLayout(tiles)
        return tiles

    def _button(self, control: str, choice: str, name: str) -> QPushButton:
        button = ControlButton()
        button.setObjectName(name)
        button.setCheckable(control in STATED)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)               # #523
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # As it goes down, not once it is let go.
        button.pressed.connect(lambda c=control, v=choice: self.press(
            c, pressed_again(c, v) if button.isChecked() else v))
        button.pressed.connect(self._used)
        return button

    # -- a click on the tab -----------------------------------------------------

    def _used(self) -> None:
        if not self.by_tablet:
            self.used.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        """Beside the buttons, or on a greyed one."""
        self._used()
        super().mousePressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's name)
        if event.type() in CLICKS:
            self._used()                        # on the scroll bar
        return super().eventFilter(watched, event)

    def set_scale(self, scale: float) -> None:
        self.setStyleSheet(scaled_css(
            section_style(self._colors) + controls_style(self._colors), scale))

    def retranslate_ui(self) -> None:
        for control, key in CAPTIONS.items():
            self._captions[control].setText(tr(key))
        self._operator_heading.setText(tr("sco.controls_operator_mode"))
        self._power_heading.setText(tr("sco.telemetry_power"))
        self._emotes_heading.setText(tr("sco.controls_emotes"))
        for mode, heading in self._mode_headings.items():
            heading.setText(choice_name("operator", mode))
        for control, buttons in self._buttons.items():
            for choice, button in buttons.items():
                button.setText(choice_name(control, choice))
        for tiles in self._by_name:
            tiles.sort_by_name()
        super().retranslate_ui()

    # -- what the feed says ---------------------------------------------------

    def _now(self) -> tuple:
        """The ship and the player of the latest frame."""
        if self.snapshot is None:
            return None, None
        return self.snapshot.ship, self.snapshot.player

    def message_text(self) -> str:
        message = super().message_text()
        if not message and self._now() == (None, None):
            return tr("sco.telemetry_waiting_player")
        return message

    def all_hidden(self) -> bool:
        return False                            # there are no readings to hide

    def refresh(self) -> None:
        if self.message_text():
            self._forget()                      # no feed: nothing is on its way any more
        super().refresh()
        self._tell_of_a_change()

    def _forget(self) -> None:
        self._waiting.clear()
        self._states = {}
        self._at_rest = {}
        self._drop_note()

    def fill(self) -> None:
        ship, player = self._now()
        foot = on_foot(ship, player)
        if foot != self._on_foot:
            self._on_foot = foot
            self._forget()                      # got in or out: a line about the ship is old
        if not foot:
            self._states = {control: control_state(control, ship, player) for control in STATED}
            # One with guns goes by Flight on its way into SCM too, so Combat stays. And as
            # it changes over it can still be in a mode of the other one for a frame.
            mode, master = self._states["operator"].choice, self._states["mode"].choice
            if not needed_mode("operator", mode, master) and (
                    mode == "combat" or (mode in ("quantum", "flight")
                                         and self._at_rest.get(master) != "combat")):
                self._at_rest[master] = mode
            modes = modes_of(ship, mode)
            for choice, button in self._buttons["operator"].items():
                button.setVisible(choice in modes)
        for box in self._ship_blocks:
            box.setVisible(not foot)
        for box in self._foot_blocks:
            box.setVisible(foot)
        for mode, box in self._mode_boxes.items():
            box.setVisible(not foot and self._states["operator"].choice == mode)
        for control, wait in self._waiting.items():
            if wait.answered and wait.sure and not self._followed(control, wait):
                wait.counts_from = ANY_FRAME    # one that has it on it now is by this press
        self._settle()
        self._draw()

    def showing(self, control: str) -> str:
        """The choice a control shows: what was pressed until the ship
        follows, else how the ship stands."""
        wait = self._waiting.get(control)
        return wait.choice if wait is not None else self._states.get(control, NO_CONTROL).choice

    def there(self, control: str) -> bool:
        """Whether the ship has *control*, for one the feed has a reading for."""
        return self._states.get(control, NO_CONTROL).there

    def needs(self, control: str, choice: str) -> str:
        """The master mode *choice* needs first, "" when the ship is in it."""
        return needed_mode(control, choice, self.showing("mode"))

    def _settle(self) -> None:
        """Stop waiting for what the ship followed, and give up on a press
        nothing came of. One the ship is on already (All power) waits for the
        game's answer all the same, which may be no."""
        now = self._clock()
        for control, wait in list(self._waiting.items()):
            followed, there = self._followed(control, wait), self._stands_on(control, wait.choice)
            late = wait.since is not None and now - wait.since >= (
                REST_WAIT_S if there and not followed else CHANGE_WAIT_S)
            if late or followed and wait.answered and now >= wait.counts_from:
                del self._waiting[control]
                if not followed:
                    logger.info(f"Game controls: {control} {wait.choice}: the ship did not "
                                f"follow, {self._reading(control)}")
                    if wait.off or not (wait.answered
                                        and self._is_no_refusal(control, wait.choice)):
                        self._refused(control, wait.choice, wait.off)

    def _stands_on(self, control: str, choice: str) -> bool:
        return self._states.get(control, NO_CONTROL).choice == choice

    def _followed(self, control: str, wait: _Wait) -> bool:
        """Whether the ship is on it, All On with the engines that it asks for as well. No
        answer comes to All power that the game was not ready for and that a press on a part
        of it overtook: that one was done only where all of its other parts are there. They
        are what All Off goes by once a part was switched on, since the ship is on with one,
        but for the weapons where the game took it: it leaves them on in a ship that is off."""
        if (control, wait.choice) == ("power", "off") and wait.parts != POWER[1:]:
            return all(self._stands_on(part, "off") for part in wait.parts
                       if part != "weapons" or not wait.answered)
        rest = AND_THEN.get((control, wait.choice), ())
        parts = [part for part in wait.parts if part in rest or not wait.answered
                 and not self.needs(part, wait.choice)]
        return all(self._stands_on(each, wait.choice) for each in (control, *parts))

    def _is_no_refusal(self, control: str, choice: str) -> bool:
        """Whether the ship can well be off a *choice* that the game took: the player has
        changed the master mode since, or the ship is switched off, where nothing shows how the
        weapons are set (``sc_telemetry._power``)."""
        return bool(self.needs(control, choice)) or (
            (control, choice) == ("weapons", "on") and self._stands_on("power", "off"))

    def _reading(self, control: str) -> str:
        """How the feed has *control*, for the log of a press that nothing came of."""
        state, ship = self._states.get(control, NO_CONTROL), self._now()[0]
        flags = [f"{name} {is_on}" for one, *both in (ship.flags if ship is not None else ())
                 if one == control for name, is_on in zip(("enabled", "active"), both)]
        if control == "power" and ship is not None:
            flags = [f"{name} {'on' if is_on else 'off'}" for name, is_on in ship.power]
        return f"it reads {state.choice or 'nothing'}" + (f" ({', '.join(flags)})" if flags else "")

    def _give_up(self) -> None:
        self._settle()
        self._draw()
        if self._waiting:                       # one pressed after the timer started
            self._wait_timer.start()

    # -- a press --------------------------------------------------------------

    def press(self, control: str, choice: str) -> None:
        """The player pressed *choice* on *control*, here or on a tablet. ``OFF``
        is the operator mode that is lit, once more."""
        now, button = self._clock(), choice
        if control == "operator" and choice == OFF:
            button, master = self.showing(control), self.showing("mode")
            if button not in OFF_AGAIN:
                return                          # the ship is out of it already
            choice = self._at_rest.get(master) or ("quantum" if master == "nav" else "combat")
        last, its, since = *self._last[:2], now - self._last[2]
        if last == control and (since < TOGGLED_S if control in TOGGLED
                                else its == button and since < REPEAT_S):
            return                              # a double click
        if control in CIG_BUGS or control in STATED and not self.there(control):
            return
        needs = self.needs(control, choice)
        if needs:
            self._say(tr("sco.controls_needs_mode", master=MODE_NAMES[needs]))
            return
        if control in STATED:
            # On what the ship is on already there is nothing to do, but for its power:
            # All of it changes the others, and the feed may not have that yet.
            if (control not in POWER and control not in self._waiting
                    and self.showing(control) == choice):
                return
            if control in TOGGLED and control in self._waiting:
                return                          # it may do the opposite, by the moment
            for other, wait in list(self._waiting.items()):
                if control == "power" and other in POWER:
                    del self._waiting[other]    # this press is the newer one on that
                if not wait.choice == choice == "off":
                    wait.parts = tuple(part for part in wait.parts if part != control)
            self._waiting[control] = wait = _Wait(choice, now)
            if control in POWER:
                wait.parts = POWER[1:] if control == "power" else ()
                same = control, "power", *wait.parts
                if self._lately("off" if choice == "on" else "on", *same):
                    wait.counts_from, wait.sure = NONE_YET, not self._lately(choice, *same)
                self._power_at[control, choice] = now
            self._wait_timer.start()
        self._last = (control, button, now)
        self._drop_note()
        self._draw()
        self.control_pressed.emit(control, choice)

    def _lately(self, choice: str, *controls: str) -> bool:
        """Whether one of *controls* had a press on *choice* that may not be over yet."""
        return any(self._clock() - self._power_at.get((control, choice), ANY_FRAME) < CHANGE_WAIT_S
                   for control in controls)

    def hold_back(self, control: str) -> None:
        """The press on *control* waits until the game has its focus back."""
        if control in self._waiting:
            self._waiting[control].since = None

    def went_out(self, control: str) -> None:
        """Now it goes to the game: the time the ship gets starts here."""
        if control in self._waiting:
            wait = self._waiting[control]
            wait.since = self._power_at[control, wait.choice] = self._clock()
            self._wait_timer.start()

    def answered(self, control: str, choice: str, took: bool, off: bool) -> None:
        """What the game said to a press: whether it *took* it, and whether
        its Game Telemetry Actions option is *off*."""
        if control in STATED:
            wait = self._waiting.get(control)
            if wait is None or wait.choice != choice:
                return                          # pressed something else since
            if took:                            # the feed shows whether it did
                # The ship's time starts here, and what the game took before is as far.
                now = self._power_at[control, choice] = self._clock()
                wait.answered, wait.off, wait.since = True, off, now
                wait.counts_from = min(wait.counts_from, now + FRAME_LATE_S)
                self._wait_timer.start()
                self._settle()
                self._draw()
                return
            del self._waiting[control]
            if control not in POWER and not off and self._stands_on(control, choice):
                self._draw()
                return                          # it did, and only its answer got lost
        elif took:
            return
        self._refused(control, choice, off)
        self._draw()

    def _refused(self, control: str, choice: str, off: bool) -> None:
        """Nothing came of a press on *choice*: say so, and why where that is known."""
        master = self.showing("mode")
        rests = ["quantum" if master == "nav" else "combat", "flight"]
        if control == "operator" and choice in rests and not off:
            rests.remove(choice)
            # A ship without guns has no Combat, and one with them does not stay in
            # Flight: the next press on the mode it is in asks for the other one.
            self._at_rest[master] = rests[0]
        ship, mode = self._now()[0], MODE_OF.get(control)
        if off:
            self._say(tr("sco.controls_actions_off"))
        elif control in IN_FLIGHT and ship is not None and ship.landed:
            self._say(tr("sco.controls_landed"))
        elif mode and mode != self.showing("operator"):
            self._say(tr("sco.controls_needs_mode", master=choice_name("operator", mode)))
        else:
            self._say(tr("sco.controls_refused"))

    def _say(self, text: str) -> None:
        """Say *text* under the controls for a while."""
        self._note.setText(text)
        self._note.show()
        self._note_timer.start()
        self._tell_of_a_change()

    def _drop_note(self) -> None:
        self._note_timer.stop()
        self._note.hide()
        self._note.setText(NO_NOTE)             # a long one's room goes with it
        self._tell_of_a_change()

    def close_note(self) -> None:
        """The player clicked the line away, on a page or a tablet that has it over its
        keys."""
        self._drop_note()

    @property
    def note(self) -> str:
        """The line under the controls while it shows, else ""."""
        return "" if self._note.isHidden() else self._note.text()

    # -- drawing --------------------------------------------------------------

    def _draw(self) -> None:
        """Light each control's choice."""
        for control in STATED:
            there, showing = self.there(control), self.showing(control)
            for choice, button in self._buttons.get(control, {}).items():
                button.setEnabled(there)
                button.setChecked(choice == showing)
        self._tell_of_a_change()

    def _tell_of_a_change(self) -> None:
        """Say so when the tab shows something else than last time."""
        drawn = (self.message, self.note, self._on_foot,
                 # Whose controls show, which a press on a mode does not change yet.
                 self._states.get("operator", NO_CONTROL).choice,
                 *(None if state is None else (state.there, self.showing(control))
                   for control, state in ((c, self._states.get(c)) for c in STATED)))
        if drawn != self._drawn:
            self._drawn = drawn
            self.changed.emit()

    @property
    def face(self) -> Optional[str]:
        """"ship" or "foot", None while a message shows instead."""
        if self.message:
            return None
        return "foot" if self._on_foot else "ship"
