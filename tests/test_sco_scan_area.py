"""Set scan area (4.0.1): the box the player puts around the scan number.

Three parts: the box's maths and how it is saved (``src/utils/sco_scan_area.py``),
the overlay reading and labelling where the box says, and ``ScanAreaPicker``,
the window it is set in. The last two run on a painted screen that holds a
number cut from a real game screenshot (``tests/fixtures/sco``), so nothing is
captured from the screen the tests run on.
"""
from __future__ import annotations

import math
import random
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel

from src.gui import sco_overlay as so
from src.gui import sco_scan_area as picker_module
from src.gui.sco_overlay import (
    DEFAULT_OVERLAY_COLORS, LABEL_GAP, SAMPLE_SECONDS, OverlayColors, ScoOverlay,
    hud_signature_reader, scan_region_rect,
)
from src.gui.sco_scan_area import ScanAreaPicker
from src.utils.sco_digit_reader import DIGIT_HEIGHT_AT_1600, read_signature
from src.utils.sco_scan_area import (
    DEFAULT_AREA, DIGIT_SIZES, MAX_SHARE, MIN_HEIGHT, MIN_WIDTH, SCAN_REGION, ScanArea,
    centred_on, dragged, dump_area, fitted, parse_area, search_pieces,
)
from src.utils import i18n
from src.utils.settings import AppSettings
from tests.event_loop import pump_until
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

FIXTURES = Path(__file__).parent / "fixtures" / "sco"
# The size the fixtures were cut from.
WIDTH, HEIGHT = 2560, 1600


# -- the box ------------------------------------------------------------------

def _same(area, *expected):
    assert (area.x, area.y, area.width, area.height) == pytest.approx(expected, abs=1e-6)


def test_the_usual_place_is_saved_as_nothing():
    """So a later version that moves the usual place moves everyone who never
    set their own."""
    assert dump_area(DEFAULT_AREA) == "" and parse_area("") == DEFAULT_AREA
    assert (DEFAULT_AREA.x, DEFAULT_AREA.y, DEFAULT_AREA.width, DEFAULT_AREA.height) == SCAN_REGION
    moved = ScanArea(.1, .6, .2, .1, 1.4)
    assert parse_area(dump_area(moved)) == moved


@pytest.mark.parametrize("text", [
    "x", "null", "5", "{}", "[1, 2]", "[0.1, 0.1, 0, 0.1, 1]", "[0.1, 0.1, 0.1, -1, 1]",
    '["a", 1, 2, 3, 4]', "[NaN, 0, 0.1, 0.1, 1]", "[1e999, 0, 0.1, 0.1, 1]",
    "[0.1, 0.1, 0.1, Infinity, 1]", "[0.1, 0.1, 0.1, 0.1]"])
def test_junk_reads_as_the_usual_place(text):
    assert parse_area(text) == DEFAULT_AREA


def test_a_box_stays_on_the_screen_and_within_its_sizes():
    _same(fitted(ScanArea(-1, 2, .1, .1)), 0, .9, .1, .1)
    _same(fitted(ScanArea(.5, .5, 0, 0)), .5, .5, MIN_WIDTH, MIN_HEIGHT)
    for width, height in ((1, 1), (1, .01), (.01, 1), (.5, .9)):
        area = fitted(ScanArea(0, 0, width, height))
        assert area.width * area.height <= MAX_SHARE + 1e-9
        assert area.width >= MIN_WIDTH and area.height >= MIN_HEIGHT
        assert area.x + area.width <= 1 + 1e-9 and area.y + area.height <= 1 + 1e-9
    assert fitted(ScanArea(0, 0, .1, .1, 7.7)).digits == DIGIT_SIZES[0]
    assert fitted(DEFAULT_AREA) == DEFAULT_AREA


BOX = ScanArea(.4, .4, .2, .1, 1.4)


@pytest.mark.parametrize("edges, dx, dy, expected", [
    ((), .1, -.1, (.5, .3, .2, .1)),                                  # the whole box
    ((), 5, 5, (.8, .9, .2, .1)),                                     # up to the corner
    # A side: the one across from it stays, and the box grows or shrinks alike
    # above and below, or to the left and right.
    (("left",), .05, 1, (.45, .4125, .15, .075)),
    (("right",), .05, 1, (.4, .3875, .25, .125)),
    (("top",), 1, .02, (.42, .42, .16, .08)),
    (("bottom",), 1, .02, (.38, .4, .24, .12)),
    # A corner along its own line goes all the way with the pointer.
    (("left", "top"), -.1, -.05, (.3, .35, .3, .15)),
    (("right", "bottom"), -.1, -.05, (.4, .4, .1, .05)),
    # No smaller than a number needs, and no larger than a look has time for.
    (("left",), .9, 0, (.53, .4325, .07, .035)),
    (("bottom",), 0, -.9, (.465, .4, .07, .035)),
    (("right",), .9, 0, (.4, .45 - .06 ** .5 / 2, .24 ** .5, .06 ** .5)),
])
def test_dragging_the_box_or_its_edges(edges, dx, dy, expected):
    area = dragged(BOX, frozenset(edges), dx, dy)
    _same(area, *expected)
    assert area.digits == 1.4


@pytest.mark.parametrize("area, edges, expected", [
    # Out to the right at the top of the screen: down is the only way to grow.
    (ScanArea(.1, 0, .2, .1), ("right",), (.1, 0, .24 ** .5, .06 ** .5)),
    (ScanArea(.1, .88, .2, .1), ("right",), (.1, 1 - .06 ** .5, .24 ** .5, .06 ** .5)),
    # Up to the screen's edge, where the side that is held cannot go on.
    (ScanArea(.7, .4, .2, .1), ("right",), (.7, .375, .3, .15)),
    (ScanArea(.7, .4, .2, .1), ("right", "bottom"), (.7, .4, .3, .15)),
    (ScanArea(.1, .1, .2, .1), ("left", "top"), (0, .05, .3, .15)),
    (ScanArea(.4, .05, .2, .1), ("top",), (.35, 0, .3, .15)),
])
def test_the_box_grows_as_far_as_the_screen_lets_it(area, edges, expected):
    far = -.9 if edges[0] in ("left", "top") else .9
    _same(dragged(area, frozenset(edges), far, far), *expected)


