"""The cockpit (4.1.0): a page for each thing a player does, its instruments and
its controls together. The ship, flying, landed, in a fight or on a quantum jump,
mining, salvage, and on foot.

A page is made once, here, and drawn twice: on a tablet (``sco_tablet``,
``assets/tablet/cockpit.js``) and, with **Enable tablet tabs on overlay** on, as a
tab of the overlay drawer (``sco_cockpit_page``). ``Cockpit.page`` makes it of the
drawer's latest telemetry frame as a tree of plain parts, every text in the app's
language:

* A page is lines of panels, each as wide as its part of the line. What has
  nothing to show is left out and the rest takes its room: a height in space, a
  control the ship has not, a reading the player hid with the gear on the drawer's
  Ship or Player tab, or every control while whoever looks may not use them.
* A panel holds readings, worded as the drawer's Ship and Player tabs word them,
  and keys: the game controls, as the drawer's Controls tab (``sco_controls``)
  has them. There is one ship, so all of them stand the same wherever they show.

``Doing`` says what the player does, for Auto switch.
"""
from __future__ import annotations

import time
from functools import lru_cache
from typing import Callable, NamedTuple, Optional

from PyQt6.QtGui import QImageReader

from src.gui.sco_controls import CHOICES, MODE_NAMES, SIGNS, choice_name
from src.gui.sco_telemetry import (
    CAUTION_LEVEL, WARNING_LEVEL, distance_text, duration_text, number, percent, vital_label,
)
from src.utils.game_controls import ACTIONS, CIG_BUGS, modes_of, on_foot, pressed_again
from src.utils.i18n import tr
from src.utils.sc_telemetry import (
    LIGHT_MAJOR, LIGHT_MINOR, LIGHT_NOMINAL, LIGHT_OFF, PlayerState, ShipState, TelemetrySnapshot,
    gun_name,
)
from src.utils.resource_path import get_resource_path
from src.utils.sco_themes import LOGOS_DIR, maker_for_vehicle
from src.utils.ship_top_views import top_view_path

# The pages, in the order of their tabs. All but FOOT are about the ship.
FOOT = "foot"
PAGES = ("flight", "mining", "salvage", FOOT)
# The page a press on an operator mode opens, with Auto switch on.
PAGE_OF_MODE = {"combat": "flight", "scanning": "mining", "quantum": "flight", "mining": "mining",
                "salvage": "salvage", "refuel": "flight"}
# How the quantum drive reads beside where it is going.
DRIVE = {"off": "sco.telemetry_off_state", "idle": "sco.cockpit_idle",
         "aligning": "sco.cockpit_aligning", "traveling": "sco.cockpit_traveling",
         "cooldown": "sco.cockpit_cooldown"}
# The controls that are a reading of the drawer's Ship or Player tab too: where
# nobody may press them they are only that, and one the player hid there with the
# gear is hidden here as well.
READ_AS = {"mode": ("ship", "header", "mode"), "operator": ("player", "header", "mode"),
           "gear": ("ship", "state", "gear"), "lights": ("ship", "state", "lights"),
           "doors": ("ship", "state", "doors"), "locks": ("ship", "state", "doors"),
           "weapons": ("ship", "power", "weapons"), "engines": ("ship", "power", "engines"),
           "shields": ("ship", "power", "shield_generators")}
# The flight assists, and what a pilot switches about how they fire.
ASSISTS = ("gsafe", "esp", "gravity", "proximity")
FIRE = ("gimbals", "staggered", "precision", "fade", "lag", "single")
# From this height on it reads in kilometres.
KM_FROM = 10_000.0
# What a player does who is shot at (``Doing``), and for how long after the last hit.
FIGHT, FIGHT_S = "fight", 20.0


class Scan(NamedTuple):
    """A result of the scan decoder: the number read, what it stands for, and
    for a mineral whether the player looks for it and where it is found."""

    value: int
    lines: tuple                # one for each thing the number can stand for
    watched: bool = False
    places: tuple = ()


# -- the parts a page is made of -------------------------------------------------
# Each is None when it has nothing to show, and whatever it was for leaves it out.

def _some(parts) -> list:
    return [part for part in parts if part]


def _letters(text: str) -> float:
    """How many letters wide *text* is, as cockpit.js counts them: a Cyrillic one is wider, and
    one of Chinese, Japanese or Korean takes two."""
    return sum(2 if letter >= "\u1100" else 1.15 if "\u0400" <= letter <= "\u04ff" else 1
               for letter in text)


def _breadth(*names: str, wide: str = "") -> float:
    """How wide a panel of controls is to be beside others, in letters: two of those *names*
    side by side with the longest word whole, or a *wide* one by itself with its icon. German
    has a word of twenty where English has twelve, and in panels all alike each control was in
    a row of its own."""
    longest = max(8, *map(_letters, " ".join(names).split()))
    return max([2 * longest, *(_letters(word) + 4 for word in wide.split())]) + 6


