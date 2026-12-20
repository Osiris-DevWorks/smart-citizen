"""The game's tag tree, read straight out of Game2.dcb.

A mission spawns its ships by tags (a faction, a difficulty class, a ship
model), and each ship entity lists the tags it carries. Matching the two
names the ships a mission can spawn, but a spawn option often asks for a
parent tag (``AI/Faction``) while a ship carries its child
(``AI/Faction/Criminal``), and nothing in the XML unforge writes says which
tag is under which: the tags are not records of their own, only struct
instances the TagDatabase record points at, so unforge writes the
TagDatabase's list of ids and nothing else. The names are needed too: a
spawn option that matches no ship is shown by its tags' names.

So this reads them from the database file unforge converts, during the
DataForge extraction while Game2.dcb is still in the working folder, and
``pak_extractor`` saves the result beside the cache as
``DATAFORGE_TAGS_FILE``: ``{"version": 1, "tags": {guid: [name, parent]}}``,
the parent ``None`` for a root tag. A database this cannot read (a new
format after a game patch) saves the file with no tags and the error, so the
cache still reads as complete and the generator falls back to spawn counts.

dcb_file holds the format and where everything is in it.

Stdlib only and Qt-free. Locked by ``tests/test_dcb_tags.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.utils.dcb_file import (
    DCB_READ_ERRORS,
    REFERENCE,
    STRING,
    DcbFile,
    DcbFormatError,
    mapped,
)

TAG_DATABASE_VERSION = 1


def read_tag_tree(data) -> dict[str, tuple[str, str | None]]:
    """Every tag under the TagDatabase record: ``{guid: (name, parent guid)}``.

    *data* is the whole database as bytes or a memory map. Raises
    DcbFormatError when it is not laid out as expected.
    """
    db = DcbFile(data)
    tag_struct = db.struct("Tag")
    database_struct = db.struct("TagDatabase")
    if tag_struct is None or database_struct is None:
        raise DcbFormatError("no Tag or TagDatabase struct")
    tag_fields = db.fields(tag_struct)
    try:
        tag_name = tag_fields["tagName"]
        children = tag_fields["children"]
        roots = db.fields(database_struct)["tags"]
    except KeyError as e:
        raise DcbFormatError(f"Tag or TagDatabase has no {e} field") from None
    if (
        tag_name.type != STRING
        or (children.type, children.is_array) != (REFERENCE, True)
        or (roots.type, roots.is_array) != (REFERENCE, True)
    ):
        raise DcbFormatError("Tag or TagDatabase fields have unexpected types")

    database = next((r for r in db.records() if r.struct == database_struct), None)
    if database is None:
        raise DcbFormatError("no TagDatabase record")

    tags: dict[str, tuple[str, str | None]] = {}
    at = db.instance(database_struct, database.instance)
    stack = [(index, guid, None) for index, guid in reversed(db.references(at, roots))]
    while stack:
        index, guid, parent = stack.pop()
        if guid in tags:
            continue
        at = db.instance(tag_struct, index)
        tags[guid] = (db.value(at, tag_name), parent)
        stack.extend(
            (ci, cg, guid) for ci, cg in reversed(db.references(at, children))
        )
    if not tags:
        raise DcbFormatError("the TagDatabase holds no tags")
    return tags


def write_tag_database(dcb_path: Path, out_path: Path, write_text) -> str | None:
    """Read *dcb_path*'s tag tree and save it at *out_path* through
    *write_text* (``atomic_io.atomic_write_text``). A database this cannot
    read saves no tags, with the error, and returns the error's text; a
    good read returns None. An OSError writing *out_path* is raised.
    """
    error = None
    try:
        with mapped(dcb_path) as data:
            tags = read_tag_tree(data)
    except DCB_READ_ERRORS as e:
        tags = {}
        error = f"{type(e).__name__}: {e}"
    payload: dict = {
        "version": TAG_DATABASE_VERSION,
        "tags": {g: [name, parent] for g, (name, parent) in sorted(tags.items())},
    }
    if error:
        payload["error"] = error
    write_text(out_path, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return error


def load_tag_database(path: Path) -> dict[str, tuple[str, str | None]]:
    """The tags a ``write_tag_database`` file holds; ``{}`` when it is
    missing, unreadable, of another version or saved without tags."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or payload.get("version") != TAG_DATABASE_VERSION:
        return {}
    tags = payload.get("tags")
    if not isinstance(tags, dict):
        return {}
    out = {}
    for guid, entry in tags.items():
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str):
            out[guid] = (entry[0], entry[1] if isinstance(entry[1], str) else None)
    return out


def tag_paths(tags: dict[str, tuple[str, str | None]]) -> dict[str, str]:
    """Each tag's full path, its ancestors' names joined with ``/``
    (``AI/Faction/Criminal``)."""
    out: dict[str, str] = {}
    for guid in tags:
        names = []
        seen = set()
        g: str | None = guid
        while g is not None and g in tags and g not in seen:
            seen.add(g)
            names.append(tags[g][0])
            g = tags[g][1]
        out[guid] = "/".join(reversed(names))
    return out


def with_ancestors(guids, tags: dict[str, tuple[str, str | None]]) -> frozenset[str]:
    """*guids* and every tag above each of them."""
    out = set()
    for guid in guids:
        g: str | None = guid
        while g is not None and g not in out:
            out.add(g)
            g = tags[g][1] if g in tags else None
    return frozenset(out)
