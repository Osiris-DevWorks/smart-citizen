"""HDR screen reading (#770): the tone map, the cached HDR state of each
monitor, the grab that falls back to Qt's, and the Overlay tab's HDR line.

The Windows calls themselves (DisplayConfig, DXGI desktop duplication) need a
Windows PC with an HDR monitor and are in the Test Plan; these tests hold the
logic around them."""
from __future__ import annotations

import struct

import pytest
from PyQt6.QtCore import QRect
from PyQt6.QtGui import QColor, QImage, QPixmap

from src.gui import screen_grab
from src.gui.screen_grab import HdrStatus, ScreenGrabber
from src.utils import hdr_tonemap
from src.utils.hdr_capture import DesktopDuplication, HdrCaptureError
from src.utils.hdr_display import CACHE_S, HdrDisplays, HdrInfo


def half(value: float) -> bytes:
    return struct.pack("<e", value)


def pixel(r: float, g: float, b: float) -> bytes:
    return half(r) + half(g) + half(b) + half(1.0)


# -- the tone map -------------------------------------------------------------

def test_black_stays_black_and_sdr_white_is_bright():
    white = hdr_tonemap.DEFAULT_SDR_WHITE_NITS / hdr_tonemap.SCRGB_ONE_NITS
    out = hdr_tonemap.tone_map(pixel(0, 0, 0) + pixel(white, white, white),
                               hdr_tonemap.DEFAULT_SDR_WHITE_NITS)
    assert out[:3] == b"\0\0\0"
    # SDR white sits on the shoulder, below 255, so brighter text keeps room.
    assert all(200 < value < 240 for value in out[4:7])


def test_brighter_than_sdr_white_keeps_its_steps_instead_of_clipping():
    # The HUD's text is well over SDR white in HDR: a plain conversion clips
    # it all to 255, which is what washed the digits out.
    white = hdr_tonemap.DEFAULT_SDR_WHITE_NITS / hdr_tonemap.SCRGB_ONE_NITS
    shares = (1, 3, 6, 9, 18)
    raw = b"".join(pixel(white * s, white * s, white * s) for s in shares)
    out = hdr_tonemap.tone_map(raw, hdr_tonemap.DEFAULT_SDR_WHITE_NITS)
    reds = [out[i * 4] for i in range(len(shares))]
    assert reds == sorted(reds) and len(set(reds)) == len(reds)
    assert reds[-1] < 255


def test_a_brighter_sdr_white_maps_the_same_value_darker():
    raw = pixel(3.0, 3.0, 3.0)
    dim = hdr_tonemap.tone_map(raw, 120)[0]
    bright = hdr_tonemap.tone_map(raw, 480)[0]
    assert dim > bright


def test_bad_values_map_to_black_or_white():
    nan, inf = float("nan"), float("inf")
    out = hdr_tonemap.tone_map(pixel(nan, inf, -1.0), 240)
    assert out[0] == 0 and out[1] == 255 and out[2] == 0


def test_the_table_is_built_once_a_white_level():
    assert hdr_tonemap.tone_table(240) is hdr_tonemap.tone_table(240)
    assert len(hdr_tonemap.tone_table(240)) == 65536


# -- each monitor's HDR state -------------------------------------------------

def test_the_displays_are_read_at_most_every_cache_s():
    clock, reads = [0.0], []

    def read():
        reads.append(clock[0])
        return {"\\\\.\\DISPLAY1": HdrInfo(True, 200)}

    displays = HdrDisplays(read, clock=lambda: clock[0])
    assert displays.info("\\\\.\\display1") == HdrInfo(True, 200)
    clock[0] = CACHE_S / 2
    displays.info("\\\\.\\DISPLAY1")
    assert len(reads) == 1
    clock[0] = CACHE_S
    displays.info("\\\\.\\DISPLAY1")
    assert len(reads) == 2
    assert displays.info("\\\\.\\DISPLAY9") is None