def _has(value) -> bool:
    return value is not None and value != ""


def fact(name: str, text, look: str = "") -> Optional[dict]:
    """A reading beside its name. *look*: "ok" or "bad"."""
    return {"t": "fact", "name": name, "text": text, "look": look} if _has(text) else None


def gauge(name: str, level: Optional[list]) -> Optional[dict]:
    """A level (``_level``) as a bar beside its name."""
    return {"t": "gauge", "name": name, "level": level[0], "text": level[1],
            "look": level[2]} if level else None


def figure(text, unit: str, name: str) -> Optional[dict]:
    """A big figure over what it is."""
    return {"t": "figure", "text": text, "unit": unit, "name": name} if _has(text) else None


def words(text: Optional[str], look: str = "hint") -> Optional[dict]:
    """A line of text by itself: a "hint", "plain", or a "mid" sized one."""
    return {"t": "words", "text": text, "look": look} if text else None


def stack(*parts) -> Optional[dict]:
    """Readings one under another."""
    return {"t": "stack", "kids": _some(parts)} if _some(parts) else None


def beside(*parts) -> Optional[dict]:
    """Two parts beside each other where both have room, else one under the other."""
    parts = _some(parts)
    return {"t": "beside", "kids": parts} if len(parts) > 1 else parts[0] if parts else None


def lamps(lit, across: int = 0) -> Optional[dict]:
    """Small lights with a word each, ``(word, state)``, at most *across* to a
    row (0: as many as go). A state is one of the ship's warning lights'."""
    lit = [list(lamp) for lamp in lit]
    return {"t": "lamps", "lamps": lit, "across": min(across, len(lit))} if lit else None


def panel(wide, title: str, parts, half: bool = False, late: bool = False,
          aside: str = "", row=None) -> Optional[dict]:
    """A panel as *wide* as that is of all that its line has (a list for one in the place
    of several, with the gaps between them). Upright it takes a line of its own,
    and two *half* ones share one. In the drawer and on a phone, where all of them are
    under each other, the *late* ones come after the rest. *row* is how wide it is in the
    one row the drawer has in landscape (``in_a_row``), None for one that goes under it."""
    parts = _some(parts)
    return {"wide": wide, "title": title, "aside": aside, "half": half, "late": late,
            "row": row, "kids": parts} if parts else None


def line(grows: float, *panels, shares: bool = False, first: int = 2) -> Optional[dict]:
    """Panels beside each other. *grows* is the line's part of the height that is
    left, 0 for one that only takes its own. For one that *shares* it is its part of all
    that those have, so that nothing moves as there is less or more on one of them. In a window
    too narrow for all of them the *first* ones go over the others (``sco_cockpit_page``)."""
    return {"grows": grows, "shares": shares, "first": first,
            "panels": _some(panels)} if _some(panels) else None


# A panel of so many readings has them in two columns in a row. And how wide what a ship
# fires with is there, the same as the quantum drive in its place.
TWO_COLUMNS_FROM, GUNS_IN_ROW = 6, 7.4
# What a small light has round its name, in letters.
LAMP_LETTERS = 4


def _holds(one: Optional[dict], other: dict) -> None:
    """In that row *one* has what is on *other* under its own: there is room for it, and a
    panel more would take width from all of them."""
    if one:
        one["holds"], other["row"] = other, 0


def in_a_row(lines: list) -> list:
    """A page's *lines* for the drawer in landscape, which is wide and low (5.0.0, #858): all
    the panels with a place in the ``row`` beside each other, the small lights on one line
    under them, and under that the controls. Those of a line that gave others to the row go
    beside each other, and the one that is there by turns is the last of all, so that nothing
    else moves as it comes and goes."""
    row, warnings, lights, left, under, last = [], [], [], [], [], []
    for each in lines:
        turns = next((one["instead"] for one in each["panels"] if "instead" in one), None)
        rest = []
        for one in each["panels"]:
            if one["row"] is not None:
                low = _low(one, turns)
                if low:
                    row.append(low)
            elif all(kid["t"] == "lamps" for kid in one["kids"]):
                # Each light has its name on it, so they need no title. The ship's warning
                # lights, which alone have a number to a line, stay apart from what is on or off.
                for kid in one["kids"]:
                    (warnings if kid["across"] else lights).extend(kid["lamps"])
            elif "instead" in one:
                last.append({key: value for key, value in one.items() if key != "instead"})
            else:
                rest.append(one)
        if len(rest) == len(each["panels"]):
            under.append(each)
        else:
            left += rest
    # As wide as their names ask for: a warning light's has four letters.
    small = [panel(sum(LAMP_LETTERS + _letters(name) for name, _state in some), "", [lamps(some)])
             for some in (warnings, lights) if some]
    return _some([line(1.2, *row, first=0), line(0, *small, first=0), line(0, *left, first=0),
                  *under, line(0, *last)])


