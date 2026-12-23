"""#654: the overlay drawer's tabs on a tablet (src/gui/sco_tablet.py).

A real BlueprintDrawer offscreen. Each tab reads as the nodes the page draws
(``Snapshot``), whatever the drawer shows, and an action from the page does
to the widget what a click or typing in the drawer does (``apply_action``).
``TabletView`` serves them over a real server on this PC and hands a tablet's
tap to the GUI thread. The Overlay tab's Tablet view box saves its switch and
shows the address with its QR code.
"""

import dataclasses
import http.client
import json
import re
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QVBoxLayout, QWidget

from src.gui import sco_telemetry as gt
from src.gui import sco_tablet
from src.gui.sco_overlay import (
    CONTROLS_TAB, CRAFTING_CRAFT, CRAFTING_SEARCH, SECTION_ICONS, BlueprintDrawer, OverlayColors,
)
from src.gui.sco_tablet import COMBINED_TAB, Snapshot, TabletView, apply_action
from src.utils.blueprint_meta import BlueprintItem
from src.utils.i18n import tr
from src.utils.sc_telemetry import TelemetrySnapshot
from src.utils.tablet_server import GOODBYE_S
from tests.event_loop import pump_until
from tests.test_sco_telemetry_tabs import GAME, PLAYER, SHIP


def _meta():
    return {"Agni": BlueprintItem("Agni", frozenset({"Haul cargo"}), "Quantum Drive", "Industrial",
                                  "S2", "B"),
            "Norfield": BlueprintItem("Norfield", frozenset(), "Cooler", "Military", "S1", "A"),
            "Bracer": BlueprintItem("Bracer")}


@pytest.fixture
def drawer(qapp, english_ui):
    drawer = BlueprintDrawer()
    drawer.set_items(_meta(), {"Norfield"})
    yield drawer
    drawer.deleteLater()


def _walk(node):
    yield node
    for key in ("kids",):
        for kid in node.get(key, ()):
            yield from _walk(kid)
    for cell in node.get("cells", ()):
        yield from _walk(cell["n"])


def _find(node, **want):
    return [part for part in _walk(node) if all(part.get(k) == v for k, v in want.items())]


def _tree_items(tree):
    for item in tree["items"]:
        yield item
        yield from _tree_items({"items": item.get("kids", [])})


def test_every_section_switched_on_reads_while_the_drawer_is_closed(drawer):
    assert not drawer.isVisible()
    pages = drawer.tablet_pages()
    # Controls (4.1.0) sends the game something, and anyone on the network can open this.
    assert list(pages) == [name for name in SECTION_ICONS if name != CONTROLS_TAB]
    for name, page in pages.items():
        node = Snapshot(drawer.colors).page_node(page)
        assert node is not None, name
        json.dumps(node)                      # what the server sends
    drawer.set_sections(["minerals", "ship"])
    assert list(drawer.tablet_pages()) == ["minerals", "ship"]


def test_the_blueprint_list_reads_with_its_ticks(drawer):
    snapshot = Snapshot()
    node = snapshot.page_node(drawer.tablet_pages()["crafting"])
    [tree] = _find(node, t="tree")
    rows = {item["text"][0]: item for item in _tree_items(tree)}
    assert set(rows) == {"Agni", "Bracer", "Norfield"}
    assert rows["Norfield"]["checks"] == {"0": 2}
    assert rows["Agni"]["checks"] == {"0": 0}
    # The sub-tabs read as buttons, the open one on.
    tabs = _find(node, t="button", name="scoSubTab")
    assert [tab["on"] for tab in tabs] == [True, False, False]


def test_a_tick_on_the_tablet_owns_the_blueprint_as_the_drawer_would(drawer):
    toggled = []
    drawer.owned_toggled.connect(lambda name, on: toggled.append((name, on)))
    snapshot = Snapshot()
    node = snapshot.page_node(drawer.tablet_pages()["crafting"])
    [tree] = _find(node, t="tree")
    agni = next(item for item in _tree_items(tree) if item["text"][0] == "Agni")
    assert apply_action(snapshot.targets, {"path": agni["checkIds"]["0"], "kind": "check"})
    assert toggled == [("Agni", True)]


