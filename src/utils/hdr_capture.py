"""Capture part of an HDR monitor in 16-bit float (#770).

Qt-free; Windows 10 1703 or later. Qt's ``grabWindow`` copies the desktop
through GDI, which on a monitor with Windows HDR on gets Windows' own SDR copy
of the screen: everything brighter than the SDR white level is cut off at
white. This reads the desktop as Windows composes it instead, through DXGI
desktop duplication (``IDXGIOutput5::DuplicateOutput1``) in
``DXGI_FORMAT_R16G16B16A16_FLOAT``, scRGB, and hands the part asked for to
``hdr_tonemap`` for the readers.

Desktop duplication is the screen capture OBS and Windows' own tools use: it
reads the composed desktop from the graphics card, with no handle to any game,
no hook and no injection, so Easy Anti-Cheat has nothing to see.

The COM calls go through each interface's table of methods by index, as
``ctypes`` has no COM of its own; the indices are the order of the methods in
the Windows SDK headers. Everything that fails raises ``HdrCaptureError``, and
``screen_grab`` then falls back to Qt's capture.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from ctypes import POINTER, byref, c_int, c_int64, c_long, c_uint, c_void_p, c_wchar
from typing import Optional

from src.utils.hdr_tonemap import HDR_PIXEL_BYTES, tone_map

logger = logging.getLogger(__name__)

_FLOAT16_RGBA = 10                  # DXGI_FORMAT_R16G16B16A16_FLOAT
_ROTATION_UNSPECIFIED, _ROTATION_IDENTITY = 0, 1
_D3D_DRIVER_TYPE_UNKNOWN = 0
_D3D11_SDK_VERSION = 7
_USAGE_DEFAULT, _USAGE_STAGING = 0, 3
_CPU_ACCESS_READ = 0x20000
_MAP_READ = 1

_NOT_FOUND = -2005270526            # DXGI_ERROR_NOT_FOUND, 0x887A0002
_ACCESS_LOST = -2005270490          # DXGI_ERROR_ACCESS_LOST, 0x887A0026
_WAIT_TIMEOUT = -2005270489         # DXGI_ERROR_WAIT_TIMEOUT, 0x887A0027

# How long a capture waits for the first picture of a new duplication, which
# Windows hands over at the next change on the screen (a game redraws its
# screen every frame).
FIRST_FRAME_WAIT_MS = 100

# Each interface's methods, by their place in its table (Windows SDK order).
_RELEASE = 2
_QUERY_INTERFACE = 0
_FACTORY1_ENUM_ADAPTERS1 = 12
_ADAPTER_ENUM_OUTPUTS = 7
_OUTPUT_GET_DESC = 7
_OUTPUT5_DUPLICATE_OUTPUT1 = 26
_DUPLICATION_GET_DESC = 7
_DUPLICATION_ACQUIRE_NEXT_FRAME = 8
_DUPLICATION_RELEASE_FRAME = 14
_DEVICE_CREATE_TEXTURE_2D = 5
_CONTEXT_MAP = 14
_CONTEXT_UNMAP = 15
_CONTEXT_COPY_SUBRESOURCE_REGION = 46
_CONTEXT_COPY_RESOURCE = 47


class HdrCaptureError(Exception):
    """Desktop duplication cannot be used here (or stopped working)."""


class _Guid(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16),
                ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "_Guid":
        import uuid
        raw = uuid.UUID(text).bytes_le
        return cls.from_buffer_copy(raw)


_IID_FACTORY1 = _Guid.of("770aae78-f26f-4dba-a829-253c83d1b387")
_IID_OUTPUT5 = _Guid.of("80a07424-ab52-42eb-833c-0c42fd282d98")
_IID_TEXTURE_2D = _Guid.of("6f15aaf2-d208-4e89-9ab4-489535d34f9c")


class _Rect(ctypes.Structure):
    _fields_ = [("left", c_long), ("top", c_long), ("right", c_long), ("bottom", c_long)]


class _OutputDesc(ctypes.Structure):
    _fields_ = [("name", c_wchar * 32), ("desktop", _Rect), ("attached", c_int),
                ("rotation", c_uint), ("monitor", c_void_p)]


class _DuplicationDesc(ctypes.Structure):
    _fields_ = [("width", c_uint), ("height", c_uint), ("refresh_num", c_uint),
                ("refresh_den", c_uint), ("format", c_uint), ("scanline", c_uint),
                ("scaling", c_uint), ("rotation", c_uint), ("in_system_memory", c_int)]


class _FrameInfo(ctypes.Structure):
    _fields_ = [("last_present", c_int64), ("last_mouse", c_int64), ("frames", c_uint),
                ("coalesced", c_int), ("protected_masked", c_int), ("pointer_x", c_long),
                ("pointer_y", c_long), ("pointer_visible", c_int), ("metadata", c_uint),
                ("pointer_shape", c_uint)]


class _TextureDesc(ctypes.Structure):
    _fields_ = [("width", c_uint), ("height", c_uint), ("mips", c_uint), ("array", c_uint),
                ("format", c_uint), ("samples", c_uint), ("quality", c_uint), ("usage", c_uint),
                ("bind", c_uint), ("cpu", c_uint), ("misc", c_uint)]


class _Box(ctypes.Structure):
    _fields_ = [("left", c_uint), ("top", c_uint), ("front", c_uint),
                ("right", c_uint), ("bottom", c_uint), ("back", c_uint)]


class _Mapped(ctypes.Structure):
    _fields_ = [("data", c_void_p), ("row_pitch", c_uint), ("depth_pitch", c_uint)]


def _call(obj: int, index: int, *args, restype=c_long, argtypes=()):
    """Method *index* of the COM object at *obj*."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
    method = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)(table[index])
    return method(obj, *args)


