"""Files opened a little ahead of the loop that reads them (src/utils/open_ahead.py, #663).

Where an antivirus checks every file as it is opened, a generation spent most
of its time waiting for those checks, one file after another. open_ahead has
a few threads open the files first. What a loop gets must not change: every
path, in order, and any error where the loop itself meets it.
"""
from __future__ import annotations

import ast
import os
import threading
import time
from pathlib import Path

import pytest

import src.utils.open_ahead as oa

pytestmark = [pytest.mark.unit, pytest.mark.regression]

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate_enhancements_ini.py"


def _helpers() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == "open_ahead"]


def _until(holds, seconds: float = 10.0) -> bool:
    end = time.monotonic() + seconds
    while not holds() and time.monotonic() < end:
        time.sleep(0.001)
    return holds()


def _helpers_gone() -> bool:
    return _until(lambda: not _helpers())


@pytest.fixture
def files(tmp_path) -> list[Path]:
    out = []
    for n in range(oa.FILES_AHEAD * 3):
        path = tmp_path / f"{n:04}.xml"
        path.write_text(str(n), encoding="utf-8")
        out.append(path)
    return out


@pytest.fixture
def slow(monkeypatch):
    """Files that count as slow to open. Returns what was opened ahead, in
    order, with the name of the thread that did."""
    opened = []
    real = oa._open_once

    def open_once(path):
        opened.append((path, threading.current_thread().name))
        real(path)

    monkeypatch.setattr(oa, "_open_once", open_once)
    monkeypatch.setattr(oa, "SLOW_OPEN_S", -1.0)
    return opened


class TestWhereOpeningIsFast:
    def test_the_list_comes_back_as_it_is(self, files, monkeypatch):
        monkeypatch.setattr(oa, "SLOW_OPEN_S", 60.0)
        assert oa.open_ahead(files) is files
        assert not _helpers()

    def test_only_a_few_files_spread_over_the_list_are_tried(self, files, monkeypatch):
        tried = []
        monkeypatch.setattr(oa, "_open_time", lambda path: tried.append(path) or 0.0)
        oa.open_ahead(files)
        tried = [path for path in tried if path != os.devnull]
        assert len(tried) == oa.SAMPLE_FILES
        assert files.index(tried[0]) == 0 and files.index(tried[-1]) > len(files) * 0.9

    @pytest.mark.parametrize("a_file, nothing, slow", [
        (0.0001, 0.00003, False),   # nothing checks it
        (0.004, 0.00003, True),     # Defender checks it
        (0.0105, 0.0105, False),    # both wait for Python's lock, as with other busy threads
        (0.0145, 0.0105, True),     # and one of them for Defender too
    ])
    def test_a_file_that_is_checked_is_told_from_one_that_is_not(self, files, monkeypatch,
                                                                 a_file, nothing, slow):
        monkeypatch.setattr(oa, "_open_time",
                            lambda path: nothing if path == os.devnull else a_file)
        assert oa._slow_to_open(files) is slow

    def test_the_time_is_that_of_the_open(self, files, monkeypatch):
        """And a file that is not there is no error here: its loop meets it."""
        clock = [0.0]
        real = os.open

        def slow_open(path, *args, **kwargs):
            clock[0] += 0.25
            return real(path, *args, **kwargs)

        monkeypatch.setattr(oa.os, "open", slow_open)
        monkeypatch.setattr(oa.time, "perf_counter", lambda: clock[0])
        assert oa._open_time(files[0]) == 0.25
        assert oa._open_time(files[0].with_name("missing.xml")) == 0.25
        assert oa._open_time(os.devnull) == 0.25

    def test_a_short_list_is_not_tried(self, files, slow):
        few = files[:oa.MIN_FILES - 1]
        assert oa.open_ahead(few) is few and slow == []

    def test_a_listing_is_left_to_its_loop(self, files, slow):
        """A folder listing that fails part-way has to fail in the loop, after
        the files it gave first (tests/test_generator_single_pass.py)."""
        listing = (path for path in files)
        assert oa.open_ahead(listing) is listing and slow == []


