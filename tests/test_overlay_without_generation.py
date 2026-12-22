"""#627: the Smart Citizen Overlay starts without generated enhancements.

Before #627 ``MainWindow._toggle_sco_overlay`` refused to start while no
blueprint data was loaded: it showed a box and unticked the button. That data
comes only from a Missions generation, so the scan decoder, the Minerals
search, the Item Finder and the Game.log watch, which need none, were locked
behind it. Now the overlay always starts, and a drawer section with no data
says what fills it in a note just above its list, in the Order tab's style: a
word-wrapped label in the secondary colour. Minerals and Crafting said so
before, in a tree row cut off at the panel's width.

Settings live under ``tmp_path`` (``tmp_profile``), never the registry.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QLabel

from src.gui.sco_overlay import BlueprintDrawer
from src.utils import i18n
from src.utils.blueprint_meta import BlueprintItem
from src.utils.mining_catalog import CraftingIndex, MineralInfo
from src.utils.settings import AppSettings
from src.utils.test_plan import TEST_SECTIONS

pytestmark = pytest.mark.unit

BLUEPRINTS_NOTE = ("No blueprint data yet. Extract DataForge, then generate enhancements "
                   "with Missions and its Blueprints field ticked.")
# Reworded in #627 to match the other notes. They read "No minerals match.
# Load strings first if this stays empty." and "No matches. Extract
# DataForge, then generate enhancements with Commodities or Journal ticked,
# to fill this list.". Minerals names the Config tab's button, the one
# control (with the start-up prompt) that extracts the strings it reads.
MINERALS_NOTE = "No mineral data yet. Extract from Data.p4k on the Config tab (Advanced mode)."
CRAFTING_NOTE = ("No crafting data yet. Extract DataForge, then generate enhancements with "
                 "Commodities or Journal ticked.")


@pytest.fixture(autouse=True)
def _settings_in_tmp(tmp_profile):
    """Every test here reads settings (the drawer's Order section, the owned
    set) or writes them, all under tmp_path."""
    return tmp_profile


def _meta():
    return {
        "Agni": BlueprintItem("Agni", frozenset({"Haul cargo"}), "Quantum Drive", "Industrial",
                              "S3", "B"),
        "Bracer": BlueprintItem("Bracer"),
    }


def _catalog():
    minerals = {"Beryl": MineralInfo("Beryl", "Rare", ("Aaron Halo",))}
    crafting = CraftingIndex({
        "beryl": {"names": ["Beryl"], "items": [["Armor", "Antium Helmet"]]},
    })
    return minerals, crafting


def _notes(drawer):
    """Each section's note, the list or tree under it, and the note's key."""
    return {
        "blueprints": (drawer._bp_note, drawer._list, "sco.blueprints_no_data"),
        "minerals": (drawer._mineral_note, drawer._mineral_tree, "sco.minerals_none"),
        "crafting": (drawer._crafting_note, drawer._crafting_tree, "sco.crafting_none"),
    }


def _top_rows(tree):
    return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]


@pytest.mark.parametrize("has_data", [False, True], ids=["no blueprint data", "blueprint data"])
def test_the_overlay_starts_with_or_without_blueprint_data(monkeypatch, has_data):
    """The issue's ask. Before #627 the first case showed the
    ``sco.no_blueprints_body`` box, unticked the button and started nothing."""
    from src.gui import main_window

    boxes = MagicMock()
    monkeypatch.setattr(main_window, "QMessageBox", boxes)
    overlay_class = MagicMock()
    monkeypatch.setattr("src.gui.sco_overlay.ScoOverlay", overlay_class)
    AppSettings.set_owned_items({"Agni"})
    meta = _meta() if has_data else {}
    window = MagicMock()
    window._sco_overlay = None
    window._blueprint_meta = meta
    _bind(window, "_ready_sco_overlay")

    main_window.MainWindow._toggle_sco_overlay(window, True)

    assert boxes.mock_calls == []
    overlay = overlay_class.return_value
    assert window._sco_overlay is overlay
    overlay.drawer.set_items.assert_called_once_with(meta, {"Agni"})
    assert overlay.start.call_count == 1
    window._mirror_sco_running.assert_called_once_with(True)
    assert window.sco_btn.setChecked.call_count == 0


def test_the_blueprints_tab_says_what_to_generate_until_it_has_data(qapp, english_ui):
    drawer = BlueprintDrawer()
    note, blueprints, _key = _notes(drawer)["blueprints"]
    assert not note.isHidden() and note.text() == BLUEPRINTS_NOTE
    assert blueprints.count() == 0
    drawer.set_items(_meta(), {"Agni"})
    assert note.isHidden() and blueprints.count() == 2
    # Data that goes again (a load with Missions no longer generated) brings
    # the note back.
    drawer.set_items({}, {"Agni"})
    assert not note.isHidden() and note.text() == BLUEPRINTS_NOTE
    assert blueprints.count() == 0


def test_minerals_and_crafting_say_how_to_fill_them_until_they_have_data(qapp, english_ui):
    drawer = BlueprintDrawer()
    drawer.set_catalog({}, CraftingIndex())
    notes = _notes(drawer)
    for name in ("minerals", "crafting"):
        note, _view, key = notes[name]
        assert not note.isHidden() and note.text() == i18n.tr(key), name
    assert notes["minerals"][0].text() == MINERALS_NOTE
    assert notes["crafting"][0].text() == CRAFTING_NOTE
    # No message row in the trees: Salvage, which needs no catalog, is all
    # Minerals lists, and Crafting lists nothing.
    assert _top_rows(drawer._mineral_tree) == ["Salvage"]
    assert _top_rows(drawer._crafting_tree) == []
    drawer.set_catalog(*_catalog())
    assert notes["minerals"][0].isHidden() and notes["crafting"][0].isHidden()
    assert _top_rows(drawer._mineral_tree) == ["Beryl", "Salvage"]
    drawer.set_crafting_mode("search")
    drawer._crafting_search.setText("beryl")
    assert _top_rows(drawer._crafting_tree) == ["Used in (by Beryl):"]


@pytest.mark.parametrize("section", ["blueprints", "minerals", "crafting"])
def test_each_note_sits_over_its_list_and_wraps_inside_the_panel(qapp, english_ui, section):
    """A long note reads in full: as a tree row the old Crafting text was
    cut off at the panel's width ("No matches. Extract DataForge, then
    generate enh...", measured with Windows' fonts)."""
    drawer = BlueprintDrawer()
    drawer.show_docked()
    # Blueprints is a sub-tab of Crafting, as Search (the crafting tree) is.
    drawer.open_section("minerals" if section == "minerals" else "crafting")
    if section != "minerals":
        drawer.set_crafting_mode("search" if section == "crafting" else "blueprints")
    qapp.processEvents()
    try:
        note, view, _key = _notes(drawer)[section]
        assert isinstance(note, QLabel) and note.wordWrap()
        assert note.property("role") == "secondary"
        layout = note.parentWidget().layout()
        assert layout.indexOf(note) == layout.indexOf(view) - 1
        assert note.isVisible()
        # The note has the height its wrapped text needs at its width, and
        # ends inside the panel.
        assert note.height() >= note.heightForWidth(note.width()) > 0
        right = note.mapTo(drawer._panel, note.rect().topRight()).x()
        assert right < drawer._panel.width()
        if section != "minerals":
            # The long ones take more than one line (Minerals' may fit on one).
            assert note.height() >= 2 * note.fontMetrics().lineSpacing()
    finally:
        drawer.close_drawer()
        drawer.hide()