def test_a_box_keeps_its_shape_however_it_is_dragged():
    """The user's wish. Any box, any edge or corner, any way."""
    rng, sides = random.Random(7), ("left", "right", "top", "bottom")
    held = [frozenset(e) for e in ((s,) for s in sides)] + [
        frozenset((a, b)) for a in sides[:2] for b in sides[2:]]
    for _ in range(4000):
        area = fitted(ScanArea(rng.random(), rng.random(), rng.uniform(.05, .5),
                               rng.uniform(.035, .4)))
        edges, shape = rng.choice(held), rng.choice((16 / 9, 16 / 10, 32 / 9))
        dx, dy = rng.uniform(-1, 1), rng.uniform(-1, 1)
        now = dragged(area, edges, dx, dy, shape)
        assert now.width / now.height == pytest.approx(area.width / area.height)
        assert now.width * now.height <= MAX_SHARE + 1e-9
        assert now.width >= MIN_WIDTH - 1e-9 and now.height >= MIN_HEIGHT - 1e-9
        assert min(now.x, now.y, 1 - now.x - now.width, 1 - now.y - now.height) > -1e-9
        if "left" in edges:
            assert now.x + now.width == pytest.approx(area.x + area.width)
        if "right" in edges:
            assert now.x == pytest.approx(area.x)
        if "top" in edges:
            assert now.y + now.height == pytest.approx(area.y + area.height)
        if "bottom" in edges:
            assert now.y == pytest.approx(area.y)


@pytest.mark.parametrize("dx, dy", [(.06, .06), (.06, 0), (0, .06), (-.03, -.04), (.05, -.03)])
@pytest.mark.parametrize("shape", [16 / 9, 32 / 9])
def test_a_corner_stays_as_near_the_pointer_as_it_can(dx, dy, shape):
    """Whichever way it is pulled, it never sticks and never jumps ahead."""
    def off(area):
        """How far the corner is from the pointer, as the eye sees it."""
        return math.hypot((area.x + area.width - BOX.x - BOX.width - dx) * shape,
                          area.y + area.height - BOX.y - BOX.height - dy)

    corner = frozenset(("right", "bottom"))
    now = dragged(BOX, corner, dx, dy, shape)
    for times in (.9, .99, .999, 1.001, 1.01, 1.1):
        other = replace(now, width=now.width * times, height=now.height * times)
        assert off(now) < off(other)


def test_a_box_is_put_around_a_number():
    _same(centred_on(.5, .5, DEFAULT_AREA, 1.9), .38, .415, .24, .17)
    assert centred_on(.5, .5, DEFAULT_AREA, 1.9).digits == 1.9
    _same(centred_on(0, 1, DEFAULT_AREA, 1), 0, .83, .24, .17)        # kept on the screen


def test_it_is_this_pcs_own_setting(tmp_profile):
    """Like the windows' places, it fits this PC's screen, so it stays out of
    settings backups and Smart Sync."""
    assert AppSettings.get_sco_scan_area() == DEFAULT_AREA
    AppSettings.set_sco_scan_area(BOX)
    assert AppSettings.get_sco_scan_area() == BOX
    assert AppSettings.SCO_SCAN_AREA in AppSettings.PROFILE_EXCLUDE_KEYS
    assert AppSettings.SCO_SCAN_AREA not in AppSettings.export_all_values()
    AppSettings.set_sco_scan_area(DEFAULT_AREA)
    assert AppSettings.settings().value(AppSettings.SCO_SCAN_AREA) == ""


# -- a painted screen with a real number on it ----------------------------------

class FakeScreen(QObject):
    """A screen at *corner* of the desktop, with *number* (a fixture) painted
    around the point *at* (fractions), *scale* times its real size."""

    geometryChanged = pyqtSignal(QRect)
    availableGeometryChanged = pyqtSignal(QRect)

    def __init__(self, number="", at=(.5, .365), scale=1.0, corner=(0, 0), ratio=1.0):
        super().__init__()
        self._ratio = ratio
        self._geometry = QRect(QPoint(*corner), QSize(round(WIDTH / ratio), round(HEIGHT / ratio)))
        self.image = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
        self.image.fill(QColor(12, 16, 26))
        self.number = QRect()
        self.grabs = []
        if number:
            crop = QImage(str(FIXTURES / f"{number}.png"))
            crop = crop.scaled(round(crop.width() * scale), round(crop.height() * scale),
                               transformMode=Qt.TransformationMode.SmoothTransformation)
            self.number = crop.rect().translated(
                round(WIDTH * at[0] - crop.width() / 2), round(HEIGHT * at[1] - crop.height() / 2))
            painter = QPainter(self.image)
            painter.drawImage(self.number.topLeft(), crop)
            painter.end()

    def name(self):
        return "painted"

    def geometry(self):
        return QRect(self._geometry)

    availableGeometry = geometry

    def devicePixelRatio(self):
        return self._ratio

    def crop(self, rect):
        k = self._ratio
        return self.image.copy(round(rect.x() * k), round(rect.y() * k), round(rect.width() * k),
                               round(rect.height() * k))

    def grabWindow(self, _window, x, y, width, height):
        self.grabs.append((x, y, width, height))
        image = self.crop(QRect(x, y, width, height))
        return MagicMock(toImage=lambda: image)


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch, tmp_profile):
    """No real theme, game window or front window is asked about."""
    monkeypatch.setattr(OverlayColors, "from_theme",
                        classmethod(lambda cls: DEFAULT_OVERLAY_COLORS))
    monkeypatch.setattr(so, "game_in_front", lambda: False)
    monkeypatch.setattr(so, "running_game_screen", lambda: None)


@pytest.fixture
def overlay(qapp, monkeypatch):
    made = []

    def build(screen, area=DEFAULT_AREA):
        monkeypatch.setattr(so, "running_game_screen", lambda: screen)
        o = ScoOverlay()
        o.set_scan_area(area)
        made.append((o, screen))
        return o

    yield build
    for o, _screen in made:
        o.stop()
        o.wait_for_reader()


def _shown(label):
    """What a label window says, "" while it is hidden."""
    return label._label.text() if label.isVisible() else ""


def _reads(o):
    """Look twice, as two ticks would (READINGS_TO_CHANGE), and say what shows."""
    for _ in range(2):
        o._reading = False
        o._capture_once()
        o.wait_for_reader()
        pump_until(lambda: not o._reading, 5)
    return _shown(o.label)


# -- the overlay follows the box -------------------------------------------------

def test_the_overlay_looks_and_labels_where_the_box_is(overlay):
    """The user's ask: the box sets where the decoder looks and where its
    result shows. Here the number sits low on the screen, where the usual
    place never looks."""
    screen = FakeScreen("fov3_3170", at=(.3, .7), corner=(2560, 0))
    o = overlay(screen)
    o.start()
    assert _reads(o) == ""
    area = centred_on(.3, .7, DEFAULT_AREA, 1.0)
    o.set_scan_area(area)
    assert o.scan_area() == area and _reads(o) == "1 × Quantainium"
    assert screen.grabs[-1] == area.rect(WIDTH, HEIGHT)
    number = screen.number.translated(2560, 0)                        # on the desktop
    label = o.label.geometry()
    assert number.left() < label.center().x() < number.right()
    assert number.center().y() < label.top() < number.bottom() + 20


def test_a_small_box_still_knows_how_big_the_digits_are(overlay):
    """The digits' size came from the capture's height, which now says
    nothing about the screen's."""
    screen = FakeScreen("fov3_3170", at=(.3, .7))
    o = overlay(screen, fitted(ScanArea(.27, .68, .06, .04)))
    o.start()
    assert _reads(o) == "1 × Quantainium"