class TestWhereOpeningIsSlow:
    def test_the_loop_gets_every_file_in_order(self, files, slow):
        """Also one that never waits for the threads."""
        assert list(oa.open_ahead(files)) == files
        assert _helpers_gone()

    def test_each_file_is_opened_once_before_a_loop_that_takes_its_time(self, files, slow):
        def by_the_threads():
            return [path for path, thread in slow if thread == "open_ahead"]

        for path in oa.open_ahead(files):
            assert _until(lambda: path in by_the_threads())
        assert _helpers_gone()
        assert sorted(by_the_threads()) == files

    def test_several_are_open_at_the_same_time(self, files, monkeypatch):
        """Every thread waits inside an open until all of them are in one."""
        together = threading.Barrier(oa.THREADS, timeout=20)
        met = threading.Event()

        def open_once(path):
            if threading.current_thread().name == "open_ahead" and not met.is_set():
                together.wait()
                met.set()

        monkeypatch.setattr(oa, "_open_once", open_once)
        monkeypatch.setattr(oa, "SLOW_OPEN_S", -1.0)
        got = []
        for path in oa.open_ahead(files):
            # Once the loop is over, a thread that has yet to start opens nothing.
            assert met.wait(20)
            got.append(path)
        assert got == files and _helpers_gone()

    def test_they_stay_a_set_distance_ahead(self, files, slow):
        ahead = iter(oa.open_ahead(files))
        for taken in range(1, 40):
            next(ahead)
            time.sleep(0.005)
            # One release per file the loop has finished with, so the file it
            # holds now is not counted yet.
            assert len(slow) <= oa.FILES_AHEAD + taken - 1
        assert _until(lambda: len(slow) >= oa.FILES_AHEAD)
        ahead.close()
        assert _helpers_gone()

    def test_leaving_the_loop_early_stops_them(self, files, slow):
        for n, _path in enumerate(oa.open_ahead(files)):
            if n == 5:
                break
        assert _helpers_gone()
        assert len(slow) < len(files)

    def test_an_error_in_the_loop_stops_them(self, files, slow):
        with pytest.raises(ValueError):
            for _path in oa.open_ahead(files):
                raise ValueError("the loop's own")
        assert _helpers_gone()

    def test_a_file_that_cannot_be_opened_is_left_for_the_loop(self, files, slow, monkeypatch):
        """The first one is also one of those tried before any thread starts."""
        in_a_thread = []
        monkeypatch.setattr(threading, "excepthook",
                            lambda args: in_a_thread.append(args.exc_value))
        gone = (0, 3, 200)
        for n in gone:
            files[n].unlink()
        got = []
        for path in oa.open_ahead(files):
            try:
                got.append(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                got.append(None)
        assert got == [None if n in gone else str(n) for n in range(len(files))]
        assert _helpers_gone() and in_a_thread == []

    def test_they_never_keep_python_alive(self, files, monkeypatch):
        """A file on a share that went away can block its open for good."""
        stuck, seen = threading.Event(), []

        def open_once(path):
            if threading.current_thread().name == "open_ahead":
                seen.append(threading.current_thread().daemon)
                stuck.wait(20)

        monkeypatch.setattr(oa, "_open_once", open_once)
        monkeypatch.setattr(oa, "SLOW_OPEN_S", -1.0)
        try:
            assert list(oa.open_ahead(files)) == files, "the loop does not wait for them"
            assert seen and all(seen)
        finally:
            stuck.set()
        assert _helpers_gone()

    def test_without_a_thread_to_be_had_the_loop_opens_them_itself(self, files, slow, monkeypatch):
        """Python starts no new thread while it exits."""
        class NoThread:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                raise RuntimeError("can't create new thread at interpreter shutdown")

        monkeypatch.setattr(oa.threading, "Thread", NoThread)
        assert list(oa.open_ahead(files)) == files


# Loops that read XMLs and do not go through open_ahead themselves.
_READ_AS_THEY_ARE = {
    "_crafted_property_names",  # 29 files
    "_parse_xml_roots",         # the tests' own walk
    "_contractgen_roots",       # handed a list that already went through it
}


def test_every_long_reading_loop_in_the_generator_goes_through_it():
    """Output never shows a loop that was left out, only a slow run on a PC
    whose antivirus checks each file."""
    reads = {"_parse_xml_file", "_ship_spawn_fact", "parse", "read_bytes", "read_text"}
    wrapped, missed = [], []

    def walk(node, function):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, ast.FunctionDef) else function
            if (isinstance(child, ast.For) and isinstance(child.target, ast.Name)
                    and child.target.id == "xml_file"):
                calls = {getattr(c.func, "id", getattr(c.func, "attr", ""))
                         for c in ast.walk(child) if isinstance(c, ast.Call)}
                if calls & reads:
                    through = (isinstance(child.iter, ast.Call)
                               and getattr(child.iter.func, "id", "") == "open_ahead")
                    (wrapped if through else missed).append(function)
            walk(child, inner)

    walk(ast.parse(_SCRIPT.read_text(encoding="utf-8")), "")
    assert sorted(set(missed)) == sorted(_READ_AS_THEY_ARE)
    assert len(wrapped) >= 17
