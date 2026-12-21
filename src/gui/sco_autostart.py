"""Start the overlay with Star Citizen, and stop it when the game closes (4.0.1).

``GameWatch`` looks for the game's window every few seconds, by its class or
title as ``game_screen`` does (no handle to the game's process), and says when
it comes and goes. ``MainWindow`` starts and stops the overlay on that while
the Overlay tab's Auto start is on *With Star Citizen*.
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from src.gui.game_screen import find_game_window

# How often it looks. The overlay then shows a moment after the game's window.
GAME_WATCH_MS = 3000


def game_running() -> bool:
    """Whether Star Citizen has a window."""
    return bool(find_game_window())


class GameWatch(QObject):
    """``started`` when the game's window appears (also one that is there when
    the watch begins), ``closed`` when it has gone."""

    started = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, running: Callable[[], bool] = game_running, parent=None):
        super().__init__(parent)
        self._running = running
        self._seen = False
        self._timer = QTimer(self)
        self._timer.setInterval(GAME_WATCH_MS)
        self._timer.timeout.connect(self._look)

    def is_watching(self) -> bool:
        return self._timer.isActive()

    def set_watching(self, on: bool) -> None:
        if on == self.is_watching():
            return
        if not on:
            self._timer.stop()
            self._seen = False
            return
        self._timer.start()
        self._look()

    def _look(self) -> None:
        there = self._running()
        if there == self._seen:
            return
        self._seen = there
        (self.started if there else self.closed).emit()