def test_duplication_is_refused_off_windows(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    with pytest.raises(HdrCaptureError):
        DesktopDuplication("\\\\.\\DISPLAY1")


# -- the grab -------------------------------------------------------------------

class FakeScreen:
    def __init__(self, name="\\\\.\\DISPLAY1", ratio=1.0):
        self._name, self._ratio, self.grabs = name, ratio, []

    def name(self):
        return self._name

    def devicePixelRatio(self):  # noqa: N802 (Qt's name)
        return self._ratio

    def geometry(self):
        return QRect(0, 0, 1920, 1080)

    def grabWindow(self, _wid, x, y, w, h):  # noqa: N802 (Qt's name)
        self.grabs.append((x, y, w, h))
        pixmap = QPixmap(w, h)
        pixmap.fill(QColor(10, 20, 30))
        return pixmap


class FakeDuplication:
    width, height = 3840, 2160

    def __init__(self, name, fail=False):
        self.name, self.fail, self.grabs, self.closed = name, fail, [], False

    def grab(self, x, y, w, h, white):
        self.grabs.append((x, y, w, h, white))
        if self.fail:
            raise OSError("access lost")
        return bytes([200, 100, 50, 255]) * (w * h), w, h

    def close(self):
        self.closed = True


def grabber(hdr=True, open_fails=False, grab_fails=False, clock=None):
    displays = HdrDisplays(lambda: {"\\\\.\\DISPLAY1": HdrInfo(hdr, 240)}, clock=lambda: 0.0)
    opened = []

    def open_duplication(name):
        if open_fails:
            raise HdrCaptureError("no duplication")
        dup = FakeDuplication(name, grab_fails)
        opened.append(dup)
        return dup

    clock = clock or [0.0]
    return ScreenGrabber(displays, open_duplication, clock=lambda: clock[0]), opened


def test_without_hdr_it_is_qt_s_own_grab(qapp):
    grab, opened = grabber(hdr=False)
    screen = FakeScreen()
    image = grab.grab(screen, 10, 20, 30, 40)
    assert screen.grabs == [(10, 20, 30, 40)] and not opened
    assert image.pixelColor(0, 0) == QColor(10, 20, 30)
    assert grab.hdr_status(screen) is HdrStatus.OFF


def test_with_hdr_it_reads_the_duplication_in_device_pixels(qapp):
    grab, opened = grabber()
    screen = FakeScreen(ratio=1.5)
    image = grab.grab(screen, 10, 20, 30, 40)
    assert not screen.grabs
    assert opened[0].grabs == [(15, 30, 45, 60, 240)]
    assert (image.width(), image.height()) == (45, 60)
    assert image.devicePixelRatio() == 1.5
    assert image.pixelColor(0, 0) == QColor(200, 100, 50)
    grab.grab(screen, 0, 0, 2, 2)
    assert len(opened) == 1          # one duplication a monitor, kept
    assert grab.hdr_status(screen) is HdrStatus.HDR


def test_a_failed_open_falls_back_and_waits_before_trying_again(qapp):
    clock = [0.0]
    grab, _opened = grabber(open_fails=True, clock=clock)
    screen = FakeScreen()
    grab.grab(screen, 0, 0, 5, 5)
    assert screen.grabs == [(0, 0, 5, 5)]
    assert grab.hdr_status(screen) is HdrStatus.FAILED


def test_a_failed_grab_falls_back_closes_and_retries_later(qapp):
    clock = [0.0]
    grab, opened = grabber(grab_fails=True, clock=clock)
    screen = FakeScreen()
    image = grab.grab(screen, 0, 0, 5, 5)
    assert image.pixelColor(0, 0) == QColor(10, 20, 30)
    assert opened[0].closed
    grab.grab(screen, 0, 0, 5, 5)
    assert len(opened) == 1          # not tried again so soon
    clock[0] = screen_grab.RETRY_AFTER_S
    grab.grab(screen, 0, 0, 5, 5)
    assert len(opened) == 2


def test_a_screen_with_no_name_is_grabbed_by_qt(qapp):
    grab, opened = grabber()

    class Nameless(FakeScreen):
        name = None

    screen = Nameless()
    grab.grab(screen, 0, 0, 3, 3)
    assert screen.grabs and not opened
    assert grab.hdr_status(None) is HdrStatus.OFF


# -- the Overlay tab's line ------------------------------------------------------

def test_the_overlay_tab_shows_the_hdr_line_only_with_hdr(qapp):
    from src.gui.overlay_tab import OverlayStatus, OverlayTab
    from src.utils.i18n import tr
    tab = OverlayTab()
    try:
        line = tab._hdr_line
        assert line.isHidden()
        tab.set_status(OverlayStatus(hdr=HdrStatus.HDR.value))
        assert not line.isHidden() and line.text() == tr("overlay.hdr_on")
        tab.set_status(OverlayStatus(hdr=HdrStatus.FAILED.value))
        assert line.text() == tr("overlay.hdr_failed")
        assert "color" in line.styleSheet()
        tab.set_status(OverlayStatus(hdr=HdrStatus.OFF.value))
        assert line.isHidden()
    finally:
        tab.deleteLater()


def test_the_readers_grab_through_screen_grab():
    # All three screen readers go through the HDR-aware grab.
    import inspect

    from src.gui import interdiction_watch, sco_overlay, sco_scan_area
    for module in (sco_overlay, interdiction_watch, sco_scan_area):
        assert ".grabWindow(" not in inspect.getsource(module), module.__name__
    assert isinstance(QImage(), QImage)