def test_typing_and_a_sub_tab_tap_reach_the_drawer(drawer):
    snapshot = Snapshot()
    node = snapshot.page_node(drawer.tablet_pages()["crafting"])
    [search] = _find(node, t="edit")
    assert apply_action(snapshot.targets, {"path": search["id"], "kind": "text", "value": "agn"})
    rows = [item["text"][0] for item in _tree_items(
        _find(Snapshot().page_node(drawer.tablet_pages()["crafting"]), t="tree")[0])]
    assert rows == ["Agni"]
    craft = _find(node, t="button", name="scoSubTab")[2]
    assert apply_action(snapshot.targets, {"path": craft["id"], "kind": "click"})
    assert drawer.crafting_mode == CRAFTING_CRAFT
    search_tab = _find(node, t="button", name="scoSubTab")[1]
    apply_action(snapshot.targets, {"path": search_tab["id"], "kind": "click"})
    assert drawer.crafting_mode == CRAFTING_SEARCH


def test_text_from_a_tablet_is_cut_to_a_search_boxs_length(drawer):
    snapshot = Snapshot()
    node = snapshot.page_node(drawer.tablet_pages()["minerals"])
    [search] = _find(node, t="edit")
    apply_action(snapshot.targets, {"path": search["id"], "kind": "text", "value": "x" * 5000})
    box = snapshot.targets[search["id"]]
    assert len(box.text()) == sco_tablet.MAX_TEXT


@pytest.mark.parametrize("action", [
    {"path": "nothing", "kind": "click"},
    {"kind": "click"},
    {"path": None, "kind": "text", "value": "x"},
])
def test_an_action_naming_nothing_does_nothing(drawer, action):
    snapshot = Snapshot()
    snapshot.page_node(drawer.tablet_pages()["minerals"])
    assert not apply_action(snapshot.targets, action)


def test_a_wrong_kind_or_value_does_nothing(drawer):
    snapshot = Snapshot()
    node = snapshot.page_node(drawer.tablet_pages()["minerals"])
    [search] = _find(node, t="edit")
    assert not apply_action(snapshot.targets, {"path": search["id"], "kind": "click"})
    assert not apply_action(snapshot.targets, {"path": search["id"], "kind": "text", "value": 5})


def test_a_disabled_or_hidden_widget_takes_no_action(qapp):
    page = QWidget()
    layout = QVBoxLayout(page)
    off, gone = QLineEdit(), QLineEdit()
    layout.addWidget(off)
    layout.addWidget(gone)
    off.setEnabled(False)
    snapshot = Snapshot()
    snapshot.page_node(page)
    gone.hide()
    for box in (off, gone):
        assert not apply_action(snapshot.targets,
                                {"path": str(id(box)), "kind": "text", "value": "x"})
    assert off.text() == gone.text() == ""


def test_hidden_widgets_passwords_and_the_readings_gear_are_left_out(qapp):
    page = QWidget()
    layout = QVBoxLayout(page)
    shown, hidden, secret = QLabel("Shown"), QLabel("Hidden"), QLineEdit("hunter2")
    secret.setEchoMode(QLineEdit.EchoMode.Password)
    rich = QLabel("<b>Bold</b> &amp; plain")
    for widget in (shown, hidden, secret, rich):
        layout.addWidget(widget)
    hidden.hide()
    text = json.dumps(Snapshot().page_node(page))
    assert "Shown" in text and "Hidden" not in text and "hunter2" not in text
    assert "Bold & plain" in text and "<b>" not in text
    ship = gt.ShipSection()
    assert gt.GEAR_NAME not in json.dumps(Snapshot().page_node(ship))


def test_the_telemetry_tabs_read_their_bars_rose_and_lights(drawer):
    ship = dataclasses.replace(SHIP, shield_faces=(0.9, 0.8, 0.3, 0.1))
    drawer.set_telemetry(gt.STATUS_LIVE, TelemetrySnapshot(ship, PLAYER, GAME))
    node = Snapshot(drawer.colors).page_node(drawer.tablet_pages()["ship"])
    text = json.dumps(node)
    assert "Gladius" in text
    [rose] = _find(node, t="rose")
    assert [arc[2] for arc in rose["arcs"]] == [0.9, 0.8, 0.3, 0.1]
    bars = [bar for bar in _find(node, t="bar") if bar["level"] is not None]
    assert bars and all(bar["color"].startswith("#") for bar in bars)