def _low(one: dict, turns: Optional[list] = None) -> Optional[dict]:
    """A panel as it is in that row, where height is what there is least of, with those that
    have its place by *turns*. None for one that another holds."""
    if not one["row"]:
        return None
    kids, aside = one["kids"], one["aside"]
    if len(kids) > 1 and kids[-1]["t"] == "words" and one["title"] and not aside:
        kids, aside = kids[:-1], kids[-1]["text"]           # beside the title
    if [kid["t"] for kid in kids] == ["rose", "stack"]:
        kids = [beside(*kids)]
    elif (len(kids) == 1 and kids[0]["t"] == "stack" and len(kids[0]["kids"]) >= TWO_COLUMNS_FROM
          and all(kid["t"] == "fact" for kid in kids[0]["kids"])):
        facts = kids[0]["kids"]
        half = (len(facts) + 1) // 2
        kids = [beside(stack(*facts[:half]), stack(*facts[half:]))]
    if "holds" in one:
        kids = [*kids, *one["holds"]["kids"]]
    low = {**one, "wide": one["row"], "kids": kids, "aside": aside}
    for key in ("holds", "instead"):
        low.pop(key, None)
    turns = _some([_low(other) for other in turns or () if other["row"] is not None])
    if turns:
        low["instead"] = turns
    return low


def _level(level: Optional[float], judged: bool = True) -> Optional[list]:
    """A level for a bar: how full it is, its text, and "warn" or "bad" for a
    low one that is *judged* by it, with the drawer's own limits."""
    if level is None:
        return None
    low = judged and level < CAUTION_LEVEL
    return [round(level, 3), percent(level),
            ("bad" if level < WARNING_LEVEL else "warn") if low else ""]


def height_text(metres: Optional[float]) -> tuple:
    """A height as its figure and its unit, for a big one, or two Nones."""
    if metres is None:
        return None, None
    if abs(metres) < KM_FROM:
        return number(metres), "m"
    return number(metres / 1000, 1), "km"


# -- the pages --------------------------------------------------------------------

