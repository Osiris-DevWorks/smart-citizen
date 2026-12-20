"""Validate a written global.ini against the stock base.ini.

Extracted from MainWindow._validate_applied_file so this logic can be
tested independently of Qt.
"""

import logging
from pathlib import Path

from src.parser.ini_parser import parse_ini_file

logger = logging.getLogger(__name__)

# Data.p4k's own extracted global.ini ships with this UTF-8 BOM, and Star
# Citizen's own loc-string loader appears to need it to reliably detect the
# file's encoding — without it, the game can fail to resolve ANY key (every
# string shows its raw @KeyName placeholder) rather than degrading per-key
# (#261). merge_ini_files writes with utf-8-sig specifically to include this,
# but our OWN readers (parse_ini_file/read_ini_text) are utf-8-sig-aware and
# silently accept a file with the BOM stripped — so the key-presence check
# below would report a BOM-less file as fully valid even though the game
# can't parse it. This is a second, independent line of defense: if the BOM
# is ever dropped again (a future refactor, a hand-edited file, an external
# tool overwriting the output), this check fails loudly and the caller rolls
# back to the last known-good backup instead of leaving a file installed
# that Python can read fine but the game engine cannot.
_UTF8_BOM = b"\xef\xbb\xbf"


def validate_applied_file(
    written_path: Path,
    cache_dir: Path,
    stock_keys: set[str] | None = None,
    added_keys: set[str] | None = None,
) -> str:
    """Validate the written global.ini against the stock base.ini.

    Checks (1) that the file starts with a UTF-8 BOM — required by the
    game's own loc-string loader, see ``_UTF8_BOM`` above — and (2) that
    the written file has exactly the keys it should: every key in base.ini
    and the New strings Apply added on purpose (*added_keys*). Values are
    allowed to differ. Any other extra key is reported, since nothing meant
    to write it.

    Args:
        written_path: Path to the global.ini just written to the game directory.
        cache_dir: Path to the application cache directory (used to locate
            base.ini when stock_keys is not provided).
        stock_keys: Optional pre-parsed set of base.ini keys. If provided,
            skips a redundant parse — callers that already have base.ini in
            memory should pass it here. The written-file parse always runs as
            independent verification.
        added_keys: The keys Apply added that base.ini lacks, if any.

    Returns:
        Empty string if validation passed, or a human-readable warning message
        describing the problem (missing BOM, and/or missing or unexpected keys).
    """
    try:
        with open(written_path, "rb") as f:
            has_bom = f.read(3) == _UTF8_BOM
    except OSError as e:
        logger.warning(f"Validation error reading written file for BOM check: {e}")
        return ""

    # The BOM check stands on its own — it must still fire even when the
    # key-presence comparison below can't run at all (base.ini missing from
    # cache, unreadable, or the written file itself fails to parse). Without
    # this, a missing base.ini silently swallowed a BOM-less written file as
    # "validation skipped" instead of reporting the one problem we *could*
    # still detect.
    bom_warning = (
        "The written file is missing its UTF-8 BOM. Star Citizen's own "
        "localization loader needs this to detect the file's encoding — "
        "without it the game can fail to resolve every string (shown as "
        "raw @KeyName placeholders instead of text) rather than just the "
        "ones that changed."
    ) if not has_bom else ""

    if stock_keys is None:
        stock_path = cache_dir / "base.ini"
        if not stock_path.exists():
            logger.warning("Validation skipped: base.ini not found in cache")
            return bom_warning
        try:
            stock_keys = set(parse_ini_file(stock_path).keys())
        except Exception as e:
            logger.warning(f"Validation error reading stock base.ini: {e}")
            return bom_warning

    try:
        written_keys = set(parse_ini_file(written_path).keys())
    except Exception as e:
        logger.warning(f"Validation error reading written file: {e}")
        return bom_warning

    added_keys = added_keys or set()
    missing = (stock_keys | added_keys) - written_keys
    extra = written_keys - stock_keys - added_keys

    logger.info(
        f"Validation: stock={len(stock_keys)} keys, added={len(added_keys)}, "
        f"written={len(written_keys)} keys, "
        f"missing={len(missing)}, extra={len(extra)}, has_bom={has_bom}"
    )

    if has_bom and not missing and not extra:
        return ""

    lines = []

    if bom_warning:
        lines.append(bom_warning)

    if missing:
        sample = sorted(missing)[:20]
        lines += [f"{len(missing)} key(s) from base.ini are missing from the written file:"]
        lines += [f"  {k}" for k in sample]
        if len(missing) > 20:
            lines.append(f"  ... and {len(missing) - 20} more")

    if extra:
        if lines:
            lines.append("")
        sample = sorted(extra)[:20]
        lines += [f"{len(extra)} unexpected key(s) in written file (not in base.ini):"]
        lines += [f"  {k}" for k in sample]
        if len(extra) > 20:
            lines.append(f"  ... and {len(extra) - 20} more")

    lines += ["", "The previous file has been restored. Check your source configuration."]
    return "\n".join(lines)
