"""Version reader utility.

``VERSION.TXT`` holds ``X.Y.Z``. A release-candidate build (release.yml run
with "Release candidate" ticked) writes ``X.Y.Z-rcN`` into it on the build
machine only, so the installer, the zip, the window title and About show
the RC number. Anything that keys on the release itself (the bundled release
notes, What's New, the tour) uses :func:`base_version`, so every RC of a
release and the final build count as one release.
"""
import re
import sys
from pathlib import Path
from typing import Optional

_RC_SUFFIX_RE = re.compile(r"-rc(\d+)$", re.IGNORECASE)


def get_version() -> str:
    """Read version from VERSION.TXT file.

    Returns:
        Version string (e.g., "4.0.0", or "4.0.0-rc2" in a release-candidate
        build), or "0.1.0" if file not found
    """
    # When running from a PyInstaller bundle, data files land in sys._MEIPASS
    if getattr(sys, 'frozen', False):
        base_path = Path(sys._MEIPASS)
    else:
        base_path = Path(__file__).parent.parent.parent

    version_file = base_path / 'VERSION.TXT'
    if version_file.exists():
        try:
            return version_file.read_text(encoding='utf-8').strip()
        except Exception:
            pass

    return '0.1.0'


def base_version(version: str) -> str:
    """*version* without a release-candidate suffix ("4.0.0-rc2" -> "4.0.0")."""
    return _RC_SUFFIX_RE.sub("", (version or "").strip())


def release_candidate(version: str) -> Optional[int]:
    """The RC number in *version* ("4.0.0-rc2" -> 2), or None for a release."""
    match = _RC_SUFFIX_RE.search((version or "").strip())
    return int(match.group(1)) if match else None


def get_base_version() -> str:
    """The running build's release version, without any RC suffix."""
    return base_version(get_version())
