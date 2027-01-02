"""The item records read out of Game2.dcb (src/utils/dcb_items.py, #663), on small
databases tests/dcb_builder.py builds.

What the reader gives each item has to be what the XML unforge writes gives
the generator. On Star Citizen 5.0.0 that was checked by hand, item by item:
the same 23,795 names, 508 magazines, 8,548 tag candidates and 4,917 wearables
came out of the database and out of the 25,845 files."""
from __future__ import annotations

import json

import pytest
from lxml import etree as ET

from src.utils import dcb_file, dcb_items
from src.utils.dcb_file import DcbFile, DcbFormatError, INT32, LOCALE, STRING
from src.utils.dcb_items import dump_items, item_name_keys, load_items, read_items
from src.utils.i18n import tr
from tests.dcb_builder import (
    NULL_GUID, NULL_POINTER, DcbBuilder, add_item, attachable, item_database,
)

pytestmark = pytest.mark.unit

A, B, C = (f"{n}{n}{n}{n}ba51-11cc-4d6d-9097-1e0d16a0c0f{n}" for n in (1, 2, 3))
COOLER = attachable("@nm_cool", "@ds_cool", Type="Cooler", SubType="UNDEFINED", Size=2, Grade=3)


def _one(*components, **build) -> str:
    db = item_database()
    add_item(db, "ships/cooler/cool.xml", "COOL_One", A, *components)
    return read_items(db.build(**build))["entities/scitem/ships/cooler/cool.xml"]


class TestReadItems:
    @pytest.mark.parametrize("record_size", [36, 32])
    def test_an_item_as_unforge_would_write_it_cut_down(self, record_size):
        assert _one(COOLER, record_size=record_size) == (
            f'<EntityClassDefinition.COOL_One __ref="{A}"><SAttachableComponentParams>'
            '<AttachDef Type="Cooler" SubType="UNDEFINED" Size="2" Grade="3">'
            '<Localization Name="@nm_cool" Description="@ds_cool"/></AttachDef>'
            '</SAttachableComponentParams></EntityClassDefinition.COOL_One>')

    def test_a_magazine_and_a_mining_laser(self):
        root = ET.fromstring(_one(
            ("SGeometryResourceParams", {"Path": "x.cga"}), NULL_POINTER,
            ("SAmmoContainerComponentParams",
             {"ammoParamsRecord": B, "initialAmmoCount": 7, "maxAmmoCount": 45}),
            ("SEntityComponentMiningLaserParams", {"throttle": 1})))
        assert [(e.tag, dict(e.attrib)) for e in root] == [
            ("SAmmoContainerComponentParams", {"ammoParamsRecord": B, "maxAmmoCount": "45"}),
            ("SEntityComponentMiningLaserParams", {})]

    def test_components_keep_their_order(self):
        """The generator takes the first of each."""
        root = ET.fromstring(_one(COOLER, attachable("@second", Size=9)))
        assert [e.get("Name") for e in root.iter("Localization")] == ["@nm_cool", "@second"]

    def test_text_that_xml_has_to_escape(self):
        odd = "@n&m <\"q\" 'p'>\n\u00e9\u65e5"
        assert ET.fromstring(_one(attachable(odd))).find(".//Localization").get("Name") == odd

    def test_an_item_with_none_of_the_values_is_empty(self):
        assert _one(("SGeometryResourceParams", {"Path": "x.cga"})) == "" == _one()

    def test_every_item_record_and_nothing_else(self):
        """In lower case, as the cache's files are, and a record that is no
        entity too, so unforge can be told to leave it out."""
        db = item_database()
        add_item(db, "Usables/Chair.xml", "Chair", A, COOLER)
        db.record("VehicleLandingGearSystem.Gear", "libs/foundry/records/entities/scitem/gear.xml",
                  "VehicleLandingGearSystem", db.add("VehicleLandingGearSystem", Name="@x"), B)
        entity = db.add("EntityClassDefinition")
        db.record("EntityClassDefinition.Ship", "libs/foundry/records/entities/spaceships/a.xml",
                  "EntityClassDefinition", entity, C)
        db.record("EntityClassDefinition.Odd", "libs/foundry/records/entities/scitems/a.xml",
                  "EntityClassDefinition", entity, C)
        items = read_items(db.build())
        assert sorted(items) == ["entities/scitem/gear.xml", "entities/scitem/usables/chair.xml"]
        assert items["entities/scitem/gear.xml"] == ""

    def test_the_last_record_of_a_file_counts(self):
        """As unforge writes the file again for each."""
        db = item_database()
        for name, guid in (("First", A), ("Last", B)):
            add_item(db, "x.xml", name, guid, attachable(f"@{name}"))
        assert "@Last" in read_items(db.build())["entities/scitem/x.xml"]