def test_the_notes_follow_a_language_switch(qapp, english_ui):
    drawer = BlueprintDrawer()
    notes = _notes(drawer)
    english = {name: note.text() for name, (note, _view, _key) in notes.items()}
    i18n.set_language("german")
    drawer.retranslate_ui()
    for name, (note, _view, key) in notes.items():
        assert note.text() == i18n.tr(key) and note.text() != english[name], name


def test_a_load_after_the_start_fills_the_running_drawer(qapp):
    """Started before any generation, the drawer fills at the next load with
    no restart: every load ends in ``_recompute_owned``, which hands a running
    overlay the new blueprint data and re-reads the catalog."""
    from src.gui.main_window import MainWindow

    drawer = BlueprintDrawer()
    window = MagicMock()
    window._sco_overlay = SimpleNamespace(drawer=drawer)
    window.entries = []
    window._blueprint_meta = {}
    MainWindow._recompute_owned(window)
    assert not drawer._bp_note.isHidden() and drawer._list.count() == 0
    window._blueprint_meta = _meta()  # the load after a Missions generation
    MainWindow._recompute_owned(window)
    assert drawer._bp_note.isHidden() and drawer._list.count() == 2
    assert window._refresh_sco_catalog.call_count == 2


# -- a start before anything was written to the data folder (review) --------


def _bind(window, *names):
    """Put MainWindow's real methods on a stub window."""
    from src.gui.main_window import MainWindow

    for name in names:
        setattr(window, name, getattr(MainWindow, name).__get__(window))


