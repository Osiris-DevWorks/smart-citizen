"""Cut the repeated stops out of a contract file that unforge blew up (#663).

unforge follows a list of links to other parts of a record and writes each of
them out in full. A contract whose stops exclude each other
(``LocationCondition_NotLocations``) is then written once for every order the
stops can come in. One contract in Star Citizen 5.0.0,
``CB_ITG_R_FTL_Courier_Nyx_MultiPickupDelivery_Medium`` with eight stops, made
``ftl_careerboard.xml`` 4.9 GB, where the whole cache was 1.2 GB before.
Every generation read it: over a minute, with the window frozen for most of
it, and about 26 GB of memory.

:func:`trim_contracts` empties those lists in a contract file over
``TRIM_OVER_BYTES``, which leaves that one 0.2 MB in about 3 seconds. The
generator takes nothing from them: it reads a contract's properties by their
own path, and every stop a list names is one of those properties too. The
files it generates are the same, byte for byte, with and without the lists.

It runs on what unforge wrote, before the cache is filled (a cache on a
network drive or OneDrive is copied file by file), and again before each
generation, so a cache extracted before this existed is put right without
extracting it again. An unforge that stops at such a list by itself (the fix
in odw-fast-unp4k) leaves nothing to trim.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable, Optional

from src.utils.atomic_io import atomic_writer
from src.utils.win_paths import win_long_path

logger = logging.getLogger(__name__)

# Where the contract generator records are, under the cache's records folder.
CONTRACTS_SUBPATH = Path("contracts") / "contractgenerator"
# The largest other one is 3.2 MB (LIVE 5.0.0), and lxml needs about five
# times a file's size in memory.
TRIM_OVER_BYTES = 64 * 1024 * 1024

_LIST = b"LocationCondition_NotLocations"
_LIST_OPENS = b"<" + _LIST + b">"
_LIST_EMPTY = b"<" + _LIST + b" />"
_PIECE_BYTES = 16 * 1024 * 1024


class _Stopped(Exception):
    """A stop was requested part-way through a file."""


def trim_contracts(records_dir: Path, should_cancel: Optional[Callable[[], bool]] = None) -> int:
    """Trim every contract generator file over ``TRIM_OVER_BYTES`` under
    *records_dir* (the cache's ``foundry/records`` folder, or unforge's).

    Returns how many it trimmed, and never raises. A file it cannot trim
    (not laid out the way unforge writes, still too big without the lists,
    or not writable) keeps its contents, with a WARNING: the generator then
    reads it as before. *should_cancel* is asked while a file is read; a
    stop leaves that file as it was.
    """
    trimmed = 0
    try:
        # One walk of ~130 files, a few milliseconds.
        big = [p for p in Path(win_long_path(records_dir / CONTRACTS_SUBPATH)).rglob("*.xml")
               if p.stat().st_size > TRIM_OVER_BYTES]
    except OSError as e:
        logger.warning(f"Could not look for oversized contract files: {e}")
        return 0
    for path in sorted(big):
        start = time.monotonic()
        try:
            before = path.stat().st_size
            data, lists = _without_excluded_stops(path, should_cancel)
            _refuse_broken_xml(data)
            with atomic_writer(path, "wb") as f:
                f.write(data)
        except _Stopped:
            return trimmed
        except (OSError, ValueError) as e:
            logger.warning(f"Could not trim {path.name}, so generating enhancements will be slow "
                           f"and need a lot of memory: {e}")
            continue
        trimmed += 1
        logger.info(f"Trimmed {path.name} from {before / 1e6:,.0f} MB to {len(data) / 1e6:,.1f} MB "
                    f"in {time.monotonic() - start:.1f} s: {lists} lists of excluded stops emptied")
    return trimmed


def _refuse_broken_xml(data: bytes) -> None:
    """ValueError unless *data* parses: the file then stays as it is."""
    # Imported here: the app loads this module at startup, through pak_extractor.
    from lxml import etree as ET
    try:
        ET.fromstring(data)
    except ET.XMLSyntaxError as e:
        raise ValueError(f"it would not parse any more: {e}") from e


def _without_excluded_stops(path: Path, should_cancel) -> tuple[bytes, int]:
    """*path*'s bytes with each outermost list of excluded stops left empty,
    and how many lists that was.

    Reads the file in pieces and keeps only what stays, so a file of several
    GB takes a few pieces' worth of memory. unforge puts each element on a line of its
    own, indented by its depth, so a list ends at the closing tag with its
    own indent, and every list nested in it goes with it. Raises ValueError
    for a file laid out any other way, or one that stays over
    ``TRIM_OVER_BYTES`` without its lists.
    """
    kept = bytearray()
    lists = 0
    closes = None       # the closing line of the list being skipped
    rest = b""          # read and not settled yet
    with open(path, "rb", buffering=0) as f:
        while True:
            if should_cancel is not None and should_cancel():
                raise _Stopped
            piece = f.read(_PIECE_BYTES)
            rest += piece
            while True:
                if closes is None:
                    at = rest.find(_LIST_OPENS)
                    if at < 0:
                        break
                    indent = rest[rest.rfind(b"\n", 0, at) + 1:at]
                    if indent.strip(b" "):
                        raise ValueError("a list of excluded stops does not start its own line")
                    kept += rest[:at]
                    kept += _LIST_EMPTY
                    lists += 1
                    closes = b"\n" + indent + b"</" + _LIST + b">"
                    rest = rest[at + len(_LIST_OPENS):]
                at = rest.find(closes)
                if at < 0:
                    break
                rest = rest[at + len(closes):]
                closes = None
            if not piece:
                if closes is not None:
                    raise ValueError("a list of excluded stops is never closed")
                kept += rest
                return bytes(kept), lists
            if closes is None:
                # All but the last line, which may hold the start of a list.
                last_line = rest.rfind(b"\n") + 1
                kept += rest[:last_line]
                rest = rest[last_line:]
            else:
                rest = rest[-len(closes):]
            if len(kept) + len(rest) > TRIM_OVER_BYTES:
                raise ValueError("it is no smaller without its lists of excluded stops")
