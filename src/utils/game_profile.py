"""What Star Citizen saved in its own profile file, Qt-free and read only.

The game keeps its options in ``attributes.xml`` under each channel folder. The
app reads two of them: the telemetry passphrase (``sc_telemetry``) and the
window mode, because the overlay can only show over a game in Borderless.
"""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Optional

# The game's profile, under the channel folder (LIVE, PTU, ...).
PROFILE_ATTRIBUTES = Path("USER", "Client", "0", "Profiles", "default", "attributes.xml")
WINDOW_MODE_ATTRIBUTE = "WindowMode"
# What the game saves for Borderless (read on LIVE 4.10 and the 5.0 PTU with the
# game's Window Mode option on Borderless).
BORDERLESS = "1"


def read_profile_attribute(channel_dir, name: str) -> Optional[str]:
    """The value saved for *name* in a channel's profile, or None when there is
    none or the file cannot be read."""
    try:
        text = (Path(channel_dir) / PROFILE_ATTRIBUTES).read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = re.search(r'<Attr\s+name="' + re.escape(name) + r'"\s+value="([^"]*)"',
                      text, re.IGNORECASE)
    return (html.unescape(match.group(1)).strip() or None) if match else None


def is_borderless(channel_dir) -> Optional[bool]:
    """Whether the game's saved window mode is Borderless, None when it is not
    known (the game never ran there, or a file without it)."""
    mode = read_profile_attribute(channel_dir, WINDOW_MODE_ATTRIBUTE)
    return None if mode is None else mode == BORDERLESS