@pytest.mark.parametrize("language", ["english", "german"])
def test_the_catalog_read_makes_no_folder(language):
    """With nothing extracted, the catalogue reads as empty and no cache
    folder is made: the folder-making getters it used made the channel's
    cache folder, and ``cache\\lang\\german`` for German."""
    from src.gui.main_window import MainWindow

    AppSettings.set_selected_language(language)
    fed, parts = [], []
    drawer = SimpleNamespace(
        set_catalog=lambda minerals, crafting: fed.append((minerals, crafting)),
        set_mining_parts=parts.append, break_section=SimpleNamespace(shown_hull=lambda: ""))
    window = SimpleNamespace(_sco_catalog_key=None, _sco_overlay=SimpleNamespace(drawer=drawer),
                             _show_battlestations_loadouts=lambda: None,
                             _want_battlestations_loadout=lambda hull: None)
    MainWindow._refresh_sco_catalog(window)
    [(minerals, crafting)] = fed
    assert minerals == {} and not crafting.materials and not crafting.blueprints
    # The Resolver's mining parts (5.0.0) read as none.
    [mining] = parts
    assert not mining
    assert not (AppSettings.get_user_data_dir() / "LIVE").exists()


def test_the_start_survives_a_cache_folder_it_cannot_make(monkeypatch, caplog):
    """The issue's case end to end, on a data folder whose channel cache
    folder cannot be made (a file named LIVE where the channel's folder goes,
    as Controlled folder access refusing it would): the real start, catalogue
    read, option push, shop list, prices, distances, hangar timer and Game.log
    watch. Nothing raises. The overlay starts with an empty catalogue, the Item
    Finder and the Commodity tab each log the folder once and fetch nothing,
    the hangar timer asks the site alone, and the watch waits for strings. With
    Auto start on (4.0.1) this is what every start of Smart Citizen does: the
    prices raised here, before the buttons heard that the overlay runs."""
    import logging

    from src.gui import main_window

    # These three are off by default since 4.0.0; this start uses them.
    for name in ("finder", "commodity", "info"):
        AppSettings.set_sco_option(AppSettings.SCO_DRAWER_SECTION_PREFIX + name, True)
    data = AppSettings.get_user_data_dir()
    (data / "LIVE").write_text("not a folder", encoding="utf-8")
    with pytest.raises(OSError):
        AppSettings.get_cache_dir()  # the getter a start used to reach first
    overlay_class, shop_workers, log_workers = MagicMock(), MagicMock(), MagicMock()
    price_workers, distance_workers, hangar_workers = MagicMock(), MagicMock(), MagicMock()
    monkeypatch.setattr("src.gui.sco_overlay.ScoOverlay", overlay_class)
    monkeypatch.setattr("src.gui.workers.UexShopDataWorker", shop_workers)
    monkeypatch.setattr("src.gui.workers.UexCommodityDataWorker", price_workers)
    monkeypatch.setattr("src.gui.workers.UexDistanceWorker", distance_workers)
    monkeypatch.setattr("src.gui.workers.ExecHangarTimingWorker", hangar_workers)
    monkeypatch.setattr(main_window, "LiveBlueprintLogWorker", log_workers)
    window = MagicMock()
    for name, value in {
        "_sco_overlay": None, "_blueprint_meta": {}, "_sco_catalog_key": None,
        "_uex_shop_worker": None, "_close_committed": False, "_uex_shops": None,
        "_uex_shops_tried_at": None, "_uex_shops_error": "", "_sco_log_worker": None,
        "_sco_log_waits_for_strings": False, "_known_item_names": set(),
        "_uex_commodities": None, "_uex_commodity_worker": None,
        "_uex_commodities_tried_at": None, "_uex_commodities_error": "",
        "_uex_distance_worker": None, "_uex_distances_wanted": {(1, 2)},
        "_hangar_timing": None, "_hangar_worker": None, "_hangar_tried_at": None,
    }.items():
        setattr(window, name, value)
    _bind(window, "_ready_sco_overlay", "_refresh_sco_catalog", "_apply_sco_options",
          "_refresh_sco_shops", "_refresh_sco_commodities", "_want_sco_distances",
          "_refresh_sco_hangar", "_start_sco_log_watcher", "_stop_sco_log_watcher")

    with caplog.at_level(logging.INFO, logger="src.gui.main_window"):
        main_window.MainWindow._toggle_sco_overlay(window, True)

    overlay = overlay_class.return_value
    assert overlay.start.call_count == 1
    (minerals, crafting), _kwargs = overlay.drawer.set_catalog.call_args
    assert minerals == {} and not crafting.materials
    assert shop_workers.call_count == 0 and log_workers.call_count == 0
    assert price_workers.call_count == 0 and distance_workers.call_count == 0
    hangar_workers.assert_called_once_with(None)
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    for missing in ("the shop list", "the prices", "the distances", "the hangar timer"):
        assert sum(f"no cache folder for {missing}" in w for w in warnings) == 1, warnings
    assert len(warnings) == 4
    assert window._uex_distances_wanted == {(1, 2)}                   # kept for the next ask
    assert window._sco_log_worker is None and window._sco_log_waits_for_strings is True
    window._mirror_sco_running.assert_called_once_with(True)
    assert (data / "LIVE").is_file()


