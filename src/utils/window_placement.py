"""Keep the main window on the monitor it was closed on.

Qt's ``saveGeometry()`` records the window's screen by its *index* in
``QGuiApplication.screens()``, and ``restoreGeometry()`` fits the window
into whichever screen has that index now. Windows does not keep that order
across a restart: with several monitors, one that powers on later, or one
that is switched to another PC, the index can name a different monitor, and
the window opens on a screen the player cannot see (Discord report on
4.0.0, five 4K monitors with two sent to a streaming PC).

So the window's monitor is saved beside the geometry by what the monitor
is (its name, maker, model and serial number) and where it sits on the
desktop, and on the next start the saved geometry is pointed at that
monitor's index today. A monitor that is gone means the saved geometry is
not used, and the window opens as on a first run, on the primary screen.

The overlay's drawer keeps the monitor picked for it the same way
(``monitor_record``, ``find_monitor``, #680), but strictly: with that monitor
gone it goes to the game's screen, never to another at the same place.

Qt-free apart from the duck-typed screen objects, so the matching and the
byte patch are testable without a display.
"""

import hashlib
import json
import re
import struct
from typing import Optional, Sequence

# QWidget::saveGeometry() layout (QDataStream, big-endian): magic quint32,
# major quint16, minor quint16, frame QRect (4 x qint32), normal QRect
# (4 x qint32), then the screen number as qint32.
GEOMETRY_MAGIC = 0x1D9D0CB
SCREEN_NUMBER_OFFSET = 4 + 2 + 2 + 16 + 16
_IDENTITY = ("name", "manufacturer", "model", "serial")


def screen_record(screen) -> dict:
    """What identifies *screen* (a QScreen) and where it sits."""
    geometry = screen.geometry()
    return {
        "name": screen.name(),
        "manufacturer": screen.manufacturer(),
        "model": screen.model(),
        "serial": screen.serialNumber(),
        "geometry": [geometry.x(), geometry.y(), geometry.width(), geometry.height()],
    }


def encode_record(record: dict) -> str:
    return json.dumps(record, sort_keys=True)


def decode_record(text) -> Optional[dict]:
    """The saved record, or None when there is none or it cannot be read."""
    if not text:
        return None
    try:
        record = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) else None


def pick_screen(saved: dict, screens: Sequence) -> Optional[int]:
    """The index in *screens* of the monitor *saved* describes, or None.

    A monitor that is the same make, model, serial and name is it; among
    several such (identical monitors that report no serial) the one at the
    saved place on the desktop. With none, a monitor at exactly the saved
    place and size is taken, so a driver that renames a monitor does not
    lose the window. Otherwise the monitor is gone.
    """
    records = [screen_record(screen) for screen in screens]
    place = list(saved.get("geometry") or [])
    same = [i for i, record in enumerate(records)
            if all(record[key] == saved.get(key) for key in _IDENTITY)]
    if len(same) == 1:
        return same[0]
    at_place = [i for i in (same or range(len(records)))
                if records[i]["geometry"] == place]
    if at_place:
        return at_place[0]
    return None


def _kind(record: dict) -> tuple:
    """What monitors of one model have in common. Qt puts "(1)" and "(2)"
    behind the name of two that are alike, by which of them are connected and
    in which order Windows lists them, so the number says nothing here."""
    name = record.get("name")
    return (record.get("manufacturer"), record.get("model"),
            re.sub(r" \(\d+\)$", "", name) if isinstance(name, str) else None)


def _marked_record(screen) -> dict:
    record = screen_record(screen)
    serial = record["serial"]
    record["serial"] = hashlib.sha256(serial.encode("utf-8")).hexdigest()[:4] if serial else ""
    return record


def monitor_record(screen, connected: Sequence = ()) -> dict:
    """``screen_record`` for ``find_monitor``, which a settings backup carries,
    and players share those. So it has no serial number, only a mark made of it:
    enough to tell two monitors apart, and so short that a great many numbers
    have the same one. *shared* is whether another of the *connected* ones has
    it too, *screen* being one of them."""
    record = _marked_record(screen)
    twins = [one for one in map(_marked_record, connected)
             if (_kind(one), one["serial"]) == (_kind(record), record["serial"])]
    return {**record, "shared": len(twins) > 1}


def find_monitor(saved: dict, screens: Sequence) -> Optional[int]:
    """The index in *screens* of the very monitor *saved* (``monitor_record``)
    describes, or None while it is not connected. By its serial number. One
    without, or with one that another here has too (some makers give all of a
    model the same), goes by its place on the desktop, then by its whole name.
    So does one whose number was *shared* when it was picked: the only one here
    with that number can be its twin."""
    records = [_marked_record(screen) for screen in screens]
    alike = [i for i, record in enumerate(records) if _kind(record) == _kind(saved)]
    if saved.get("serial"):
        alike = [i for i in alike if records[i]["serial"] == saved["serial"]]
        if len(alike) == 1 and not saved.get("shared"):
            return alike[0]
    for key in ("geometry", "name"):
        for i in alike:
            if records[i][key] == saved.get(key):
                return i
    return None


def with_twin(saved: dict, screens: Sequence) -> dict:
    """*saved* (``monitor_record``) as it is to be kept: the same, or picked
    anew once another that it cannot be told from is on beside it. That one was
    off when it was picked, so nothing said that they *shared* a number, and
    alone they have the same name."""
    index = None if saved.get("shared") else find_monitor(saved, screens)
    record = saved if index is None else monitor_record(screens[index], screens)
    return record if record.get("shared") else saved


def saved_screen_number(blob: bytes) -> Optional[int]:
    """The screen number in a saveGeometry() blob, or None if it is not one."""
    if len(blob) < SCREEN_NUMBER_OFFSET + 4:
        return None
    if struct.unpack_from(">I", blob, 0)[0] != GEOMETRY_MAGIC:
        return None
    return struct.unpack_from(">i", blob, SCREEN_NUMBER_OFFSET)[0]


def with_screen_number(blob: bytes, index: int) -> bytes:
    """*blob* with its screen number set to *index*; unchanged when *blob*
    is not a saveGeometry() blob."""
    if saved_screen_number(blob) is None:
        return blob
    patched = bytearray(blob)
    struct.pack_into(">i", patched, SCREEN_NUMBER_OFFSET, index)
    return bytes(patched)
