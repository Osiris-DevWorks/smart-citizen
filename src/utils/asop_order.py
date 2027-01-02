"""The ships of the ASOP tab (5.0.0), without Qt.

``Fleet`` is the player's list: the favorites in their order, the other ships
A to Z, and the names they gave them. It is read from the strings themselves,
where a favorite's place is in what its name starts with (``ship_sort_prefix``),
so the String Editor, a restored user.ini and Smart Sync all say the same as the
tab. Only the ships with nothing changed on them are kept apart
(``AppSettings.get_asop_ships``). ``changes()`` is what to write back.

``ships_by_maker`` is every ship a player can own, for the list to add from.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from src.models.string_model import is_ship_name_key
from src.utils.sco_themes import MAKER_LOGOS, MAKERS_BY_ID, MakerLogo, name_beside_logo
from src.utils.ship_sort_prefix import (
    MARKER, NUMBER, SPACES, fronts, sorts_as, split_ship_name,
)

_NAME_KEY = "vehicle_name"
_SHORT_ENDINGS = ("_short", "_vehiclenameshort")
_LOGOS = {logo.id: logo for logo in MAKER_LOGOS}
# The makers with no theme, whose full name is nowhere else, and AOPOA, which
# the game writes like any other name.
_MAKER_NAMES = {"aopoa": "Aopoa", "banu": "Banu", "gatac": "Gatac Manufacture",
                "greycat": "Greycat Industrial", "greys": "Grey's Market", "mirai": "Mirai",
                "vanduul": "Vanduul"}
# Ships whose key names another maker than the game does, for a language that
# does not start a ship's name with its maker.
_OTHER_MAKER = {"misc_fury": "mirai", "misc_razor": "mirai", "xian_railen": "gatac"}
# What has a ship's name and is none a player can own: ship modules, wrecks,
# stations, the NPCs' own ships, and the second key of a name that is there twice.
_NOT_OWNED = re.compile(
    r"_module$|_command_module$|_dead$|_hijacked$|comingsoon$|^probe_|^ea_|^grin_cydnus$"
    r"|^rsi_bengal$|^rsi_scorpius_interdiction$|^vncl_(?!scythe)|^anvl_lightning_f8$"
    r"|^argo_mpuv_base$|^aegs_idris$", re.IGNORECASE)


def is_fleet_ship(key: str) -> bool:
    """Whether *key* is the name the ASOP terminal shows for a ship. The short
    names are for other places in the game."""
    return is_ship_name_key(key) and not key.lower().endswith(_SHORT_ENDINGS)


def maker_name(logo: MakerLogo) -> str:
    """A maker's full name."""
    return _MAKER_NAMES.get(logo.id) or MAKERS_BY_ID[logo.id].name


def maker_of(key: str, name: str) -> Optional[MakerLogo]:
    """The maker of the ship with that *key* and the game's own *name*."""
    code = key[len(_NAME_KEY):] if key.lower().startswith(_NAME_KEY) else ""
    logo = name_beside_logo(name, "")[1]
    if logo is None:
        other = next((maker for start, maker in _OTHER_MAKER.items()
                      if code.lower().startswith(start)), None)
        logo = _LOGOS[other] if other else name_beside_logo(name, code)[1]
    return logo


def ships_by_maker(names: dict) -> list:
    """``[(maker, [keys])]`` of the ships a player can own, both A to Z, from
    *names* (``{key: the game's own name}``)."""
    found: dict = {}
    for key, name in names.items():
        code = key[len(_NAME_KEY):] if key.lower().startswith(_NAME_KEY) else key
        if not is_fleet_ship(key) or not name.strip() or _NOT_OWNED.search(code):
            continue
        logo = maker_of(key, name)
        if logo is not None:
            found.setdefault(logo, []).append(key)
    for keys in found.values():
        keys.sort(key=lambda key: sorts_as(names[key]))
    return sorted(found.items(), key=lambda item: maker_name(item[0]).lower())


