"""The ship top views the overlay's Ship tab draws inside its shield ring.

``assets/ship_tops/`` holds one WebP a ship, named by the vehicle class name
the game's telemetry sends, lower case (``drak_cutlass_black.webp``), made by
``scripts/build_ship_top_views.py`` from Battlestations' renders (courtesy of
Starjump Fleetviewer, credited on the Legal tab).

The telemetry can name a ship with more after its class (a variant or an
entity number), so a name with no picture of its own takes the picture of
the longest class name it starts with, down to maker and model.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

from src.utils.resource_path import get_resource_path

SHIP_TOPS_DIR = "assets/ship_tops"
SHIP_TOP_SUFFIX = ".webp"
# A class name is cut back no shorter than maker and model (AEGS_Gladius).
SHORTEST_CLASS_PARTS = 2


def top_view_name(class_name: str, names: Iterable[str]) -> str:
    """The picture's name (no suffix) for *class_name* among *names*, or ""."""
    known = set(names)
    parts = (class_name or "").strip().lower().split("_")
    while len(parts) >= SHORTEST_CLASS_PARTS:
        name = "_".join(parts)
        if name in known:
            return name
        parts.pop()
    return ""


@lru_cache(maxsize=1)
def _bundled_names() -> frozenset:
    folder = Path(get_resource_path(SHIP_TOPS_DIR))
    try:
        return frozenset(path.stem for path in folder.glob(f"*{SHIP_TOP_SUFFIX}"))
    except OSError:
        return frozenset()


def top_view_path(class_name: str) -> Optional[Path]:
    """The bundled top view for the ship *class_name* names, or None."""
    name = top_view_name(class_name, _bundled_names())
    if not name:
        return None
    return Path(get_resource_path(SHIP_TOPS_DIR)) / f"{name}{SHIP_TOP_SUFFIX}"
