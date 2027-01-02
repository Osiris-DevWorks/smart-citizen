"""Safe Citizen's eye on the screen (5.0.0): the interdiction warning.

``WarningWatch`` captures the player's warning box (the Safe Citizen tab's
Warning area) on the screen Star Citizen is on about once a second, while
``SafeCitizen`` wants it, and has Windows' text reader read it
(``src/utils/windows_ocr.py``). When the reader sees one of the game's
warnings (``src/utils/interdiction_warning.py``), ``seen`` fires once; it
fires again only after the warning has been gone for ``REARM_S``.

``prepared`` keeps the warm colours: the warning is orange, and the blue
quantum tunnel and the green HUD text round it drop out (white text fades),
so the reader gets dark letters on white, made larger (the HUD's letters are about
nine pixels high at 1080p).

``WarningAreaPicker`` is Set scan area's box (``src/gui/sco_scan_area.py``)
for this one: it says what the reader sees in the box as it is dragged.

Nothing is sent to the game: the screen is only captured, as the overlay does.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, NamedTuple, Optional

from PyQt6.QtCore import QObject, QRect, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QImage

from src.gui import screen_grab
from src.gui.sco_scan_area import ScanAreaPicker
from src.utils.i18n import tr
from src.utils.interdiction_warning import DEFAULT_WARNING_AREA, find_warning
from src.utils.sco_scan_area import ScanArea
from src.utils.windows_ocr import OcrReader

logger = logging.getLogger(__name__)

# How often the box is read, and how long the warning must be gone before it
# counts as new (it stays up while the ship sits in the snare's field).
LOOK_EVERY_MS = 900
REARM_S = 20.0
# The reader gets the box this tall, at most this many times its size, and
# never wider than ``MAX_WIDTH``.
READ_HEIGHT = 320
MAX_SCALE = 4
MAX_WIDTH = 2400


def warmth(red: int, blue: int) -> int:
    """How orange or red a pixel is, 0 to 255: its red less half its blue.
    The blue tunnel and the green READY bar go, and white HUD text fades to
    grey. (Red less all its blue loses the warning too: its letters are pale
    orange on a dark red plate. Checked against a frame of the warning.)"""
    return max(0, red - (blue >> 1))


def prepared(image: QImage) -> tuple[bytes, int, int]:
    """*image* (a capture of the box) for the reader: its warm colours as
    dark on white, made larger. ``(bgra, width, height)``; width 0 for an
    empty capture. Safe off the GUI thread (QImage only)."""
    if image.isNull() or image.width() <= 0 or image.height() <= 0:
        return b"", 0, 0
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    data = bytes(image.constBits().asarray(image.sizeInBytes()))
    rows = image.bytesPerLine()
    warm = bytearray()
    for y in range(height):
        row = data[y * rows:y * rows + width * 4]
        warm += bytes(warmth(r, b) for b, r in zip(row[0::4], row[2::4]))
    most = max(warm) or 1
    # Stretched to the full range and turned over: dark letters on white.
    warm = bytes(warm).translate(bytes(255 - min(255, v * 255 // most) for v in range(256)))
    gray = QImage(warm, width, height, width, QImage.Format.Format_Grayscale8)
    scale = min(MAX_SCALE, max(1.0, READ_HEIGHT / height), MAX_WIDTH / width)
    if scale > 1.0:
        gray = gray.scaled(int(width * scale), int(height * scale),
                           Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    out = gray.convertToFormat(QImage.Format.Format_ARGB32)
    return (bytes(out.constBits().asarray(out.sizeInBytes())), out.width(), out.height())


class Seen(NamedTuple):
    """One read of the box: what the reader saw and the warning in it."""

    lines: list
    warning: Optional[str]


def read_box(reader: OcrReader, warnings: Callable[[], list], image: QImage) -> Seen:
    """Read *image* on the reader's thread (``OcrReader.run``)."""
    bgra, width, height = prepared(image)
    lines = reader.read_now(bgra, width, height) if width else []
    return Seen(lines, find_warning(lines, warnings()))


