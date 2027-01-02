"""The overlay's themes (4.1.0, #715): Qt-free.

The overlay (SCO) has a theme of its own, picked on the Overlay tab. Besides
"Same as app" (``SAME_AS_APP``, the default: the app's own theme, as before)
and the app's four themes by name (``APP_THEMES``, the ids ``theme.py`` uses),
there is one theme for each ship maker in ``MAKER_THEMES``, in the style of
Battlestations' manufacturer themes: the panel tint, text, accent and dim
colours, the font for headings and text tabs, and the logo the Info tab shows.

**Follow my ship** turns the theme over to the ship the player sits in, from
the game telemetry's vehicle class name: its prefix names the maker
(``MISC_Prospector`` is MISC, ``maker_for_vehicle``), but for a few ships with
another maker's prefix (``MISC_Fury`` is Mirai's). On foot, without
telemetry, or in a ship whose maker has no theme, the **Not in a ship** theme
is used (``NOT_IN_SHIP_OVERLAY``: the overlay theme picked above it, or any
theme by id). ``resolve_theme`` is the one rule.

Every ship maker has a logo in ``MAKER_LOGOS`` too. It stands beside the ship's
name on the cockpit's pages, which then leaves its maker out
(``name_beside_logo``).

Every font here is under the SIL Open Font License, so the installer may
carry it (``assets/fonts/makers/``, with each licence). They are free fonts
picked to look like each maker's own lettering, which is not free to share.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# The overlay theme follows the app's theme, as before 4.1.0.
SAME_AS_APP = "app"
# The Not in a ship choice that means "the overlay theme picked above".
NOT_IN_SHIP_OVERLAY = "overlay"

# The app's own themes by name (``theme.py``'s ids, in its order).
APP_THEMES = ("scle", "odw", "dark", "light")
# The app themes' overlay colours (``theme.py``'s window, text, title and
# tagline colours): background, text, accent, secondary.
APP_THEME_COLORS = {
    "scle": ("#0d1826", "#d8e8f0", "#4FD7E8", "#6FB5D0"),
    "odw": ("#1A1F2E", "#F0E6CF", "#C9A961", "#A08C5A"),
    "dark": ("#1e1e1e", "#e8e8e8", "#64B5F6", "#A0A0A0"),
    "light": ("#c8c8c8", "#191919", "#1565C0", "#555555"),
}
# What each app theme is called in the overlay's lists (a brand, not a word).
APP_THEME_NAMES = {"scle": "SCLE", "odw": "ODW", "dark": "Dark", "light": "Light"}

# Where the maker fonts and logos live, under the app's resources.
FONTS_DIR = "assets/fonts/makers"
LOGOS_DIR = "assets/sco_logos"


@dataclass(frozen=True)
class MakerTheme:
    """One ship maker's overlay theme."""
    id: str
    name: str                    # its full name, shown on the Info tab
    short: str                   # its name in the lists
    prefixes: tuple              # as ``MakerLogo.prefixes``
    background: str
    text: str
    accent: str
    secondary: str
    font_family: str             # the heading font, as Qt names it
    font_file: str               # under FONTS_DIR
    weight: int = 400            # the heading weight (CSS numbers)
    italic: bool = False
    heading_scale: float = 1.0   # a narrow font reads small at the same size
    white_logo: bool = True      # made for a dark background: nothing of it shows on a light one
    light_logo: str = ""         # a logo of its own for a light theme, drawn as it is

    @property
    def logo_file(self) -> str:
        return f"{self.id}.png"