class TestADatabaseItCannotRead:
    """The extraction then has unforge write every item (pak_extractor)."""

    @staticmethod
    def _without(struct_name=None, lists=None, **other_types) -> bytes:
        """The database with a struct renamed, with a field made a list or a
        list a single value (*lists*), or with a field of another type."""
        db, lists = item_database(), lists or {}
        if struct_name:
            db._structs[struct_name]["name"] = db._put(db._blob, struct_name + "New")
        for s in db._structs.values():
            s["fields"] = [
                (at, n, other_types.get(n, t), *([True] * lists[n] if n in lists else more))
                for at, n, t, *more in s["fields"]]
        db.record("EntityClassDefinition.X", "libs/foundry/records/entities/scitem/x.xml",
                  list(db._structs)[0], 0, A)
        return db.build()

    @pytest.mark.parametrize("gone", ["EntityClassDefinition", "SAttachableComponentParams",
                                      "SAmmoContainerComponentParams"])
    def test_a_struct_that_is_gone(self, gone):
        with pytest.raises(DcbFormatError, match=gone):
            read_items(self._without(gone))

    @pytest.mark.parametrize("field, data_type", [("Size", STRING), ("Name", STRING),
                                                  ("maxAmmoCount", LOCALE), ("Type", INT32)])
    def test_a_field_of_another_type(self, field, data_type):
        with pytest.raises(DcbFormatError, match=field):
            read_items(self._without(**{field: data_type}))

    @pytest.mark.parametrize("field, is_list", [("Size", True), ("Description", True),
                                                ("ammoParamsRecord", True), ("Components", False)])
    def test_a_value_that_became_a_list_or_a_list_that_became_a_value(self, field, is_list):
        """Read as before, a list's length would pass for the value."""
        with pytest.raises(DcbFormatError, match=field):
            read_items(self._without(lists={field: is_list}))

    def test_no_mining_lasers_is_fine(self):
        """It is only looked for, and nothing is read from it."""
        assert read_items(self._without("SEntityComponentMiningLaserParams"))

    def test_no_items_at_all(self):
        with pytest.raises(DcbFormatError, match="no item records"):
            read_items(item_database().build())

    def test_a_file_cut_short(self):
        db = item_database()
        add_item(db, "x.xml", "X", A, COOLER)
        for data in (db.build()[:-1], db.build()[:90], b"", b"dcb"):
            with pytest.raises(DcbFormatError):
                read_items(data)

    def test_a_component_past_the_instances(self):
        db = item_database()
        db.add("SAttachableComponentParams")
        db.record("EntityClassDefinition.X", "libs/foundry/records/entities/scitem/x.xml",
                  "EntityClassDefinition", db.add("EntityClassDefinition", Components=[
                      ("SAttachableComponentParams", 1)]), A)
        with pytest.raises(DcbFormatError, match="no instance 1"):
            read_items(db.build())

    def test_a_list_past_its_array(self):
        db = item_database()
        add_item(db, "x.xml", "X", A, COOLER)
        db._instances["EntityClassDefinition"][0] = (
            db._instances["EntityClassDefinition"][0][:-8] + b"\x02\0\0\0\0\0\0\0")
        with pytest.raises(DcbFormatError, match="past its array"):
            read_items(db.build())


