"""The game's item records, read straight out of Game2.dcb (#663).

The generator takes a few values from every record under ``entities/scitem``
(25,846 in Star Citizen 5.0.0): its id, its name and description keys, what
it attaches as, and a magazine's ammo. It took them from the XML unforge
wrote for each. Only the folders in ``pak_extractor.DATAFORGE_ITEM_FOLDERS``
are read for anything else, so 21,000 files, 850 MB of the 1.3 GB cache, were
written, checked by the antivirus and parsed for those values alone.

So this reads them from the database file unforge converts, in about a third
of a second, while Game2.dcb is still in the DataForge extraction's working
folder and before unforge runs. ``pak_extractor`` then has unforge leave the
other items out and saves these beside the cache as ``DATAFORGE_ITEMS_FILE``.
A database this cannot read (a new format after a game patch) costs only
time: unforge writes every item, and the generator reads their files.

Each item is kept as the XML unforge would have written, cut down to those
values, so the generator's own reading works on it as on a whole file:
``{"version": 1, "items": {path under foundry/records: XML}}``, the items that
hold none of the values left out. It is what the game shipped. An item a
DataForge patch changes has to be read from its file, so a patch can only
change an item in one of those folders (``tests/test_pak_extraction.py``).

To take another value from the items, add it to :func:`read_items` and raise
``ITEM_DATABASE_VERSION``: caches with the old list are then extracted again.

Qt-free. Locked by ``tests/test_dcb_items.py``.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from xml.sax.saxutils import quoteattr

from src.utils.dcb_file import (
    CLASS,
    ENUM,
    INT32,
    LOCALE,
    REFERENCE,
    STRONG_POINTER,
    DcbFile,
    DcbFormatError,
    Field,
    guid_text,
)
from src.utils.i18n import tr

logger = logging.getLogger(__name__)

ITEM_DATABASE_VERSION = 1
# Where the items are under foundry/records, and those records in the database.
ITEMS_SUBPATH = "entities/scitem"
_RECORDS = "libs/foundry/records/"
# An item's internal name, and the key of its name unless that is a placeholder.
_NAME_KEY_RE = re.compile(r'<\w+\.(\S+) .*?<Localization Name="@(?!LOC_)([^"]+)"')


def read_items(data) -> dict[str, str]:
    """Every item record: its file under ``foundry/records``, in lower case,
    to its XML with the values the generator takes, or "" when it holds none
    of them. The last record of those that share a file, as unforge has it.

    *data* is the whole database as bytes or a memory map. Raises
    DcbFormatError when it is not laid out as expected.
    """
    db = DcbFile(data)

    def fields(struct_name: str, **wanted: int) -> tuple[int, dict[str, Field]]:
        """The struct and its fields, which have to be of the *wanted* types."""
        index = db.struct(struct_name)
        if index is None:
            raise DcbFormatError(f"no {struct_name} struct")
        return index, checked(index, struct_name, wanted)

    def checked(index: int, struct_name: str, wanted: dict[str, int]) -> dict[str, Field]:
        found = db.fields(index)
        for name, data_type in wanted.items():
            # An item's components are the one list read here.
            if name not in found or (found[name].type, found[name].is_array) != (
                    data_type, name == "Components"):
                raise DcbFormatError(f"{struct_name} has no {name} of type {data_type:#x}")
        return {name: found[name] for name in wanted}

    entity, entity_fields = fields("EntityClassDefinition", Components=STRONG_POINTER)
    attachable, attachable_fields = fields("SAttachableComponentParams", AttachDef=CLASS)
    magazine, magazine_fields = fields(
        "SAmmoContainerComponentParams", ammoParamsRecord=REFERENCE, maxAmmoCount=INT32)
    mining_laser = db.struct("SEntityComponentMiningLaserParams")
    attach_at = attachable_fields["AttachDef"]
    attach_fields = checked(attach_at.struct, "AttachDef", dict(
        Type=ENUM, SubType=ENUM, Size=INT32, Grade=INT32, Localization=CLASS))
    localization_at = attach_fields.pop("Localization")
    localization_fields = checked(localization_at.struct, "Localization",
                                  dict(Name=LOCALE, Description=LOCALE))

    def tag(name: str, at: int, its_fields: dict[str, Field], inside: str = "") -> str:
        start = name + "".join(
            f" {field_name}={quoteattr(db.value(at, field))}"
            for field_name, field in its_fields.items())
        return f"<{start}>{inside}</{name}>" if inside else f"<{start}/>"

    def component(struct_index: int, instance: int) -> str:
        if struct_index == attachable:
            at = db.instance(attachable, instance) + attach_at.at
            return tag("SAttachableComponentParams", 0, {}, tag(
                "AttachDef", at, attach_fields,
                tag("Localization", at + localization_at.at, localization_fields)))
        if struct_index == magazine:
            return tag("SAmmoContainerComponentParams", db.instance(magazine, instance),
                       magazine_fields)
        if struct_index == mining_laser:
            return "<SEntityComponentMiningLaserParams/>"
        return ""

    items: dict[str, str] = {}
    inside_items = f"{_RECORDS}{ITEMS_SUBPATH}/"
    for record in db.records():
        path = db.text(record.file).lower()
        if not path.startswith(inside_items):
            continue
        values = ""
        if record.struct == entity:
            at = db.instance(entity, record.instance)
            values = "".join(component(*pointer)
                             for pointer in db.pointers(at, entity_fields["Components"]))
        if values:
            name = db.name(record.name)
            values = f"<{name} __ref={quoteattr(guid_text(record.guid))}>{values}</{name}>"
        items[path[len(_RECORDS):]] = values
    if not items:
        raise DcbFormatError("no item records")
    return items


def dump_items(items: dict[str, str]) -> str:
    """The text of a ``DATAFORGE_ITEMS_FILE`` holding *items*."""
    return json.dumps(
        {"version": ITEM_DATABASE_VERSION,
         "items": {path: xml for path, xml in sorted(items.items()) if xml}},
        ensure_ascii=False, separators=(",", ":"))


def load_items(path: Path) -> dict[str, str] | None:
    """The items a :func:`dump_items` file holds, or None without one: the
    cache then has a file for every item. Raises ValueError for one that is
    damaged or of another version, since the files are not there to read.
    Such a cache is not fresh (pak_extractor's DATAFORGE_KEEP_STAMP), so
    Generate Enhancements extracts it again, as the error's text says."""
    try:
        payload = json.loads(Path(path).read_bytes())
        if payload["version"] == ITEM_DATABASE_VERSION:
            return dict(payload["items"])
        problem = f"version {payload['version']}"
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError) as e:
        problem = f"{type(e).__name__}: {e}"
    logger.warning(f"Could not read the items in {path}: {problem}")
    raise ValueError(tr("enhancements.forge_status_outdated"))


def item_name_keys(path: Path) -> dict[str, str]:
    """Each item's internal name, in lower case, to the key of the name players
    see among the game's texts. Empty without a list at *path* to read."""
    try:
        items = load_items(path) or {}
    except (OSError, ValueError):
        return {}
    return {found[1].lower(): found[2]
            for found in map(_NAME_KEY_RE.match, items.values()) if found}