def test_the_warning_lights_are_a_grid_of_nothing_else(drawer):
    """That is how the page knows them: it has them fill the row, each as wide
    as the next, as the drawer does. As any other grid's, each light was only
    as wide as its name."""
    from src.utils.sc_telemetry import ANNUNCIATORS, LIGHT_NOMINAL

    ship = dataclasses.replace(SHIP, lights=tuple((name, LIGHT_NOMINAL) for name in ANNUNCIATORS))
    drawer.set_telemetry(gt.STATUS_LIVE, TelemetrySnapshot(ship, PLAYER, GAME))
    node = Snapshot(drawer.colors).page_node(drawer.tablet_pages()["ship"])
    [lights] = [grid for grid in _find(node, t="grid")
                if any("pill" in cell["n"] for cell in grid["cells"])]
    assert [(cell["r"], cell["c"], cell["n"]["text"]) for cell in lights["cells"]] == [
        (i // gt.LIGHTS_PER_ROW, i % gt.LIGHTS_PER_ROW, name)
        for i, name in enumerate(ANNUNCIATORS)]
    assert all("pill" in cell["n"] for cell in lights["cells"])
    files = sco_tablet.page_files()
    assert b'"grid lights"' in files["/tablet.js"] and b".lights .pill" in files["/tablet.css"]


def test_the_ship_tab_shows_its_top_view_and_the_makers_logo(drawer):
    """A ship with a top view sends its picture's address, and a maker
    theme's header its logo and name; both are files the server hands out."""
    ship = dataclasses.replace(SHIP, class_name="AEGS_Gladius", shield_faces=(1, 1, 1, 1))
    drawer.set_telemetry(gt.STATUS_LIVE, TelemetrySnapshot(ship, PLAYER, GAME))
    drawer.apply_colors(OverlayColors.for_theme("aegis"))
    node = Snapshot(drawer.colors).page_node(drawer.tablet_pages()["ship"])
    [rose] = _find(node, t="rose")
    assert rose["top"] == "/img/ship_tops/aegs_gladius.webp"
    [maker] = _find(node, t="maker")
    assert maker["name"] == "Aegis Dynamics" and maker["logo"] == "/img/sco_logos/aegis.png"
    for url in (rose["top"], maker["logo"]):
        body, kind = sco_tablet.tablet_image(url[len("/img/"):])
        assert kind.startswith("image/") and body
    drawer.apply_colors(OverlayColors.for_theme("scle"))
    node = Snapshot(drawer.colors).page_node(drawer.tablet_pages()["ship"])
    assert not _find(node, t="maker")


@pytest.mark.parametrize("name", [
    "ship_tops/../../settings.webp", "ship_tops/aegs_gladius.png", "sco_logos/aegis.webp",
    "secrets/aegis.png", "ship_tops/no_such_ship.webp", "fonts/../ui.json", ""])
def test_only_the_bundled_pictures_and_fonts_are_handed_out(name):
    assert sco_tablet.tablet_image(name) is None


def test_the_meta_carries_a_maker_themes_heading_font(drawer):
    view = TabletView(drawer)
    assert view.meta(drawer.tablet_pages())["font"] is None
    drawer.apply_colors(OverlayColors.for_theme("drake"))
    font = view.meta(drawer.tablet_pages())["font"]
    assert font["family"] == "Teko" and font["url"] == "/img/fonts/Teko.ttf"
    body, kind = sco_tablet.tablet_image("fonts/Teko.ttf")
    assert kind == "font/ttf" and body


def test_the_hangar_lights_read_as_dots(drawer):
    node = Snapshot(drawer.colors).page_node(drawer.tablet_pages()["info"])
    dots = [part for part in _walk(node) if part.get("dot")]
    assert len(dots) == 5


def test_the_meta_names_each_tab_and_the_combined_one(drawer):
    view = TabletView(drawer)
    meta = view.meta(drawer.tablet_pages())
    names = [tab["name"] for tab in meta["tabs"]]
    assert names == [*(n for n in SECTION_ICONS if n != CONTROLS_TAB), COMBINED_TAB]
    combined = meta["tabs"][-1]
    assert combined["parts"] == ["ship", "player", "info"]
    assert combined["label"] == " + ".join(tr(f"sco.section_{n}") for n in combined["parts"])
    assert meta["colors"]["accent"] == drawer.colors.accent
    drawer.set_sections(["minerals", "info"])
    assert COMBINED_TAB not in [tab["name"] for tab in view.meta(drawer.tablet_pages())["tabs"]]


def test_the_page_files_are_bundled():
    files = sco_tablet.page_files()
    assert b"/tablet.js" in files["/"] and b"/tablet.css" in files["/"]
    assert b"/state" in files["/tablet.js"] and b"/action" in files["/tablet.js"]


def test_the_page_asks_for_full_screen():
    """Opened from a home screen the page is full screen (its manifest), and in
    a browser the first tap or the button beside the tabs makes it so."""
    files = sco_tablet.page_files()
    assert b'href="/manifest.webmanifest"' in files["/"]
    assert b'id="full"' in files["/"]
    manifest = json.loads(files["/manifest.webmanifest"])
    assert manifest["display"] == "fullscreen" and manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        assert files[icon["src"]].startswith(b"\x89PNG")
    assert b"requestFullscreen" in files["/tablet.js"]


def test_the_page_zooms_with_buttons_and_a_pinch():
    """The tabs bar has - and + beside full screen, named in the selected
    language, and the page takes a two-finger pinch itself."""
    files = sco_tablet.page_files()
    assert b'id="zoomout"' in files["/"] and b'id="zoomin"' in files["/"]
    assert b"touchmove" in files["/tablet.js"] and b"scoTablet.zoom" in files["/tablet.js"]
    for key in ("sco.tablet_zoom_in", "sco.tablet_zoom_out"):
        assert tr(key) != key


def test_the_page_does_not_wait_long_for_an_answer():
    """Nothing listens on the port once Smart Citizen is closed, and Windows'
    firewall then says nothing at all, so the page sat on its old readings
    until the browser gave up, 21 seconds or more later. Every request has a
    limit of its own, and a program that is closing stays for the next one."""
    script = sco_tablet.page_files()["/tablet.js"].decode("utf-8")
    numbers = dict(re.findall(r"const (\w+) = (\d+);", script))
    assert script.count("fetch(") == 1 and "signal: limit.signal" in script
    assert int(numbers["ANSWER_MS"]) <= 5000
    assert int(numbers["POLL_MS"]) < GOODBYE_S * 1000


def test_the_line_that_smart_citizen_is_gone_stays_in_view():
    """It is part of the block that stays on top, with the tabs. Between the
    tabs and the page it scrolled away, so nobody far down a long list saw
    it. The readings, which are old then, are dimmed."""
    files = {path: data.decode("utf-8") for path, data in sco_tablet.page_files().items()
             if not path.endswith(".png")}
    assert re.search(r'<div id="top">\s*<header id="bar">.*</header>\s*'
                     r'<div id="lost" hidden></div>\s*</div>\s*<main id="page">',
                     files["/"], re.DOTALL)
    assert re.search(r"#top \{[^}]*position: sticky; top: 0;", files["/tablet.css"])
    assert "#page.old {" in files["/tablet.css"]
    assert 'classList.toggle("old"' in files["/tablet.js"]


def _ask(port, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"}
    connection.request(method, path, body=body, headers=headers)
    answer = connection.getresponse()
    data = answer.read()
    connection.close()
    return answer.status, data


@pytest.fixture
def view(drawer):
    view = TabletView(drawer)
    view.start(0)
    yield view
    view.stop()


def test_a_tablet_sees_a_tab_and_its_tap_lands_on_the_gui_thread(view, drawer):
    port = view._server.port
    _ask(port, "GET", "/state?v=0&tabs=minerals")       # the tablet asks for Minerals
    view.publish()
    status, body = _ask(port, "GET", "/state?v=0&tabs=minerals")
    assert status == 200
    node = json.loads(body)["tabs"]["minerals"]
    [search] = _find(node, t="edit")
    action = json.dumps({"tab": "minerals", "path": search["id"], "kind": "text",
                         "value": "quan"})
    assert _ask(port, "POST", "/action", action)[0] == 204
    assert pump_until(lambda: drawer._mineral_search.text() == "quan")


def test_only_the_tabs_a_tablet_shows_are_read(view, drawer, monkeypatch):
    read = []
    real = Snapshot.page_node
    monkeypatch.setattr(Snapshot, "page_node",
                        lambda self, page: read.append(page) or real(self, page))
    view.publish()
    assert read == []                                   # nobody watching
    _ask(view._server.port, "GET", "/state?v=0&tabs=ship")
    view.publish()
    assert read == [drawer.tablet_pages()["ship"]]
    assert view.watching() == 1


def test_a_tablet_opening_a_tab_does_what_showing_it_does(view, drawer):
    asked = []
    drawer.commodity_refresh_requested.connect(lambda force: asked.append(force))
    _ask(view._server.port, "GET", "/state?v=0&tabs=commodity")
    view.publish()
    view.publish()                                      # once, not on every read
    assert asked == [False]


def test_watching_is_announced_when_it_changes(view):
    counts = []
    view.watching_changed.connect(counts.append)
    view.publish()
    _ask(view._server.port, "GET", "/state?v=0&tabs=info")
    view.publish()
    view.publish()
    assert counts == [1]


def test_stop_closes_the_port(drawer):
    view = TabletView(drawer)
    view.start(0)
    assert view.running and view.address().startswith("http://")
    view.stop()
    assert not view.running and view.watching() == 0


# -- the Overlay tab's Tablet view box ----------------------------------------

def test_the_box_saves_its_switch_and_shows_the_address(qapp, english_ui, tmp_profile):
    from src.gui.overlay_tab_widgets import TabletViewBox
    from src.utils.settings import AppSettings

    assert AppSettings.get_sco_tablet_view() is False
    box = TabletViewBox()
    toggled = []
    box.toggled.connect(toggled.append)
    assert box.summary() == tr("overlay.tablet_summary_off")
    box.switch.setChecked(True)
    assert AppSettings.get_sco_tablet_view() is True and toggled == [True]
    assert box.summary() == tr("overlay.tablet_waiting")
    box.set_serving("http://192.168.1.20:8765", 2)
    assert box.summary() == "http://192.168.1.20:8765"
    assert box.address.text() == "http://192.168.1.20:8765"
    assert box.watching.text() == tr("overlay.tablet_watching", count=2)
    assert not box.qr.pixmap().isNull()
    box.copy.click()
    assert QApplication.clipboard().text() == "http://192.168.1.20:8765"
    box.set_serving(error="Address already in use")
    assert "Address already in use" in box.summary()
    assert AppSettings.SCO_TABLET_VIEW in AppSettings.PROFILE_EXCLUDE_KEYS


def test_the_qr_code_reads_back_as_the_address(qapp):
    from src.gui.overlay_tab_widgets import qr_pixmap

    image = qr_pixmap("http://192.168.1.20:8765", 132).toImage()
    assert image.width() == image.height() == 132
    colors = {image.pixelColor(x, y).name() for x in range(0, 132, 3) for y in range(0, 132, 3)}
    assert colors == {"#000000", "#ffffff"}


def test_main_window_serves_only_while_the_overlay_runs_with_the_switch_on(
        qapp, english_ui, tmp_profile, drawer, monkeypatch):
    from src.gui.main_window import MainWindow
    from src.gui.overlay_tab import OverlayTab
    from src.utils.settings import AppSettings

    # Any free port of this PC alone, not 8765 on every interface.
    real_start = sco_tablet.TabletServer.start
    monkeypatch.setattr(sco_tablet.TabletServer, "start",
                        lambda self, *args, **kwargs: real_start(self, 0, host="127.0.0.1"))

    class Window(QObject):                              # the view's Qt parent
        _sync_tablet_view = MainWindow._sync_tablet_view

    window = Window()
    window.overlay_tab = OverlayTab()
    window._sco_overlay = MagicMock(drawer=drawer)
    window._sco_overlay.is_running.return_value = True
    window._tablet_view = None
    sync = window._sync_tablet_view

    sync()                                              # the switch is off
    assert window._tablet_view is None
    window.overlay_tab.tablet_box.switch.setChecked(True)   # saves the setting
    assert AppSettings.get_sco_tablet_view()
    sync()
    assert window._tablet_view.running
    assert window.overlay_tab.tablet_box.address.text().startswith("http://")
    window._sco_overlay.is_running.return_value = False
    sync()
    assert not window._tablet_view.running
    assert window.overlay_tab.tablet_box.summary() == tr("overlay.tablet_waiting")
    window._sco_overlay.is_running.return_value = True
    sync()
    assert window._tablet_view.running                  # the same view, again
    window.overlay_tab.tablet_box.switch.setChecked(False)
    sync()
    assert not window._tablet_view.running