class Fleet:
    """The player's ships (see the module's docstring)."""

    def __init__(self, ships: dict, owned: Iterable, markers: str, style: str = "",
                 usual: str = MARKER):
        """*ships* is ``{key: (the game's name, the player's own text or "")}``
        of every ship there is, *owned* the keys kept apart, and *style* how the
        favorites are ordered, or "" to go by how they are now and, with none
        yet, by what is *usual*."""
        self.markers = markers
        self.marker = markers[0]
        self._stock = {key: stock for key, (stock, _text) in ships.items()}
        self._was = {key: text for key, (_stock, text) in ships.items()}
        self._names: dict = {}
        self._fronts: dict = {}
        owned = set(owned)
        self.favorites, self.others = [], []
        for key, (stock, text) in ships.items():
            favorite, front, name = split_ship_name(text, markers, stock)
            self._names[key] = "" if name == stock else name
            if favorite:
                self._fronts[key] = front
                self.favorites.append(key)
            elif key in owned or self._names[key]:
                self.others.append(key)
        self.favorites.sort(key=lambda key: sorts_as(self._was[key]))
        self._sort_others()
        self.style = style or (self._style_now() if self.favorites else usual)

    def _style_now(self) -> str:
        """How a list that was never ordered on the tab is, as older versions
        wrote it: by number if any ship has one, by spaces if they start with
        one, and else by the marker."""
        written = [front.strip() for front in self._fronts.values()]
        if any(len(front) > 1 for front in written):
            return NUMBER
        return MARKER if any(written) else SPACES

    def _sort_others(self) -> None:
        self.others.sort(key=lambda key: sorts_as(self.name(key)))

    def _renew(self) -> None:
        """What stands in front of each favorite, after a change."""
        self._sort_others()
        if self.style == MARKER:
            self.favorites.sort(key=lambda key: sorts_as(self.name(key)))
        self._fronts = dict(zip(self.favorites, fronts(
            [self.name(key) for key in self.favorites], self.style, self.marker)))

    # -- what there is -------------------------------------------------------

    def __contains__(self, key) -> bool:
        return key in self._fronts or key in self.others

    def keys(self) -> list:
        """Every ship in the list, from the top."""
        return [*self.favorites, *self.others]

    def stock(self, key: str) -> str:
        """The game's own name for a ship."""
        return self._stock[key]

    def stock_names(self) -> dict:
        """``{key: the game's own name}`` of every ship there is."""
        return dict(self._stock)

    def own_name(self, key: str) -> str:
        """The name the player gave it, or ""."""
        return self._names[key]

    def name(self, key: str) -> str:
        return self._names[key] or self._stock[key]

    def front(self, key: str) -> str:
        """What stands in front of its name, "" for no favorite."""
        return self._fronts.get(key, "")

    def text(self, key: str) -> str:
        """Its name as the game shows it."""
        return self.front(key) + self.name(key)

    def in_game(self) -> list:
        """The texts of the list in the order the game's terminal has them."""
        return sorted(map(self.text, self.keys()), key=sorts_as)

    def changes(self) -> dict:
        """``{key: the player's own text, "" for none}`` of what is different
        from what it was made from."""
        texts = {key: "" if self.text(key) == self._stock[key] else self.text(key)
                 for key in self._stock}
        return {key: text for key, text in texts.items() if text != self._was[key]}

    # -- changing it ---------------------------------------------------------

    def _take_out(self, key: str) -> None:
        for ships in (self.favorites, self.others):
            if key in ships:
                ships.remove(key)

    def place(self, key: str, at: int) -> None:
        """Make a ship the favorite at *at*, counted among those there are."""
        if key in self.favorites and self.favorites.index(key) < at:
            at -= 1                     # it leaves a place above
        self._take_out(key)
        self.favorites.insert(at, key)
        self._renew()

    def add_favorite(self, key: str) -> None:
        """Make a ship the lowest favorite, if it is none yet."""
        if key not in self._fronts:
            self.place(key, len(self.favorites))

    def loosen(self, key: str) -> None:
        """Have a ship in the list as no favorite."""
        self._take_out(key)
        self.others.append(key)
        self._renew()

    def remove(self, key: str) -> None:
        """Take a ship off the list, with the game's own name again."""
        self._take_out(key)
        self._names[key] = ""
        self._renew()

    def reset(self, key: str) -> None:
        """Give a ship the game's own text again, which is that of no favorite."""
        self._names[key] = ""
        self.loosen(key)

    def rename(self, key: str, name: str) -> None:
        """Give a ship a name, "" or the game's own for that one. What marks a
        favorite, typed in front of it, makes it one and is no part of the name."""
        favorite, _front, name = split_ship_name(name, self.markers, self._stock[key])
        self._names[key] = "" if name == self._stock[key] else name
        if favorite:
            self.add_favorite(key)
        elif key not in self and self._names[key]:
            self.others.append(key)
        self._renew()

    def arrange(self, style: str, marker: str) -> None:
        """Order the favorites another way. They keep their places, but for the
        marker, which has them A to Z."""
        self.style, self.marker = style, marker
        self._renew()