def _check(hr: int, what: str) -> None:
    if hr < 0:
        raise HdrCaptureError(f"{what} failed (0x{hr & 0xFFFFFFFF:08X})")


def _release(obj: Optional[int]) -> None:
    if obj:
        _call(obj, _RELEASE, restype=c_uint)


def _query(obj: int, iid: _Guid, what: str) -> int:
    out = c_void_p()
    _check(_call(obj, _QUERY_INTERFACE, byref(iid), byref(out),
                 argtypes=(POINTER(_Guid), POINTER(c_void_p))), what)
    return out.value


class DesktopDuplication:
    """One monitor's desktop, read in 16-bit float.

    Made for the GDI device name Qt gives the screen (``\\\\.\\DISPLAY1``).
    Raises ``HdrCaptureError`` where duplication cannot be had: not Windows, a
    monitor on another graphics card than its output (some laptops), a turned
    monitor, or a Windows older than 10 1703.
    """

    def __init__(self, device_name: str):
        if sys.platform != "win32":
            raise HdrCaptureError("not Windows")
        self.device_name = device_name
        self._lock = threading.Lock()
        self._output5 = self._device = self._context = self._dup = None
        self._desktop = self._staging = None
        self._staging_size = (0, 0)
        self.width = self.height = 0
        try:
            self._open(device_name)
        except Exception:
            self.close()
            raise

    # -- opening ---------------------------------------------------------------

    def _open(self, device_name: str) -> None:
        try:
            dxgi = ctypes.WinDLL("dxgi")
            d3d11 = ctypes.WinDLL("d3d11")
        except OSError as e:
            raise HdrCaptureError(f"no DXGI ({e})") from e
        factory = c_void_p()
        _check(dxgi.CreateDXGIFactory1(byref(_IID_FACTORY1), byref(factory)),
               "CreateDXGIFactory1")
        adapter = output = None
        try:
            adapter, output = self._find_output(factory.value, device_name)
            self._output5 = _query(output, _IID_OUTPUT5, "IDXGIOutput5")
            device, context = c_void_p(), c_void_p()
            level = c_uint()
            create = d3d11.D3D11CreateDevice
            create.restype = c_long
            _check(create(c_void_p(adapter), _D3D_DRIVER_TYPE_UNKNOWN, None, 0, None, 0,
                          _D3D11_SDK_VERSION, byref(device), byref(level), byref(context)),
                   "D3D11CreateDevice")
            self._device, self._context = device.value, context.value
            self._duplicate()
        finally:
            _release(output)
            _release(adapter)
            _release(factory.value)

    @staticmethod
    def _find_output(factory: int, device_name: str) -> tuple[int, int]:
        wanted = device_name.upper()
        index = 0
        while True:
            adapter = c_void_p()
            hr = _call(factory, _FACTORY1_ENUM_ADAPTERS1, index, byref(adapter),
                       argtypes=(c_uint, POINTER(c_void_p)))
            if hr == _NOT_FOUND:
                raise HdrCaptureError(f"no graphics output is {device_name}")
            _check(hr, "EnumAdapters1")
            place = 0
            while True:
                output = c_void_p()
                hr = _call(adapter.value, _ADAPTER_ENUM_OUTPUTS, place, byref(output),
                           argtypes=(c_uint, POINTER(c_void_p)))
                if hr == _NOT_FOUND:
                    break
                _check(hr, "EnumOutputs")
                desc = _OutputDesc()
                _check(_call(output.value, _OUTPUT_GET_DESC, byref(desc),
                             argtypes=(POINTER(_OutputDesc),)), "IDXGIOutput::GetDesc")
                if desc.name.upper() == wanted:
                    if desc.rotation not in (_ROTATION_UNSPECIFIED, _ROTATION_IDENTITY):
                        _release(output.value)
                        _release(adapter.value)
                        raise HdrCaptureError(f"{device_name} is turned")
                    return adapter.value, output.value
                _release(output.value)
                place += 1
            _release(adapter.value)
            index += 1

    def _duplicate(self) -> None:
        _release(self._dup)
        self._dup = None
        dup = c_void_p()
        formats = (c_uint * 1)(_FLOAT16_RGBA)
        _check(_call(self._output5, _OUTPUT5_DUPLICATE_OUTPUT1, c_void_p(self._device), 0, 1,
                     formats, byref(dup),
                     argtypes=(c_void_p, c_uint, c_uint, POINTER(c_uint), POINTER(c_void_p))),
               "DuplicateOutput1")
        self._dup = dup.value
        desc = _DuplicationDesc()
        _call(self._dup, _DUPLICATION_GET_DESC, byref(desc),
              restype=None, argtypes=(POINTER(_DuplicationDesc),))
        if desc.format != _FLOAT16_RGBA:
            raise HdrCaptureError(f"the desktop came as format {desc.format}, not 16-bit float")
        if (desc.width, desc.height) != (self.width, self.height):
            _release(self._desktop)
            self._desktop = None
        self.width, self.height = desc.width, desc.height

    def _texture(self, width: int, height: int, usage: int, cpu: int) -> int:
        desc = _TextureDesc(width, height, 1, 1, _FLOAT16_RGBA, 1, 0, usage, 0, cpu, 0)
        out = c_void_p()
        _check(_call(self._device, _DEVICE_CREATE_TEXTURE_2D, byref(desc), None, byref(out),
                     argtypes=(POINTER(_TextureDesc), c_void_p, POINTER(c_void_p))),
               "CreateTexture2D")
        return out.value

    # -- reading ---------------------------------------------------------------

    def _take_frame(self, wait_ms: int) -> None:
        """Copy the newest desktop into ``_desktop``, when Windows has one."""
        info, resource = _FrameInfo(), c_void_p()
        hr = _call(self._dup, _DUPLICATION_ACQUIRE_NEXT_FRAME, wait_ms, byref(info),
                   byref(resource), argtypes=(c_uint, POINTER(_FrameInfo), POINTER(c_void_p)))
        if hr == _WAIT_TIMEOUT:
            return                              # nothing changed on the screen
        if hr == _ACCESS_LOST:
            # A mode change, a full-screen switch, the lock screen: start again.
            self._duplicate()
            return
        _check(hr, "AcquireNextFrame")
        try:
            if info.last_present or self._desktop is None:
                texture = _query(resource.value, _IID_TEXTURE_2D, "ID3D11Texture2D")
                try:
                    if self._desktop is None:
                        self._desktop = self._texture(self.width, self.height, _USAGE_DEFAULT, 0)
                    _call(self._context, _CONTEXT_COPY_RESOURCE, c_void_p(self._desktop),
                          c_void_p(texture), restype=None, argtypes=(c_void_p, c_void_p))
                finally:
                    _release(texture)
        finally:
            _release(resource.value)
            _call(self._dup, _DUPLICATION_RELEASE_FRAME)

    def grab_raw(self, x: int, y: int, width: int, height: int) -> tuple[bytes, int, int]:
        """The part of the monitor at *x*, *y* (its own pixels, from its
        top-left) as half-float RGBA rows, cut to the monitor: (bytes, width,
        height)."""
        with self._lock:
            if self._dup is None:
                raise HdrCaptureError("closed")
            x, y = max(0, x), max(0, y)
            width, height = min(width, self.width - x), min(height, self.height - y)
            if width <= 0 or height <= 0:
                return b"", 0, 0
            self._take_frame(0)
            if self._desktop is None:
                self._take_frame(FIRST_FRAME_WAIT_MS)
            if self._desktop is None:
                raise HdrCaptureError("no picture of the desktop yet")
            if self._staging_size != (width, height):
                _release(self._staging)
                self._staging = None
                self._staging = self._texture(width, height, _USAGE_STAGING, _CPU_ACCESS_READ)
                self._staging_size = (width, height)
            box = _Box(x, y, 0, x + width, y + height, 1)
            _call(self._context, _CONTEXT_COPY_SUBRESOURCE_REGION, c_void_p(self._staging), 0,
                  0, 0, 0, c_void_p(self._desktop), 0, byref(box), restype=None,
                  argtypes=(c_void_p, c_uint, c_uint, c_uint, c_uint, c_void_p, c_uint,
                            POINTER(_Box)))
            mapped = _Mapped()
            _check(_call(self._context, _CONTEXT_MAP, c_void_p(self._staging), 0, _MAP_READ, 0,
                         byref(mapped),
                         argtypes=(c_void_p, c_uint, c_uint, c_uint, POINTER(_Mapped))), "Map")
            try:
                row = width * HDR_PIXEL_BYTES
                rows = [ctypes.string_at(mapped.data + line * mapped.row_pitch, row)
                        for line in range(height)]
            finally:
                _call(self._context, _CONTEXT_UNMAP, c_void_p(self._staging), 0,
                      restype=None, argtypes=(c_void_p, c_uint))
            return b"".join(rows), width, height

    def grab(self, x: int, y: int, width: int, height: int,
             sdr_white_nits: float) -> tuple[bytes, int, int]:
        """``grab_raw`` tone-mapped: RGBX bytes, four a pixel."""
        raw, width, height = self.grab_raw(x, y, width, height)
        return tone_map(raw, sdr_white_nits), width, height

    def close(self) -> None:
        for name in ("_staging", "_desktop", "_dup", "_context", "_device", "_output5"):
            try:
                _release(getattr(self, name, None))
            except OSError:                    # pragma: no cover (Windows only)
                logger.debug("HDR: releasing %s failed", name, exc_info=True)
            setattr(self, name, None)
