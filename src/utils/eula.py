"""The End User Licence Agreement (4.1.1).

Qt-free. ``EULA_VERSION`` is the agreement's version: raise it whenever the
text of ``docs/EULA.md`` (or a translation's meaning) changes, so every
install asks again. ``installer.iss`` shows the same English file on its
licence page and writes ``EULA_VERSION`` to the registry when the page is
accepted; ``tests/test_eula.py`` keeps the two numbers the same.
"""

from pathlib import Path

EULA_VERSION = 1
EULA_FILE = "EULA.md"


def needs_acceptance(accepted_version: int) -> bool:
    """True while this install has not accepted the current agreement."""
    return accepted_version < EULA_VERSION


def eula_text(path: Path) -> str:
    """The agreement as stored, without a byte order mark."""
    return path.read_text(encoding="utf-8").lstrip("\ufeff")
