"""A real Windows font for a test that measures texts (a helper module, not a test file).

The tests have no font: each letter is a box, as wide as the next. ``real_font`` gives them one
for a while and takes all of it away again. Putting the font from before back is not enough: the
QFont that ``QApplication.font()`` handed out has by then found the real one and keeps it, so
every later test in the process measured its texts half as wide. A few of them failed then, and
which ones went by how pytest-xdist had dealt out the files.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

import pytest
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication


@contextmanager
def real_font(*files: str):
    """Segoe UI, from *files* in Windows' own fonts folder, as the application's font."""
    before = QApplication.font().toString()
    folder = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"
    added = [QFontDatabase.addApplicationFont(str(folder / name)) for name in files]
    try:
        if min(added) < 0:
            pytest.skip("no Segoe UI here")
        QApplication.setFont(QFont("Segoe UI", 9))
        yield
    finally:
        QFontDatabase.removeAllApplicationFonts()       # the ship makers' too, if they came
        fresh = QFont()
        fresh.fromString(before)
        QApplication.setFont(fresh)
        # Each window there is hears of it, hundreds in a full run: now, and not while a later
        # test waits for something else.
        QApplication.processEvents()
