"""Grab part of a screen for the screen readers, in HDR where the screen has
Windows HDR on (#770).

The mining scan reader (``sco_overlay``), Safe Citizen's interdiction warning
reader (``interdiction_watch``) and Set scan area (``sco_scan_area``) all grab
through ``grab``, which takes what ``QScreen.grabWindow(0, x, y, w, h)`` takes
and gives the same kind of ``QImage``. On a monitor with HDR on it reads the
desktop through ``hdr_capture`` and tone-maps it (``hdr_tonemap``), so the
HUD's white digits and text stay sharp instead of clipping; anywhere else, or
when that fails, it is Qt's own grab.

A monitor's duplication is made once and shared by the three, since Windows
lets a program have one a monitor. One that fails is not tried again for
``RETRY_AFTER_S``, and the Overlay tab's line says so (``hdr_status``).
"""
from __future__ import annotations

import logging
import time
from enum import Enum
from typing import Callable, Optional

from PyQt6.QtGui import QImage, QScreen

from src.utils.hdr_capture import DesktopDuplication
from src.utils.hdr_display import DISPLAYS, HdrDisplays, HdrInfo

logger = logging.getLogger(__name__)

# After a failure, how long a monitor keeps Qt's capture before HDR capture is
# tried again (a driver update, a monitor plugged into the other card).
RETRY_AFTER_S = 60.0


class HdrStatus(Enum):
    """What the Overlay tab's line says about the game's screen."""
    OFF = "off"           # no HDR (or not Windows): the line is hidden
    HDR = "hdr"           # HDR on, read in HDR
    FAILED = "failed"     # HDR on, HDR capture failed: Qt's capture is used


class ScreenGrabber:
    """``grab`` and ``hdr_status`` for every screen, with each monitor's
    duplication kept between grabs."""

    def __init__(self, displays: HdrDisplays = DISPLAYS,
                 open_duplication: Callable[[str], DesktopDuplication] = DesktopDuplication,
                 clock: Callable[[], float] = time.monotonic):
        self._displays, self._open, self._clock = displays, open_duplication, clock
        self._duplications: dict[str, DesktopDuplication] = {}
        self._failed_at: dict[str, float] = {}
        self._modes: dict[str, str] = {}

    @staticmethod
    def _name(screen) -> str:
        name = getattr(screen, "name", None)
        try:
            return name() if callable(name) else ""
        except RuntimeError:              # a screen Qt has already dropped
            return ""

    def _hdr_info(self, screen) -> Optional[HdrInfo]:
        name = self._name(screen)
        info = self._displays.info(name) if name else None
        return info if info is not None and info.hdr else None

    def _duplication(self, name: str) -> Optional[DesktopDuplication]:
        dup = self._duplications.get(name)
        if dup is not None:
            return dup
        failed = self._failed_at.get(name)
        if failed is not None and self._clock() - failed < RETRY_AFTER_S:
            return None
        try:
            dup = self._open(name)
        except Exception as e:  # noqa: BLE001 (any failure falls back to Qt's grab)
            self._fail(name, e)
            return None
        logger.info(f"HDR: capturing {name} in HDR ({dup.width}x{dup.height})")
        self._failed_at.pop(name, None)
        self._duplications[name] = dup
        return dup

    def _fail(self, name: str, error: Exception) -> None:
        if name not in self._failed_at:
            logger.warning(f"HDR: HDR capture of {name} is not available, so the standard"
                           f" capture is used ({error})")
        self._failed_at[name] = self._clock()
        dup = self._duplications.pop(name, None)
        if dup is not None:
            dup.close()

    def _log_mode(self, name: str, mode: str) -> None:
        if self._modes.get(name) != mode:
            self._modes[name] = mode
            logger.info(f"Screen readers on {name or 'the screen'}: {mode} capture")

    def grab(self, screen: QScreen, x: int, y: int, width: int, height: int) -> QImage:
        """``screen.grabWindow(0, x, y, width, height).toImage()``, read in HDR
        when *screen* has HDR on. *x* and *y* count from the screen's own
        top-left, in Qt's logical pixels, as ``grabWindow`` takes them."""
        info = self._hdr_info(screen)
        if info is not None:
            image = self._grab_hdr(screen, info, x, y, width, height)
            if image is not None:
                self._log_mode(self._name(screen), "HDR")
                return image
        self._log_mode(self._name(screen), "standard")
        return screen.grabWindow(0, x, y, width, height).toImage()

    def _grab_hdr(self, screen: QScreen, info: HdrInfo, x: int, y: int,
                  width: int, height: int) -> Optional[QImage]:
        name = self._name(screen)
        dup = self._duplication(name)
        if dup is None:
            return None
        ratio = screen.devicePixelRatio() or 1.0
        try:
            pixels, got_w, got_h = dup.grab(round(x * ratio), round(y * ratio),
                                            round(width * ratio), round(height * ratio),
                                            info.sdr_white_nits)
        except Exception as e:  # noqa: BLE001 (any failure falls back to Qt's grab)
            self._fail(name, e)
            return None
        if not got_w or not got_h:
            return QImage()
        image = QImage(pixels, got_w, got_h, got_w * 4, QImage.Format.Format_RGBX8888).copy()
        image.setDevicePixelRatio(ratio)
        return image

    def hdr_status(self, screen: Optional[QScreen]) -> HdrStatus:
        """What the Overlay tab's line says about *screen*. Opens the
        duplication when nothing has yet, so the line is right before the
        overlay starts."""
        if screen is None or self._hdr_info(screen) is None:
            return HdrStatus.OFF
        return HdrStatus.HDR if self._duplication(self._name(screen)) else HdrStatus.FAILED

    def close(self) -> None:
        for dup in self._duplications.values():
            dup.close()
        self._duplications.clear()


GRABBER = ScreenGrabber()


def grab(screen: QScreen, x: int, y: int, width: int, height: int) -> QImage:
    """``GRABBER.grab``: see ``ScreenGrabber.grab``."""
    return GRABBER.grab(screen, x, y, width, height)


def hdr_status(screen: Optional[QScreen]) -> HdrStatus:
    return GRABBER.hdr_status(screen)