def test_the_reader_is_told_the_screen_and_the_digits(overlay, monkeypatch):
    told = []

    def reader(image, screen_height=None, digits=1.0):
        told.append((image.width(), screen_height, digits))

    monkeypatch.setattr(so, "hud_signature_reader", reader)
    screen = FakeScreen(ratio=1.25)
    o = overlay(screen, ScanArea(.1, .1, .2, .1, 1.9))
    o.set_reader(reader)
    o.start()
    _reads(o)
    # In the capture's own pixels: 1.25 of them to each of the screen's.
    width, height, digits = told[0]
    assert width == pytest.approx(.2 * WIDTH, abs=2) and digits == 1.9
    assert height == pytest.approx(HEIGHT, rel=.01)


@pytest.mark.parametrize("scale", [1.6, 2.2])
def test_big_digits_read_once_the_box_knows_their_size(qapp, scale):
    """A narrow field of view draws the readout larger. At the usual size
    the reader misses it, and the size the box was saved with finds it."""
    image = FakeScreen("p6_3400", scale=scale).image.copy(*DEFAULT_AREA.rect(WIDTH, HEIGHT))
    assert hud_signature_reader(image, HEIGHT) is None
    found = picker_module.read_any_size(image, HEIGHT, 1.0)
    assert found.text == "3,400" and found.digits > 1
    assert hud_signature_reader(image, HEIGHT, found.digits)[0] == "3,400"


def test_a_new_box_drops_what_the_old_one_showed(overlay):
    screen = FakeScreen("fov3_3170")
    o = overlay(screen)
    o.start()
    assert _reads(o) == "1 × Quantainium"
    token = o._read_token
    o.set_scan_area(BOX)
    assert not o.label.isVisible()
    o._on_read_done(token, ("3,170", QRect(10, 10, 60, 20)), False, screen.image, QRect(0, 0, 9, 9))
    o._on_read_done(token, ("3,170", QRect(10, 10, 60, 20)), False, screen.image, QRect(0, 0, 9, 9))
    assert not o.label.isVisible()                                    # a late read of the old place
    same = o._read_token
    o.set_scan_area(BOX)                                              # pushed with every option
    assert o._read_token == same


def test_the_overlay_steps_aside_while_the_box_is_set(overlay):
    screen = FakeScreen("fov3_3170")
    o = overlay(screen)
    o.set_drawer_hotkey("Ctrl+Alt+O")
    o._hotkey = MagicMock(registered="", **{"register.return_value": ""})
    o.start()
    assert _reads(o) and o.drawer.isVisible() and o._timer.isActive()
    o._hotkey.registered = "Ctrl+Alt+O"
    o.set_paused(True)
    assert o.is_running()
    assert not (o.drawer.isVisible() or o.label.isVisible() or o._timer.isActive())
    o._hotkey.register.assert_called_with("")
    o.set_paused(False)
    assert o.drawer.isVisible() and o._timer.isActive()


# -- Preview Overlay --------------------------------------------------------------

def test_the_sample_shows_without_the_overlay_or_the_game(overlay):
    screen = FakeScreen()
    o = overlay(screen, centred_on(.3, .7, DEFAULT_AREA, 1.0))
    o.set_options({"alert_flash": False})
    told = []
    o.sample_left.connect(told.append)
    assert not o.is_running()
    o.show_sample()
    assert o.showing_sample() and told == [10] and not o.is_running()
    assert o.drawer.isVisible() and o.drawer.is_open()
    assert _shown(o.label) == "1 × Quantainium"
    assert o.label.watched                                            # as a watched one looks
    region = scan_region_rect(screen.geometry(), o.scan_area())
    # Where it goes under a number in the middle of the box, not over it.
    assert o.label.anchor() == region.center() + QPoint(
        0, round(DIGIT_HEIGHT_AT_1600 / 2) + LABEL_GAP)
    assert region.contains(o.label.geometry().topLeft())
    assert not o._timer.isActive()                                    # and nothing is read
    o.hide_sample()
    assert told == [10, 0] and not o.showing_sample()
    assert not (o.drawer.isVisible() or o.label.isVisible() or o.drawer.is_open())


