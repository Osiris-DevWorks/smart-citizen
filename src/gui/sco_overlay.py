"""Smart Citizen Overlay (SCO): always-on-top windows drawn over the game.

Two windows, because they need opposite input behaviour:

- ``ScanLabelWindow`` shows the decoded mining signature ("2 x Bexalite")
  just under the scanner's signature readout. Clicks pass straight through
  it to the game.
- ``BlueprintDrawer`` is a stack of icon tabs on a screen edge, one per
  searchable section: blueprints with owned checkboxes, minerals by star
  system and location, crafting (mineral to items and back) and the Item
  Finder (the shops that sell an item or ship, from UEX). A tab opens
  the drawer straight to its section. It
  has to take clicks, so using it takes focus from the game; the player
  needs a free cursor. While Star Citizen is in front with its pointer
  hidden (the player aiming), clicks pass through it to the game
  (``game_in_front``, ``pointer_hidden``). A click that takes focus from
  the game is held where it was pressed (``PressPin``, #642), since the
  game then moves the pointer to the middle of the screen.

``ScoOverlay`` owns both, plus the capture timer and the drawer's hotkey
(``global_hotkey.py``). The reader that turns a
capture of the signature panel into text is pluggable (``SignatureReader``);
the default, ``hud_signature_reader``, matches the HUD's digits against
reference glyphs (``src/utils/sco_digit_reader.py``). With no reader set, no
screen capture runs at all.

Overlays only draw over Star Citizen in borderless windowed mode, not
exclusive fullscreen. SCO only captures the screen and, with a drawer
hotkey set, registers that one key combination with Windows and, while Star
Citizen is in front, asks Windows whether its key and the modifier keys are
down (``global_hotkey.py``); it never reads game memory or sends input, and
no key press made in the game or another program reaches it. It also asks
Windows which window is in front (and, for a click, the class or title of
the window it takes focus from) and whether the mouse pointer shows, never
the game. Both windows and the capture follow the screen the game window is
on (``game_screen.py``, by window class and title only), the primary screen
when the game is not found (#573).

Data comes from ``MainWindow``: ``{name: BlueprintItem}`` metadata and the
owned set, plus the Mining Compendium minerals and the crafting index
(``src/utils/mining_catalog.py``), and the Item Finder's shop data
(``src/utils/uex_shops.py``, loaded off the GUI thread by
``workers.UexShopDataWorker``). Owned changes made in the drawer go back out through
``owned_toggled`` so ``MainWindow`` stays the one writer of the owned set.
"""
from __future__ import annotations

import ctypes
import io
import logging
import math
import os
import sys
import time
import wave
from array import array
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Callable, Optional

from PyQt6 import sip
from PyQt6.QtCore import (
    QEvent, QObject, QPoint, QPointF, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool,
    QTimer, QUrl, QVariantAnimation, pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush, QColor, QDesktopServices, QFont, QGuiApplication, QImage, QMouseEvent, QPainter,
    QPainterPath, QPalette, QPen, QScreen, QTransform,
)
from PyQt6.QtWidgets import (
    QWIDGETSIZE_MAX, QAbstractButton, QApplication, QBoxLayout, QComboBox, QFrame,
    QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidgetItem,
    QPushButton, QSizePolicy, QStackedWidget, QStyle, QStyleOptionFrame, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from src.gui import screen_grab
from src.gui.game_screen import GAME_WINDOW_CLASS, GAME_WINDOW_TITLE, running_game_screen
from src.gui.global_hotkey import GlobalHotkey, foreground_window, give_focus_back
from src.gui.sco_cards import (
    AT_BAR, AT_FOOT, AT_SLIM, CARD_GAP, CardBox, CardCombo, CardPage, CardTree, CellTickDelegate,
    EndTick, EndTickDelegate, PanelFrame, WrappingTickDelegate, cards_style, faded, main_button,
    place_on_tablet, rgba,
)
from src.gui.sco_order import OrderSection
from src.gui.sco_cockpit import (
    FIGHT, FOOT, PAGE_OF_MODE, PAGES, Cockpit, Doing, Scan, page_for,
)
from src.gui.sco_cockpit_page import FOLLOW, READINGS, CockpitPage
from src.gui.sco_controls import ControlsSection, controls_icon
from src.gui.sco_commodity import NO_DISTANCE, CommoditySection
from src.gui.sco_commodity import _gm as _gm_text
from src.gui.sco_earnings import EARNINGS_TAB, EarningsSection, earnings_icon
from src.gui.sco_icons import draw_clear, draw_icon, icon_path
from src.gui.sco_landscape import (
    FILLED_IN, SHORT_LIST_WIDTH, Joined, Landscape, Lines, Room, Strip, beside, search_room,
)
from src.gui.sco_scale import (
    DrawerTree, HeadedTree, ListColumns, StripBox, StripGrid, TreeColumns, colors_of,
    heading_open, is_heading, scale_of, set_colors_in, set_heading, sub_tab_row,
)
from src.gui.sco_telemetry import (
    STATUS_LIVE, STATUS_OFF, STATUS_WAITING, InfoSection, PlayerSection, ShipSection, info_icon,
    player_icon, ship_icon,
)
from src.utils.blueprint_meta import (
    FACET_ATTRS,
    FACET_LABEL_KEYS,
    MISSION_LABEL_KEY,
    filter_choices,
    mission_display_name,
    owned_progress,
    passes_filters,
)
from src.utils import sco_themes
from src.utils.i18n import current_language, tr
from src.utils.win_user32 import private_user32
from src.utils.mining_catalog import (
    GROUP_KINDS, SYSTEM_ORDER, CraftingIndex, MineralInfo, locations_by_system,
    minerals_at, minerals_by_tool, ore_key, ore_signature, star_system,
)
from src.utils.mining_signatures import (
    OTHER_SIGNATURES, SignatureMatch, decode_signature, parse_signature_text,
)
from src.utils.sco_digit_reader import DIGIT_HEIGHT_AT_1600, read_signature
from src.utils.sco_layouts import (
    ARRANGE_FREE, DetachedTabs, TabLayout, dump_detached, dump_layouts, find_layout,
    layout_name, parse_layouts, with_layout,
)
from src.utils.sco_scale import scaled_css, scaled_px
from src.utils.sco_scan_area import DEFAULT_AREA, SCAN_REGION, ScanArea
from src.utils.settings import AppSettings
from src.utils.wav_volume import scaled_wav
from src.utils.uex_shops import (
    PENDING, UEX_SITE, UNKNOWN, Here, ItemMatch, ShopData, ShopLocation, market_average,
    market_listings, market_range, market_url, nearest_first, wanted_pairs,
)

logger = logging.getLogger(__name__)

CAPTURE_INTERVAL_MS = 250
# How often a running overlay looks for the screen Star Citizen is on, so the
# drawer and the capture follow the game to another monitor (#573).
GAME_SCREEN_CHECK_MS = 1000
# How long the drawer waits after the screen it docks to changes (a new scale,
# resolution or work area) before it docks again (#583). One change in Windows
# reaches Qt as several signals, and the wait folds them into one dock.
SCREEN_CHANGE_DOCK_MS = 100
# How many times in a row the drawer docks again for a size it did not set
# (#583: after a new scale Qt can resize it to the window's old size in device
# pixels) before it gives up, so a window that never takes its size cannot
# keep it docking.
SIZE_FIX_LIMIT = 2
# For tuning the digit reader only: with this environment variable set (any
# value) when the app starts, a crop of each distinct reading (named after the
# text read) is kept so misreads can be fixed by adding reference glyphs
# (scripts/add_sco_sample.py). Off for players, with no switch in the app.
# Capped per session, and the folder keeps only the newest MAX_SAMPLES_KEPT.
SAVE_SAMPLES_ENV = "SMART_CITIZEN_SCO_SAMPLES"
MAX_SAMPLES_PER_SESSION = 200
MAX_SAMPLES_KEPT = 1000
SAMPLE_PADDING = 12
# Hide a reading this long after the number was last seen.
LABEL_HOLD_MS = 1500
# Gap between the readout's baseline and the label, in screen px. Keeps the
# label clear of the digits while the readout bobs with head movement.
LABEL_GAP = 10
# The scanner's pin icon and the gap after it, left of the digits, in digit
# heights (2.1 to 2.6 on the 2560x1600 g*/p*/q* screenshots). The label is
# centred under the pin and the number together (#523).
READOUT_PIN_WIDTH = 2.2
# Room around the label for its glow when it decodes a watched mineral. The
# top stays under LABEL_GAP so the label window (masked out of each capture)
# never covers the readout's own digits.
GLOW_MARGIN = 12
GLOW_TOP_MARGIN = LABEL_GAP - 2
# One glow pulse (bright and back), in ms, and its blur radius range in px.
GLOW_PULSE_MS = 1400
GLOW_BLUR = (6, 22)
# A new reading must repeat on this many captures in a row before it replaces
# the label, so a one-frame misread can't flash "Unidentified".
READINGS_TO_CHANGE = 2
# How far the readout may wander, in digit heights, before the label follows
# it. Captures of a still readout put its box up to about a quarter of a
# digit height apart (which brightness threshold reads it, noise), so the
# label holds still through that instead of twitching on every capture (#523).
ANCHOR_DEAD_ZONE = 0.6
NEW_BLUEPRINT_BANNER_MS = 8000

# Preview Overlay (the Overlay tab, 4.0.1): how many seconds the sample stays,
# and the reading it pretends to have found.
SAMPLE_SECONDS = 10
SAMPLE_SIGNATURE = 3170

# The signature label's text size per AppSettings.SCO_LABEL_SIZES name,
# against the app font (#523).
LABEL_SIZE_SCALE = {"small": 0.85, "medium": 1.0, "large": 1.4, "extra_large": 1.9}
# What a decode with a watched mineral or salvage can do (#523), in the
# Overlay tab's order: each is an AppSettings.SCO_ALERT_PREFIX switch.
ALERTS = ("glow", "flash", "color", "bigger", "sound")
# The "color" alert's text and the flash's background: a bright green that
# reads on the label's navy whatever the theme (the Light theme's accent, the
# glow's colour, is a dark blue).
ALERT_COLOR = "#5CFF8A"
# The Item Finder's player-market lines (#765): amber, as Battlestations marks
# parts only players sell, darker on a light theme so it still reads.
MARKET_COLOR = "#E8B04F"
MARKET_COLOR_ON_LIGHT = "#8A5A00"
# A finder row that opens a web page when clicked (Find on UEX) holds it here.
FINDER_LINK_ROLE = Qt.ItemDataRole.UserRole + 1
# The flash when a watched target is first read: this many on/off toggles,
# this far apart (three flashes, as NumberWatcher does), then steady.
FLASH_TOGGLES = 6
FLASH_MS = 200
# The "bigger" alert's text against the chosen size.
ALERT_TEXT_SCALE = 1.5
# How long after the hotkey opens the drawer it checks whether Windows gave
# it focus, for the log.
FOCUS_CHECK_MS = 250
# How often, while the drawer shows, the overlay asks whether Star Citizen is
# in front (``game_in_front``) with its pointer hidden (``pointer_hidden``) and
# lets clicks pass through the drawer while it is. With the game in front it
# asks every PASS_THROUGH_POLL_MS: the game shows or hides its pointer 35 to
# 50 ms after F goes down or up and puts it in the middle of the screen as it
# does (measured), which only an open top or bottom centre drawer covers, so
# only there can a shot fired within one tick of letting go of F reach the
# drawer. Qt runs a timer of 20 ms or less on a 1 ms Windows timer, which
# costs power (measured), so with any other window in front it asks every
# PASS_THROUGH_IDLE_POLL_MS instead. The same tick checks the drawer hotkey's
# keys while the game is in front (#587), so PASS_THROUGH_POLL_MS is also
# about the shortest press the hotkey sees in game: a longer interval misses
# more quick taps.
PASS_THROUGH_POLL_MS = 15
PASS_THROUGH_IDLE_POLL_MS = 100
# What Windows sends a window before a click activates it. By then Windows
# has taken focus from the window in front (in game GetForegroundWindow gave
# none), so the drawer notes the window in front while the pointer moves over
# it (WM_MOUSEMOVE), and a click names that one. The note is dropped when the
# pointer leaves (WM_MOUSELEAVE), so an old one never names a window the
# player has since left.
WM_MOUSEACTIVATE = 0x0021
WM_MOUSEMOVE = 0x0200
WM_MOUSELEAVE = 0x02A3
# Focus goes back once no mouse button is held, looked for this often, and
# after this long it goes back anyway. A tab click closes the drawer with its
# button still down: waiting hands focus back as the hotkey does, which works
# in game, and the game never gets a button's release without its press.
HAND_BACK_CHECK_MS = 15
HAND_BACK_WAIT_MS = 5000
# How often to look whether the mouse button is let go again after a press on
# the Controls tab that took the focus from the game: then the game gets it back,
# and the press goes out.
CONTROL_RELEASE_MS = 5
# A click that takes focus from Star Citizen while the game holds the mouse
# makes the game put the pointer in the middle of the screen 5 to 11 ms
# later, with the button still down (#642, measured in game: 16 presses of
# 16). Qt hands that jump to the pressed widget as a move, so a press on a
# tab became a drag that dropped the tab in the middle of the screen, and a
# button let go off itself did nothing (a detached window's X). Such a press
# is pinned (``PressPin``): no move reaches the widget until the button comes
# up, and the release arrives where the press was. A press with one of the
# app's windows already in front is left alone (the pointer never jumped
# then), so a drag still starts with a second press. A pin that no press
# reaches within PIN_PRESS_WAIT_MS lets go. WM_MOUSEACTIVATE names the click
# it comes before (WM_LBUTTONDOWN for a left one) in its lParam's high word.
PIN_PRESS_WAIT_MS = 500
WM_LBUTTONDOWN = 0x0201
# The Minerals section's one row that is not a mineral (#523): the
# OTHER_SIGNATURES key it watches.
SALVAGE = "salvage"
# Kinds that only lie on a planet or moon's surface: what a ROC or GEO and a
# hand tool mine. A reading that also fits salvage, the one that can be in
# space, lists salvage first and marks these as surface only (#523).
SURFACE_ONLY = tuple(GROUP_KINDS.values())

# One section tab: thickness off the edge, length along it, and the share
# of its length each tapered end takes. Neighbouring tabs overlap by the
# taper, so their slanted ends meet.
DRAWER_HANDLE_WIDTH = 22
DRAWER_HANDLE_HEIGHT = 48
DRAWER_HANDLE_TAPER = 0.15
DRAWER_HANDLE_OVERLAP = round(DRAWER_HANDLE_HEIGHT * DRAWER_HANDLE_TAPER)
DRAWER_ICON_SIZE = 14
# A tab's outline width, and the open section's, drawn bolder.
DRAWER_HANDLE_PEN = 1.2
DRAWER_HANDLE_SELECTED_PEN = 1.8
# How far outside a tab's shape a press still opens that tab, in logical px:
# half the bolder outline plus a pixel's diagonal. Windows sends a click on
# any pixel the tabs paint (their anti-aliased outline included) to the
# drawer, which then takes focus from the game, so every such pixel must
# open a tab: a click on the outline at the screen corner used to take focus
# and open nothing.
DRAWER_HANDLE_HIT_SLACK = DRAWER_HANDLE_SELECTED_PEN / 2 + math.sqrt(2)
# The panel's width as the drawer comes (``DrawerSize`` has the player's own).
DRAWER_PANEL_WIDTH = AppSettings.SCO_DRAWER_WIDTH_DEFAULT
# Round what is in it.
PANEL_EDGE = 10
# As short as an open drawer's panel gets, whatever share of a small screen that
# is: what its tallest page, Commodity, needs, or its parts lie over each other.
DRAWER_LEAST_HEIGHT = 424
# The same in landscape. A narrower one needs more: Commodity's controls take a line
# more there, and their list would go.
LANDSCAPE_LEAST_HEIGHT, NARROW_LANDSCAPE_LEAST_HEIGHT = 200, 240
LANDSCAPE_NARROW = 960
# Screen edge each drawer position docks to (see AppSettings.SCO_DRAWER_POSITIONS).
LEFT, RIGHT, TOP, BOTTOM = "left", "right", "top", "bottom"
# The drawer's last tab, the saved layouts of its detached tabs (#631,
# ``sco_detach.LayoutsPage``). Not in SECTION_ICONS: it has no switch.
LAYOUTS_TAB = "layouts"
# The Settings tab (5.0.0, ``sco_settings.SettingsPage``), the last of all: the
# overlay's settings in game. No section either, so it never leaves the drawer.
SETTINGS_TAB = "settings"
LAST_TABS = (LAYOUTS_TAB, SETTINGS_TAB)
# The tab that can show a scan's result (#746).
MINERALS = "minerals"
# The Controls tab (4.1.0): the one that sends the game something.
CONTROLS_TAB = "controls"
# The tabs that the cockpit's pages are there for: on a tablet, and with Enable
# tablet tabs on overlay on in the drawer too.
COCKPIT_FOR = ("ship", "player", CONTROLS_TAB)
# How far a mineral sits in under its heading, and its places under it.
GROUP_STEP = 13
# In landscape: how wide a Blueprints filter gets, and Item Search's box.
FILTER_LEAST, FILTER_MOST, FINDER_MOST = 90, 220, 270
# Missions listed in a blueprint's tooltip before "...and N more".
TOOLTIP_MAX_MISSIONS = 12
# How much of the game shows through the drawer: 0 = invisible, 255 = solid.
# The drawer and its detached tabs take the Overlay tab's Transparency
# instead (panel_alpha, #634); the scan label keeps this.
DRAWER_ALPHA = 184
# The panel's alpha at which the cards on it begin to go as well (cards_shown), and how
# long Transparency has to rest for them: the lists' are in the style sheet, which takes a
# tenth of a second for the whole drawer.
CARDS_FADE_FROM, CARDS_WAIT_MS = 51, 120
# The open section's tab is inverted: filled solid with the accent colour,
# its icon in the background colour, so it reads as the one selected.
DRAWER_HANDLE_SELECTED_ALPHA = 255

# A reader takes a capture of the scan area and returns the HUD text it found
# ("10,200") and where, in capture coordinates, or None when nothing is shown.
SignatureReader = Callable[[QImage], Optional[tuple[str, QRect]]]


def hud_signature_reader(image: QImage, screen_height: Optional[float] = None, digits: float = 1.0,
                         should_stop: Callable[[], bool] = lambda: False
                         ) -> Optional[tuple[str, QRect]]:
    """The default ``SignatureReader``: digit matching on the red channel.

    *screen_height* is the whole screen's height in the capture's pixels, which
    says how tall the digits are (None: the capture spans ``SCAN_REGION``), and
    *digits* how big they are against the usual (``ScanArea.digits``).
    *should_stop* can end a read early (``read_signature``).
    """
    if image.isNull():
        return None
    rgb = image.convertToFormat(QImage.Format.Format_RGB32)
    width, height = rgb.width(), rgb.height()
    data = rgb.constBits().asstring(rgb.sizeInBytes())
    # Format_RGB32 is 0xffRRGGBB per pixel: B, G, R, A in memory on x86.
    red, green, blue = data[2::4], data[1::4], data[0::4]
    if screen_height is None:
        screen_height = height / SCAN_REGION[3]
    reading = read_signature(width, height, red,
                             DIGIT_HEIGHT_AT_1600 * digits * screen_height / 1600,
                             green=green, blue=blue, should_stop=should_stop)
    if reading is None:
        return None
    return reading.text, QRect(*reading.box)


_OVERLAY_FLAGS = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
)


@dataclass(frozen=True)
class OverlayColors:
    """The overlay's colours and heading font: its theme (#715), which is
    the app's own theme unless the Overlay tab picks another."""
    background: str   # the panel tint (drawn at the Transparency's alpha)
    text: str
    accent: str       # outline, arrow, header, checked boxes
    secondary: str    # counts, placeholder text
    # A maker theme's heading font (headings and the text tabs only), its
    # weight, slant and size against the usual one; none for the app themes.
    heading_font: str = ""
    heading_weight: int = 700
    heading_italic: bool = False
    heading_scale: float = 1.0
    # A maker theme's own: its id, full name and logo (under the resources).
    maker_id: str = ""
    maker_name: str = ""
    logo: str = ""
    # How much of the cards' tint Transparency leaves (cards_shown).
    cards: float = 1.0

    @classmethod
    def from_theme(cls) -> "OverlayColors":
        from src.gui.theme import get_tagline_color, get_title_color
        palette = QGuiApplication.palette()
        return cls(
            background=palette.color(QPalette.ColorRole.Window).name(),
            text=palette.color(QPalette.ColorRole.WindowText).name(),
            accent=get_title_color(),
            secondary=get_tagline_color(),
        )

    @classmethod
    def for_theme(cls, theme_id: str) -> "OverlayColors":
        """The overlay theme *theme_id* (an ``sco_themes.THEME_CHOICES`` id):
        the app's theme in use for Same as app or an id it does not know."""
        maker = sco_themes.MAKERS_BY_ID.get(theme_id)
        if maker is not None:
            return cls(
                maker.background, maker.text, maker.accent, maker.secondary,
                heading_font=maker.font_family, heading_weight=maker.weight,
                heading_italic=maker.italic, heading_scale=maker.heading_scale,
                maker_id=maker.id, maker_name=maker.name,
                logo=f"{sco_themes.LOGOS_DIR}/{maker.logo_file}",
            )
        colours = sco_themes.APP_THEME_COLORS.get(theme_id)
        if colours is not None:
            return cls(*colours)
        return cls.from_theme()

    def heading_css(self, points: float = 0.0) -> str:
        """The heading font as style sheet lines: the theme's font, weight
        and slant, or bold in the app's font. *points* is the heading's
        usual size (0 for the app font's), which a maker font's scale
        changes."""
        if not self.heading_font:
            return "font-weight: bold;"
        css = (f'font-family: "{self.heading_font}"; font-weight: {self.heading_weight};'
               f' font-style: {"italic" if self.heading_italic else "normal"};')
        if self.heading_scale != 1.0:
            base = points or QGuiApplication.font().pointSizeF()
            css += f" font-size: {(base if base > 0 else 9.0) * self.heading_scale:.1f}pt;"
        return css


# The default SCLE theme, used until a theme is applied (and in tests).
DEFAULT_OVERLAY_COLORS = OverlayColors(*sco_themes.APP_THEME_COLORS["scle"])

# The ODW theme's colours (navy, cream, Osiris gold), the Overlay tab's
# picture of the scan label. Same values as theme.py's ODW palette.
ODW_OVERLAY_COLORS = OverlayColors(*sco_themes.APP_THEME_COLORS["odw"])


def panel_alpha(percent: int) -> int:
    """How solid the panels are (the Overlay tab's Transparency, as its setting
    keeps it, in percent) as a colour's alpha, 1-255. Never 0: nobody sees 1, and
    Windows sends a click on a pixel with none through to the game."""
    return max(1, min(255, round(percent * 255 / 100)))


def page_colors(page: QWidget) -> None:
    """A tab that styles itself, in the colors of where it is now: in a solid window its
    cards are solid too."""
    apply = getattr(page, "apply_colors", None)
    if apply is not None:
        apply(colors_of(page))


def cards_shown(alpha: int) -> float:
    """How much of their tint the cards keep on a panel of *alpha* (panel_alpha): all of
    it up to 80% Transparency, then less with each step, and none at 100%."""
    return 0.0 if alpha <= 1 else min(1.0, alpha / CARDS_FADE_FROM)


def scan_region_rect(screen_rect: QRect, area: ScanArea = DEFAULT_AREA) -> QRect:
    """The scan area on a screen with this geometry."""
    x, y, width, height = area.rect(screen_rect.width(), screen_rect.height())
    return QRect(screen_rect.x() + x, screen_rect.y() + y, width, height)


def kind_name(kind: str) -> str:
    """What a scan finds, or can be watched for: an ore, salvage, or a whole
    group by its heading in the drawer's Minerals list (#682)."""
    for tool, group in GROUP_KINDS.items():
        if kind == group:
            return tr(f"sco.minerals_{tool}")
    return tr(f"sco.kind_{SALVAGE}") if kind == SALVAGE else kind.title()


def format_matches(matches: list[SignatureMatch]) -> str:
    """One line per reading: "2 x Bexalite", "3 x Hand Mineable", ...

    No readings (a deposit missing from the table, or a misread) shows
    "Unidentified". The overlay cannot tell space from a planet, so a round
    number that fits salvage too (12,000 is 3 ROC, 4 FPS or 6 Salvage) lists
    salvage first and marks the surface-only kinds (#523): in space, salvage
    is the answer on top.
    """
    if not matches:
        return tr("sco.unidentified")
    with_salvage = any(m.kind == SALVAGE for m in matches)
    if with_salvage:
        matches = sorted(matches, key=lambda m: m.kind in SURFACE_ONLY)
    lines = []
    for m in matches:
        name = kind_name(m.kind)
        if with_salvage and m.kind in SURFACE_ONLY:
            name = tr("sco.surface_only", name=name)
        lines.append(f"{m.count} × {name}")
    return "\n".join(lines)


