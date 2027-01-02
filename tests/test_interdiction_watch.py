"""Safe Citizen reading the interdiction warning off the screen (5.0.0):
the warning's words, the picture the text reader gets, the watch that
starts the escape, and the reader on its own thread."""
from concurrent.futures import Future

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter

from src.gui.interdiction_watch import (
    REARM_S, Seen, WarningAreaPicker, WarningWatch, prepared, read_box, warmth,
)
from src.gui.safe_citizen import SafeCitizen, VoicePlayer
from src.utils.interdiction_warning import (
    DEFAULT_WARNING_AREA, WARNING_KEYS, find_warning, likeness, normalized, warning_texts,
)
from src.utils.sc_telemetry import ShipState, TelemetrySnapshot
from src.utils.sco_scan_area import DEFAULT_AREA, ScanArea, dump_area, parse_area
from src.utils.settings import AppSettings
from src.utils.windows_ocr import OcrReader

ENGLISH = warning_texts([])


# -- the words -----------------------------------------------------------------

def test_the_game_s_own_warnings_are_looked_for():
    assert normalized(WARNING_KEYS["dfm_ui_QuantumInterdictionAlert"]) in ENGLISH
    assert "QTSYSTEMJAMMED" in ENGLISH and len(ENGLISH) == len(WARNING_KEYS)


@pytest.mark.parametrize("lines", [
    ["WARNING: QUANTUM INTERDICTION ALERT", "READY"],
    ["» WARNING QUANTUM INTERDICTION ALERT"],          # the warning sign read as »
    ["WARNING: QUANTUM INTERDICTI0N ALERT"],           # O read as 0
    ["WARNING QUANTUM", "INTERDICTION ALERT"],         # one line read as two
    ["QT SYSTEM JAMMED"],
])
def test_the_warning_is_found_in_what_the_reader_saw(lines):
    assert find_warning(lines, ENGLISH) is not None


@pytest.mark.parametrize("lines", [
    [], ["READY"], ["NAV QT", "DECOY 48 NOISE 5"], ["QUANTUM SNARE ACTIVATED"],
    ["UNAUTHORIZED INTERDICTION"], ["INTERDICTION"],
])
def test_other_hud_text_is_no_warning(lines):
    assert find_warning(lines, ENGLISH) is None


def test_a_short_warning_counts_only_whole():
    assert likeness("YOUAREINTERDICTED", "INTERDICTED") == 1.0
    assert likeness("INTERDICTION", "INTERDICTED") == 0.0


def test_the_game_s_language_adds_its_own_words(tmp_path):
    base = tmp_path / "base.ini"
    base.write_text("\ufeffdfm_ui_QuantumInterdictionAlert=ATTENTION : ALERTE D'INTERDICTION\n"
                    "hud_qt_interdiction,P=SYSTÈME QT BROUILLÉ\nother_key=INTERDICTION\n",
                    encoding="utf-8")
    texts = warning_texts([base, tmp_path / "missing.ini"])
    assert texts[:len(ENGLISH)] == ENGLISH
    assert texts[len(ENGLISH):] == ["ATTENTIONALERTEDINTERDICTION", "SYSTÈMEQTBROUILLÉ"]
    assert find_warning(["ATTENTION : ALERTE D'INTERDICTION"], texts) is not None


# -- the box -------------------------------------------------------------------

def test_the_warning_box_keeps_its_own_usual_place():
    assert DEFAULT_WARNING_AREA != DEFAULT_AREA
    assert dump_area(DEFAULT_WARNING_AREA, DEFAULT_WARNING_AREA) == ""
    assert parse_area("", DEFAULT_WARNING_AREA) == DEFAULT_WARNING_AREA
    assert parse_area("not json", DEFAULT_WARNING_AREA) == DEFAULT_WARNING_AREA
    moved = ScanArea(0.30, 0.20, 0.25, 0.10)
    assert parse_area(dump_area(moved, DEFAULT_WARNING_AREA), DEFAULT_WARNING_AREA) == moved


def test_the_warning_box_is_saved_on_its_own(qapp, tmp_profile):
    assert AppSettings.get_safe_citizen_warning_area() == DEFAULT_WARNING_AREA
    moved = ScanArea(0.30, 0.20, 0.25, 0.10)
    AppSettings.set_safe_citizen_warning_area(moved)
    assert AppSettings.get_safe_citizen_warning_area() == moved
    assert AppSettings.get_sco_scan_area() == DEFAULT_AREA
    assert AppSettings.SAFE_CITIZEN_WARNING_AREA in AppSettings.PROFILE_EXCLUDE_KEYS


