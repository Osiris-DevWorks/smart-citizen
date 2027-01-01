"""A WAV file played quieter: its samples scaled, in memory (5.0.0).

Windows' PlaySound has no volume of its own, so Safe Citizen's Volume slider
scales the voice's 16-bit PCM samples before they are played. Other sample
widths come back as they are."""
from __future__ import annotations

import struct
import sys
from array import array


def _chunks(data: bytes):
    """(id, start, size) of each chunk of a RIFF WAVE file."""
    pos = 12
    while pos + 8 <= len(data):
        chunk_id, size = struct.unpack_from("<4sI", data, pos)
        yield chunk_id, pos + 8, size
        pos += 8 + size + (size & 1)


def scaled_wav(data: bytes, percent: int) -> bytes:
    """*data*, a WAV file, at *percent* of its volume (0 to 100). A file that
    is not 16-bit PCM, or 100 percent, comes back unchanged."""
    if percent >= 100 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return data
    chunks = {chunk_id: (start, size) for chunk_id, start, size in _chunks(data)}
    if b"fmt " not in chunks or b"data" not in chunks:
        return data
    fmt_start, _fmt_size = chunks[b"fmt "]
    audio_format, _channels, _rate, _bytes_s, _align, bits = struct.unpack_from(
        "<HHIIHH", data, fmt_start)
    if audio_format != 1 or bits != 16:
        return data
    start, size = chunks[b"data"]
    size = min(size, len(data) - start) & ~1
    samples = array("h", data[start:start + size])
    if sys.byteorder == "big":
        samples.byteswap()
    factor = max(0, percent) / 100
    samples = array("h", (int(sample * factor) for sample in samples))
    if sys.byteorder == "big":
        samples.byteswap()
    return data[:start] + samples.tobytes() + data[start + size:]