SND_ASYNC, SND_NODEFAULT, SND_MEMORY = 0x0001, 0x0002, 0x0004
SND_ALIAS, SND_FILENAME = 0x00010000, 0x00020000
_CHIME_RATE = 22050
# The chime, made once and kept: Windows reads it from this memory while it
# plays.
_chime: Optional[bytes] = None
_play_sound = None
# The Windows sounds the alert can play instead of the chime: each
# ``AppSettings.SCO_ALERT_SOUNDS`` name but the default, and its sound alias.
# They follow the user's Windows sound scheme, so one set to (None) there
# stays silent.
WINDOWS_ALERT_SOUNDS = {
    "asterisk": "SystemAsterisk",
    "exclamation": "SystemExclamation",
    "critical_stop": "SystemHand",
    "default_beep": ".Default",
    "notification": "SystemNotification",
}
# The recorded voices the alert can play: each ``AppSettings.SCO_ALERT_SOUNDS``
# name that starts "voice_", and its WAV file, shipped in VOICE_SOUND_DIR.
VOICE_SOUND_DIR = "assets/sounds"
VOICE_ALERT_SOUNDS = {
    name: f"{name}.wav" for name in AppSettings.SCO_ALERT_SOUNDS if name.startswith("voice_")
}
# Each alias or file path as the wide string Windows reads, made once and kept.
_wide_texts: dict[str, ctypes.c_wchar_p] = {}


def voice_sound_path(sound: str) -> Optional[str]:
    """The bundled WAV file for a ``VOICE_ALERT_SOUNDS`` name, or None."""
    file_name = VOICE_ALERT_SOUNDS.get(sound)
    if file_name is None:
        return None
    from src.utils.resource_path import get_resource_path
    return get_resource_path(f"{VOICE_SOUND_DIR}/{file_name}")


def alert_chime_wav() -> bytes:
    """The "Smart Citizen Default" alert sound: a short rising two-note chime
    as a WAV file in memory, made here so there is no sound file to ship."""
    samples = array("h")
    for pitch in (880, 1320):
        count = int(_CHIME_RATE * 0.09)
        for i in range(count):
            fade = min(1.0, i / 200, (count - i) / 400)   # no click at either end
            samples.append(int(9000 * fade * math.sin(2 * math.pi * pitch * i / _CHIME_RATE)))
    if sys.byteorder == "big":
        samples.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(_CHIME_RATE)
        out.writeframes(samples.tobytes())
    return buffer.getvalue()


def _load_play_sound() -> bool:
    global _play_sound
    if sys.platform != "win32":
        return False
    if _play_sound is None:
        function = ctypes.WinDLL("winmm").PlaySoundW
        function.argtypes = [ctypes.c_void_p, wintypes.HMODULE, wintypes.DWORD]
        function.restype = wintypes.BOOL
        _play_sound = function
    return True


def _play_named(name: str, kind: int) -> bool:
    text = _wide_texts.setdefault(name, ctypes.c_wchar_p(name))
    pointer = ctypes.cast(text, ctypes.c_void_p)
    return bool(_play_sound(pointer, None, kind | SND_ASYNC | SND_NODEFAULT))


# The quieter copies of the WAV files played, by (path, percent). PlaySound
# reads a sound in memory while it plays, so a copy is kept, not built anew.
_quieter: dict[tuple[str, int], bytes] = {}
_QUIETER_KEEP = 64


def play_sound_file(path: str, volume: int = 100) -> bool:
    """Start the WAV file at *path* and return at once (Windows only). One
    sound plays at a time: this one stops any sound before it. *volume* is
    percent of the recording; 0 plays nothing."""
    if not _load_play_sound():
        return False
    if volume >= 100:
        return _play_named(path, SND_FILENAME)
    if volume <= 0:
        _play_sound(None, None, 0)                 # stop what plays, as a new sound would
        return True
    key = (path, volume)
    data = _quieter.get(key)
    if data is None:
        try:
            with open(path, "rb") as file:
                data = scaled_wav(file.read(), volume)
        except OSError:
            return False
        if len(_quieter) >= _QUIETER_KEEP:
            _quieter.pop(next(iter(_quieter)))
        _quieter[key] = data
    pointer = ctypes.cast(ctypes.c_char_p(data), ctypes.c_void_p)
    return bool(_play_sound(pointer, None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT))


def play_alert_sound(sound: str = AppSettings.SCO_ALERT_SOUND_DEFAULT) -> bool:
    """Start the alert sound (an ``AppSettings.SCO_ALERT_SOUNDS`` name: a
    Windows sound by alias, a recorded voice from its file, and the chime for
    "default" or an unknown name) and return at once (Windows only)."""
    global _chime
    if not _load_play_sound():
        return False
    for name, kind in ((WINDOWS_ALERT_SOUNDS.get(sound), SND_ALIAS),
                       (voice_sound_path(sound), SND_FILENAME)):
        if name is not None:
            return _play_named(name, kind)
    if _chime is None:
        _chime = alert_chime_wav()
    pointer = ctypes.cast(ctypes.c_char_p(_chime), ctypes.c_void_p)
    return bool(_play_sound(pointer, None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT))


def _default_alerts() -> set[str]:
    return {name for name in ALERTS
            if AppSettings.SCO_OPTION_SETTING[AppSettings.SCO_ALERT_PREFIX + name][1]}


class ScanLabelWindow(QWidget):
    """Click-through label that shows the decoded signature.

    A decode with a watched mineral or salvage sets off the alerts switched
    on (``set_alerts``): the glow, a bright text colour and bigger text last
    while it shows, and ``flash()`` blinks it when it is first read.
    """

    def __init__(self):
        super().__init__(None, _OVERLAY_FLAGS
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._colors = DEFAULT_OVERLAY_COLORS
        self._alerts = _default_alerts()
        self._size = AppSettings.SCO_LABEL_SIZE_DEFAULT
        self._anchor: Optional[QPoint] = None
        self.watched = False
        self.glowing = False
        self._flash_left = 0
        self._flash_on = False
        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(FLASH_MS)
        self._flash_timer.timeout.connect(self._flash_tick)
        self._glow = QGraphicsDropShadowEffect(self._label)
        self._glow.setOffset(0, 0)
        self._glow.setEnabled(False)
        self._label.setGraphicsEffect(self._glow)
        self._pulse = QVariantAnimation(self)
        self._pulse.setDuration(GLOW_PULSE_MS)
        self._pulse.setStartValue(0.0)
        self._pulse.setKeyValueAt(0.5, 1.0)
        self._pulse.setEndValue(0.0)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(self._on_pulse)
        self._restyle()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(GLOW_MARGIN, GLOW_TOP_MARGIN, GLOW_MARGIN, GLOW_MARGIN)
        layout.addWidget(self._label)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_text(self, text: str, anchor: QPoint, watched: bool = False,
                  hold_ms: int = LABEL_HOLD_MS) -> None:
        """Show *text* centred under *anchor*: the middle of the box's top
        edge sits on that point (screen coordinates). *watched* (a watched
        mineral or salvage) sets off the lasting alerts. It goes *hold_ms*
        after the last call."""
        self._label.setText(text)
        self._anchor = QPoint(anchor)
        self.set_watched(watched)
        self._place()
        self.show()
        self._hide_timer.start(hold_ms)

    def anchor(self) -> Optional[QPoint]:
        """The point the label is centred under (its last ``show_text``), or None."""
        return QPoint(self._anchor) if self._anchor is not None else None

    def set_colors(self, colors: OverlayColors) -> None:
        """The overlay theme (#715): the label's colours, and the accent the
        glow pulses in. The alert colour stays the same in every theme."""
        self._colors = colors
        self._restyle()

    def set_alerts(self, alerts) -> None:
        """The ``ALERTS`` switched on (the Overlay tab's)."""
        self._alerts = set(alerts)
        self._sync_glow()
        if "flash" not in self._alerts:
            self._stop_flash()
        self._restyle()
        self._place()

    def set_text_size(self, size: str) -> None:
        """One of ``AppSettings.SCO_LABEL_SIZES``."""
        self._size = size if size in LABEL_SIZE_SCALE else AppSettings.SCO_LABEL_SIZE_DEFAULT
        self._restyle()
        self._place()

    def set_watched(self, watched: bool) -> None:
        if watched == self.watched:
            return
        self.watched = watched
        if not watched:
            self._stop_flash()
        self._sync_glow()
        self._restyle()
        self._place()

    def flash(self) -> None:
        """Blink the label FLASH_TOGGLES times, when the flash alert is on
        and it shows a watched target."""
        if not self.watched or "flash" not in self._alerts:
            return
        self._flash_left = FLASH_TOGGLES
        self._flash_on = False
        self._flash_tick()
        self._flash_timer.start()

    def _flash_tick(self) -> None:
        if self._flash_left <= 0:
            self._stop_flash()
            return
        self._flash_left -= 1
        self._flash_on = not self._flash_on
        self._restyle()

    def _stop_flash(self) -> None:
        self._flash_timer.stop()
        self._flash_left = 0
        if self._flash_on:
            self._flash_on = False
            self._restyle()

    def _sync_glow(self) -> None:
        glowing = self.watched and "glow" in self._alerts
        if glowing == self.glowing:
            return
        self.glowing = glowing
        self._glow.setEnabled(glowing)
        if glowing:
            self._pulse.start()
        else:
            self._pulse.stop()

    def _font_points(self) -> float:
        base = QGuiApplication.font().pointSizeF()
        points = (base if base > 0 else 9.0) * LABEL_SIZE_SCALE[self._size]
        if self.watched and "bigger" in self._alerts:
            points *= ALERT_TEXT_SCALE
        return points

    def _restyle(self) -> None:
        c = self._colors
        border = c.accent
        text = ALERT_COLOR if self.watched and "color" in self._alerts else c.text
        background = rgba(c.background, DRAWER_ALPHA)
        if self._flash_on:
            # The flash swaps the colours and keeps every size, so nothing moves.
            text, background = c.background, rgba(ALERT_COLOR, 235)
        self._label.setStyleSheet(
            f"QLabel {{ color: {text}; background: {background};"
            f" border: {2 if self.glowing else 1}px solid {border}; border-radius: 4px;"
            f" padding: 2px 8px; font-weight: bold; font-size: {self._font_points():.1f}pt; }}"
        )

    def _place(self) -> None:
        """Size to the text and centre under the anchor again."""
        if self._anchor is None:
            return
        self.adjustSize()
        self.move(self._anchor.x() - self.width() // 2, self._anchor.y() - GLOW_TOP_MARGIN)

    def _on_pulse(self, value: float) -> None:
        low, high = GLOW_BLUR
        self._glow.setBlurRadius(low + (high - low) * value)
        color = QColor(self._colors.accent)
        color.setAlpha(int(90 + 165 * value))
        self._glow.setColor(color)

    def hideEvent(self, event):
        self._pulse.stop()
        self._stop_flash()
        super().hideEvent(event)

    def showEvent(self, event):
        if self.glowing:
            self._pulse.start()
        super().showEvent(event)


class LastScan(QFrame):
    """The scan decoder's last result on the Minerals tab (#746): a line in the drawer,
    so that the list keeps its room, and in a window of its own a box to read from
    further off. A watched target has the label's alerts here too, but for the bigger
    text: it flashes, and it is green for the glow as well as for the text color."""

    # It takes another height: its window looks at its size again.
    resized = pyqtSignal()

    # What is round the box's texts, and the size of its result.
    ROOM = (8, 5, 8, 6)
    RESULT_PX = 19

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("scoLastScan")
        self._result, self._note = QLabel(self), QLabel(self)
        self._result.setWordWrap(True)
        self._note.setProperty("role", "secondary")
        self._note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(8)
        self._row.addWidget(self._result, 1)
        self._row.addWidget(self._note)
        self._colors = DEFAULT_OVERLAY_COLORS
        self._alerts = _default_alerts()
        self._last: Optional[tuple[int, list[SignatureMatch]]] = None
        self._sample: Optional[tuple[int, list[SignatureMatch]]] = None
        self.watched = False
        self.roomy = False
        self._tall = 0
        self._flash_left = 0
        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(FLASH_MS)
        self._flash_timer.timeout.connect(self._flash_tick)
        self.set_roomy(False)

    def set_colors(self, colors: OverlayColors) -> None:
        self._colors = colors
        self.redraw()

    def set_alerts(self, alerts) -> None:
        """The ``ALERTS`` switched on (the Overlay tab's)."""
        self._alerts = set(alerts)
        self.redraw()

    def set_scale(self, _scale: float) -> None:
        """Its tab is drawn at another size (``sco_scale``)."""
        self.redraw()

    def set_watched(self, watched: bool) -> None:
        """Whether the last result is a watched target."""
        self.watched = watched
        self.redraw()

    def set_roomy(self, roomy: bool) -> None:
        """The box of a window of its own, or the drawer's line, with the number
        at its end."""
        self.roomy = roomy
        self.redraw()

    def show_scan(self, value: int, matches: list[SignatureMatch], watched: bool) -> None:
        """The decoder read *value*, which may stand for nothing it knows."""
        self._last = value, matches
        self.set_watched(watched)

    def show_sample(self, value: int, matches: list[SignatureMatch]) -> None:
        """Preview Overlay's result, for as long as that shows."""
        self._sample = value, matches
        self.redraw()

    def hide_sample(self) -> None:
        self._sample = None
        self._flash_left = 0
        self.redraw()

    def flash(self) -> None:
        """Blink FLASH_TOGGLES times, with the flash alert on, for a target."""
        if "flash" in self._alerts and (self.watched or self._sample) and self.isVisible():
            self._flash_left = FLASH_TOGGLES + 1
            self._flash_tick()
            self._flash_timer.start()

    def _flash_tick(self) -> None:
        self._flash_left = max(self._flash_left - 1, 0)
        if not self._flash_left:
            self._flash_timer.stop()
        self.redraw()

    def redraw(self) -> None:
        """Its texts, in the language that is set, and its look."""
        c, scale = self._colors, scale_of(self)
        shown, target = self._sample or self._last, bool(self._sample) or self.watched
        if shown is None:
            result, color = tr("sco.cockpit_no_scan"), c.secondary
        else:
            result = format_matches(shown[1])
            color = ALERT_COLOR if target and self._alerts & {"glow", "color"} else c.accent
        self._result.setText(result)
        self._note.setText(f"{shown[0]:,}" if shown else "")
        self._note.setVisible(shown is not None and not self.roomy)
        lit = self._flash_left % 2 == 1         # the colors swapped, every size kept
        ground = rgba(ALERT_COLOR, 235) if lit else rgba(c.accent, faded(c, 18))
        self.setStyleSheet(scaled_css(
            f"QFrame#scoLastScan {{ background: {ground}; border-radius: 3px;"
            f" border: 1px solid {rgba(c.accent, 110)}; }}", scale)
            if self.roomy else f"QFrame#scoLastScan {{ background: {ground}; }}" if lit else "")
        bold = shown is not None
        size = f" font-size: {self.RESULT_PX}px;" if self.roomy and bold else ""
        self._result.setStyleSheet(scaled_css(
            f"QLabel {{ color: {c.background if lit else color};{size}"
            f" font-weight: {'bold' if bold else 'normal'}; }}", scale))
        self.setContentsMargins(*(scaled_px(length, scale) for length in self.ROOM)
                                if self.roomy else (0, 0, 0, 0))
        self._row.activate()
        if self.sizeHint().height() != self._tall:
            self._tall = self.sizeHint().height()
            self.resized.emit()


def switched_on() -> dict[str, bool]:
    """The Overlay tab's switches, by their names, as the overlay goes by them."""
    options = {name: AppSettings.get_sco_option(name) for name in AppSettings.SCO_OPTION_SETTING}
    # There is no Controls tab without Enable game controls, whatever its own switch
    # says (a settings backup carries that one). With Enable tablet tabs on overlay on, the
    # cockpit's pages take its place, and Ship's and Player's.
    prefix = AppSettings.SCO_DRAWER_SECTION_PREFIX
    options[prefix + CONTROLS_TAB] &= AppSettings.get_sco_game_controls()
    advanced = (AppSettings.get_sco_read_telemetry()
                and AppSettings.get_sco_advanced_telemetry())
    for names, on in ((COCKPIT_FOR, not advanced), (PAGES, advanced)):
        for name in names:
            options[prefix + name] &= on
    return options


def _picture_file(folder: str, path) -> str:
    """The file of a picture on the cockpit's pages: a ship's top view, or a
    maker's logo by its name."""
    if folder == "sco_logos":
        from src.utils.resource_path import get_resource_path
        return str(get_resource_path(f"{sco_themes.LOGOS_DIR}/{path}"))
    return str(path)


def drawer_edge(position: str, lies: bool = False) -> str:
    """The screen edge a drawer position docks to: its side, or the top or
    bottom edge for the two centre positions and for a corner where it *lies*
    in landscape."""
    vertical, _, horizontal = position.partition("_")
    if horizontal == "center" or lies:
        return BOTTOM if vertical == "bottom" else TOP
    return LEFT if horizontal == "left" else RIGHT


def least_panel_width() -> int:
    """As narrow as the docked drawer's panel gets: what the texts of the app's
    language need."""
    return AppSettings.SCO_DRAWER_LEAST_WIDTHS.get(current_language(), DRAWER_PANEL_WIDTH)


@dataclass(frozen=True)
class DrawerSize:
    """How large the docked drawer opens (5.0.0, the Overlay tab's Overlay
    height and Overlay width): its panel's width, and its height in percent of
    the screen's, at a *side* and at the top or bottom *center*, where it lies
    over the middle of the view."""
    width: int = DRAWER_PANEL_WIDTH
    side: int = AppSettings.SCO_DRAWER_HEIGHT_DEFAULT
    center: int = AppSettings.SCO_DRAWER_HEIGHT_CENTER_DEFAULT
    # Whether it opens in landscape (#780) along the top and the bottom, and the
    # width and the height it has then.
    landscape: bool = AppSettings.SCO_LANDSCAPE_DEFAULT
    lying_width: int = AppSettings.SCO_LANDSCAPE_WIDTH_DEFAULT
    lying_height: int = AppSettings.SCO_LANDSCAPE_HEIGHT_DEFAULT

    @classmethod
    def saved(cls) -> DrawerSize:
        """As the player set it. One narrower than the app's language needs is
        kept for the languages that have room, and is as narrow as it can be."""
        return cls(max(AppSettings.get_sco_drawer_width(), least_panel_width()),
                   AppSettings.get_sco_drawer_height("middle_right"),
                   AppSettings.get_sco_drawer_height("top_center"),
                   AppSettings.get_sco_landscape(),
                   AppSettings.get_sco_landscape_width(), AppSettings.get_sco_landscape_height())

    def lies(self, position: str) -> bool:
        """Whether a drawer docked at *position* opens in landscape."""
        return self.landscape and AppSettings.can_sco_drawer_lie(position)

    def edge(self, position: str) -> str:
        """The screen edge a drawer docked at *position* has its tabs on."""
        return drawer_edge(position, self.lies(position))

    def panel(self, position: str, screen: QSize, tabs: QSize) -> QSize:
        """The panel's size with *tabs* beside it, docked at *position* on a
        *screen* with that much room: never past the screen, never too short for
        a page and, at a side, never shorter than the tabs, which can be many."""
        at_side = self.edge(position) in (LEFT, RIGHT)
        width, percent, least = (
            self.width, self.side if at_side else self.center, DRAWER_LEAST_HEIGHT)
        if self.lies(position):
            width, percent = self.lying_width, self.lying_height
            least = (NARROW_LANDSCAPE_LEAST_HEIGHT if min(width, screen.width()) < LANDSCAPE_NARROW
                     else LANDSCAPE_LEAST_HEIGHT)
        height = max(screen.height() * percent // 100, min(least, screen.height()))
        if at_side:
            return QSize(min(width, screen.width() - tabs.width()),
                         max(height, tabs.height()))
        return QSize(min(width, screen.width()),
                     min(height, screen.height() - tabs.height()))


def qt_round(value: float) -> int:
    """Qt 6's qRound: a half rounds away from zero (Python's round() takes it
    to even)."""
    return int(value + math.copysign(0.5, value))


def device_start(start: int, origin: int, factor: float) -> int:
    """The device pixel where a window starting at logical *start* begins, as
    Qt places it on a screen whose top-left is *origin* (the same in logical
    and device pixels) at *factor* device pixels per logical one."""
    return origin + qt_round((start - origin) * factor)


def device_end(start: int, length: int, origin: int, factor: float) -> int:
    """The device pixel just past a window *length* logical pixels long that
    starts at logical *start* (see ``device_start``): Qt scales the position
    from the screen's top-left and the size separately, rounding each."""
    return device_start(start, origin, factor) + qt_round(length * factor)


MONITOR_DEFAULTTONULL = 0
CURSOR_SHOWING = 0x1
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
WS_EX_LAYERED = 0x80000
# The name Qt gives a tooltip's window (QTipLabel).
TOOLTIP_OBJECT_NAME = "qtooltip_label"


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Rect(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _Rect), ("rcWork", _Rect),
                ("dwFlags", ctypes.c_ulong)]


class _CursorInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("flags", ctypes.c_ulong),
                ("hCursor", ctypes.c_void_p), ("ptScreenPos", _Point)]


_overlay_user32 = None


def _user32():
    """user32 with the overlay's calls typed on a private copy (the monitors,
    the window in front, the pointer, the drawer's own style), None off
    Windows."""
    global _overlay_user32
    if _overlay_user32 is None and sys.platform == "win32":
        from ctypes import wintypes
        _overlay_user32 = private_user32({
            "MonitorFromPoint": ([_Point, wintypes.DWORD], wintypes.HMONITOR),
            "MonitorFromRect": ([ctypes.POINTER(_Rect), wintypes.DWORD], wintypes.HMONITOR),
            "GetMonitorInfoW": ([wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)], wintypes.BOOL),
            "GetForegroundWindow": ([], wintypes.HWND),
            "GetClassNameW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetWindowTextW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetCursorInfo": ([ctypes.POINTER(_CursorInfo)], wintypes.BOOL),
            "GetWindowLongPtrW": ([wintypes.HWND, ctypes.c_int], ctypes.c_ssize_t),
            "SetWindowLongPtrW": ([wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t],
                                  ctypes.c_ssize_t),
        })
    return _overlay_user32


def _window_text(read, hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    read(hwnd, buf, len(buf))
    return buf.value


def is_game_window(hwnd: int, user32=None) -> bool:
    """Whether window *hwnd* is Star Citizen's: its class, or its title when
    the class is another. Only Windows is asked, never the game. False off
    Windows or for no window."""
    user32 = user32 or _user32()
    if not user32 or not hwnd:
        return False
    return (_window_text(user32.GetClassNameW, hwnd) == GAME_WINDOW_CLASS
            or _window_text(user32.GetWindowTextW, hwnd) == GAME_WINDOW_TITLE)


def game_in_front(user32=None) -> bool:
    """Whether Star Citizen's window is the one in front (``is_game_window``).
    False off Windows or with nothing in front."""
    user32 = user32 or _user32()
    if not user32:
        return False
    return is_game_window(user32.GetForegroundWindow(), user32)


def pointer_hidden(user32=None) -> bool:
    """Whether Windows says the mouse pointer is hidden. With Star Citizen in
    front that means the player is aiming, with no pointer to click anything
    with: the game hides its pointer while aiming but lets it run over the
    whole screen, so a shot fired as it crossed the drawer took the game's
    focus (player report, 2026-11-16). The game shows its pointer when the
    player holds F or opens the mobiGlas, which is when the drawer is
    clicked, and Windows says it is hidden while aiming even over the drawer
    (both measured in game). False off Windows or when Windows does not say."""
    user32 = user32 or _user32()
    if not user32:
        return False
    info = _CursorInfo()
    info.cbSize = ctypes.sizeof(_CursorInfo)
    if not user32.GetCursorInfo(ctypes.byref(info)):
        return False
    return not info.flags & CURSOR_SHOWING


_warned_not_layered = False


def set_click_through(hwnd: int, on: bool, user32=None) -> bool:
    """Let every click on window *hwnd* through to the window below (*on*),
    or take clicks again: its ``WS_EX_TRANSPARENT`` style. Windows leaves a
    window with that style out of the hit test only when it is layered too
    (measured): the drawer is, as a see-through frameless Qt window, and a
    window that is not gets a warning once rather than a layer set here,
    since Qt draws a layered window itself. Written only when it changes, so
    it can be asked every tick and puts the style back should anything clear
    it. False off Windows or with no window."""
    global _warned_not_layered
    user32 = user32 or _user32()
    if not user32 or not hwnd:
        return False
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    if on and not style & WS_EX_LAYERED and not _warned_not_layered:
        _warned_not_layered = True
        logger.warning("SCO: the drawer's window is not layered, so clicks cannot pass "
                       "through it to the game")
    wanted = style | WS_EX_TRANSPARENT if on else style & ~WS_EX_TRANSPARENT
    if wanted != style:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, wanted)
    return True


def native_work_area(screen, user32=None) -> Optional[tuple[int, int, int, int]]:
    """*screen*'s work area (the monitor less the taskbar) in native pixels,
    as (left, top, right, bottom) with right and bottom just past it, or None
    off Windows or when Windows has no monitor there. Qt on Windows keeps a
    screen's top-left in native pixels, so its monitor is the one at that
    point. Only monitors are asked about, never the game."""
    user32 = user32 or _user32()
    if not user32:
        return None
    corner = screen.geometry().topLeft()
    monitor = user32.MonitorFromPoint(_Point(corner.x(), corner.y()), MONITOR_DEFAULTTONULL)
    if not monitor:
        return None
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(_MonitorInfo)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    work = info.rcWork
    return work.left, work.top, work.right, work.bottom


