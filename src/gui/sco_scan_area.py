"""Set scan area (4.0.1): the box the player puts round the scan number.

``ScanAreaPicker`` is a see-through window over the whole screen Star Citizen is
on. The game shows through it, dimmed outside the box, and the box is dragged,
resized by its edges (it keeps its shape) or nudged with the arrow keys. The
decoder reads what is in it all the while and says what it got, so the player
knows it works before saving. Auto detect reads the whole screen once and
puts the box round the number itself.

It is opened from Smart Citizen's own window, so it has the keyboard and the
pointer, and the game behind it, no longer in front, lets go of both. Nothing
is sent to the game: the window only captures the screen, as the overlay does.
A reading shows as it will in game, in the overlay's own label window, which is
blacked out of every capture.

The box, its size limits and the digit sizes are ``src/utils/sco_scan_area.py``.
``MainWindow._set_sco_scan_area`` opens this and saves what it gives back.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from functools import partial
from typing import Callable, NamedTuple, Optional

from PyQt6.QtCore import (
    QElapsedTimer, QPoint, QPointF, QRect, QRectF, QRunnable, Qt, QThreadPool, QTimer, pyqtSignal,
)
from PyQt6.QtGui import (
    QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QScreen,
)
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from src.gui import screen_grab
from src.gui.sco_overlay import (
    DEFAULT_OVERLAY_COLORS, ScanLabelWindow, format_matches, hud_signature_reader, mask_window,
    under_readout,
)
from src.utils.i18n import tr
from src.utils.mining_signatures import decode_signature, parse_signature_text
from src.utils.sco_scan_area import (
    DEFAULT_AREA, DIGIT_SIZES, ScanArea, centred_on, dragged, search_pieces,
)

logger = logging.getLogger(__name__)

# How near an edge of the box a press takes hold of it, in px.
GRAB = 9
HANDLE = 10
# How often the box is read while it is open, and how long a reading stays on
# show once the next look finds nothing (the number flickers as the ship moves).
READ_EVERY_MS = 400
HOLD_READING_MS = 1500
# How long the window stays see-through before Auto detect takes its
# picture: Windows needs a moment to draw the screen without it.
CLEAR_MS = 90
# How long Auto detect looks before it gives up. A whole screen takes from a
# fraction of a second (space) to half a minute (snow in the sun), and the
# likely places come first.
FIND_SECONDS = 6
NUDGE, BIG_NUDGE = 1, 10
COLORS = DEFAULT_OVERLAY_COLORS
GOOD = "#5CFF8A"
# Inside the box the window is as good as clear. Not quite: Windows sends a
# click on a pixel with no colour at all to the window behind.
ALMOST_CLEAR = QColor(0, 0, 0, 1)
DIMMED = QColor(3, 6, 12, 150)


class Reading(NamedTuple):
    """What the decoder found: the text, where (capture pixels) and the size
    of its digits (``DIGIT_SIZES``)."""
    text: str
    box: QRect
    digits: float

    @property
    def matches(self) -> list:
        return decode_signature(parse_signature_text(self.text) or 0)


def read_any_size(image: QImage, screen_height: float, first: float,
                  should_stop: Callable[[], bool] = lambda: False) -> Optional[Reading]:
    """Read *image* for digits of each size, the one that worked last first. A
    number some deposit has wins over one that none has."""
    other = None
    for digits in sorted(DIGIT_SIZES, key=lambda size: size != first):
        found = hud_signature_reader(image, screen_height, digits, should_stop)
        if found is None:
            continue
        reading = Reading(found[0], found[1], digits)
        if reading.matches:
            return reading
        other = other or reading
    return other


def find_number(image: QImage, should_stop: Callable[[], bool] = lambda: False
                ) -> Optional[Reading]:
    """The scan number anywhere on *image*, the whole screen: one that some
    deposit has, the nearest to the usual place. Digits of the usual size are
    looked for everywhere before bigger ones."""
    until = time.monotonic() + FIND_SECONDS
    pieces = [QRect(*piece.rect(image.width(), image.height()))
              for piece in search_pieces(image.width(), image.height())]

    def over() -> bool:
        return should_stop() or time.monotonic() > until

    for digits in DIGIT_SIZES:
        for piece in pieces:
            if over():
                return None
            found = hud_signature_reader(image.copy(piece), image.height(), digits, over)
            if found is not None:
                reading = Reading(found[0], found[1].translated(piece.topLeft()), digits)
                if reading.matches:
                    return reading
    return None


class _LookTask(QRunnable):
    """One look off the GUI thread: *look* gives the reading."""

    def __init__(self, look: Callable[[], Optional[Reading]], done, token: int):
        super().__init__()
        self._look, self._done, self._token = look, done, token

    def run(self) -> None:
        try:
            reading = self._look()
        except Exception:
            logger.warning("SCO: could not read the scan area", exc_info=True)
            reading = None
        self._done.emit(self._token, reading)


class ScanAreaPicker(QWidget):
    """The window (see the module's docstring). ``saved`` carries the new
    ``ScanArea``, and ``closed`` comes once, saved or not."""

    saved = pyqtSignal(object)
    closed = pyqtSignal()
    _looked = pyqtSignal(int, object)

    # What a subclass for another box changes (Safe Citizen's warning area,
    # ``src/gui/interdiction_watch.py``): its texts' keys (``<TEXT>_title``,
    # ``_help``, ``_name``), whether it has Auto detect, and its usual place.
    TEXT = "sco.scan_area"
    CAN_FIND = True
    DEFAULT = DEFAULT_AREA

    def __init__(self, screen: QScreen, area: ScanArea, label_size: str = "",
                 grab: Optional[Callable[[QRect], QImage]] = None, parent=None):
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._screen, self._area = screen, area
        self._grab = grab or self._grab_screen
        self.setGeometry(screen.geometry())
        # It lies over this screen as it is now: one that goes (Qt is about to
        # delete it) or changes its size or scale closes it, nothing saved.
        QGuiApplication.instance().screenRemoved.connect(self._on_screen_removed)
        screen.geometryChanged.connect(self.cancel)
        self._label = ScanLabelWindow()
        self._label.set_text_size(label_size)
        # The last capture and where on the screen it was taken.
        self._capture = (QImage(), QRect())
        self._held: Optional[frozenset] = None      # the edges a drag holds, empty for the box
        self._from, self._from_area = QPointF(), area
        self._reading: Optional[Reading] = None
        self._read_at = QElapsedTimer()
        self._note = ""                             # what Auto detect says
        self._finding = False
        self._token, self._busy, self._over = 0, False, False
        self._stop = threading.Event()              # ends the look under way
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._looked.connect(self._on_looked)
        self._timer = QTimer(self)
        self._timer.setInterval(READ_EVERY_MS)
        self._timer.timeout.connect(self._look)
        self._build_panel()
        self._place_panel()

    # -- opening and closing -------------------------------------------------

    def begin(self) -> None:
        """Show it in front with the keyboard, and start reading the box."""
        self.setWindowTitle(tr(f"{self.TEXT}_title"))
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self._timer.start()
        self._look()

    def area(self) -> ScanArea:
        return self._area

    def save(self) -> None:
        """Give back the box, with the size of the digits read in it."""
        if self._reading is not None and self._reading.matches:
            self._area = replace(self._area, digits=self._reading.digits)
        self._end(self._area)

    def cancel(self) -> None:
        self._end(None)

    def _on_screen_removed(self, screen: QScreen) -> None:
        if screen is self._screen:
            self.cancel()

    def closeEvent(self, event):  # noqa: N802 (Qt's name)
        self._end(None)
        super().closeEvent(event)

    def _end(self, area: Optional[ScanArea]) -> None:
        if self._over:
            return
        self._over = True
        self._timer.stop()
        self._drop_look()
        self.hide()
        self._label.hide()
        self._label.deleteLater()
        # The look reports to this window, which is dropped next. Stopped, it
        # ends within a moment.
        self.wait_for_reader()
        if area is not None:
            self.saved.emit(area)
        self.closed.emit()

    def wait_for_reader(self, msecs: int = -1) -> bool:
        """Block until no capture is being read (on close, and in tests)."""
        return self._pool.waitForDone(msecs)

    # -- reading -------------------------------------------------------------

    def _grab_screen(self, rect: QRect) -> QImage:
        """*rect* of the screen, counted from the screen's own top-left."""
        return screen_grab.grab(self._screen, rect.x(), rect.y(), rect.width(), rect.height())

    def _drop_look(self) -> None:
        """Stop the look under way, whose answer no longer counts."""
        self._token += 1
        self._stop.set()

    def _look(self) -> None:
        """Read the box, unless the last look is still going."""
        if not self._busy and not self._finding:
            self._start_look(self._box().toRect())

    def _start_look(self, rect: QRect) -> None:
        image, region = self._grab(rect), rect.translated(self._screen.geometry().topLeft())
        if image.isNull() or rect.height() <= 0:
            if self._finding:
                self._found(None)
            return
        mask_window(image, region, self._label)
        self._capture = (image, region)
        self._busy, self._stop = True, threading.Event()
        self._pool.start(_LookTask(self._make_look(image, rect), self._looked, self._token))

    def _make_look(self, image: QImage, rect: QRect) -> Callable[[], object]:
        """What reads *image*, taken of *rect*, on the reader's thread."""
        if self._finding:
            return partial(find_number, image, self._stop.is_set)
        return partial(read_any_size, image, self.height() * image.height() / rect.height(),
                       self._area.digits, self._stop.is_set)

    def _on_looked(self, token: int, reading: Optional[Reading]) -> None:
        self._busy = False
        if self._over:
            return
        if token != self._token:
            # The box has moved since. While it is being dragged the next tick
            # looks again, so the drag stays smooth.
            if self._held is None:
                self._look()
            return
        if self._finding:
            self._found(reading)
            return
        if reading is not None:
            self._reading, self._note = reading, ""
            self._read_at.start()
            if reading.matches:
                self._label.show_text(format_matches(reading.matches), under_readout(
                    reading.box, *self._capture)[0], hold_ms=HOLD_READING_MS)
            else:
                self._label.hide()
        elif self._reading is not None and self._read_at.hasExpired(HOLD_READING_MS):
            self._reading = None
        self.update()

    def find(self) -> None:
        """Auto detect: take a picture of the whole screen, without this
        window on it, and put the box round the number on it."""
        if self._finding:
            return
        self._finding = True
        self._drop_look()
        self._reading, self._note = None, tr("sco.scan_area_finding")
        self._label.hide()
        self.setWindowOpacity(0.0)
        QTimer.singleShot(CLEAR_MS, self._find_now)

    def _find_now(self) -> None:
        if self._over:
            return
        if self._finding:
            self._start_look(QRect(QPoint(0, 0), self.size()))
        self.setWindowOpacity(1.0)
        self.update()

    def _found(self, reading: Optional[Reading]) -> None:
        self._finding = False
        if reading is None:
            self._note = tr("sco.scan_area_not_found")
        else:
            # Capture pixels to fractions of the screen, which the capture spans.
            ratio = self._screen.devicePixelRatio() or 1.0
            centre = QRectF(reading.box).center() / ratio
            self._set_area(centred_on(centre.x() / self.width(), centre.y() / self.height(),
                                      DEFAULT_AREA, reading.digits))
            self._note = ""
        self.update()

    # -- the box -------------------------------------------------------------

    def _box(self) -> QRectF:
        """The box in this window's coordinates, whole pixels."""
        return QRectF(QRect(*self._area.rect(self.width(), self.height())))

    def _set_area(self, area: ScanArea) -> None:
        if area == self._area:
            return
        self._area = area
        self._drop_look()               # it saw another place
        self._finding = False           # and the player has moved on from this
        self._reading, self._note = None, ""
        self._label.hide()
        self._place_panel()
        self.update()

    def reset(self) -> None:
        """Back to the usual spot."""
        self._set_area(self.DEFAULT)

    def _edges_at(self, at: QPointF) -> Optional[frozenset]:
        """The edges a press at *at* takes hold of: none of them in the middle
        of the box, and None outside it."""
        box = self._box()
        if not box.adjusted(-GRAB, -GRAB, GRAB, GRAB).contains(at):
            return None
        near = {"left": abs(at.x() - box.left()), "right": abs(at.x() - box.right()),
                "top": abs(at.y() - box.top()), "bottom": abs(at.y() - box.bottom())}
        return frozenset(edge for edge, distance in near.items() if distance <= GRAB)

    def mousePressEvent(self, event):  # noqa: N802 (Qt's name)
        if event.button() == Qt.MouseButton.LeftButton:
            self._held = self._edges_at(event.position())
            self._from, self._from_area = event.position(), self._area

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt's name)
        # A press whose release went to another window (Alt+Tab) holds nothing.
        if self._held is None or not event.buttons() & Qt.MouseButton.LeftButton:
            self._held = None
            self._show_cursor(self._edges_at(event.position()))
            return
        moved = event.position() - self._from
        self._set_area(dragged(self._from_area, self._held,
                               moved.x() / self.width(), moved.y() / self.height(),
                               self.width() / self.height()))

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        if event.button() == Qt.MouseButton.LeftButton and self._held is not None:
            self._held = None
            self._look()

    def _show_cursor(self, edges: Optional[frozenset]) -> None:
        shapes = Qt.CursorShape
        if edges is None:
            self.unsetCursor()
        elif not edges:
            self.setCursor(shapes.SizeAllCursor)
        elif edges in ({"left", "top"}, {"right", "bottom"}):
            self.setCursor(shapes.SizeFDiagCursor)
        elif len(edges) > 1:
            self.setCursor(shapes.SizeBDiagCursor)
        else:
            self.setCursor(shapes.SizeHorCursor if edges & {"left", "right"}
                           else shapes.SizeVerCursor)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                 Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if event.key() == Qt.Key.Key_Escape:
            self.cancel()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.save()
        elif event.key() in steps:
            far = BIG_NUDGE if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else NUDGE
            dx, dy = steps[event.key()]
            self._set_area(dragged(self._area, frozenset(),
                                   dx * far / self.width(), dy * far / self.height()))
        else:
            super().keyPressEvent(event)

    # -- the panel with the words and the buttons ----------------------------

    def _build_panel(self) -> None:
        self._panel = QFrame(self)
        self._panel.setObjectName("scanAreaPanel")
        # Its own colours: it sits on the game, whatever theme the app is in.
        self._panel.setStyleSheet(
            f"QFrame#scanAreaPanel {{ background: rgba(13, 24, 38, 242);"
            f" border: 1px solid {COLORS.accent}; border-radius: 8px; }}"
            f"QLabel {{ color: {COLORS.text}; background: transparent; font-size: 13px; }}"
            f"QPushButton {{ color: {COLORS.text}; background: #22384f; font-size: 13px;"
            f" border: 1px solid #4b7ea3; border-radius: 4px; padding: 7px 16px; }}"
            f"QPushButton:hover {{ background: #2d4a68; }}"
            f"QPushButton#scanAreaSave {{ color: #0d1826; background: {COLORS.accent};"
            f" border: none; font-weight: bold; padding: 8px 28px; }}")
        rows = QVBoxLayout(self._panel)
        rows.setContentsMargins(22, 16, 22, 16)
        rows.setSpacing(8)
        title = QLabel(tr(f"{self.TEXT}_title"))
        title.setStyleSheet("font-size: 17px; font-weight: bold;")
        rows.addWidget(title)
        words = QLabel(tr(f"{self.TEXT}_help"))
        words.setWordWrap(True)
        rows.addWidget(words)
        line = QHBoxLayout()
        line.setSpacing(10)
        self._buttons = {}
        for name, press in (("find", self.find), ("reset", self.reset), (None, None),
                            ("cancel", self.cancel), ("save", self.save)):
            if name == "find" and not self.CAN_FIND:
                continue
            if name is None:
                keys = QLabel(tr("sco.scan_area_keys"))
                keys.setStyleSheet(f"font-size: 12px; color: {COLORS.secondary};")
                # It gets what the buttons leave, and a longer language (or a
                # smaller screen) puts it on two lines.
                keys.setWordWrap(True)
                keys.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                line.addWidget(keys, 1)
                continue
            button = QPushButton(tr(f"sco.scan_area_{name}"))
            # The arrow keys, Enter and Esc belong to the box.
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(press)
            line.addWidget(button)
            self._buttons[name] = button
        self._buttons["save"].setObjectName("scanAreaSave")
        rows.addLayout(line)
        self._panel.setCursor(Qt.CursorShape.ArrowCursor)
        wide = min(900, self.width() - 40)
        self._panel.setFixedSize(wide, self._panel.heightForWidth(wide))

    def _place_panel(self) -> None:
        """At the bottom of the screen, or at the top while the box is there."""
        x = (self.width() - self._panel.width()) // 2
        low = self.height() - self._panel.height() - 36
        in_the_way = self._box().adjusted(-GRAB, -60, GRAB, 70).intersects(
            QRectF(x, low, self._panel.width(), self._panel.height()))
        self._panel.move(x, 36 if in_the_way else low)

    # -- drawing -------------------------------------------------------------

    def _said(self) -> tuple[str, bool]:
        """What the line by the box says, and whether it is good news."""
        if self._reading is None:
            return self._note or tr("sco.scan_area_nothing"), False
        result = " / ".join(format_matches(self._reading.matches).split("\n"))
        if not self._reading.matches:
            return tr("sco.scan_area_unknown", number=self._reading.text), False
        return "✓  " + tr("sco.scan_area_reads", number=self._reading.text, result=result), True

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = self._box()
        # Nothing is drawn over the inside of the box, where the decoder reads:
        # the outline, the handles and the words all sit outside it.
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        inside = QPainterPath()
        inside.addRect(box)
        p.fillPath(outside.subtracted(inside), DIMMED)
        p.fillRect(box, ALMOST_CLEAR)
        accent = QColor(COLORS.accent)
        p.setPen(QPen(accent, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box.adjusted(-1.5, -1.5, 1.5, 1.5))
        p.setPen(QPen(QColor(COLORS.background), 1))
        p.setBrush(accent)
        for across in (0, .5, 1):
            for down in (0, .5, 1):
                if (across, down) != (.5, .5):
                    # A pixel clear of the box, so their outline is too.
                    x = box.left() - HANDLE - 1 + across * (box.width() + HANDLE + 2)
                    y = box.top() - HANDLE - 1 + down * (box.height() + HANDLE + 2)
                    p.drawRect(QRectF(x, y, HANDLE, HANDLE))
        self._draw_words(p, box, accent)

    def _draw_words(self, p: QPainter, box: QRectF, accent: QColor) -> None:
        font = QFont(self.font())
        font.setPixelSize(14)
        font.setBold(True)
        p.setFont(font)
        text, good = self._said()
        metrics = p.fontMetrics()
        line = QRectF(0, 0, metrics.horizontalAdvance(text) + 36, 32)
        name = tr(f"{self.TEXT}_name")
        tag = QRectF(0, 0, metrics.horizontalAdvance(name) + 22, 24)
        # Below the box and above it, or the other side where there is no room.
        gap = HANDLE + 8
        low_enough = box.bottom() + gap + line.height() < self.height()
        line.moveCenter(QPointF(box.center().x(), 0))
        line.moveTop(box.bottom() + gap if low_enough
                     else box.top() - gap - line.height() - tag.height() - 6)
        line.moveLeft(min(max(line.left(), 8), self.width() - line.width() - 8))
        tag.moveLeft(max(box.left() - HANDLE, 4))
        tag.moveTop(box.top() - gap - tag.height() if box.top() > gap + tag.height() + 4
                    else line.bottom() + 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(tag, 4, 4)
        p.setPen(QColor(COLORS.background))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, name)
        p.setPen(QPen(QColor(GOOD if good else COLORS.secondary), 1.4))
        p.setBrush(QColor(14, 40, 28, 240) if good else QColor(13, 24, 38, 240))
        p.drawRoundedRect(line, 6, 6)
        p.setPen(QColor("#d8ffe6" if good else COLORS.text))
        p.drawText(line, Qt.AlignmentFlag.AlignCenter, text)
