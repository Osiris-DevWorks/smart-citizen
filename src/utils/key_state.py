"""Citizen Guard's key check (5.0.0): whether the player pressed one of
their own keys for self-destruct, eject, exit seat or power off.

``KeyWatch`` reads the state of those keys alone, every ``POLL_S`` on a
thread of its own: keyboard keys and mouse buttons by ``GetAsyncKeyState``,
as the overlay's hotkey does, and joystick buttons by ``joyGetPosEx``. Only
the state is read, never a key's message, so nothing is hooked, nothing is
sent and no other key is seen (the EAC rule). A binding counts as pressed
when its key goes down, held modifiers or not, so a press is never missed
for a modifier let go first: a key check is there to find a power off with
no key at all. A gamepad's buttons are not read. Qt-free.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Callable, Optional

logger = logging.getLogger(__name__)

POLL_S = 0.025
JOY_RETURNBUTTONS = 0x80
MAX_JOYSTICKS = 16

_NAMED = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "escape": 0x1B, "space": 0x20,
    "pgup": 0x21, "pgdn": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26,
    "right": 0x27, "down": 0x28, "insert": 0x2D, "delete": 0x2E, "pause": 0x13,
    "capslock": 0x14, "lshift": 0xA0, "rshift": 0xA1, "lctrl": 0xA2, "rctrl": 0xA3,
    "lalt": 0xA4, "ralt": 0xA5, "np_multiply": 0x6A, "np_add": 0x6B, "np_subtract": 0x6D,
    "np_period": 0x6E, "np_divide": 0x6F, "minus": 0xBD, "equals": 0xBB,
    "lbracket": 0xDB, "rbracket": 0xDD, "semicolon": 0xBA, "apostrophe": 0xDE,
    "comma": 0xBC, "period": 0xBE, "slash": 0xBF, "backslash": 0xDC, "grave": 0xC0,
    "mouse1": 0x01, "mouse2": 0x02, "mouse3": 0x04, "mouse4": 0x05, "mouse5": 0x06,
}


def key_code(name: str) -> Optional[int]:
    """The Windows virtual key of one of the game's key names."""
    name = name.strip().lower()
    if len(name) == 1 and (name.isalpha() or name.isdigit()):
        return ord(name.upper())
    if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        return 0x6F + int(name[1:])
    if name.startswith("np_") and name[3:].isdigit() and len(name) == 4:
        return 0x60 + int(name[3:])
    return _NAMED.get(name)


def parse_binding(binding: str) -> Optional[tuple]:
    """``("key", virtual key)`` for a keyboard or mouse binding
    (``kb1_lalt+b``, ``mo1_mouse4``: its last key), ``("joy", button)`` for
    a joystick's (``js2_button7``), None for anything else."""
    device, _, keys = binding.strip().lower().partition("_")
    if not keys:
        return None
    last = keys.split("+")[-1].strip()
    if device.startswith(("kb", "mo")):
        code = key_code(last)
        return ("key", code) if code else None
    if device.startswith("js") and last.startswith("button") and last[6:].isdigit():
        button = int(last[6:])
        return ("joy", button) if 1 <= button <= 32 else None
    return None


class _JoyInfoEx(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in (
        "dwSize", "dwFlags", "dwXpos", "dwYpos", "dwZpos", "dwRpos", "dwUpos", "dwVpos",
        "dwButtons", "dwButtonNumber", "dwPOV", "dwReserved1", "dwReserved2")]


class KeyWatch:
    """Reads the bound keys while it runs and calls ``pressed(binding)``
    (on its own thread) each time one goes down."""

    def __init__(self, pressed: Callable[[str], None], key_down: Optional[Callable] = None,
                 buttons: Optional[Callable] = None):
        self._pressed = pressed
        self._key_down = key_down
        self._buttons = buttons
        self._lock = threading.Lock()
        self._watched: dict = {}          # binding -> ("key"|"joy", code)
        self._down: set = set()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_bindings(self, bindings) -> None:
        parsed = {binding: parse_binding(binding) for binding in bindings}
        with self._lock:
            self._watched = {binding: what for binding, what in parsed.items() if what}

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        if self.running:
            return True
        if self._key_down is None:
            if sys.platform != "win32":
                return False
            user32 = ctypes.WinDLL("user32")
            user32.GetAsyncKeyState.restype = ctypes.c_short
            self._key_down = lambda code: bool(user32.GetAsyncKeyState(code) & 0x8000)
            self._buttons = _windows_buttons()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="CitizenGuardKeys", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=1.0)
        self._down.clear()

    def look(self) -> None:
        """One look at every bound key (what the thread does each time)."""
        with self._lock:
            watched = dict(self._watched)
        joy = any(kind == "joy" for kind, _code in watched.values())
        buttons = self._buttons() if joy and self._buttons else 0
        for binding, (kind, code) in watched.items():
            down = (self._key_down(code) if kind == "key"
                    else bool(buttons & (1 << (code - 1))))
            if down and binding not in self._down:
                self._down.add(binding)
                self._pressed(binding)
            elif not down:
                self._down.discard(binding)

    def _run(self) -> None:
        while not self._stop.wait(POLL_S):
            try:
                self.look()
            except (OSError, ValueError) as error:
                logger.info("Citizen Guard: the key check stopped (%s)", error)
                return


def _windows_buttons() -> Callable[[], int]:
    """Every joystick's buttons held now, as one bit mask."""
    winmm = ctypes.WinDLL("winmm")
    found: list = []
    for joy in range(MAX_JOYSTICKS):
        info = _JoyInfoEx(dwSize=ctypes.sizeof(_JoyInfoEx), dwFlags=JOY_RETURNBUTTONS)
        if winmm.joyGetPosEx(joy, ctypes.byref(info)) == 0:
            found.append(joy)

    def buttons() -> int:
        held = 0
        for joy in found:
            info = _JoyInfoEx(dwSize=ctypes.sizeof(_JoyInfoEx), dwFlags=JOY_RETURNBUTTONS)
            if winmm.joyGetPosEx(joy, ctypes.byref(info)) == 0:
                held |= info.dwButtons
        return held

    return buttons
