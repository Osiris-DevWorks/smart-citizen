"""Game2.dcb, the game's DataForge database, read directly.

unforge turns the database into one XML file per record, and nearly
everything here reads those. Two things come straight from the database,
during the DataForge extraction while it is still in the working folder: the
tag tree (dcb_tags), which unforge writes nowhere, and the item records
(dcb_items), which it writes by the tens of thousands for a few values each.
This is the part they share: where everything is.

The format, as unforge reads it (only what this needs): a header of two
int32s (zero and the version), four uint16s, then 26 uint32 counts. Then the
struct, property, enum, data-mapping and record tables, the value arrays
(their sizes from the counts), the text table, the blob table (struct and
property names), and last the struct instances, one data mapping after the
other. A record is 32 bytes before version 8 and 36 from it (an extra name
offset), so the size is the one that makes the instances end exactly at the
end of the file. A GUID is stored as two little-endian 8-byte halves.

Stdlib only and Qt-free. Locked by ``tests/test_dcb_tags.py`` and
``tests/test_dcb_items.py``, on databases they build.
"""
from __future__ import annotations

import mmap
import struct
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, NamedTuple

_HEADER = struct.Struct("<ii4H26I")
_STRUCT_DEF = struct.Struct("<IIHHI")  # name, parent, property count, first property, node type
_PROPERTY_DEF = struct.Struct("<IHHHH")  # name, struct, data type, conversion, padding
_ENUM_DEF = struct.Struct("<IHH")
_MAPPING = struct.Struct("<II")  # instance count, struct
_RECORD_SIZES = (36, 32)
_NO_PARENT = 0xFFFFFFFF
_POINTER = struct.Struct("<IHH")  # struct, instance, padding
_REFERENCE = struct.Struct("<I16s")  # instance, GUID
_TWO_U32 = struct.Struct("<II")
_U32 = struct.Struct("<I")

# The data types read here. A property with a conversion is an array: a
# uint32 count and a uint32 first index into the type's value array.
INT32 = 0x0004
STRING = 0x000A
LOCALE = 0x000D
ENUM = 0x000F
CLASS = 0x0010
STRONG_POINTER = 0x0110
REFERENCE = 0x0310
_INLINE_SIZE = {
    0x0001: 1, 0x0002: 1, 0x0003: 2, INT32: 4, 0x0005: 8,
    0x0006: 1, 0x0007: 2, 0x0008: 4, 0x0009: 8,
    STRING: 4, 0x000B: 4, 0x000C: 8, LOCALE: 4, 0x000E: 16, ENUM: 4,
    STRONG_POINTER: 8, 0x0210: 8, REFERENCE: 20,
}
# The value arrays between the record table and the text table, in file
# order, by their header count's index and their element size.
_STRONG_POINTERS = 20
_REFERENCES = 22
_VALUE_ARRAYS = (
    (6, 1), (7, 2), (8, 4), (9, 8), (10, 1), (11, 2), (12, 4), (13, 8),  # int8..uint64
    (5, 1), (14, 4), (15, 8), (16, 16),  # bool, single, double, GUID
    (17, 4), (18, 4), (19, 4),  # string, locale, enum
    (_STRONG_POINTERS, 8), (21, 8), (_REFERENCES, 20), (23, 4),  # strong, weak, reference, option
)


class DcbFormatError(ValueError):
    """Game2.dcb is not laid out as this reader expects."""


# What reading a database that is not laid out as expected can raise.
DCB_READ_ERRORS = (OSError, ValueError, LookupError, struct.error)


@contextmanager
def mapped(path: Path):
    """The database at *path* as a memory map."""
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        yield data


def guid_text(raw: bytes) -> str:
    """A 16-byte DataForge GUID as unforge writes it in the XML."""
    return str(uuid.UUID(bytes=raw[7::-1] + raw[15:7:-1]))


class Field(NamedTuple):
    """Where a struct keeps one of its properties."""

    at: int             # from the start of the instance
    type: int           # STRING, CLASS, ...
    is_array: bool
    struct: int         # the struct of a CLASS field, kept inline


class Record(NamedTuple):
    """A row of the record table: the struct instance a record is, and the
    string offsets of its name and its file."""

    name: int
    file: int
    struct: int
    guid: bytes
    instance: int