# -- the picture the reader gets -----------------------------------------------

def hud_frame(width=420, height=100, text="WARNING: QUANTUM INTERDICTION ALERT"):
    """Orange HUD text over the blue of the quantum tunnel, as in game."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(40, 120, 190))
    p = QPainter(image)
    font = QFont()
    font.setPixelSize(10)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(240, 130, 40))
    p.drawText(QRect(0, 40, width, 14), Qt.AlignmentFlag.AlignCenter, text)
    p.setPen(QColor(230, 240, 255))           # white text drops out with the blue
    p.drawText(QRect(0, 70, width, 14), Qt.AlignmentFlag.AlignCenter, "NAV QT")
    p.end()
    return image


def test_warm_colours_stay_and_blue_goes():
    assert warmth(240, 40) > 200
    assert warmth(40, 190) == 0 and warmth(80, 200) == 0       # blue, the READY bar
    assert warmth(230, 255) < warmth(240, 40) / 2              # white fades


def test_the_reader_gets_dark_warm_letters_on_white_made_larger(qapp):
    bgra, width, height = prepared(hud_frame())
    assert (width, height) == (1344, 320)
    assert len(bgra) == width * height * 4
    image = QImage(bgra, width, height, width * 4, QImage.Format.Format_ARGB32)
    assert QColor(image.pixel(5, 5)).lightness() == 255          # the blue: white
    row = [QColor(image.pixel(x, int(47 * 3.2))).lightness() for x in range(width)]
    assert min(row) < 60                                         # the orange: dark
    white_row = [QColor(image.pixel(x, int(77 * 3.2))).lightness() for x in range(width)]
    assert min(white_row) > 110                                  # white HUD text: faded


def test_an_empty_capture_gives_the_reader_nothing(qapp):
    assert prepared(QImage()) == (b"", 0, 0)


# -- the reader ----------------------------------------------------------------

def test_without_windows_runtime_there_is_no_reader():
    reader = OcrReader(make_engine=lambda: None)
    assert reader.available is None
    assert reader.read(b"\0" * 16, 2, 2).result(5) == []
    assert reader.available is False
    reader.shut_down()


def test_the_reader_reads_on_its_one_thread():
    import threading
    threads = []

    def recognize(engine, bgra, width, height):
        threads.append(threading.current_thread().name)
        return [f"{engine} {width}x{height}"]

    reader = OcrReader(make_engine=lambda: "engine", recognize=recognize)
    assert reader.read(b"\0" * 16, 2, 2).result(5) == ["engine 2x2"]
    assert reader.read(b"\0" * 16, 2, 2).result(5) == ["engine 2x2"]
    assert reader.available is True
    assert len(set(threads)) == 1 and threads[0].startswith("SafeCitizenOcr")
    reader.shut_down()


def test_a_failed_read_is_no_lines():
    def recognize(*_a):
        raise OSError("bad bitmap")
    reader = OcrReader(make_engine=lambda: "engine", recognize=recognize)
    assert reader.read(b"\0" * 16, 2, 2).result(5) == []
    reader.shut_down()


def test_read_box_finds_the_warning(qapp):
    reader = OcrReader(make_engine=lambda: "engine",
                       recognize=lambda *_a: ["WARNING: QUANTUM INTERDICTION ALERT"])
    seen = reader.run(read_box, reader, lambda: ENGLISH, hud_frame()).result(5)
    assert seen.warning is not None
    reader.shut_down()


# -- the watch -----------------------------------------------------------------

class FakeReader:
    """Runs each job at once and remembers how many there were."""

    available = True

    def __init__(self, lines):
        self.lines, self.jobs = lines, 0

    def run(self, _job, *_args):
        self.jobs += 1
        done = Future()
        done.set_result(Seen(list(self.lines), find_warning(self.lines, ENGLISH)))
        return done


class FakeScreen:
    def __init__(self):
        self.grabs = []

    def geometry(self):
        return QRect(0, 0, 1920, 1080)

    def grabWindow(self, _wid, x, y, w, h):  # noqa: N802 (Qt's name)
        from PyQt6.QtGui import QPixmap
        self.grabs.append((x, y, w, h))
        pixmap = QPixmap(w, h)
        pixmap.fill(QColor(40, 120, 190))
        return pixmap


def make_watch(reader, screen, clock):
    return WarningWatch(reader, lambda: ENGLISH, lambda: screen,
                        lambda: DEFAULT_WARNING_AREA, clock=lambda: clock[0])


def test_the_watch_captures_the_box_and_fires_once(qapp):
    reader = FakeReader(["WARNING QUANTUM INTERDICTION ALERT"])
    screen, clock, seen = FakeScreen(), [0.0], []
    watch = make_watch(reader, screen, clock)
    watch.seen.connect(lambda: seen.append(clock[0]))
    for t in (0.0, 1.0, 2.0):
        clock[0] = t
        watch.look()
        qapp.processEvents()
    assert screen.grabs[0] == DEFAULT_WARNING_AREA.rect(1920, 1080)
    assert reader.jobs == 3 and seen == [0.0]
    # Gone for long enough, a warning is a new one.
    reader.lines = ["READY"]
    clock[0] = 3.0
    watch.look()
    qapp.processEvents()
    reader.lines = ["WARNING QUANTUM INTERDICTION ALERT"]
    clock[0] = 2.0 + REARM_S + 1
    watch.look()
    qapp.processEvents()
    assert seen == [0.0, 2.0 + REARM_S + 1]


def test_no_game_no_capture(qapp):
    reader = FakeReader([])
    watch = WarningWatch(reader, lambda: ENGLISH, lambda: None, lambda: DEFAULT_WARNING_AREA)
    watch.look()
    broken = WarningWatch(reader, lambda: ENGLISH, lambda: 1 / 0, lambda: DEFAULT_WARNING_AREA)
    broken.look()
    assert reader.jobs == 0


def test_the_watch_says_once_whether_there_is_a_reader(qapp):
    reader, told = FakeReader([]), []
    reader.available = False
    watch = make_watch(reader, FakeScreen(), [0.0])
    watch.reader_checked.connect(told.append)
    for _ in range(2):
        watch.look()
        qapp.processEvents()
    assert told == [False]


# -- Safe Citizen with the watch ----------------------------------------------

@pytest.fixture
def safe(qapp, tmp_profile, monkeypatch):
    AppSettings.set_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON, True)
    monkeypatch.setattr(SafeCitizen, "_show_alert", lambda self, view: None)
    controller = SafeCitizen(lambda: [], lambda: None, game_screen=lambda: None,
                             player=VoicePlayer(play=lambda path: True))
    yield controller
    controller.shut_down()


def test_the_watch_runs_while_safe_citizen_watches(safe):
    from src.gui.sco_telemetry import STATUS_LIVE
    assert safe.warning_watch.active
    safe.set_telemetry(STATUS_LIVE, TelemetrySnapshot())            # on foot
    assert not safe.warning_watch.active
    safe.set_telemetry(STATUS_LIVE, TelemetrySnapshot(ship=ShipState(quantum_state="traveling")))
    assert safe.warning_watch.active
    AppSettings.set_safe_citizen_switch(AppSettings.SAFE_CITIZEN_WATCH, False)
    safe.reload_settings()
    assert not safe.warning_watch.active


def test_the_warning_starts_the_escape_once(safe):
    safe.warning_watch.seen.emit()
    assert safe.escape.active and not safe.escape.test
    assert safe.warning_watch.active                   # still reading, so it stays one warning
    started = safe.escape.view(0).current
    safe.interdiction_seen()                           # still the same escape
    assert safe.escape.view(0).current == started


def test_the_picker_says_what_the_reader_sees(qapp, monkeypatch):
    from PyQt6.QtGui import QGuiApplication
    reader = OcrReader(make_engine=lambda: "engine", recognize=lambda *_a: ["READY"])
    picker = WarningAreaPicker(QGuiApplication.primaryScreen(), DEFAULT_WARNING_AREA, reader,
                               lambda: ENGLISH, grab=lambda rect: hud_frame())
    try:
        assert "find" not in picker._buttons and "save" in picker._buttons
        picker._on_looked(picker._token, Seen(["READY"], None))
        assert picker._said() == ("Reads: READY", False)
        picker._on_looked(picker._token, Seen(["x"], ENGLISH[0]))
        text, good = picker._said()
        assert good and "Interdiction warning found" in text
        saved = []
        picker.saved.connect(saved.append)
        picker.save()
        assert saved == [DEFAULT_WARNING_AREA]
    finally:
        picker.cancel()
        reader.shut_down()