class WarningWatch(QObject):
    """See the module's docstring. ``set_active`` starts and stops it;
    ``seen`` is the warning, ``reader_checked(available)`` comes once, when
    the reader has first been tried."""

    seen = pyqtSignal()
    reader_checked = pyqtSignal(bool)
    _read = pyqtSignal(object)

    def __init__(self, reader: OcrReader, warnings: Callable[[], list],
                 screen: Callable[[], object], area: Callable[[], ScanArea],
                 clock: Callable[[], float] = time.monotonic, parent=None):
        super().__init__(parent)
        self._reader, self._warnings = reader, warnings
        self._screen, self._area, self._clock = screen, area, clock
        self._busy = False
        self._last_seen: Optional[float] = None
        self._told = False
        self._read.connect(self._on_read)
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_EVERY_MS)
        self._timer.timeout.connect(self.look)

    @property
    def active(self) -> bool:
        return self._timer.isActive()

    def set_active(self, on: bool) -> None:
        if on and not self._timer.isActive():
            self._timer.start()
        elif not on and self._timer.isActive():
            self._timer.stop()

    def look(self) -> None:
        """Capture the box and read it, unless the last read is still going
        or Star Citizen is not on any screen."""
        if self._busy:
            return
        try:
            screen = self._screen()
        except Exception:  # noqa: BLE001 (no game window to look up)
            logger.debug("Safe Citizen: could not find the game's screen", exc_info=True)
            screen = None
        if screen is None:
            return
        size = screen.geometry()
        x, y, width, height = self._area().rect(size.width(), size.height())
        if width <= 0 or height <= 0:
            return
        image = screen_grab.grab(screen, x, y, width, height)
        if image.isNull():
            return
        self._busy = True
        job = self._reader.run(read_box, self._reader, self._warnings, image)
        job.add_done_callback(self._done)

    def _done(self, job) -> None:
        # On the reader's thread: the answer goes to the GUI thread.
        try:
            result = job.result()
        except Exception as e:  # noqa: BLE001 (a failed read is no warning)
            logger.debug(f"Safe Citizen: reading the warning box failed ({e})")
            result = Seen([], None)
        self._read.emit(result)

    def _on_read(self, result: Seen) -> None:
        self._busy = False
        if not self._told and self._reader.available is not None:
            self._told = True
            self.reader_checked.emit(bool(self._reader.available))
        if result.warning is None:
            return
        now = self._clock()
        new = self._last_seen is None or now - self._last_seen > REARM_S
        self._last_seen = now
        if new:
            logger.info("Safe Citizen: saw the interdiction warning")
            self.seen.emit()

    def shut_down(self) -> None:
        self._timer.stop()


class WarningAreaPicker(ScanAreaPicker):
    """Set scan area's box for the interdiction warning: no Auto detect,
    and the line by the box says what Windows' text reader sees in it."""

    TEXT = "safe_citizen.warning_area"
    CAN_FIND = False
    DEFAULT = DEFAULT_WARNING_AREA

    def __init__(self, screen, area: ScanArea, reader: OcrReader,
                 warnings: Callable[[], list], grab=None, parent=None):
        self._reader, self._warnings = reader, warnings
        super().__init__(screen, area, "", grab=grab, parent=parent)

    def _make_look(self, image: QImage, rect: QRect):
        reader = self._reader
        return lambda: reader.run(read_box, reader, self._warnings, image).result()

    def save(self) -> None:
        self._end(self._area)

    def _on_looked(self, token: int, reading) -> None:
        self._busy = False
        if self._over:
            return
        if token != self._token:
            if self._held is None:
                self._look()
            return
        if isinstance(reading, Seen) and (reading.lines or reading.warning):
            self._reading = reading
            self._read_at.start()
        elif self._reading is not None and self._read_at.hasExpired(2 * LOOK_EVERY_MS):
            self._reading = None
        self.update()

    def _said(self) -> tuple[str, bool]:
        if self._reader.available is False:
            return tr("safe_citizen.reader_missing"), False
        reading = self._reading
        if reading is None:
            return tr("safe_citizen.warning_area_nothing"), False
        if reading.warning is not None:
            return "✓  " + tr("safe_citizen.warning_area_found"), True
        text = " ".join(" ".join(reading.lines).split())
        return tr("safe_citizen.warning_area_reads", text=text[:60]), False
