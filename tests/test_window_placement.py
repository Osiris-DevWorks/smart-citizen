"""The main window reopens on the monitor it was closed on.

Qt's saveGeometry() names the window's monitor only by its index in
QGuiApplication.screens(), which Windows can reorder at the next start, so a
player with several monitors had the window open on one they could not see
(4.0.0 Discord report). src/utils/window_placement.py saves the monitor by
what it is and points the saved geometry at its index today.
"""

import json

import pytest
from PyQt6.QtCore import QRect

from src.utils import window_placement as wp


class FakeScreen:
    def __init__(self, name, x, y=0, w=3840, h=2160, serial="", maker="DEL", model="U3223QE"):
        self._name, self._serial, self._maker, self._model = name, serial, maker, model
        self._rect = QRect(x, y, w, h)

    def name(self):
        return self._name

    def serialNumber(self):
        return self._serial

    def manufacturer(self):
        return self._maker

    def model(self):
        return self._model

    def geometry(self):
        return self._rect


def _record(screen):
    return wp.decode_record(wp.encode_record(wp.screen_record(screen)))


class TestPickScreen:
    def test_a_monitor_found_by_what_it_is_after_the_order_changed(self):
        a = FakeScreen("DELL U3223QE", 0, serial="AAA")
        b = FakeScreen("DELL U3223QE", 3840, serial="BBB")
        saved = _record(b)
        # Windows lists them the other way round at the next start, and b
        # has moved on the desktop too: its serial still finds it.
        moved_b = FakeScreen("DELL U3223QE", -3840, serial="BBB")
        assert wp.pick_screen(saved, [moved_b, a]) == 0
        assert wp.pick_screen(saved, [a, moved_b]) == 1

    def test_identical_monitors_without_serials_go_by_place(self):
        left = FakeScreen("DELL U3223QE", 0)
        right = FakeScreen("DELL U3223QE", 3840)
        saved = _record(right)
        assert wp.pick_screen(saved, [right, left]) == 0
        assert wp.pick_screen(saved, [left, right]) == 1

    def test_a_renamed_monitor_at_the_same_place_is_kept(self):
        saved = _record(FakeScreen("Generic PnP Monitor", 3840, maker="", model=""))
        renamed = FakeScreen("DELL U3223QE", 3840)
        assert wp.pick_screen(saved, [FakeScreen("Xeneon Edge", 0, w=2560, h=720), renamed]) == 1

    def test_a_monitor_that_is_gone(self):
        saved = _record(FakeScreen("DELL U3223QE", 7680, serial="CCC"))
        assert wp.pick_screen(saved, [FakeScreen("DELL U3223QE", 0, serial="AAA")]) is None
        assert wp.pick_screen(saved, []) is None


class TestRecord:
    def test_round_trip(self):
        screen = FakeScreen("Xeneon Edge", -2560, 2160, 2560, 720, serial="X1", maker="CRS")
        record = _record(screen)
        assert record == {"name": "Xeneon Edge", "manufacturer": "CRS", "model": "U3223QE",
                          "serial": "X1", "geometry": [-2560, 2160, 2560, 720]}
        assert json.loads(wp.encode_record(record)) == record

    @pytest.mark.parametrize("text", ["", None, "not json", "[1, 2]", "42"])
    def test_nothing_readable_is_no_record(self, text):
        assert wp.decode_record(text) is None


class TestScreenNumber:
    def test_a_real_blob(self, qapp):
        from PyQt6.QtWidgets import QWidget
        widget = QWidget()
        widget.setGeometry(100, 120, 640, 480)
        blob = bytes(widget.saveGeometry())
        assert wp.saved_screen_number(blob) == 0
        patched = wp.with_screen_number(blob, 3)
        assert wp.saved_screen_number(patched) == 3
        assert len(patched) == len(blob)
        # Only the screen number changed, and Qt still reads the blob (an
        # index past the screens it has counts as the first one).
        diff = [i for i, (x, y) in enumerate(zip(blob, patched)) if x != y]
        assert diff and all(wp.SCREEN_NUMBER_OFFSET <= i < wp.SCREEN_NUMBER_OFFSET + 4
                            for i in diff)
        assert QWidget().restoreGeometry(patched)

    @pytest.mark.parametrize("blob", [b"", b"abc", b"\x00" * 64])
    def test_not_a_geometry_blob_is_left_alone(self, blob):
        assert wp.saved_screen_number(blob) is None
        assert wp.with_screen_number(blob, 2) == blob


class TestMainWindowRestore:
    """MainWindow._geometry_for_current_screens, with the screens faked."""

    @pytest.fixture
    def restore(self, monkeypatch, qapp):
        import PyQt6.QtGui as qtgui
        from PyQt6.QtWidgets import QWidget
        from src.gui.main_window import MainWindow
        from src.utils.settings import AppSettings

        state = {"screens": [], "record": ""}

        class FakeApp:
            @staticmethod
            def screens():
                return state["screens"]

        monkeypatch.setattr(qtgui, "QGuiApplication", FakeApp)
        monkeypatch.setattr(AppSettings, "get_window_screen",
                            staticmethod(lambda: state["record"]))
        blob = bytes(QWidget().saveGeometry())

        def run(screens, saved):
            state["screens"] = screens
            state["record"] = wp.encode_record(wp.screen_record(saved)) if saved else ""
            return MainWindow._geometry_for_current_screens(blob)

        run.blob = blob
        return run

    def test_pointed_at_the_saved_monitor(self, restore):
        a = FakeScreen("DELL U3223QE", 0, serial="A")
        b = FakeScreen("DELL U3223QE", 3840, serial="B")
        c = FakeScreen("DELL U3223QE", 7680, serial="C")
        assert wp.saved_screen_number(restore([c, a, b], b)) == 2
        assert wp.saved_screen_number(restore([b, c, a], b)) == 0

    def test_a_monitor_that_is_gone_drops_the_geometry(self, restore):
        assert restore([FakeScreen("DELL U3223QE", 0, serial="A")],
                       FakeScreen("DELL U3223QE", 3840, serial="B")) == b""

    def test_geometry_saved_before_the_monitor_was_recorded_is_used_as_it_is(self, restore):
        assert restore([FakeScreen("DELL U3223QE", 0)], None) == restore.blob