def test_the_sample_counts_its_seconds_down(overlay):
    o = overlay(FakeScreen())
    told = []
    o.sample_left.connect(told.append)
    o.show_sample()
    assert SAMPLE_SECONDS == 10 and o._sample_timer.interval() == 1000
    # The label does not go before the rest, also if the ticks come late.
    assert o.label._hide_timer.remainingTime() > 15_000
    for _ in range(9):
        o._sample_timer.timeout.emit()
        assert o.showing_sample() and o.label.isVisible() and o.drawer.is_open()
    assert told == [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
    o._sample_timer.timeout.emit()
    assert told[-1] == 0 and len(told) == 11
    assert not (o.showing_sample() or o._sample_timer.isActive() or o.label.isVisible())
    o.show_sample()                                                   # and from the top again
    assert told[-1] == 10
    o.hide_sample()
    o.hide_sample()
    assert told[-2:] == [10, 0]                                       # it goes once


def test_the_sample_leaves_a_running_overlay_as_it_was(overlay):
    o = overlay(FakeScreen("fov3_3170"))
    o.start()
    o.show_sample()
    assert o.drawer.is_open() and not o._timer.isActive()
    o.hide_sample()
    assert o.drawer.isVisible() and not o.drawer.is_open() and o._timer.isActive()
    assert not o.label.isVisible() and _reads(o) == "1 × Quantainium"
    o.drawer.open_last_section()                                      # opened by the player
    o.show_sample()
    o.hide_sample()
    assert o.drawer.is_open()


def _hand_over_what_is_read(o):
    """Let the read under way finish and reach the overlay."""
    assert o._reading
    o.wait_for_reader()
    assert pump_until(lambda: not o._reading, 5)


def test_a_read_under_way_leaves_the_sample_alone(overlay):
    """Preview Overlay pressed while a capture is being read: what it finds is
    the game's, not the sample's. It took the sample's place and went 1.5 s
    later, with the countdown still going."""
    o = overlay(FakeScreen("fov4_15360"))
    o.start()
    real = _reads(o)
    assert real and real != "1 × Quantainium"
    o._capture_once()
    o.show_sample()
    _hand_over_what_is_read(o)
    assert _shown(o.label) == "1 × Quantainium"
    assert o.label._hide_timer.remainingTime() > 15_000
    o.hide_sample()
    assert _reads(o) == real                                          # and it reads on


def test_a_read_under_way_shows_nothing_over_the_box(overlay):
    """As above, for Set scan area: the number had been seen once, so this
    read would have been the second, which shows it."""
    o = overlay(FakeScreen("fov3_3170"))
    o.start()
    o._capture_once()
    _hand_over_what_is_read(o)
    assert o._candidate == 3170 and not o.label.isVisible()
    o._capture_once()
    o.set_paused(True)
    _hand_over_what_is_read(o)
    assert not o.label.isVisible()
    o.set_paused(False)
    assert not o.label.isVisible() and _reads(o) == "1 × Quantainium"


def test_a_preview_downloads_nothing(overlay, monkeypatch):
    """Legal says the prices, the distances and the hangar timer are fetched
    while the overlay runs. The Commodity and Info pages ask for theirs each
    time they show, and the preview shows them without it running."""
    from src.gui import workers
    from src.gui.main_window import MainWindow
    asked = []
    for name in ("UexShopDataWorker", "UexCommodityDataWorker", "UexDistanceWorker",
                 "ExecHangarTimingWorker"):
        monkeypatch.setattr(workers, name, lambda *args, _name=name, **_kw: (
            asked.append((_name, args)) or MagicMock()))
    pages = [AppSettings.SCO_DRAWER_SECTION_PREFIX + name for name in ("commodity", "info")]
    for page in pages:
        AppSettings.set_sco_option(page, True)
    o = overlay(FakeScreen())
    o.set_options({page: True for page in pages})
    window = MagicMock(_sco_overlay=o, _close_committed=False, _uex_distances_wanted=set(),
                       **{name: None for name in (
                           "_uex_commodities", "_uex_commodity_worker", "_uex_commodities_tried_at",
                           "_uex_shops", "_uex_shop_worker", "_uex_shops_tried_at",
                           "_uex_distance_worker", "_hangar_timing", "_hangar_worker",
                           "_hangar_tried_at")},
                       **{name: "" for name in ("_uex_commodities_error", "_uex_shops_error")})
    for name in ("_refresh_sco_commodities", "_want_sco_distances", "_refresh_sco_hangar",
                 "_refresh_sco_shops"):
        setattr(window, name, getattr(MainWindow, name).__get__(window))
    drawer = o.drawer
    drawer.commodity_refresh_requested.connect(window._refresh_sco_commodities)
    drawer.commodity_distances_wanted.connect(window._want_sco_distances)
    drawer.hangar_sync_wanted.connect(window._refresh_sco_hangar)
    for name in ("commodity", "info"):
        drawer.set_own_window(name, True)                             # so both show at once
    o.show_sample()
    assert drawer.commodity.isVisible() and drawer.info.isVisible()
    drawer.commodity.distances_wanted.emit({(1, 2)})
    drawer.commodity.refresh_requested.emit(True)                     # its Refresh button
    assert asked == []
    o.hide_sample()
    o.start()                                                         # as MainWindow does
    MainWindow._apply_sco_options(window)
    names = [name for name, _args in asked]
    assert sorted(names) == ["ExecHangarTimingWorker", "UexCommodityDataWorker",
                             "UexDistanceWorker"]
    # The distances asked for meanwhile were kept for the start.
    assert dict(asked)["UexDistanceWorker"][1] == {(1, 2)} and not window._uex_distances_wanted


@pytest.mark.parametrize("ends", ["start", "stop", "set_paused"])
def test_what_ends_a_sample_early(overlay, ends):
    o = overlay(FakeScreen())
    told = []
    o.sample_left.connect(told.append)
    o.show_sample()
    getattr(o, ends)(*([True] if ends == "set_paused" else []))
    assert told == [10, 0] and not o.showing_sample()
    assert o.drawer.isVisible() is (ends == "start") and not o.label.isVisible()


def test_the_sample_follows_a_change_made_while_it_shows(overlay):
    """So the look can be tried out on the real screen."""
    o = overlay(FakeScreen())
    o.show_sample()
    o.set_options({AppSettings.SCO_DRAWER: False})
    assert not o.drawer.isVisible() and o.label.isVisible()
    o.set_options({})
    assert o.drawer.isVisible()


def test_the_sample_sets_off_the_alerts_once(overlay, monkeypatch):
    """As a watched mineral does, and not again when the scan area moves."""
    played = []
    monkeypatch.setattr(so, "play_alert_sound", played.append)
    o = overlay(FakeScreen())
    o.set_alert_sound("voice_test")
    alerts = {AppSettings.SCO_ALERT_PREFIX + name: True for name in ("flash", "sound")}
    o.set_options(alerts)
    o.show_sample()
    assert played == ["voice_test"] and o.label._flash_timer.isActive()
    o.set_scan_area(BOX)
    assert o.label.isVisible() and len(played) == 1
    o.hide_sample()
    o.set_options({**alerts, AppSettings.SCO_SCAN_DECODER: False})    # no result, nothing to sound
    o.show_sample()
    assert len(played) == 1


def test_the_sample_moves_with_the_scan_area(overlay):
    """Reset scan area while the preview shows: the result goes where results
    will show now. It used to vanish, with the countdown still going."""
    o, usual = overlay(FakeScreen(), BOX), overlay(FakeScreen())
    usual.show_sample()
    o.show_sample()
    assert o.label.anchor() != usual.label.anchor()
    o.set_scan_area(DEFAULT_AREA)
    assert o.label.isVisible() and o.label.anchor() == usual.label.anchor()
    assert _shown(o.label) == _shown(usual.label)
    # Switched off it stays away, and switched back on it is there again.
    o.set_options({AppSettings.SCO_SCAN_DECODER: False})
    o.set_scan_area(BOX)
    assert o.showing_sample() and not o.label.isVisible()
    o.set_options({})
    assert o.label.isVisible() and o.label.anchor() != usual.label.anchor()
    o.hide_sample()
    o.set_scan_area(DEFAULT_AREA)
    assert not o.label.isVisible()


def test_no_sample_while_the_box_is_set(overlay):
    o = overlay(FakeScreen())
    o.set_paused(True)
    o.show_sample()
    assert not (o.showing_sample() or o.label.isVisible() or o.drawer.isVisible())


def test_the_sample_shows_only_what_is_switched_on(overlay):
    o = overlay(FakeScreen())
    o.set_options({AppSettings.SCO_SCAN_DECODER: False})
    o.show_sample()
    assert o.drawer.isVisible() and not o.label.isVisible()
    o.hide_sample()
    o.set_options({AppSettings.SCO_DRAWER: False})
    o.show_sample()
    assert o.label.isVisible() and not o.drawer.isVisible()


# -- the window the box is set in ---------------------------------------------------

@pytest.fixture
def picker(qapp, english_ui, monkeypatch):
    # The tests look when they say so.
    monkeypatch.setattr(picker_module, "READ_EVERY_MS", 3_600_000)
    monkeypatch.setattr(picker_module, "CLEAR_MS", 1)
    made = []

    def build(screen, area=DEFAULT_AREA):
        p = ScanAreaPicker(screen, area, "medium", grab=lambda rect: _grab(p, screen, rect))
        p.heard = []
        p.saved.connect(p.heard.append)
        p.closed.connect(lambda: p.heard.append("closed"))
        p.begin()
        made.append(p)
        assert p.size() == screen.geometry().size()
        return p

    def _grab(p, screen, rect):
        screen.grabs.append((rect.getRect(), p.windowOpacity(), p._label.isVisible()))
        return screen.crop(rect)

    yield build
    # Deleted at once, not just dropped. A dropped one waited for Python's
    # collector, and what its test had left queued for it, its focus among it,
    # reached it in the next test. PyQt6 looks up a widget's Python object
    # there and then waits for the GIL. When the collector freed that object
    # meanwhile, on the thread that reads, the run ended with an access
    # violation in test_auto_detect. The app deletes a closed one too
    # (MainWindow._on_scan_area_closed), but deleteLater waits for an event
    # loop, and none runs here.
    for p in made:
        p.cancel()
        for window in (p._label, p):
            if not sip.isdeleted(window):
                sip.delete(window)


@pytest.fixture
def gone_afterwards():
    """The windows a test notes here have to be deleted by the time its other
    fixtures have ended. Ask for this one first, so that it ends last."""
    windows = []
    yield windows
    left = [window for window in windows if not sip.isdeleted(window)]
    assert windows and not left


def _settled(p):
    assert pump_until(lambda: not (p._busy or p._finding), 8)
    return p._said()


def _drag(p, start, *steps):
    QTest.mousePress(p, Qt.MouseButton.LeftButton, pos=QPoint(*map(round, start)))
    for to in steps:
        QTest.mouseMove(p, QPoint(*map(round, to)))
    QTest.mouseRelease(p, Qt.MouseButton.LeftButton, pos=QPoint(*map(round, steps[-1])))


def _at(box, across, down, out=0):
    """A point on *box*: 0 to 1 across and down, *out* px outside an edge."""
    side = {0: -out, 1: out}
    return (box.left() + across * box.width() + side.get(across, 0),
            box.top() + down * box.height() + side.get(down, 0))


def test_it_says_what_it_reads_and_shows_the_result_in_place(picker):
    screen = FakeScreen("fov3_3170")
    p = picker(screen)
    assert _settled(p) == ("✓  Found 3,170: 1 × Quantainium", True)
    label = p._label
    assert _shown(label) == "1 × Quantainium"
    assert screen.number.left() < label.geometry().center().x() < screen.number.right()
    assert label.geometry().top() > screen.number.center().y()
    p.save()
    assert p.heard == [replace(DEFAULT_AREA, digits=1.0), "closed"]
    assert p.isHidden() and not label.isVisible()


def test_nothing_read_is_no_reason_not_to_save(picker):
    p = picker(FakeScreen())
    assert _settled(p) == ("No number found yet", False) and not p._label.isVisible()
    moved = replace(DEFAULT_AREA, x=.1)
    p._set_area(moved)
    QTest.keyClick(p, Qt.Key.Key_Return)
    assert p.heard == [moved, "closed"]


def test_the_digits_size_is_saved_with_the_box(picker):
    p = picker(FakeScreen("p6_3400", scale=1.6))
    assert _settled(p)[1]
    p.save()
    assert p.heard[0].digits in DIGIT_SIZES[1:] and p.heard[0].x == DEFAULT_AREA.x


def test_a_number_no_deposit_has(picker, monkeypatch):
    monkeypatch.setattr(picker_module, "hud_signature_reader",
                        lambda *a: ("3,171", QRect(5, 5, 60, 20)))
    p = picker(FakeScreen())
    assert _settled(p) == ("Found 3,171, doesn't match any mineral", False)
    assert not p._label.isVisible()


def test_a_reader_that_fails_reads_nothing(picker, monkeypatch, caplog):
    monkeypatch.setattr(picker_module, "read_any_size", MagicMock(side_effect=ValueError("x")))
    assert _settled(picker(FakeScreen())) == ("No number found yet", False)
    assert [r.levelname for r in caplog.records if "scan area" in r.message] == ["WARNING"]


def test_dragging_the_box_and_its_edges(picker):
    """The mouse, as the player uses it: the middle moves the box, an edge or
    a corner (a little outside counts too) resizes it, and beside it nothing
    happens."""
    p = picker(FakeScreen())
    start = p._box()
    _drag(p, _at(p._box(), .5, .5), (900, 900), (1380, 690))          # where it ends counts
    moved = p.area()
    assert (moved.width, moved.height) == (DEFAULT_AREA.width, DEFAULT_AREA.height)
    center = p._box().center()
    assert (center.x(), center.y()) == pytest.approx((1380, 690), abs=2)
    _drag(p, _at(p._box(), 1, 1, out=4), _at(p._box(), 1, 1, out=-60))
    small = p.area()
    assert small == dragged(moved, frozenset(("right", "bottom")), -64 / WIDTH, -64 / HEIGHT,
                            WIDTH / HEIGHT)
    assert (small.x, small.y) == (moved.x, moved.y) and small.width < moved.width
    _drag(p, _at(p._box(), 0, .5), _at(p._box(), 0, .5, out=50))
    assert p.area().x == pytest.approx(small.x - 50 / WIDTH)
    assert p.area().x + p.area().width == pytest.approx(small.x + small.width)
    assert p.area().y + p.area().height / 2 == pytest.approx(small.y + small.height / 2)
    box = p._box()
    assert box.width() / box.height() == pytest.approx(start.width() / start.height(), rel=.02)
    before = p.area()
    _drag(p, _at(p._box(), 1, 1, out=60), (2000, 1500))
    assert p.area() == before
    QTest.mousePress(p, Qt.MouseButton.RightButton, pos=p._box().center().toPoint())
    QTest.mouseMove(p, QPoint(10, 10))
    QTest.mouseRelease(p, Qt.MouseButton.RightButton, pos=QPoint(10, 10))
    assert p.area() == before


def test_a_release_that_went_elsewhere_ends_the_drag(picker):
    """Alt+Tab in the middle of one: the box followed the bare pointer after."""
    p = picker(FakeScreen())
    QTest.mousePress(p, Qt.MouseButton.LeftButton, pos=p._box().center().toPoint())
    assert p._held is not None
    before, none = p.area(), Qt.MouseButton.NoButton
    QApplication.sendEvent(p, QMouseEvent(QEvent.Type.MouseMove, QPointF(9, 9), QPointF(9, 9),
                                          none, none, Qt.KeyboardModifier.NoModifier))
    assert p._held is None and p.area() == before


@pytest.mark.parametrize("across, down, shape", [
    (.5, .5, "SizeAllCursor"), (0, .5, "SizeHorCursor"), (.5, 1, "SizeVerCursor"),
    (0, 0, "SizeFDiagCursor"), (1, 1, "SizeFDiagCursor"), (1, 0, "SizeBDiagCursor")])
def test_the_pointer_says_what_a_press_would_do(picker, across, down, shape):
    p = picker(FakeScreen())

    def over(x, y):
        none = Qt.MouseButton.NoButton
        QApplication.sendEvent(p, QMouseEvent(QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
                                              none, none, Qt.KeyboardModifier.NoModifier))
        return p.cursor().shape()

    assert over(*_at(p._box(), across, down)) == Qt.CursorShape[shape]
    assert over(5, 5) == Qt.CursorShape.ArrowCursor


def test_the_keys(picker):
    p = picker(FakeScreen())
    start = p._box()
    QTest.keyClick(p, Qt.Key.Key_Right)
    QTest.keyClick(p, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    moved = p._box()
    assert (moved.x() - start.x(), moved.y() - start.y()) == (1, 10)
    p._buttons["reset"].click()
    assert p.area() == DEFAULT_AREA
    QTest.keyClick(p, Qt.Key.Key_Escape)
    assert p.heard == ["closed"] and p.isHidden()


def test_closing_its_window_cancels(picker):
    p = picker(FakeScreen())
    p.close()                                                         # Alt+F4
    p.cancel()
    assert p.heard == ["closed"]


def test_a_picker_is_gone_before_the_next_test(gone_afterwards, picker):
    """Nothing of it is left to Python's collector (see the ``picker``
    fixture, whose own end is what this checks)."""
    p = picker(FakeScreen())
    gone_afterwards.extend((p, p._label))


@pytest.mark.parametrize("what", ["gone", "changed"])
def test_it_closes_when_its_screen_goes_or_changes(picker, what):
    """Qt deletes the screen of a monitor that is unplugged or switched off,
    and the next look would ask it for a picture. One with a new size or scale
    no longer has the window on it as it was. Nothing is saved."""
    app, screen, other = QApplication.instance(), FakeScreen("fov3_3170"), FakeScreen()
    followed = app.receivers(app.screenRemoved)
    p = picker(screen)
    assert app.receivers(app.screenRemoved) == followed + 1
    p._on_screen_removed(other)
    other.geometryChanged.emit(QRect(0, 0, 800, 600))
    assert p.heard == [] and p.isVisible()                            # another one's is not
    if what == "gone":
        p._on_screen_removed(screen)
    else:
        screen.geometryChanged.emit(QRect(0, 0, 1920, 1080))
    assert p.heard == ["closed"] and not p.isVisible() and not p._timer.isActive()
    looks = len(screen.grabs)
    screen.geometryChanged.emit(QRect(0, 0, 1280, 720))
    QTest.qWait(20)
    assert p.heard == ["closed"] and len(screen.grabs) == looks


def test_the_buttons_leave_the_keys_to_the_box(picker):
    p = picker(FakeScreen())
    assert {b.focusPolicy() for b in p._buttons.values()} == {Qt.FocusPolicy.NoFocus}


def test_auto_detect(picker):
    """The whole screen is read once, without this window or its label on it,
    and the box goes around the number at its usual size."""
    screen = FakeScreen("fov3_3170", at=(.3, .7), ratio=1.25)
    p = picker(screen, ScanArea(.6, .1, .1, .05))
    assert not _settled(p)[1]
    p._buttons["find"].click()
    assert p._said()[0] == "Looking for the number…" and p.windowOpacity() == 0
    p.find()                                                          # pressed again: one look
    assert _settled(p) is not None and p.windowOpacity() == 1
    whole, opacity, label = screen.grabs[1]
    assert whole == (0, 0, round(WIDTH / 1.25), round(HEIGHT / 1.25))
    assert opacity == 0 and not label
    area = p.area()
    assert (area.width, area.height) == (DEFAULT_AREA.width, DEFAULT_AREA.height)
    assert (area.x + area.width / 2, area.y + area.height / 2) == pytest.approx((.3, .7), abs=.02)
    p._look()
    assert _settled(p) == ("✓  Found 3,170: 1 × Quantainium", True)


def test_find_says_when_there_is_no_number(picker):
    p = picker(FakeScreen(), BOX)
    p.find()
    assert _settled(p) == ("Couldn't find a scan number on this screen", False)
    assert p.area() == BOX
    p._set_area(DEFAULT_AREA)                                         # the player moves on
    assert p._said()[0] == "No number found yet"


def test_moving_the_box_calls_a_find_off(picker, monkeypatch):
    """And it goes on reading: a find left open kept every later look from
    starting."""
    finds = []
    monkeypatch.setattr(picker_module, "find_number",
                        lambda _image, should_stop: finds.append(_until(should_stop)))
    screen = FakeScreen("fov3_3170")
    p = picker(screen, BOX)
    _settled(p)
    p.find()
    assert pump_until(lambda: len(screen.grabs) == 2)
    p.reset()                                                         # while it looks
    assert p._said()[0] == "No number found yet" and p.windowOpacity() == 1
    assert pump_until(lambda: p._reading is not None)
    assert finds == [True] and p.area() == DEFAULT_AREA and p._said()[1]
    p.find()
    p._set_area(BOX)                                                  # before it took its picture
    assert pump_until(lambda: p.windowOpacity() == 1)
    assert _settled(p)[0] == "No number found yet" and p.area() == BOX
    assert [grab[0] for grab in screen.grabs].count((0, 0, WIDTH, HEIGHT)) == 1


@pytest.mark.parametrize("at", [(.5, .36), (.04, .03), (.96, .97), (.31, .7), (.62, .51)])
def test_a_number_is_found_anywhere(qapp, at):
    """Also across the line between two pieces of the search."""
    screen = FakeScreen("p6_3400", at=at)
    found = picker_module.find_number(screen.image)
    assert found.text == "3,400" and found.digits == 1.0
    assert screen.number.contains(found.box)


def test_big_numbers_are_found_too(qapp):
    found = picker_module.find_number(FakeScreen("p6_3400", at=(.4, .55), scale=1.9).image)
    assert found.text == "3,400" and found.digits > 1


def test_the_number_nearest_the_usual_place_wins(qapp):
    """Another number on the screen can look like one."""
    screen = FakeScreen("p2_2000", at=(.1, .1))
    other = FakeScreen("p6_3400", at=(.5, .45))
    painter = QPainter(screen.image)
    painter.drawImage(other.number, other.image, other.number)
    painter.end()
    assert picker_module.find_number(screen.image).text == "3,400"


def test_a_search_ends_when_told_or_out_of_time(qapp, monkeypatch):
    """A whole screen of snow in the sun takes half a minute."""
    looked = []
    monkeypatch.setattr(picker_module, "hud_signature_reader",
                        lambda image, *_args: looked.append(image.size()))
    image = FakeScreen().image
    assert picker_module.find_number(image, lambda: len(looked) == 3) is None
    assert len(looked) == 3
    monkeypatch.setattr(picker_module, "FIND_SECONDS", -1)
    assert picker_module.find_number(image) is None and len(looked) == 3


def test_the_reader_stops_between_two_thresholds():
    asked = []

    def should_stop():
        asked.append(True)
        return len(asked) == 3

    blank = bytes(64 * 32)
    assert read_signature(64, 32, blank, 12, green=blank, blue=blank,
                          should_stop=should_stop) is None
    assert len(asked) == 3
    asked.clear()
    assert read_signature(64, 32, blank, 12, green=blank, blue=blank,
                          should_stop=lambda: asked.append(True)) is None
    assert len(asked) == 8                                            # every threshold it has


@pytest.mark.parametrize("width, height", [(2560, 1440), (1920, 1080), (5120, 1440), (1280, 1024)])
def test_the_pieces_cover_the_screen(width, height):
    """Every place a number can be is whole in some piece, the usual place is
    in the first, and no more are read than that takes."""
    pieces = search_pieces(width, height)
    assert 20 <= len(pieces) <= 60 and len(set(pieces)) == len(pieces)
    digit = DIGIT_HEIGHT_AT_1600 * DIGIT_SIZES[-1] * height / 1600
    room = 3.6 * digit / width, 1.1 * digit / height                  # the biggest number
    for i in range(41):
        for j in range(41):
            x, y = (1 - room[0]) * i / 40, (1 - room[1]) * j / 40
            assert any(p.x <= x + 1e-9 and x + room[0] <= p.x + p.width + 1e-9
                       and p.y <= y + 1e-9 and y + room[1] <= p.y + p.height + 1e-9
                       for p in pieces), (x, y)
    first = pieces[0]
    assert first.x < .5 < first.x + first.width and first.y < .365 < first.y + first.height
    assert all(p.x >= 0 and p.y >= 0 and p.x + p.width <= 1 + 1e-9 and p.y + p.height <= 1 + 1e-9
               for p in pieces)


def test_a_screen_that_gives_no_picture(picker):
    screen = FakeScreen()
    p = picker(screen, BOX)
    _settled(p)
    screen.image = QImage()
    p._look()
    p.find()
    assert _settled(p)[0] == "Couldn't find a scan number on this screen" and p.windowOpacity() == 1


def test_find_passes_over_a_number_that_fits_no_deposit(picker, monkeypatch):
    monkeypatch.setattr(picker_module, "hud_signature_reader",
                        lambda *a: ("3,171", QRect(5, 5, 60, 20)))
    p = picker(FakeScreen(), BOX)
    p.find()
    assert _settled(p)[0] == "Couldn't find a scan number on this screen" and p.area() == BOX


def test_its_own_label_is_never_read(picker, monkeypatch):
    """The label sits inside the box, on the screen the next look captures."""
    looked = []
    real = picker_module.read_any_size
    monkeypatch.setattr(picker_module, "read_any_size",
                        lambda image, *a: looked.append(image.copy()) or real(image, *a))
    screen = FakeScreen("fov3_3170")
    p = picker(screen)
    assert _settled(p)[1]
    label = p._label.geometry().translated(-p._box().toRect().topLeft())
    spot = label.center()
    painter = QPainter(screen.image)                                  # the label as captured
    painter.fillRect(p._label.geometry(), QColor("white"))
    painter.end()
    p._look()
    assert _settled(p)[1], "the number is still read"
    assert looked[-1].pixelColor(spot) == QColor("black")


def test_one_look_at_a_time_and_none_of_an_old_place(picker, monkeypatch):
    go, started = threading.Event(), []

    def slow(image, *_args):
        started.append(image.size())
        go.wait(5)
        return picker_module.Reading("3,170", QRect(5, 5, 60, 20), 1.0)

    monkeypatch.setattr(picker_module, "read_any_size", slow)
    p = picker(FakeScreen())
    assert pump_until(lambda: len(started) == 1)
    p._look()
    p._look()
    assert len(started) == 1
    p._set_area(BOX)                                                  # it moved meanwhile
    go.set()
    assert pump_until(lambda: len(started) == 2)                      # so it looks again
    assert started[1] == QSize(*BOX.rect(WIDTH, HEIGHT)[2:])
    assert _settled(p)[1]


def test_closing_stops_the_look_and_waits_for_it(picker, monkeypatch):
    """Whoever opened the window drops it on ``closed``, and a look that ended
    after that would report to a window that is gone. Waiting for a whole one
    froze Smart Citizen for 11 s over the real game, so it is stopped."""
    done = []

    def slow(_image, _height, _first, should_stop):
        done.append("stopped" if _until(should_stop) else "never")
        threading.Event().wait(.05)
        done.append("ended")

    monkeypatch.setattr(picker_module, "read_any_size", slow)
    p = picker(FakeScreen())
    p.closed.connect(lambda: done.append("closed"))
    assert p._busy
    p.cancel()
    assert done == ["stopped", "ended", "closed"]


def _until(should_stop):
    """What a long look does: ask now and then, for 5 s at most."""
    return any(should_stop() or threading.Event().wait(.005) for _ in range(1000))


def test_the_words_move_out_of_the_boxs_way(picker):
    p = picker(FakeScreen())
    low = p._panel.y()
    assert low > HEIGHT / 2
    p._set_area(replace(DEFAULT_AREA, y=.8))
    assert p._panel.y() < HEIGHT / 4
    p.reset()
    assert p._panel.y() == low


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_no_words_are_cut_off(picker, language):
    """The line about the keys gets what the four buttons leave, which is too
    little for it in the longer languages: it goes onto two lines there. (The
    buttons are not measured: the tests' font is nearly twice as wide as the
    app's, so the longest four have no room in it.)"""
    i18n.set_language(language)
    for ratio in (1, 2.5):      # 2560 and 1024 across, as Windows counts them
        p = picker(FakeScreen(ratio=ratio))
        for words in p._panel.findChildren(QLabel):
            size = words.size()
            assert size.height() >= (words.heightForWidth(size.width()) if words.wordWrap()
                                     else words.sizeHint().height()), words.text()
            assert words.wordWrap() or size.width() >= words.sizeHint().width(), words.text()
            assert p._panel.rect().contains(words.geometry()), words.text()


@pytest.mark.parametrize("area", [
    DEFAULT_AREA, ScanArea(0, 0, .05, .035), ScanArea(.95, .965, .05, .035),
    ScanArea(.3, 0, .24, .17), ScanArea(.3, .83, .24, .17)])
def test_nothing_is_drawn_inside_the_box(picker, area):
    """What the decoder reads is the game alone: the outline, the handles and
    the words all sit outside the box, wherever it is. Inside, the window has
    to keep a hint of color, or Windows sends a click there to the game."""
    p = picker(FakeScreen(), area)
    _settled(p)
    image = p.grab().toImage()
    box = p._box().toRect()
    inside = {image.pixelColor(x, y).getRgb()
              for x in range(box.left(), box.right() + 1, 2)
              for y in range(box.top(), box.bottom() + 1, 2)}
    edge = {image.pixelColor(x, y).getRgb() for x in (box.left(), box.right())
            for y in range(box.top(), box.bottom() + 1)}
    assert inside | edge == {(0, 0, 0, 1)}


# -- MainWindow opens it ---------------------------------------------------------------

@pytest.fixture
def window(monkeypatch):
    """A stand-in window with the real methods that open the box."""
    from src.gui.main_window import MainWindow
    game, desktop = FakeScreen(), FakeScreen()
    monkeypatch.setattr("src.gui.game_screen.game_screen", lambda: game)
    monkeypatch.setattr("src.gui.game_screen.running_game_screen", lambda: game)
    pickers = []

    class Picker(MagicMock):
        pass

    def make(*args):
        pickers.append((Picker(), args))
        return pickers[-1][0]

    monkeypatch.setattr(picker_module, "ScanAreaPicker", make)
    me = MagicMock(_scan_area_picker=None, _scan_area_from=None, _close_committed=False)
    me.screen.return_value = desktop
    for name in ("_set_sco_scan_area", "_set_sco_scan_area_from_drawer", "_make_scan_area_picker",
                 "_save_sco_scan_area", "_reset_sco_scan_area", "_on_scan_area_closed"):
        setattr(me, name, getattr(MainWindow, name).__get__(me))
    me.game, me.desktop, me.pickers = game, desktop, pickers
    return me


def test_the_box_opens_over_the_game(window):
    AppSettings.set_sco_scan_area(BOX)
    AppSettings.set_sco_label_size("large")
    window._set_sco_scan_area()
    (picker, args), = window.pickers
    assert args == (window.game, BOX, "large")
    window._sco_overlay.set_paused.assert_called_once_with(True)
    picker.begin.assert_called_once_with()
    window.lower.assert_not_called()                                  # it is on another screen
    window._set_sco_scan_area()                                       # pressed again: the same one
    assert len(window.pickers) == 1 and picker.begin.call_count == 2


def test_this_window_steps_behind_a_game_it_covers(window, monkeypatch):
    window.screen.return_value = window.game
    window._set_sco_scan_area()
    window.lower.assert_called_once_with()
    window._scan_area_picker = None
    monkeypatch.setattr("src.gui.game_screen.running_game_screen", lambda: None)
    window._set_sco_scan_area()                                       # no game behind it
    window.lower.assert_called_once_with()


def test_from_the_drawer_the_game_gets_the_focus_back(window, monkeypatch):
    """The drawer's Settings tab (5.0.0). The box shows before the drawer goes, or Windows would
    hand the focus to the game in between, and this window stays where it is."""
    given, order, overlay = [], [], window._sco_overlay
    monkeypatch.setattr("src.gui.main_window.give_focus_back", given.append)
    window.screen.return_value = window.game
    overlay.window_behind_drawer.side_effect = lambda: order.append("asked") or 77
    overlay.set_paused.side_effect = lambda on: order.append(("paused", on))
    made = window._make_scan_area_picker
    window._make_scan_area_picker = lambda: made() and (
        setattr(window._scan_area_picker.begin, "side_effect", lambda: order.append("box")) or True)
    window._set_sco_scan_area_from_drawer()
    assert order == ["asked", "box", ("paused", True)]
    window._on_scan_area_closed()
    assert order[-1] == ("paused", False) and given == [77]
    for moved in (window.lower, window.raise_, window.activateWindow):
        moved.assert_not_called()
    window._set_sco_scan_area()                                       # the Overlay tab's button
    window._on_scan_area_closed()
    assert given == [77]
    window.raise_.assert_called_once_with()


def test_saving_reaches_the_settings_the_overlay_and_the_tab(window):
    window._save_sco_scan_area(BOX)
    assert AppSettings.get_sco_scan_area() == BOX
    window._sco_overlay.set_scan_area.assert_called_once_with(BOX)
    window.overlay_tab.refresh_picture.assert_called_once_with()
    window._sco_overlay = None                                        # never started
    window._save_sco_scan_area(DEFAULT_AREA)
    assert AppSettings.get_sco_scan_area() == DEFAULT_AREA


def test_reset_puts_it_back_everywhere_at_once(window):
    AppSettings.set_sco_scan_area(BOX)
    window._reset_sco_scan_area()
    assert AppSettings.get_sco_scan_area() == DEFAULT_AREA
    assert AppSettings.settings().value(AppSettings.SCO_SCAN_AREA, "") == ""
    window._sco_overlay.set_scan_area.assert_called_once_with(DEFAULT_AREA)
    window.overlay_tab.refresh_picture.assert_called_once_with()
    # A box open on another screen goes along, so that its Save cannot bring
    # the old place back, and stays open.
    window._set_sco_scan_area()
    window._reset_sco_scan_area()
    window._scan_area_picker.reset.assert_called_once_with()
    window._scan_area_picker.cancel.assert_not_called()


def test_the_tabs_reset_button_resets(tmp_path, monkeypatch):
    """The press itself, in the real window, before any overlay was started."""
    from tests.gui_window import build_main_window, retire_main_window
    AppSettings.set_sco_scan_area(BOX)
    window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        AppSettings.set_sco_scan_area(BOX)
        window.overlay_tab.refresh_picture()
        button = window.overlay_tab._reset_area_btn
        assert button.isEnabled() and window.overlay_tab._picture._area == BOX
        button.click()
        assert AppSettings.get_sco_scan_area() == DEFAULT_AREA
        assert not button.isEnabled() and window.overlay_tab._picture._area == DEFAULT_AREA
        assert window._sco_overlay is None
    finally:
        retire_main_window(window)


def test_closing_it_brings_everything_back(window):
    window._set_sco_scan_area()
    picker = window._scan_area_picker
    window._on_scan_area_closed()
    assert window._scan_area_picker is None
    picker.deleteLater.assert_called_once_with()
    window._sco_overlay.set_paused.assert_called_with(False)
    window.raise_.assert_called_once_with()
    window.activateWindow.assert_called_once_with()


def test_an_overlay_built_meanwhile_waits_for_the_box_too(window, monkeypatch):
    """Started from another screen, or by the game, while the box is open."""
    from src.gui.main_window import MainWindow
    overlays = MagicMock()
    monkeypatch.setattr("src.gui.sco_overlay.ScoOverlay", overlays)
    for picker in (None, MagicMock()):
        window._sco_overlay, window._scan_area_picker = None, picker
        MainWindow._ready_sco_overlay(window)
        overlays.return_value.set_paused.assert_called_with(picker is not None)
    # And its countdown goes to the Overlay tab's button.
    overlays.return_value.sample_left.connect.assert_called_with(
        window.overlay_tab.set_sample_left)


def test_a_run_of_options_hands_the_overlay_the_box():
    from src.gui.main_window import MainWindow
    AppSettings.set_sco_scan_area(BOX)
    me = MagicMock()
    me._sco_overlay.is_running.return_value = False
    MainWindow._apply_sco_options(me)
    me._sco_overlay.set_scan_area.assert_called_once_with(BOX)