def monitor_at(left: int, top: int, right: int, bottom: int, user32=None) -> bool:
    """Whether any monitor shows part of the native-pixel rectangle (right
    and bottom just past it). Only monitors are asked about, never the game.
    True off Windows, where nothing says otherwise."""
    user32 = user32 or _user32()
    if not user32:
        return True
    return bool(user32.MonitorFromRect(ctypes.byref(_Rect(left, top, right, bottom)),
                                       MONITOR_DEFAULTTONULL))


def within_device_pixels(screen, x: int, y: int, width: int, height: int) -> tuple[int, int]:
    """*x* and *y* moved back by whole logical pixels until the window, as Qt
    puts it in device pixels, ends inside the right and bottom of *screen*'s
    work area, wherever a monitor (or this one's taskbar) lies beyond that
    edge. Qt rounds a window's position and size separately, so flush with
    the right edge in logical pixels a drawer ended one device pixel past it
    at 125% and 150%, on the monitor beyond. With no monitor beyond, that
    pixel shows nowhere, and moving back would hand the screen's last pixel,
    where a pointer pushed to the edge clicks, to the window below. At 100%,
    off Windows, or when Windows names no work area, *x* and *y* stay as they
    are (at 100% a logical pixel is a device pixel)."""
    factor = screen.devicePixelRatio()
    if factor == 1:
        return x, y
    native = native_work_area(screen)
    if native is None:
        return x, y
    origin, area = screen.geometry().topLeft(), screen.availableGeometry()
    right, bottom = native[2], native[3]
    if (device_end(x, width, origin.x(), factor) > right
            and monitor_at(right, device_start(y, origin.y(), factor),
                           right + 1, device_end(y, height, origin.y(), factor))):
        while x > area.x() and device_end(x, width, origin.x(), factor) > right:
            x -= 1
    if (device_end(y, height, origin.y(), factor) > bottom
            and monitor_at(device_start(x, origin.x(), factor), bottom,
                           device_end(x, width, origin.x(), factor), bottom + 1)):
        while y > area.y() and device_end(y, height, origin.y(), factor) > bottom:
            y -= 1
    return x, y


def outline_distance(shape: QPainterPath, point: QPointF) -> float:
    """How far *point* lies from the outline of *shape*, a polygon."""
    corners = list(shape.toFillPolygon())
    px, py = point.x(), point.y()
    nearest = math.inf
    for a, b in zip(corners, corners[1:] + corners[:1]):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        length2 = dx * dx + dy * dy
        t = 0.0 if not length2 else max(
            0.0, min(1.0, ((px - a.x()) * dx + (py - a.y()) * dy) / length2))
        nearest = min(nearest, math.hypot(px - a.x() - t * dx, py - a.y() - t * dy))
    return nearest


def close_tooltips() -> None:
    """Close a showing tooltip at once. A tooltip is a window of its own
    (Qt's QTipLabel), which takes clicks, and Qt hides it only 0.3 s after
    the pointer leaves (``QToolTip.hideText`` waits as long), so one left up
    as the player starts aiming could take a shot."""
    for widget in QApplication.topLevelWidgets():
        if widget.objectName() == TOOLTIP_OBJECT_NAME and widget.isVisible():
            widget.close()


def left_press_coming(message) -> bool:
    """Whether the ``WM_MOUSEACTIVATE`` in *message* (a ``wintypes.MSG``)
    comes before a left button press: its lParam's high word names the
    click."""
    return (message.lParam >> 16) & 0xFFFF == WM_LBUTTONDOWN


class PressPin(QObject):
    """Holds one press on *window* where it was pressed (#642, see
    PIN_PRESS_WAIT_MS). ``arm()`` comes before the press of a click that
    takes focus from Star Citizen: while its left button is held no move
    reaches the pressed widget, and its release reaches it at the press's own
    place. A tab stays a click, a button still clicks, a title or a size grip
    stays put and a slider keeps its value. The app's events are watched only
    from ``arm()`` until that release, ``disarm()`` or PIN_PRESS_WAIT_MS with
    no press. A press whose release goes elsewhere (a popup it opened, such as
    a drop-down's list, takes it) is let go when the popup shows or another
    press comes, so it never holds a later press."""

    _MOUSE_EVENTS = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                     QEvent.Type.MouseButtonRelease)

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self._armed = False
        # The widget the press reached and where, None until it comes.
        self._pressed: Optional[QWidget] = None
        self._press_at = QPointF()
        self._press_global = QPointF()
        self._press_wait = QTimer(self)
        self._press_wait.setSingleShot(True)
        self._press_wait.setInterval(PIN_PRESS_WAIT_MS)
        self._press_wait.timeout.connect(self._no_press)

    @property
    def armed(self) -> bool:
        return self._armed

    def arm(self) -> None:
        self._pressed = None
        self._press_wait.start()
        if not self._armed:
            self._armed = True
            QApplication.instance().installEventFilter(self)

    def disarm(self) -> None:
        self._press_wait.stop()
        self._pressed = None
        if self._armed:
            self._armed = False
            QApplication.instance().removeEventFilter(self)

    def _no_press(self) -> None:
        if self._pressed is None:
            self.disarm()

    def _passed_on(self, watched, event) -> bool:
        """Whether a press reaching *watched* is the pinned press handed on.
        Qt hands a press the pressed widget ignores on to each of its parents
        in turn, as a copy at the same place on the desktop (within a pixel,
        as the copy may round it). Any other press is a new one: the pressed
        widget's own, one on a parent somewhere else, or one in another
        window."""
        if sip.isdeleted(self._pressed) or watched is self._pressed:
            return False
        return (watched.isAncestorOf(self._pressed)
                and (event.globalPosition() - self._press_global).manhattanLength() < 2)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        kind = event.type()
        if kind not in self._MOUSE_EVENTS or not isinstance(watched, QWidget):
            return False
        if self._pressed is not None and (
                QApplication.activePopupWidget() is not None
                or (kind == QEvent.Type.MouseButtonPress
                    and not self._passed_on(watched, event))):
            # The press opened a popup (a drop-down's list), which takes its
            # release, or a new press came, in any window: the pinned press
            # is over, so the pin lets go rather than hold a later press.
            self.disarm()
            return False
        if watched.window() is not self._window:
            return False
        left = Qt.MouseButton.LeftButton
        if self._pressed is None:
            if kind == QEvent.Type.MouseButtonPress and event.button() == left:
                self._pressed = watched
                self._press_at = event.position()
                self._press_global = event.globalPosition()
                self._press_wait.stop()
            return False
        if kind == QEvent.Type.MouseMove:
            if event.buttons() & left:
                return True                 # the game's jump, held back
            self.disarm()                   # the release went elsewhere
            return False
        if kind != QEvent.Type.MouseButtonRelease or event.button() != left:
            return False
        pressed, at, at_global = self._pressed, self._press_at, self._press_global
        self.disarm()
        if sip.isdeleted(pressed):
            return False
        QApplication.sendEvent(pressed, QMouseEvent(
            QEvent.Type.MouseButtonRelease, at, at_global, left, event.buttons(),
            event.modifiers()))
        return True


def _arc(path: QPainterPath, center: tuple[float, float], radius: float,
         end: tuple[float, float]) -> None:
    """Counter-clockwise arc from the path's current point to ``end``."""
    cx, cy = center
    start = path.currentPosition()
    a0 = math.degrees(math.atan2(cy - start.y(), start.x() - cx))
    a1 = math.degrees(math.atan2(cy - end[1], end[0] - cx))
    path.arcTo(cx - radius, cy - radius, 2 * radius, 2 * radius, a0, (a1 - a0) % 360)


def _polyline(path: QPainterPath, *points: tuple[float, float], close: bool = False) -> None:
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    if close:
        path.closeSubpath()


def _minerals_icon() -> QPainterPath:
    """A cut gem seen from the side."""
    path = QPainterPath()
    _polyline(path, (7, 4), (17, 4), (21, 9), (12, 20), (3, 9), close=True)
    _polyline(path, (3, 9), (21, 9))
    _polyline(path, (12, 20), (9, 9), (12, 4), (15, 9), close=True)
    return path


def _crafting_icon() -> QPainterPath:
    """An open-ended wrench, head top right."""
    path = QPainterPath()
    path.moveTo(14.7, 6.3)
    _arc(path, (12.84, 9.84), 4, (9.3, 11.7))
    _polyline(path, (9.3, 11.7), (4, 17), (7, 20), (12.3, 14.7))
    _arc(path, (14.16, 11.16), 4, (17.7, 9.3))
    for point in ((15.2, 11.8), (12.8, 11.2), (12.2, 8.8), (14.7, 6.3)):
        path.lineTo(*point)
    return path


def _finder_icon() -> QPainterPath:
    """A magnifying glass, handle bottom right: the item finder."""
    path = QPainterPath()
    path.addEllipse(QPointF(10, 10), 6, 6)
    _polyline(path, (14.5, 14.5), (20, 20))
    return path


def _commodity_icon() -> QPainterPath:
    """Two arrows passing each other: buy here, sell there."""
    path = QPainterPath()
    _polyline(path, (4, 8), (19, 8))
    _polyline(path, (15, 4), (19, 8), (15, 12))
    _polyline(path, (20, 16), (5, 16))
    _polyline(path, (9, 12), (5, 16), (9, 20))
    return path


# The Crafting section's sub-tabs (4.0.0), in their order under its search
# box: Blueprints (owned checkboxes; once a drawer tab of its own), Search
# (a mineral lists what it goes into, an item what it needs) and Craft (the
# crafting order, once the Order tab). Crafting's one Overlay tab switch
# shows all three.
CRAFTING_BLUEPRINTS = "blueprints"
CRAFTING_SEARCH = "search"
CRAFTING_CRAFT = "craft"
CRAFTING_MODES = (CRAFTING_BLUEPRINTS, CRAFTING_SEARCH, CRAFTING_CRAFT)
# The Minerals section's sub-tabs (5.0.0): Scan, the minerals and the scan
# decoder, and Resolver, whether the ship's lasers break the rock.
MINERALS_SCAN = "scan"
MINERALS_BREAK = "break"
MINERALS_MODES = (MINERALS_SCAN, MINERALS_BREAK)
# What the one search box says on each sub-tab.
CRAFTING_PLACEHOLDERS = {
    CRAFTING_BLUEPRINTS: "sco.drawer_search_placeholder",
    CRAFTING_SEARCH: "sco.crafting_search_placeholder",
    CRAFTING_CRAFT: "sco.order_search_placeholder",
}

# Drawer sections in handle order, each with its icon on a 24-unit grid.
SECTION_ICONS = {
    MINERALS: _minerals_icon,
    "crafting": _crafting_icon,
    "finder": _finder_icon,
    "commodity": _commodity_icon,
    # What the player earned this session (5.0.0), from the telemetry's wallet.
    EARNINGS_TAB: earnings_icon,
    # The game telemetry tabs (#636), icons in sco_telemetry.
    "ship": ship_icon,
    "player": player_icon,
    # A few of the ship's controls (4.1.0), while Enable game controls is on.
    CONTROLS_TAB: controls_icon,
    # The cockpit's pages (4.1.0, sco_cockpit), in place of the three above with
    # Enable tablet tabs on overlay on.
    **{name: partial(icon_path, name) for name in PAGES},
    "info": info_icon,
}


def drawer_panel_style(colors: OverlayColors) -> str:
    """The drawer panel's look, for the ``QFrame#scoDrawerPanel`` that holds
    the sections and everything in it: an accent outline round the fill that
    ``PanelFrame`` paints. A detached tab's window (#631) wears it too. A maker theme's
    font (#715) is on the text tabs too, not only when checked."""
    tab_font = colors.heading_css() if colors.heading_font else ""
    return cards_style(colors) + f"""
            QFrame#scoDrawerPanel {{
                background: transparent;
                border: 1px solid {colors.accent};
            }}
            QLabel, QCheckBox {{ color: {colors.text}; background: transparent; }}
            QLabel[role="secondary"] {{ color: {colors.secondary}; }}
            QLineEdit {{
                color: {colors.text}; background: {rgba(colors.background, 120)};
                placeholder-text-color: {colors.secondary};
                border: 1px solid {colors.secondary}; border-radius: 4px; padding: 2px {BOX_END}px;
            }}
            QListWidget, QTreeWidget {{ color: {colors.text}; }}
            QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
            QLabel:disabled {{ color: {colors.secondary}; }}
            QToolButton {{ color: {colors.text}; background: transparent; border: none; }}
            QListWidget::item:selected, QTreeWidget::item:selected {{
                background: {rgba(colors.accent, 60)}; color: {colors.text};
            }}
            QPushButton {{
                color: {colors.text}; background: transparent;
                border: 1px solid {colors.secondary}; border-radius: 4px; padding: 2px 8px;
            }}
            QPushButton:hover {{ border-color: {colors.accent}; color: {colors.accent}; }}
            QPushButton:disabled {{
                color: {rgba(colors.secondary, 150)}; border-color: {rgba(colors.secondary, 110)};
            }}
            QPushButton[active="true"] {{ border-color: {colors.accent}; color: {colors.accent}; }}
            QPushButton#scoSubTab {{
                border: 1px solid {colors.accent}; border-radius: 0; padding: 2px 4px; {tab_font}
            }}
            QPushButton#scoSubTab[edge="mid"], QPushButton#scoSubTab[edge="last"] {{
                border-left: none;
            }}
            QPushButton#scoSubTab[edge="first"] {{
                border-top-left-radius: 4px; border-bottom-left-radius: 4px;
            }}
            QPushButton#scoSubTab[edge="last"] {{
                border-top-right-radius: 4px; border-bottom-right-radius: 4px;
            }}
            QPushButton#scoSubTab:checked, QPushButton#scoSubTab:checked:hover {{
                background: {colors.accent}; color: {colors.background};
                {colors.heading_css()}
            }}
            QPushButton#scoSubTab:disabled {{ border-color: {rgba(colors.accent, 110)}; }}
            QPushButton#scoSubTab:checked:disabled {{
                background: {rgba(colors.secondary, 60)}; color: {colors.secondary};
            }}
    """


