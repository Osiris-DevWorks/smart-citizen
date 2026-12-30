"""The drawer on the Overlay tab's Preview picture (4.1.0): a real one, which is never on a
screen, so that every tab on the picture looks as it does in game.

It lists what the player's own drawer does (``OverlayTab.fill_wanted``, answered by
``MainWindow._fill_picture_drawer``). The game does not run while the overlay is set up, so what
its telemetry would say is ``FLIGHT``, made up for the ship whose cockpit the picture shows.
Nothing it does leaves it: no signal of it is connected but in ``PictureDrawer`` itself, and it
saves no setting.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QPixmap, QRegion
from PyQt6.QtWidgets import QWidget

from src.gui.sco_overlay import (
    LAYOUTS_TAB, LEFT, MINERALS, RIGHT, SAMPLE_SIGNATURE, SETTINGS_TAB, BlueprintDrawer,
    DrawerSize, OverlayColors,
)
from src.gui.sco_detach import DETACHED_DEFAULT_SIZE
from src.gui.sco_telemetry import STATUS_LIVE, STATUS_OFF
from src.utils.earnings import CARGO, MISSION, RUNNING, EarningsSummary, Move, Payout
from src.utils.mining_signatures import decode_signature
from src.utils.sc_telemetry import (
    ANNUNCIATORS, LIGHT_NOMINAL, POWER_SYSTEMS, GameInfo, PlayerState, ShipState,
    TelemetrySnapshot,
)
from src.utils.settings import AppSettings

# A Hyun at a standstill between the rocks of the Aaron Halo, in mining mode.
FLIGHT = TelemetrySnapshot(
    ShipState(
        name="Hyun", class_name="GAMA_Hyun", manufacturer="Gatac Manufacture",
        master_mode="scm", master_spooled=True, speed=0.0, g_force=0.0, shields=1.0,
        shield_faces=(1.0,) * 4, hull=1.0, hydrogen_fuel=0.86, quantum_fuel=0.64, boost=1.0,
        lights=tuple((name, LIGHT_NOMINAL) for name in ANNUNCIATORS), landed=False,
        gear="retracted", lights_on=False, doors_locked=False, doors_open=False, decoys=24,
        noise=8, power=tuple((name, True) for name in POWER_SYSTEMS), quantum_state="idle",
        switches=(("esp", True), ("gravity", True), ("gsafe", True), ("limiter", False),
                  ("proximity", False), ("decoupled", False), ("cruise", False),
                  ("night", False))),
    PlayerState(
        wallet=184_250, location=("Stanton", "Aaron Halo"), armistice=False, seat="Pilot",
        locomotion="seated", crew_role="pilot", crime_stat=0, operator_mode="mining",
        vitals=(("health", 1.0), ("oxygen", 0.97), ("hunger", 0.82), ("thirst", 0.74)),
        body_temperature=36.8, heart_rate=78.0, gravity=1.0, breathable=True,
        outside_temperature=21.0, radiation=0.0),
    GameInfo(state="in_game", game_mode="Persistent Universe", fps=92.0, frame_ms=10.9,
             ping_ms=38.0, server_fps=29.0))

# And what they made so far, for the Earnings tab.
_EVENING = datetime(2026, 12, 20, 20, 10).timestamp()
_PAID = (Move(36_000, 0.0, 1500.0), Move(52_500, 0.0, 3420.0), Move(60_750, 0.0, 4800.0))
_SOLD, _BOUGHT = Move(18_400, 0.0, 2820.0), Move(-38_400, 0.0, 2500.0)
EARNED = EarningsSummary(
    state=RUNNING, wallet=FLIGHT.player.wallet, seconds=5040.0, earned=167_650, spent=38_400,
    per_hour=119_750, net_per_hour=92_321, missions=3, moves=(
        _PAID[0], _BOUGHT, _SOLD, *_PAID[1:]),
    spending=(Payout((), _BOUGHT.amount, _EVENING + _BOUGHT.played, paid=(_BOUGHT,), kind=CARGO),),
    payouts=tuple(
        Payout((title,) if taken else (), move.amount, _EVENING + done * 60,
               _EVENING + taken * 60 if taken else None, (move,), MISSION if taken else CARGO)
        for title, move, taken, done in (
            ("Red Wind Seeking New Couriers", _PAID[2], 58, 80),
            ("Seeking Experienced Combat Pilots", _PAID[1], 34, 57),
            ("", _SOLD, None, 47),
            ("Entry Lvl. Courier Needed In Nyx", _PAID[0], 4, 25))))


class PictureDrawer(BlueprintDrawer):
    """A drawer that only lends its looks, as large as on a 1080p screen. It takes about a
    third of a second to build."""

    SCREEN = QSize(1920, 1080)

    def __init__(self):
        super().__init__()
        # Shown, it does all a drawer does then but come up on the screen.
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        # The picture lays the panel's ground itself: another one here would
        # style the whole drawer again at each step of Transparency.
        self.set_panel_alpha(0)

    def _cards_on(self, colors: OverlayColors) -> float:
        """As it is told: its own panel has no ground to go by."""
        return colors.cards

    def _dock(self) -> None:
        """Its size on a 1080p screen. It has no place on any."""
        tabs, edge = self._handle.size(), self.edge
        panel = self._open_size.panel(self._position, self.SCREEN, tabs)
        self._panel.setFixedWidth(panel.width())
        if edge in (LEFT, RIGHT):
            size = QSize(tabs.width() + panel.width(), panel.height())
        else:
            size = QSize(max(tabs.width(), panel.width()), tabs.height() + panel.height())
        self.setFixedSize(size)

    def _save_detached(self) -> None:
        """Its undocked window is no window of the player's, whose places are saved here."""

    def set_up(self, *, tabs: Iterable[str], position: str, size: DrawerSize,
               colors: OverlayColors, decoder: bool, in_tab: bool, undocked: bool,
               watched: Iterable[str], alerts: Iterable[str], telemetry: bool,
               controls: bool) -> None:
        """As the Overlay tab is set now: its *tabs*, the look, a scan's result on the
        Minerals tab (*in_tab*), which is in a window of its own (*undocked*) or not, and
        whether the game's *telemetry* and its *controls* are switched on."""
        if colors != self.colors:
            self.apply_colors(colors)
        self.set_open_size(size)
        self.set_position(position)
        self.set_scan_decoder(decoder)
        self.set_show_tags(AppSettings.get_sco_option(AppSettings.SCO_ITEM_TAGS))
        self.set_hidden_readings(AppSettings.get_sco_hidden_readings())
        self.set_controls_allowed(controls, False)
        self.set_telemetry(STATUS_LIVE if telemetry else STATUS_OFF,
                           FLIGHT if telemetry else None)
        self.earnings.refresh_options()
        self.earnings.show_earnings(*((STATUS_LIVE, EARNED) if telemetry
                                      else (STATUS_OFF, EarningsSummary())))
        if undocked:
            self.detach_section(MINERALS, QRect(QPoint(), DETACHED_DEFAULT_SIZE))
        else:
            self.attach_section(MINERALS)
        self.set_sections([*tabs, *([MINERALS] if undocked else [])])
        self.set_show_layouts(LAYOUTS_TAB in tabs)
        self.set_show_settings(SETTINGS_TAB in tabs)
        matches, watched = decode_signature(SAMPLE_SIGNATURE), set(watched)
        target = any(match.kind in watched for match in matches)
        self.set_watched(watched)
        self.last_scan.set_alerts(alerts)
        self.last_scan.show_scan(SAMPLE_SIGNATURE, matches, target)
        self.last_scan.setVisible(in_tab)
        self.scans.clear()
        self.note_scan(SAMPLE_SIGNATURE, matches, target)

    def panel(self, name: str, sharp: int) -> QPixmap:
        """Its panel with no ground, open on the tab *name*, with *sharp* pixels for each
        one of the screen's."""
        if self.open_on != name or not self.is_open():
            self.open_section(name)
        return self._painted(self, self._panel, sharp)

    def window_of(self, name: str, sharp: int) -> QPixmap:
        """The window of its own that the tab *name* is in, the same way."""
        window = self._detached[name]
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        return self._painted(window, window, sharp)

    def _painted(self, window: QWidget, part: QWidget, sharp: int) -> QPixmap:
        window.show()                       # a page of the cockpit fills itself then
        self._settle(window)
        picture = QPixmap(part.size() * sharp)
        picture.setDevicePixelRatio(sharp)
        picture.fill(Qt.GlobalColor.transparent)
        part.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        window.hide()
        return picture

    @staticmethod
    def _settle(window: QWidget) -> None:
        """Lay it all out now. Qt does that by events, and shows or hides a scroll bar by
        a queued call: both came after the picture was painted, which had a bar that the
        tab does not need, or none."""
        widgets = [window, *window.findChildren(QWidget)]
        for kind in (QEvent.Type.LayoutRequest, QEvent.Type.MetaCall):
            for widget in widgets:
                QCoreApplication.sendPostedEvents(widget, kind)