class Cockpit:
    """The pages as the drawer's telemetry sections and its Controls tab stand
    now. *presses* says whether whoever looks may use the game controls: if not,
    the ones with a reading show as lamps. *url* gives the address of one of the
    app's pictures (its folder and its path) to who draws the pages."""

    def __init__(self, drawer, presses: bool, url: Callable[[str, object], str]):
        self._drawer, self._desk = drawer, drawer.controls
        self._presses, self._url, self._turns = presses, url, False
        # Why there is nothing to show on the pages about the ship, and on the
        # one about the player. Each goes with the frame of its own tab: while a
        # new one is handed round, the one may have it and the other not yet.
        self._ship_says = drawer.ship.message_text()
        self._foot_says = drawer.player.message_text()
        ship, player = (tab.snapshot or TelemetrySnapshot()
                        for tab in (drawer.ship, drawer.player))
        self._game_time_ms = player.game_time_ms
        self.ship: Optional[ShipState] = None if self._ship_says else ship.ship
        self.player: Optional[PlayerState] = None if self._foot_says else player.player

    def page(self, name: str, turns: bool = False) -> dict:
        """The page *name*: its lines, or what it says instead. With *turns* a panel has with
        it those that have its place by turns, for who leaves the room that either needs, and
        how it is in the landscape drawer's one row (``in_a_row``). A tablet has neither."""
        self._turns = turns
        says = self._foot_says if name == FOOT else self._ship_says
        if says:
            return {"says": says}
        lines = _some(getattr(self, f"_{name}")())
        if not turns:
            for one in (one for each in lines for one in each["panels"]):
                for key in ("row", "holds"):
                    one.pop(key, None)
        return {"lines": lines}

    @property
    def note(self) -> str:
        """What stopped the last press, for a while."""
        return self._desk.note if self._presses else ""

    def strip(self, name: str) -> dict:
        """What is over the page *name*: the ship with its modes, or on foot the
        place."""
        if name == FOOT:
            title, modes = self._place(), []
        elif self.ship is None:
            title, modes = None, []
        else:
            title = self._ship_title()
            modes = [self._joined("mode", MODE_NAMES), self._joined("operator", {
                choice: choice_name("operator", choice)
                for choice in modes_of(self.ship, self._desk.showing("operator"))})]
            modes = [keys for keys in modes if "on" in keys[0]]        # those the ship has
        if self._presses:
            modes = [{"t": "joined", "keys": keys} for keys in modes]
        else:
            modes = _some([lamps((key["name"], LIGHT_NOMINAL) for keys in modes for key in keys
                                 if key["on"] and self._shown(key["control"]))])
        return {"title": title, "modes": modes}

    # -- controls --

    def _not_hidden(self, control: str) -> bool:
        """Whether *control* is no reading that the player hid."""
        if self._presses or control not in READ_AS:
            return True
        tab, *reading = READ_AS[control]
        return getattr(self._drawer, tab).picked(*reading)

    def _shown(self, control: str) -> bool:
        """Whether it is one the ship has, too."""
        return self._desk.there(control) and self._not_hidden(control)

    def _flip(self, control: str, name: str, icon: str, wide: bool = False) -> Optional[dict]:
        """A control that is on one of two things, lit on the second: a press
        switches it over. One of ``CIG_BUGS`` is "disabled", and says so "under" its name."""
        if not self._shown(control):
            return None
        ends = list(ACTIONS[control])
        key = {"control": control, "ends": ends, "on": self._desk.showing(control) == ends[1],
               "name": name, "icon": icon, "wide": wide}
        if control in CIG_BUGS:
            key |= {"disabled": True, "under": tr("sco.cockpit_cig_bug")}
        return key

    def _flips(self, names: tuple) -> Optional[dict]:
        """A block of those."""
        return self._keys(*(self._flip(name, tr(f"sco.cockpit_{name}"), name) for name in names))

    def _once(self, control: str, choice: str, name: str, icon: str = "",
              wide: bool = False) -> Optional[dict]:
        """One that only does something: the game says nothing back about it."""
        return {"control": control, "choice": choice, "name": name, "icon": icon,
                "wide": wide} if self._presses else None

    def _joined(self, control: str, names: dict) -> list:
        """A control's choices side by side, the one it is on lit where the game
        says. "asks" is one that only says which master mode it needs, and "again"
        what a press asks for on one that is lit, where that is something else."""
        keys = []
        for choice, name in names.items():
            key = {"control": control, "choice": choice, "name": name}
            if self._desk.there(control):
                key["on"] = self._desk.showing(control) == choice
                key["asks"] = bool(self._desk.needs(control, choice))
            if control == "operator":
                key["opens"] = PAGE_OF_MODE[choice]
            if pressed_again(control, choice) != choice:
                key["again"] = pressed_again(control, choice)
            keys.append(key)
        return keys

    def _keys(self, *keys) -> Optional[dict]:
        """A block of controls, or lamps where nobody may press them."""
        keys = _some(keys)
        if not self._presses:
            return lamps((key["name"], LIGHT_NOMINAL if key.get("on") else LIGHT_OFF)
                         for key in keys)
        return {"t": "keys", "keys": keys} if keys else None

    def _row(self, name: str, control: str, *choices: str) -> Optional[dict]:
        """A control's choices beside its name."""
        if not self._presses:
            return None
        return {"t": "row", "name": name, "keys": self._joined(control, {
            choice: SIGNS.get(choice) or tr(CHOICES[choice]) for choice in choices})}

    # -- what several pages have --

    def _shields(self, top: bool = True) -> Optional[dict]:
        """The shield faces round the ship from above, or with no *top* view
        round their total. A face has a level (``_level``) and the middle of its
        arc, in degrees clockwise from the bow: four are front, back, left and
        right."""
        picked, faces = self._drawer.ship.picked, self.ship.shield_faces
        if not faces or not picked("shields", "faces"):
            return None
        angles = ((0, 180, 270, 90) if len(faces) == 4
                  else [n * 360 / len(faces) for n in range(len(faces))])
        view = top_view_path(self.ship.class_name) if top else None
        return {"t": "rose", "name": tr("sco.telemetry_shields"),
                "faces": [[*_level(face), angle] for face, angle in zip(faces, angles)],
                "top": self._url("ship_tops", view) if view is not None else "",
                "total": self._total_shields() or ""}

    def _total_shields(self) -> Optional[str]:
        picked = self._drawer.ship.picked("shields", "total")
        return percent(self.ship.shields) if picked and self.ship.shields is not None else None

    def _shields_gauge(self) -> Optional[dict]:
        total = self.ship.shields if self._total_shields() else None
        return gauge(tr("sco.telemetry_shields"), _level(total))

    def _ship_level(self, name: str) -> Optional[list]:
        """The hull, a fuel or the boost."""
        if not self._drawer.ship.picked("levels", name):
            return None
        return _level(getattr(self.ship, name))

    def _ship_gauge(self, name: str) -> Optional[dict]:
        return gauge(tr(f"sco.telemetry_level_{name}"), self._ship_level(name))

    def _speed(self) -> Optional[str]:
        return number(self.ship.speed) if self._drawer.ship.picked("speed", "speed") else None

    def _g_force(self) -> Optional[dict]:
        if self.ship.g_force is None or not self._drawer.ship.picked("speed", "g_force"):
            return None
        return fact(tr("sco.readings_g_force"), number(self.ship.g_force, 1, "G"))

    def _state(self) -> Optional[dict]:
        landed = self.ship.landed
        if landed is None or not self._drawer.ship.picked("state", "landed"):
            return None
        return fact(tr("sco.telemetry_ship_state"),
                    tr("sco.telemetry_landed" if landed else "sco.telemetry_flying"))

    def _decoys(self) -> str:
        """``24 decoys, 8 noise``."""
        return ", ".join(tr(f"sco.telemetry_{name}", count=getattr(self.ship, name))
                         for name in ("decoys", "noise") if getattr(self.ship, name) is not None
                         and self._drawer.ship.picked("state", name))

    def _heading(self) -> Optional[dict]:
        heading = self.ship.heading
        return None if heading is None else {"t": "tape", "at": round(heading, 1)}

    def _lights(self) -> Optional[dict]:
        """The warning lights."""
        return lamps(self.ship.lights, 10) if self._drawer.ship.picked("lights") else None

    def _power(self) -> Optional[dict]:
        rows = []
        for control, key in (("power", "sco.controls_all_power"),
                             ("weapons", "sco.telemetry_power_weapons"),
                             ("engines", "sco.telemetry_power_engines"),
                             ("shields", "sco.telemetry_shields")):
            if not self._shown(control):
                continue
            on = self._desk.showing(control) == "on"
            rows.append(self._row(tr(key), control, "off", "on")
                        or fact(tr(key), tr(CHOICES["on" if on else "off"]), "ok" if on else ""))
        return stack(*rows)

    def _headlights(self) -> Optional[dict]:
        return self._flip("lights", tr("sco.controls_headlights"), "lights")

    def _ping(self) -> Optional[dict]:
        return self._once("ship", "ping", tr("sco.cockpit_ping"), "ping")

    def _ship_title(self) -> Optional[dict]:
        if not self._drawer.ship.picked("header", "name"):
            return None
        text, maker = self.ship.name or self.ship.class_name, maker_for_vehicle(
            self.ship.class_name)
        if maker is None:
            return {"text": text, "small": self.ship.manufacturer, "logo": "", "white": False}
        return {"text": text, "small": maker.short, "white": maker.white_logo,
                "logo": self._url("sco_logos", maker.logo_file),
                "size": _logo_size(maker.logo_file)}

    def _place(self) -> Optional[dict]:
        if self.player is None or not self._drawer.player.picked("where", "where"):
            return None
        place = self.player.location
        return {"text": place[-1], "small": ", ".join(reversed(place[:-1])), "logo": "",
                "white": False} if place else None

    @staticmethod
    def _instruments(left, middle, right) -> Optional[dict]:
        """Three columns of readings, the ship in the middle one."""
        sides = [_some(left), _some(middle), _some(right)]
        return {"t": "instruments", "sides": sides} if any(sides) else None

    def _zone(self) -> list:
        """Whose zone the ship is in, whether they may shoot there, and what its law has on
        the player."""
        player, facts = self.player, []
        if player is not None and self._drawer.player.picked("where", "zone"):
            facts = [fact(tr("sco.telemetry_zone"), player.jurisdiction),
                     None if player.armistice is None
                     else fact(tr("sco.telemetry_armistice"), self._yes(player.armistice))]
        return [*facts, self._crime()]

    def _drive(self) -> Optional[dict]:
        """The quantum drive: where it goes and the way left, and how far it is with that, over
        the control that starts it."""
        ship, picked = self.ship, self._drawer.ship.picked
        engage = self._keys(self._once("ship", "engage", tr("sco.cockpit_engage"), "engage"))
        if not picked("quantum"):
            return engage
        state = tr(DRIVE[ship.quantum_state]) if ship.quantum_state in DRIVE else ""
        to = ship.quantum_destination
        return beside(stack(
            {"t": "jump", "to": to or state, "state": state if to else ""} if to or state else None,
            fact(tr("sco.telemetry_quantum_distance"), distance_text(ship.quantum_distance_m)
                 if ship.quantum_distance_m is not None and picked("quantum", "distance")
                 else None),
            fact(tr("sco.telemetry_quantum_arrives"), duration_text(ship.quantum_eta_s)
                 if ship.quantum_state == "traveling" and picked("quantum", "arrives") else None)),
            stack(*(gauge(tr(f"sco.telemetry_quantum_{name}"),
                          _level(getattr(ship, f"quantum_{name}"), False))
                    for name in ("spool", "calibration") if picked("quantum", name)), engage))

    @staticmethod
    def _yes(yes: bool) -> str:
        return tr("sco.telemetry_applied_yes" if yes else "sco.telemetry_applied_no")

    # -- each page --

    def _flight(self) -> list:
        """All of the ship's own. It fires in SCM and jumps in NAV, so what is for either shares
        one place: the game goes on sending the guns in NAV, where they do nothing."""
        ship = self.ship
        height, unit = height_text(ship.altitude_m)
        ground, ground_unit = height_text(ship.ground_m)
        if height is not None:
            right = [figure(height, unit, tr("sco.cockpit_altitude")),
                     fact(tr("sco.cockpit_ground"), ground and f"{ground} {ground_unit}"),
                     fact(tr("sco.cockpit_vertical"), None if ship.vertical_speed is None
                          else number(ship.vertical_speed, 1, "m/s")), self._state()]
        else:
            # At a station the game has only how far down the ground is: an altitude, a climb and
            # a heading are a planet's. In space there is no ground either.
            right = [figure(ground, ground_unit, tr("sco.cockpit_ground"))
                     or figure(self._total_shields(), "", tr("sco.telemetry_shields")),
                     self._state()]
        # In space the shields' total is the figure on the right.
        shields = self._shields_gauge() if _has(height) or _has(ground) else None
        left = [figure(self._speed(), "m/s", tr("sco.readings_speed")), self._g_force(),
                self._ship_gauge("boost"), shields,
                *(self._ship_gauge(name) for name in ("hull", "hydrogen_fuel", "quantum_fuel"))]
        limiter = self._flip("limiter", tr("sco.cockpit_limiter"), "limit", wide=True)
        limits = limiter and self._keys(
            limiter, self._once("limit", "less", tr("sco.cockpit_lower"), "less"),
            self._once("limit", "more", tr("sco.cockpit_higher"), "more"))
        others = [
            panel(_breadth(*(tr(f"sco.cockpit_{name}") for name in ASSISTS)),
                  tr("sco.cockpit_assists"), [self._flips(ASSISTS)], half=True, late=True),
            panel(_breadth(tr("sco.cockpit_lower"), tr("sco.cockpit_higher"),
                           wide=tr("sco.cockpit_limiter")),
                  tr("sco.cockpit_speed_limiter"), [limits], half=True, late=True)]
        return [
            line(1.2, panel(8, "", [self._instruments(
                left, [self._heading(), self._shields()], [*right, *self._zone()])], row=10),
                panel(4, tr("sco.telemetry_power"), [self._power()], half=True, late=True,
                      row=3.4 if self._presses else 2),
                shares=True),
            line(0, panel(12, "", [self._lights()])),
            # What a pilot needs as they land and take off first.
            line(0, panel(12, "", [self._keys(
                self._flip("gear", tr("sco.readings_state_gear"), "gear"),
                self._flip("doors", tr("sco.cockpit_doors_open"), "door"),
                self._once("ship", "landing", tr("sco.cockpit_request_landing"), "call"),
                self._headlights(),
                self._flip("vtol", tr("sco.cockpit_vtol"), "vtol"),
                self._flip("wings", tr("sco.cockpit_wings"), "wings"),
                self._once("ship", "dock", tr("sco.cockpit_dock"), "dock"),
                self._flip("decoupled", tr("sco.cockpit_decoupled"), "decoupled"),
                self._flip("cruise", tr("sco.cockpit_cruise"), "cruise"), self._ping(),
                self._once("ship", "hail", tr("sco.cockpit_hail"), "hail"),
                self._flip("night", tr("sco.cockpit_night"), "eye"),
                self._once("ship", "ports", tr("sco.cockpit_ports"), "port"),
                self._once("foot", "starmap", choice_name("foot", "starmap"), "starmap"),
                self._flip("locks", tr("sco.telemetry_doors_locked"), "lock"))])),
            line(1, *others, *self._fight_or_drive(), shares=True, first=len(_some(others)))]

    def _fight_or_drive(self) -> list:
        """What a ship fires with, or the quantum drive in NAV and in one that has nothing to
        fire: all in one place, so that what is beside it stays where it is."""
        guns, fire = self._guns(), _breadth(*(tr(f"sco.cockpit_{name}") for name in FIRE))
        place = [fire, guns["wide"] if guns else 40]
        # In the landscape drawer its lights go under the guns, and its keys under all.
        fight = _some([panel(fire, tr("sco.cockpit_fire"), [self._flips(FIRE)], half=True,
                             row=None if self._presses and guns else GUNS_IN_ROW), guns])
        if len(fight) == 1:
            fight[0]["wide"] = place
        elif fight and not self._presses:
            _holds(guns, fight[0])
        drive = _some([panel(place, tr("sco.telemetry_quantum_drive"),
                             [self._drive(), words(self._decoys())], half=True,
                             row=GUNS_IN_ROW)])
        shown, other = ((drive, fight) if self.ship.master_mode == "nav" or not fight
                        else (fight, drive))
        if self._turns and shown:
            shown[0]["instead"] = other
        return shown

    def _guns(self) -> Optional[dict]:
        """The guns, those of a kind on one line: a light is on with all of them, and yellow
        with some."""
        kinds, group = {}, self.ship.gun_group
        for gun in self.ship.guns:
            kinds.setdefault(gun_name(gun.name), []).append(
                (gun.powered, gun.powered and gun.ready))
        if not kinds:
            return None
        names = tr("sco.telemetry_power"), tr("sco.cockpit_ready")
        rows = [{"t": "gun", "number": f"{len(several)}\u00d7", "name": kind, "lamps": [
            [name, LIGHT_NOMINAL if all(are) else LIGHT_MINOR if any(are) else LIGHT_OFF]
            for name, are in zip(names, zip(*several))]} for kind, several in kinds.items()]
        ready = [gun.powered and gun.ready for gun in self.ship.guns]
        return panel(min(max(map(len, kinds)), 24) + 2 * max(map(_letters, names)) + 12,
                     tr("sco.telemetry_power_weapons"), [*rows, words(", ".join(_some([
                         tr("sco.cockpit_gun_group", name=group) if group else "",
                         self._decoys()])))], half=True,
                     aside=tr("sco.cockpit_guns_ready", count=len(ready), ready=sum(ready)),
                     row=GUNS_IN_ROW)

    def _mining(self) -> list:
        return [
            line(1.2, panel(7, tr("sco.cockpit_last_scan"), [self._scan()], row=6),
                 panel(5, tr("sco.section_mining"), [self._keys(
                     self._once("mining", "modes", choice_name("mining", "modes"), "swap", True),
                     *(self._once("mining_module", choice, choice_name("mining_module", choice),
                                  "module") for choice in ACTIONS["mining_module"]))])),
            line(1, panel(5, tr("sco.telemetry_operator_scanning"), [self._keys(
                self._ping(), self._once("scan", "scan", tr("sco.cockpit_scan"), "scan"),
                self._once("scan", "narrower", tr("sco.cockpit_narrower"), "narrower"),
                self._once("scan", "wider", tr("sco.cockpit_wider"), "wider"))]),
                panel(3, tr("sco.telemetry_shields"), [self._shields(top=False)], half=True,
                      row=3),
                panel(4, tr("sco.telemetry_power"), [self._power()], half=True, row=3))]

    def _scan(self) -> Optional[dict]:
        """The scan decoder's last result, and the one before it. Nothing while
        it is switched off and read nothing before that."""
        scans = self._drawer.scans
        if not scans:
            return stack(words(tr("sco.cockpit_no_scan"))) if self._drawer.decodes_scans else None
        last = scans[-1]
        signature = tr("sco.cockpit_signature_target" if last.watched
                       else "sco.cockpit_signature", value=f"{last.value:,}")
        # In space the first of several is the answer, on the ground another one:
        # none of them is the page's headline.
        read = ([figure(last.lines[0], "", signature)] if len(last.lines) == 1
                else [*(words(line, "mid") for line in last.lines), words(signature, "hint")])
        return stack(
            *read, fact(tr("sco.cockpit_found"), ", ".join(last.places)),
            fact(tr("sco.cockpit_before"),
                 ", ".join(scans[-2].lines) if len(scans) > 1 else None))

    def _salvage(self) -> list:
        def each(control: str, icons: dict) -> Optional[dict]:
            return self._keys(*(self._once(control, choice, choice_name(control, choice), icon)
                                for choice, icon in icons.items()))

        return [
            line(1.15, panel(7, tr("sco.controls_salvage_focus"), [each(
                "salvage_focus", {"all": "heads", "left": "left", "right": "right",
                                  "fracture": "fracture", "disintegrate": "disintegrate"})],
                 row=4),
                 panel(5, tr("sco.telemetry_shields"), [
                     self._shields(), stack(self._shields_gauge(), self._ship_gauge("hull"))],
                       half=True, row=5.4)),
            line(1, panel(4, tr("sco.controls_salvage_modifier"), [each(
                "salvage_modifier", {"focused": "focus", "left": "left", "right": "right",
                                     "structural": "structural"})], half=True, row=3.6),
                 panel(4, tr("sco.cockpit_beams"), [stack(
                     self._row(tr("sco.controls_salvage_gimbal"), "salvage_gimbal",
                               "switch", "reset"),
                     self._row(tr("sco.controls_salvage_spacing"), "salvage_spacing",
                               "less", "more"),
                     self._row(tr("sco.controls_salvage_axis"), "salvage_axis", "switch"))],
                       half=True, row=3),
                 panel(4, tr("sco.telemetry_power"), [self._power()], half=True, row=3))]

    def _foot(self) -> list:
        player, picked = self.player, self._drawer.player.picked
        wallet = (f"{player.wallet:,} aUEC" if player.wallet is not None and picked("wallet")
                  else "")
        body = [fact(tr(f"sco.telemetry_{name}"), text) for name, text in (
            ("heart_rate", number(player.heart_rate, 0, "bpm")),
            ("body_temperature", number(player.body_temperature, 1, "°C")),
            ("gravity", number(player.gravity, 2, "G"))) if picked("body", name)]
        if player.breathable is not None and picked("outside", "air"):
            body.append(fact(tr("sco.telemetry_air"), tr(
                "sco.telemetry_breathable" if player.breathable
                else "sco.telemetry_not_breathable"), "ok" if player.breathable else "bad"))
        body += [fact(tr(key), text) for name, key, text in (
            ("temperature", "sco.telemetry_outside", number(player.outside_temperature, 0, "°C")),
            ("radiation", "sco.telemetry_radiation", number(player.radiation, 2)))
            if picked("outside", name)]
        emotes = sorted((choice_name("emote", name), name) for name in ACTIONS["emote"])
        # The keys take the height that is left, or without any the readings.
        return [
            line(0 if self._presses else 1, panel(5, tr("sco.telemetry_vitals"), [stack(*(
                gauge(vital_label(name), _level(level)) for name, level in player.vitals
                if picked("vitals", name)))], half=True, row=4),
                panel(3, tr("sco.telemetry_body"), [stack(
                    *body, self._crime(),
                    None if self._presses else fact(tr("sco.telemetry_wallet"), wallet))],
                    half=True, row=7),
                panel(4, tr("sco.telemetry_contract"), [self._contract()], row=5)),
            line(0, panel(12, "", [self._keys(*(
                self._once("foot", choice, choice_name("foot", choice), choice)
                for choice in ACTIONS["foot"]))])),
            line(1, panel(12, tr("sco.controls_emotes"), [self._keys(*(
                self._once("emote", name, text) for text, name in emotes))],
                aside=f"{tr('sco.telemetry_wallet')} {wallet}" if wallet else ""))]

    def _crime(self) -> Optional[dict]:
        player = self.player
        if (player is None or player.crime_stat is None
                or not self._drawer.player.picked("body", "crime_stat")):
            return None
        return fact(tr("sco.telemetry_crime_stat"), str(player.crime_stat),
                    "bad" if player.crime_stat else "ok")

    def _contract(self) -> Optional[dict]:
        contract, picked = self.player.contract, self._drawer.player.picked
        if contract is None or not picked("contract"):
            return None
        ends = done = None
        if contract.ends_at_ms and picked("contract", "ends"):
            now = self._game_time_ms or time.time() * 1000
            ends = duration_text((contract.ends_at_ms - now) / 1000)
        if contract.total and picked("contract", "done"):
            count = contract.done or 0
            done = [round(min(count / contract.total, 1), 3),
                    tr("sco.telemetry_contract_progress", done=count, total=contract.total), ""]
        return stack(
            words(contract.title, "mid"),
            words(contract.objective if picked("contract", "now") else "", "plain"),
            words(contract.giver if picked("contract", "from") else ""),
            gauge(tr("sco.telemetry_contract_done"), done),
            fact(tr("sco.telemetry_contract_ends"), ends))