class TestSavedItems:
    ITEMS = {"entities/scitem/b.xml": '<B Name="@\u65e5"/>', "entities/scitem/a.xml": "<A/>",
             "entities/scitem/empty.xml": ""}

    def test_they_load_back_without_the_empty_ones(self, tmp_path):
        path = tmp_path / "item_database.json"
        path.write_text(dump_items(self.ITEMS), encoding="utf-8")
        assert load_items(path) == {k: v for k, v in self.ITEMS.items() if v}

    def test_each_items_internal_name_leads_to_the_key_of_its_name(self, tmp_path):
        path = tmp_path / "item_database.json"
        assert item_name_keys(path) == {}, "no list yet"
        items = {name: f'<EntityClassDefinition.{name} __ref="{A}"><SAttachableComponentParams>'
                       f'<AttachDef Type="Cooler"><Localization Name="@{key}" Description="@d"/>'
                       f"</AttachDef></SAttachableComponentParams></EntityClassDefinition.{name}>"
                 for name, key in (("COOL_One", "item_NameCOOL_One"), ("Odd", "LOC_PLACEHOLDER"))}
        path.write_text(dump_items({**items, "bare": f'<EntityClassDefinition.B __ref="{A}"/>'}),
                        encoding="utf-8")
        assert item_name_keys(path) == {"cool_one": "item_NameCOOL_One"}
        path.write_bytes(b"[]")
        assert item_name_keys(path) == {}, "and a damaged one is none"

    def test_two_extractions_save_the_same_bytes(self):
        assert dump_items(self.ITEMS) == dump_items(dict(reversed(self.ITEMS.items())))

    def test_a_cache_without_the_file_has_none(self, tmp_path):
        assert load_items(tmp_path / "item_database.json") is None

    @pytest.mark.parametrize("data", [
        b"", b"[]", b"{}", b'{"version": 1}', b'{"version": 1, "items": 3}', b"\0\0\0\0",
        b'{"version": 1, "items": {"a": "\xff\xfe', b"\xff\xfe\x80",
        json.dumps({"version": dcb_items.ITEM_DATABASE_VERSION + 1, "items": {}}).encode(),
    ])
    def test_one_it_cannot_use_is_an_error_that_says_what_to_do(self, tmp_path, caplog, data):
        """The items have no files to fall back on, and going on without them
        would leave names and tags out of the missions with nothing to show.
        Such a cache is not fresh (tests/test_extraction_working_folder.py),
        so Generate Enhancements does extract it again."""
        path = tmp_path / "item_database.json"
        path.write_bytes(data)
        with pytest.raises(ValueError) as raised:
            load_items(path)
        assert str(raised.value) == tr("enhancements.forge_status_outdated")
        assert str(path) in caplog.text, "the log names the file"


class TestDcbFile:
    """What dcb_tags and dcb_items share (src/utils/dcb_file.py)."""

    def test_a_struct_has_its_parents_fields_first(self):
        db = DcbBuilder()
        db.struct("Base", ("a", INT32))
        db.struct("Child", ("b", STRING), parent="Base")
        db.add("Child", a=5, b="five")
        file = DcbFile(db.build())
        child = file.struct("Child")
        at, fields = file.instance(child, 0), file.fields(child)
        assert [(n, f.at) for n, f in fields.items()] == [("a", 0), ("b", 4)]
        assert (file.value(at, fields["a"]), file.value(at, fields["b"])) == ("5", "five")
        assert file.struct("Nobody") is None

    @pytest.mark.parametrize("name, fields, parent", [
        ("Loop", [], "Loop"), ("Odd", [("x", 0x7777)], None)])
    def test_a_struct_that_is_its_own_parent_or_has_an_unknown_type(self, name, fields, parent):
        db = item_database()
        db.struct(name, *fields, parent=parent)
        with pytest.raises(DcbFormatError):
            DcbFile(db.build())

    @pytest.mark.parametrize("at", [4, 8])      # its parent, how many fields it has
    def test_a_struct_that_points_past_its_tables(self, at):
        data = bytearray(item_database().build())
        at += dcb_file._HEADER.size             # the first struct
        data[at:at + 2] = b"\x77\x77"
        with pytest.raises(DcbFormatError, match="struct"):
            DcbFile(bytes(data))

    def test_bytes_left_over_and_a_text_outside_its_table(self):
        data = item_database().build()
        with pytest.raises(DcbFormatError, match="add up"):
            DcbFile(data + b"\0")
        with pytest.raises(DcbFormatError, match="outside its table"):
            DcbFile(data).text(len(data))

    def test_a_negative_number_and_an_empty_reference(self):
        values = ET.fromstring(_one(
            attachable(Size=-1), ("SAmmoContainerComponentParams", {"maxAmmoCount": 1})))
        assert values.find(".//AttachDef").get("Size") == "-1"
        assert values[1].get("ammoParamsRecord") == NULL_GUID
