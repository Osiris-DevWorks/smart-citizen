"""The interdiction warning on the game's screen (5.0.0, Safe Citizen), without Qt.

Telemetry has no interdiction field, so Safe Citizen reads the warning off
the screen: the player puts a box round the place it shows
(``src/gui/interdiction_watch.py``, the Safe Citizen tab's Warning area), and
Windows' own text reader (``src/utils/windows_ocr.py``) reads the box. The
mining scan number has its own digit reader, which knows digits only.

The game's own words are in its global.ini (``WARNING_KEYS``): in 5.0.0 the
warning reads "WARNING: QUANTUM INTERDICTION ALERT", in orange, top centre,
just above the green READY bar. A player whose game is in another language
sees that language's words, read from its base.ini (``warning_texts``).

``find_warning`` matches what the reader saw against those words, forgiving
the odd misread letter: the HUD's letters are small and fringed.
"""
from __future__ import annotations

import logging
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable, Optional

from src.utils.sco_scan_area import ScanArea

logger = logging.getLogger(__name__)

# The game's warning texts by loc key, in English. The first is the one 5.0.0
# shows (seen in game); the others are the quantum drive's own interdiction
# labels, which can show beside it.
WARNING_KEYS = {
    "dfm_ui_QuantumInterdictionAlert": "WARNING: Quantum Interdiction Alert",
    "hud_qt_interdiction": "QT SYSTEM JAMMED",
    "item_qt_status_interdiction": "IN INTERDICTION FIELD",
    "item_qt_Interdicted": "INTERDICTED",
}

# Where the warning usually sits, as fractions of the screen Star Citizen is
# on (x, y, w, h): top centre, round the warning and the READY bar under it
# (measured on a 1080p frame, where the text spans 0.43 to 0.57 across and
# sits at 0.31 down). The box is padded for head movement.
WARNING_REGION = (0.38, 0.26, 0.24, 0.10)
DEFAULT_WARNING_AREA = ScanArea(*WARNING_REGION)

# How alike a line the reader saw and a warning must be, 0 to 1 (a misread
# letter in "QUANTUM INTERDICTION ALERT" still scores about 0.95).
MATCH_AT = 0.82
# A warning this short is matched only whole: a near miss on a short word is
# too likely to be another word ("INTERDICTION" is one letter pair off
# "INTERDICTED").
SHORT = 12


def normalized(text: str) -> str:
    """*text* in capitals with only its letters and digits, so spacing, a
    colon or a fringe read as a dot do not count."""
    text = unicodedata.normalize("NFKC", text).upper()
    return "".join(ch for ch in text if ch.isalnum())


def warning_texts(base_ini_paths: Iterable[Path]) -> list[str]:
    """The warnings to look for: the English ones, and each one's text in
    the base.ini files at *base_ini_paths* (the game's language), normalized
    and without repeats. A file that cannot be read adds nothing."""
    texts = list(WARNING_KEYS.values())
    wanted = {f"{key}=": key for key in WARNING_KEYS}
    wanted.update({f"{key},P=": key for key in WARNING_KEYS})
    for path in base_ini_paths:
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as lines:
                for line in lines:
                    head, sep, value = line.partition("=")
                    if sep and f"{head}=" in wanted:
                        texts.append(value.strip())
        except OSError:
            logger.debug("Safe Citizen: could not read %s", path, exc_info=True)
    seen, out = set(), []
    for text in texts:
        flat = normalized(text)
        if flat and flat not in seen:
            seen.add(flat)
            out.append(flat)
    return out


def likeness(line: str, warning: str) -> float:
    """How alike *line* (normalized) and *warning* are, 0 to 1, *warning*
    matched against the stretch of *line* that suits it best: the reader
    can run the warning together with text beside it."""
    if not line or not warning:
        return 0.0
    if warning in line:
        return 1.0
    if len(warning) <= SHORT:
        return 0.0
    if len(line) <= len(warning):
        return SequenceMatcher(None, line, warning).ratio()
    return max(SequenceMatcher(None, line[i:i + len(warning)], warning).ratio()
               for i in range(len(line) - len(warning) + 1))


def find_warning(lines: Iterable[str], warnings: Iterable[str]) -> Optional[str]:
    """The first of *warnings* (``warning_texts``) one of *lines* (what the
    reader saw, one string a line) shows, None for none."""
    warnings = list(warnings)
    flat = [normalized(line) for line in lines]
    # The reader sometimes splits one line in two: try each pair joined too.
    flat += [a + b for a, b in zip(flat, flat[1:])]
    for warning in warnings:
        if any(likeness(line, warning) >= MATCH_AT for line in flat):
            return warning
    return None
