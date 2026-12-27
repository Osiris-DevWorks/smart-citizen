"""Which monitors have Windows HDR on, and their SDR white level (#770).

Qt-free. Asks Windows' display configuration (``QueryDisplayConfig`` and
``DisplayConfigGetDeviceInfo``) about each active monitor, by its GDI device
name (``\\\\.\\DISPLAY1``), the name Qt gives a ``QScreen`` on Windows. Only
Windows' own settings are read: nothing here touches Star Citizen.

HDR counts as on where Windows 11 24H2's advanced colour info says the active
colour mode is HDR, and on older Windows where advanced colour is enabled.
(24H2 also enables advanced colour for Auto Color Management on an SDR
monitor, which composes in SDR white and needs nothing of this.)
"""
from __future__ import annotations

import ctypes
import logging
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional

from src.utils.hdr_tonemap import DEFAULT_SDR_WHITE_NITS

logger = logging.getLogger(__name__)

# How long an answer is kept before Windows is asked again: a player can turn
# HDR on or off while the app runs, and a capture asks four times a second.
CACHE_S = 2.0


@dataclass(frozen=True)
class HdrInfo:
    """One monitor: whether HDR is on, and its SDR content brightness."""
    hdr: bool
    sdr_white_nits: float = DEFAULT_SDR_WHITE_NITS


# -- Windows' display configuration -----------------------------------------

_QDC_ONLY_ACTIVE_PATHS = 2
_GET_SOURCE_NAME = 1
_GET_ADVANCED_COLOR_INFO = 9
_GET_SDR_WHITE_LEVEL = 11
_GET_ADVANCED_COLOR_INFO_2 = 15
_COLOR_MODE_HDR = 2
_ERROR_SUCCESS = 0


class _Luid(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_int32)]


class _PathSource(ctypes.Structure):
    _fields_ = [("adapter", _Luid), ("id", ctypes.c_uint32),
                ("mode_index", ctypes.c_uint32), ("flags", ctypes.c_uint32)]


class _PathTarget(ctypes.Structure):
    _fields_ = [("adapter", _Luid), ("id", ctypes.c_uint32), ("mode_index", ctypes.c_uint32),
                ("technology", ctypes.c_uint32), ("rotation", ctypes.c_uint32),
                ("scaling", ctypes.c_uint32), ("refresh_num", ctypes.c_uint32),
                ("refresh_den", ctypes.c_uint32), ("scanline", ctypes.c_uint32),
                ("available", ctypes.c_int32), ("flags", ctypes.c_uint32)]


class _PathInfo(ctypes.Structure):
    _fields_ = [("source", _PathSource), ("target", _PathTarget), ("flags", ctypes.c_uint32)]


class _ModeInfo(ctypes.Structure):
    # Only its size matters here: Windows fills an array of them.
    _fields_ = [("bytes", ctypes.c_byte * 64)]


class _Header(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("size", ctypes.c_uint32),
                ("adapter", _Luid), ("id", ctypes.c_uint32)]


class _SourceName(ctypes.Structure):
    _fields_ = [("header", _Header), ("gdi_name", ctypes.c_wchar * 32)]


class _AdvancedColor(ctypes.Structure):
    _fields_ = [("header", _Header), ("value", ctypes.c_uint32),
                ("encoding", ctypes.c_uint32), ("bits", ctypes.c_uint32)]


class _AdvancedColor2(ctypes.Structure):
    _fields_ = [("header", _Header), ("value", ctypes.c_uint32), ("encoding", ctypes.c_uint32),
                ("bits", ctypes.c_uint32), ("mode", ctypes.c_uint32)]


class _SdrWhite(ctypes.Structure):
    _fields_ = [("header", _Header), ("level", ctypes.c_uint32)]


def _ask(get_info, info, kind: int, adapter: _Luid, target: int) -> bool:
    info.header.type = kind
    info.header.size = ctypes.sizeof(info)
    info.header.adapter = adapter
    info.header.id = target
    return get_info(ctypes.byref(info)) == _ERROR_SUCCESS


def _target_info(get_info, adapter: _Luid, target: int) -> HdrInfo:
    hdr = False
    second = _AdvancedColor2()
    if _ask(get_info, second, _GET_ADVANCED_COLOR_INFO_2, adapter, target):
        hdr = second.mode == _COLOR_MODE_HDR
    else:
        first = _AdvancedColor()
        if _ask(get_info, first, _GET_ADVANCED_COLOR_INFO, adapter, target):
            hdr = bool(first.value & 0b10)          # advancedColorEnabled
    white = _SdrWhite()
    nits = DEFAULT_SDR_WHITE_NITS
    if _ask(get_info, white, _GET_SDR_WHITE_LEVEL, adapter, target) and white.level:
        nits = white.level * 80.0 / 1000.0          # 1000 is 80 nits
    return HdrInfo(hdr, nits)


def read_displays() -> dict[str, HdrInfo]:
    """Every active monitor's HDR state by GDI device name; {} off Windows or
    when Windows will not say."""
    if sys.platform != "win32":
        return {}
    try:
        user32 = ctypes.WinDLL("user32")
        sizes = user32.GetDisplayConfigBufferSizes
        query = user32.QueryDisplayConfig
        get_info = user32.DisplayConfigGetDeviceInfo
        get_info.argtypes = [ctypes.c_void_p]
        get_info.restype = ctypes.c_long
        paths_n, modes_n = ctypes.c_uint32(), ctypes.c_uint32()
        if sizes(_QDC_ONLY_ACTIVE_PATHS, ctypes.byref(paths_n), ctypes.byref(modes_n)):
            return {}
        paths = (_PathInfo * max(paths_n.value, 1))()
        modes = (_ModeInfo * max(modes_n.value, 1))()
        if query(_QDC_ONLY_ACTIVE_PATHS, ctypes.byref(paths_n), paths,
                 ctypes.byref(modes_n), modes, None):
            return {}
        found: dict[str, HdrInfo] = {}
        for path in paths[:paths_n.value]:
            name = _SourceName()
            if not _ask(get_info, name, _GET_SOURCE_NAME, path.source.adapter, path.source.id):
                continue
            found[name.gdi_name.upper()] = _target_info(
                get_info, path.target.adapter, path.target.id)
        return found
    except (OSError, AttributeError, ValueError) as e:
        logger.debug(f"HDR: could not read the display configuration ({e})")
        return {}


# -- the cached answer --------------------------------------------------------

class HdrDisplays:
    """``read_displays`` asked at most every ``CACHE_S``."""

    def __init__(self, read: Callable[[], dict[str, HdrInfo]] = read_displays,
                 clock: Callable[[], float] = time.monotonic):
        self._read, self._clock = read, clock
        self._at: Optional[float] = None
        self._displays: dict[str, HdrInfo] = {}

    def info(self, device_name: str) -> Optional[HdrInfo]:
        """The monitor named *device_name*, None when Windows does not know it."""
        now = self._clock()
        if self._at is None or now - self._at >= CACHE_S:
            displays = self._read()
            if displays != self._displays:
                for name, info in displays.items():
                    if info != self._displays.get(name):
                        logger.info(f"HDR: {name} has HDR {'on' if info.hdr else 'off'}"
                                    f" (SDR white {info.sdr_white_nits:.0f} nits)")
            self._displays, self._at = displays, now
        return self._displays.get((device_name or "").upper())


DISPLAYS = HdrDisplays()