class SectionTabBar(QWidget):
    """The drawer's handles: one tapered tab per section, stacked along the
    screen edge with the tall side against it. Neighbouring tabs overlap at
    their tapered ends, and the open section's tab is drawn last so it sits
    in front. A click on a tab (pressed and let go without moving off it)
    emits ``clicked`` with its section name. A tab in ``draggable`` can be
    held and dragged instead (#631): past the system's drag distance it
    emits ``drag_moved`` with the pointer's place on the desktop as it goes,
    and ``drag_dropped`` where it is let go, never ``clicked``."""

    clicked = pyqtSignal(str)
    drag_moved = pyqtSignal(str, QPoint)
    drag_dropped = pyqtSignal(str, QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.colors = DEFAULT_OVERLAY_COLORS
        # The closed tabs' fill alpha (the Transparency, #634); the open
        # tab is inverted and solid (DRAWER_HANDLE_SELECTED_ALPHA).
        self.alpha = DRAWER_ALPHA
        self.sections: list[str] = list(SECTION_ICONS)
        self.current: Optional[str] = None
        self.edge = RIGHT
        self._icons = {name: make() for name, make in SECTION_ICONS.items()}
        # The tabs that can be dragged off, the tab pressed and where, and
        # whether that press has become a drag.
        self.draggable: set[str] = set()
        self._pressed: Optional[str] = None
        self._press_at = QPoint()
        self._dragging = False
        self._resize()

    def set_edge(self, edge: str) -> None:
        self.edge = edge
        self._resize()

    def set_sections(self, sections: list[str]) -> None:
        """Show these tabs: the drawer's own in ``SECTION_ICONS`` order, then
        any other with an icon of its own (``add_icon``, the Layouts tab) in
        the order given."""
        self.sections = ([name for name in SECTION_ICONS if name in sections]
                         + [name for name in sections
                            if name not in SECTION_ICONS and name in self._icons])
        self._resize()

    def add_icon(self, name: str, icon: QPainterPath) -> None:
        """The icon for a tab that is not a section (the Layouts tab)."""
        self._icons[name] = icon

    def set_current(self, name: Optional[str]) -> None:
        self.current = name
        self.update()

    def _resize(self) -> None:
        n = len(self.sections)
        length = n * DRAWER_HANDLE_HEIGHT - max(n - 1, 0) * DRAWER_HANDLE_OVERLAP
        if self.edge in (LEFT, RIGHT):
            self.setFixedSize(DRAWER_HANDLE_WIDTH, length)
        else:
            self.setFixedSize(length, DRAWER_HANDLE_WIDTH)
        self.update()

    def _to_edge(self) -> QTransform:
        """Maps the right-edge drawing below onto this bar's edge."""
        w = DRAWER_HANDLE_WIDTH
        if self.edge == LEFT:
            return QTransform(-1, 0, 0, 1, w, 0)
        if self.edge == TOP:
            return QTransform(0, -1, 1, 0, 0, w)
        if self.edge == BOTTOM:
            return QTransform(0, 1, 1, 0, 0, 0)
        return QTransform()

    @staticmethod
    def _tab_top(index: int) -> float:
        return index * (DRAWER_HANDLE_HEIGHT - DRAWER_HANDLE_OVERLAP)

    def _tab_shape(self, index: int) -> QPainterPath:
        """Tab ``index`` as drawn on the right edge: tall side right."""
        w, h, top = DRAWER_HANDLE_WIDTH, DRAWER_HANDLE_HEIGHT, self._tab_top(index)
        tab = QPainterPath()
        _polyline(tab, (w - 0.5, top + 0.5), (0.5, top + h * DRAWER_HANDLE_TAPER),
                  (0.5, top + h * (1 - DRAWER_HANDLE_TAPER)), (w - 0.5, top + h - 0.5),
                  close=True)
        return tab

    def _paint_order(self) -> list[int]:
        """Back to front: the open section's tab last."""
        indices = range(len(self.sections))
        return sorted(indices, key=lambda i: self.sections[i] == self.current)

    def tab_at(self, pos: QPointF) -> Optional[str]:
        """The section whose tab is in front at ``pos`` (widget coordinates).
        A point on no tab but within ``DRAWER_HANDLE_HIT_SLACK`` of one (its
        painted outline) counts for the tab whose outline is nearest, the one
        in front on a tie, so a click on any painted pixel opens something."""
        to_local, _ = self._to_edge().inverted()
        point = to_local.map(QPointF(pos))
        front_to_back = list(reversed(self._paint_order()))
        for i in front_to_back:
            if self._tab_shape(i).contains(point):
                return self.sections[i]
        nearest, nearest_distance = None, math.inf
        for i in front_to_back:
            distance = outline_distance(self._tab_shape(i), point)
            if distance < nearest_distance:
                nearest, nearest_distance = i, distance
        if nearest_distance > DRAWER_HANDLE_HIT_SLACK:
            return None
        return self.sections[nearest]

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = self.tab_at(event.position())
            self._press_at = event.position().toPoint()
            self._dragging = False

    def mouseMoveEvent(self, event):
        if self._pressed is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if (not self._dragging and self._pressed in self.draggable
                    and (event.position().toPoint() - self._press_at).manhattanLength()
                    >= QApplication.startDragDistance()):
                self._dragging = True
                self.setToolTip("")
                close_tooltips()
            if self._dragging:
                self.drag_moved.emit(self._pressed, event.globalPosition().toPoint())
            return
        name = self.tab_at(event.position())
        self.setToolTip(tr(f"sco.section_{name}") if name else "")

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        name, dragging = self._pressed, self._dragging
        self._pressed, self._dragging = None, False
        if name is None:
            return
        if dragging:
            self.drag_dropped.emit(name, event.globalPosition().toPoint())
        else:
            self.clicked.emit(name)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        to_edge = self._to_edge()
        p.setTransform(to_edge)
        for i in self._paint_order():
            name = self.sections[i]
            selected = name == self.current
            tab = self._tab_shape(i)
            # The open tab is inverted: accent fill, icon in the background
            # colour. The others take the panel's colour at the Transparency.
            bg = QColor(self.colors.accent if selected else self.colors.background)
            bg.setAlpha(DRAWER_HANDLE_SELECTED_ALPHA if selected else self.alpha)
            # Source mode replaces the tab underneath, so an overlap shows
            # only the tab in front instead of both outlines.
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillPath(tab, bg)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            # Closed, every tab is lit; open, only the open section's.
            lit = selected or self.current is None
            colour = QColor(self.colors.accent if lit else self.colors.secondary)
            p.setPen(QPen(colour, DRAWER_HANDLE_SELECTED_PEN if selected else DRAWER_HANDLE_PEN))
            p.drawPath(tab)
            icon = QColor(self.colors.background) if selected else colour
            self._paint_icon(p, to_edge, name, i, icon)
        p.end()

    def _paint_icon(self, p: QPainter, to_edge: QTransform, name: str, index: int,
                    colour: QColor) -> None:
        # The icon's centre follows the tab, but the icon itself stays upright
        # whatever edge the bar is turned to.
        w, h, size = DRAWER_HANDLE_WIDTH, DRAWER_HANDLE_HEIGHT, DRAWER_ICON_SIZE
        centre = to_edge.map(QPointF(w * 0.56, self._tab_top(index) + h / 2))
        scale = size / 24
        p.save()
        p.setTransform(QTransform(scale, 0, 0, scale,
                                  centre.x() - size / 2, centre.y() - size / 2))
        pen = QPen(colour, 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        draw_icon(p, self._icons[name], pen)
        p.restore()


def mineral_tooltip(info: MineralInfo, crafting: CraftingIndex) -> str:
    """Everything known about a mineral: tier, scan signature, locations by
    star system, and how many crafted items use it."""
    lines = [info.name]
    if info.tier:
        lines.append(tr("sco.tooltip_tier", tier=info.tier))
    rs = ore_signature(info.name)
    if rs:
        lines.append(tr("sco.tooltip_signature", base=f"{rs[0]:,}", count=rs[1]))
    for system, locations in locations_by_system(info.locations).items():
        lines.append(f"{system or tr('sco.system_other')}: {', '.join(locations)}")
    key = crafting.material_key_for(info.name)
    if key:
        lines.append(tr("sco.tooltip_used_in", count=len(crafting.items_using(key))))
    return "\n".join(lines)


def location_tooltip(location: str, minerals: dict[str, MineralInfo]) -> str:
    """A location's star system and the minerals found there."""
    lines = [location]
    system = star_system(location)
    if system:
        lines.append(tr("sco.tooltip_system", system=system))
    here = minerals_at(location, minerals)
    if here:
        lines.append(tr("sco.tooltip_minerals_here", minerals=", ".join(here)))
    return "\n".join(lines)


# The X in a drawer's box: how wide its button is, and how much of that is over the
# room that the style sheet leaves at the end of a box.
CLEAR_ROOM, BOX_END = 18, 5


class ClearButton(QAbstractButton):
    """The X at the end of a drawer's box (``draw_clear``). A click on it is one on the
    box, which takes the keyboard, so that the player can type something else."""

    def __init__(self, box: QLineEdit):
        super().__init__(box)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # the box's to have
        self.setCursor(Qt.CursorShape.PointingHandCursor)   # not the box's text one
        self.hide()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            self.setToolTip(tr("overlay.drawer_hotkey_clear"))  # in the language of now
        elif event.type() in (QEvent.Type.Enter, QEvent.Type.Leave):
            self.update()
        return super().event(event)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        colors = colors_of(self)
        draw_clear(self, QColor(colors.accent if self.underMouse() else colors.text))


class DrawerSearch(QLineEdit):
    """A drawer's box to type in. In game the player holds F to move the mouse, so
    F is still down when the drawer gets focus (#523): the box takes focus
    only when clicked, and a held key's repeats type nothing, while a key
    pressed while it has focus types as usual (and a held Backspace repeats).
    An X at its end empties it (``clear_button``), there while it says something,
    but not while that is the game's (``FILLED_IN``).
    Where the text leaves no room for it, such as a number in a narrow landscape,
    it is there only while the mouse is on the box, so it never cuts one off."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.clear_button = ClearButton(self)
        self.clear_button.clicked.connect(self.clear)
        self.textChanged.connect(self._show_clear)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt's name)
        super().setText(text)
        self._show_clear()      # a box filled in with its signals blocked too

    def _show_clear(self) -> None:
        scale = scale_of(self)
        room, margin = (scaled_px(px, scale) for px in (CLEAR_ROOM, CLEAR_ROOM - BOX_END))
        shown = bool(self.text()) and not self.property(FILLED_IN) and (
            self.underMouse() or self._text_room() - margin
            >= self.fontMetrics().horizontalAdvance(self.text()))
        self.clear_button.setVisible(shown)
        self.clear_button.setGeometry(self.width() - 1 - room, 1, room, self.height() - 2)
        if self.textMargins().right() != (margin if shown else 0):
            self.setTextMargins(0, 0, margin if shown else 0, 0)

    def _text_room(self) -> int:
        """How wide a text it shows all of, without the X."""
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        inside = self.style().subElementRect(
            QStyle.SubElement.SE_LineEditContents, option, self)
        return inside.width() - 2 * 2 - 1       # Qt's own margin at both ends, and the cursor

    def event(self, event):
        done = super().event(event)
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave,
                            QEvent.Type.DynamicPropertyChange):         # FILLED_IN
            self._show_clear()
        return done

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        """The same with and without the X, so that typing moves nothing."""
        hint = super().sizeHint()
        return QSize(hint.width() - self.textMargins().right(), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        hint = super().minimumSizeHint()
        return QSize(hint.width() - self.textMargins().right(), hint.height())

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._show_clear()

    def set_scale(self, _scale: float) -> None:
        self._show_clear()

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        text = event.text()
        if event.isAutoRepeat() and text and text.isprintable():
            event.ignore()
            return
        super().keyPressEvent(event)


class AccentLine(QLabel):
    """A line in the theme's accent and heading font."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._css = ""

    def set_colors(self, colors: OverlayColors) -> None:
        self._css = f"color: {colors.accent}; {colors.heading_css()}"
        self.set_scale(scale_of(self))

    def set_scale(self, scale: float) -> None:
        """Its look on a page drawn *scale* times as large (``sco_scale``)."""
        self.setStyleSheet(scaled_css(self._css, scale))


def shops_by_system(locations) -> dict[str, list[ShopLocation]]:
    """Group an item's shops by star system, in :data:`SYSTEM_ORDER` and then
    by name, keeping each system's shops cheapest first; shops UEX places in
    no system go under ``""`` last."""
    grouped: dict[str, list[ShopLocation]] = {}
    for loc in locations:
        grouped.setdefault(loc.system, []).append(loc)
    known = [s for s in SYSTEM_ORDER if s in grouped]
    others = sorted((s for s in grouped if s and s not in SYSTEM_ORDER), key=str.lower)
    return {s: grouped[s] for s in known + others + ([""] if "" in grouped else [])}


def _screen_change_signals(screen: QScreen) -> tuple:
    """The signals a screen sends when the drawer's place on it changes: its
    size in logical pixels (a new resolution or scale) and its work area (the
    taskbar moved, resized or set to hide). A new scale on Windows sends
    geometryChanged and no logicalDotsPerInchChanged, which stays at 96 under
    Qt 6's scaling (measured)."""
    return (screen.geometryChanged, screen.availableGeometryChanged)


class BlueprintDrawer(QWidget):
    """A stack of section tabs on a screen edge (minerals, crafting with its
    blueprints, item finder, ...). A tab opens the see-through panel straight to its section;
    the open section's tab closes it again."""

    owned_toggled = pyqtSignal(str, bool)
    # The Minerals section's scan decoder switch (the Overlay tab's too).
    scan_decoder_toggled = pyqtSignal(bool)
    # The ores (and salvage) ticked in the Minerals section, after every change.
    watched_changed = pyqtSignal(object)
    # The panel opened (True) or closed (False).
    expanded_changed = pyqtSignal(bool)
    # A click is about to give the drawer focus: the window it takes focus
    # from (the game), to be handed it back when the drawer closes. An
    # object, since a window handle can be past a 32-bit int.
    taking_focus = pyqtSignal(object)
    # The Commodity section asks for prices (True: the player's Refresh) and
    # for distances between UEX terminals (a set of pairs).
    commodity_refresh_requested = pyqtSignal(bool)
    commodity_distances_wanted = pyqtSignal(object)
    # The terminal pairs the Item Finder's Nearest sort needs (#652).
    finder_distances_wanted = pyqtSignal(object)
    # The Info section's Executive Hangar timing is stale: read the site.
    hangar_sync_wanted = pyqtSignal()
    # A Ship, Player or Info gear changed which readings show: the whole
    # hidden set (AppSettings.SCO_HIDDEN_READINGS).
    readings_changed = pyqtSignal(object)
    # The player pressed a control on the Controls tab, here or on a tablet:
    # which one, and the choice (game_controls.ACTIONS).
    control_pressed = pyqtSignal(str, str)
    # The Controls tab shows something else than before.
    controls_changed = pyqtSignal()
    # The player clicked on it, whether that sends anything or not.
    controls_used = pyqtSignal()
    # A telemetry frame or a scan came, for the tablet view's cockpit.
    fed = pyqtSignal()
    # The detached tabs or the saved layouts changed (#631): the Overlay
    # tab's list follows.
    layouts_changed = pyqtSignal()
    # The Settings tab was switched on for the first time: its page.
    settings_page_made = pyqtSignal(object)

    def __init__(self, colors: OverlayColors = DEFAULT_OVERLAY_COLORS):
        super().__init__(None, _OVERLAY_FLAGS)
        # Its tabs wide and low, where it docks along the top or the bottom (#780).
        self._landscape = Landscape()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # The game keeps focus while the player hovers, so tooltips must
        # show on an inactive window too.
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self._meta: dict = {}
        self._owned: set = set()
        # Each item's live name, its Tag Builder tag included, by its bare
        # name in any case (``set_tagged_names``), and whether Blueprints and
        # Crafting's Search and Craft show it (the Overlay tab's Show Tag
        # Builder tags).
        self._tagged: dict[str, str] = {}
        self._show_tags = AppSettings.SCO_OPTION_SETTING[AppSettings.SCO_ITEM_TAGS][1]
        self._expanded = False
        # The window in front the last time the pointer moved over the
        # drawer, 0 once it has left: the one a click takes focus from (see
        # nativeEvent).
        self._front_under_pointer = 0
        # Holds a click that takes focus from the game where it was pressed
        # (#642).
        self._press_pin = PressPin(self)
        # The panel's fill alpha, the Overlay tab's Transparency (#634).
        self._alpha = DRAWER_ALPHA
        self._cards_wait = QTimer(self)
        self._cards_wait.setSingleShot(True)
        self._cards_wait.setInterval(CARDS_WAIT_MS)
        self._cards_wait.timeout.connect(lambda: self.apply_colors(self._colors))

        self._handle = SectionTabBar(self)
        self._handle.clicked.connect(self.open_section)
        # Every section of the drawer's own can be dragged off it into a
        # window of its own (#631); Layouts stays.
        self._handle.draggable = set(SECTION_ICONS)
        self._handle.drag_moved.connect(self._on_tab_dragged)
        self._handle.drag_dropped.connect(self._on_tab_dropped)
        self._colors = colors

        # The scan decoder's last results, for the tablet view's Mining page.
        self.scans: deque[Scan] = deque(maxlen=2)
        self._minerals: dict[str, MineralInfo] = {}
        self._crafting = CraftingIndex()
        self._mineral_by_material: dict[str, MineralInfo] = {}

        self._panel = PanelFrame(self)
        self._panel.setFixedWidth(DRAWER_PANEL_WIDTH)
        self._banner = QLabel(self._panel)
        self._banner.setWordWrap(True)
        self._banner.hide()

        # Blueprints (a Crafting sub-tab): owned checkboxes, same set the
        # Blueprint Tracker edits. Its search box is fed from Crafting's box,
        # so it stays hidden.
        bp_page = CardPage()
        self._summary = AccentLine(bp_page)
        self._search = DrawerSearch(bp_page)
        self._search.textChanged.connect(self._render)
        self._owned_only = EndTick(bp_page)
        self._owned_only.toggled.connect(self._render)
        # The Blueprint Tracker tab's filters (#653), behind a Filters button
        # so the list keeps its room. Not saved: each start shows them all.
        self._filters_btn = QPushButton(bp_page)
        self._filters_btn.setCheckable(True)
        self._filters_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._filters_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._filters_btn.toggled.connect(self._on_filters_toggled)
        self._filters_box = QWidget(bp_page)
        grid = StripGrid(self._filters_box)
        grid.setContentsMargins(0, 5, 0, 3)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        self._filter_labels: dict[str, QLabel] = {}
        self._filter_combos: dict[str, QComboBox] = {}
        # Mission across the top, then Type, Class / Size, Grade.
        cells = {"mission": (0, 0, 3)}
        cells.update({attr: (1 + i // 2, (i % 2) * 2, 1)
                      for i, attr in enumerate(FACET_ATTRS)})
        for name, (row, col, span) in cells.items():
            label = QLabel(self._filters_box)
            label.setProperty("role", "secondary")
            combo = CardCombo(self._filters_box)
            combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            combo.view().setFocusPolicy(Qt.FocusPolicy.NoFocus)
            combo.addItem("", None)
            combo.currentIndexChanged.connect(self._on_filter_changed)
            grid.addWidget(label, row, col)
            grid.addWidget(combo, row, col + 1, 1, span)
            self._filter_labels[name] = label
            self._filter_combos[name] = combo
        self._filters_box.hide()
        self._list = ListColumns(bp_page, WrappingTickDelegate(), CellTickDelegate())
        self._list.itemChanged.connect(self._on_item_changed)
        bp_layout = StripBox(bp_page)
        bp_layout.setContentsMargins(0, 0, 0, 0)
        bp_layout.setSpacing(CARD_GAP)
        bp_layout.addWidget(self._search)
        about = CardBox(ruled=True)
        place_on_tablet(AT_SLIM, about)
        owned_row = QHBoxLayout()
        owned_row.setContentsMargins(0, 2, 0, 2)
        owned_row.addWidget(self._summary, 1)
        owned_row.addWidget(self._filters_btn)
        about.addLayout(owned_row)
        about.addWidget(self._owned_only)
        about.addWidget(self._filters_box)
        bp_layout.addLayout(about)
        bp_layout.addWidget(self._list, 1)
        self._search.hide()
        # What to generate, while there is no blueprint data (#627).
        self._bp_note = self._add_note(self._list)

        # Minerals: what mines it, then mineral -> star system -> location. The
        # headings a click folded, and those folded in what a search found.
        self._mineral_groups: dict[str, list[MineralInfo]] = {}
        self._folded: set[str] = set()
        self._folded_in_search: set[str] = set()
        self._mineral_needle = ""
        self._mineral_search, self._mineral_columns, mineral_page = self._search_page(
            self._render_minerals, self._new_mineral_tree)
        self._mineral_tree = self._mineral_columns.tree
        self._watched: set[str] = set()
        self._decoder_check = EndTick(mineral_page)
        self._decoder_check.setChecked(True)
        self._decoder_check.toggled.connect(self.scan_decoder_toggled)
        self._clear_watched_btn = main_button(mineral_page)
        self._clear_watched_btn.clicked.connect(self._clear_watched)
        decoder = CardBox()
        decoder.addWidget(self._decoder_check)
        column = mineral_page.layout()
        assert isinstance(column, StripBox)
        column.insertLayout(1, decoder)
        self.last_scan = LastScan(mineral_page)
        self.last_scan.hide()
        column.insertWidget(2, self.last_scan)
        column.addWidget(self._clear_watched_btn)
        place_on_tablet(AT_BAR, self._mineral_search, decoder)
        place_on_tablet(AT_FOOT, self._clear_watched_btn)
        self.last_scan.resized.connect(self._mineral_columns.refilled)
        self._mineral_note = self._add_note(self._mineral_columns)
        # Minerals has two sub-tabs (5.0.0): Scan is the page above, Resolver
        # the breakability check (sco_mining.py).
        minerals_page = self._build_minerals_page(mineral_page)
        # Crafting: one search box over two sub-tabs (4.0.0). Search: a
        # mineral lists what it goes into, an item what it needs. Craft: a
        # crafting order and everything it needs, the box adding items to it.
        crafting_page = self._build_crafting_page(bp_page)

        # Item Finder (4.0.0): the shops that sell an item, from UEX.
        self._shops: Optional[ShopData] = None
        self._shops_error = ""
        self._finder_search, self._finder_columns, finder_page = self._search_page(
            self._render_finder, self._new_finder_tree)
        self._finder_tree = self._finder_columns.tree
        self._finder_source = QLabel(finder_page)
        self._finder_source.setProperty("role", "secondary")
        self._finder_source.setWordWrap(True)
        finder_page.layout().addWidget(self._finder_source)
        self._build_finder_sort(finder_page)

        # Commodity (4.0.0, #630): where to buy and sell, from UEX.
        self._commodity = CommoditySection()
        self._commodity.refresh_requested.connect(self.commodity_refresh_requested)
        self._commodity.distances_wanted.connect(self.commodity_distances_wanted)
        self._commodity.here_changed.connect(self._on_finder_here_changed)

        # Earnings (5.0.0): MainWindow's EarningsKeeper has the figures.
        self._earnings = EarningsSection()

        # Ship, Player and Info (#636): the game's telemetry feed, which
        # MainWindow hands them (ship, player, info).
        self._ship = ShipSection()
        self._player = PlayerSection()
        self._info = InfoSection()
        self._info.hangar_sync_wanted.connect(self.hangar_sync_wanted)
        # Controls (4.1.0) shows the same feed, and sends the game a press.
        self._controls = ControlsSection()
        self._controls.control_pressed.connect(self.control_pressed)
        self._controls.changed.connect(self.controls_changed)
        self._controls.used.connect(self.controls_used)
        self._game_controls = self._tablet_controls = False
        self._fed_sections = (self._ship, self._controls, self._player, self._info)
        for section in (self._ship, self._player, self._info):
            section.readings_changed.connect(self.readings_changed)
            section.picker_closed.connect(self._on_picker_closed)
        self._picking: Optional[CockpitPage] = None     # whose gear has its list open
        # The cockpit's pages say what those four do, in a layout of their own.
        self._doing = Doing()
        self.doing = ""                         # what the player does, for Auto switch
        self._following = AppSettings.get_sco_follow_me()
        self._came = False              # it opened the page it is on by itself
        # What the player did apart from a fight as that began, or as they picked a tab.
        self._known = ""
        self._feeding = False                   # a telemetry frame is being handed round
        self._in_ship = ""                      # the kind of ship last sat in
        self._hidden_readings = frozenset()     # with the gears, as last told
        # Counts what changed for good on those pages (_draw_afresh), for a tablet. From the
        # clock on, or one that is still open would take the last run's for this one's.
        self.drawn_afresh = round(datetime.now().timestamp() * 1000)
        self._cockpit = {name: CockpitPage(name) for name in PAGES}
        for page in self._cockpit.values():
            page.shown.connect(self.draw_cockpit)
            page.pressed.connect(partial(self._on_page_pressed, page))
            page.used.connect(self.controls_used)
            page.asked.connect(partial(self._on_page_asked, page))
            page.note_closed.connect(self._controls.close_note)
        self._controls.changed.connect(self.draw_cockpit)

        # The tabs pick the page, so the panel only needs a stack of them.
        self._sections = QStackedWidget(self._panel)
        self._section_pages = {
            MINERALS: minerals_page, "crafting": crafting_page, "finder": finder_page,
            "commodity": self._commodity, EARNINGS_TAB: self._earnings,
            "ship": self._ship, CONTROLS_TAB: self._controls,
            "player": self._player, **self._cockpit, "info": self._info}
        # Layouts (#631): the saved layouts of the detached tabs, always the
        # last tab. Imported here because sco_detach imports this module.
        from src.gui.sco_detach import LayoutsPage, layouts_icon
        self._layouts_page = LayoutsPage()
        self._layouts_page.use_requested.connect(self.use_layout)
        self._layouts_page.arrange_requested.connect(
            lambda mode: self.arrange(mode, AppSettings.get_sco_arrange_screen()))
        self._layouts_page.save_requested.connect(self.save_layout)
        self._section_pages[LAYOUTS_TAB] = self._layouts_page
        self._handle.add_icon(LAYOUTS_TAB, layouts_icon())
        # The Settings tab's page (SettingsPage), made once it is switched on.
        self._settings_page = None
        for page in self._section_pages.values():
            self._sections.addWidget(page)
        self._add_strips()
        # The sections dragged off the drawer, each in its window
        # (DetachedSectionWindow), how they were last arranged and on which
        # screen, whether they show (the overlay running with the drawer
        # showing, set_detached_visible) and the ghost a dragged tab shows.
        self._detached: dict = {}
        # Scale tabs with window size when undocked, for those windows and the
        # tablet view.
        self.scale_with_window = False
        self._arrangement = ARRANGE_FREE
        self._arrange_screen = ""
        self._detached_visible = False
        # Whether Star Citizen runs (ScoOverlay._follow_game_screen): while it
        # does not, a detached tab may fill the screen it would float over.
        self._game_running = True
        self._ghost = None
        self._current: Optional[str] = None
        # The section the hotkey opens: the one used last.
        self._last_section: Optional[str] = None
        # The sections switched on (set_sections).
        self._shown: list[str] = [name for name in SECTION_ICONS if name not in PAGES]
        self._show_layouts, self._show_settings = True, False
        self._show_tabs()                       # Layouts after the sections

        panel_layout = QVBoxLayout(self._panel)
        panel_layout.setContentsMargins(*(PANEL_EDGE,) * 4)
        panel_layout.addWidget(self._banner)
        panel_layout.addWidget(self._sections)
        # Nothing but a clicked search box takes the keyboard: activated, the
        # drawer would hand focus to its first widget that takes it, and F,
        # still held in game, then typed into a search box or jumped a list
        # to the entries starting with F (#523). Clicks work without focus.
        self._keep_the_keyboard_off(self._panel)

        self._layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addWidget(self._handle)
        self._layout.addWidget(self._panel)
        # The game's screen (set_screen, from ScoOverlay), where a detached
        # window floats, and the one picked on the Overlay tab to dock to
        # (set_own_screen, "" the game's).
        self._game_screen: Optional[QScreen] = None
        self._own_screen = ""
        # The screen it docks to: the picked one while it is connected, else
        # the game's, or the primary screen while that is None.
        self._screen: Optional[QScreen] = None
        # The screen it last docked to, whose changes it follows: a new scale,
        # resolution or work area docks it again (#583, _follow_screen).
        self._followed_screen: Optional[QScreen] = None
        self._screen_change_timer = QTimer(self)
        self._screen_change_timer.setSingleShot(True)
        self._screen_change_timer.setInterval(SCREEN_CHANGE_DOCK_MS)
        self._screen_change_timer.timeout.connect(self._dock)
        # The size the last dock set, and how many docks in a row a size it
        # did not set has asked for (resizeEvent).
        self._docked_size: Optional[QSize] = None
        self._size_fixes = 0
        # How large it opens (set_open_size).
        self._open_size = DrawerSize()
        app = QGuiApplication.instance()
        if app is not None:
            app.primaryScreenChanged.connect(self._on_primary_screen_changed)
        # Whether clicks pass through to the window below (set_pass_through).
        self.pass_through = False
        self._position = AppSettings.SCO_DRAWER_POSITION_DEFAULT
        self.set_position(self._position)
        self._panel.hide()

        self._banner_timer = QTimer(self)
        self._banner_timer.setSingleShot(True)
        self._banner_timer.timeout.connect(self._banner.hide)
        self.apply_colors(colors)
        self.retranslate_ui()

    def _add_strips(self) -> None:
        """How each tab is laid out in landscape. The cockpit's pages lay
        themselves out for any size."""
        pages = self._section_pages
        self._landscape.add(MINERALS, Strip(pages[MINERALS], Lines(
            pages[MINERALS],
            [[Joined(self._minerals_tab_row, self._minerals_tabs.values())],
             [search_room(self._mineral_search)]],
            mains=[self._mineral_columns],
            tucked=[[self._decoder_check], [self._clear_watched_btn]],
            over=[self.last_scan, self._mineral_note],
            shells=[self._minerals_stack, *self._minerals_pages.values()],
            list_width=SHORT_LIST_WIDTH, pages=self._break.landscape()),
            inner=self._break.side_by_side()))
        filters = Lines(self._filters_box, [
            [label, Room(self._filter_combos[name], FILTER_LEAST, FILTER_MOST)]
            for name, label in self._filter_labels.items()], mains=[])
        self._landscape.add("crafting", Strip(pages["crafting"], Lines(
            pages["crafting"],
            [[Joined(self._crafting_tab_row, self._crafting_tabs.values())],
             [search_room(self._crafting_search)]],
            mains=[self._list, self._crafting_columns, self._order.scroll],
            tucked=[[self._summary], [self._owned_only], [self._filters_btn],
                    [self._order.new_button]],
            over=[self._filters_box, self._bp_note, self._crafting_note],
            shells=[self._crafting_stack, *self._crafting_pages.values()]),
            inner=[(self._filters_box.layout(), filters)], turned=beside(self._order)))
        self._landscape.add("finder", Strip(pages["finder"], Lines(
            pages["finder"],
            [[search_room(self._finder_search, FINDER_MOST)],
             [Joined(self._finder_sort_row, self._finder_sort_buttons.values(),
                     self._finder_sort_label)],
             [self._finder_here_line]],
            mains=[self._finder_columns], under=[self._finder_source])))
        for name in ("commodity", EARNINGS_TAB, "ship", CONTROLS_TAB, "player", "info",
                     LAYOUTS_TAB):
            self._landscape.add(name, pages[name].strip())

    def retranslate_ui(self) -> None:
        """Apply tr() to the fixed texts, then redraw the list and trees,
        whose rows and tooltips are translated too. Called at construction
        and by MainWindow after a language switch."""
        self._search.setPlaceholderText(tr("sco.drawer_search_placeholder"))
        self._owned_only.setText(tr("sco.drawer_owned_only"))
        self._filter_labels["mission"].setText(tr(MISSION_LABEL_KEY))
        for attr in FACET_ATTRS:
            self._filter_labels[attr].setText(tr(FACET_LABEL_KEYS[attr]))
        self._fill_filters()
        self._mineral_search.setPlaceholderText(tr("sco.minerals_search_placeholder"))
        self._crafting_search.setPlaceholderText(tr(CRAFTING_PLACEHOLDERS[self._crafting_mode]))
        for mode, button in self._crafting_tabs.items():
            button.setText(tr(f"sco.crafting_tab_{mode}"))
        self._finder_search.setPlaceholderText(tr("sco.finder_search_placeholder"))
        self._finder_sort_label.setText(tr("sco.commodity_sort"))
        for sort, button in self._finder_sort_buttons.items():
            button.setText(tr(f"sco.finder_sort_{sort}"))
        self._decoder_check.setText(tr("overlay.scan_decoder"))
        self._decoder_check.setToolTip(tr("overlay.scan_decoder_hint"))
        self._clear_watched_btn.setText(tr("sco.clear_watched"))
        for mode, button in self._minerals_tabs.items():
            button.setText(tr(f"sco.minerals_tab_{mode}"))
        self._break.retranslate_ui()
        self.last_scan.redraw()
        self._render()
        self._render_minerals()
        self._render_crafting()
        self._order.retranslate_ui()
        self._render_finder()
        self._commodity.retranslate_ui()
        self._earnings.retranslate_ui()
        for section in self._fed_sections:
            section.retranslate_ui()
        self._draw_afresh()
        self.draw_cockpit()
        self._layouts_page.retranslate_ui()
        if self._settings_page is not None:
            self._settings_page.retranslate_ui()
        self.refresh_layouts()
        for window in self._detached.values():
            window.retranslate_ui()

    @property
    def colors(self) -> OverlayColors:
        return self._colors

    def tablet_pages(self) -> dict:
        """The sections switched on that the tablet view (#654) shows as they
        stand, by name: detached ones too, since a tablet shows the same page.
        Not those the cockpit is there for (``cockpit_pages``)."""
        return {name: self._section_pages[name] for name in self._shown
                if name not in COCKPIT_FOR + PAGES}

    def cockpit_pages(self) -> list[str]:
        """The cockpit's pages (``sco_cockpit.PAGES``) a tablet has: the drawer's
        own with Enable tablet tabs on overlay on, else those about the ship with the
        Ship tab, and On foot with the Player tab."""
        return ([name for name in PAGES if name in self._shown]
                or [name for name in PAGES if ("player" if name == FOOT else "ship")
                    in self._shown])

    def set_controls_allowed(self, on: bool, on_tablet: bool) -> None:
        """Enable game controls on the Overlay tab, and the one for the tablet
        view, which is nothing without the first. Off, a page of the cockpit
        shows how the ship stands and has no control."""
        before = self._game_controls, self._tablet_controls
        self._game_controls, self._tablet_controls = on, on and on_tablet
        if before != (self._game_controls, self._tablet_controls):
            self._draw_afresh()
        self.draw_cockpit()
        self.fed.emit()

    def tablet_may_press(self) -> bool:
        """Whether a tablet may use the game controls."""
        return self._tablet_controls

    # -- the cockpit's pages in the drawer (4.1.0) --------------------------------

    def _draw_afresh(self) -> None:
        """Another language or ship, readings picked with the gear, or the controls on or
        off: how each page is drawn to fit is found again (``CockpitPage.afresh``)."""
        self.drawn_afresh += 1
        for page in self._cockpit.values():
            page.afresh()

    def draw_cockpit(self) -> None:
        """Fill the pages that show, in the drawer or in windows of their own."""
        showing = [page for page in self._cockpit.values() if page.isVisible()]
        if not showing or self._feeding:
            return
        cockpit = Cockpit(self, self._game_controls, _picture_file)
        for page in showing:
            tools = [{"act": FOLLOW, "name": tr("sco.cockpit_follow"), "quiet": True,
                      "on": self._following, "tip": tr("sco.cockpit_follow_tip")}
                     ] if page.name not in self._detached else []       # that shows the one page
            page.show_page(cockpit, tools)

    def _on_page_pressed(self, page: CockpitPage, control: str, choice: str) -> None:
        asks = self._controls.needs(control, choice)
        self._controls.press(control, choice)
        # One pressed again has no page: it is left, and Auto switch goes by the ship.
        if control == "operator" and choice in PAGE_OF_MODE and not asks and self._following:
            self._chosen()                      # also where it is on that page already
            self._follow_to(PAGE_OF_MODE[choice])

    def _on_page_asked(self, page: CockpitPage, act: str) -> None:
        """One of a page's own keys: Auto switch, or the gear."""
        if act == READINGS:
            section = self._player if page.name == FOOT else self._ship
            section.open_picker(page.gear)
            self._picking = page
            return
        self._following = not self._following
        AppSettings.set_sco_follow_me(self._following)
        if self._follow_to(page_for(self.doing)):
            self._came = True
        self.draw_cockpit()

    def _on_picker_closed(self) -> None:
        """The list of a page's gear is gone, also by a click beside it."""
        page, self._picking = self._picking, None
        if page is not None:
            page.let_go()

    @property
    def doing_apart(self) -> str:
        """What the player does apart from a fight (``Doing.apart``)."""
        return self._doing.apart

    def _chosen(self) -> None:
        """The player chose the page it is on. What they do up to now is nothing new."""
        self._came, self._known = False, self.doing_apart

    @property
    def open_on(self) -> Optional[str]:
        """The tab the drawer is open on, or was when it closed."""
        return self._current if self._expanded else self._last_section

    def turn_to(self, name: str) -> bool:
        """The tab *name* in place of the one it is open on or, closed, opens on the
        next time. Returns whether it went there: not where it is already, or to one
        that is switched off or in a window of its own."""
        if name == self.open_on or name not in self._handle.sections:
            return False
        if self._expanded:
            self.open_section(name)
        else:
            self._last_section = name
        return True

    def _follow_to(self, name: str) -> bool:
        """Auto switch: the page *name* in place of the one the drawer is open on.
        Closed, it opens on that page the next time. A tab that is no page of the
        cockpit stays. Returns whether it went there."""
        return self._following and self.open_on in PAGES and self.turn_to(name)

    @property
    def decodes_scans(self) -> bool:
        """Whether the scan decoder is switched on."""
        return self._decoder_check.isChecked()

    def apply_colors(self, colors: OverlayColors) -> None:
        """Restyle the tab and panel, e.g. after the app theme changes."""
        colors = self._colors = replace(colors, cards=self._cards_on(colors))
        for window in getattr(self, "_detached", {}).values():
            window.apply_colors(colors)
        self._handle.colors = colors
        self._handle.update()
        self._summary.set_colors(colors)
        self.last_scan.set_colors(colors)
        set_colors_in(self._panel, colors)
        self._panel.setStyleSheet(drawer_panel_style(colors))
        self._panel.set_fill(colors.background, self._alpha)
        for tree in self._mineral_columns.trees:
            for row in map(tree.topLevelItem, range(tree.topLevelItemCount())):
                if is_heading(row):
                    row.setForeground(0, QColor(colors.accent))
        if self._settings_page is not None:
            self._settings_page.apply_colors(colors)
        for section in (self._earnings, *self._fed_sections, *self._cockpit.values()):
            section.apply_colors(colors_of(section))    # solid cards in a solid window
        if getattr(self, "_finder_tree", None) is not None:
            self._render_finder()   # the market lines' colours (#765)

    def set_panel_alpha(self, alpha: int) -> None:
        """The Overlay tab's Transparency (#634), as an alpha: the panel's
        and the closed tabs' fill, and the detached windows' on the game's
        screen. Text, icons and outlines keep their own colours."""
        if alpha == self._alpha:
            return
        self._alpha = alpha
        self._handle.alpha = alpha
        self._handle.update()
        self._panel.set_fill(self._colors.background, alpha)
        for window in self._detached.values():
            window.set_alpha(alpha)
        if self._cards_on(self._colors) != self._colors.cards:
            self._cards_wait.start()

    def _cards_on(self, _colors: OverlayColors) -> float:
        """How much of the cards' tint shows here."""
        return cards_shown(self._alpha)

    @staticmethod
    def _add_note(above: QWidget) -> QLabel:
        """A hidden note line just above *above*, a section's list or tree,
        on the same page (#627). It is the Craft sub-tab's status style: word
        wrapped in the secondary colour, so a long note wraps inside the
        panel. As a list row it was cut off at the panel's width."""
        page = above.parentWidget()
        note = QLabel(page)
        note.setWordWrap(True)
        note.setProperty("role", "secondary")
        note.hide()
        layout = page.layout()
        layout.insertWidget(layout.indexOf(above), note)
        return note

    @staticmethod
    def _show_note(note: QLabel, key: str, shown: bool) -> None:
        """Show *note* with ``tr(key)`` when *shown*, else hide it."""
        note.setText(tr(key) if shown else "")
        note.setHidden(not shown)

    def _build_minerals_page(self, scan_page: QWidget) -> QWidget:
        """The Minerals section: the Scan and Resolver sub-tabs over their pages.
        Crafting's one switch shows all its sub-tabs, and Minerals' does too."""
        from src.gui.sco_mining import BreakSection
        page = QWidget()
        self._minerals_tab_row, self._minerals_tabs = sub_tab_row(
            page, MINERALS_MODES, self.set_minerals_mode)
        self._break = BreakSection()
        self._minerals_pages = {MINERALS_SCAN: scan_page, MINERALS_BREAK: self._break}
        self._minerals_stack = QStackedWidget(page)
        for mode in MINERALS_MODES:
            self._minerals_stack.addWidget(self._minerals_pages[mode])
        scan_page.layout().setContentsMargins(0, 0, 0, 0)
        layout = StripBox(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_GAP)
        place_on_tablet(AT_BAR, self._minerals_tab_row)
        layout.addWidget(self._minerals_tab_row)
        layout.addWidget(self._minerals_stack, 1)
        self._minerals_mode = MINERALS_SCAN
        self.set_minerals_mode(MINERALS_SCAN)
        return page

    @property
    def minerals_mode(self) -> str:
        """The Minerals sub-tab showing, one of ``MINERALS_MODES``."""
        return self._minerals_mode

    @property
    def break_section(self):
        return self._break

    def set_minerals_mode(self, mode: str) -> None:
        self._minerals_mode = mode
        # Only the sub-tab showing has a say in how large the stack is: the
        # Resolver's controls made the Scan list's window scale with the
        # window's path there, not its size (5.0.0).
        for name, sub_page in self._minerals_pages.items():
            shown = QSizePolicy.Policy.Preferred if name == mode else QSizePolicy.Policy.Ignored
            sub_page.setSizePolicy(shown, shown)
        self._minerals_stack.setCurrentWidget(self._minerals_pages[mode])
        self._minerals_stack.updateGeometry()
        for name, button in self._minerals_tabs.items():
            button.setChecked(name == mode)
        self._landscape.refresh(MINERALS)

    def set_mining_parts(self, parts) -> None:
        """The mining lasers, modules and gadgets the Resolver sub-tab picks
        from (``mining_break.read_mining_parts``)."""
        self._break.set_parts(parts)

    def _build_crafting_page(self, bp_page: QWidget) -> QWidget:
        """The Crafting section: its search box, the Blueprints, Search and
        Craft sub-tabs under it, then the sub-tab's page. Each sub-tab keeps
        its own text in the one box."""
        page = QWidget()
        self._crafting_search = DrawerSearch(page)
        self._crafting_search.textChanged.connect(self._on_crafting_text)
        self._crafting_texts = {mode: "" for mode in CRAFTING_MODES}
        self._crafting_mode = CRAFTING_MODES[0]
        self._crafting_tab_row, self._crafting_tabs = sub_tab_row(
            page, CRAFTING_MODES, self.set_crafting_mode)

        search_page = QWidget()
        self._crafting_columns = TreeColumns(self._new_tree, search_page)
        self._crafting_tree = self._crafting_columns.tree
        search_layout = StripBox(search_page)
        search_layout.setContentsMargins(0, 0, 0, 0)
        search_layout.addWidget(self._crafting_columns, 1)
        self._crafting_note = self._add_note(self._crafting_columns)
        bp_page.layout().setContentsMargins(0, 0, 0, 0)
        # Craft: the order. The section's own search box is fed from this
        # page's box, so it stays hidden.
        self._order = OrderSection()
        self._order.search.hide()
        self._order.watch_requested.connect(self._watch_ores)
        self._order.set_display_name(self.shown_name)
        self._crafting_pages = {
            CRAFTING_BLUEPRINTS: bp_page, CRAFTING_SEARCH: search_page,
            CRAFTING_CRAFT: self._order,
        }
        # The hidden search boxes the one box feeds (Search renders itself).
        self._crafting_feeds = {CRAFTING_BLUEPRINTS: self._search,
                                CRAFTING_CRAFT: self._order.search}
        self._crafting_stack = QStackedWidget(page)
        for mode in CRAFTING_MODES:
            self._crafting_stack.addWidget(self._crafting_pages[mode])

        layout = StripBox(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_GAP)
        place_on_tablet(AT_BAR, self._crafting_tab_row, self._crafting_search)
        layout.addWidget(self._crafting_tab_row)
        layout.addWidget(self._crafting_search)
        layout.addWidget(self._crafting_stack, 1)
        self.set_crafting_mode(self._crafting_mode)
        return page

    @property
    def crafting_mode(self) -> str:
        """The Crafting sub-tab showing, one of ``CRAFTING_MODES``."""
        return self._crafting_mode

    def set_crafting_mode(self, mode: str) -> None:
        """Show the Crafting sub-tab *mode*, the box back to its text there."""
        self._crafting_mode = mode
        self._crafting_stack.setCurrentWidget(self._crafting_pages[mode])
        for name, button in self._crafting_tabs.items():
            button.setChecked(name == mode)
        self._crafting_search.setPlaceholderText(tr(CRAFTING_PLACEHOLDERS[mode]))
        self._crafting_search.setText(self._crafting_texts[mode])
        self._landscape.refresh("crafting")

    def _on_crafting_text(self, text: str) -> None:
        """The Crafting box's text, for the sub-tab showing."""
        self._crafting_texts[self._crafting_mode] = text
        feed = self._crafting_feeds.get(self._crafting_mode)
        if feed is not None:
            feed.setText(text)
        else:
            self._render_crafting()

    def _build_finder_sort(self, page: QWidget) -> None:
        """The Item Finder's Cheapest / Nearest switch under its search box,
        and the line saying where Nearest measures from (#652)."""
        self._finder_sort = AppSettings.get_sco_finder_sort()
        self._finder_telemetry = STATUS_OFF
        self._finder_location: tuple = ()
        self._finder_distances: dict = {}
        self._finder_asked: set = set()
        self._finder_here_key: Optional[Here] = None
        self._finder_sort_label = QLabel()
        self._finder_sort_row, self._finder_sort_buttons = sub_tab_row(
            page, AppSettings.SCO_FINDER_SORTS, self.set_finder_sort, self._finder_sort_label)
        self._finder_here_line = QLabel(page)
        self._finder_here_line.setProperty("role", "secondary")
        self._finder_here_line.setWordWrap(True)
        layout = page.layout()
        assert isinstance(layout, StripBox)
        place_on_tablet(AT_BAR, self._finder_search, self._finder_sort_row)
        layout.insertWidget(1, self._finder_sort_row)
        layout.insertWidget(2, self._finder_here_line)

    @property
    def finder_sort(self) -> str:
        return self._finder_sort

    def set_finder_sort(self, sort: str) -> None:
        """Order the Item Finder's shops cheapest first by system, or nearest
        first (``AppSettings.SCO_FINDER_SORTS``); the choice is saved."""
        if sort not in AppSettings.SCO_FINDER_SORTS:
            return
        if sort != self._finder_sort:
            self._finder_sort = sort
            AppSettings.set_sco_finder_sort(sort)
        self._render_finder()

    def finder_here(self) -> Optional[Here]:
        """Where the Nearest sort measures from: the shop at the game's
        location when telemetry gives one, else the Commodity tab's Location
        (which telemetry fills when it is a trade terminal). One the player
        set there while telemetry gives theirs comes first: they plan ahead."""
        if (self._shops is not None and self._finder_location
                and not self._commodity.plans_from_here()):
            here = self._shops.here_at(self._finder_location)
            if here is not None:
                return here
        terminal = self._commodity.here()
        if terminal is None:
            return None
        return Here(terminal.id, terminal.label(), terminal.place, terminal.system,
                    self._commodity.here_from_game())

    def _on_finder_here_changed(self) -> None:
        """Draw the finder again only when the Nearest sort's place moved."""
        here = self.finder_here()
        if here != self._finder_here_key:
            self._render_finder()
        elif here is None:
            self._render_finder_here(None)      # the reason can be another one now

    def set_finder_distances(self, distances: dict) -> None:
        """Every terminal distance known so far (``update_distances``)."""
        self._finder_distances = dict(distances)
        if self._finder_sort == "nearest":
            self._render_finder()

    def finder_distances_failed(self, pairs) -> None:
        """MainWindow could not get these pairs: let a later open ask again."""
        self._finder_asked -= set(pairs)

    def _ask_finder_distances(self, node: QTreeWidgetItem) -> None:
        """An item opened on the Nearest sort: ask for its shops' distances.
        Only opened items ask, so a search sends no requests by itself."""
        match = node.data(0, Qt.ItemDataRole.UserRole)
        here = self._finder_here_key
        if self._finder_sort != "nearest" or here is None or match is None:
            return
        missing = wanted_pairs(match.locations, here, self._finder_distances) - self._finder_asked
        if missing:
            self._finder_asked |= missing
            self.finder_distances_wanted.emit(missing)

    def _finder_hint(self) -> str:
        """Why there is no place to measure from, and what gives one, by what
        game telemetry is doing. It is on in every case but the first."""
        if self._finder_telemetry == STATUS_OFF:
            return tr("sco.finder_no_location")
        if self._finder_telemetry not in (STATUS_WAITING, STATUS_LIVE):
            return tr("sco.finder_no_telemetry")
        if self._finder_telemetry == STATUS_WAITING or not self._finder_location:
            return tr("sco.finder_waiting")
        if self._shops is None or self._shops.is_empty():
            return ""           # nothing to look the place up in yet, which the page says
        return tr("sco.finder_no_shops_here")

    def _render_finder_here(self, here: Optional[Here]) -> None:
        nearest = self._finder_sort_buttons["nearest"]
        nearest.setEnabled(here is not None)
        nearest.setToolTip("" if here is not None else tr("sco.commodity_sort_nearest_tip"))
        for sort, button in self._finder_sort_buttons.items():
            button.setChecked(sort == ("nearest" if self._finder_sort == "nearest"
                                       and here is not None else "cheapest"))
        if here is None:
            text = self._finder_hint()
        else:
            text = tr("sco.finder_from_game" if here.from_game else "sco.finder_from_here",
                      place=here.label)
        self._finder_here_line.setText(text)
        self._finder_here_line.setVisible(bool(text))

    def _search_page(self, render, make_tree) -> tuple[QLineEdit, TreeColumns, QWidget]:
        page = CardPage()
        search = DrawerSearch(page)
        search.textChanged.connect(render)
        columns = TreeColumns(make_tree, page)
        layout = StripBox(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_GAP)
        layout.addWidget(search)
        layout.addWidget(columns, 1)
        return search, columns, page

    # A section's tree, one for each column a wide window of its own has room
    # for (``TreeColumns``), so every signal is connected here.

    @staticmethod
    def _new_tree(tree: Optional[DrawerTree] = None) -> QTreeWidget:
        tree = tree or DrawerTree()
        tree.setHeaderHidden(True)
        tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        tree.setItemDelegate(EndTickDelegate(tree))
        return tree

    def _new_mineral_tree(self) -> QTreeWidget:
        """Column 1 holds each ore's watch checkbox, against the right edge."""
        tree = self._new_tree(HeadedTree(2))
        tree.setIndentation(GROUP_STEP)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        tree.itemChanged.connect(self._on_mineral_watch_changed)
        tree.itemClicked.connect(self._on_mineral_clicked)
        return tree

    def _new_finder_tree(self) -> QTreeWidget:
        """Shop and place names run long: they wrap inside the column's width
        rather than being cut off."""
        tree = CardTree()
        tree.setHeaderHidden(True)
        tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)         # #523
        tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tree.itemExpanded.connect(self._ask_finder_distances)
        # A mouse click only: a tablet's tap sends itemClicked, and must not
        # open a browser on the game's PC.
        tree.clicked.connect(lambda index, t=tree: self._open_finder_link(t.itemFromIndex(index)))
        return tree

    @staticmethod
    def _open_finder_link(item: Optional[QTreeWidgetItem]) -> None:
        """Find on UEX (#765): open the item's UEX marketplace search."""
        url = item.data(0, FINDER_LINK_ROLE) if item is not None else None
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def set_sections(self, shown) -> None:
        """Show only the sections (``SECTION_ICONS`` names) in *shown*."""
        self._shown = [name for name in SECTION_ICONS if name in shown]
        self._show_tabs()
        if self._current not in self._handle.sections:
            self.close_drawer()
        self._sync_detached_windows()
        self._dock()

    def set_show_layouts(self, on: bool) -> None:
        """Show the Layouts tab after the sections, or not (#646)."""
        self._show_layouts = on
        self._show_tabs()
        if self._current not in self._handle.sections:
            self.close_drawer()

    def set_show_settings(self, on: bool) -> None:
        """Show the Settings tab after Layouts, or not."""
        if on and self._settings_page is None:
            self._make_settings_page()
        self._show_settings = on
        self._show_tabs()
        if self._current not in self._handle.sections:
            self.close_drawer()

    def _make_settings_page(self) -> None:
        """Only for those who switch the tab on: with it, each change of the
        theme or Transparency styles a third more."""
        # Imported here because both import this module.
        from src.gui.overlay_tab_widgets import gear_icon
        from src.gui.sco_settings import SettingsPage
        page = self._settings_page = self._section_pages[SETTINGS_TAB] = SettingsPage()
        page.apply_colors(self._colors)
        self._sections.addWidget(page)
        self._keep_the_keyboard_off(page)
        self._landscape.add(SETTINGS_TAB, page.strip())
        self._handle.add_icon(SETTINGS_TAB, gear_icon())
        self.settings_page_made.emit(page)

    @staticmethod
    def _keep_the_keyboard_off(part: QWidget) -> None:
        """Nothing in *part* but a search box takes the focus."""
        for widget in part.findChildren(QWidget):
            if not isinstance(widget, DrawerSearch):
                widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def refresh_settings_page(self) -> None:
        """A setting was changed elsewhere: the Settings tab shows it."""
        if self._settings_page is not None:
            self._settings_page.refresh()

    def has_sections(self) -> bool:
        """False when every section is switched off. The Settings tab counts
        as one: the player who switches off the last of the others there still
        needs it to get them back."""
        return bool(self._shown) or self._show_settings

    def _show_tabs(self) -> None:
        """The tab bar shows the drawer's own sections switched on and not
        detached, then Layouts and Settings."""
        own = [name for name in self._shown if name not in self._detached]
        last = zip(LAST_TABS, (self._show_layouts, self._show_settings))
        self._handle.set_sections(own + [name for name, on in last if on])

    @property
    def position(self) -> str:
        """Where it docks, one of ``AppSettings.SCO_DRAWER_POSITIONS``."""
        return self._position

    def docked_screen(self) -> QScreen:
        """The screen it docks on: the one picked on the Overlay tab, else the
        game's, or the primary screen."""
        return self._screen or QGuiApplication.primaryScreen()

    # -- detached tabs (#631) ----------------------------------------------

    def _on_tab_dragged(self, name: str, pointer: QPoint) -> None:
        """A tab held and dragged: the ghost of its window follows."""
        if self._ghost is None:
            from src.gui.sco_detach import DropGhost
            self._ghost = DropGhost(self._colors)
        self._ghost.colors = self._colors
        self._ghost.follow(tr(f"sco.section_{name}"), pointer)

    def _on_tab_dropped(self, name: str, pointer: QPoint) -> None:
        """A dragged tab let go: off the drawer, its section leaves it for a
        window dropped there; over the drawer nothing changes."""
        if self._ghost is not None:
            self._ghost.hide()
        if self.over_drawer(pointer):
            return
        from src.gui.sco_detach import DETACHED_DEFAULT_SIZE, DROP_OFFSET
        if self.detach_section(name, QRect(pointer - DROP_OFFSET, DETACHED_DEFAULT_SIZE)):
            self._arrangement = ARRANGE_FREE
            self._save_detached()

    def over_drawer(self, pointer: QPoint) -> bool:
        """Whether *pointer* (global) is on the drawer, or near enough that a
        drop on the narrow closed drawer still counts."""
        from src.gui.sco_detach import OVER_DRAWER_MARGIN
        m = OVER_DRAWER_MARGIN
        return self.isVisible() and self.frameGeometry().adjusted(-m, -m, m, m).contains(pointer)

    def detached_names(self) -> list[str]:
        """The detached sections, in the drawer's order."""
        return [name for name in SECTION_ICONS if name in self._detached]

    def is_detached(self, name: str) -> bool:
        return name in self._detached

    def windows(self) -> list:
        """The overlay's windows with tabs in them: itself, and the detached ones."""
        return [self, *self._detached.values()]

    def detach_section(self, name: str, rect: QRect) -> bool:
        """Move section *name* out of the drawer into a window of its own at
        *rect* (global; moved onto a screen when it is on none). False for a
        section that cannot leave or already has."""
        if name not in SECTION_ICONS or name in self._detached:
            return False
        from src.gui.sco_detach import DetachedSectionWindow, kept_on_screen
        if self._current == name:
            self.close_drawer()
        page = self._section_pages[name]
        self._landscape.release(name)
        self._sections.removeWidget(page)
        if name == MINERALS:
            self.last_scan.set_roomy(True)
        window = DetachedSectionWindow(name, page, self._colors, self._alpha)
        window.set_scaling(self.scale_with_window)
        window.set_game_running(self._game_running)
        window.put_back.connect(self._on_put_back)
        window.dropped.connect(self._on_window_dropped)
        window.placed.connect(self._on_window_placed)
        self._detached[name] = window
        self._place_window(window, kept_on_screen(rect, self.docked_screen()))
        self._show_tabs()
        self._sync_detached_windows()
        self.refresh_layouts()
        self._dock()
        return True

    def attach_section(self, name: str) -> bool:
        """Put section *name* back in the drawer, its tab in its old place."""
        window = self._detached.pop(name, None)
        if window is None:
            return False
        window.hide()
        page = window.take_page()
        if name == MINERALS:
            self.last_scan.set_roomy(False)
        self._sections.addWidget(page)
        page_colors(page)
        self._landscape.take(name)
        window.deleteLater()
        if not self._detached:
            self._arrangement = ARRANGE_FREE
        self._show_tabs()
        self.refresh_layouts()
        self._dock()
        return True

    def set_own_window(self, name: str, own: bool) -> None:
        """Give section *name* a window of its own across from the drawer, or
        put it back in the drawer (the Overlay tab's choice, saved)."""
        from src.gui.sco_detach import new_window_rect
        if own:
            moved = self.detach_section(name, new_window_rect(
                len(self._detached), self.docked_screen(), drawer_edge(self._position)))
        else:
            moved = self.attach_section(name)
        if moved:
            self._arrangement = ARRANGE_FREE
            self._save_detached()

    def attach_all(self) -> None:
        """Every detached section back in the drawer (saved)."""
        for name in list(self._detached):
            self.attach_section(name)
        self._save_detached()

    def _place_window(self, window, rect: QRect) -> None:
        window.place(rect)
        window.set_floating(self._on_game_screen(window.geometry()))

    def _on_game_screen(self, rect: QRect) -> bool:
        """Whether *rect* lies on the screen the overlay works on (the
        game's), where a detached window floats over the game, wherever the
        drawer docks."""
        screen = QGuiApplication.screenAt(rect.center())
        return screen is None or screen is (
            self._game_screen or QGuiApplication.primaryScreen())

    def _on_put_back(self, name: str) -> None:
        if self.attach_section(name):
            self._save_detached()

    def _on_window_dropped(self, name: str, pointer: QPoint) -> None:
        """A window let go after a move by its title: over the drawer it goes
        back in; anywhere else it stays, in the look of the screen it is on."""
        window = self._detached.get(name)
        if window is None:
            return
        if self.over_drawer(pointer):
            self._on_put_back(name)
            return
        window.set_floating(self._on_game_screen(window.geometry()))
        self._arrangement = ARRANGE_FREE
        self._save_detached()

    def _on_window_placed(self, _name: str) -> None:
        self._arrangement = ARRANGE_FREE
        self._save_detached()

    def detached_state(self):
        """The detached sections, their windows' rects and how they were last
        arranged, as ``sco_layouts.DetachedTabs``."""
        tabs, full = {}, set()
        for name in self.detached_names():
            window = self._detached[name]
            r = window.normal_rect()
            tabs[name] = (r.x(), r.y(), r.width(), r.height())
            if window.is_full_screen():
                full.add(name)
        return DetachedTabs(tabs, self._arrangement if tabs else ARRANGE_FREE,
                            self._arrange_screen, full)

    def set_detached_state(self, state) -> None:
        """Detach, place and put back sections as *state* (a
        ``DetachedTabs``) says. Not saved: the caller saves."""
        for name in list(self._detached):
            if name not in state.tabs:
                self.attach_section(name)
        for name, rect in state.tabs.items():
            if name not in SECTION_ICONS:
                continue
            if name in self._detached:
                from src.gui.sco_detach import kept_on_screen
                self._place_window(self._detached[name],
                                   kept_on_screen(QRect(*rect), self.docked_screen()))
            else:
                self.detach_section(name, QRect(*rect))
            # Full screen only off the game's screen (set_full_screen says no
            # on it), and not reported: the caller saves.
            self._detached[name].set_full_screen(name in state.full, report=False)
        self._arrangement = state.arrangement if self._detached else ARRANGE_FREE
        self._arrange_screen = state.screen
        self._sync_detached_windows()
        self.refresh_layouts()

    def arrange(self, mode: str, screen_key: str) -> None:
        """Tile or stack (Single column) the detached windows on the screen
        saved as *screen_key* ("" the game's), and save. One whose tab is
        switched off keeps its place, for when it is back."""
        from src.gui.sco_detach import arranged_state
        names = [name for name in self.detached_names() if name in self._shown]
        if not names:
            return
        self.set_detached_state(arranged_state(
            names, mode, screen_key, self._game_screen, drawer_edge(self._position),
            self.detached_state(), self._screen))
        self._save_detached()

    def layouts(self) -> list:
        """The saved layouts (``sco_layouts.TabLayout``)."""
        return parse_layouts(AppSettings.get_sco_tab_layouts(), set(SECTION_ICONS))

    def use_layout(self, name: str) -> bool:
        """Switch to the saved layout *name*: its tabs out where it saved
        them, every other back in the drawer."""
        layout = find_layout(self.layouts(), name)
        if layout is None:
            return False
        self.set_detached_state(layout.state)
        self._save_detached()
        return True

    def save_layout(self, name: str) -> None:
        """Save the detached tabs as they are now as layout *name*, over one
        of that name."""
        name = layout_name(name)
        if not name:
            return
        layouts = with_layout(self.layouts(), TabLayout(name, self.detached_state()))
        AppSettings.set_sco_tab_layouts(dump_layouts(layouts))
        self.refresh_layouts()
        self.layouts_changed.emit()

    def refresh_layouts(self) -> None:
        """List the saved layouts again on the Layouts tab."""
        self._layouts_page.set_layouts(self.layouts(), bool(self._detached))

    def _save_detached(self) -> None:
        AppSettings.set_sco_detached_tabs(dump_detached(self.detached_state()))
        self.refresh_layouts()
        self.layouts_changed.emit()

    def set_scale_with_window(self, on: bool) -> None:
        """Scale tabs with window size when undocked: a tab in a window of its
        own grows with that window, and on a tablet with its screen
        (``TabletView.meta``). The drawer itself stays as it is."""
        self.scale_with_window = on
        for window in self._detached.values():
            window.set_scaling(on)

    def set_detached_visible(self, visible: bool) -> None:
        """Show the detached windows (the overlay runs with the drawer
        showing) or hide them."""
        self._detached_visible = visible
        self._sync_detached_windows()

    def _sync_detached_windows(self) -> None:
        for name, window in self._detached.items():
            if self._detached_visible and name in self._shown:
                window.set_floating(self._on_game_screen(window.geometry()))
                if not window.isVisible():
                    window.show()
            else:
                window.hide()

    def set_scan_decoder(self, on: bool) -> None:
        """Mirror the scan decoder switch without asking for a change."""
        self._decoder_check.blockSignals(True)
        self._decoder_check.setChecked(on)
        self._decoder_check.blockSignals(False)

    def set_watched(self, ores) -> None:
        """Tick these ores (``ORE_SIGNATURES`` keys), groups (``GROUP_KINDS``)
        and salvage without asking for a change."""
        self._watched = set(ores)
        self._render_minerals()

    def _watch_ores(self, ores) -> None:
        """The Craft sub-tab's Watch minerals: add these ores to the watch list."""
        added = set(ores) - self._watched
        if not added:
            return
        self._watched |= added
        self._render_minerals()
        self.watched_changed.emit(set(self._watched))

    def _clear_watched(self) -> None:
        if not self._watched:
            return
        self._watched.clear()
        self._render_minerals()
        self.watched_changed.emit(set())

    def _on_mineral_watch_changed(self, item: QTreeWidgetItem, column: int) -> None:
        ore = item.data(1, Qt.ItemDataRole.UserRole)
        if column != 1 or not ore:
            return
        if item.checkState(1) == Qt.CheckState.Checked:
            self._watched.add(ore)
        else:
            self._watched.discard(ore)
        self._clear_watched_btn.setEnabled(bool(self._watched))
        self.watched_changed.emit(set(self._watched))

    def set_catalog(self, minerals: dict[str, MineralInfo], crafting: CraftingIndex) -> None:
        """Mining Compendium minerals and the crafting index for the searches."""
        self._mineral_groups = minerals_by_tool(minerals)
        # Every group's heading and rows, folded or not, so that a window keeps
        # its size. Salvage ends the list. With no compendium there is only a note.
        self._mineral_columns.usual_rows = (
            sum(len(group) + bool(tool) for tool, group in self._mineral_groups.items()) + 1
            if minerals else 0)
        self._minerals = dict(minerals)
        self._crafting = crafting
        # Material key -> compendium mineral, linked the same way the mineral
        # tooltips link the other way (CIG spells some differently).
        self._mineral_by_material = {}
        for name, info in self._minerals.items():
            key = crafting.material_key_for(name)
            if key:
                self._mineral_by_material.setdefault(key, info)
        self._render_minerals()
        self._render_crafting()
        self._order.set_catalog(crafting, self._mineral_by_material,
                                lambda info: mineral_tooltip(info, self._crafting))

    def set_shop_data(self, shops: Optional[ShopData], error: str = "") -> None:
        """The Item Finder's shop data (None while none has loaded) and,
        when the last fetch failed, why."""
        self._shops = shops
        self._shops_error = error
        self._render_finder()

    @property
    def commodity(self) -> "CommoditySection":
        return self._commodity

    @property
    def earnings(self) -> EarningsSection:
        return self._earnings

    @property
    def ship(self) -> ShipSection:
        return self._ship

    @property
    def player(self) -> PlayerSection:
        return self._player

    @property
    def info(self) -> InfoSection:
        return self._info

    @property
    def settings_page(self):
        """The Settings tab (``sco_settings.SettingsPage``), or None while it
        was never switched on."""
        return self._settings_page

    @property
    def controls(self) -> ControlsSection:
        return self._controls

    def set_hidden_readings(self, hidden) -> None:
        """The readings hidden on the Ship, Player and Info tabs, and on the
        cockpit's pages."""
        before, self._hidden_readings = self._hidden_readings, frozenset(hidden)
        for section in (self._ship, self._player, self._info):
            section.set_hidden_readings(hidden)
        if self._hidden_readings != before:
            self._draw_afresh()
        self.draw_cockpit()

    def set_telemetry(self, status: str, snapshot) -> None:
        """The game telemetry reader's status and its latest state (#636),
        for the Ship, Controls, Player and Info tabs, and the player's
        location for the Item Finder's Nearest sort (#652)."""
        self._feeding = True                    # the pages are drawn once all of them have it
        try:
            for section in self._fed_sections:
                section.status = status
                section.set_state(snapshot)
        finally:
            self._feeding = False
        ship, player = getattr(snapshot, "ship", None), getattr(snapshot, "player", None)
        self._break.set_vehicle(getattr(ship, "class_name", "") or "")
        if ship is not None and ship.class_name != self._in_ship:
            self._in_ship = ship.class_name
            self._draw_afresh()
        location = tuple(getattr(player, "location", None) or ())
        if (status, location) != (self._finder_telemetry, self._finder_location):
            self._finder_telemetry, self._finder_location = status, location
            self._on_finder_here_changed()
        doing = self._doing.now(ship, player)
        if doing and doing != self.doing:           # the same rules as Follow in taps.js
            fought, self.doing, before = self.doing == FIGHT, doing, self.open_on
            if doing == FIGHT:
                self._known = self.doing_apart
            # A fight that is over takes it back only from where it went by itself.
            stays = fought and doing == self._known and not self._came
            if not stays and self._follow_to(page_for(doing)):
                self._came = True
                self._cockpit[page_for(doing)].takes_over(self._cockpit[before])
        self.draw_cockpit()
        self.fed.emit()

    def note_scan(self, value: int, matches: list[SignatureMatch], watched: bool) -> None:
        """The scan decoder read *value*: kept if it stands for something,
        with where that is found when it can be one mineral alone."""
        if not matches or (self.scans and self.scans[-1].value == value):
            return
        kinds = {match.kind for match in matches}
        places = next((info.locations for name, info in self._minerals.items()
                       if kinds == {ore_key(name)}), ())
        self.scans.append(Scan(value, tuple(format_matches(matches).splitlines()), watched,
                               tuple(places)))
        self.draw_cockpit()
        self.fed.emit()

    def set_tagged_names(self, tagged: dict) -> None:
        """Each item's live name with its Tag Builder tag, ``{bare name:
        tagged name}`` (``blueprint_meta.build_blueprint_metadata``'s
        *tagged_names*). Shown in Blueprints and Crafting (Search and Craft) while
        ``set_show_tags`` is on."""
        new = {name.casefold(): value for name, value in tagged.items()}
        if new == self._tagged:
            return
        self._tagged = new
        self._redraw_names()

    def set_show_tags(self, on: bool) -> None:
        """Show item names with their Tag Builder tags (the Overlay tab's switch)."""
        if on == self._show_tags:
            return
        self._show_tags = on
        self._redraw_names()

    def shown_name(self, name: str) -> str:
        """*name* as Blueprints and Crafting (Search and Craft) show it: with its Tag
        Builder tag while tags are shown and the item has one, else as it is.
        Owned names, saved orders and Copy keep the bare name."""
        if not self._show_tags:
            return name
        return self._tagged.get(name.casefold()) or name

    def _matches(self, needle: str, name: str) -> bool:
        """A search finds the bare name, and its tag while tags are shown."""
        return needle in name.lower() or needle in self.shown_name(name).lower()

    def _redraw_names(self) -> None:
        self._render()
        self._render_crafting()
        self._order.set_display_name(self.shown_name)

    def set_items(self, meta: dict, owned: set) -> None:
        """Replace the list contents: ``{name: BlueprintItem}`` + owned names."""
        self._meta = dict(meta)
        self._owned = set(owned)
        self._fill_filters()
        self._render()
        self._order.set_owned(self._owned)

    def notify_new(self, names: list[str]) -> None:
        """Flash the names of blueprints the live log watcher just found."""
        if not names:
            return
        self._banner.setText(tr("sco.drawer_new_blueprints", names=", ".join(names)))
        self._banner.show()
        self._banner_timer.start(NEW_BLUEPRINT_BANNER_MS)

    def open_section(self, name: str) -> None:
        """A tab click: open the drawer on ``name``, or close it when ``name``
        is already the open section."""
        if self._expanded and self._current == name:
            self.close_drawer()
            return
        if name != self.open_on:
            self._chosen()
        self._current = self._last_section = name
        self._sections.setCurrentWidget(self._section_pages[name])
        self._set_expanded(True)

    def open_last_section(self) -> None:
        """Open on the section used last, or the first one shown (the hotkey)."""
        shown = self._handle.sections
        if not shown:
            return
        self.open_section(self._last_section if self._last_section in shown else shown[0])

    def is_open(self) -> bool:
        return self._expanded

    def close_drawer(self) -> None:
        self._current = None
        self._set_expanded(False)

    def _set_expanded(self, expanded: bool) -> None:
        was = self._expanded
        self._expanded = expanded
        self._panel.setVisible(expanded)
        self._handle.set_current(self._current)
        self._dock()
        if expanded != was:
            self.expanded_changed.emit(expanded)

    def show_docked(self) -> None:
        self._dock()
        self.show()

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        # Qt hands a press to the child under it by a rectangle that stops a
        # pixel short of the child's right and bottom edges (QWidget.childAt),
        # so above 100% the tab bar's outermost line of device pixels reaches
        # the drawer itself. Windows sends a click there to the drawer, which
        # takes focus, so that pixel opens its tab too (found in review).
        handle = self._handle.geometry()
        if (event.button() == Qt.MouseButton.LeftButton
                and QRectF(handle).contains(event.position())):
            name = self._handle.tab_at(event.position() - QPointF(handle.topLeft()))
            if name:
                self._handle.clicked.emit(name)

    def set_pass_through(self, on: bool) -> None:
        """Let every click through to the window below, the game (*on*), or
        take clicks again. Set on the window's own style (``set_click_through``),
        where it holds through the drawer opening, closing, docking again and
        a hide and show: Qt's WindowTransparentForInput, set on the shown
        window and cleared again, left it letting clicks through (measured).
        A tooltip still showing as clicks start passing through is closed."""
        if on and not self.pass_through:
            close_tooltips()
        self.pass_through = on
        for window in self._detached.values():
            window.set_pass_through(on)
        # Only a real Windows window has the style. The offscreen platform the
        # tests run on gives made-up ids, which must never reach user32.
        if QGuiApplication.platformName() == "windows":
            set_click_through(int(self.winId()), on)

    def window_to_hand_back(self) -> int:
        """The window to give focus back to when the drawer closes: the one in
        front now, or, with none in front (Windows mid-click) or the drawer
        itself (a hand-back Windows refused), the one noted while the pointer
        is over the drawer. Never the drawer itself."""
        front = foreground_window()
        if front and front != int(self.winId()):
            return front
        return self._front_under_pointer

    def nativeEvent(self, event_type, message):  # noqa: N802 (Qt's name)
        """Name the window a click takes focus from in ``taking_focus``.
        Windows asks before a click activates the drawer
        (``WM_MOUSEACTIVATE``), but by then it has taken focus from the window
        in front (in game GetForegroundWindow gave none), so that window is
        noted while the pointer moves over the drawer (``WM_MOUSEMOVE``). A
        left click that takes focus from Star Citizen is pinned where it is
        pressed (``PressPin``, #642). Qt then handles each message as before,
        so a click still activates the drawer. Never call
        ``super().nativeEvent()`` here: with PyQt6 6.11 that crashes the app
        when the window shows, and QWidget's own only answers False."""
        if bytes(event_type) == b"windows_generic_MSG" and message:
            msg = wintypes.MSG.from_address(int(message))
            kind = msg.message
            if kind == WM_MOUSEMOVE:
                self._front_under_pointer = self.window_to_hand_back()
            elif kind == WM_MOUSELEAVE:
                self._front_under_pointer = 0
            elif kind == WM_MOUSEACTIVATE:
                left = self.window_to_hand_back()
                self.taking_focus.emit(left)
                if left_press_coming(msg) and is_game_window(left):
                    self._press_pin.arm()
        return False, 0

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        # Windows may send no WM_MOUSELEAVE for a window hidden under the
        # pointer (the overlay stopped or the drawer switched off), so the
        # window noted there is dropped: shown again, a click names none from
        # before. A press still pinned ended with the window.
        self._front_under_pointer = 0
        self._press_pin.disarm()
        super().hideEvent(event)

    def set_position(self, position: str) -> None:
        """Dock to one of ``AppSettings.SCO_DRAWER_POSITIONS``."""
        if position not in AppSettings.SCO_DRAWER_POSITIONS:
            position = AppSettings.SCO_DRAWER_POSITION_DEFAULT
        self._position = position
        edge = self.edge
        self._handle.set_edge(edge)
        # Open, the panel lies against the screen edge with the handle on
        # its inner side; closed, only the handle shows, on the edge.
        direction = {
            RIGHT: QBoxLayout.Direction.LeftToRight,
            LEFT: QBoxLayout.Direction.RightToLeft,
            TOP: QBoxLayout.Direction.BottomToTop,
            BOTTOM: QBoxLayout.Direction.TopToBottom,
        }[edge]
        self._layout.setDirection(direction)
        sideways = edge in (LEFT, RIGHT)
        # Along the top or the bottom both start at the corner it is docked in, so
        # that a tab stays under the pointer as it opens.
        along = {"left": Qt.AlignmentFlag.AlignLeft, "right": Qt.AlignmentFlag.AlignRight}.get(
            position.partition("_")[2], Qt.AlignmentFlag.AlignHCenter)
        self._layout.setAlignment(
            self._handle, Qt.AlignmentFlag.AlignVCenter if sideways else along)
        # Many tabs along the top or the bottom are wider than the panel.
        self._layout.setAlignment(
            self._panel, Qt.AlignmentFlag(0) if sideways else along)
        self._landscape.set_on(self.lies)
        self._dock()

    @property
    def lies(self) -> bool:
        """Whether it opens in landscape where it is docked (#780)."""
        return self._open_size.lies(self._position)

    @property
    def edge(self) -> str:
        """The edge of the screen its tabs are on."""
        return self._open_size.edge(self._position)

    def set_open_size(self, size: DrawerSize) -> None:
        """Open as large as *size* says. Docked, only the settings change that:
        nothing of the drawer can be dragged to another size."""
        if size != self._open_size:
            turned = size.lies(self._position) != self.lies
            self._open_size = size
            if turned:
                self.set_position(self._position)
            else:
                self._dock()

    def set_game_running(self, running: bool) -> None:
        """Whether Star Citizen runs, for the detached windows' Full screen."""
        self._game_running = running
        for window in self._detached.values():
            window.set_game_running(running)

    def set_screen(self, screen: Optional[QScreen]) -> None:
        """Star Citizen is on *screen* (None: the primary screen). The drawer
        docks there at once, unless another screen is picked for it."""
        self._game_screen = screen
        self._settle_on_screen()

    def set_own_screen(self, monitor: str) -> None:
        """Dock to the screen saved as *monitor* (the Overlay tab's Overlay
        screen, ``sco_detach.monitor_text``, #680), or with "" to the game's.
        The scan decoder and the windows that float over the game stay with
        the game's screen."""
        if monitor != self._own_screen:
            self._own_screen = monitor
            self._settle_on_screen()

    def check_screen(self) -> None:
        """Move off a picked screen that has gone, to the game's, and back once
        it is there again."""
        if self._wanted_screen() is not self._screen:
            self._settle_on_screen()

    def _wanted_screen(self) -> Optional[QScreen]:
        from src.gui.sco_detach import picked_screen, with_twin
        noted = with_twin(self._own_screen)
        if noted != self._own_screen:
            self._own_screen = noted
            AppSettings.set_sco_drawer_screen(noted)
        return picked_screen(noted, self._game_screen)

    def _settle_on_screen(self) -> None:
        self._screen = self._wanted_screen()
        self._size_fixes = 0
        self._dock()
        # A detached window floats over the game only on the game's screen.
        self._sync_detached_windows()

    def _follow_screen(self, screen: QScreen) -> None:
        """Dock again whenever *screen*, the one the drawer docks to, changes
        its size, work area or scale, and stop following the one before
        (#583). Without this the drawer stayed where it was, partly off the
        screen or over the taskbar, until it next opened, closed or moved."""
        if screen is self._followed_screen:
            return
        old, self._followed_screen = self._followed_screen, screen
        if old is not None:
            try:
                signals = _screen_change_signals(old)
            except RuntimeError:
                signals = ()  # Qt deleted the screen, and its connections with it
            for signal in signals:
                try:
                    signal.disconnect(self._on_screen_changed)
                except RuntimeError:
                    pass  # deleted while being let go: its connections went with it
        for signal in _screen_change_signals(screen):
            signal.connect(self._on_screen_changed)

    def _on_screen_changed(self, *_) -> None:
        # Each signal starts the wait again, so one change docks once.
        self._size_fixes = 0
        self._screen_change_timer.start()

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        # A size the last dock did not set. After a new scale Qt can keep the
        # window at its old size in device pixels: a closed drawer, the same
        # size in logical pixels at every scale, then took its dock for a move
        # alone, and Qt resized it to the old device size (22 x 212 became
        # 18 x 170 at 125%), off its edge (measured at 125%, 175% and 225%).
        # Docking again sets the size for real. Only a new screen change starts
        # the count again, so a dock that keeps ending at another size stops.
        # The widget's own size is read, not the event's: a resize the window
        # passes on can carry the size from before it (measured offscreen).
        super().resizeEvent(event)
        if (self._docked_size is not None and self.size() != self._docked_size
                and self._size_fixes < SIZE_FIX_LIMIT):
            self._size_fixes += 1
            self._screen_change_timer.start()

    def _on_primary_screen_changed(self, _screen) -> None:
        # Only the fallback docks to the primary screen. While the overlay
        # runs it names a screen, and its own check follows the game. A new
        # primary screen is a new screen change, so the size fixes start again:
        # with no screen at all for a moment, resizes Qt made then could have
        # used them up.
        if self._screen is None:
            self._size_fixes = 0
            self._screen_change_timer.start()

    def _dock(self) -> None:
        display = self._screen or QGuiApplication.primaryScreen()
        if display is None:
            # No screen at all, for a moment while Windows changes monitors:
            # nothing to dock to. The new primary screen's signal docks it.
            return
        self._follow_screen(display)
        screen = display.availableGeometry()
        edge = self.edge
        vertical, _, horizontal = self._position.partition("_")
        handle = self._handle.size()
        width, height = handle.width(), handle.height()
        if self._expanded:
            panel = self._open_size.panel(self._position, screen.size(), handle)
            self._panel.setFixedWidth(panel.width())
            if edge in (LEFT, RIGHT):
                width, height = width + panel.width(), panel.height()
            else:
                width, height = max(width, panel.width()), height + panel.height()
        x = {"left": screen.x(), "right": screen.right() - width + 1}.get(
            horizontal, screen.x() + (screen.width() - width) // 2)
        if vertical == "top":
            y = screen.y()
        elif vertical == "bottom":
            y = screen.bottom() - height + 1
        else:
            y = screen.y() + (screen.height() - height) // 2
        x, y = within_device_pixels(display, x, y, width, height)
        # Place and size in one step. Resized first, an opening drawer lay
        # mostly on the monitor beyond for a moment, and with that monitor at
        # another scale Qt moved the window there and rescaled it, so the move
        # kept a wrong size (found in review). Qt clamps a geometry to the
        # fixed size, so that is let go for the step and set again after.
        self._docked_size = QSize(width, height)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        self.setGeometry(x, y, width, height)
        self.setFixedSize(width, height)

    def _fill_filters(self) -> None:
        """Refill the filter dropdowns from the blueprints, each as [Any,
        *values], keeping a pick that is still there (else back to Any)."""
        missions, facets = filter_choices(self._meta)
        values = {"mission": missions, **facets}
        for name, combo in self._filter_combos.items():
            prior = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(tr("enhancements.blueprints_facet_any"), None)
            for value in values[name]:
                combo.addItem(mission_display_name(value), value)
            combo.setCurrentIndex(max(0, combo.findData(prior)))
            combo.blockSignals(False)
        self._show_filter_count()

    def filter_picks(self) -> dict:
        """The filters set, ``{"mission" or a FACET_ATTRS name: value}``."""
        return {name: combo.currentData() for name, combo in self._filter_combos.items()
                if combo.currentData() is not None}

    def _show_filter_count(self) -> None:
        """The Filters button: its count and lit while any filter is set,
        its arrow pointing down while the dropdowns show."""
        count = len(self.filter_picks())
        text = tr("sco.drawer_filters_count", count=count) if count else tr("sco.drawer_filters")
        arrow = "\u25be" if self._filters_btn.isChecked() else "\u25b8"
        self._filters_btn.setText(f"{text} {arrow}")
        active = bool(count)
        if self._filters_btn.property("active") != active:
            self._filters_btn.setProperty("active", active)
            self._filters_btn.style().unpolish(self._filters_btn)
            self._filters_btn.style().polish(self._filters_btn)

    def _on_filters_toggled(self, shown: bool) -> None:
        self._filters_box.setVisible(shown and bool(self._meta))
        self._show_filter_count()

    def _on_filter_changed(self, *_args) -> None:
        self._show_filter_count()
        self._render()

    def _render(self) -> None:
        needle = self._search.text().strip().lower()
        owned_only = self._owned_only.isChecked()
        picks = self.filter_picks()
        mission = picks.pop("mission", None)
        self._list.blockSignals(True)
        self._list.clear()
        for name in sorted(self._meta, key=str.lower):
            item_meta = self._meta[name]
            is_owned = name in self._owned
            if owned_only and not is_owned:
                continue
            if needle and not self._matches(needle, name):
                continue
            if not passes_filters(item_meta, mission, picks):
                continue
            # The text is what shows; the bare name, the owned set's, rides along.
            item = QListWidgetItem(self.shown_name(name))
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if is_owned else Qt.CheckState.Unchecked)
            item.setToolTip(self._tooltip(item_meta))
            self._list.addItem(item)
        self._list.blockSignals(False)
        self._list.settle()
        owned, total = owned_progress(self._owned, self._meta)
        self._summary.setText(tr("sco.drawer_summary", owned=owned, total=total))
        self._show_note(self._bp_note, "sco.blueprints_no_data", not self._meta)
        # Nothing to filter until there are blueprints.
        self._filters_btn.setVisible(bool(self._meta))
        self._filters_box.setVisible(bool(self._meta) and self._filters_btn.isChecked())

    @staticmethod
    def _tooltip(item_meta) -> str:
        details = [v for v in (item_meta.type, item_meta.cls, item_meta.size, item_meta.grade) if v]
        lines = [" · ".join(details)] if details else []
        if item_meta.missions:
            lines.append(tr("sco.drawer_missions", count=len(item_meta.missions)))
            missions = sorted(mission_display_name(m) for m in item_meta.missions)
            lines.extend(missions[:TOOLTIP_MAX_MISSIONS])
            if len(missions) > TOOLTIP_MAX_MISSIONS:
                lines.append(tr("sco.drawer_more_missions",
                                count=len(missions) - TOOLTIP_MAX_MISSIONS))
        return "\n".join(lines)

    def _render_minerals(self) -> None:
        self._clear_watched_btn.setEnabled(bool(self._watched))
        self._mineral_columns.clear()
        self._mineral_tree.blockSignals(True)
        try:
            self._fill_mineral_tree()
        finally:
            self._mineral_tree.blockSignals(False)
        self._fold_minerals()

    def _fill_mineral_tree(self) -> None:
        needle = self._mineral_search.text().strip().lower()
        if needle != self._mineral_needle:
            self._mineral_needle = needle
            self._folded_in_search.clear()
        self._show_note(self._mineral_note, "sco.minerals_none", not self._minerals)
        for tool, minerals in self._mineral_groups.items():
            found = [info for info in minerals if needle in info.name.lower()
                     or any(needle in loc.lower() for loc in info.locations)]
            if tool and found:
                heading = QTreeWidgetItem([tr(f"sco.minerals_{tool}")])
                if tool in GROUP_KINDS:             # its gems all scan alike
                    self._add_watch_box(heading, GROUP_KINDS[tool],
                                        tr(f"sco.watch_{tool}_tooltip"))
                self._add_mineral_heading(heading, tool, tool not in self._folds())
            for info in found:
                self._add_mineral(info, opened=bool(needle))
        # Salvage is no mineral, but it has a signature and can be watched too
        # (#523). It ends the list, catalog or not, looking like the headings
        # so that it stands out from what is mined.
        salvage = kind_name(SALVAGE)
        if needle in salvage.lower():
            node = QTreeWidgetItem([salvage])
            base, most = OTHER_SIGNATURES[SALVAGE]
            signature = tr("sco.tooltip_salvage_signature", base=f"{base:,}", count=most)
            node.setToolTip(0, f"{salvage}\n{signature}")
            self._add_watch_box(node, SALVAGE, tr("sco.watch_salvage_tooltip"))
            self._add_mineral_heading(node, SALVAGE, None)

    def _add_mineral(self, info: MineralInfo, opened: bool) -> None:
        node = QTreeWidgetItem([info.name])
        node.setToolTip(0, mineral_tooltip(info, self._crafting))
        # Only an ore the scanner has a signature for can be watched.
        ore = ore_key(info.name)
        if ore:
            self._add_watch_box(node, ore, tr("sco.watch_mineral_tooltip"))
        for system, locations in locations_by_system(info.locations).items():
            sys_node = QTreeWidgetItem([system or tr("sco.system_other")])
            for loc in locations:
                loc_node = QTreeWidgetItem([loc])
                loc_node.setToolTip(0, location_tooltip(loc, self._minerals))
                sys_node.addChild(loc_node)
            node.addChild(sys_node)
        self._mineral_tree.addTopLevelItem(node)
        if opened:
            node.setExpanded(True)
            for i in range(node.childCount()):
                node.child(i).setExpanded(True)

    def _add_mineral_heading(self, row: QTreeWidgetItem, tool: str,
                             open_now: Optional[bool]) -> None:
        """*row* in bold and the accent color, for what *tool* mines, or salvage,
        which has nothing to fold. There is nothing to select on one."""
        set_heading(row, open_now)
        row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        bold = QFont()                                  # its size stays the list's
        bold.setBold(True)
        row.setFont(0, bold)
        row.setForeground(0, QColor(self._colors.accent))
        row.setData(0, Qt.ItemDataRole.UserRole, tool)
        self._mineral_tree.addTopLevelItem(row)

    def _folds(self) -> set[str]:
        """The headings that are folded, a search's own while there is one: it
        starts with everything it found in sight."""
        return self._folded_in_search if self._mineral_needle else self._folded

    def _on_mineral_clicked(self, row: QTreeWidgetItem, column: int) -> None:
        """A click on a heading folds what is under it, or shows it again. One
        on or beside its box is for that."""
        opened = heading_open(row)
        if opened is not None and not (column == 1 and row.data(1, Qt.ItemDataRole.UserRole)):
            self._folds().symmetric_difference_update({row.data(0, Qt.ItemDataRole.UserRole)})
            set_heading(row, not opened)
            self._fold_minerals()

    def _fold_minerals(self) -> None:
        """Hide what is under the folded headings and deal out the rest. A
        search opens what it finds, the whole list is closed."""
        columns, folded = self._mineral_columns, False
        columns.gather()
        for i in range(columns.tree.topLevelItemCount()):
            row = columns.tree.topLevelItem(i)
            if is_heading(row):
                folded = heading_open(row) is False
            else:
                row.setHidden(folded)
        columns.spread(by_rows=bool(self._mineral_needle))

    def _add_watch_box(self, node: QTreeWidgetItem, kind: str, tooltip: str) -> None:
        """The watch checkbox in column 1, for *kind* (a ``SignatureMatch.kind``)."""
        node.setData(1, Qt.ItemDataRole.UserRole, kind)
        node.setCheckState(1, Qt.CheckState.Checked if kind in self._watched
                           else Qt.CheckState.Unchecked)
        node.setToolTip(1, tooltip)

    def _render_crafting(self) -> None:
        needle = self._crafting_texts[CRAFTING_SEARCH].strip().lower()
        tree = self._crafting_tree
        self._crafting_columns.clear()
        self._show_note(self._crafting_note, "sco.crafting_none", not self._crafting.materials)
        if not self._crafting.materials:
            return
        if not needle:
            return
        # A mineral (or other material) matched: what it goes into.
        for key, names in sorted(self._crafting.material_names().items(),
                                 key=lambda kv: kv[1][0].lower()):
            if not any(needle in n.lower() for n in names + [key]):
                continue
            node = QTreeWidgetItem([tr("sco.crafting_used_in", material=names[0])])
            info = self._mineral_by_material.get(key)
            if info is not None:
                node.setToolTip(0, mineral_tooltip(info, self._crafting))
            for category, item in self._crafting.items_using(key):
                child = QTreeWidgetItem([f"{self.shown_name(item)} ({category})"])
                child.setToolTip(0, self._item_tooltip(item, category))
                node.addChild(child)
            tree.addTopLevelItem(node)
            node.setExpanded(True)
        # An item matched: what it needs. materials_for gives each material's
        # first display name, which leads back to its key.
        key_by_name = {names[0]: key for key, names in self._crafting.material_names().items()}
        for item, category in sorted(self._crafting.items().items(), key=lambda kv: kv[0].lower()):
            if not self._matches(needle, item):
                continue
            node = QTreeWidgetItem([tr("sco.crafting_needs", item=self.shown_name(item))])
            node.setToolTip(0, self._item_tooltip(item, category))
            for material in self._crafting.materials_for(item):
                child = QTreeWidgetItem([material])
                info = self._mineral_by_material.get(key_by_name.get(material))
                if info is not None:
                    child.setToolTip(0, mineral_tooltip(info, self._crafting))
                node.addChild(child)
            tree.addTopLevelItem(node)
            node.setExpanded(True)
        self._crafting_columns.spread(by_rows=True)

    def _render_finder(self) -> None:
        tree = self._finder_tree
        self._finder_columns.gather()
        # Items left open stay open when the list is drawn again (a distance
        # came in, or the player moved).
        tops = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
        opened = {top.text(0) for top in tops if top is not None and top.isExpanded()}
        tree.clear()
        shops = self._shops
        here = self.finder_here()
        self._finder_here_key = here
        self._render_finder_here(here)
        nearest = here if self._finder_sort == "nearest" else None
        if shops is None or shops.is_empty():
            self._finder_source.setText(tr("sco.finder_failed") if self._shops_error
                                        else tr("sco.finder_loading"))
            return
        updated = datetime.fromtimestamp(shops.fetched_at).strftime("%Y-%m-%d %H:%M")
        source = tr("sco.finder_source", site=UEX_SITE, updated=updated)
        if self._shops_error:
            source = f"{source}\n{tr('sco.finder_offline')}"
        self._finder_source.setText(source)
        if not self._finder_search.text().strip():
            return
        matches, total = shops.search(self._finder_search.text())
        if not matches:
            tree.addTopLevelItem(QTreeWidgetItem([tr("sco.finder_none")]))
            return
        for match in matches:
            # An item only players sell has no shops to count (#765).
            node = QTreeWidgetItem([
                tr("sco.finder_item", item=match.name, count=len(match.locations))
                if match.locations else tr("sco.finder_market_only", item=match.name)])
            if match.ship:
                # A ship opens to Buy and Rent, each by star system (#633).
                buys = [loc for loc in match.locations if not loc.rent]
                rents = [loc for loc in match.locations if loc.rent]
                lines = [match.name, tr("sco.finder_ship")]
                for key, group_key, locations in (
                        ("sco.finder_buy_line", "sco.finder_buy_group", buys),
                        ("sco.finder_rent_line", "sco.finder_rent_group", rents)):
                    if not locations:
                        continue
                    lines.append(tr(key, price=self._price_range(locations)))
                    group = QTreeWidgetItem([tr(group_key, count=len(locations))])
                    self._add_shops(group, locations, nearest, ship=True)
                    node.addChild(group)
                node.setToolTip(0, "\n".join(lines))
            else:
                lines = [match.name]
                if match.locations:
                    lines.append(self._price_range(match.locations))
                    self._add_shops(node, match.locations, nearest)
                if match.market:
                    lines.append(tr("sco.finder_market_average",
                                    price=f"{market_average(match.market):,.0f}"))
                    self._add_market(node, match)
                node.setToolTip(0, "\n".join(lines))
            node.setData(0, Qt.ItemDataRole.UserRole, match)
            tree.addTopLevelItem(node)
        for i in range(tree.topLevelItemCount()):
            top = tree.topLevelItem(i)
            if top is not None and (len(matches) == 1
                                    or (top.childCount() and top.text(0) in opened)):
                stack = [top]
                while stack:
                    node = stack.pop()
                    if node.childCount():
                        node.setExpanded(True)
                        stack.extend(node.child(i) for i in range(node.childCount()))
        if total > len(matches):
            tree.addTopLevelItem(QTreeWidgetItem([tr("sco.finder_more",
                                                     shown=len(matches), total=total)]))
        self._finder_columns.spread()

    def _add_shops(self, parent: QTreeWidgetItem, locations, here: Optional[Here],
                   ship: bool = False) -> None:
        """An item's shops: by system, cheapest first, or with *here* (the
        Nearest sort, #652) in one list, nearest first, each with its distance."""
        if here is None:
            self._add_shops_by_system(parent, locations, ship)
            return
        for loc, gm in nearest_first(locations, here, self._finder_distances):
            if gm == PENDING:
                distance = tr("sco.finder_distance", gm="…")
            elif gm == UNKNOWN:
                distance = tr("sco.finder_distance", gm=NO_DISTANCE)
            elif here.is_at(loc):
                distance = tr("sco.finder_here")
            else:
                distance = tr("sco.finder_distance", gm=_gm_text(gm if isinstance(gm, float) else None))
            child = QTreeWidgetItem([tr("sco.finder_location_distance", shop=loc.shop,
                                        place=loc.place, price=f"{loc.price:,.0f}",
                                        distance=distance)])
            child.setToolTip(0, self._shop_tooltip(loc, ship))
            parent.addChild(child)

    def _add_shops_by_system(self, parent: QTreeWidgetItem, locations,
                             ship: bool = False) -> None:
        for system, in_system in shops_by_system(locations).items():
            sys_node = QTreeWidgetItem([system or tr("sco.system_other")])
            for loc in in_system:
                child = QTreeWidgetItem([tr("sco.finder_location", shop=loc.shop,
                                            place=loc.place, price=f"{loc.price:,.0f}")])
                child.setToolTip(0, self._shop_tooltip(loc, ship))
                sys_node.addChild(child)
            parent.addChild(sys_node)

    def _add_market(self, parent: QTreeWidgetItem, match: ItemMatch) -> None:
        """An item's player market (#765): its average across the quality
        tiers and their range, each tier in the tooltip, then Find on UEX."""
        tiers = match.market
        group = QTreeWidgetItem([tr("sco.finder_market_group",
                                    listings=self._listings_text(market_listings(tiers)))])
        rows = [group, QTreeWidgetItem([tr("sco.finder_market_average",
                                           price=f"{market_average(tiers):,.0f}")])]
        low, high = market_range(tiers)
        if low != high:
            rows.append(QTreeWidgetItem([tr("sco.finder_price_range",
                                            low=f"{low:,.0f}", high=f"{high:,.0f}")]))
        tip = "\n".join([tr("sco.finder_market_tip", item=match.name)] + [
            tr("sco.finder_market_tier", tier=t.tier, price=f"{t.price:,.0f}",
               listings=self._listings_text(t.listings)) for t in tiers])
        light = QColor(self._colors.background).lightness() > 128
        brush = QBrush(QColor(MARKET_COLOR_ON_LIGHT if light else MARKET_COLOR))
        for row in rows:
            row.setForeground(0, brush)
            row.setToolTip(0, tip)
        link = QTreeWidgetItem([tr("sco.finder_find_on_uex")])
        link.setData(0, FINDER_LINK_ROLE, market_url(match.name))
        link.setForeground(0, QBrush(QColor(self._colors.accent)))
        font = link.font(0)
        font.setUnderline(True)
        link.setFont(0, font)
        link.setToolTip(0, tr("sco.finder_find_on_uex_tip"))
        group.addChildren([*rows[1:], link])
        parent.addChild(group)

    @staticmethod
    def _listings_text(count: int) -> str:
        """How many live listings, or that the price is a 30-day average."""
        if count <= 0:
            return tr("sco.finder_listings_none")
        if count == 1:
            return tr("sco.finder_listings_one")
        return tr("sco.finder_listings", count=f"{count:,}")

    @staticmethod
    def _price_range(locations) -> str:
        prices = [loc.price for loc in locations]
        low, high = min(prices), max(prices)
        if low == high:
            return tr("sco.finder_price", price=f"{low:,.0f}")
        return tr("sco.finder_price_range", low=f"{low:,.0f}", high=f"{high:,.0f}")

    @staticmethod
    def _shop_tooltip(loc: ShopLocation, ship: bool = False) -> str:
        """A shop's full place and price; for a ship, whether it sells or
        rents it (#633)."""
        where = ", ".join(part for part in (loc.place, loc.body, loc.system) if part)
        price = tr("sco.finder_price", price=f"{loc.price:,.0f}")
        if ship:
            price = tr("sco.finder_rent_line" if loc.rent else "sco.finder_buy_line",
                       price=price)
        return "\n".join((loc.shop, where, price))

    def _item_tooltip(self, item: str, category: str) -> str:
        lines = [self.shown_name(item), category]
        materials = self._crafting.materials_for(item)
        if materials:
            lines.append(tr("sco.tooltip_needs", materials=", ".join(materials)))
        return "\n".join(lines)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        name = item.data(Qt.ItemDataRole.UserRole) or item.text()
        checked = item.checkState() == Qt.CheckState.Checked
        if checked:
            self._owned.add(name)
        else:
            self._owned.discard(name)
        self._order.set_owned(self._owned)
        self.owned_toggled.emit(name, checked)


def prune_samples(folder: Path, keep: int = MAX_SAMPLES_KEPT) -> int:
    """Delete all but the newest *keep* crops (``*.png``) in *folder*.

    Returns how many were deleted. A missing folder or a file that can't be
    removed is skipped.
    """
    try:
        crops = sorted(folder.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return 0
    removed = 0
    for old in crops[keep:]:
        try:
            old.unlink()
            removed += 1
        except OSError:
            pass
    return removed


class _SaveSampleTask(QRunnable):
    """Writes one sample crop off the GUI thread, pruning the folder first
    when asked (once per overlay session)."""

    def __init__(self, crop: QImage, target: Path, prune: bool):
        super().__init__()
        self._crop, self._target, self._prune = crop, target, prune

    def run(self) -> None:
        folder = self._target.parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            logger.warning("SCO: could not create the samples folder %s", folder)
            return
        if self._prune:
            prune_samples(folder, MAX_SAMPLES_KEPT - 1)
        # QImage.save reports failure by returning False, not by raising.
        if not self._crop.save(str(self._target)):
            logger.warning("SCO: could not save a digit sample to %s", self._target)


class _ReadTask(QRunnable):
    """Runs a ``SignatureReader`` on one capture off the GUI thread.

    The reader is pure Python and can take 100+ ms on a busy capture (text
    or noise in the scan area), which would stall the windows if it ran
    in the capture timer's slot. ``QImage`` is safe to use from any thread.
    """

    def __init__(self, reader: SignatureReader, image: QImage, region: QRect,
                 done: pyqtSignal, token: int):
        super().__init__()
        self._reader, self._image, self._region = reader, image, region
        self._done, self._token = done, token

    def run(self) -> None:
        try:
            found, failed = self._reader(self._image), False
        except Exception:
            logger.exception("SCO signature reader failed; stopping capture")
            found, failed = None, True
        self._done.emit(self._token, found, failed, self._image, self._region)


def _mouse_button_held() -> bool:
    """Whether a mouse button is down on one of the app's windows (Qt's view)."""
    return QGuiApplication.mouseButtons() != Qt.MouseButton.NoButton


def under_readout(box: QRect, image: QImage, region: QRect) -> tuple[QPoint, int]:
    """Where the label goes for the readout the reader found at *box* in
    *image*, a capture of *region*: the point its top edge is centred on, and
    the digits' height, both in the screen's own (logical) pixels."""
    # The reader works in capture pixels; the screen may be DPI-scaled.
    # Each edge is rounded outward, so the box covers every digit pixel.
    # Rounding x, y, width and height down one by one could end it short
    # of the digits, and the label just below it then covered their bottom
    # row and was blacked out over it in the next capture, so the reads
    # failed (1080 px at 125%, #523).
    scale = region.width() / image.width() if image.width() else 1.0
    left, top = math.floor(box.x() * scale), math.floor(box.y() * scale)
    right = math.ceil((box.x() + box.width()) * scale)
    bottom = math.ceil((box.y() + box.height()) * scale)
    box = QRect(left, top, right - left, bottom - top)
    # Just under the readout, centred on the pin icon and the number together.
    readout = box.adjusted(-round(READOUT_PIN_WIDTH * box.height()), 0, 0, 0)
    return (QPoint(region.x() + readout.center().x(), region.y() + box.bottom() + LABEL_GAP),
            box.height())


def mask_window(image: QImage, region: QRect, window: QWidget) -> None:
    """Black out *window* in *image*, a capture of *region*, so that its own
    text is never read (it can sit over the readout for a moment while the
    head moves)."""
    if not window.isVisible() or not region.width():
        return
    overlap = window.geometry().intersected(region)
    if overlap.isEmpty():
        return
    scale = image.width() / region.width()
    local = overlap.translated(-region.x(), -region.y())
    painter = QPainter(image)
    painter.fillRect(QRect(int(local.x() * scale), int(local.y() * scale),
                           int(local.width() * scale) + 1, int(local.height() * scale) + 1),
                     QColor(0, 0, 0))
    painter.end()


class ScoOverlay(QObject):
    """Owns the overlay windows and the signature capture loop."""

    # (token, reader result, reader raised, capture, capture region); emitted
    # from the reader's pool thread, delivered on the GUI thread.
    _read_done = pyqtSignal(int, object, bool, object, object)

    owned_toggled = pyqtSignal(str, bool)
    scan_decoder_toggled = pyqtSignal(bool)
    watched_changed = pyqtSignal(object)
    # The reader raised and the capture stopped; a restart (stop + start)
    # tries again. MainWindow tells the player, who would see nothing else.
    decoder_failed = pyqtSignal()
    # After each try at the drawer hotkey: "" when it is in use or there is
    # none, else global_hotkey.HOTKEY_TAKEN or HOTKEY_UNSUPPORTED (#523).
    hotkey_problem = pyqtSignal(str)
    # The seconds the sample (show_sample) has left, as each one goes by, and 0
    # once it is gone.
    sample_left = pyqtSignal(int)
    # A press on the Controls tab, for the game (``BlueprintDrawer``'s, once
    # the game has the focus back).
    control_pressed = pyqtSignal(str, str)

    def __init__(self, parent=None, sample_dir: Optional[Path] = None):
        super().__init__(parent)
        self.label = ScanLabelWindow()
        self.drawer = BlueprintDrawer(OverlayColors.from_theme())
        # The overlay theme (#715): the Overlay tab's picks, the class name of
        # the ship the player sits in (Follow my ship), and the theme shown.
        self._theme = sco_themes.THEME_DEFAULT
        self._follow_ship = False
        self._not_in_ship = sco_themes.NOT_IN_SHIP_DEFAULT
        self._vehicle = ""
        self._shown_theme = ""
        self.drawer.owned_toggled.connect(self.owned_toggled)
        self.drawer.scan_decoder_toggled.connect(self.scan_decoder_toggled)
        self.drawer.watched_changed.connect(self._on_watched_changed)
        self.drawer.expanded_changed.connect(self._on_drawer_expanded)
        self.drawer.taking_focus.connect(self._remember_focus)
        self.drawer.control_pressed.connect(self._on_control_pressed)
        self.drawer.controls_used.connect(self._on_controls_used)
        # Presses on the Controls tab waiting for the mouse button to be let
        # go, with the window that took the focus and the one to give it back.
        self._held_presses: list[tuple[str, str]] = []
        self._focus_owed: tuple = (None, 0)
        self._held_for = 0
        self._held_timer = QTimer(self)
        self._held_timer.setSingleShot(True)
        self._held_timer.setInterval(CONTROL_RELEASE_MS)
        self._held_timer.timeout.connect(self._let_the_presses_go)
        self._hotkey = GlobalHotkey(self)
        self._hotkey.activated.connect(self.toggle_drawer)
        self._hotkey_sequence = ""
        # A sequence Windows refused is not tried again until it changes or
        # the overlay restarts, so one start reports it once.
        self._hotkey_refused = ""
        # The window that had focus when the hotkey or a click gave the drawer
        # focus, handed focus back when it closes (the game, so the mouse goes
        # back to it).
        self._focus_before_drawer = 0
        # While the drawer shows: clicks pass through it whenever Star
        # Citizen is in front with its pointer hidden, and the drawer
        # hotkey's keys are checked while it is in front (_sync_pass_through,
        # which also sets the interval, and runs before every start).
        self._pass_through_timer = QTimer(self)
        self._pass_through_timer.timeout.connect(self._sync_pass_through)
        # A hand-back waiting for the mouse button to come up: the window it
        # goes to, how long it has waited, and the timer that looks again.
        self._hand_back_to = 0
        self._hand_back_waited = 0
        self._hand_back_timer = QTimer(self)
        self._hand_back_timer.setSingleShot(True)
        self._hand_back_timer.setInterval(HAND_BACK_CHECK_MS)
        self._hand_back_timer.timeout.connect(self._hand_back_when_released)
        self._sound_alert = False
        self._alert_sound = AppSettings.SCO_ALERT_SOUND_DEFAULT
        self._watched: set[str] = set()
        self._shown_matches: list[SignatureMatch] = []
        self._reader: Optional[SignatureReader] = hud_signature_reader
        self._area = DEFAULT_AREA
        self._paused = False        # the scan area is being set
        self._sample_timer = QTimer(self)
        self._sample_timer.setInterval(1000)
        self._sample_timer.timeout.connect(self._count_sample_down)
        self._sample_seconds = 0        # left of the sample, 0 with none on screen
        self._sample_opened = False     # it opened the drawer, so it closes it
        # The tab the drawer was on before the sample took it to Minerals.
        self._sample_before: Optional[str] = None
        self._sample_dir = sample_dir
        self._save_samples = bool(os.environ.get(SAVE_SAMPLES_ENV))
        self._sampled: set[str] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(CAPTURE_INTERVAL_MS)
        self._timer.timeout.connect(self._capture_once)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._reading = False       # a capture is with the reader
        self._read_token = 0        # bumped on stop, so a late result is dropped
        self._read_done.connect(self._on_read_done)
        self._last_value: Optional[int] = None
        self._shown_value: Optional[int] = None
        self._candidate: Optional[int] = None
        self._candidate_count = 0
        self._running = False
        self._show_label = True
        # Where a scan's result shows (set_result_place), and until when the last one counts
        # as showing where that is not in game.
        self._result_place = AppSettings.SCO_RESULT_PLACE_DEFAULT
        self._on_hud, self._in_tab, self._minerals_on = True, False, True
        self._shown_until = 0.0
        self._show_drawer = True
        # The screen the capture reads and the drawer docks to, unless another
        # is picked for it: Star Citizen's, or the primary screen when the game
        # is not found.
        self._screen: Optional[QScreen] = None
        self._screen_timer = QTimer(self)
        self._screen_timer.setInterval(GAME_SCREEN_CHECK_MS)
        self._screen_timer.timeout.connect(self._follow_game_screen)
        app = QGuiApplication.instance()
        if app is not None:
            app.screenRemoved.connect(self._on_screen_removed)

    def set_options(self, options: dict[str, bool]) -> None:
        """Apply the Overlay tab's switches (``AppSettings.SCO_OPTION_SETTING``
        names; a missing one takes its default). Takes effect at once if
        running."""
        def on(name: str) -> bool:
            return options.get(name, AppSettings.SCO_OPTION_SETTING[name][1])

        self._show_label = on(AppSettings.SCO_SCAN_DECODER)
        self.drawer.set_scan_decoder(self._show_label)
        alerts = {name for name in ALERTS if on(AppSettings.SCO_ALERT_PREFIX + name)}
        self.label.set_alerts(alerts)
        self.drawer.last_scan.set_alerts(alerts)
        self._sound_alert = "sound" in alerts
        self._show_drawer = on(AppSettings.SCO_DRAWER)
        self.drawer.set_sections(
            [name for name in SECTION_ICONS
             if on(AppSettings.SCO_DRAWER_SECTION_PREFIX + name)])
        self.drawer.set_show_layouts(on(AppSettings.SCO_DRAWER_SECTION_PREFIX + LAYOUTS_TAB))
        self.drawer.set_show_settings(on(AppSettings.SCO_DRAWER_SECTION_PREFIX + SETTINGS_TAB))
        self.drawer.set_show_tags(on(AppSettings.SCO_ITEM_TAGS))
        self._minerals_on = self._show_drawer and on(
            AppSettings.SCO_DRAWER_SECTION_PREFIX + MINERALS)
        moved = self._sync_result_place()
        if self._running or self.showing_sample():
            self._sync_windows()
        self._sync_sample(moved)

    def set_result_place(self, place: str) -> None:
        """Where a scan's result shows, one of ``AppSettings.SCO_RESULT_PLACES``
        (the Overlay tab's Show result)."""
        self._result_place = place
        self._sync_sample(self._sync_result_place())

    def _sync_result_place(self) -> bool:
        """In game too while there is no Minerals tab to show it on. Returns
        whether it now shows somewhere else."""
        before = self._on_hud, self._in_tab
        on_tab = self._result_place != AppSettings.SCO_RESULT_PLACE_HUD and self._minerals_on
        self._on_hud = self._result_place != AppSettings.SCO_RESULT_PLACE_TAB or not on_tab
        self._in_tab = on_tab and self._show_label
        if self.drawer.last_scan.isHidden() == self._in_tab:
            self.drawer.last_scan.setVisible(self._in_tab)
            self.drawer.last_scan.resized.emit()
        if not self._on_hud:
            self.label.hide()
        return before != (self._on_hud, self._in_tab)

    # -- the overlay theme (#715) ---------------------------------------------

    def set_theme(self, theme: str, follow_ship: bool, not_in_ship: str) -> None:
        """The Overlay tab's Overlay theme, Follow my ship and Not in a ship."""
        self._theme, self._follow_ship, self._not_in_ship = theme, follow_ship, not_in_ship
        self._apply_theme_if_changed()

    def set_scale_with_window(self, on: bool) -> None:
        """The Overlay tab's Scale tabs with window size when undocked."""
        self.drawer.set_scale_with_window(on)

    def set_vehicle(self, class_name: str) -> None:
        """The class name of the ship the player sits in, from the game
        telemetry ("" on foot or without it), for Follow my ship."""
        if class_name == self._vehicle:
            return
        self._vehicle = class_name
        self._apply_theme_if_changed()

    def theme_shown(self) -> str:
        """The theme the overlay shows now (an ``sco_themes.THEME_CHOICES`` id)."""
        return sco_themes.resolve_theme(
            self._theme, self._follow_ship, self._not_in_ship, self._vehicle)

    def apply_theme(self) -> None:
        """Colour the drawer, its detached tabs and the scan label in the
        theme shown, read again (Same as app follows the app's theme)."""
        self._shown_theme = self.theme_shown()
        colors = OverlayColors.for_theme(self._shown_theme)
        self.drawer.apply_colors(colors)
        self.label.set_colors(colors)

    def _apply_theme_if_changed(self) -> None:
        if self.theme_shown() != self._shown_theme:
            self.apply_theme()

    def set_label_size(self, size: str) -> None:
        """The signature label's text size (``AppSettings.SCO_LABEL_SIZES``)."""
        self.label.set_text_size(size)

    def set_alert_sound(self, sound: str) -> None:
        """The sound the "sound" alert plays (``AppSettings.SCO_ALERT_SOUNDS``)."""
        self._alert_sound = sound

    def set_drawer_hotkey(self, sequence: str) -> None:
        """The drawer's hotkey (QKeySequence portable text, "" for none). It is
        registered while the overlay runs with the drawer showing."""
        sequence = sequence or ""
        if sequence == self._hotkey_sequence:
            return
        self._hotkey_sequence = sequence
        if self._running:
            self._sync_hotkey()

    def set_watched_minerals(self, ores) -> None:
        """Ores (``ORE_SIGNATURES`` keys) and salvage whose decode sets off
        the label's alerts."""
        self._watched = set(ores)
        self.drawer.set_watched(self._watched)
        self._sync_watched()

    def _on_watched_changed(self, ores: set) -> None:
        self._watched = set(ores)
        self._sync_watched()
        self.watched_changed.emit(set(ores))

    def _sync_watched(self) -> None:
        """The last result, by the minerals that are watched now."""
        watched = self._is_watched(self._shown_matches)
        if self._on_hud:
            self.label.set_watched(watched)
        self.drawer.last_scan.set_watched(watched)

    def _is_watched(self, matches: list[SignatureMatch]) -> bool:
        return any(m.kind in self._watched for m in matches)

    def set_reader(self, reader: Optional[SignatureReader]) -> None:
        self._reader = reader
        if self.is_running():
            self._sync_timer()

    def set_scan_area(self, area: ScanArea) -> None:
        """Where the scan decoder looks from the next capture on. The label
        showing, and a read under way, belong to the old place. The sample's
        moves along, so the new place can be seen."""
        if area == self._area:
            return
        self._area = area
        self._drop_reading()
        if self.showing_sample():
            self._show_sample_label()

    def scan_area(self) -> ScanArea:
        return self._area

    def _drop_reading(self) -> None:
        """What was read no longer counts: the label goes, and so do a first
        sighting and a read still under way."""
        self.label.hide()
        self._shown_until = 0.0
        self._candidate, self._candidate_count = None, 0
        self._read_token += 1

    def set_paused(self, paused: bool) -> None:
        """Take every window off the screen while the scan area is set, so
        none of them covers the number or is read as one, and put them back
        after. The overlay still counts as running."""
        if paused == self._paused:
            return
        self.hide_sample()
        self._drop_reading()
        self._paused = paused
        if self._running:
            self._sync_windows()

    def is_running(self) -> bool:
        return self._running

    # -- a sample of it (4.0.1) ------------------------------------------------

    def showing_sample(self) -> bool:
        return self._sample_seconds > 0

    def show_sample(self) -> None:
        """Show what the overlay looks like for ``SAMPLE_SECONDS``, whether or
        not it or the game runs: the scan label as a watched mineral sets it
        off, under the middle of the scan area, where a number would be, and
        the drawer open. Switched off on the Overlay tab, either stays away."""
        if self._paused:
            return                                  # the scan area is being set
        if not self._running:
            self.apply_theme()
            self._follow_game_screen()
        self._drop_reading()
        self._sample_seconds = SAMPLE_SECONDS
        self._sample_timer.start()
        self._sync_windows()
        self._show_sample_label()
        self._open_for_sample()
        if self.label.isVisible() or self._in_tab:
            if self._on_hud:
                self.label.flash()
            self.drawer.last_scan.flash()
            if self._sound_alert:
                play_alert_sound(self._alert_sound)
        self.sample_left.emit(self._sample_seconds)

    def _open_for_sample(self) -> None:
        """The drawer open, on the Minerals tab where the sample's result shows
        there: on another tab it was nowhere to be seen. ``hide_sample`` puts
        the drawer back."""
        before = self.drawer.open_on
        if self._in_tab and self.drawer.turn_to(MINERALS):
            self._sample_before = before
        if self.drawer.isVisible() and not self.drawer.is_open():
            self.drawer.open_last_section()
            self._sample_opened = True

    def _sync_sample(self, moved: bool) -> None:
        """What is picked while the sample shows can be seen at once. *moved*: its
        result now shows somewhere else."""
        if not self.showing_sample():
            return
        if not self.label.isVisible():
            self._show_sample_label()           # the scan decoder is back on
        if moved and self._in_tab:
            self._open_for_sample()

    def _show_sample_label(self) -> None:
        """The sample's result, where the scan area puts results now, and on the
        Minerals tab."""
        self.drawer.last_scan.show_sample(SAMPLE_SIGNATURE, decode_signature(SAMPLE_SIGNATURE))
        if not self._show_label or not self._on_hud or self._screen is None:
            return
        screen = self._screen.geometry()
        digits = DIGIT_HEIGHT_AT_1600 * self._area.digits * screen.height() / 1600
        self.label.show_text(
            format_matches(decode_signature(SAMPLE_SIGNATURE)),
            scan_region_rect(screen, self._area).center()
            + QPoint(0, round(digits / 2) + LABEL_GAP),
            watched=True, hold_ms=2000 * SAMPLE_SECONDS)        # hide_sample ends it

    def _count_sample_down(self) -> None:
        if self._sample_seconds > 1:
            self._sample_seconds -= 1
            self.sample_left.emit(self._sample_seconds)
        else:
            self.hide_sample()

    def hide_sample(self) -> None:
        """Put everything back as it was before the sample."""
        if not self.showing_sample():
            return
        self._sample_seconds = 0
        self._sample_timer.stop()
        self.label.hide()
        self.drawer.last_scan.hide_sample()
        if self._sample_opened and self.drawer.is_open():
            self.drawer.close_drawer()
        if self._sample_before and self.drawer.open_on == MINERALS:     # not left since
            self.drawer.turn_to(self._sample_before)
        self._sample_opened, self._sample_before = False, None
        self._sync_windows()
        self.sample_left.emit(0)

    def start(self) -> None:
        self._running = True
        self.hide_sample()
        self.drawer.commodity.follow_telemetry()
        # Pick up a theme change made since the overlay was last shown.
        self.apply_theme()
        self._follow_game_screen()
        self._screen_timer.start()
        self._sync_windows()

    def stop(self) -> None:
        self._running = False
        self.hide_sample()
        self._timer.stop()
        self._screen_timer.stop()
        self._pass_through_timer.stop()
        self._read_token += 1
        self._focus_before_drawer = 0
        self._cancel_hand_back()
        self._held_timer.stop()
        self._held_presses.clear()              # never with a press made later
        self._focus_owed = (None, 0)
        self.label.hide()
        self.drawer.hide()
        self.drawer.set_detached_visible(False)
        self._sync_hotkey()

    def screen(self) -> Optional[QScreen]:
        """The screen the overlay works on (None until it first starts)."""
        return self._screen

    def _follow_game_screen(self) -> None:
        """Move to the screen Star Citizen is on, if that changed: the drawer
        docks there and the next capture reads it. A label still showing
        belongs to the old screen, so it goes, with any pending reading. A
        screen picked for the drawer is looked for too, since it can be
        plugged in at any time."""
        running = running_game_screen()
        # With the game closed the overlay keeps to the primary screen, and a
        # detached tab there may fill it (nothing to cover).
        self.drawer.set_game_running(running is not None)
        screen = running or QGuiApplication.primaryScreen()
        if screen is self._screen:
            self.drawer.check_screen()
            return
        if self._screen is not None:
            logger.info("SCO: following the game to screen %s",
                        screen.name() if screen else "none")
        self._screen = screen
        self.drawer.set_screen(screen)
        self._drop_reading()            # a capture of the old screen is void

    def _on_screen_removed(self, screen: QScreen) -> None:
        # Never keep a screen Qt is about to delete.
        if screen is not self._screen:
            self.drawer.check_screen()          # it can be the drawer's own
            return
        self._screen = None
        self.drawer.set_screen(None)
        if self._running:
            self._follow_game_screen()

    def _sync_windows(self) -> None:
        up = (self._running or self.showing_sample()) and not self._paused
        if up and self._show_drawer and self.drawer.has_sections():
            if not self.drawer.isVisible():
                self.drawer.show_docked()
            self._sync_pass_through()
            self._pass_through_timer.start()
        else:
            # Hidden, it closes nothing the hotkey or a click opened: forget
            # the window it would have handed focus back to.
            self._focus_before_drawer = 0
            self._pass_through_timer.stop()
            self.drawer.hide()
        self.drawer.set_detached_visible(self.drawer.isVisible())
        if not self._show_label or self._paused:
            self.label.hide()
        self._sync_timer()
        self._sync_hotkey()

    def _sync_pass_through(self) -> None:
        """Clicks pass through the drawer to the game while Star Citizen is
        in front with its pointer hidden (the player aiming), and the drawer
        takes them while the pointer shows (F held, the mobiGlas) or another
        window is in front. Asked often only while the game is in front,
        when the same tick checks the drawer hotkey's keys, since the game
        keeps the hotkey's WM_HOTKEY away (``GlobalHotkey.check_keys``)."""
        in_front = game_in_front()
        self.drawer.set_pass_through(in_front and pointer_hidden())
        if in_front:
            self._hotkey.check_keys()
        else:
            self._hotkey.forget_keys()
        interval = PASS_THROUGH_POLL_MS if in_front else PASS_THROUGH_IDLE_POLL_MS
        if self._pass_through_timer.interval() != interval:
            self._pass_through_timer.setInterval(interval)

    def _sync_hotkey(self) -> None:
        """Hold the hotkey only while it can open something: overlay running,
        drawer showing. While it is held, Windows keeps the combination from
        the program with focus, apart from Star Citizen, which keeps it away
        and still gets the keys (``_sync_pass_through``)."""
        drawer_up = (self._running and not self._paused and self._show_drawer
                     and self.drawer.has_sections())
        wanted = self._hotkey_sequence if drawer_up else ""
        if wanted and wanted == self._hotkey_refused:
            return
        if wanted == (self._hotkey.registered or ""):
            if not wanted and self._hotkey_refused:
                # Nothing is wanted now (stopped, drawer off, hotkey cleared),
                # so a refusal no longer stands, and a restart tries again.
                self._hotkey_refused = ""
                self.hotkey_problem.emit("")
            return
        problem = self._hotkey.register(wanted)
        self._hotkey_refused = wanted if problem else ""
        self.hotkey_problem.emit(problem)

    def toggle_drawer(self) -> None:
        """The hotkey: open the drawer on its last section and bring it to the
        front, or close it. Over Star Citizen, Windows keeps focus on the
        game (a key check found the press), so the player holds F."""
        drawer = self.drawer
        if not drawer.isVisible():
            return
        if drawer.is_open():
            drawer.close_drawer()
            return
        self._remember_focus(drawer.window_to_hand_back())
        drawer.open_last_section()
        drawer.raise_()
        drawer.activateWindow()
        QTimer.singleShot(FOCUS_CHECK_MS, self._report_focus)

    def _report_focus(self) -> None:
        """Say in the log when Windows kept focus on another window (a game
        that keeps the hotkey from us, so a key check found the press, #587):
        the drawer then opened on top without focus, and clicking it needs a
        free mouse."""
        drawer = self.drawer
        if not (self._running and drawer.isVisible() and drawer.is_open()):
            return
        now = foreground_window()
        if now and now != int(drawer.winId()):
            logger.info("SCO: the drawer opened without focus: Windows kept it on window %s", now)

    def _remember_focus(self, window: int) -> None:
        """The hotkey or a click is about to give the drawer focus: keep the
        window to give it back to when the drawer closes
        (``BlueprintDrawer.window_to_hand_back``, never the drawer itself).
        One that names no window (none in front and none noted, as for a click
        on a panel that opened under a pointer that has not moved) leaves the
        window already kept, so a click never wipes the one the hotkey kept."""
        if window:
            self._focus_before_drawer = window

    def _on_drawer_expanded(self, expanded: bool) -> None:
        # Closed by the hotkey or its own tab while it still has focus: hand
        # focus back to the window the hotkey or a click took it from, once
        # no mouse button is held. Opened again, nothing is handed back.
        if expanded:
            self._cancel_hand_back()
            return
        if not self._focus_before_drawer:
            return
        before, self._focus_before_drawer = self._focus_before_drawer, 0
        if self.drawer.isActiveWindow():
            self._hand_back_to, self._hand_back_waited = before, 0
            self._hand_back_when_released()

    def _hand_back_when_released(self) -> None:
        """Hand focus back now if no mouse button is held, else look again in
        HAND_BACK_CHECK_MS, and after HAND_BACK_WAIT_MS hand it back anyway.
        Only while the drawer still has focus: one the player clicked away
        from in the meantime leaves focus alone."""
        if _mouse_button_held() and self._hand_back_waited < HAND_BACK_WAIT_MS:
            self._hand_back_waited += HAND_BACK_CHECK_MS
            self._hand_back_timer.start()
            return
        window, self._hand_back_to = self._hand_back_to, 0
        if not window or not self.drawer.isActiveWindow():
            return
        if not give_focus_back(window):
            logger.info("SCO: Windows did not hand focus back to window %s", window)
            return
        QTimer.singleShot(FOCUS_CHECK_MS, lambda: self._report_hand_back(window))

    def _report_hand_back(self, window: int) -> None:
        """Say in the log which window is in front FOCUS_CHECK_MS after focus
        went back to *window*, when it is not that one: the game letting it
        go again, or the player moving on to another window. Each hand-back
        is checked for its own window. Nothing once the overlay stopped or
        the drawer opened again, since the player is using the drawer then."""
        if not self._running or self.drawer.is_open():
            return
        now = foreground_window()
        if now and now != window:
            logger.info("SCO: %s ms after focus went back to window %s, window %s is in front",
                        FOCUS_CHECK_MS, window, now)

    def _on_control_pressed(self, control: str, choice: str) -> None:
        """A press on a game control is made in flight, so the game gets
        the focus back that the click took from it as soon as the mouse
        button is let go, with the drawer still open, and the press goes out
        with it. One that took no focus from the game, such as a tablet's,
        goes at once. The tab shows either one as it is pressed."""
        if self.drawer.controls.by_tablet or not self._owe_the_focus():
            self._send_press(control, choice)
            return
        self._held_presses.append((control, choice))
        self.drawer.controls.hold_back(control)

    def _on_controls_used(self) -> None:
        """A click on the Controls tab, or on a page of the cockpit, gives the
        game its focus back whether it sends anything or not: nothing there takes
        the keyboard."""
        if not self._held_timer.isActive():
            self._owe_the_focus()

    def _owe_the_focus(self) -> bool:
        """Where a click on a game control took the focus from the game, give it
        back once the mouse button is let go. False where it did not."""
        window = next((window for window in self.drawer.windows() if window.isActiveWindow()), None)
        game = self._game_behind(window)
        if not game:
            return False
        self._focus_owed, self._held_for = (window, game), 0
        self._held_timer.start()
        return True

    def _game_behind(self, window) -> int:
        """The game's window, when *window* took the focus from it: itself, or
        by way of another window of the overlay (a tab dragged out of the
        drawer). 0 when the focus came from another program."""
        been = []
        while window is not None and window not in been:
            been.append(window)
            left = (self._focus_before_drawer if window is self.drawer
                    else getattr(window, "taken_from", 0))
            if is_game_window(left):
                return left
            window = QWidget.find(left) if left else None
        return 0

    def window_behind_drawer(self) -> int:
        """The window the drawer took the focus from: the game's, or the one of
        whatever the player was in, 0 for none. What opens from the drawer over
        the game (Set scan area) gives the focus back to it, asked for before
        ``set_paused``, which has the drawer forget it."""
        return self._game_behind(self.drawer) or self._focus_before_drawer

    def _let_the_presses_go(self) -> None:
        """The mouse button is up, or held for too long to wait for."""
        if _mouse_button_held() and self._held_for < HAND_BACK_WAIT_MS:
            self._held_for += CONTROL_RELEASE_MS
            self._held_timer.start()
            return
        (window, game), self._focus_owed = self._focus_owed, (None, 0)
        presses, self._held_presses = self._held_presses, []
        # The tab's own window can have gone back into the drawer meanwhile.
        if window is not None and not sip.isdeleted(window) and window.isActiveWindow():
            give_focus_back(game)
        for press in presses:
            self._send_press(*press)

    def _send_press(self, control: str, choice: str) -> None:
        self.drawer.controls.went_out(control)
        self.control_pressed.emit(control, choice)

    def _cancel_hand_back(self) -> None:
        """Drop a hand-back still waiting."""
        self._hand_back_timer.stop()
        self._hand_back_to = 0

    def _sync_timer(self) -> None:
        # No reader, or no label to show, means nothing to do with a capture,
        # and the sample's label is no reading.
        if (self._reader is None or not self._show_label or self._paused
                or not self._running or self.showing_sample()):
            self._timer.stop()
        else:
            self._timer.start()

    def _capture_once(self) -> None:
        # One read at a time: a tick that lands while the last capture is
        # still being read is skipped, so a slow read can't queue up work.
        # A confirming capture queued just before a stop must not run either.
        if self._reading or self._reader is None or not self._timer.isActive():
            return
        screen = self._screen or QGuiApplication.primaryScreen()
        if screen is None:
            return  # no screen at all for a moment: nothing to capture
        geometry = screen.geometry()
        region = scan_region_rect(geometry, self._area)
        # As with grabWindow, x and y count from the screen's own top-left;
        # the region is in desktop coordinates. In HDR where the screen has
        # it on (#770).
        image = screen_grab.grab(
            screen, region.x() - geometry.x(), region.y() - geometry.y(),
            region.width(), region.height())
        self._mask_own_label(image, region)
        reader = self._reader
        if reader is hud_signature_reader and region.height():
            # The screen's height, in the capture's own pixels, and the digits'
            # size: the capture alone no longer tells them.
            reader = partial(reader, digits=self._area.digits, screen_height=(
                geometry.height() * image.height() / region.height()))
        self._reading = True
        self._pool.start(_ReadTask(reader, image, region, self._read_done, self._read_token))

    def wait_for_reader(self, msecs: int = -1) -> bool:
        """Block until no capture is being read and no sample is being saved
        (used on close and in tests)."""
        return self._pool.waitForDone(msecs)

    def _on_read_done(self, token: int, found, failed: bool, image: QImage, region: QRect) -> None:
        self._reading = False
        if token != self._read_token or not self._running:
            return
        if failed:
            self._timer.stop()
            self.label.hide()
            self.decoder_failed.emit()
            return
        self._handle_found(found, image, region)

    def _handle_found(self, found, image: QImage, region: QRect) -> None:
        if not found:
            return
        text, where = found
        self._save_sample(image, text, where)
        value = parse_signature_text(text)
        if value is None:
            return
        anchor, digit_height = under_readout(where, image, region)
        self._on_reading(value, self._steady_anchor(anchor, digit_height))

    def _steady_anchor(self, anchor: QPoint, digit_height: int) -> QPoint:
        """*anchor*, or the label's own while it shows and the readout has
        only wandered within ``ANCHOR_DEAD_ZONE`` digit heights of it."""
        shown = self.label.anchor()
        if shown is None or not self.label.isVisible():
            return anchor
        moved = anchor - shown
        if max(abs(moved.x()), abs(moved.y())) > ANCHOR_DEAD_ZONE * digit_height:
            return anchor                                 # the readout moved: follow it
        # Only wandering: hold still, except that a readout that sank, even
        # by a pixel, is followed down at once. Held, the label would sit
        # over its bottom row and be blacked out over it in the next capture.
        return QPoint(shown.x(), max(shown.y(), anchor.y()))

    def _on_reading(self, value: int, anchor: QPoint) -> None:
        """Show *value*'s decode, once it has held for READINGS_TO_CHANGE captures."""
        # A value that was not showing: a watched one flashes and chimes.
        fresh = value != self._shown_value or not self._result_shows()
        if fresh:
            if value == self._candidate:
                self._candidate_count += 1
            else:
                self._candidate, self._candidate_count = value, 1
            if self._candidate_count < READINGS_TO_CHANGE:
                # Confirm with the next frame now, not on the next tick, so a
                # new signal shows up to a tick sooner while the player sweeps
                # from one rock to the next.
                if self._timer.isActive():
                    QTimer.singleShot(0, self._capture_once)
                return
        # Accepted (or still the shown value): a pending candidate is void,
        # so a misread has to repeat back to back, not just come back later.
        self._candidate, self._candidate_count = None, 0
        matches = decode_signature(value)
        if not matches and value != self._last_value:
            logger.debug("SCO: no deposit matches signature %s", value)
        self._last_value = self._shown_value = value
        self._shown_matches = matches
        watched = self._is_watched(matches)
        self._shown_until = time.monotonic() + LABEL_HOLD_MS / 1000
        if self._on_hud:
            self.label.show_text(format_matches(matches), anchor, watched)
        if fresh:
            self.drawer.last_scan.show_scan(value, matches, watched)
            self.drawer.note_scan(value, matches, watched)
        if watched and fresh:
            if self._on_hud:
                self.label.flash()
            self.drawer.last_scan.flash()
            if self._sound_alert:
                play_alert_sound(self._alert_sound)

    def _result_shows(self) -> bool:
        """Whether the last result still counts as showing: the label does, or
        would, with results on the Minerals tab alone."""
        return self.label.isVisible() if self._on_hud else time.monotonic() < self._shown_until

    def _mask_own_label(self, image: QImage, region: QRect) -> None:
        mask_window(image, region, self.label)

    def _save_sample(self, image: QImage, text: str, where: QRect) -> None:
        """Keep one crop per distinct reading, named after the text read."""
        if (not self._save_samples or text in self._sampled
                or len(self._sampled) >= MAX_SAMPLES_PER_SESSION):
            return
        # Marked tried either way, so a held reading that can't be saved
        # doesn't warn four times a second.
        self._sampled.add(text)
        # Resolved now, not at start, so a data-folder move is followed.
        sample_dir = self._sample_dir or AppSettings.get_sco_samples_dir()
        crop = image.copy(where.adjusted(-SAMPLE_PADDING, -SAMPLE_PADDING,
                                         SAMPLE_PADDING, SAMPLE_PADDING))
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = sample_dir / f"{stamp}_{text.replace(',', '')}.png"
        # Written on the reader's pool thread: the GUI thread never touches
        # the disk. The first save of a session prunes the folder.
        self._pool.start(_SaveSampleTask(crop, target, prune=len(self._sampled) == 1))