@lru_cache(maxsize=None)
def _logo_size(name: str) -> list[int]:
    """How large a maker's logo is in its file. A browser that is told keeps room for
    it, and what is beside it does not move as it comes."""
    size = QImageReader(str(get_resource_path(f"{LOGOS_DIR}/{name}"))).size()
    return [size.width(), size.height()]


def page_for(doing: str) -> str:
    """The page that fits what the player does. (Also in taps.js.)"""
    return "flight" if doing == FIGHT else doing


class Doing:
    """What the player does: one of ``PAGES`` for the page that fits it, ``FIGHT``, or ""
    while the game does not say. A page follows only when this changes, so one
    the player picked stays until they do something else."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._fight_until: Optional[float] = None
        # What they do in their ship apart from being shot at. A fight that is over is
        # nothing new by itself, so whoever follows this compares it with that.
        self.apart = "flight"

    def now(self, ship: Optional[ShipState], player: Optional[PlayerState]) -> str:
        if player is None:
            return ""                   # no word from the game, and it may be back in a moment
        calm, now = self._apart_from_a_fight(ship, player), self._clock()
        if calm == FOOT:
            self._fight_until = None
        elif any(name == "HIT" and state in (LIGHT_MINOR, LIGHT_MAJOR)
                 for name, state in ship.lights):
            self._fight_until = now + FIGHT_S
        elif self._fight_until is not None and now >= self._fight_until:
            self._fight_until = None
        self.apart = calm if calm != FOOT else "flight"
        return calm if self._fight_until is None else FIGHT

    def _apart_from_a_fight(self, ship: Optional[ShipState], player: PlayerState) -> str:
        mode = player.operator_mode
        if ship is None or on_foot(ship, player):
            return FOOT
        if mode in ("mining", "salvage"):
            return mode
        if ship.landed or ship.gear in ("deploying", "deployed") or ship.master_mode == "nav":
            return "flight"                     # on its way down or up too
        # Any page may be the one for these.
        return self.apart if mode in ("scanning", "refuel", "turret") else "flight"
