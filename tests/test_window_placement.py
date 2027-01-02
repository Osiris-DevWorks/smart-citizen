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


class TestFindMonitor:
    """The monitor picked for the overlay's drawer (#680)."""

    def desk(self, *screens):
        return [FakeScreen(name, x, 0, 1920, 1080, serial, model="T")
                for name, serial, x in screens]

    def test_a_serial_number_is_enough(self):
        """Whatever Qt numbers it and wherever it stands now."""
        [b] = self.desk(("T (2)", "B", 1920))
        saved = wp.monitor_record(b)
        assert wp.find_monitor(saved, self.desk(("T", "B", 0))) == 0
        assert wp.find_monitor(saved, self.desk(("T (2)", "A", 1920), ("T (1)", "B", 0))) == 1
        assert wp.find_monitor(saved, self.desk(("T (2)", "A", 1920))) is None

    @pytest.mark.parametrize("serial", ["", "0"])
    def test_two_that_cannot_be_told_apart_go_by_place_then_name(self, serial):
        """No serial number, or one the maker gives them all."""
        [b] = self.desk(("T (2)", serial, 1920))
        saved = wp.monitor_record(b)
        assert wp.find_monitor(saved, self.desk(("T", serial, 1920))) == 0
        assert wp.find_monitor(saved, self.desk(("T (2)", serial, 0), ("T (1)", serial, 1920))) == 1
        assert wp.find_monitor(saved, self.desk(("T (1)", serial, 0), ("T (2)", serial, 500))) == 1
        neither = self.desk(("T (1)", serial, 0), ("T (3)", serial, 500))
        assert wp.find_monitor(saved, neither) is None

    def test_the_twin_left_behind_is_not_the_picked_one(self):
        """Both report "0". With the picked one off, its twin is the only one
        with that number, and Qt drops the number behind its name."""
        both = self.desk(("T (1)", "0", 0), ("T (2)", "0", 1920))
        saved = wp.decode_record(wp.encode_record(wp.monitor_record(both[1], both)))
        assert wp.find_monitor(saved, self.desk(("T", "0", 0))) is None
        assert wp.find_monitor(saved, self.desk(("T", "0", 1920))) == 0
        assert wp.find_monitor(saved, both) == 1

    @pytest.mark.parametrize("serial", ["0", ""])
    def test_a_twin_that_was_off_when_it_was_picked_is_noted_beside_it(self, serial):
        """Alone it said nothing of a twin, and its name has no number."""
        alone, twin_alone = self.desk(("T", serial, 1920)), self.desk(("T", serial, 0))
        both = self.desk(("T (1)", serial, 0), ("T (2)", serial, 1920))
        saved = wp.monitor_record(alone[0], alone)
        assert wp.find_monitor(saved, twin_alone) == 0
        noted = wp.with_twin(saved, both)
        assert noted == wp.monitor_record(both[1], both) and noted["shared"]
        assert wp.find_monitor(noted, twin_alone) is None
        assert (wp.find_monitor(noted, alone), wp.find_monitor(noted, both)) == (0, 1)

    def test_with_no_twin_beside_it_the_pick_stays_as_it_is(self):
        alone = self.desk(("T", "A", 1920))
        saved = wp.monitor_record(alone[0], alone)
        other = self.desk(("T (1)", "B", 0), ("T (2)", "A", 1920))
        for here in (alone, other, self.desk(("T", "B", 0)), []):
            assert wp.with_twin(saved, here) is saved
        both = self.desk(("T (1)", "A", 0), ("T (2)", "A", 1920))
        saved = wp.monitor_record(both[1], both)
        assert wp.with_twin(saved, self.desk(("T (2)", "A", 0), ("T (3)", "A", 1920))) is saved

    def test_a_number_of_its_own_still_finds_it_anywhere(self):
        both = self.desk(("T (1)", "A", 0), ("T (2)", "B", 1920))
        saved = wp.monitor_record(both[1], both)
        assert wp.find_monitor(saved, self.desk(("T", "B", 0))) == 0
        other = FakeScreen("U", 0, 0, 1920, 1080, "B", model="U")
        saved = wp.monitor_record(both[1], [*both, other])
        assert wp.find_monitor(saved, self.desk(("T", "B", 0))) == 0

    def test_one_with_no_number_is_not_taken_for_its_twin_elsewhere(self):
        [b] = self.desk(("T (2)", "", 1920))
        assert wp.find_monitor(wp.monitor_record(b), self.desk(("T (1)", "", 0))) is None

    def test_the_serial_number_itself_is_not_kept(self):
        """A settings backup carries the record, and players share those."""
        [a, b, none] = self.desk(("T", "CC3H525300123", 0), ("T", "CC3H525300124", 0), ("T", "", 0))
        text = wp.encode_record(wp.monitor_record(a))
        assert "CC3H" not in text and "300123" not in text
        marks = [wp.monitor_record(screen)["serial"] for screen in (a, b, none)]
        assert len(marks[0]) == 4 and len(set(marks)) == 3 and marks[2] == ""

    def test_another_model_at_its_place_is_not_it(self):
        [one] = self.desk(("T", "", 0))
        other = FakeScreen("U", 0, 0, 1920, 1080, model="U")
        assert wp.find_monitor(wp.monitor_record(one), [other]) is None

    def test_a_record_that_says_nothing_finds_nothing(self):
        nested = []
        for _ in range(5000):
            nested = [nested]
        for saved in ({}, {"serial": 5}, {"geometry": 3, "name": None}, {"name": nested}):
            assert wp.find_monitor(saved, self.desk(("T", "A", 0))) is None

    def test_a_text_json_cannot_take_is_no_record(self):
        """It raises RecursionError on this one, which no start survived."""
        assert wp.decode_record("[" * 200_000) is None
