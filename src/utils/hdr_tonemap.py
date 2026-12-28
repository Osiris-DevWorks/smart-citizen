"""Turn an HDR capture into the picture the screen readers expect (#770).

Qt-free and Windows-free, so tests can drive it.

With Windows HDR on, ``hdr_capture`` reads the desktop as Windows composes it:
four 16-bit floats a pixel (red, green, blue, alpha) in scRGB, linear light
where 1.0 is 80 nits. Qt's ordinary capture gets Windows' own SDR copy of that
instead, which cuts everything brighter than the SDR white level off at white,
so the HUD's white digits clip and bloom and, over snow or a bright sky, the
orange panel behind them washes out to white too.

Here the light is measured against the monitor's SDR white level (the SDR
content brightness slider in Windows' HDR settings), kept as it is up to
``KNEE`` of that white, and rolled off smoothly above it, so a panel at SDR
white and digits three times as bright come out apart instead of both white.
The result is sRGB encoded, eight bits a channel, as Qt's capture gives.

Every 16-bit value maps to one byte through a 65,536-entry table built once
per white level, so a capture costs one table look-up per channel.
"""
from __future__ import annotations

import struct
from array import array
from functools import lru_cache

# The light in scRGB that is one: 80 nits.
SCRGB_ONE_NITS = 80.0

# Windows' usual SDR white level (its slider at the default), used when the
# monitor's own cannot be read.
DEFAULT_SDR_WHITE_NITS = 240.0

# Up to this share of SDR white the light is kept as it is. Above it the
# shoulder rolls everything brighter into what is left below white: SDR white
# comes out at KNEE + (1 - KNEE) / 2 and three times SDR white near 0.9.
# Tuning: the HDR shots for #770 set it; the reader's thresholds work on the
# result.
KNEE = 0.5

# Bytes a pixel in the capture: four half floats.
HDR_PIXEL_BYTES = 8


def shoulder(x: float) -> float:
    """*x* in shares of SDR white, rolled off above ``KNEE`` into [0, 1)."""
    if x <= KNEE:
        return max(x, 0.0)
    over = (x - KNEE) / (1.0 - KNEE)
    return KNEE + (1.0 - KNEE) * over / (1.0 + over)


def srgb_encode(linear: float) -> int:
    """Linear light in [0, 1] as an sRGB byte."""
    if linear <= 0.0031308:
        value = 12.92 * linear
    else:
        value = 1.055 * linear ** (1 / 2.4) - 0.055
    return min(255, max(0, round(value * 255)))


@lru_cache(maxsize=8)
def tone_table(sdr_white_nits: float) -> bytes:
    """The byte each 16-bit float becomes on a monitor with this SDR white
    level. NaN, infinities and negative values (scRGB goes below zero for
    colours outside sRGB) come out as 0 or 255."""
    white = sdr_white_nits if sdr_white_nits > 0 else DEFAULT_SDR_WHITE_NITS
    scale = SCRGB_ONE_NITS / white
    out = bytearray(65536)
    for bits, (value,) in enumerate(struct.iter_unpack("<e", array("H", range(65536)).tobytes())):
        if value != value:          # NaN
            continue
        if value == float("inf"):
            out[bits] = 255
            continue
        out[bits] = srgb_encode(shoulder(value * scale))
    return bytes(out)


def tone_map(raw: bytes, sdr_white_nits: float) -> bytes:
    """*raw* half-float RGBA pixels as RGBX bytes, one per channel (the alpha
    byte is whatever the table gives 1.0, and RGBX ignores it)."""
    halves = array("H")
    halves.frombytes(raw[:len(raw) - len(raw) % 2])
    if halves.itemsize != 2:            # pragma: no cover (no platform has it)
        raise RuntimeError("array('H') is not 16 bits here")
    if struct.pack("=H", 1) != struct.pack("<H", 1):   # pragma: no cover
        halves.byteswap()
    return bytes(map(tone_table(sdr_white_nits).__getitem__, halves))