class _Watch:
    """A stand-in for LiveBlueprintLogWorker that records its starts."""

    started: list = []

    def __init__(self, log_path, since, loc_files=()):
        self.blueprints_found = MagicMock()

    def start(self):
        _Watch.started.append(self)


@pytest.fixture
def watch_window(monkeypatch):
    """A stub window, overlay running on LIVE, with the real watch methods
    and nothing loaded yet."""
    from src.gui import main_window

    _Watch.started = []
    monkeypatch.setattr(main_window, "LiveBlueprintLogWorker", _Watch)
    monkeypatch.setattr(main_window, "_blueprint_notification_files", lambda ch, ch_dir: ())
    window = MagicMock()
    window._sco_log_worker = None
    window._sco_log_waits_for_strings = False
    window._known_item_names = set()
    window.entries = []
    window._blueprint_meta = {}
    _bind(window, "_start_sco_log_watcher", "_stop_sco_log_watcher")
    return window


def test_the_live_watch_waits_for_strings_and_starts_with_the_first_load(watch_window, caplog):
    """The watch names what it finds through the loaded strings (#372, #569),
    so with none it waits, saying so once, and the first load that brings
    them starts it, once."""
    import logging

    from src.gui.main_window import MainWindow

    with caplog.at_level(logging.INFO, logger="src.gui.main_window"):
        watch_window._start_sco_log_watcher()
        watch_window._start_sco_log_watcher()  # an option change while it waits
    assert _Watch.started == [] and watch_window._sco_log_worker is None
    assert watch_window._sco_log_waits_for_strings is True
    assert sum("waits for strings" in r.getMessage() for r in caplog.records) == 1
    MainWindow._recompute_owned(watch_window)  # a load that brings no strings
    assert _Watch.started == []
    watch_window._known_item_names = {"Agni"}  # the first load with strings
    MainWindow._recompute_owned(watch_window)
    assert len(_Watch.started) == 1 and watch_window._sco_log_worker is _Watch.started[0]
    assert watch_window._sco_log_waits_for_strings is False
    MainWindow._recompute_owned(watch_window)  # an Owned change afterwards
    assert len(_Watch.started) == 1


def test_a_stopped_overlay_starts_no_waiting_watch(watch_window):
    """Stopping the overlay (or turning the watch off) while it waits drops
    the wait, so a later load starts nothing."""
    from src.gui.main_window import MainWindow

    watch_window._start_sco_log_watcher()
    assert watch_window._sco_log_waits_for_strings is True
    watch_window._stop_sco_log_watcher()
    assert watch_window._sco_log_waits_for_strings is False
    watch_window._known_item_names = {"Agni"}
    MainWindow._recompute_owned(watch_window)
    assert _Watch.started == [] and watch_window._sco_log_worker is None


def test_the_test_plan_section_can_be_run_in_order():
    """The issue's Test Plan section checks the Minerals note before anything
    is extracted, and its generation needs global.ini extracted, since the
    generator stops without base.ini. So the first item answers No to the
    start-up Extract from Data.p4k prompt, and the Minerals item, which ends
    with that extraction, comes before the item that generates. It was the
    last item, after the generation (review of PR #628)."""
    items = next(s["items"] for s in TEST_SECTIONS if s["title"].endswith("(#627)"))
    minerals = next(n for n, text in enumerate(items) if "Minerals" in text)
    generates = next(n for n, text in enumerate(items)
                     if "generate with Missions and Commodities" in text)
    assert "answer No to the Extract from Data.p4k prompt" in items[0]
    assert minerals < generates


_LANGUAGES = Path(__file__).resolve().parent.parent / "languages"
# The three notes and the Order tab's, which they copy the shape of.
_NOTE_KEYS = ("order_no_data", "blueprints_no_data", "minerals_none", "crafting_none")


@pytest.mark.parametrize("language", sorted(p.parent.name for p in _LANGUAGES.glob("*/ui.json")))
def test_the_drawer_notes_open_the_same_way_in_every_language(language):
    """The notes share the Order note's shape, "No ... data yet." and then
    what to do (the tester's ask, so the tabs read alike), in every language:
    their first sentences share a start or an end of two letters or more.
    The Italian Blueprints note opened "Ancora nessun dato" where the other
    three open "Nessun dato" (review of PR #628)."""
    sco = json.loads((_LANGUAGES / language / "ui.json").read_text(encoding="utf-8"))["sco"]
    texts = [sco[key].get("ht") or sco[key].get("at") for key in _NOTE_KEYS]
    firsts = [re.split("[.\u3002]", text, maxsplit=1)[0] for text in texts]
    start = os.path.commonprefix(firsts).strip()
    end = os.path.commonprefix([text[::-1] for text in firsts])[::-1].strip()
    assert len(start) >= 2 or len(end) >= 2, firsts
