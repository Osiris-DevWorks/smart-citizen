"""Builds small Game2.dcb databases in memory, laid out as src/utils/dcb_file.py
reads them. A helper module, not a test file."""
from __future__ import annotations

import struct
import uuid

from src.utils.dcb_file import (
    CLASS,
    ENUM,
    INT32,
    LOCALE,
    REFERENCE,
    STRING,
    STRONG_POINTER,
)

NULL_GUID = "00000000-0000-0000-0000-000000000000"
NULL_POINTER = (None, 0xFFFF)


def raw_guid(text: str) -> bytes:
    """A GUID as DataForge stores it, the inverse of dcb_file.guid_text."""
    b = uuid.UUID(text).bytes
    return b[7::-1] + b[15:7:-1]


class DcbBuilder:
    """``struct`` describes a struct, ``add`` makes an instance of one and
    returns its number, ``record`` names an instance, ``build`` gives the
    bytes."""

    def __init__(self) -> None:
        self._blob = bytearray(b"\0")
        self._text = bytearray(b"\0")
        self._structs: dict[str, dict] = {}
        self._instances: dict[str, list[bytes]] = {}
        self._records: list[tuple] = []
        self._pointers: list[bytes] = []
        self._references: list[bytes] = []

    @staticmethod
    def _put(table: bytearray, text: str) -> int:
        at = len(table)
        table.extend(text.encode("utf-8") + b"\0")
        return at

    def struct(self, name: str, *fields: tuple, parent: str | None = None) -> None:
        """*fields* are ``(name, type)``, ``(name, type, True)`` for a list,
        or ``(name, CLASS, struct name)`` for a struct kept inline."""
        self._structs[name] = {
            "name": self._put(self._blob, name), "parent": parent,
            "fields": [(self._put(self._blob, f[0]), *f) for f in fields]}
        self._instances[name] = []

    def _all_fields(self, name: str) -> list[tuple]:
        parent = self._structs[name]["parent"]
        return (self._all_fields(parent) if parent else []) + self._structs[name]["fields"]

    def _index(self, name: str | None) -> int:
        return 0xFFFFFFFF if name is None else list(self._structs).index(name)

    def _bytes(self, struct_name: str, values: dict) -> bytes:
        out = b""
        for _, name, data_type, *more in self._all_fields(struct_name):
            value = values.get(name)
            if more and more[0] is True:
                array, packed = (
                    (self._pointers, [struct.pack("<IHH", self._index(s), i, 0)
                                      for s, i in value or ()])
                    if data_type == STRONG_POINTER else
                    (self._references, [struct.pack("<I16s", i, raw_guid(g))
                                        for i, g in value or ()]))
                out += struct.pack("<II", len(packed), len(array))
                array.extend(packed)
            elif data_type == CLASS:
                out += self._bytes(more[0], value or {})
            elif data_type == INT32:
                out += struct.pack("<i", value or 0)
            elif data_type in (STRING, LOCALE, ENUM):
                out += struct.pack("<I", self._put(self._text, value or ""))
            elif data_type == REFERENCE:
                out += struct.pack("<I16s", 0, raw_guid(value or NULL_GUID))
            else:
                raise AssertionError(f"no building for data type {data_type:#x}")
        return out

    def add(self, struct_name: str, **values) -> int:
        self._instances[struct_name].append(self._bytes(struct_name, values))
        return len(self._instances[struct_name]) - 1

    def record(self, name: str, file: str, struct_name: str, instance: int, guid: str) -> None:
        self._records.append((self._put(self._blob, name), self._put(self._text, file),
                              self._index(struct_name), raw_guid(guid), instance))

    def build(self, record_size: int = 36) -> bytes:
        structs, props = b"", b""
        count = 0
        for s in self._structs.values():
            structs += struct.pack("<IIHHI", s["name"], self._index(s["parent"]),
                                   len(s["fields"]), count, 0)
            count += len(s["fields"])
            for at, _, data_type, *more in s["fields"]:
                is_list = bool(more) and more[0] is True
                inner = self._index(more[0]) if data_type == CLASS else 0
                props += struct.pack("<IHHHH", at, inner, data_type, int(is_list), 0)
        maps = b"".join(struct.pack("<II", len(made), self._index(name))
                        for name, made in self._instances.items())
        records = b"".join(
            struct.pack("<II", name, file) + b"\0" * (record_size - 32)
            + struct.pack("<I16sHH", s, guid, instance, 0)
            for name, file, s, guid, instance in self._records)
        counts = [0] * 26
        counts[0:5] = len(self._structs), count, 0, len(self._instances), len(self._records)
        counts[20], counts[22] = len(self._pointers), len(self._references)
        counts[24], counts[25] = len(self._text), len(self._blob)
        return b"".join([
            struct.pack("<ii4H26I", 0, 8 if record_size == 36 else 7, 0, 0, 0, 0, *counts),
            structs, props, maps, records, *self._pointers, *self._references,
            bytes(self._text), bytes(self._blob),
            *(one for made in self._instances.values() for one in made)])


def item_database() -> DcbBuilder:
    """A builder with the structs dcb_items reads, as Star Citizen 5.0.0 has
    them (a few fields left out, each in its place among others)."""
    db = DcbBuilder()
    db.struct("SEntityComponentParams")
    db.struct("SCItemLocalization", ("Name", LOCALE), ("ShortName", LOCALE),
              ("Description", LOCALE))
    db.struct("SItemDefinition", ("Type", ENUM), ("SubType", ENUM), ("Size", INT32),
              ("Grade", INT32), ("Manufacturer", REFERENCE), ("Tags", STRING),
              ("Localization", CLASS, "SCItemLocalization"))
    db.struct("SAttachableComponentParams", ("attachToTileItemPort", ENUM),
              ("AttachDef", CLASS, "SItemDefinition"), parent="SEntityComponentParams")
    db.struct("SAmmoContainerComponentParams", ("ammoParamsRecord", REFERENCE),
              ("initialAmmoCount", INT32), ("maxAmmoCount", INT32),
              parent="SEntityComponentParams")
    db.struct("SEntityComponentMiningLaserParams", ("throttle", INT32),
              parent="SEntityComponentParams")
    db.struct("SGeometryResourceParams", ("Path", STRING), parent="SEntityComponentParams")
    db.struct("EntityClassDefinition", ("Category", STRING), ("Invisible", INT32),
              ("Components", STRONG_POINTER, True))
    db.struct("VehicleLandingGearSystem", ("Name", STRING))
    return db


def add_item(db: DcbBuilder, file: str, name: str, guid: str, *components: tuple) -> None:
    """An item record at ``entities/scitem/`` *file*, its components as
    ``(struct, values)``."""
    made = [c if c == NULL_POINTER else (c[0], db.add(c[0], **c[1])) for c in components]
    db.record(f"EntityClassDefinition.{name}", f"libs/foundry/records/entities/scitem/{file}",
              "EntityClassDefinition", db.add("EntityClassDefinition", Components=made), guid)


def attachable(name: str = "", description: str = "", **attach_def) -> tuple:
    return "SAttachableComponentParams", {"AttachDef": {
        **attach_def, "Localization": {"Name": name, "ShortName": "@LOC_EMPTY",
                                       "Description": description}}}
