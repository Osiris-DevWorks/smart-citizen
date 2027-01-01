"""Citizen Guard's Save clip (5.0.0): the recorded screen frames as an MP4.

The recorder keeps the last seconds of the game's screen as JPEG frames in
memory (``src/gui/citizen_guard.py``). ``write_clip`` turns them into an
H.264 MP4 through PyAV (FFmpeg's libraries, in the ``av`` package),
imported only here, on the thread that writes, so the app starts without
it. Each frame keeps its own time, so a frame the recorder missed makes the
clip no faster. Qt-free.
"""
from __future__ import annotations

import logging
from fractions import Fraction
from pathlib import Path
from typing import Sequence

logger = logging.getLogger(__name__)

FPS = 15
# Tried in order: x264, else FFmpeg's own MPEG-4, which any player opens.
CODECS = ("libx264", "h264", "mpeg4")
BIT_RATE = 4_000_000


def write_clip(path: Path, frames: Sequence[tuple], fps: int = FPS) -> bool:
    """Write *frames*, ``(seconds, jpeg bytes)`` oldest first, to *path*.
    False (logged) when there are none or PyAV cannot write them; a file
    left half written is removed."""
    if not frames:
        return False
    try:
        import av  # type: ignore[import-untyped]
    except ImportError:
        logger.warning("Citizen Guard: the video library (PyAV) is missing, no clip saved")
        return False
    path = Path(path)
    tmp = path.with_suffix(".part")
    try:
        decoder = av.CodecContext.create("mjpeg", "r")
        out = av.open(str(tmp), mode="w", format="mp4")
        try:
            stream = _stream(av, out, fps)
            start = frames[0][0]
            last_pts = -1
            for when, jpeg in frames:
                for image in decoder.decode(av.Packet(jpeg)):
                    context = stream.codec_context
                    if not context.width:
                        context.width = image.width - image.width % 2
                        context.height = image.height - image.height % 2
                    frame = image.reformat(width=context.width, height=context.height,
                                           format="yuv420p")
                    pts = max(last_pts + 1, round((when - start) * fps))
                    frame.pts, last_pts = pts, pts
                    frame.time_base = Fraction(1, fps)
                    for packet in stream.encode(frame):
                        out.mux(packet)
            for packet in stream.encode(None):
                out.mux(packet)
        finally:
            out.close()
        tmp.replace(path)
        return True
    except Exception as error:  # noqa: BLE001 (FFmpeg raises its own kinds)
        logger.warning("Citizen Guard: could not write the clip %s: %s", path, error)
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


def _stream(av, out, fps: int):
    last = None
    for name in CODECS:
        try:
            stream = out.add_stream(name, rate=fps)
        except Exception as error:  # noqa: BLE001
            last = error
            continue
        stream.codec_context.pix_fmt = "yuv420p"
        stream.codec_context.bit_rate = BIT_RATE
        stream.time_base = Fraction(1, fps)
        stream.codec_context.width = 0
        return stream
    raise RuntimeError(f"no video encoder: {last}")