MAKER_THEMES: tuple[MakerTheme, ...] = (
    MakerTheme("aegis", "Aegis Dynamics", "Aegis", ("AEGS",),
               "#141416", "#ECECEC", "#E0262A", "#B07C7D", "Russo One", "RussoOne-Regular.ttf"),
    MakerTheme("anvil", "Anvil Aerospace", "Anvil", ("ANVL",),
               "#14161A", "#E8E4D8", "#B8A57A", "#8F8A78", "Orbitron", "Orbitron.ttf", weight=800),
    MakerTheme("aopoa", "AOPOA", "AOPOA", ("XIAN", "XNAA"),
               "#0F1A12", "#E4F4E2", "#8FD14F", "#7FA77A", "Orbitron", "Orbitron.ttf", weight=600),
    MakerTheme("argo", "Argo Astronautics", "Argo", ("ARGO",),
               "#1A130F", "#F4E8DE", "#FF8753", "#B88C70", "Rajdhani", "Rajdhani-Bold.ttf",
               weight=700),
    MakerTheme("banu", "Banu", "Banu", ("BANU",),
               "#0A2116", "#F5F0DC", "#D4AF37", "#7DB694", "Righteous", "Righteous-Regular.ttf"),
    MakerTheme("consolidated", "Consolidated Outland", "Consolidated", ("CNOU",),
               "#121619", "#F5F5F0", "#F2F2E6", "#9BA3A8", "Krona One", "KronaOne-Regular.ttf"),
    MakerTheme("crusader", "Crusader Industries", "Crusader", ("CRUS",),
               "#0E1A2E", "#E3ECF8", "#6E9EE0", "#7C93B8", "Oswald", "Oswald.ttf", weight=600),
    MakerTheme("drake", "Drake Interplanetary", "Drake", ("DRAK",),
               "#1A1210", "#EFE6D8", "#E8403A", "#C9A24A", "Teko", "Teko.ttf", weight=600,
               heading_scale=1.4),
    # Its copies of Vanduul ships have the Vanduul's prefix.
    MakerTheme("esperia", "Esperia", "Esperia",
               ("ESPR", "VNCL_BLADE", "VNCL_GLAIVE", "VNCL_STINGER"),
               "#1A1020", "#F0E6F4", "#C98ADB", "#9A7AA6", "Cinzel", "Cinzel.ttf", weight=700,
               white_logo=False),
    MakerTheme("gatac", "Gatac Manufacture", "Gatac", ("GAMA",),
               "#15122A", "#ECE9FA", "#9A8CFF", "#6FB5AE", "Orbitron", "Orbitron.ttf", weight=600),
    MakerTheme("greycat", "Greycat Industrial", "Greycat", ("GRIN",),
               "#1B1C20", "#F2F1EE", "#FFAA22", "#9FA1AC", "Rajdhani", "Rajdhani-Bold.ttf",
               weight=700, white_logo=False),
    MakerTheme("greys", "Grey's Market", "Grey's", ("GLSN",),
               "#181512", "#F0EAE2", "#D98A52", "#7FA8A3", "Stardos Stencil",
               "StardosStencil-Bold.ttf", weight=700, heading_scale=1.1),
    MakerTheme("kruger", "Kruger Intergalactic", "Kruger", ("KRIG",),
               "#1C1016", "#F4E6EC", "#FF6A9C", "#B07A90", "Audiowide", "Audiowide-Regular.ttf"),
    # Its logo all in one dark color would lose the white characters in its red sign.
    MakerTheme("mirai", "Mirai", "Mirai", ("MRAI", "MISC_FURY", "MISC_RAZOR"),
               "#15171C", "#F7F7F9", "#FF4D5E", "#A9B3C0", "Exo 2", "Exo2-Italic.ttf", weight=800,
               italic=True, light_logo="mirai_light.png"),
    MakerTheme("misc", "MISC", "MISC", ("MISC",),
               "#151B1F", "#E6EEF1", "#A9C2CE", "#7E949E", "Exo 2", "Exo2-Italic.ttf", weight=800,
               italic=True),
    MakerTheme("origin", "Origin Jumpworks", "Origin", ("ORIG",),
               "#16171A", "#F2F1EF", "#E5E4E2", "#9A9A9F", "Jura", "Jura.ttf", weight=600),
    MakerTheme("rsi", "Roberts Space Industries", "RSI", ("RSI",),
               "#0B1A26", "#DDF3FA", "#00D4FF", "#6FB5D0", "Michroma", "Michroma-Regular.ttf"),
    MakerTheme("tumbril", "Tumbril Land Systems", "Tumbril", ("TMBL",),
               "#1B1610", "#F0E7DA", "#C8873F", "#A08766", "Krona One", "KronaOne-Regular.ttf"),
    MakerTheme("vanduul", "Vanduul", "Vanduul", ("VNCL",),
               "#2A070C", "#F1EDEE", "#C3C9D2", "#DD5A64", "Metal Mania", "MetalMania-Regular.ttf",
               heading_scale=1.15),
)

MAKERS_BY_ID = {maker.id: maker for maker in MAKER_THEMES}


