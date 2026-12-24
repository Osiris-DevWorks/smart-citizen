"""Release notes bundled with the build, for the What's New dialog.

The build bundles ``docs/{VERSION}-RELEASE-NOTES.md`` (the same file the
release workflow publishes as the GitHub release body), so the dialog works
offline and shows exactly what shipped.
"""

import re
from html import escape
from pathlib import Path
from typing import Optional

from src.utils.resource_path import get_resource_path
from src.utils.version import base_version


# The notes' pictures, as the GitHub release shows them: from main, where
# they land with the release. They live under assets/screenshots/{version}/,
# which the build bundles with the rest of assets, and the dialog reads the
# bundled copies instead.
NOTES_IMAGE_BASE = "https://raw.githubusercontent.com/Osiris-DevWorks/smart-citizen/main/"
_NOTES_IMAGE = re.compile(r"!\[([^\]]*)\]\(" + re.escape(NOTES_IMAGE_BASE) + r"([^)\s]+)\)")


# How big a picture is drawn in the dialog: at most this wide, and a tall
# one (a drawer tab) no taller than PICTURE_MAX_HEIGHT.
PICTURE_MAX_WIDTH = 480
PICTURE_MAX_HEIGHT = 400


def picture_width(path: Path) -> int:
    """The width to draw the PNG at *path* at, from its header."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        width, height = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    except OSError:
        return PICTURE_MAX_WIDTH
    if head[:8] != b"\x89PNG\r\n\x1a\n" or not width or not height:
        return PICTURE_MAX_WIDTH
    return max(1, min(PICTURE_MAX_WIDTH, width, round(width * PICTURE_MAX_HEIGHT / height)))


def local_images(notes: str) -> str:
    """*notes* with each picture from ``NOTES_IMAGE_BASE`` drawn from its
    bundled copy, sized for the dialog, and a picture that has none left
    out, so the dialog never reaches the network."""

    def _local(match: re.Match) -> str:
        path = Path(get_resource_path(match.group(2)))
        if not path.is_file():
            return ""
        src, alt = escape(path.as_uri(), quote=True), escape(match.group(1), quote=True)
        return f'<img src="{src}" alt="{alt}" width="{picture_width(path)}">'

    return _NOTES_IMAGE.sub(_local, notes)


def split_banner(notes: str) -> "tuple[Optional[Path], str]":
    """The bundled copy of the picture *notes* open with (the release's
    banner) and the notes without it, or ``None`` and *notes* unchanged
    when they open with no bundled picture."""
    first, _, rest = notes.lstrip().partition("\n")
    match = _NOTES_IMAGE.fullmatch(first.strip())
    if not match:
        return None, notes
    path = Path(get_resource_path(match.group(2)))
    if not path.is_file():
        return None, notes
    return path, rest.lstrip()


def release_notes_path(version: str) -> Path:
    """Where the notes for *version* live, in the bundle or the repo.

    A release candidate ("4.0.0-rc2") reads its release's notes.
    """
    return Path(get_resource_path(f"docs/{base_version(version)}-RELEASE-NOTES.md"))


def bundled_release_notes(version: str) -> str:
    """The notes for *version*, from their first ``## `` heading on.

    What comes before that heading (the title, the download links and the
    note on getting past Windows' installer checks) is for someone who has
    not installed yet, so it is left out, except a picture just above that
    heading (a banner), which is kept. Notes with no ``## `` heading are
    returned whole. Returns ``""`` when no notes are bundled or they cannot
    be read.
    """
    try:
        text = release_notes_path(version).read_text(encoding="utf-8-sig")
    except OSError:
        return ""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("## "):
            start = i
            # A picture just above that heading (a banner) is kept.
            above = [j for j in range(i) if lines[j].strip()]
            if above and lines[above[-1]].lstrip().startswith("!["):
                start = above[-1]
            return "\n".join(lines[start:]).strip()
    return text.strip()