class DcbFile:
    """Where everything is in *data*, a whole database as bytes or a memory
    map. Raises DcbFormatError when it is not laid out as expected."""

    def __init__(self, data) -> None:
        if len(data) < _HEADER.size:
            raise DcbFormatError("file is shorter than its header")
        self._data = data
        counts = self._counts = _HEADER.unpack_from(data, 0)[6:]
        n_struct, n_prop, n_enum, n_map, self._n_records = counts[:5]

        at = _HEADER.size
        self._structs = [_STRUCT_DEF.unpack_from(data, at + i * _STRUCT_DEF.size)
                         for i in range(n_struct)]
        at += n_struct * _STRUCT_DEF.size
        self._props = [_PROPERTY_DEF.unpack_from(data, at + i * _PROPERTY_DEF.size)
                       for i in range(n_prop)]
        at += n_prop * _PROPERTY_DEF.size + n_enum * _ENUM_DEF.size
        maps = [_MAPPING.unpack_from(data, at + i * _MAPPING.size) for i in range(n_map)]
        self._records_at = at + n_map * _MAPPING.size
        self._sizes: dict[int, int] = {}

        values_size = sum(counts[i] * size for i, size in _VALUE_ARRAYS)
        strings_size = counts[24] + counts[25]
        instances_size = sum(count * self._struct_size(s) for count, s in maps)
        for size in _RECORD_SIZES:
            values_at = self._records_at + self._n_records * size
            if values_at + values_size + strings_size + instances_size == len(data):
                self._record_size = size
                break
        else:
            raise DcbFormatError("the tables do not add up to the file's size")

        self._arrays_at: dict[int, int] = {}
        at = values_at
        for i, size in _VALUE_ARRAYS:
            self._arrays_at[i] = at
            at += counts[i] * size
        self._text_at = at
        self._blob_at = at + counts[24]
        at = self._instances_at = self._blob_at + counts[25]
        self._pools: dict[int, tuple[int, int]] = {}    # struct: (where, how many)
        for count, s in maps:
            self._pools.setdefault(s, (at, count))
            at += count * self._struct_size(s)
        self._names = {self.name(s[0]): i for i, s in enumerate(self._structs)}

    def _properties(self, struct_index: int) -> list[tuple]:
        """A struct's properties, its ancestors' first."""
        chain: list[int] = []
        while struct_index != _NO_PARENT:
            if struct_index in chain or struct_index >= len(self._structs):
                raise DcbFormatError(f"struct {struct_index} has a bad parent chain")
            chain.append(struct_index)
            struct_index = self._structs[struct_index][1]
        out: list[tuple] = []
        for s in reversed(chain):
            _, _, count, first, _ = self._structs[s]
            if first + count > len(self._props):
                raise DcbFormatError(f"struct {s} has properties past their table")
            out.extend(self._props[first:first + count])
        return out

    def _inline_size(self, prop: tuple, depth: int) -> int:
        _, prop_struct, data_type, conversion, _ = prop
        if conversion:
            return _TWO_U32.size
        if data_type == CLASS:
            return self._struct_size(prop_struct, depth + 1)
        if data_type not in _INLINE_SIZE:
            raise DcbFormatError(f"unknown data type {data_type:#x}")
        return _INLINE_SIZE[data_type]

    def _struct_size(self, struct_index: int, depth: int = 0) -> int:
        if struct_index not in self._sizes:
            if depth > 64:
                raise DcbFormatError("structs nest too deep")
            self._sizes[struct_index] = sum(
                self._inline_size(prop, depth) for prop in self._properties(struct_index))
        return self._sizes[struct_index]

    def _string(self, at: int, end: int) -> str:
        stop = self._data.find(b"\0", at, end) if at < end else -1
        if stop < 0:
            raise DcbFormatError(f"string at {at} is outside its table or has no end")
        return bytes(self._data[at:stop]).decode("utf-8", "replace")

    def name(self, offset: int) -> str:
        """The struct, property or record name at *offset*."""
        return self._string(self._blob_at + offset, self._instances_at)

    def text(self, offset: int) -> str:
        """The text at *offset*: a record's file, a string, loc key or enum."""
        return self._string(self._text_at + offset, self._blob_at)

    def struct(self, name: str) -> int | None:
        """The index of the struct called *name*."""
        return self._names.get(name)

    def fields(self, struct_index: int) -> dict[str, Field]:
        """Each property of a struct, its ancestors' included, by name."""
        out = {}
        at = 0
        for prop in self._properties(struct_index):
            name, prop_struct, data_type, conversion, _ = prop
            out[self.name(name)] = Field(at, data_type, bool(conversion), prop_struct)
            at += self._inline_size(prop, 0)
        return out

    def records(self) -> Iterator[Record]:
        """Every record, in file order."""
        unpack = struct.Struct(f"<II{self._record_size - 32}xI16sH2x").unpack_from
        for i in range(self._n_records):
            yield Record(*unpack(self._data, self._records_at + i * self._record_size))

    def instance(self, struct_index: int, index: int) -> int:
        """Where a struct's instance number *index* starts."""
        at, count = self._pools.get(struct_index, (0, 0))
        if index >= count:
            raise DcbFormatError(f"struct {struct_index} has no instance {index}")
        return at + index * self._struct_size(struct_index)

    def value(self, at: int, field: Field) -> str:
        """*field* of the instance at *at*, as unforge writes it."""
        at += field.at
        if field.type in (STRING, LOCALE, ENUM):
            return self.text(_U32.unpack_from(self._data, at)[0])
        if field.type == INT32:
            return str(struct.unpack_from("<i", self._data, at)[0])
        if field.type == REFERENCE:
            return guid_text(_REFERENCE.unpack_from(self._data, at)[1])
        raise DcbFormatError(f"no reading for data type {field.type:#x}")

    def _array(self, at: int, field: Field, array: int, unpack) -> Iterator[tuple]:
        count, first = _TWO_U32.unpack_from(self._data, at + field.at)
        if first + count > self._counts[array]:
            raise DcbFormatError("a list runs past its array")
        start = self._arrays_at[array] + first * unpack.size
        return unpack.iter_unpack(self._data[start:start + count * unpack.size])

    def pointers(self, at: int, field: Field) -> list[tuple[int, int]]:
        """``(struct, instance)`` for each entry of a list of strong pointers.
        An empty one's struct is no struct's index."""
        return [(s, i) for s, i, _ in self._array(at, field, _STRONG_POINTERS, _POINTER)]

    def references(self, at: int, field: Field) -> list[tuple[int, str]]:
        """``(instance, GUID)`` for each entry of a list of references."""
        return [(i, guid_text(raw))
                for i, raw in self._array(at, field, _REFERENCES, _REFERENCE)]