@dataclass(frozen=True)
class MakerLogo:
    """One ship maker's logo, for beside the name of a ship."""
    id: str
    spoken: str                  # what the game starts the names of its ships with
    # The vehicle class name prefixes it is for, or prefix and model for a ship
    # with another maker's prefix. The name can't tell in every language.
    prefixes: tuple
    white: bool = True           # as ``MakerTheme.white_logo``
    light: str = ""              # as ``MakerTheme.light_logo``

    @property
    def file(self) -> str:
        return f"{self.id}.png"


MAKER_LOGOS: tuple[MakerLogo, ...] = tuple(
    MakerLogo(maker.id, "C.O." if maker.id == "consolidated" else maker.short, maker.prefixes,
              maker.white_logo, maker.light_logo) for maker in MAKER_THEMES)
_LOGOS_BY_PREFIX = {prefix: logo for logo in MAKER_LOGOS for prefix in logo.prefixes}

# Every overlay theme choice, in the Overlay tab's order.
THEME_CHOICES = (SAME_AS_APP, *APP_THEMES, *(maker.id for maker in MAKER_THEMES))
THEME_DEFAULT = SAME_AS_APP
# Every Not in a ship choice.
NOT_IN_SHIP_CHOICES = (NOT_IN_SHIP_OVERLAY, *THEME_CHOICES)
NOT_IN_SHIP_DEFAULT = NOT_IN_SHIP_OVERLAY


def font_files() -> tuple[str, ...]:
    """Each maker font file once, for loading at start."""
    return tuple(dict.fromkeys(maker.font_file for maker in MAKER_THEMES))


def _logo_for_vehicle(class_name: str) -> Optional[MakerLogo]:
    """The maker of a vehicle class name: by prefix and model (``MISC_Fury`` is
    Mirai's) before the prefix alone (``MISC_Prospector``)."""
    parts = (class_name or "").strip().upper().split("_")
    return _LOGOS_BY_PREFIX.get("_".join(parts[:2])) or _LOGOS_BY_PREFIX.get(parts[0])


def maker_for_vehicle(class_name: str) -> Optional[MakerTheme]:
    """The maker theme for a vehicle class name from the telemetry
    (``MISC_Prospector``), or None for none or a maker with no theme."""
    logo = _logo_for_vehicle(class_name)
    return MAKERS_BY_ID.get(logo.id) if logo is not None else None


def maker_in_name(name: str) -> Optional[MakerLogo]:
    """The maker that the *name* of a ship starts with (``MISC Prospector``), or
    None: the game leaves it out of a few, and another language can write it in
    its own way."""
    start = (name or "").strip().lower()
    return next((logo for logo in MAKER_LOGOS if start.startswith(f"{logo.spoken.lower()} ")),
                None)


def name_beside_logo(name: str, class_name: str) -> tuple[str, Optional[MakerLogo]]:
    """What to call a ship beside its maker's logo (``Prospector``), and that logo.

    The name says the maker better than the class does, which can have another
    maker's prefix. A name that does not start with its maker stays as it is, and
    so does one of a maker with no logo."""
    name, logo = (name or "").strip(), maker_in_name(name)
    if logo is not None:
        return name[len(logo.spoken):].strip(), logo
    return name, _logo_for_vehicle(class_name)


def resolve_theme(choice: str, follow_ship: bool, not_in_ship: str,
                  vehicle_class: str = "") -> str:
    """The theme the overlay shows: an id of ``THEME_CHOICES``.

    *choice* is the overlay theme picked, *follow_ship* the Follow my ship
    switch, *not_in_ship* the Not in a ship pick and *vehicle_class* the
    class name of the ship the player sits in ("" for none)."""
    if choice not in THEME_CHOICES:
        choice = THEME_DEFAULT
    if not follow_ship:
        return choice
    maker = maker_for_vehicle(vehicle_class)
    if maker is not None:
        return maker.id
    if not_in_ship in THEME_CHOICES:
        return not_in_ship
    return choice


def theme_name(theme_id: str) -> str:
    """A theme's name in the lists (Same as app has a translated one)."""
    if theme_id in MAKERS_BY_ID:
        return MAKERS_BY_ID[theme_id].short
    return APP_THEME_NAMES.get(theme_id, theme_id)
