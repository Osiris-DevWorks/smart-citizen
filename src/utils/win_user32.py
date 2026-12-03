"""A private, typed copy of Windows' user32, shared by the overlay modules.

Each module that calls user32 (``game_screen``, ``global_hotkey``,
``sco_overlay``, ``sco_telemetry``) types the functions it uses on a copy of
its own, so its argument types never change another module's calls (two of
them type ``GetMonitorInfoW`` with different structures). This is the one
place that copy is made.
"""
from __future__ import annotations

import ctypes
from typing import Mapping, Sequence, Tuple


def private_user32(prototypes: Mapping[str, Tuple[Sequence, object]]):
    """A new copy of user32 with each named function's ``(argtypes, restype)``
    set. Windows only: the caller checks the platform first."""
    dll = ctypes.WinDLL("user32", use_last_error=True)
    for name, (argtypes, restype) in prototypes.items():
        function = getattr(dll, name)
        function.argtypes = list(argtypes)
        function.restype = restype
    return dll
