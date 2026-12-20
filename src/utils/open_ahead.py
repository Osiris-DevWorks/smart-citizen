"""Open the files a loop is about to read, several at a time (#663).

An antivirus checks a file when it is opened, and keeps the result until its
definitions change, which Windows Defender's do at least once a day. Defender
took 4 to 6 ms a file on the PC this was measured on (Star Citizen 5.0.0,
December 2026), and the second open of the same file 0.1 ms or less. A
generation opens its files one after another, so it spent most of its time
waiting for those checks: 68 s for the first one over a new DataForge cache
(11,400 XMLs), and 44 s instead of 7 for a repeat (8,800) right after new
definitions. The checks run side by side when the files are opened side by
side: 22 s and 13 s.

:func:`open_ahead` wraps the list a loop reads. It opens a few of the files
first, and only where that is slow does it start threads that open the rest
shortly before the loop gets to them. The loop still reads and parses every
file itself, in the same order, so nothing it makes can change. On a PC where
opening is fast it costs those few opens and starts no thread. A cache on a
network share is slow to open too, and gains the same way.

The threads only read bytes. They never parse: lxml in a thread nested in a
QThread corrupted the heap (#389). They are daemon threads, so a file that
never opens (a share that went away) cannot keep a closing Smart Citizen
alive, as _delete_files_first's are (pak_extractor, #522).

Stdlib only: the generator script imports it through its ``src`` shim.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Iterable, Iterator, Sequence

# A shorter list is read as it is.
MIN_FILES = 64
# How many files are opened to see how long one takes, spread over the list,
# since an earlier run may have opened its first part.
SAMPLE_FILES = 32
# Where a file takes this much longer to open than nothing at all, on average,
# the rest are opened ahead. One that nothing checks takes under 0.1 ms on an
# SSD, one Defender checks about 4 ms or more.
SLOW_OPEN_S = 0.001
# 8, 16 and 32 threads were equally fast, and so was looking 128 to 4,096
# files ahead. The nearer the threads stay, the surer what they read is still
# in Windows' file cache when the loop asks for it.
THREADS = 8
FILES_AHEAD = 128
_READ_BYTES = 1 << 20


def open_ahead(files: Iterable) -> Iterable:
    """*files* in the same order, each one opened beforehand where that helps.

    Only a list is looked ahead in. Anything else comes back as it is, so a
    folder listing still runs, and fails, where its loop reads it.
    """
    if not isinstance(files, (list, tuple)) or len(files) < MIN_FILES or not _slow_to_open(files):
        return files
    return _opened_in_order(files)


def _opened_in_order(files: Sequence) -> Iterator:
    waiting = iter(files)
    room = threading.Semaphore(FILES_AHEAD)
    over = threading.Event()

    def work() -> None:
        while True:
            room.acquire()
            # next() on a list's iterator is one step to the threads, so each
            # path goes to one of them.
            path = None if over.is_set() else next(waiting, None)
            if path is None:
                return
            _open_once(path)

    for _ in range(THREADS):
        try:
            threading.Thread(target=work, name="open_ahead", daemon=True).start()
        except RuntimeError:
            break   # Python is exiting: the loop opens the rest itself
    try:
        for path in files:
            yield path
            room.release()
    finally:
        # The loop is done, or was left early: nothing more to open.
        over.set()
        room.release(THREADS)


def _slow_to_open(files: Sequence) -> bool:
    """Whether a file of *files* takes ``SLOW_OPEN_S`` longer to open than
    nothing at all does: ``os.devnull``, opened beside each one. Both wait the
    same for Python's lock, which takes milliseconds while other threads are
    busy (the command line's six jobs at a time), so that wait never reads as
    a slow file."""
    step = max(1, len(files) // SAMPLE_FILES)
    sample = files[::step][:SAMPLE_FILES]
    extra = sum(_open_time(path) - _open_time(os.devnull) for path in sample)
    return extra > SLOW_OPEN_S * len(sample)


def _open_time(path) -> float:
    start = time.perf_counter()
    try:
        os.close(os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0)))
    except OSError:
        pass    # _open_once
    return time.perf_counter() - start


def _open_once(path) -> None:
    """Open *path* and read it to its end. An error is left for the loop,
    which meets it again and handles it as it always has."""
    try:
        with open(path, "rb") as f:
            while f.read(_READ_BYTES):
                pass
    except OSError:
        pass
