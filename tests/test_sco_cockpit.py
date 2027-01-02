"""4.1.0: the cockpit, a page for each thing a player does, on a tablet and, with
Enable tablet tabs on overlay on, in the overlay drawer.

``src/gui/sco_cockpit.py`` makes a page once, as a tree of parts.
``assets/tablet/cockpit.js`` (run here in Qt's JavaScript engine) and ``Canvas`` in
``src/gui/sco_cockpit_page.py`` both draw it. Then the drawer with the pages as its
tabs, Auto switch, and a tablet's tap all the way to the game and back, against
``fake_game.FakeGame``.
"""
import http.client
import itertools
import json
import math
import random
import re
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QByteArray, QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import (
    QColor, QFontMetricsF, QGuiApplication, QHelpEvent, QImage, QMouseEvent, QPainter, QPen,
    QWheelEvent,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QAbstractSlider, QApplication, QLabel, QToolTip, QWidget

from src.gui import sco_cockpit, sco_cockpit_page as pages, sco_overlay, sco_tablet
from src.gui.main_window import MainWindow
from src.gui.sco_cockpit import FIGHT, FOOT, PAGE_OF_MODE, PAGES, Cockpit, Doing
from src.gui.sco_controls import REPEAT_S, TOGGLED_S
from src.gui.sco_icons import ICONS, icon_path, svg_path
from src.gui.sco_overlay import (
    COCKPIT_FOR, CONTROLS_TAB, SECTION_ICONS, BlueprintDrawer, OverlayColors, decode_signature,
)
from src.gui.sco_scale import draw_at
from src.gui.sco_telemetry import READINGS, STATUS_LIVE, STATUS_WAITING, reading_id
from src.utils import i18n
from src.utils.game_controls import ACTIONS, CIG_BUGS, OFF, OFF_AGAIN, STATED, TOGGLED
from src.utils.i18n import tr
from src.utils.mining_catalog import CraftingIndex, MineralInfo
from src.utils.sc_telemetry import (
    ANNUNCIATORS, LIGHT_MAJOR, LIGHT_MINOR, LIGHT_NOMINAL, LIGHT_OFF, POWER_SYSTEMS, ContractInfo,
    Gun, PlayerState, ShipState, TelemetrySnapshot,
)
from src.utils.sco_scale import (
    BIG_LINE, COCKPIT_LONG, COCKPIT_LYING, COCKPIT_NARROW, COCKPIT_SHORT, DRAWN_STEP, KEY, LAMP,
    LEAST_DRAWN, LEAST_NAME, cockpit_scale, cockpit_shape, keys_across, name_size,
)
from src.utils.resource_path import get_resource_path
from src.utils.sco_themes import LOGOS_DIR, MAKER_LOGOS, THEME_CHOICES
from src.utils.settings import AppSettings
from src.utils.tablet_server import LATE_S
from tests.event_loop import pump_until
from tests.fake_game import FakeGame
from tests.real_font import real_font
from tests.test_game_controls import Reading
from tests.layout_languages import LAYOUT_LANGUAGES

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parent.parent
TABLET = REPO / "assets/tablet"
LANGUAGES = sorted(path.parent.name for path in (REPO / "languages").glob("*/ui.json"))
FIGHTING = ("gimbals", "staggered", "precision", "lag", "single", "fade")

# A ship over a planet with everything a page can show, as the game sends it.
SHIP = ShipState(
    name="Cutlass Black", class_name="DRAK_Cutlass_Black", manufacturer="Drake Interplanetary",
    master_mode="scm", master_spooled=True, speed=212.4, g_force=1.12, shields=0.85,
    shield_faces=(0.92, 0.88, 0.97, 0.41), hull=0.93, hydrogen_fuel=0.72, quantum_fuel=0.2,
    boost=0.85, lights=tuple((name, LIGHT_NOMINAL) for name in ANNUNCIATORS), landed=False,
    gear="retracted", lights_on=True, doors_locked=False, doors_open=True, decoys=24, noise=8,
    power=tuple((name, name != "gravity_generators") for name in POWER_SYSTEMS),
    quantum_state="traveling", quantum_destination="Hurston", quantum_eta_s=214.0,
    quantum_spool=0.0, quantum_calibration=0.68, quantum_distance_m=41_200_000.0,
    altitude_m=1840.0, ground_m=1610.0, vertical_speed=-3.4, heading=99.0, vtol="retracted",
    wings="deployed",
    switches=(("esp", True), ("gravity", True), ("gsafe", True), ("limiter", False),
              ("proximity", False), ("decoupled", False),
              ("cruise", True), ("night", False),
              *((name, name == "gimbals") for name in FIGHTING)),
    guns=(Gun("KLWE_LaserRepeater_S3_902296844062", True, True),
          Gun("BEHR_BallisticCannon_S3_902296844070", True, False)), gun_group="All Weapons")
SPACE = replace(SHIP, altitude_m=None, ground_m=None, vertical_speed=None, heading=None)
JUMP = replace(SPACE, master_mode="nav")            # the game goes on sending the guns in NAV
IDLE = replace(SHIP, quantum_state="idle")                  # out of a jump
HIT = replace(SHIP, lights=(("HIT", LIGHT_MAJOR),))         # shot at
# With all of what the game does not do on, which it reads right.
BUGGED = replace(SHIP, doors_locked=True, switches=tuple(
    (name, on or name in CIG_BUGS) for name, on in SHIP.switches))
# One the app does not know, so it can have the gear for mining and for salvage.
ANY = replace(IDLE, class_name="NEWM_Ship")
# A small ship with one shield, no guns, no VTOL and nothing else to switch.
PLAIN = replace(SPACE, name="Nomad", class_name="CNOU_Nomad", shield_faces=(0.66,), guns=(),
                gun_group="", vtol=None, wings=None, decoys=None, noise=None, doors_open=None,
                doors_locked=None, quantum_state="idle", quantum_destination="",
                switches=(("gsafe", True), ("night", False)))
# One that sends next to nothing.
BARE = ShipState(class_name="XIAN_Nox")
PLAYER = PlayerState(
    name="Tester", wallet=184_250, location=("Stanton", "Crusader", "Orison"),
    jurisdiction="Crusader Industries", armistice=False, operator_mode="combat",
    locomotion="seated", vitals=(("health", 0.92), ("oxygen", 0.97), ("thirst", 0.2)),
    body_temperature=36.8, heart_rate=78.0, gravity=1.0, breathable=True,
    outside_temperature=21.0, radiation=0.0, crime_stat=2,
    contract=ContractInfo("Clear the Comm Array", "Hurston Security", "Restart the uplink", 2, 5))
WALKING = replace(PLAYER, locomotion="on_foot", operator_mode=None)
# At a station, where the game has only how far down it is to the pad.
STATION = replace(SPACE, ground_m=4.0)
SCENES = {"planet": (SHIP, PLAYER), "space": (SPACE, PLAYER), "plain": (PLAIN, PLAYER),
          "station": (STATION, PLAYER), "jump": (JUMP, replace(PLAYER, operator_mode="quantum")),
          "bare": (BARE, PlayerState(locomotion="seated")), "foot": (None, WALKING),
          "lost": (None, PlayerState(locomotion="on_foot"))}


def doing(mode) -> PlayerState:
    return replace(PLAYER, operator_mode=mode)


@pytest.fixture
def drawer(qapp, english_ui, tmp_profile):
    drawer = BlueprintDrawer()
    drawer.set_catalog({"Tungsten": MineralInfo("Tungsten", "Uncommon", ("Yela", "Daymar"))},
                       CraftingIndex())
    yield drawer
    drawer.deleteLater()


def feed(drawer, ship=SHIP, player=PLAYER):
    drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(ship, player))
    return drawer


def cockpit(drawer, presses=True) -> Cockpit:
    return Cockpit(drawer, presses, lambda folder, path: f"/{folder}/{Path(path).name}")


def walk(node):
    """Every part, panel, line and key of a tree."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, (list, tuple)):
        for each in node:
            yield from walk(each)


def keys_of(*trees) -> list:
    return [node for node in walk(trees) if "control" in node]


def presses_of(key) -> list:
    """What a press on *key* can ask for."""
    return [(key["control"], choice) for choice in key.get("ends", (key.get("choice"),))]


def texts_of(*trees) -> list:
    """Everything a player reads on them."""
    said = []
    for node in walk(trees):
        said += [node[name] for name in ("text", "name", "title", "aside", "unit", "small", "to",
                                         "state", "says") if isinstance(node.get(name), str)]
        said += [text for text, _state in node.get("lamps", ())]
        said += [face[1] for face in node.get("faces", ())]
    return [text for text in said if text]


def part(tree, **want) -> dict:
    """The one part of *tree* that has all of *want*."""
    [found] = [node for node in walk(tree) if all(node.get(k) == v for k, v in want.items())]
    return found


# -- what is on a page -------------------------------------------------------------------

class TestThePages:
    @pytest.mark.parametrize("scene", SCENES)
    @pytest.mark.parametrize("presses", [True, False])
    def test_each_is_made_of_parts_that_both_can_draw(self, drawer, scene, presses):
        """Whatever the game sends or leaves out, with every text there is."""
        made = cockpit(feed(drawer, *SCENES[scene]), presses)
        for name in PAGES:
            page, strip = made.page(name), made.strip(name)
            json.dumps((page, strip))                           # a tablet gets it as this
            for node in walk((page, strip)):
                if "t" in node:
                    assert node["t"] in pages.PARTS
                if node.get("icon"):
                    assert node["icon"] in ICONS
                if "control" in node:
                    for control, choice in presses_of(node):
                        assert choice in ACTIONS[control]
            for text in texts_of(page, strip):
                assert not text.startswith("sco."), text
                assert "None" not in text and "{" not in text, text
            assert presses or not keys_of(page, strip)

    def test_every_control_is_on_one_of_them(self, drawer):
        """Each of the game's actions Smart Citizen can ask for, but for Flight, which a
        ship without guns goes back to."""
        everything = set()
        for ship, player in ((ANY, doing("refuel")), (replace(ANY, master_mode="nav"), PLAYER),
                             (None, WALKING)):
            made = cockpit(feed(drawer, ship, player))
            for key in keys_of([made.page(name) for name in PAGES], made.strip("flight")):
                everything |= set(presses_of(key))
        assert everything == {(control, choice) for control, choices in ACTIONS.items()
                              for choice in choices} - {("operator", "flight")}

    def test_no_two_things_on_a_page_look_the_same(self, drawer):
        """Left and Right had one icon, and so had four of the flight assists and the
        tabs. Every one there is, is on a page."""
        used = set()
        for ship, player in ((IDLE, PLAYER), (JUMP, PLAYER), (None, WALKING)):
            made = cockpit(feed(drawer, ship, player))
            for name in PAGES:
                looks = {}
                for key in keys_of(made.page(name)):
                    if key.get("icon"):
                        # Left and Right are there for the focus and for the modifiers.
                        looks.setdefault(key["icon"], set()).add(key["name"])
                looks.pop("module", None)               # three, with their numbers
                assert {icon: names for icon, names in looks.items() if len(names) > 1} == {}
                used |= set(looks)
        assert used | {"module", "readings"} == set(ICONS) - set(PAGES)

    def test_a_page_about_a_ship_says_why_there_is_none(self, drawer):
        made = cockpit(feed(drawer, None, WALKING))
        for name in PAGES:
            assert made.page(name).get("says", "") == (
                "" if name == FOOT else tr("sco.telemetry_no_ship"))
        assert made.strip("flight") == {"title": None, "modes": []}
        drawer.set_telemetry(STATUS_WAITING, None)
        made = cockpit(drawer)
        assert {made.page(name)["says"] for name in PAGES} == {
            tr("sco.telemetry_waiting_game")}

    def test_flight(self, drawer):
        page = cockpit(feed(drawer)).page("flight")
        assert part(page, name="Speed")["text"] == "212"
        assert part(page, name="Altitude") == {
            "t": "figure", "text": "1,840", "unit": "m", "name": "Altitude"}
        assert part(page, name="Above ground")["text"] == "1,610 m"
        assert part(page, name="Vertical speed")["text"] == "-3.4 m/s"
        assert part(page, t="tape")["at"] == 99.0
        assert part(page, t="gauge", name="Hull") == {
            "t": "gauge", "name": "Hull", "level": 0.93, "text": "93 %", "look": ""}
        assert part(page, t="gauge", name="Quantum")["look"] == "bad"
        assert [name for name, _state in part(page, t="lamps")["lamps"]] == list(ANNUNCIATORS)

    def test_in_space_there_is_no_height(self, drawer):
        """The shields' total has its place there. Near a planet and at a station it is a bar,
        among the others."""
        page = cockpit(feed(drawer, SPACE)).page("flight")
        assert not [node for node in walk(page) if node.get("t") == "tape"]
        assert not {"Altitude", "Above ground", "Vertical speed"} & set(texts_of(page))
        for ship, how in ((SPACE, "figure"), (SHIP, "gauge"), (STATION, "gauge")):
            shields = [node for node in walk(cockpit(feed(drawer, ship)).page("flight"))
                       if node.get("name") == "Shields" and node.get("t") in ("figure", "gauge")]
            assert [(node["t"], node["text"]) for node in shields] == [(how, "85 %")]

    @pytest.mark.parametrize("presses", [False, True])
    def test_a_ship_without_a_speed_limiter_has_no_panel_for_it(self, drawer, presses):
        """Lower and Higher were left there by themselves."""
        for ship, there in ((SHIP, True), (PLAIN, False)):
            page = cockpit(feed(drawer, ship), presses).page("flight")
            assert ("Speed limiter" in {panel.get("title") for panel in walk(page)}) is there

    @pytest.mark.parametrize("metres, says", [
        (0.0, ("0", "m")), (9_999.0, ("9,999", "m")), (10_000.0, ("10.0", "km")),
        (-42.0, ("-42", "m")), (151_300.0, ("151.3", "km")), (None, (None, None))])
    def test_a_height(self, metres, says):
        assert sco_cockpit.height_text(metres) == says

    @pytest.mark.parametrize("faces, angles", [
        ((0.9, 0.8, 0.7, 0.6), [0, 180, 270, 90]), ((0.5,), [0]), ((0.5, 0.4), [0, 180])])
    def test_a_shield_face_is_where_the_ship_has_it(self, drawer, faces, angles):
        """Four are front, back, left and right, and the page counts from the
        bow, clockwise."""
        rose = part(cockpit(feed(drawer, replace(SHIP, shield_faces=faces))).page("flight"),
                    t="rose")
        assert [face[3] for face in rose["faces"]] == angles
        assert [face[0] for face in rose["faces"]] == list(faces)
        assert rose["top"] == "/ship_tops/drak_cutlass_black.webp"
        without = part(cockpit(feed(drawer, replace(SHIP, class_name="NONE_Such"))).page("flight"),
                       t="rose")
        assert without["top"] == "" and without["total"] == "85 %"

    def test_the_guns(self, drawer):
        page = cockpit(feed(drawer)).page("flight")
        guns = [node for node in walk(page) if node.get("t") == "gun"]
        assert [gun["name"] for gun in guns] == ["Laser Repeater S3", "Ballistic Cannon S3"]
        assert [state for _word, state in guns[1]["lamps"]] == [LIGHT_NOMINAL, LIGHT_OFF]
        assert "1 of 2 ready" in texts_of(page)
        assert "Group: All Weapons, 24 decoys, 8 noise" in texts_of(page)
        assert "Weapons" not in [node.get("title") for node in walk(
            cockpit(feed(drawer, PLAIN)).page("flight"))]

    def test_guns_of_a_kind_are_on_one_line(self, drawer):
        """A light is yellow with only some of them. One without power is not ready."""
        repeater, cannon = "KLWE_LaserRepeater_S3_90229684406{}", "BEHR_BallisticCannon_S3_{}000000"
        page = cockpit(feed(drawer, replace(SHIP, guns=(
            Gun(repeater.format(2), True, True), Gun(cannon.format(3), False, False),
            Gun(repeater.format(4), True, False), Gun(cannon.format(5), False, True))))
        ).page("flight")
        assert [(node["number"], node["name"], [state for _word, state in node["lamps"]])
                for node in walk(page) if node.get("t") == "gun"] == [
                    ("2\u00d7", "Laser Repeater S3", [LIGHT_NOMINAL, LIGHT_MINOR]),
                    ("2\u00d7", "Ballistic Cannon S3", [LIGHT_OFF, LIGHT_OFF])]
        assert part(page, title="Weapons")["aside"] == "1 of 4 ready"

    @staticmethod
    def last_line(drawer, ship, presses=True) -> dict:
        """The panels of Flight's last line by their titles, and how wide each is."""
        return {panel["title"]: panel["wide"] for panel in cockpit(
            feed(drawer, ship), presses).page("flight")["lines"][-1]["panels"]}

    def test_what_it_fires_with_and_the_drive_have_one_place(self, drawer):
        """It fires in SCM and jumps in NAV, where the game goes on sending the guns. A ship
        with nothing to fire has the drive there in both."""
        assert JUMP.guns and list(self.last_line(drawer, JUMP)) == [
            "Flight assists", "Speed limiter", "Quantum drive"]
        for ship in (SPACE, replace(SPACE, master_mode=None, master_spooled=None)):  # a vehicle
            assert list(self.last_line(drawer, ship)) == [
                "Flight assists", "Speed limiter", "Fire settings", "Weapons"]
        assert "Quantum drive" not in self.last_line(drawer, replace(SPACE, guns=()))
        for mode in ("scm", "nav"):
            assert list(self.last_line(drawer, replace(PLAIN, master_mode=mode))) == [
                "Flight assists", "Quantum drive"]

    @pytest.mark.parametrize("presses", [False, True])
    def test_that_place_is_as_wide_in_both(self, drawer, presses):
        """Or the keys beside it would move with every jump. One of the two that is there by
        itself has all of it."""
        scm, nav = (self.last_line(drawer, ship, presses) for ship in (SPACE, JUMP))
        place = [scm.pop("Fire settings"), scm.pop("Weapons")]
        assert nav.pop("Quantum drive") == place and nav == scm
        fires_nothing = tuple(one for one in SPACE.switches if one[0] not in FIGHTING)
        guns = self.last_line(drawer, replace(SPACE, switches=fires_nothing), presses)
        assert guns["Weapons"] == place
        fire, drive = (self.last_line(drawer, replace(ship, guns=()), presses)
                       for ship in (SPACE, JUMP))
        assert fire["Fire settings"] == drive["Quantum drive"] and len(fire["Fire settings"]) == 2

    def test_a_panel_has_those_with_it_that_have_its_place_by_turns(self, drawer):
        """For the overlay alone, which leaves the room that either needs. A tablet is not sent
        what it does not show."""
        def turns(ship, asked=True) -> dict:
            page = cockpit(feed(drawer, ship)).page("flight", turns=asked)
            return {one["title"]: [other["title"] for other in one["instead"]]
                    for line in page["lines"] for one in line["panels"] if one.get("instead")}

        assert turns(SPACE) == {"Fire settings": ["Quantum drive"]}
        assert turns(JUMP) == {"Quantum drive": ["Fire settings", "Weapons"]}
        assert not any(turns(replace(PLAIN, master_mode=mode)) for mode in ("scm", "nav"))
        assert "instead" not in json.dumps([
            cockpit(feed(drawer, ship)).page("flight") for ship in (SPACE, JUMP)])

    def test_that_place_goes_on_a_line_of_its_own_whole(self, drawer):
        """In a window too narrow for the last line: also without a speed limiter before it."""
        def first(ship) -> int:
            return cockpit(feed(drawer, ship)).page("flight")["lines"][-1]["first"]

        no_limiter = tuple(one for one in SPACE.switches if one[0] != "limiter")
        for ship in (SPACE, JUMP):
            assert first(ship) == 2 and first(replace(ship, switches=no_limiter)) == 1

    def test_a_block_with_long_words_has_a_wider_panel(self, drawer):
        """German has a word of twenty letters where English has twelve. In panels all alike
        each of its flight assists was in a row of its own."""
        def wide(language) -> list:
            i18n.set_language(language)
            return list(self.last_line(drawer, SPACE).values())

        assists, limiter, fire = wide("german")[:3]
        assert assists > fire > limiter and assists > wide("english")[0]

    def test_how_wide_the_letters_of_a_language_are(self):
        """A Cyrillic one is wider, and one of Chinese, Japanese or Korean takes two."""
        assert [sco_cockpit._letters(word) for word in ("Hydrogen", "\ubd80\uc2a4\ud2b8")] == [8, 6]
        assert sco_cockpit._letters("\u0412\u043e\u0434") == pytest.approx(3 * 1.15)

    def test_a_control_with_a_line_to_itself_widens_its_panel(self):
        """By its longest word with its icon beside it, where two others side by side need less."""
        two = sco_cockpit._breadth("Lower", "Higher")
        assert sco_cockpit._breadth("Lower", "Higher", wide="Speed limiter") == two
        assert sco_cockpit._breadth("Lower", "Higher", wide="Geschwindigkeitsbegrenzer") == two + 13

    def test_a_gun_with_a_long_name_leaves_the_others_their_room(self, drawer):
        """It goes on to another line instead."""
        def guns(letters) -> float:
            ship = replace(SPACE, guns=(Gun("x" * letters, True, True),))
            return self.last_line(drawer, ship)["Weapons"]

        assert guns(12) < guns(24) == guns(40)

    @pytest.mark.parametrize("ship, title, says", [
        (SHIP, "Weapons", "Group: All Weapons, 24 decoys, 8 noise"),
        (replace(SHIP, master_mode="nav"), "Quantum drive", "24 decoys, 8 noise"),
        (SPACE, "Weapons", "Group: All Weapons, 24 decoys, 8 noise"),
        (JUMP, "Quantum drive", "24 decoys, 8 noise"),
        (replace(PLAIN, decoys=24, noise=8), "Quantum drive", "24 decoys, 8 noise")])
    def test_the_decoys_are_at_the_end_of_that_place(self, drawer, ship, title, says):
        """In both modes, and nowhere else. Over a planet in NAV they were on no page."""
        page = cockpit(feed(drawer, ship)).page("flight")
        assert part(page, title=title)["kids"][-1] == {"t": "words", "text": says, "look": "hint"}
        assert [text for text in texts_of(page) if "decoys" in text] == [says]

    def test_the_starmap_is_with_the_landing_gear(self, drawer):
        """In SCM too, where the quantum drive does not show, which it was with."""
        for ship in (SPACE, JUMP):
            page = cockpit(feed(drawer, ship)).page("flight")
            [names] = [[key["name"] for key in node["keys"]] for node in walk(page)
                       if node.get("t") == "keys" and node["keys"][0]["control"] == "gear"]
            assert names[-2:] == ["Starmap", "Doors locked"]

    def test_a_quantum_jump(self, drawer):
        """On Flight, beside the ship's own readings. It had a tab of its own."""
        page = cockpit(feed(drawer, JUMP)).page("flight")
        assert part(page, t="jump") == {"t": "jump", "to": "Hurston", "state": "Traveling"}
        assert part(page, name="Arrives in")["text"] == "3 min 34 s"
        # Low as it fills, which is no warning.
        assert part(page, name="Spool")["look"] == ""
        page = cockpit(feed(drawer, PLAIN)).page("flight")
        assert part(page, t="jump") == {"t": "jump", "to": "Idle", "state": ""}
        assert "Arrives in" not in texts_of(page)

        def panel(presses=True) -> list:
            return [[key["name"] for key in walk(node) if "choice" in key]
                    for node in walk(cockpit(drawer, presses).page("flight"))
                    if node.get("title") == "Quantum drive"]

        # With its readings hidden the key is there, and without that there is no panel.
        assert panel() == [["Engage quantum"]] and panel(False) == [[]]
        [rows] = [rows for group, _key, rows in READINGS["ship"] if group == "quantum"]
        drawer.set_hidden_readings({reading_id("ship", "quantum", row[0]) for row in rows})
        assert panel() == [["Engage quantum"]] and panel(False) == []

    def test_the_last_scans(self, drawer):
        feed(drawer)
        assert "Nothing scanned yet" in texts_of(cockpit(drawer).page("mining"))
        drawer.set_scan_decoder(False)
        assert "Last scan" not in texts_of(cockpit(drawer).page("mining"))
        drawer.note_scan(3170, decode_signature(3170), False)
        drawer.note_scan(7740, decode_signature(7740), True)
        drawer.note_scan(7740, decode_signature(7740), True)    # the same one again
        drawer.note_scan(77, [], False)                         # nothing any deposit has
        page = cockpit(drawer).page("mining")
        assert part(page, t="figure")["text"] == "2 × Tungsten"
        assert part(page, t="figure")["name"] == "Signature 7,740, one of your target minerals"
        assert part(page, name="Where it is found")["text"] == "Yela, Daymar"
        assert part(page, name="Before that")["text"] == "1 × Quantainium"

    def test_on_foot(self, drawer):
        made = cockpit(feed(drawer, None, WALKING))
        page = made.page(FOOT)
        assert made.strip(FOOT) == {
            "title": {"text": "Orison", "small": "Crusader, Stanton", "logo": "", "white": False},
            "modes": []}
        assert part(page, name="Thirst")["look"] == "bad"
        assert part(page, name="CrimeStat") == {
            "t": "fact", "name": "CrimeStat", "text": "2", "look": "bad"}
        assert "Wallet 184,250 aUEC" in texts_of(page)
        assert part(page, name="Done")["text"] == "2 of 5 objectives"
        emotes = [key["name"] for key in keys_of(page) if key["control"] == "emote"]
        assert len(emotes) == 34 and emotes == sorted(emotes)
        # With nothing to press the wallet is among the readings.
        assert part(cockpit(drawer, False).page(FOOT), name="Wallet")["text"] == "184,250 aUEC"

    def test_a_number_that_fits_several_things_is_no_headline(self, drawer):
        """12,000 filled the page with one big sentence."""
        drawer.note_scan(12_000, decode_signature(12_000), False)
        page = cockpit(feed(drawer, SHIP, doing("mining"))).page("mining")
        assert [part["name"] for part in walk(page) if part.get("t") == "figure"] == []
        read = [(part["text"], part["look"]) for part in walk(page) if part.get("t") == "words"]
        assert read[:4] == [
            ("6 × Salvage", "mid"), ("3 × ROC Mineable (surface only)", "mid"),
            ("4 × FPS Mineable (surface only)", "mid"), ("Signature 12,000", "hint")]
        drawer.note_scan(3170, decode_signature(3170), False)
        page = cockpit(drawer).page("mining")
        assert part(page, name="Before that")["text"] == (
            "6 × Salvage, 3 × ROC Mineable (surface only), 4 × FPS Mineable (surface only)")

    def test_a_frame_that_one_tab_has_and_the_other_not_yet(self, drawer):
        """The drawer's tabs get each one in turn. A page goes by its own tab's."""
        feed(drawer, None, WALKING)
        drawer.ship.set_state(None)
        assert cockpit(drawer).page(FOOT)["lines"]
        feed(drawer)
        drawer.player.set_state(None)
        assert cockpit(drawer).page("flight")["lines"]

    def test_the_strip(self, drawer):
        strip = cockpit(feed(drawer)).strip("flight")
        title = {"text": "Cutlass Black", "small": "", "white": True,
                 "logo": "/sco_logos/drake.png", "size": [187, 76], "light": ""}
        assert strip["title"] == title
        # The logo says the maker, so the name does not.
        named = cockpit(feed(drawer, replace(SHIP, name="Drake Cutlass Black")))
        assert [named.strip(name)["title"] for name in ("flight", "mining", "salvage")] == (
            [title] * 3)
        feed(drawer)
        mode, operator = strip["modes"]
        assert [(key["name"], key["on"]) for key in mode["keys"]] == [("SCM", True), ("NAV", False)]
        assert [key["choice"] for key in operator["keys"] if key["on"]] == ["combat"]
        assert [key["choice"] for key in operator["keys"] if key["asks"]] == ["quantum"]
        # Those it has the gear for: a tractor beam goes by the salvage mode.
        assert [key["choice"] for key in operator["keys"]] == [
            "combat", "scanning", "quantum", "salvage"]
        _mode, operator = cockpit(feed(drawer, ANY, doing("refuel"))).strip("flight")["modes"]
        assert {key["choice"]: key["opens"] for key in operator["keys"]} == PAGE_OF_MODE
        # A second press leaves one of these, and does nothing on the other two.
        assert {key["choice"]: key.get("again") for key in operator["keys"]} == {
            **dict.fromkeys(OFF_AGAIN, OFF), "combat": None, "quantum": None}
        # The one it is in, by the game's own keys, is there to be left.
        _mode, operator = cockpit(feed(drawer, SHIP, doing("refuel"))).strip("flight")["modes"]
        assert [key["choice"] for key in operator["keys"]][-2:] == ["salvage", "refuel"]
        feed(drawer)
        # Nobody may press: what it is in.
        [lit] = cockpit(drawer, False).strip("flight")["modes"]
        assert lit["lamps"] == [["SCM", LIGHT_NOMINAL], ["Combat", LIGHT_NOMINAL]]
        # A ship of a maker with no logo, and without master modes.
        ship = ShipState(class_name="NEWM_Ship", name="Ship", manufacturer="A New Maker")
        strip = cockpit(feed(drawer, ship)).strip("flight")
        assert strip["title"] == {"text": "Ship", "small": "", "logo": "", "white": False}
        assert [key["control"] for group in strip["modes"] for key in group["keys"]] == (
            ["operator"] * 5)

    def test_what_the_player_hid_is_hidden_here_too(self, drawer):
        """With the gear on the drawer's Ship and Player tabs."""
        scenes = (SHIP, PLAYER), (JUMP, PLAYER), (None, WALKING)
        full = [set(texts_of([cockpit(feed(drawer, *scene), False).page(name) for name in PAGES],
                             cockpit(drawer, False).strip(FOOT if scene[0] is None else "flight")))
                for scene in scenes]
        there = {"212", "93 %", "Hurston", "Cutlass Black", "Health", "184,250 aUEC", "Orison",
                 "Clear the Comm Array", "85 %"}
        assert there <= set().union(*full)
        hidden = {reading_id(tab, group, row) for tab in ("ship", "player")
                  for group, _key, rows in READINGS[tab] for row in [r[0] for r in rows] or [""]}
        drawer.set_hidden_readings(hidden)
        for (ship, player), before in zip(scenes, full):
            made = cockpit(feed(drawer, ship, player), False)
            left = set(texts_of([made.page(name) for name in PAGES]))
            assert not there & left
            assert made.strip("flight" if ship else FOOT)["title"] is None
            assert len(left) < len(before)
        # One of them alone.
        drawer.set_hidden_readings({"ship.speed.speed"})
        page = cockpit(feed(drawer)).page("flight")
        assert "Speed" not in texts_of(page) and "G-force" in texts_of(page)

    # Of Flight's, those that are the same wherever it is: the speed's, the shields' total (a bar
    # or a figure), the other levels, under the altitude, with the guns and the quantum drive's.
    SPEED = [("Speed", "212", "m/s"), ("G-force", "1.1 G", ""), ("Boost", "85 %", "")]
    SHIELDS = ("Shields", "85 %", "")
    LEVELS = [("Hull", "93 %", ""), ("Hydrogen", "72 %", ""), ("Quantum", "20 %", "bad")]
    ZONE = [("Zone", "Crusader Industries", ""), ("Armistice zone", "No", ""),
            ("CrimeStat", "2", "bad")]
    GUNS = ("", "Group: All Weapons, 24 decoys, 8 noise", "hint")
    DRIVE = [("", "Hurston", ""), ("Distance left", "41.2 Mm", ""),
             ("Arrives in", "3 min 34 s", ""), ("Spool", "0 %", ""), ("Calibration", "68 %", ""),
             ("", "24 decoys, 8 noise", "hint")]

    @pytest.mark.parametrize("name, scene, readings", [
        ("flight", "planet", [
            *SPEED, SHIELDS, *LEVELS, ("Altitude", "1,840", "m"), ("Above ground", "1,610 m", ""),
            ("Vertical speed", "-3.4 m/s", ""), ("State", "Flying", ""), *ZONE, GUNS]),
        ("flight", "space", [
            *SPEED, *LEVELS, SHIELDS, ("State", "Flying", ""), *ZONE, GUNS]),
        ("flight", "station", [
            *SPEED, SHIELDS, *LEVELS, ("Above ground", "4", "m"), ("State", "Flying", ""),
            *ZONE, GUNS]),
        ("flight", "jump", [
            *SPEED, *LEVELS, SHIELDS, ("State", "Flying", ""), *ZONE, *DRIVE]),
        (FOOT, "foot", [
            ("Health", "92 %", ""), ("Oxygen", "97 %", ""), ("Thirst", "20 %", "bad"),
            ("Heart rate", "78 bpm", ""), ("Body temperature", "36.8 °C", ""),
            ("Gravity", "1.00 G", ""), ("Air", "Breathable", "ok"), ("Outside", "21 °C", ""),
            ("Radiation", "0.00", ""), ("CrimeStat", "2", "bad"),
            ("", "Clear the Comm Array", "mid"), ("", "Restart the uplink", "plain"),
            ("", "Hurston Security", "hint"), ("Done", "2 of 5 objectives", "")]),
    ])
    def test_what_each_reading_says(self, drawer, name, scene, readings):
        page = cockpit(feed(drawer, *SCENES[scene])).page(name)
        assert [(node.get("name", ""), node.get("text", node.get("to")),
                 node.get("look", node.get("unit", ""))) for node in walk(page)
                if node.get("t") in ("fact", "words", "gauge", "figure", "jump")] == readings

    def test_the_readings_that_are_the_other_way(self, drawer):
        player = replace(WALKING, breathable=False, crime_stat=0, contract=replace(
            PLAYER.contract, done=None, ends_at_ms=1_000_000 + 90_000))
        drawer.set_telemetry(STATUS_LIVE, TelemetrySnapshot(None, player, game_time_ms=1_000_000))
        said = {node.get("name", ""): (node.get("text"), node.get("look"))
                for node in walk(cockpit(drawer).page(FOOT)) if node.get("t") in ("fact", "gauge")}
        assert said["Air"] == ("Not breathable", "bad") and said["CrimeStat"] == ("0", "ok")
        assert said["Done"] == ("0 of 5 objectives", "") and said["Ends in"][0] == "1 min 30 s"
        made = cockpit(feed(drawer, replace(JUMP, quantum_state="idle", quantum_destination=""),
                            replace(PLAYER, armistice=True)))
        page = made.page("flight")
        assert part(page, t="jump")["to"] == "Idle"
        assert part(page, name="Armistice zone")["text"] == "Yes"
        assert "Arrives in" not in texts_of(page)

    def test_flight_has_what_a_pilot_needs_as_they_take_off_and_land(self, drawer):
        """Doors were on a tab of the ship's own, and the gear on this one: "when i take off i
        may want landing gear or doors or request landing but because im in ship i don't have
        them". One has all of it now, that first."""
        page = cockpit(feed(drawer, ANY)).page("flight")
        keys = [key["control"] if "ends" in key else f"{key['control']}:{key['choice']}"
                for key in keys_of(page)]
        assert keys[8:12] == ["gear", "doors", "ship:landing", "lights"]
        assert {"power:on", "weapons:off", "engines:on", "shields:on", "gsafe", "proximity",
                "decoupled", "limiter", "limit:more", "night", "ship:ports"} <= set(keys)
        assert len(keys) == len(set(keys))

    def test_what_nobody_may_press_says_how_the_ship_stands(self, drawer):
        powered = dict(SHIP.power, weapons=False)
        made = cockpit(feed(drawer, replace(SHIP, power=tuple(powered.items()))), False)
        [power] = [panel for panel in walk(made.page("flight")) if panel.get("title") == "Power"]
        assert [(node["name"], node["text"], node["look"]) for node in walk(power)
                if node.get("t") == "fact"] == [
                    ("All", "On", "ok"), ("Weapons", "Off", ""), ("Engines", "On", "ok"),
                    ("Shields", "On", "ok")]
        lit = {name: state for node in walk(made.page("flight")) if node.get("t") == "lamps"
               for name, state in node["lamps"]}
        assert lit["Doors open"] == lit["Headlights"] == LIGHT_NOMINAL
        assert lit["Landing gear"] == lit["Doors locked"] == LIGHT_OFF

    @pytest.mark.parametrize("presses", [False, True])
    def test_every_reading_can_be_hidden_by_itself(self, drawer, presses):
        """It goes from every page that has it. With the controls on the ones that
        are a button too stay, since the ship is still flown with them."""
        # A contract that ran out in 1970: it says 0 s, whatever the clock does meanwhile.
        player = replace(PLAYER, vitals=(*PLAYER.vitals, ("hunger", 0.5)),
                         contract=replace(PLAYER.contract, ends_at_ms=1))
        scenes = ((SHIP, player), (SPACE, player), (JUMP, player),
                  (None, replace(player, locomotion="on_foot", operator_mode=None)))

        def everything():
            shown = []
            for scene in scenes:
                made = cockpit(feed(drawer, *scene), presses)
                shown += [(made.page(name), made.strip(name)) for name in PAGES]
            return json.dumps(shown)

        full, stays = everything(), set()
        ids = [reading_id(tab, group, row) for tab in ("ship", "player")
               for group, _key, rows in READINGS[tab] for row in [r[0] for r in rows] or [""]]
        for one in ids:
            drawer.set_hidden_readings({one})
            if everything() == full:
                stays.add(one)
        drawer.set_hidden_readings(set())
        assert everything() == full
        power = ("powerplants", "coolers", "life_support", "gravity_generators", "sensors",
                 "shield_emitters")
        # On none of the pages: the Battlestations loadout is on the Ship tab alone.
        loadout = ("source", "hull", "weapons", "guns", "missiles", "shield")
        not_there = {"player.header.name", "player.where.seat", "ship.shields.hp",
                     "ship.speed.top", *(f"ship.power.{name}" for name in power),
                     *(f"ship.loadout.{name}" for name in loadout)}
        buttons = {".".join(reading) for reading in sco_cockpit.READ_AS.values()}
        assert stays == (not_there | buttons if presses else not_there)

    def test_each_reading_id_it_goes_by_exists(self):
        source = Path(sco_cockpit.__file__).read_text(encoding="utf-8")
        ids = {tab: {(group, row) for group, _key, rows in READINGS[tab]
                     for row in ["", *(r[0] for r in rows)]} for tab in ("ship", "player")}
        asked = re.findall(r'picked\("(\w+)"(?:, "(\w+)")?', source)
        assert len(asked) > 15
        asked += [reading for _tab, *reading in sco_cockpit.READ_AS.values()]
        for group, row in asked:
            assert (group, row) in ids["ship"] | ids["player"], (group, row)

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_every_language_has_its_words(self, drawer, language):
        i18n.set_language(language)
        ui = json.loads((REPO / f"languages/{language}/ui.json").read_text(encoding="utf-8"))
        english = json.loads((REPO / "languages/english/ui.json").read_text(encoding="utf-8"))
        wanted = [name for name in english["sco"] if name.startswith("cockpit_")]
        wanted += [f"section_{name}" for name in PAGES]
        assert len(wanted) > 50
        for name in wanted:
            leaf = ui["sco"][name]
            text = leaf.get("ht") or leaf.get("at")
            assert text and text.strip() == text
            holes = re.findall(r"\{\w+\}", english["sco"][name]["ht"])
            assert sorted(re.findall(r"\{\w+\}", text)) == sorted(holes), name
        for name in PAGES:
            assert ui["overlay"][f"drawer_{name}_hint"]


@pytest.mark.parametrize("maker", MAKER_LOGOS, ids=lambda maker: maker.id)
def test_a_logo_that_is_white_is_known_to_be(qapp, maker):
    """On a light theme those are drawn dark, also one that only has white letters under it
    (Aopoa's). The others show as they are."""
    logo = QImage(str(get_resource_path(f"{LOGOS_DIR}/{maker.file}")))
    assert not logo.isNull()
    solid = [color for color in (logo.pixelColor(x, y) for x in range(0, logo.width(), 3)
                                 for y in range(0, logo.height(), 3)) if color.alpha() > 128]
    light = sum(color.lightnessF() > 0.75 for color in solid) / len(solid)
    assert (light > 0.3) is maker.white, light


# -- what the player does ------------------------------------------------------------------

class TestDoing:
    @pytest.mark.parametrize("ship, player, page", [
        (SHIP, PLAYER, "flight"), (None, WALKING, FOOT), (SHIP, WALKING, FOOT),
        (SHIP, None, ""), (None, None, ""),
        (SHIP, doing("mining"), "mining"), (SHIP, doing("salvage"), "salvage"),
        (replace(SHIP, landed=True, gear="deployed"), PLAYER, "flight"),
        (replace(SHIP, landed=True, master_mode="nav"), doing("quantum"), "flight"),
        (replace(SHIP, master_mode="nav"), doing("quantum"), "flight"),
        (replace(SHIP, master_mode="nav"), doing("mining"), "mining"),
        (replace(SHIP, master_mode="nav", gear="deploying"), doing("quantum"), "flight"),
        (SHIP, doing("scanning"), "flight"), (SHIP, doing("combat"), "flight"),
    ])
    def test_the_page_for_it(self, ship, player, page):
        assert Doing().now(ship, player) == page

    @pytest.mark.parametrize("mode", ["turret", "scanning", "refuel"])
    def test_a_seat_that_flies_nothing_is_not_on_foot(self, mode):
        """What they did before sitting down is no page for it."""
        what = Doing()
        assert what.now(None, WALKING) == FOOT
        assert what.now(SHIP, doing(mode)) == "flight" == what.now(SHIP, doing(mode))

    def test_scanning_and_refueling_leave_the_page_alone(self):
        what = Doing()
        assert what.now(SHIP, doing("mining")) == "mining"
        assert what.now(SHIP, doing("scanning")) == "mining"
        # On a trip they fly, whatever they scan on the way.
        assert what.now(replace(SHIP, master_mode="nav"), doing("scanning")) == "flight"

    @pytest.mark.parametrize("state, fight", [
        (LIGHT_MINOR, True), (LIGHT_MAJOR, True), (LIGHT_NOMINAL, False)])
    def test_a_hit_is_a_fight_for_a_while(self, state, fight):
        now = [100.0]
        what = Doing(lambda: now[0])
        hit = replace(SHIP, lights=(("HIT", state),))
        assert what.now(hit, PLAYER) == (FIGHT if fight else "flight")
        now[0] += sco_cockpit.FIGHT_S - 1
        assert what.now(SHIP, PLAYER) == (FIGHT if fight else "flight")
        now[0] += 2
        assert what.now(SHIP, PLAYER) == "flight"
        # Out of the ship it is over at once.
        what.now(hit, PLAYER)
        assert what.now(None, WALKING) == FOOT and what.now(SHIP, PLAYER) == "flight"

    @pytest.mark.parametrize("before, after, then", [
        (doing("scanning"), doing("scanning"), "flight"), (doing("mining"), PLAYER, "flight"),
        (doing("mining"), doing("mining"), "mining"), (PLAYER, WALKING, FOOT)])
    def test_after_a_fight_it_is_what_they_did_apart_from_it(self, before, after, then):
        """Which it says all the while."""
        now = [100.0]
        what = Doing(lambda: now[0])
        first = what.now(SHIP, before)
        assert what.apart == first
        assert what.now(HIT, before) == FIGHT
        assert what.apart == first
        now[0] += sco_cockpit.FIGHT_S + 1
        assert what.now(SHIP, after) == then
        assert what.now(SHIP, doing("salvage")) == "salvage" == what.apart

    def test_a_second_hit_is_the_same_fight(self):
        """Also where the player has begun something else in it."""
        now = [100.0]
        what = Doing(lambda: now[0])
        what.now(SHIP, PLAYER)
        what.now(HIT, PLAYER)
        now[0] += 15
        assert what.now(HIT, doing("mining")) == FIGHT
        now[0] += 15
        assert what.now(SHIP, doing("mining")) == FIGHT and what.apart == "mining"
        now[0] += 6
        assert what.now(SHIP, doing("mining")) == "mining"

    def test_the_feed_gone_for_a_moment_ends_no_fight(self):
        now = [100.0]
        what = Doing(lambda: now[0])
        what.now(SHIP, PLAYER)
        assert what.now(HIT, PLAYER) == FIGHT
        now[0] += 3
        assert what.now(None, None) == ""
        now[0] += 2
        assert what.now(SHIP, PLAYER) == FIGHT
        now[0] += sco_cockpit.FIGHT_S
        assert what.now(SHIP, PLAYER) == "flight"

    @pytest.mark.parametrize("mode", ["combat", "missile", "flight"])
    def test_out_of_mining_the_guns_and_the_missiles_are_on_flight(self, mode):
        """In the game a ship flies in Combat all day."""
        what = Doing()
        assert what.now(SHIP, doing("mining")) == "mining"
        assert what.now(SHIP, doing(mode)) == "flight" == what.now(SHIP, doing(mode))


# -- the icons ----------------------------------------------------------------------------

def _drawn(size, paint) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(QColor("black"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint(painter)
    painter.end()
    return image


def _by_svg(path: str) -> QImage:
    picture = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{path}"'
               ' fill="none" stroke="white" stroke-width="1.8" stroke-linecap="round"'
               ' stroke-linejoin="round"/></svg>')
    return _drawn(72, lambda p: QSvgRenderer(QByteArray(picture.encode())).render(p))


def _by_qt(path) -> QImage:
    def paint(painter):
        painter.scale(3, 3)
        painter.setPen(QPen(QColor("white"), 1.8, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)
    return _drawn(72, paint)


def _far_off(one: QImage, other: QImage) -> int:
    """How many pixels are lit in one and dark in the other."""
    return sum(abs(one.pixelColor(x, y).green() - other.pixelColor(x, y).green()) > 90
               for x, y in itertools.product(range(one.width()), repeat=2))


def _apart(one: QImage, other: QImage) -> int:
    """By how much a pixel of the two differs at the most, out of 255. A line painted
    after the page scrolled comes out one apart."""
    if one == other:
        return 0
    levels = []
    for image in (one, other):
        image = image.convertToFormat(QImage.Format.Format_RGB32)
        levels.append(image.constBits().asstring(image.sizeInBytes()))
    return max(abs(a - b) for a, b in zip(*levels))


@pytest.mark.parametrize("name", ICONS)
def test_an_icon_is_the_same_in_the_browser_and_in_qt(qapp, name):
    assert _far_off(_by_svg(ICONS[name]), _by_qt(icon_path(name))) < 8


def test_a_tablet_gets_the_drawers_own_icons_for_its_tabs(qapp):
    icons = sco_tablet.page_icons()
    assert set(SECTION_ICONS) | set(ICONS) == set(icons)
    for name in ("minerals", "crafting", "finder", "commodity", "info"):
        assert _far_off(_by_svg(icons[name]), _by_qt(SECTION_ICONS[name]())) < 8
        assert icons[name] == svg_path(SECTION_ICONS[name]())


# -- the tablet's page -------------------------------------------------------------------------

# Enough of a page for cockpit.js to draw on: a node is its tag, attributes and kids.
FAKE_PAGE = """
var node = (tag, attrs, kids) => ({ tag, attrs: attrs || {},
  kids: kids.filter((kid) => kid !== null && kid !== undefined) });
var el = (tag, attrs, ...kids) => node(tag, attrs, kids);
var svg = (tag, attrs, ...kids) => node(tag, attrs, kids);
var cockpit = Cockpit(el, svg);
var tapped = {};
var tap = (control) => tapped[control] || null;
"""


@pytest.fixture(scope="module")
def engine(qapp):
    from PyQt6.QtQml import QJSEngine
    engine = QJSEngine()
    for name in ("fit.js", "cockpit.js", "taps.js"):
        loaded = engine.evaluate((TABLET / name).read_text(encoding="utf-8"), name)
        assert not loaded.isError(), loaded.toString()
    loaded = engine.evaluate(FAKE_PAGE + f"cockpit.takeIcons({json.dumps(ICONS)});")
    assert not loaded.isError(), loaded.toString()
    return engine


def js(engine, code: str):
    value = engine.evaluate(f"JSON.stringify({code})")
    assert not value.isError(), value.toString()
    return json.loads(value.toString())


def kids(node):
    yield node
    for kid in node["kids"]:
        if isinstance(kid, dict):
            yield from kids(kid)


def said(node) -> list:
    """What a node says, to a screen reader too."""
    return [kid for each in kids(node)
            for kid in (*each["kids"], each["attrs"].get("aria-label")) if isinstance(kid, str)]


class TestTheTabletsPage:
    @pytest.mark.parametrize("scene", SCENES)
    @pytest.mark.parametrize("presses", [True, False])
    def test_it_draws_every_page(self, engine, drawer, scene, presses):
        """All of a page's texts, and nothing it does not know."""
        made = cockpit(feed(drawer, *SCENES[scene]), presses)
        for name in PAGES:
            tree = made.page(name)
            drawn = js(engine, f"cockpit.page({json.dumps(tree)}, tap)")
            assert drawn["attrs"]["class"] == ("empty" if tree.get("says") or not tree["lines"]
                                               else "sheet")
            for text in texts_of(tree):
                assert text in said(drawn), text
            strip = made.strip(name)
            over = js(engine, f"cockpit.strip({json.dumps(strip)}, tap)")
            for text in texts_of(strip):
                assert any(text in said(each) for each in over), text
            for each in [drawn, *over]:
                for node in kids(each):
                    assert "undefined" not in json.dumps(node["attrs"])
                    assert "NaN" not in json.dumps(node["attrs"])

    def test_a_key_says_what_a_press_asks_for(self, engine, drawer):
        made = cockpit(feed(drawer, replace(ANY, class_name="MISC_Starfarer")))
        drawn = js(engine, f"cockpit.page({json.dumps(made.page('flight'))}, tap)")
        keys = {node["attrs"]["data-id"]: node["attrs"] for node in kids(drawn)
                if node["tag"] == "button"}
        gear, call = keys["gear"], keys["ship:landing"]
        assert (gear["data-choice"], gear["aria-pressed"]) == ("down", "false")
        assert (keys["lights"]["data-choice"], keys["lights"]["aria-pressed"]) == ("off", "true")
        assert call["data-choice"] == "landing" and "aria-pressed" not in call
        [_title, mode, operator] = js(
            engine, f"cockpit.strip({json.dumps(made.strip('flight'))}, tap)")
        # The style sheet lays the two out by these, on every width.
        assert [group["attrs"]["data-control"] for group in (mode, operator)] == [
            "mode", "operator"]
        modes = {node["attrs"]["data-choice"]: node["attrs"] for node in operator["kids"]}
        assert modes["quantum"]["data-asks"] == "1" and "data-asks" not in modes["refuel"]
        assert modes["refuel"]["data-opens"] == "flight"

    def test_a_mode_that_is_lit_asks_to_be_left(self, engine, drawer):
        """At once, also while only the tap has lit it or put it out."""
        def modes(mode, tapped=None):
            strip = cockpit(feed(drawer, ANY, doing(mode))).strip("flight")
            engine.evaluate(f"tapped = {json.dumps({'operator': tapped} if tapped else {})};")
            try:
                [_title, _mode, operator] = js(
                    engine, f"cockpit.strip({json.dumps(strip)}, tap)")
            finally:
                engine.evaluate("tapped = {};")
            attrs = [node["attrs"] for node in operator["kids"]]
            return ({each["data-id"].partition(":")[2]: (
                        each["data-choice"], each.get("data-opens")) for each in attrs},
                    [each["data-id"].partition(":")[2] for each in attrs
                     if each["aria-pressed"] == "true"])

        asked, lit = modes("mining")
        # And says which, for the app may have it in another one by then.
        assert asked["mining"] == ("off:mining", None) and lit == ["mining"]
        assert asked["salvage"] == ("salvage", "salvage")
        asked, lit = modes("mining", tapped="off:mining")
        assert asked["mining"] == ("mining", "mining") and lit == []
        asked, lit = modes("combat", tapped="mining")
        assert asked["mining"] == ("off:mining", None) and lit == ["mining"]
        asked, lit = modes("combat")
        assert asked["combat"] == ("combat", "flight") and lit == ["combat"]

    @pytest.mark.parametrize("light", [False, True])
    def test_mirais_logo_on_a_light_theme_is_one_of_its_own(self, engine, drawer, light):
        """Drawn in one dark color, as the white ones are, it lost the white characters in its sign.
        On the tablet and in the overlay."""
        ship = replace(SHIP, name="Mirai Fury", class_name="MISC_Fury")
        strip = cockpit(feed(drawer, ship)).strip("flight")
        [title, *_modes] = js(
            engine, f"cockpit.strip({json.dumps(strip)}, tap, {json.dumps(light)})")
        [logo] = [node["attrs"] for node in kids(title) if node["tag"] == "img"]
        assert (logo["src"], logo["class"]) == (
            ("/sco_logos/mirai_light.png", "") if light else ("/sco_logos/mirai.png", "white"))
        # The overlay, from its file.
        node = Cockpit(drawer, True, sco_overlay._picture_file).strip("flight")
        look = pages.Look(OverlayColors.for_theme("light" if light else "dark"), 8)
        over = pages.Strip(look, {**node, "modes": [], "tools": []}, False)
        over.put(QRectF(0, 0, 600, over.height(600)))

        def paint(painter):
            painter.fillRect(0, 0, 600, 600, look.background)
            over.paint(painter, None)

        wide, tall = over._logo_room()
        picture = _drawn(600, paint)
        seen = [picture.pixelColor(x, y) for x in range(int(wide)) for y in range(int(tall))]
        assert any(color.red() > 200 and color.green() < 60 for color in seen)      # the sign
        plain = [color.lightness() for color in seen if color.saturation() < 30]
        assert min(plain) < 60 and max(plain) > 240         # dark and white, whichever is which

    def test_a_logo_has_its_room_before_it_is_there(self, engine, drawer):
        """It came a moment after the ship, and the modes beside it moved."""
        for maker in MAKER_LOGOS:
            ship = replace(SHIP, class_name=f"{maker.prefixes[0]}_Ship")
            strip = cockpit(feed(drawer, ship)).strip("flight")
            [title, *_modes] = js(engine, f"cockpit.strip({json.dumps(strip)}, tap)")
            [logo] = [node["attrs"] for node in kids(title) if node["tag"] == "img"]
            file = QImage(str(REPO / "assets/sco_logos" / maker.file))
            assert (logo["width"], logo["height"]) == (str(file.width()), str(file.height()))
            assert file.width() > 20
        style = (TABLET / "tablet.css").read_text(encoding="utf-8")
        [rule] = re.findall(r"^\.title img \{([^}]*)\}", style, re.MULTILINE)
        assert "width: auto;" in rule                       # or the file's own would count

    def test_one_that_the_game_does_not_do_says_that_it_is_off(self, engine, drawer):
        made = cockpit(feed(drawer, BUGGED))
        drawn = js(engine, f"cockpit.page({json.dumps(made.page('flight'))}, tap)")
        keys = {node["attrs"]["data-id"]: node for node in kids(drawn) if node["tag"] == "button"}
        assert {name for name, node in keys.items() if "aria-disabled" in node["attrs"]} == set(
            CIG_BUGS)
        for control in CIG_BUGS:                    # and how the ship stands all the same
            assert keys[control]["attrs"]["aria-pressed"] == "true"
            assert "(Disabled, CIG Bug)" in said(keys[control])

    def test_a_tap_shows_before_the_app_has_said_so(self, engine, drawer):
        """And the next one asks for the way back."""
        page = json.dumps(cockpit(feed(drawer)).page("flight"))
        engine.evaluate("tapped = { gear: 'down', lights: 'off' };")
        try:
            keys = {node["attrs"]["data-id"]: node["attrs"]
                    for node in kids(js(engine, f"cockpit.page({page}, tap)"))
                    if node["tag"] == "button"}
        finally:
            engine.evaluate("tapped = {};")
        assert (keys["gear"]["data-choice"], keys["gear"]["aria-pressed"]) == ("up", "true")
        assert (keys["lights"]["data-choice"], keys["lights"]["aria-pressed"]) == ("on", "false")

    def test_the_tape_goes_the_short_way_round(self, engine):
        def at(heading) -> float:
            page = _page_with({"t": "tape", "at": heading})
            drawn = js(engine, f"cockpit.page({json.dumps(page)}, tap)")
            [ticks] = [node for node in kids(drawn) if node["attrs"].get("class") == "ticks"]
            names = said(ticks)
            assert "N" in names or heading in range(105, 256)
            return float(re.search(r"translateX\((-?[\d.]+)px\)", ticks["attrs"]["style"])[1])

        first = at(350)
        assert at(10) == pytest.approx(first - 100)             # 20 degrees on, at 5 pixels each
        assert at(350) == pytest.approx(first)
        for heading in range(0, 1440, 45):
            before, now = at(heading % 360), at((heading + 45) % 360)
            assert abs(now - before) == pytest.approx(225)

    @pytest.mark.parametrize("faces", [1, 2, 4])
    def test_every_percent_is_clear_of_the_ring_and_inside_the_picture(self, engine, faces):
        """At the sides too, where "100 %" is wide."""
        rose = {"t": "rose", "name": "Shields", "top": "", "total": "100 %", "faces": [
            [1.0, "100 %", "", angle]
            for angle in ((0, 180, 270, 90) if faces == 4 else range(0, 360, 360 // faces))]}
        drawn = js(engine, f"cockpit.page({json.dumps(_page_with(rose))}, tap)")
        [ring] = [node for node in kids(drawn) if node["attrs"].get("role") == "img"]
        left, top, width, height = map(float, ring["attrs"]["viewBox"].split())
        percents = [node["attrs"] for node in ring["kids"] if node["tag"] == "text"]
        assert len(percents) == faces
        for spot in percents:
            x, y = float(spot["x"]), float(spot["y"]) - 6       # the middle of the figure
            wide, high = 52, 14                                 # at 17 px, bold
            nearest = math.hypot(max(abs(x) - wide / 2, 0), max(abs(y) - high / 2, 0))
            assert nearest > 84 + 6                             # the ring's outer edge
            assert left <= x - wide / 2 and x + wide / 2 <= left + width
            assert top <= y - high / 2 and y + high / 2 <= top + height

    def test_the_overlay_draws_the_ring_to_the_same_measures(self):
        """So that every percent is clear of it there too."""
        script = (TABLET / "cockpit.js").read_text(encoding="utf-8")
        rose = pages.Rose
        assert f'const VIEW = "-{rose.WIDE // 2} -{rose.UP} {rose.WIDE} {rose.TALL}";' in script
        assert f"const RING = {rose.RING};" in script
        assert f"spot(middle, {rose.TEXT[0]}, {rose.TEXT[1]});" in script
        [pen] = re.findall(r"\.rose path \{[^}]*stroke-width: (\d+)",
                           (TABLET / "cockpit.css").read_text(encoding="utf-8"))
        assert int(pen) == rose.PEN

    def test_an_odd_half_panel_gets_its_line_to_itself(self, engine):
        def page(*halves):
            return {"lines": [{"grows": 1, "shares": False, "panels": [
                {"wide": 4, "title": str(i), "aside": "", "half": half,
                 "kids": [{"t": "words", "text": "x", "look": "hint"}]}
                for i, half in enumerate(halves)]}]}

        def classes(*halves):
            drawn = js(engine, f"cockpit.page({json.dumps(page(*halves))}, tap)")
            return [node["attrs"]["class"] for node in kids(drawn) if node["tag"] == "section"]

        assert classes(True, False, True) == ["panel half", "panel", "panel half"]
        assert classes(True, True, True) == ["panel half", "panel half", "panel"]

    def test_of_an_odd_number_the_one_with_the_most_keys_has_a_line(self, engine, drawer):
        """Upright. Fire settings makes more of it than Weapons, the last one."""
        page = cockpit(feed(drawer)).page("flight")
        drawn = js(engine, f"cockpit.page({json.dumps(page)}, tap)")
        whole = {said(node)[0] for node in kids(drawn) if node["tag"] == "section"
                 and "half" not in node["attrs"]["class"].split()}
        assert whole & {one["title"] for one in walk(page) if one.get("half")} == {"Fire settings"}

    def test_the_quantum_drive_has_the_place_of_two_panels(self, engine, drawer):
        """To the pixel, with the gap between them, and its line is as tall as that is."""
        def flight(ship) -> tuple:
            """The classes of its lines, and of the last one the columns and how many of them
            each panel takes."""
            page = cockpit(feed(drawer, ship)).page("flight")
            lines = [node for node in kids(js(engine, f"cockpit.page({json.dumps(page)}, tap)"))
                     if node["attrs"].get("class", "").split()[:1] == ["line"]]
            columns = re.search(r"--cols: ([^;]+)", lines[-1]["attrs"]["style"])[1]
            return ([node["attrs"]["class"] for node in lines], columns,
                    [panel["attrs"]["style"] for panel in lines[-1]["kids"]])

        (classes, columns, scm), (same, as_many, nav) = flight(SPACE), flight(JUMP)
        assert classes == same == ["line shares", "line", "line", "line shares"]
        assert columns == as_many and columns.count("minmax") == 4
        assert scm == ["--places: 1"] * 4 and nav == ["--places: 1", "--places: 1", "--places: 2"]
        style = (TABLET / "cockpit.css").read_text(encoding="utf-8")
        assert ".lying .line > .panel { grid-column: span var(--places); }" in style
        assert ".line.shares { flex-basis: 0px; }" in style

    def test_the_files_go_together(self):
        """Each class cockpit.js gives has a rule, and each file is served."""
        script = (TABLET / "cockpit.js").read_text(encoding="utf-8")
        style = (TABLET / "cockpit.css").read_text(encoding="utf-8")
        style += (TABLET / "tablet.css").read_text(encoding="utf-8")
        named = set(re.findall(r'class: "([a-z ]+)"', script))
        for name in {word for names in named for word in names.split()} - {"plain", "figure"}:
            assert re.search(rf"\.{name}\b", style), name
        html = (TABLET / "index.html").read_text(encoding="utf-8")
        order = [html.index(f'src="/{name}.js"') for name in ("fit", "cockpit", "tablet")]
        assert order == sorted(order)
        assert set(re.findall(r'(?:src|href)="(/[^"]+)"', html)) <= set(sco_tablet.page_files())
        # Nothing on a page moves or fades, but for the heading. Safe Citizen's
        # pop-up, over the page, pulses on purpose.
        moving = [rule for rule in re.findall(r"[^{}]+\{[^{}]*\}", style)
                  if ("animation" in rule or "transition" in rule) and ".safe" not in rule]
        assert len(moving) == 2 and all(".tape > .ticks" in rule for rule in moving)

    def test_no_line_over_the_page_moves_its_keys(self):
        """That Smart Citizen is gone, or what stopped a press. The first one took room:
        as it went a finger that tapped on for Headlights switched all power off."""
        style = (TABLET / "tablet.css").read_text(encoding="utf-8")
        for name in ("lost", "say"):
            [rule] = re.findall(rf"^#{name} \{{([^}}]*)\}}", style, re.MULTILINE)
            assert "grid-area: room;" in rule and "pointer-events: none;" in rule, name
        for areas in re.findall(r"grid-template-areas: ([^;]+);", style):
            assert set(re.findall(r"\w+", areas)) == {"strip", "room", "rail"}

    def test_on_a_phone_the_buttons_come_before_the_rest(self, engine, drawer):
        """All of the panels are under each other there, and the power stood over them."""
        page = cockpit(feed(drawer)).page("flight")
        drawn = js(engine, f"cockpit.page({json.dumps(page)}, tap)")
        late = {said(node)[0] for node in kids(drawn)
                if node["tag"] == "section" and "late" in node["attrs"]["class"].split()}
        assert late == {"Power", "Flight assists", "Speed limiter"}
        style = (TABLET / "cockpit.css").read_text(encoding="utf-8")
        assert "body.narrow .panel.late { order: 1; }" in style

    @pytest.mark.parametrize("language, name, letters", [
        ("english", "Hydrogen", 8), ("german", "Wasserstoff", 11), ("russian", "Водород", 7 * 1.15),
        ("korean", "부스트", 3 * 1.9)])
    def test_the_levels_names_have_the_room_for_the_longest(
            self, engine, drawer, language, name, letters):
        """Beside the ship. They had a third of the width, where "Wasserstoff" has none to spare,
        and by the count of its letters alone Korean's stood under each other."""
        i18n.set_language(language)
        page = cockpit(feed(drawer, JUMP)).page("flight")
        drawn = js(engine, f"cockpit.page({json.dumps(page)}, tap)")
        [left] = [node for node in kids(drawn) if node["attrs"].get("class") == "left"]
        assert name in said(left)

        def room(node) -> float:
            return float(re.search(r"--longest: ([\d.]+)ch", node["attrs"]["style"])[1])

        assert room(left) == pytest.approx(letters, abs=0.06)
        # The quantum drive's two by themselves, and what each reading is called by its own.
        spool, calibration = (tr(f"sco.telemetry_quantum_{name}")
                              for name in ("spool", "calibration"))
        [drive] = [node for node in kids(drawn) if node["attrs"].get("class") == "stack"
                   and spool in said(node)]
        assert calibration in said(drive) and room(drive) >= max(len(spool), len(calibration))
        [state] = [node for node in kids(drawn) if node["kids"] == [tr("sco.telemetry_ship_state")]]
        assert room(state) >= len(tr("sco.telemetry_ship_state").split()[0])
        style = (TABLET / "cockpit.css").read_text(encoding="utf-8")
        assert (".instruments .gauge { grid-template-columns: "
                "minmax(0, min(50%, var(--longest))) minmax(0, 1fr) auto; }") in style

    def test_it_is_drawn_smaller_by_as_much_as_in_the_overlay(self):
        source = (TABLET / "tablet.js").read_text(encoding="utf-8")
        assert float(re.search(r"const LEAST = ([\d.]+);", source)[1]) == LEAST_DRAWN
        assert float(re.search(r"const STEP = ([\d.]+);", source)[1]) == DRAWN_STEP

    def test_the_drawers_other_tabs_keep_their_looks(self):
        """Both style sheets are on the page at once, so a part of the cockpit has
        no name that one of the other tabs' has: its rows were laid out as mine."""
        def names(script):
            source = (TABLET / script).read_text(encoding="utf-8")
            found = re.findall(r'class: "([a-z -]+)"|"((?:stack|panel|key|gauge)[a-z ]*)"', source)
            if script == "tablet.js":
                found += re.findall(r'names (?:\+)?= "([a-z ]+)"()|classList\.add\("([a-z]+)"\)()',
                                    source)
            return {name for each in found for group in each for name in group.split()}

        cockpit, others = names("cockpit.js"), names("tablet.js")
        assert {"choice", "joined", "panel", "stack"} <= cockpit
        assert {"row", "col", "grid", "tree", "act", "label"} <= others
        assert cockpit & others <= {"title", "empty"}        # what both draw the same

    def test_it_never_puts_the_games_words_in_as_html(self):
        for name in ("cockpit.js", "tablet.js"):
            assert "innerHTML" not in (TABLET / name).read_text(encoding="utf-8")


def sco_titles(*names) -> list[str]:
    """The titles of Flight's last panels in the language that is set."""
    return [tr({"fire": "sco.cockpit_fire", "guns": "sco.telemetry_power_weapons",
                "drive": "sco.telemetry_quantum_drive"}[name]) for name in names]


def _page_with(*parts) -> dict:
    return {"lines": [{"grows": 1, "shares": False, "first": 2, "panels": [
        {"wide": 12, "title": "", "aside": "", "half": False, "late": False,
         "kids": list(parts)}]}]}


# -- how large, and in what shape ----------------------------------------------------------------

def _at_point(keys: dict, x: float, y: float) -> list:
    """The names of the *keys*, their boxes, at a point."""
    return [name for name, (left, top, right, bottom) in keys.items()
            if left <= x <= right and top <= y <= bottom]


def _middle(box: tuple) -> tuple:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _box(name: str, left: float) -> dict:
    """A key on the page, 100 pixels wide."""
    return {"id": name, "left": left, "top": 20, "right": left + 100, "bottom": 80}


def _sides(keys: dict) -> dict:
    return {name: (key["left"], key["top"], key["right"], key["bottom"])
            for name, key in keys.items()}


class TestAFinger:
    """Which one presses a key (Fingers in taps.js). Each step is a time in
    milliseconds and what happened then."""

    GEAR, LIGHTS = "{id: 'gear'}", "{id: 'lights'}"

    @pytest.fixture
    def pressed(self, engine):
        def run(*steps) -> list:
            script, shown = ["const f = Fingers(), out = [];"], []
            for at, what, *more in steps:
                if what == "down":
                    pointer, key, x = more
                    script.append(f"f.down({pointer}, {key}, {x}, 50, {at});")
                elif what == "up":
                    pointer, ident, x = more
                    script.append(f"out.push(f.up({pointer}, {json.dumps(ident)}, {x}, 50));")
                elif what == "draws":
                    # Its keys, whether the player opened it, the scrolling, and its keys
                    # before, which are those of the last time where it does not say.
                    after, own, start, end, before = (*more, *([], False, 0, 0, shown)[len(more):])
                    said_ = map(json.dumps, (at, before, after, own, start, end))
                    script.append(f"f.draws({', '.join(said_)});")
                    shown = after
                elif what == "cancel":
                    script.append(f"f.cancel({more[0]});")
                else:                               # it takes the time, and where to
                    script.append(f"f.{what}({', '.join(map(str, (at, *more)))});")
            keys = js(engine, f"(() => {{ {' '.join(script)} return [out, f.held()]; }})()")
            assert keys[1] == []                    # none is left drawn as held
            return [key["id"] for key in keys[0] if key]
        return run

    def test_a_tap_is_down_and_up_on_the_same_key(self, pressed):
        assert pressed((0, "down", 1, self.GEAR, 100), (80, "up", 1, "gear", 100)) == ["gear"]
        # However long it is held, and with the wobble of a thumb.
        assert pressed((0, "down", 1, self.GEAR, 100), (1300, "up", 1, "gear", 112)) == ["gear"]
        assert pressed((0, "down", 1, self.GEAR, 100), (80, "up", 1, "gear", 116)) == []
        # Another key under it by then, or none: the ship changed its mode meanwhile.
        assert pressed((0, "down", 1, self.GEAR, 100), (80, "up", 1, "lights", 100)) == []
        assert pressed((0, "down", 1, self.GEAR, 100), (80, "up", 1, None, 100)) == []
        assert pressed((0, "down", 1, "null", 100), (80, "up", 1, "gear", 100)) == []
        # The browser took it to scroll with.
        assert pressed((0, "down", 1, self.GEAR, 100), (30, "cancel", 1),
                       (80, "up", 1, "gear", 100)) == []

    def test_quick_taps_and_two_thumbs(self, pressed):
        assert pressed((0, "down", 1, self.GEAR, 100), (60, "up", 1, "gear", 100),
                       (140, "down", 1, self.GEAR, 100), (200, "up", 1, "gear", 100)) == [
                           "gear", "gear"]
        assert pressed((0, "down", 1, self.GEAR, 100), (90, "down", 2, self.LIGHTS, 300),
                       (150, "up", 1, "gear", 100), (190, "up", 2, "lights", 300)) == [
                           "gear", "lights"]

    @pytest.mark.parametrize("first, second", [
        (GEAR, LIGHTS), (GEAR, "null"), ("null", GEAR)])
    def test_two_fingers_together_press_nothing(self, pressed, first, second):
        """One beside the keys too: that sent the gear down and up again, for the
        double tap with two fingers that sets the zoom back."""
        ids = {self.GEAR: "gear", self.LIGHTS: "lights", "null": None}
        taps = []
        for at in (0, 300):
            taps += [(at, "down", 1, first, 100), (at + 20, "down", 2, second, 300),
                     (at + 70, "up", 1, ids[first], 100), (at + 80, "up", 2, ids[second], 300)]
        assert pressed(*taps) == []

    def test_a_finger_that_stops_a_gliding_page_presses_nothing(self, pressed):
        """Half of them pressed what was under them, All power among it."""
        for wait, presses in ((16, []), (90, []), (120, ["gear"])):
            assert pressed((1000, "glides", 40), (1000 + wait, "down", 1, self.GEAR, 100),
                           (1200, "up", 1, "gear", 100)) == presses

    def test_a_page_that_moves_as_it_is_drawn_does_not_glide(self, pressed):
        """It keeps its keys where they are as a line over them comes or goes, and the
        browser tells of that as of any scrolling. Every fourth tap was lost to it."""
        assert pressed((1000, "draws", [], False, 0, 46), (1016, "glides", 46),
                       (1040, "down", 1, self.GEAR, 100), (1100, "up", 1, "gear", 100)) == ["gear"]
        # A finger's own glide, that the browser tells of a drawing later.
        assert pressed((1000, "glides", 40), (1100, "draws", [], False, 60, 60),
                       (1116, "glides", 60), (1180, "down", 1, self.GEAR, 100),
                       (1250, "up", 1, "gear", 100)) == []

    def test_the_modes_over_the_page_take_one_all_the_same(self, pressed):
        """They do not glide with it."""
        nav = "{id: 'mode:nav', over: true}"
        assert pressed((1000, "glides", 40), (1020, "down", 1, nav, 100),
                       (1100, "up", 1, "mode:nav", 100)) == ["mode:nav"]

    def test_a_finger_on_its_way_to_another_key_presses_none(self, pressed):
        """Ship comes up by itself as the ship lands, and All power is where that was."""
        power, gear = _box("power", 60), _box("gear", 60)
        settle = int(pages.SETTLE_S * 1000)

        def taps(before, wait, *then):
            return pressed((100, "draws", before), *(then or [(1000, "draws", [gear])]),
                           (1000 + wait, "down", 1, self.GEAR, 100),
                           (2500, "up", 1, "gear", 100)) == ["gear"]

        for wait, presses in ((50, False), (settle - 10, False), (settle + 10, True)):
            assert taps([power], wait) is presses
            # Drawn again meanwhile, as it is ten times a second, and with a page in
            # between that had nothing on it yet.
            assert taps([power], wait, (1000, "draws", [gear]), (1040, "draws", [gear])) is presses
            assert taps([power], wait, (1000, "draws", []), (1040, "draws", [gear])) is presses
        # It was at that place itself, or nothing was. A page the player opened is where
        # they know it to be.
        assert taps([gear], 50) and taps([_box("gear", 20)], 50) and taps([], 50)
        assert taps([_box("power", 160)], 50)
        assert taps([power], 50, (1000, "draws", [gear], True))
        # So is one they scrolled or zoomed, but for what had moved by itself: the finger
        # was scrolling yet as a page came up, and the next tap raised the gear.
        for own in ((1040, "glides", 60), (1040, "zooms")):
            assert taps([power], 250, own)
            for wait, presses in ((250, False), (settle - 10, False), (settle + 10, True)):
                assert taps([power], wait, (1000, "draws", [gear]), own) is presses
                assert taps([power], wait, (1000, "draws", [gear]), own,
                            (1100, "draws", [gear], False, 60, 60, [gear])) is presses

    def test_the_players_own_scrolling_holds_nothing_back(self, pressed):
        """The keys are where they put them, also as the page is drawn meanwhile."""
        before, after = ([_box("power", at), _box("gear", at + 110)] for at in (60, -50))
        for steps in ([(1040, "glides", 60)],
                      [(1040, "glides", 60), (1100, "draws", after, False, 60, 60, after)],
                      [(1040, "draws", after, False, 60, 60, after)]):
            assert pressed((100, "draws", before), (1000, "draws", before), *steps,
                           (1250, "down", 1, self.GEAR, 100),
                           (1400, "up", 1, "gear", 100)) == ["gear"]

    def test_nor_after_a_scroll_with_no_drawing_since(self, pressed):
        """The ship stands still, the page is scrolled, and a second later the game has no
        word for a moment: the page is at its top again."""
        power, gear = _box("power", 60), _box("gear", 60)
        assert pressed((100, "draws", [gear]), (200, "glides", 60),
                       (1000, "draws", [], False, 60, 0, [power]), (1016, "glides", 0),
                       (1100, "draws", [gear]), (1200, "down", 1, self.GEAR, 100),
                       (1300, "up", 1, "gear", 100)) == []

    def test_nor_where_something_else_moved_them_since(self, pressed):
        """A maker's logo that came late, on a page that has not been drawn since."""
        for wait in (50, 1500):
            assert pressed((100, "draws", [_box("power", 60)]),
                           (100 + wait, "down", 1, self.GEAR, 100),
                           (3000, "up", 1, "gear", 100)) == []
        # Nor just after the next drawing, which finds them where they are by then.
        gear = [_box("gear", 60)]
        assert pressed((100, "draws", [_box("power", 60)]),
                       (1000, "draws", gear, False, 0, 0, gear),
                       (1050, "down", 1, self.GEAR, 100), (1200, "up", 1, "gear", 100)) == []

    def test_it_goes_by_where_on_the_key_the_finger_is(self, engine):
        """Moved by a line's height, one side of each key is still what it was."""
        power, gear = _box("power", 60), _box("gear", 170)          # and gear is at 100 now
        said = js(engine, "(() => { const f = Fingers(), out = [];"
                          f" f.draws(1000, {json.dumps([power, gear])}, [], false, 0, 0);"
                          " [110, 150, 164, 175, 195].forEach((x, i) => {"
                          "   f.down(1, {id: 'gear'}, 0, 0, 1100 + 100 * i, [x, 50]);"
                          "   out.push(Boolean(f.up(1, 'gear', 0, 0))); });"
                          " return out; })()")
        assert said == [False, False, False, True, True]

    def test_all_of_them_move_as_the_browser_goes_full_screen(self, pressed):
        for wait, presses in ((50, []), (690, []), (710, ["gear"])):
            assert pressed((1000, "moves"), (1000 + wait, "down", 1, self.GEAR, 100),
                           (2000, "up", 1, "gear", 100)) == presses

    def test_the_overlay_has_the_same_rule(self, pressed):
        """It is written twice (Places)."""
        chance, seen = random.Random(5), set()
        for _ in range(400):
            places, steps, at, now, down = pages.Places(), [], 1000, {}, 0
            places.sees(1.0, {})
            for _ in range(chance.randint(1, 5)):
                at += chance.choice((100, 400, 800))
                if now and chance.random() < 0.3:                   # they scroll it
                    down, by = down + 1, chance.choice((-110, 50, 110))
                    now = {name: _box(name, key["left"] + by) for name, key in now.items()}
                    steps.append((at, "glides", down))
                    places.scrolled(_sides(now))
                    at += 110                                       # it glides no more
                    continue
                spots = chance.sample(range(6), k=chance.randint(1, 6))
                after = {name: _box(name, 10 + 110 * spot + chance.choice((0, 0, 40, 60)))
                         for name, spot in zip(chance.sample("abcdef", k=len(spots)), spots)}
                if now and chance.random() < 0.3:                   # drawn again as it was
                    after = dict(chance.sample(list(now.items()), k=len(now)))
                own = chance.random() < 0.2                         # the player opened it
                steps.append((at, "draws", list(after.values()), own, down, down,
                              list(now.values())))
                if own:
                    places = pages.Places()
                places.sees(at / 1000, _sides(after))
                now = after
            at += chance.choice((50, 310, 640, 760))
            for name, key in now.items():
                x = key["left"] + chance.choice((10, 50, 90))
                taps = pressed(*steps, (at, "down", 1, json.dumps({"id": name}), x),
                               (at + 90, "up", 1, name, x))
                another = places.another(name, x, 50, at / 1000)
                assert another is (taps == []), (steps, at, name)
                seen.add(another)
        assert seen == {True, False}


class TestWhatTheBrowserSays:
    """Its events on their way to a press (Listen in taps.js), with a page that has
    no more than that needs."""

    @pytest.fixture
    def page(self, engine):
        loaded = engine.evaluate("""
            var heard = {}, under = null, time = 5000, zoom = 2;
            var pressed = [], tints = 0, stopped = 0, blurred = 0;
            var listens = { addEventListener(name, what) { heard[name] = what; } };
            var button = (id, disabled) => {
                // Drawn *zoom* times as large, in a browser with pixels of its own for that.
                const one = { dataset: { id }, blur() { blurred += 1; }, offsetWidth: 60,
                  offsetHeight: 40, getBoundingClientRect: () => (
                    { left: 20, top: 10, width: 60, height: 40 }) };
                one.closest = (what) => (what === "button[data-control]" + (
                    disabled ? "" : ":not([aria-disabled])") ? one : null);
                return one;
            };
            var fire = (name, event) => heard[name](Object.assign(
                { timeStamp: time, button: 0, pointerId: 1, clientX: 100, clientY: 50,
                  target: under,
                  preventDefault() { stopped += 1; } }, event));
            var tap = (event) => {
                fire("pointerdown", event);
                time += 80;
                fire("pointerup", event);
                time += 500;
            };
            var page = Object.assign({ elementFromPoint: () => under }, listens);
            var room = Object.assign({ scrollTop: 0 }, listens), fingers = Fingers();
            Listen(Object.assign({ document: page, performance: { now: () => time } }, listens),
                   room, fingers, { read: (one) => ({ id: one.dataset.id }),
                   press: (key) => pressed.push(key.id), tint: () => { tints += 1; },
                   pixels: (one) => Fit.pixels(60, one.offsetWidth, zoom) });
        """)
        assert not loaded.isError(), loaded.toString()
        yield lambda code: js(engine, f"[{code}]")[-1]
        engine.evaluate(FAKE_PAGE.splitlines()[-1])                 # its own tap

    def test_a_tap_is_a_press(self, page):
        assert page("under = button('gear'), tap(), pressed") == ["gear"]
        assert page("tints") == 2                                   # down, and up again
        assert page("tap({ button: 2 }), under = null, tap(), pressed") == ["gear"]
        # One the game does not do is no key.
        assert page("under = button('locks', true), tap(), fire('click', { detail: 0 }),"
                    " pressed") == ["gear"]
        # Let go over another key, and taken by the browser to scroll with.
        page("under = button('gear'), fire('pointerdown'), under = button('power:off')")
        assert page("time += 80, fire('pointerup'), pressed") == ["gear"]
        page("under = button('gear'), time += 500, fire('pointerdown'), fire('pointercancel')")
        assert page("time += 80, fire('pointerup'), pressed") == ["gear"]

    def test_one_on_its_way_to_another_key_is_none(self, page):
        """Wherever a browser's own pixels put it."""
        def power_until_now(left):
            page(f"fingers.draws(time, [{{ id: 'power', left: {left}, top: 10, right: 80,"
                 " bottom: 50 }], [], false, 0, 0)")

        power_until_now(20)
        assert page("under = button('gear'), time += 50, tap(), pressed") == []
        assert page("time += 700, tap(), pressed") == ["gear"]
        power_until_now(60)
        assert page("tap({ clientX: 60 }), tap({ clientX: 150 }), pressed") == ["gear", "gear"]
        # In the finger's own, that is where it is.
        power_until_now(60)
        assert page("zoom = 1, tap({ clientX: 30, clientY: 30 }),"
                    " tap({ clientX: 70, clientY: 30 }), pressed.length") == 3

    @pytest.mark.parametrize("zoom", [0.85, 0.92, 1.16, 2.0, 4.0])
    def test_a_browser_with_pixels_of_its_own_is_told_from_any_other(self, engine, zoom):
        """Safari until late in 2025. A key's own width is a whole number there and here,
        which its box is not."""
        for own in (44, 61, 120, 333):
            for off in (-0.49, 0.0, 0.49):
                wide = own + off
                assert js(engine, f"Fit.pixels({wide}, {own}, {zoom})") == pytest.approx(1 / zoom)
                assert js(engine, f"Fit.pixels({wide * zoom}, {own}, {zoom})") == 1
        assert js(engine, "[Fit.pixels(60, 60, 1), Fit.pixels(0, 0, 2)]") == [1, 1]

    def test_one_that_stops_the_page_is_none(self, page):
        page("under = button('gear'), room.scrollTop = 40, fire('scroll'), time += 20, tap()")
        assert page("pressed") == []
        assert page("time += 100, tap(), pressed") == ["gear"]

    @pytest.mark.parametrize("stamp", ["0", "1.7e12", "undefined"])
    def test_an_event_with_a_clock_of_its_own_counts_all_the_same(self, page, stamp):
        assert page(f"under = button('gear'), tap({{ timeStamp: {stamp} }}), "
                    f"tap({{ timeStamp: {stamp} }}), pressed") == ["gear", "gear"]

    def test_the_keyboard_presses_a_key_once(self, page):
        """Enter clicks on, again and again, for as long as it is held."""
        page("under = button('gear'), fire('click', { detail: 0 })")
        assert page("pressed") == ["gear"]
        assert page("fire('keydown', { repeat: false }), stopped") == 0
        assert page("fire('keydown', { repeat: true }), stopped") == 1
        # The click after a finger's tap presses nothing more, and leaves it the key
        # not: the space bar would press it again.
        assert page("fire('click', { detail: 1 }), [pressed.length, blurred]") == [1, 1]
        page("under = null, fire('click', { detail: 0 }), fire('keydown', { repeat: true })")
        assert page("[pressed.length, stopped]") == [1, 1]

    def test_a_finger_held_on_a_key_is_no_right_click(self, page):
        assert page("under = button('gear'), fire('contextmenu'), stopped") == 1
        assert page("under = null, fire('contextmenu'), stopped") == 1


def test_a_press_is_told_by_the_apps_clock(engine):
    """By the answer that was the fastest of the last ten: the others were under way
    for longer, and say an earlier time."""
    def at(*answers):
        said_ = "".join(f"now = {now}; clock.said({time});" for now, time in answers)
        value = js(engine, "(() => { let now = 0; const clock = Clock(() => now); "
                           f"{said_} return [clock.at(1000)]; }})()")
        return value[0]

    assert at() is None and at((500, 0)) is None                    # none, and one without a time
    assert at((500, 90_500)) == 91_000
    assert at((500, 90_100), (700, 90_690), (900, 90_800)) == 90_990
    assert at((500, 90_500), *((1000 + 100 * i, 90_900 + 100 * i) for i in range(10))) == 90_900


class TestTheLineThatSaysWhy:
    """What stopped a press, over the page's end on a tablet (Note in taps.js)."""

    @pytest.fixture
    def line(self, engine):
        loaded = engine.evaluate(
            "var shown = [], due = [], down = false,"
            " note = Note((text, solid) => shown.push([text, solid]),"
            " (done, ms) => due.push([done, ms]), () => down),"
            " waits = () => { const [done, ms] = due.shift(); done(); return ms; };")
        assert not loaded.isError(), loaded.toString()
        return lambda code: js(engine, f"[{code}]")[-1]

    SETTLE_MS = pages.SETTLE_S * 1000

    def test_a_tap_goes_through_it_and_later_closes_it(self, line):
        """It lay over the power's keys, and a tap on it switched the shields off."""
        assert line("note.says('Why.')") is True and line("shown") == [["Why.", False]]
        assert line("note.says('Why.')") is False and line("shown.length") == 1     # as before
        assert line("waits()") == self.SETTLE_MS and line("shown.pop()") == ["Why.", True]
        assert line("note.close()") is True

    def test_the_second_tap_of_two_presses_nothing_either(self, line):
        """The first one closed it, and the second switched the shields off."""
        line("note.says('Why.'), waits(), note.close()")
        assert line("shown.pop()") == ["", True]                # gone, and in the way yet
        assert line("note.close()") is False and line("note.says('')") is False
        assert line("shown.length") == 2
        assert line("waits()") == self.SETTLE_MS and line("shown.pop()") == ["", False]
        # The same words are new again, and come up as any others.
        assert line("note.says('Why.')") is True and line("shown.pop()") == ["Why.", False]

    def test_nor_as_its_time_is_over_or_it_says_something_else(self, line):
        """With one tap, a moment after."""
        line("note.says('Why.'), waits(), note.says('Else.')")
        assert line("shown.pop()") == ["Else.", True] and line("due.length") == 0
        line("note.says('')")
        assert line("shown.pop()") == ["", True]
        # Another one comes up meanwhile: it is still in the way, and stays so.
        line("note.says('Why.')")
        assert line("shown.pop()") == ["Why.", True]
        assert line("waits(), shown.length") == 2

    def test_one_that_went_or_changed_takes_no_tap_by_the_old_ones_time(self, line):
        line("note.says('Why.'), note.says('Else.')")
        assert line("waits(), shown.pop()") == ["Else.", False]
        assert line("note.says(''), shown.pop()") == ["", False]        # nobody saw it settle
        assert line("waits(), shown.length") == 1
        line("note.says('Why.'), note.close(), waits()")
        assert line("shown.pop()") == ["", False]

    def test_a_finger_that_is_down_yet_keeps_its_key(self, line):
        """It was there before the line took the taps, and its press was lost."""
        line("note.says('Why.'), down = true, waits()")
        assert line("shown.pop()") == ["Why.", False]
        assert line("waits(), shown.length") == 0
        assert line("down = false, waits()") < 100 and line("shown.pop()") == ["Why.", True]


def test_a_page_goes_back_to_where_it_was_scrolled(engine):
    """One moment without word of the ship, and a tablet's page was at its top."""
    def drawn(*steps) -> list:
        calls = ", ".join(f"rests.drawn({json.dumps(step)[1:-1]})" for step in steps)
        return js(engine, f"(() => {{ const rests = Rests(); return [{calls}]; }})()")

    # How far down it was, whether it is the same page, and whether it only says why.
    assert drawn((0, False, False), (300, True, False), (300, True, True), (0, True, True),
                 (0, True, False), (300, True, False)) == [None, None, None, None, 300, None]
    # Not another page, which the player or Auto switch opened meanwhile.
    assert drawn((300, True, False), (300, True, True), (0, False, True),
                 (0, True, False)) == [None, None, None, 0]
    assert drawn((300, True, True), (0, False, False), (40, True, False)) == [None, None, None]


def test_a_page_is_held_by_where_most_of_its_keys_went(engine):
    """For how far each moved by itself, as some come or go. The first one held it, also where
    that was out of sight or moved alone, and those the player saw jumped by a row."""
    by_hand = [([0, 0, 0, -86, -86], 0),        # one went, and those after it moved up
               ([-86, 0, 0, 0.6], 1),           # the first did alone, to beside another
               ([40, 0, 40.4, 40], 0),          # a line came over all of them but one
               ([0, 1, 1], 1),                  # a pixel off is not where it was
               ([0, 40], 0)]                    # as many: the first of them
    chance = random.Random(8)
    many = [moves for moves, _holds in by_hand] + [
        [chance.choice((0, 0, 40, -86)) + chance.uniform(-0.8, 0.8)
         for _ in range(chance.randint(1, 14))] for _ in range(400)]
    here = [pages.steadiest(moves) for moves in many]
    assert here[:len(by_hand)] == [holds for _moves, holds in by_hand]
    assert js(engine, f"{json.dumps(many)}.map((moves) => steadiest(moves))") == here


def test_a_tablet_knows_how_a_page_was_drawn_until_that_changes_for_good(engine):
    """Closer together, and how much smaller (Looks in taps.js). The app has a count of that.
    A page drawn small in German stayed so in English for as long as the tablet was on."""
    def known(*steps) -> list:
        return js(engine, "(() => { const looks = Looks();"
                          " const crowd = (page) => looks.closer.add(page);"
                          " const shrink = (page, much) => looks.smaller.set(page, much);"
                          f" {'; '.join(steps)};"
                          " return [[...looks.closer], [...looks.smaller]]; })()")

    drawn = "looks.heard(3)", "crowd('flight 900x600')", "shrink('flight 900x600', 0.88)"
    there = [["flight 900x600"], [["flight 900x600", 0.88]]]
    # The same count comes with every answer, and none with a tab of the drawer's own.
    assert known(*drawn) == known(*drawn, "looks.heard(3)") == there
    assert known(*drawn, "looks.heard(undefined)", "looks.heard(3)") == there
    for forgets in ("looks.heard(4)", "looks.heard(0)", "looks.forget()"):
        assert known(*drawn, forgets) == [[], []], forgets
    assert known(*drawn, "looks.heard(4)", "crowd('foot 900x600')", "looks.heard(4)") == [
        ["foot 900x600"], []]

    def tries(*steps) -> list:
        return js(engine, f"(() => {{ const looks = Looks(), out = []; {'; '.join(steps)};"
                          " for (const tall of [899, 898.5, 850])"
                          " out.push(looks.tries('foot', tall));"
                          " return out; })()")

    # One that scrolls all the same is tried again only once there is less on it.
    assert tries() == tries("looks.smaller.set('foot', 0.88)") == [True, True, True]
    assert tries("looks.scrolls('foot', 899.6)") == [False, True, True]
    assert tries("looks.scrolls('foot', 899.6)", "looks.scrolls('foot', 850)") == [False] * 3
    assert tries("looks.scrolls('foot', 850)", "looks.forget()") == [True, True, True]


class TestFollowingOnATablet:
    """Which page it goes to (Follow in taps.js). A step is what the player does, the
    page that shows, and in a fight what they do apart from it."""

    @pytest.fixture
    def goes(self, engine):
        def run(*steps, off="") -> list:
            """*off* is a page that is switched off."""
            script = [f"const f = Follow(), out = [], has = (page) => page !== {json.dumps(off)};"]
            for step in steps:
                if step == "picked":
                    script.append("f.picked();")
                else:
                    doing, here, *apart = step
                    word = {"doing": doing, "apart": (apart or [doing])[0]} if doing else {}
                    script.append(f"out.push(f.next({json.dumps(word)}, {json.dumps(here)}, has));")
            return js(engine, f"(() => {{ {' '.join(script)} return out; }})()")
        return run

    def test_only_as_what_the_player_does_changes(self, goes):
        assert goes(("flight", "salvage"), ("flight", "flight"), ("mining", "flight"),
                    ("mining", "mining"), ("mining", "salvage")) == [
                        "flight", "", "mining", "", ""]
        # Already there, a tab of the drawer's own, and no word from the app.
        assert goes(("flight", "flight"), ("mining", ""), (None, "flight"), ("mining", "flight"),
                    ("foot", "flight")) == ["", "", "", "", "foot"]

    def test_a_tab_picked_by_hand_stays_until_they_do_something_else(self, goes):
        """Also when the page hears only then of what they did before: it was on
        Minerals, or its connection was gone."""
        assert goes(("flight", "flight"), "picked", ("mining", "foot"), ("mining", "foot"),
                    ("salvage", "foot")) == ["", "", "", "salvage"]

    def test_a_hit_takes_them_to_flight_and_back(self, goes):
        """Back to what they do, and not to another page that they had picked."""
        assert goes(("mining", "mining"), ("fight", "mining", "mining"),
                    ("fight", "flight", "mining"), ("mining", "flight")) == [
                        "", "flight", "", "mining"]
        assert goes(("flight", "flight"), "picked", ("flight", "salvage"),
                    ("fight", "salvage", "flight"), ("flight", "flight")) == ["", "", "flight", ""]
        # On Flight already nothing moves.
        assert goes(("flight", "flight"), ("fight", "flight", "flight"),
                    ("flight", "flight")) == ["", "", ""]

    def test_a_page_that_is_switched_off_is_not_gone_to(self, goes, engine):
        """Nor does it count as gone there: the page that the player picked stays."""
        assert goes(("mining", "mining"), ("fight", "mining", "mining"), ("mining", "mining"),
                    ("flight", "mining"), ("salvage", "mining"), off="flight") == [
                        "", "", "", "", "salvage"]
        assert goes(("mining", "mining"), "picked", ("mining", "salvage"),
                    ("fight", "salvage", "mining"), ("mining", "salvage"), off="flight") == [""] * 4
        # Salvaging they pick Mining, land, are hit, and that is over.
        assert goes(("salvage", "salvage"), "picked", ("salvage", "mining"), ("flight", "mining"),
                    ("fight", "mining", "flight"), ("flight", "mining"), off="flight") == [""] * 5
        assert js(engine, "(() => { const f = Follow();"
                          " f.next({doing: 'flight', apart: 'flight'}, '');"
                          " return [f.now('salvage', () => false), f.now('salvage', () => true)];"
                          " })()") == ["", "flight"]

    def test_the_end_of_a_fight_is_nothing_they_did(self, goes):
        assert goes(("fight", "mining", "mining"), "picked", ("fight", "salvage", "mining"),
                    ("mining", "salvage")) == ["flight", "", ""]
        # Flight opened by hand is one they picked too.
        assert goes(("mining", "mining"), "picked", ("mining", "flight"),
                    ("fight", "flight", "mining"), ("mining", "flight"),
                    ("salvage", "flight")) == ["", "", "", "", "salvage"]
        # Over to salvage in it, after they picked the page and before.
        assert goes(("fight", "mining", "mining"), "picked", ("fight", "foot", "mining"),
                    ("fight", "foot", "salvage"), ("salvage", "foot")) == [
                        "flight", "", "", "salvage"]
        assert goes(("fight", "mining", "mining"), ("fight", "flight", "salvage"), "picked",
                    ("fight", "foot", "salvage"), ("salvage", "foot"),
                    ("mining", "foot")) == ["flight", "", "", "", "mining"]

    def test_switched_on_in_a_fight_it_goes_back_after_it(self, engine, advanced):
        """It opened that page, not the player."""
        said = js(engine, "(() => { const f = Follow();"
                          " const mining = {doing: 'mining', apart: 'mining'};"
                          " const fight = {doing: 'fight', apart: 'mining'};"
                          " f.next(mining, ''); f.next(fight, ''); f.picked(); f.next(fight, '');"
                          " return [f.now('salvage'), f.next(mining, 'flight')]; })()")
        assert said == ["flight", "mining"]
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("salvage")
        advanced._on_page_asked(advanced._cockpit["salvage"], pages.FOLLOW)      # off
        feed(advanced, HIT, doing("mining"))
        assert advanced._current == "salvage"
        advanced._on_page_asked(advanced._cockpit["salvage"], pages.FOLLOW)
        assert advanced._current == "flight"
        now[0] += sco_cockpit.FIGHT_S + 1
        feed(advanced, SHIP, doing("mining"))
        assert advanced._current == "mining"

    @pytest.mark.parametrize("off", ["", "flight", "mining"])
    def test_the_drawer_goes_where_a_tablet_goes(self, engine, advanced, monkeypatch, off):
        """Whatever happens in whatever order, and with a page switched off: the rules are
        written twice."""
        there = [page for page in ("flight", "mining", "salvage") if page != off]
        advanced.set_sections([name for name in SECTION_ICONS if name not in (*COCKPIT_FOR, off)])
        monkeypatch.setattr(advanced, "draw_cockpit", lambda: None)     # nobody looks
        monkeypatch.setattr(advanced._controls, "press", lambda *_press: None)
        things = {"hit": {"lights": (("HIT", LIGHT_MAJOR),)}, "quiet": {"lights": ()},
                  "gear down": {"gear": "deployed"}, "gear up": {"gear": "retracted"},
                  "land": {"landed": True}, "take off": {"landed": False},
                  "nav": {"master_mode": "nav"}, "scm": {"master_mode": "scm"},
                  "mining": "mining", "guns": "combat", "over": None, "gone": None,
                  "press combat": "combat", "leave it": "combat",
                  **{f"pick {page}": page for page in there}}
        chance, went, fights = random.Random(3), set(), set()
        for _ in range(150):
            now, ship, player = [100.0], replace(SHIP, lights=()), PLAYER
            advanced._doing = Doing(lambda now=now: now[0])
            advanced.doing = ""
            if advanced._current != there[0]:
                advanced.open_section(there[0])
            engine.evaluate(f"var f = Follow(), here = {json.dumps(there[0])},"
                            f" has = (page) => page !== {json.dumps(off)};")
            done = []

            def both_hear(*frame):
                before, on = advanced.doing, advanced._current
                feed(advanced, *frame)
                word = ({"doing": advanced.doing, "apart": advanced.doing_apart}
                        if frame[1] is not None else {})
                here = js(engine, f"(here = f.next({json.dumps(word)}, here, has) || here)")
                assert advanced._current == here, " / ".join(done)
                went.add(here)
                if before != advanced.doing and FIGHT in (before, advanced.doing):
                    fights.add(("over" if before == FIGHT else "begins", here != on))

            for what in ["quiet", *chance.choices(list(things), k=9)]:
                done.append(what)
                now[0] += sco_cockpit.FIGHT_S + 1 if what == "over" else 1
                if what == "press combat":          # the key of that mode, over the page
                    controls = advanced._controls
                    if not controls.there("operator") or controls.needs("operator", "combat"):
                        continue                    # no such key, or one that only says SCM
                    page = advanced._cockpit[advanced._current]
                    advanced._on_page_pressed(page, "operator", "combat")
                    js(engine, "[f.picked(), here = has('flight') ? 'flight' : here]")
                    both_hear(ship, player)         # the ship is in it a moment later
                    player = doing("combat")
                elif what == "leave it":            # the key that is lit, once more
                    if player.operator_mode != "mining" or not advanced._controls.there("mode"):
                        continue
                    advanced._on_page_pressed(
                        advanced._cockpit[advanced._current], "operator", OFF)
                    both_hear(ship, player)
                    player = doing("combat")
                elif what.startswith("pick "):
                    if advanced._current == things[what]:
                        continue                    # that closes the drawer
                    advanced.open_section(things[what])
                    js(engine, f"[f.picked(), here = {json.dumps(things[what])}]")
                elif isinstance(things[what], dict):
                    ship = replace(ship, **things[what])
                elif things[what]:
                    player = doing(things[what])
                if what == "over":
                    ship = replace(ship, lights=())
                both_hear(*((None, None) if what == "gone" else (ship, player)))
        assert went == set(there)
        # Fights that took them to another page as they began and as they were over, and that
        # left them where they were.
        assert off or fights == set(itertools.product(("begins", "over"), (True, False)))

    def test_switched_on_it_goes_there_at_once(self, engine):
        said = js(engine, "(() => { const f = Follow(); const before = f.now('salvage');"
                          " f.next({doing: 'mining', apart: 'mining'}, 'mining');"
                          " return [before, f.now('salvage'), f.now('mining'), f.now('')]; })()")
        assert said == ["", "mining", "", ""]


class TestATap:
    """What becomes of a press (Taps in taps.js), its clock and the app's answers in
    the test's hands."""

    @pytest.fixture
    def taps(self, engine):
        loaded = engine.evaluate("""
            var clock = 0, went = [], drawn = 0, waiting = [], timers = [];
            var taps = Taps((control, choice, at) => {
                went.push(`${control}:${choice}@${at}`);
                return new Promise((done) => waiting.push(done));
            }, () => { drawn += 1; }, () => clock, (done, ms) => timers.push([clock + ms, done]));
        """)
        assert not loaded.isError(), loaded.toString()

        def run(code):
            value = js(engine, f"[{code}]")         # so that there always is one
            for _ in range(5):                      # what a promise sets going
                QApplication.processEvents()
            return value[-1]
        return run

    def test_it_is_lit_at_once_and_until_the_app_has_followed(self, taps):
        taps("taps.press('gear', 'down', true)")
        assert taps("[taps.on('gear'), drawn, went]") == ["down", 1, ["gear:down@0"]]
        taps("clock = 100, waiting[0](true)")
        assert taps("[taps.on('gear'), timers[0][0]]") == ["down", 100 + 600 + 20]
        assert taps("(clock = 699, taps.on('gear'))") == "down"
        assert taps("(clock = 701, taps.on('gear'))") is None
        # Longer on a slow Wi-Fi, where the app's word takes as long again.
        taps("taps.press('gear', 'up', true)")
        taps("clock += 900, waiting[1](true)")
        assert taps("(clock += 1799, taps.on('gear'))") == "up"
        assert taps("(clock += 2, taps.on('gear'))") is None

    def test_a_lost_one_goes_out_at_once(self, taps):
        """It stayed lit for nine seconds, with the ship as it was."""
        taps("taps.press('gear', 'down', true)")
        taps("clock = 3000, waiting[0](false)")
        assert taps("[taps.on('gear'), drawn, timers.length]") == [None, 2, 0]

    def test_two_on_one_control_arrive_in_their_order(self, taps):
        """The second one overtook the first when that had to be sent again, and the
        gear ended the other way round."""
        for press in ("'gear', 'down', true", "'gear', 'up', true", "'lights', 'on', true"):
            taps(f"taps.press({press})")
        assert taps("went") == ["gear:down@0", "lights:on@0"]
        taps("clock = 400, waiting[0](true)")
        assert taps("went") == ["gear:down@0", "lights:on@0", "gear:up@0"]
        assert taps("(clock = 5000, taps.on('gear'))") == "up"      # still on its way
        # One that had to wait too long is not sent: the ship has moved on.
        taps("taps.press('gear', 'down', true)")
        # The app takes one for just as long.
        waited = int(LATE_S * 1000)
        taps(f"clock += {waited + 1}, waiting[2](true)")
        assert len(taps("went")) == 3 and taps("taps.on('gear')") is None
        taps("taps.press('gear', 'down', true)")                     # and the next one goes
        assert taps("went")[3:] == [f"gear:down@{5000 + waited + 1}"]
        taps("taps.press('gear', 'up', true)")
        taps(f"clock += {waited}, waiting[3](true)")
        assert len(taps("went")) == 5

    def test_what_the_game_says_nothing_about_is_never_lit(self, taps):
        taps("taps.press('ship', 'dock', false)")
        taps("waiting[0](true)")
        assert taps("[taps.on('ship'), drawn, went.length]") == [None, 0, 1]

    def test_the_apps_note_puts_all_of_them_out(self, taps):
        taps("taps.press('gear', 'down', true)")
        assert taps("(taps.clear(), taps.on('gear'))") is None


class TestTheShape:
    @pytest.mark.parametrize("width, height, zoom, side, lying, narrow", [
        (1180, 820, 1.0, True, True, False),                # the tablet it is made for
        (820, 1180, 1.0, False, False, False),
        (2560, 1440, 1440 / 820, True, True, False),        # a 2K monitor, and upright
        (1440, 2560, 1440 / 820, False, False, False),
        (3840, 2160, 2160 / 820, True, True, False),
        (3440, 1440, 1440 / 820, True, True, False),
        (1024, 768, 1024 / 1180, True, True, False),        # a small tablet: a little smaller
        (960, 600, 0.85, True, True, False),
        (390, 844, 1.0, False, False, True),                # phones scroll
        (844, 390, 1.0, True, False, False),
        (320, 568, 1.0, False, False, True),
        (7680, 4320, 4320 / 820, True, True, False),        # an 8K one
        (20000, 15000, 12.0, True, True, False),
    ])
    def test_a_screen(self, engine, width, height, zoom, side, lying, narrow):
        shape = js(engine, f"Fit.shape({width}, {height})")
        assert shape["zoom"] == pytest.approx(zoom)
        assert (shape["side"], shape["lying"], shape["narrow"]) == (side, lying, narrow)
        assert shape["phone"] == (min(width, height) < 500)

    @pytest.mark.parametrize("width, height, scale, lying, narrow", [
        (340, 520, 1.0, False, True),                       # as it leaves the drawer
        (COCKPIT_LONG, COCKPIT_SHORT, 1.0, True, False),
        (COCKPIT_SHORT, COCKPIT_LONG, 1.0, False, False),
        (2560, 1440, 2.35, True, False), (1900, 1000, 1.6, True, False),
        (COCKPIT_NARROW - 1, 900, 1.0, False, True), (COCKPIT_LYING, 400, 1.0, True, False),
        (100, 100, 1.0, False, True), (99999, 99999, 12.0, False, False),
    ])
    def test_a_window(self, width, height, scale, lying, narrow):
        assert cockpit_scale(width, height) == scale
        shape = cockpit_shape(width / scale, height / scale)
        assert (shape.lying, shape.narrow) == (lying, narrow)

    def test_the_two_are_made_for_the_same(self):
        script = (TABLET / "fit.js").read_text(encoding="utf-8")
        numbers = {name: float(value) for name, value in
                   re.findall(r"const (\w+) = ([\d.]+);", script)}
        for name, here in (("LONG", COCKPIT_LONG), ("SHORT", COCKPIT_SHORT),
                           ("LYING", COCKPIT_LYING), ("NARROW", COCKPIT_NARROW)):
            assert here == pytest.approx(numbers[name] / pages.TABLET_PX, abs=1), name

    @pytest.mark.parametrize("count, fitting, width, height, across", [
        (7, 7, 1000, 60, 7), (7, 5, 700, 130, 4), (5, 4, 500, 130, 3), (4, 3, 300, 130, 2),
        (6, 5, 500, 60, 3), (3, 4, 400, 60, 3), (1, 5, 500, 60, 1),
        (6, 6, 500, 300, 3),                    # room for a second row
        (4, 4, 400, 260, 2), (5, 5, 500, 300, 5),       # five leave a gap in two
        (34, 9, 1000, 260, 9),
    ])
    def test_how_many_keys_to_a_row(self, count, fitting, width, height, across):
        assert keys_across(count, fitting, width, height) == across

    @pytest.mark.parametrize("width, height, across", [
        (410, 180, 5), (410, 82, 5), (150, 500, 2),
        (330, 390, 2),                          # a tall panel: no two rows far apart
        (150, 82, 5)])                          # no room for any other
    def test_the_ships_ten_lights_suit_their_panel(self, width, height, across):
        assert keys_across(10, 5, width, height, LAMP) == across

    def test_a_tablet_has_as_many(self, engine):
        for count, fitting, width, height in itertools.product(
                (1, 2, 3, 4, 5, 6, 7, 12, 34), (1, 2, 3, 5, 9), (180, 420, 1000),
                (0, 60, 140, 320)):
            args = f"{count}, {fitting}, {width}, {height}"
            assert js(engine, f"Fit.keysAcross({args})") == keys_across(
                count, fitting, width, height), args
            assert js(engine, f"Fit.keysAcross({args}, Fit.LAMP)") == keys_across(
                count, fitting, width, height, LAMP), args

    @pytest.mark.parametrize("name, piece", [("KEY", KEY), ("LAMP", LAMP)])
    def test_a_block_is_made_of_the_same(self, engine, name, piece):
        for part, value in piece._asdict().items():
            assert js(engine, f"Fit.{name}.{part}") == value

    @pytest.mark.parametrize("name, width, size", [
        ("Hurston", 400, 60),                               # as large as the figures
        ("Port Tressler", 300, 45.2),                       # smaller, on one line still
        ("MIC-L1 Shallow Frontier Station", 300, 30),       # on two of half the height
        ("MIC-L1 Shallow Frontier Station", 200, 24.5),
        ("MIC-L1 Shallow Frontier Station", 100, LEAST_NAME)])  # and on as many as it takes
    def test_how_large_a_places_name_is(self, name, width, size):
        """That one was four lines tall in the letters of the figures, and pushed what is under
        it off the page. Letters here are half as wide as they are tall."""
        assert name_size(name, lambda text: 30 * len(text), width, 60) == pytest.approx(
            size, abs=0.1)

    def test_a_tablet_writes_it_as_large(self, engine):
        chance = random.Random(4)
        for _ in range(200):
            name = " ".join("x" * chance.randint(1, 12) for _ in range(chance.randint(1, 5)))
            width, big = chance.randint(40, 700), chance.randint(40, 104)
            size = name_size(name, lambda text: big * len(text) / 2, width, big)
            wide = f"(text) => {big} * text.length / 2"
            assert js(engine, f"Fit.nameSize('{name}', {wide}, {width}, {big})") == pytest.approx(
                size)
            # On as many lines as it has then it is no taller than a figure.
            lines = 1 if size * len(name) / 2 <= width else 2
            assert size == LEAST_NAME or size * lines <= big, (name, width, big)


# -- the overlay's page --------------------------------------------------------------------------

SIZES = ((316, 620), (340, 520), (430, 700), (607, 874), (700, 500), (874, 607), (1300, 700))


@pytest.fixture
def page_of(drawer):
    """``page_of("flight", 874, 607)``: that tab, filled, in a window so large."""
    made = []

    def show(name, width, height, theme="scle", presses=True, tools=(), painted=True):
        page = pages.CockpitPage(name)
        made.append(page)
        page.apply_colors(OverlayColors.for_theme(theme))
        page.resize(width, height)
        page.show()
        page.show_page(cockpit(drawer, presses), list(tools))
        for _ in range(3):
            QApplication.processEvents() if painted else page._settle()
        return page

    yield show
    for page in made:
        page.hide()
        page.deleteLater()


def parts_in(part) -> list:
    return [part, *(each for kid in getattr(part, "kids", ()) for each in parts_in(kid))]


def look_of(page) -> tuple:
    """How it is drawn to fit: its shape, how much smaller (0 for one that scrolls all the
    same), and how far it scrolls."""
    return page.canvas._shape, page._drawn, page._scroll.verticalScrollBar().maximum()


class TestTheOverlaysPage:
    @pytest.mark.parametrize("scene", SCENES)
    @pytest.mark.parametrize("width, height", SIZES)
    def test_every_part_is_in_its_place(self, drawer, page_of, scene, width, height):
        """Inside its page, its panel and its size, and no two on each other."""
        feed(drawer, *SCENES[scene])
        for name in PAGES:
            page = page_of(name, width, height)
            for canvas in (page.strip, page.canvas):
                if canvas._part is None or not canvas.isVisible():
                    continue
                whole = QRectF(canvas.rect()).adjusted(-1, -1, 1, 1)
                every = parts_in(canvas._part)
                for part_ in every[1:]:
                    at, kids_ = part_.at, getattr(part_, "kids", ())
                    assert at.width() > 0 and at.height() > 0, (name, type(part_).__name__)
                    assert whole.contains(at), (name, type(part_).__name__, at, whole)
                    if canvas is page.canvas:
                        needs = part_.height(at.width())
                    else:                               # over the page a key is lower
                        needs = canvas._look.text_height(
                            part_.name, canvas._look.font(part_.size, 600), at.width()
                        ) if isinstance(part_, pages.Key) else 0
                    assert at.height() >= needs - 1, (name, type(part_).__name__, part_.node)
                    for one, other in itertools.combinations(kids_, 2):
                        both = one.at.intersected(other.at)
                        assert min(both.width(), both.height()) <= 1.01, (name, one, other)
            page.grab()                                     # and it draws

    @pytest.mark.parametrize("name, size, grid", [
        ("flight", (874, 800), (10, 1)), ("flight", (607, 874), (10, 1)),
        ("flight", (420, 800), (10, 1)), ("flight", (316, 620), (5, 2))])
    def test_the_ships_lights_as_they_fit_their_panel(self, drawer, page_of, name, size, grid):
        """In a row where there is room, and never so narrow that nobody can read them."""
        feed(drawer)
        page = page_of(name, *size)
        [lights] = [part_ for part_ in parts_in(page.canvas._part)
                    if isinstance(part_, pages.Lamps) and part_.node["lamps"][0][0] in ANNUNCIATORS]
        assert lights.grid() == grid
        assert lights.at.width() / grid[0] > LAMP.least * lights.look.unit

    def test_the_rows_of_a_block_stay_together(self, drawer, page_of):
        """Also in a panel far taller than they need, and there in the middle."""
        feed(drawer)
        page = page_of("flight", 1400, 1390)
        unit = page.canvas._look.unit
        [fire] = [part_ for part_ in parts_in(page.canvas._part)
                  if isinstance(part_, pages.Keys) and part_.kids[0].ident == "gimbals:"]
        tops = sorted({round(key.at.top(), 3) for key in fire.kids})
        tall = fire.kids[0].at.height()
        assert len(tops) > 1 and all(
            low - high == pytest.approx(tall + KEY.gap * unit, abs=0.01)
            for high, low in zip(tops, tops[1:]))
        assert tall == pytest.approx(KEY.tall * unit)
        over, under = tops[0] - fire.at.top(), fire.at.bottom() - tops[-1] - tall
        assert over > 2 * KEY.gap * unit and over == pytest.approx(under, abs=0.01)

    def test_icons_take_the_room_that_the_keys_have_to_spare(self, drawer, page_of):
        """One size for a block, never so large that a name has too little."""
        feed(drawer, IDLE)
        sizes = set()
        for width, height in ((874, 607), (607, 874), (1900, 1000), (316, 620)):
            for name in PAGES:
                page = page_of(name, width, height)
                if page.message:
                    continue
                for block in parts_in(page.canvas._part):
                    if not isinstance(block, pages.Keys):
                        continue
                    unit = block.look.unit
                    [icon] = {key.icon for key in block.kids}
                    sizes.add(round(icon / unit))
                    for key in block.kids:
                        least = key.height(key.at.width()) + icon - key._icon_size()
                        assert icon == key._icon_size() or least <= key.at.height() + 0.5, (
                            name, key.name)
        assert min(sizes) == 22 and max(sizes) == KEY.icon

    def test_with_the_controls_off_the_modes_are_lights_in_a_row(self, drawer, page_of):
        feed(drawer)
        for width, height in ((874, 607), (316, 620)):
            page = page_of("flight", width, height, presses=False)
            [modes] = page.strip._part.modes
            assert modes.grid() == (2, 1)
            assert modes.at.height() == pytest.approx(page.strip._part.tall, abs=1)

    @pytest.mark.parametrize("name", ["flight", "mining", FOOT])
    def test_what_is_painted_again_gives_the_same_picture(self, drawer, page_of, name):
        """A new frame paints the panels that are not as they were, five times a
        second beside a game. What is on the screen then is what a page painted
        whole has."""
        rng, screen = random.Random(7), QGuiApplication.primaryScreen()
        frames = [(replace(
            SHIP, speed=rng.random() * 900, g_force=rng.random() * 5, shields=rng.random(),
            shield_faces=tuple(rng.random() for _ in range(4)), hull=rng.random(),
            gear=rng.choice(("retracted", "deployed")), lights_on=rng.random() < 0.5,
            master_mode=rng.choice(("scm", "scm", "nav")), guns=SHIP.guns[:rng.randint(0, 3)],
            altitude_m=rng.choice((None, 1840.0))),
            replace(WALKING if name == FOOT else PLAYER, heart_rate=60 + rng.randint(0, 40),
                    contract=rng.choice((None, PLAYER.contract)))) for _ in range(12)]
        for size in ((316, 620), (874, 607)):
            feed(drawer, *frames[0]) if name != FOOT else feed(drawer, None, frames[0][1])
            page = page_of(name, *size)
            for turn, (ship, player) in enumerate(frames):
                feed(drawer, None if name == FOOT else ship, player)
                bar = page._scroll.verticalScrollBar()
                bar.setValue(bar.maximum() * (turn % 3) // 2)       # a panel half in sight
                page.show_page(cockpit(drawer), [])
                QApplication.processEvents()
                shown = screen.grabWindow(int(page.winId())).toImage()
                assert not shown.isNull()
                page.canvas.update()
                page.strip.update()
                QApplication.processEvents()
                assert _apart(shown, screen.grabWindow(int(page.winId())).toImage()) <= 2, (
                    name, size, turn)

    def test_a_line_between_two_pixels_is_painted_again_whole(self):
        """As at 125 %, where a panel's edge is in the pixel beside it too."""
        assert pages._around(QRectF(10.6, 20.6, 30, 10)) == QRect(9, 19, 33, 13)

    @pytest.mark.parametrize("theme", ["scle", "RSI", "ANVL"])
    def test_a_figure_that_had_to_shrink_is_as_tall_as_before(self, qapp, theme):
        """Or the keys under it would move with its digits, ten times a second."""
        look = pages.Look(OverlayColors.for_theme(theme))
        heights = {pages.Figure(look, {"text": text, "unit": "m/s", "name": "Speed"}).height(150)
                   for text in ("7", "312", "1,204", "88,888", "888,888.8")}
        assert len(heights) == 1

    @pytest.mark.parametrize("theme", ["scle", "RSI", "DRAK"])
    def test_a_figure_stays_on_its_line(self, qapp, monkeypatch, theme):
        """The shields' total broke before its percent sign in RSI's wide font, and only
        halves of both were there. The name of a place may, and what a scan found."""
        look = pages.Look(OverlayColors.for_theme(theme))
        drawn, real = [], pages.Look.write_big
        monkeypatch.setattr(pages.Look, "write_big", lambda self, by, room, lines, font, *rest: (
            drawn.append((lines, font, room)), real(self, by, room, lines, font, *rest)))
        # Letters do not shrink evenly, and a text that was sized for its room is a little wider
        # as it is painted: "1 × Copper" had two lines in some makers' fonts, over what is under it.
        wrapped = pages.Look._lines
        monkeypatch.setattr(pages.Look, "_lines", staticmethod(
            lambda said, font, width: wrapped(said, font, width * 0.9)))

        def rows(part, width) -> int:
            """How many lines it is painted on, no taller than what is kept for them."""
            drawn.clear()
            part.put(QRectF(0, 0, width, part.height(width)))
            _drawn(20, lambda painter: part.paint(painter, None))
            [(lines, font, room)] = drawn
            assert len(lines) * look.big_line(font) <= room.height() + 1, (lines, width)
            return len(lines)

        for width in range(40, 200, 5):
            for text in ("85 %", "100 %", "1,840"):
                part = pages.Instruments(look, {"sides": [[], [], [
                    {"t": "figure", "text": text, "unit": "", "name": "Shields"}]]})
                assert rows(part, width) == 1, (text, width)
        copper = pages.Figure(look, {"text": "1 × Copper", "name": ""})
        needs = look.text_width("1 × Copper", look.big(copper.big))
        assert [rows(copper, needs + more) for more in range(0, 40, 4)] == [1] * 10
        for width in range(100, 420, 8):
            for place in ("Hurston", "New Babbage", "MIC-L1 Shallow Frontier Station"):
                rows(pages.Jump(look, {"to": place, "state": "Idle"}), width)
        assert rows(pages.Jump(look, {"to": "Port Tressler Station", "state": ""}), 220) > 1
        assert rows(pages.Figure(look, {"text": "6 × Quantainium", "name": ""}), 160) > 1

    def test_what_a_figure_is_stands_clear_of_it(self, qapp, monkeypatch):
        """As on a tablet. The g of Tungsten ran into the line under it."""
        look = pages.Look(OverlayColors.for_theme("scle"))
        at = {}
        monkeypatch.setattr(pages.Look, "write", lambda self, _by, room, said, *_rest: (
            at.setdefault(said, room)))
        figure = pages.Figure(look, {"text": "2 × Tungsten", "name": "Signature 7,740"})
        figure.put(QRectF(0, 0, 900, figure.height(900)))
        _drawn(20, lambda painter: figure.paint(painter, None))
        gap = at["Signature 7,740"].y() - look.big_line(look.big(figure.big))
        style = (TABLET / "cockpit.css").read_text(encoding="utf-8")
        assert gap == pytest.approx(6 * look.unit) and ".big + .hint { margin-top: 6px; }" in style
        assert at["Signature 7,740"].height() == pytest.approx(
            look.text_height("Signature 7,740", look.font(16), 900))

    @pytest.mark.parametrize("theme", THEME_CHOICES)
    def test_a_makers_figures_are_as_large_as_on_a_tablet(self, drawer, page_of, theme):
        """And their lines as high: Drake's font has taller ones of its own, and Flight scrolled
        in a window of 1900 x 1000."""
        style = (TABLET / "cockpit.css").read_text(encoding="utf-8")
        assert f", 104px)/{BIG_LINE}" in style
        feed(drawer)
        page = page_of("flight", 1900, 1000, theme=theme)
        look = page.canvas._look
        speed = next(part for part in parts_in(page.canvas._part) if type(part) is pages.Figure)
        font, _small, _beside, tall, _text = speed._fonts(10_000)
        assert font.pointSizeF() / 0.75 / look.unit == pytest.approx(speed.big, rel=0.01)
        assert tall / look.unit == pytest.approx(speed.big * BIG_LINE, rel=0.01)
        assert 42 <= speed.big <= 104

    def test_a_place_has_the_height_its_panel_can_spare(self, qapp):
        """Never more than it needs of a page with none to spare, whatever the name."""
        look = pages.Look(OverlayColors.for_theme("scle"))
        level = {"t": "gauge", "name": "Spool", "level": 1, "text": "100 %", "look": ""}
        for name in ("Hurston", "MIC-L1 Shallow Frontier Station"):
            stack = pages.make(look, {"t": "stack", "kids": [
                {"t": "jump", "to": name, "state": "Traveling"}, level]})
            jump, spool = stack.kids
            jump.big = 73
            least = 45 * look.unit
            assert jump.height(480) == pytest.approx(least, abs=1)
            stack.put(QRectF(0, 0, 480, stack.height(480)))
            assert jump.at.height() == pytest.approx(least, abs=1)
            stack.put(QRectF(0, 0, 480, stack.height(480) + 10))
            assert jump.at.height() == pytest.approx(least + 10, abs=1)
            stack.put(QRectF(0, 0, 480, stack.height(480) + 500))
            assert jump.at.height() == pytest.approx(73 * BIG_LINE * look.unit) == jump.most()
            # Where the smallest letters do not go on two lines it gets as many as it takes.
            lines = look.lines(name, look.big(LEAST_NAME), jump._room(200))
            assert jump.height(200) == pytest.approx(max(len(lines), 2) * least / 2, abs=1)
            assert spool.at.y() > jump.at.bottom() + 100    # and the rest is spread as ever
        style, script = ((TABLET / name).read_text(encoding="utf-8")
                         for name in ("cockpit.css", "tablet.js"))
        assert re.search(r"\.jump \{[^}]* height: 45px; \}", style)
        assert float(re.search(r"const BIG_LINE = ([\d.]+);", script)[1]) == BIG_LINE
        assert float(re.search(r"const LEAST_NAME = (\d+);", (TABLET / "fit.js").read_text(
            encoding="utf-8"))[1]) == LEAST_NAME

    @pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
    def test_what_the_drive_does_stays_on_one_line(self, qapp, english_ui, language):
        """In what the place leaves it: "Em viagem" took two, over the row under it."""
        i18n.set_language(language)
        look = pages.Look(OverlayColors.for_theme("scle"))
        for key in sco_cockpit.DRIVE.values():
            jump = pages.Jump(look, {"to": "Hurston", "state": tr(key)})
            for width in (380, 480, 600):           # the tests' font is a wide one
                text, font, wide = jump._state(width)
                assert text.split() == tr(key).split() and " " not in text
                assert look.text_width(text, font) < wide <= width * 0.45, width
                assert jump._room(width) + wide < width

    def test_the_figures_are_as_large_as_the_page_is_wide(self, drawer, page_of):
        """Its scroll area asks how tall it would be without a bar, and a key that is
        lit under the mouse painted them in that size."""
        feed(drawer)
        page = page_of("flight", 607, 874)
        figures = [part for part in parts_in(page.canvas._part) if isinstance(part, pages.Figure)]
        before = [figure.big for figure in figures]
        assert before and page.canvas.heightForWidth(page.canvas.width() + 90) > 0
        assert [figure.big for figure in figures] == before

    @pytest.mark.parametrize("name, ship, player", [
        ("flight", {"g_force": 3.3}, {}), ("flight", {"doors_open": False}, {}),
        (FOOT, None, {"heart_rate": 59.0})])
    def test_one_reading_makes_and_paints_its_own_panel_alone(
            self, drawer, page_of, monkeypatch, name, ship, player):
        """A heart beat drew all 35 emotes again."""
        feed(drawer, *((None, WALKING) if ship is None else (SHIP, PLAYER)))
        page = page_of(name, 874, 607)
        before, painted, real = list(page.canvas._part.kids), [], pages.Panel.paint
        monkeypatch.setattr(pages.Panel, "paint", lambda panel, *args: (
            painted.append(panel), real(panel, *args)))
        feed(drawer, None if ship is None else replace(SHIP, **ship),
             replace(WALKING if ship is None else PLAYER, **player))
        page.show_page(cockpit(drawer), [])
        QApplication.processEvents()
        made = [panel for panel in page.canvas._part.kids if panel not in before]
        assert len(made) == 1 and painted == made and len(before) >= 4

    def test_a_page_with_a_little_too_much_on_it_is_drawn_closer_together(self, drawer, page_of):
        """Instead of scrolling, and it stays so until its window is larger: it
        would come and go with what is on it."""
        feed(drawer, None, WALKING)
        page = page_of(FOOT, 1000, 900)
        room = page._scroll.viewport().size()
        needs = page.canvas.heightForWidth(room.width())
        assert needs < room.height() and not page.canvas._shape.compact
        chrome = page.height() - room.height()

        def fill(height, player=WALKING):
            page.resize(1000, height)
            QApplication.processEvents()
            feed(drawer, None, player)
            page.show_page(cockpit(drawer), [])
            QApplication.processEvents()
            return page.canvas._shape.compact

        short = needs + chrome - 12
        assert short > 480                      # not one that is always drawn so
        assert fill(short)
        assert page._scroll.verticalScrollBar().maximum() == 0
        less = replace(WALKING, contract=None, vitals=())
        assert fill(short, less)                                # it stays
        assert not fill(short - 2, less)                        # in a window of that size
        assert not fill(needs + chrome + 40)
        assert fill(short) and fill(short, less)
        page.apply_colors(OverlayColors.for_theme("scle"))      # another font, perhaps
        assert not fill(short, less)

    def test_and_one_with_still_more_on_it_a_little_smaller(self, drawer, page_of):
        """As much as it takes, and as large as ever in a larger window. Not where that would
        not be enough either, and not in the drawer, where every page scrolls."""
        feed(drawer)
        page = page_of("flight", 700, 500)

        def drawn(width, height):
            page.resize(width, height)
            page.show_page(cockpit(drawer), [])
            at_once = page.canvas._look
            for _ in range(2):
                QApplication.processEvents()
                page.show_page(cockpit(drawer), [])
            assert page.canvas._look is at_once             # it does not jump as it comes up
            bar = page._scroll.verticalScrollBar()
            return round(page.canvas._look.unit * pages.TABLET_PX, 2), bar.maximum() > 0

        assert drawn(1000, 900) == (1.0, False)
        sizes = [drawn(800, height) for height in range(700, 400, -20)]
        small = [size for size, scrolls in sizes if not scrolls]
        assert min(small) < 1.0 and small == sorted(small, reverse=True), sizes
        assert all(LEAST_DRAWN <= size for size in small)
        assert {size for size, scrolls in sizes if scrolls} <= {1.0}
        assert drawn(800, 300) == (1.0, True) and drawn(316, 620) == (1.0, True)
        assert {drawn(316, height) for height in range(1050, 1300, 50)} == {(1.0, True)}
        assert drawn(1000, 900) == (1.0, False)
        # Nor does one that was larger with its window stay smaller as that is switched off.
        draw_at(page, 1.2)
        assert drawn(1000, 900)[0] < 1.2
        draw_at(page, 1.0)
        assert drawn(1000, 900) == (1.0, False)

    def test_no_scroll_bar_is_there_for_what_it_takes_itself(self, drawer, page_of):
        """A page that only just fits without one took a little more as long as it was there,
        and so it stayed, for a line at the most."""
        i18n.set_language("french")
        feed(drawer)
        page = page_of("flight", 700, 500)
        for size in ((560, 740), (560, 760), (700, 620), (700, 640), (880, 540), (900, 520)):
            page.resize(*size)
            for _ in range(2):
                page.show_page(cockpit(drawer), [])
                QApplication.processEvents()
            over = page._scroll.verticalScrollBar().maximum()
            assert over == 0 or over > 60, (size, over)

    @pytest.mark.parametrize("name, by, least", [
        ("flight", 1, (700, 540)), ("flight", -1, (900, 740)), ("salvage", -1, (600, 480))])
    def test_in_a_window_of_another_size_it_ends_as_a_new_page(
            self, drawer, page_of, name, by, least):
        """Made larger in one go it was measured as small as it had been drawn before, which
        fitted, and ended smaller than it had to be instead of closer together. And made
        smaller it was both where one would have done."""
        feed(drawer)
        chance, drawn = random.Random(11), set()
        for _ in range(8):
            width, height = (one + chance.randint(0, more) for one, more in zip(least, (300, 120)))
            page = page_of(name, width, height, painted=False)
            for _ in range(3):
                width += by * chance.randint(0, 80)
                height += by * chance.randint(1, 80)
                page.resize(width, height)
                page.show_page(cockpit(drawer), [])
                page._settle()
                new = page_of(name, width, height, painted=False)
                assert look_of(page) == look_of(new), (width, height)
                drawn.add((page._drawn, page.canvas._shape.compact))
        assert len(drawn) > 1                               # and it was not always the same

    @pytest.mark.parametrize("how", ["dragged larger", "drawn at another scale"])
    def test_and_it_is_as_the_last_frame_had_it_until_the_next(self, drawer, page_of, how):
        """Found anew at each pixel it could be closer together at one, and as usual again at
        the next."""
        feed(drawer)

        def fresh(height) -> bool:
            return page_of("flight", 1000, height, painted=False).canvas._shape.compact

        height = next(tall for tall in range(600, 1600, 20) if not fresh(tall))
        page = page_of("flight", 1000, height - 20, painted=False)
        if how == "dragged larger":
            page.resize(1000, height)
        else:
            page.resize(1000, height)
            draw_at(page, 1.2)
            page.show_page(cockpit(drawer), [])
            draw_at(page, 1.0)
        page._settle()
        assert page.canvas._shape.compact
        page.show_page(cockpit(drawer), [])
        page._settle()
        assert not page.canvas._shape.compact

    def test_nor_does_one_that_grows_with_its_window(self, drawer, page_of):
        """With Scale tabs with window size when undocked. At each step of the scale it was
        found anew: closer together, as usual and closer together again."""
        feed(drawer)
        page, seen = page_of("flight", 1500, 1100), []
        for step in range(61):
            size = 1500 - 10 * step, 1100 - 8 * step
            page.resize(*size)
            draw_at(page, page.scale_in(*size))
            page._settle()
            if step % 6 == 5:
                page.show_page(cockpit(drawer), [])
                page._settle()
            seen.append(page.canvas._shape.compact)
        assert len([same for same, _run in itertools.groupby(seen)]) <= 2, seen

    def test_a_line_more_for_a_while_leaves_it_as_it_was(self, drawer, page_of):
        """As a jump begins, or near a planet. A page that is as small as it goes went back to
        its usual size, to scroll, and so did one for as long as the player was in that ship."""
        def show(page, ship) -> tuple:
            feed(drawer, ship)
            page.show_page(cockpit(drawer), [])
            page._settle()
            return look_of(page)

        less = replace(IDLE, lights=())
        feed(drawer, less)
        height = next(tall for tall in range(400, 1000, 4)
                      if page_of("flight", 1000, tall, painted=False)._drawn)
        page = page_of("flight", 1000, height, painted=False)
        before = look_of(page)
        assert before[1:] == (LEAST_DRAWN, 0)
        _shape, drawn, scrolls = show(page, IDLE)
        assert drawn == LEAST_DRAWN and scrolls > 0     # by what is too much, and no more
        assert show(page, less) == before
        # One that is opened with that line scrolls at its usual size until it goes.
        feed(drawer, IDLE)
        page = page_of("flight", 1000, height, painted=False)
        _shape, drawn, scrolls_more = look_of(page)
        assert drawn == 0 and scrolls_more > scrolls and show(page, IDLE) == look_of(page)
        assert show(page, less) == before and show(page, IDLE)[1] == LEAST_DRAWN

    def test_a_window_dragged_there_and_back_leaves_it_as_it_was(self, drawer, page_of):
        """Between two frames. It stayed as small as it had to be on the way."""
        feed(drawer)
        page = page_of("flight", 1100, 900)
        before = look_of(page)
        for height in (760, 640, 760, 900):
            page.resize(1100, height)
            page._settle()
            assert (look_of(page) == before) is (height == 900), height
        page.show_page(cockpit(drawer), [])
        page._settle()
        assert look_of(page) == before

    @pytest.mark.parametrize("start, by", [((860, 700), (80, 140)), ((900, 800), (-140, -160))],
                             ids=["larger", "smaller"])
    def test_while_its_window_is_dragged_it_does_not_jump(self, drawer, page_of, start, by):
        """Dragged larger it went back and forth between two looks, several times a second,
        and either way a scroll bar came up until the next frame."""
        feed(drawer)
        page, steps, frames, seen = page_of("flight", *start), 30, 0, []
        for step in range(steps + 1):
            page.resize(*(one + much * step // steps for one, much in zip(start, by)))
            page._settle()
            seen.append(look_of(page))
            if step % 5 == 4:
                frames += 1
                page.show_page(cockpit(drawer), [])
                page._settle()
                seen.append(look_of(page))
        assert not any(scrolls for _shape, _drawn, scrolls in seen)
        looks = [shape for shape, _same in itertools.groupby(shape for shape, *_rest in seen)]
        assert 1 < len(looks) <= frames + 1, looks

    def test_in_the_drawer_the_buttons_come_before_the_rest(self, drawer, page_of):
        """The landing gear, the doors and Request landing are in sight as it opens. Upright
        the half panels go two to a line, and of an odd number the one with the most keys has
        one to itself."""
        def order(width, height):
            page = page_of("flight", width, height)
            rows: dict = {}
            for panel in page.canvas._part.kids:
                rows.setdefault(round(panel.at.y()), []).append(
                    panel.node["title"] or next(iter(panel.node["kids"]))["t"])
            return page, [rows[y] for y in sorted(rows)]

        feed(drawer)
        page, rows = order(316, 760)
        assert rows == [["instruments"], ["lamps"], ["keys"], ["Fire settings"], ["Weapons"],
                        ["Power"], ["Flight assists"], ["Speed limiter"]]
        assert {"gear:", "doors:", "ship:landing", "lights:"} <= set(page.standing())
        assert order(607, 874)[1] == [["instruments"], ["Power", "Flight assists"], ["lamps"],
                                      ["keys"], ["Speed limiter", "Weapons"], ["Fire settings"]]
        assert order(874, 607)[1] == [["instruments", "Power"], ["lamps"], ["keys"], [
            "Flight assists", "Speed limiter", "Fire settings", "Weapons"]]
        feed(drawer, JUMP)
        assert order(316, 760)[1] == [["instruments"], ["lamps"], ["keys"], ["Quantum drive"],
                                      ["Power"], ["Flight assists"], ["Speed limiter"]]
        assert order(607, 874)[1] == [["instruments"], ["Power", "Flight assists"], ["lamps"],
                                      ["keys"], ["Speed limiter", "Quantum drive"]]

    @staticmethod
    def in_both(drawer, page) -> tuple:
        """Where each key of Flight is in SCM and in NAV, by its name, and the place that the
        fire settings and the guns have by turns with the drive."""
        stood, places = [], []
        for ship in (SPACE, JUMP):
            feed(drawer, ship)
            page.show_page(cockpit(drawer), [])
            page._settle()
            stood.append({key.ident: key.at.getCoords() for key in page.canvas.keys()})
            shared = [panel.at for panel in page.canvas._part.kids
                      if panel.node["title"] in sco_titles("fire", "guns", "drive")]
            places.append((min(at.left() for at in shared), min(at.top() for at in shared),
                           max(at.right() for at in shared), max(at.bottom() for at in shared)))
        return *stood, places

    @pytest.mark.parametrize("language", ["english", "german"])
    @pytest.mark.parametrize("height", [480, 700, 1080])
    def test_no_key_moves_as_scm_becomes_nav(self, drawer, page_of, language, height):
        """Everything but the guns and the drive stays, though one of them needs more height, or
        more width: in a small window the last line went on two in SCM and on one in NAV. The
        drive has their place to the pixel."""
        i18n.set_language(language)
        feed(drawer, SPACE)
        lines = set()
        for width in (*range(max(600, height + 1), 1100, 40), 1300, 1920):
            page = page_of("flight", width, height)
            scm, nav, places = self.in_both(drawer, page)
            assert page.canvas._shape.lying
            assert {"ship:engage"} == nav.keys() - scm.keys()
            assert {name.split(":")[0] for name in scm.keys() - nav.keys()} == set(FIGHTING)
            for ident in scm.keys() & nav.keys():
                assert nav[ident] == pytest.approx(scm[ident], abs=0.01), (width, ident)
            assert places[0] == pytest.approx(places[1], abs=0.01), width
            assists, *_others, last = page.canvas._part.kids[-3:]
            lines.add(last.at.top() > assists.at.top())
        assert height > 480 or lines == {True, False}

    @pytest.mark.parametrize("size", [(607, 874), (640, 700), (700, 900), (1000, 1700)])
    def test_upright_only_the_panel_beside_the_drive_changes(self, drawer, page_of, size):
        """The drive is one panel where the fire settings and the guns are two, on two rows. It
        has the room of both, or the page was drawn larger in NAV and all of it moved. SCM is as
        it would be by itself."""
        feed(drawer, SPACE)
        page = page_of("flight", *size)
        page.show_page(cockpit(drawer), [])
        scm, nav, places = self.in_both(drawer, page)
        drawn = page._drawn
        moved = {ident for ident in scm.keys() & nav.keys()
                 if nav[ident] != pytest.approx(scm[ident], abs=9)}     # a scroll bar's width
        assert not page.canvas._shape.lying and moved <= {"limiter:", "limit:less", "limit:more"}
        assert places[0][3] == pytest.approx(places[1][3], abs=9)
        by_itself = page_of("flight", *size)
        feed(drawer, SPACE)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(pages.Sheet, "_turned", staticmethod(lambda panels: panels))
            by_itself.show_page(cockpit(drawer), [])
            by_itself._settle()
        assert by_itself._drawn == drawn
        assert {key.ident: key.at.getCoords() for key in by_itself.canvas.keys()} == scm
        # Whatever the drive needs: just the one in NAV looks at the rows of both.
        assert [len(one.canvas._part._ways()) for one in (by_itself, page)] == [1, 2]

    def test_in_the_drawer_no_room_is_kept_for_what_does_not_show(self, drawer, page_of):
        """It scrolls there."""
        heights = []
        for turned in (True, False):
            feed(drawer, JUMP)
            page = page_of("flight", 316, 760)
            tree = cockpit(drawer).page("flight", turns=turned)
            assert page.canvas._shape.narrow
            page.canvas.show_tree(tree)
            heights.append(page.canvas.heightForWidth(300))
        assert heights[0] == heights[1]

    def test_the_drive_is_in_two_halves_where_both_have_room(self, drawer, page_of):
        """Beside each other in a window, and one under the other in the drawer."""
        feed(drawer, JUMP)
        for size, across in (((1300, 700), True), ((316, 620), False)):
            page = page_of("flight", *size)
            [drive] = [part_ for part_ in parts_in(page.canvas._part)
                       if isinstance(part_, pages.Beside)]
            goes, starts = (kid.at for kid in drive.kids)
            assert (goes.right() < starts.left()) is across
            assert (goes.bottom() < starts.top()) is not across
        gap, under, least = pages.Beside.GAP, pages.Beside.UNDER, pages.Beside.LEAST
        assert (f"gap: {under}px {gap}px; grid-template-columns: repeat(auto-fit, minmax(min("
                f"{least}px, 100%), 1fr));") in (TABLET / "cockpit.css").read_text(encoding="utf-8")

    def test_a_line_goes_on_two_where_a_word_has_too_little_room(self, drawer, page_of):
        """In German, in a window only just wide enough for panels beside each other."""
        i18n.set_language("german")
        feed(drawer, SPACE)
        for size, rows in (((600, 480), 2), ((1920, 1080), 1)):
            page = page_of("flight", *size)
            last = page.canvas._part.kids[-4:]
            assert page.canvas._shape.lying
            assert len({round(panel.at.top()) for panel in last}) == rows
            assert rows > 1 or all(panel.at.width() >= panel.least_width() for panel in last)

    @pytest.mark.parametrize("text, parts", [
        ("Lock gimbals", ["Lock", "gimbals"]), ("", [""]), ("Off", ["Off"]),
        ("起落架", ["起落架"]),                 # a word
        ("游戏会报告这些状态，但不允许任何应用切换。", list("游戏会报告这些状态，但不允许任何应用切换。")),
        ("ランディングギア PIP", ["ランディングギア", "PIP"]),
        ("게임이 상태는 알려 주지만", ["게임이", "상태는", "알려", "주지만"])])
    def test_what_of_a_text_stays_on_one_line(self, text, parts):
        assert pages._words(text) == parts

    def test_a_word_wider_than_its_room_is_drawn_smaller(self, qapp):
        look = pages.Look(OverlayColors.for_theme("scle"))
        font = look.font(16, 600)
        wide = look.text_width("Geschwindigkeit", font)
        assert look.fitted("Geschwindigkeit", font, wide + 1) is font
        smaller = look.fitted("Geschwindigkeit", font, wide * 0.8)
        assert look.text_width("Geschwindigkeit", smaller) <= wide * 0.8
        assert smaller.pointSizeF() > font.pointSizeF() * 0.7
        least = look.fitted("Geschwindigkeit", font, 5)         # but never too small to read
        assert least.pointSizeF() == pytest.approx(font.pointSizeF() * pages.SMALLEST_TEXT)
        # A text of several words goes on to another line instead.
        assert look.fitted("die Geschwindigkeit", font, wide + 1) is font

    def test_a_reading_wraps_before_its_name_is_squeezed(self, qapp):
        look = pages.Look(OverlayColors.for_theme("scle"))
        fact = pages.make(look, {"t": "fact", "name": "Portefeuille", "text": "184,250 aUEC",
                                 "look": ""})
        font, bold = look.font(16), look.font(20, 700)
        name, amount = look.text_width("Portefeuille", font), look.text_width("184,250", bold)
        gap = fact.GAP * look.unit
        wide = look.text_width("184,250 aUEC", bold)
        assert fact._split(name + gap + wide + 5) == pytest.approx((name + 4, wide + 1), abs=1)
        room, text = fact._split(name + gap + amount + 5)       # too narrow for one line
        assert room >= name and text >= amount
        assert fact.height(name + gap + amount + 5) > fact.height(name + gap + wide + 5) * 1.5
        room, text = fact._split((name + amount) * 0.7)         # and for both of them
        assert text <= (name + amount) * 0.7 * 0.75

    def test_the_choices_of_a_control_are_one_size_and_go_under_its_name(self, qapp):
        look = pages.Look(OverlayColors.for_theme("scle"))

        def power(name):
            return {"t": "row", "name": name, "keys": [
                {"control": "weapons", "choice": choice, "name": text, "on": False}
                for choice, text in (("off", "Désactivé"), ("on", "Activé"))]}

        stack = pages.make(look, {"t": "stack", "kids": [power("Armes"), power("Boucliers")]})
        rows = stack.kids
        for wide, under in ((600, False), (150, True)):
            stack.put(QRectF(0, 0, wide, stack.height(wide)))
            for row in rows:
                assert row._under(wide) is under
                off, on = row.joined.kids
                assert off.points == on.points > 0
                if under:
                    assert row.joined.at.width() == wide
                    assert row.joined.at.top() >= row.at.top() + row._name_height(wide)
                else:                           # and they line up
                    assert row.joined.at.left() == rows[0].joined.at.left() > 0

    def test_it_draws_what_a_tablet_does(self):
        """The same parts, by the same names."""
        script = (TABLET / "cockpit.js").read_text(encoding="utf-8")
        body = script[script.index("const PARTS = {"):]
        body = body[:body.index("\n  };")]
        assert set(re.findall(r"^    (\w+)(?::|,)", body, re.M)) == set(pages.PARTS)

    def test_a_press_on_a_key(self, drawer, page_of):
        page, asked, used = page_of("flight", 874, 607), [], []
        feed(drawer)
        page.show_page(cockpit(drawer), [])
        page.pressed.connect(lambda *press: asked.append(press))
        page.used.connect(lambda: used.append(True))

        def press(canvas, ident):
            [key] = [key for key in canvas.keys() if key.ident == ident]
            click(canvas, key.at.center())

        press(page.canvas, "gear:")
        press(page.canvas, "lights:")                       # on, so off
        press(page.canvas, "ship:landing")
        press(page.strip, "mode:nav")
        assert asked == [("gear", "down"), ("lights", "off"), ("ship", "landing"), ("mode", "nav")]
        assert len(used) == 4
        click(page.canvas, QPointF(1, 1))                   # beside them all
        assert len(asked) == 4 and len(used) == 5

    def test_one_that_the_game_does_not_do_takes_no_press(self, drawer, page_of):
        """It is greyed out, lit or not, and the game gets its focus back from it."""
        page, asked, used = page_of("flight", 874, 607), [], []
        feed(drawer, BUGGED)
        page.show_page(cockpit(drawer), [])
        page.pressed.connect(lambda *press: asked.append(press))
        page.used.connect(lambda: used.append(True))
        keys = {key.ident[:-1]: key for key in page.canvas.keys() if key.node.get("on")}
        for control in CIG_BUGS:
            mouse(page.canvas, QEvent.Type.MouseMove, keys[control].at.center())
            assert page.canvas.over == ""
            mouse(page.canvas, QEvent.Type.MouseButtonPress, keys[control].at.center())
            assert page.canvas.held == ""
            mouse(page.canvas, QEvent.Type.MouseButtonRelease, keys[control].at.center())
        assert asked == [] and len(used) == len(CIG_BUGS)
        picture, accent = page.canvas.grab().toImage(), page.canvas._look.accent.rgb()
        ratio = picture.width() / page.canvas.width()

        def lit(key) -> int:
            box = key.at
            return sum(picture.pixel(round(x * ratio), round(y * ratio)) == accent
                       for x in range(round(box.left()) + 1, round(box.right()) - 1, 3)
                       for y in range(round(box.top()) + 1, round(box.bottom()) - 1, 3))

        assert lit(keys["gsafe"]) > 100 and not any(lit(keys[control]) for control in CIG_BUGS)

    def test_a_key_is_pressed_as_the_button_goes_down(self, drawer, page_of):
        page, asked = page_of("flight", 874, 607), []
        feed(drawer)
        page.show_page(cockpit(drawer), [])
        page.pressed.connect(lambda *press: asked.append(press))
        [gear] = [key for key in page.canvas.keys() if key.ident == "gear:"]
        mouse(page.canvas, QEvent.Type.MouseButtonPress, gear.at.center())
        assert asked == [("gear", "down")] and page.canvas.held == "gear:"
        mouse(page.canvas, QEvent.Type.MouseMove, QPointF(2, 2))
        mouse(page.canvas, QEvent.Type.MouseMove, gear.at.center())
        assert len(asked) == 1
        mouse(page.canvas, QEvent.Type.MouseButtonRelease, gear.at.center())
        assert page.canvas.held == "" and len(asked) == 1
        # Any other button does nothing.
        mouse(page.canvas, QEvent.Type.MouseButtonPress, gear.at.center(),
              Qt.MouseButton.RightButton)
        assert len(asked) == 1

    def test_the_pages_own_keys(self, drawer, page_of):
        tools = [{"act": pages.FOLLOW, "name": "Auto switch", "on": True, "quiet": True},
                 {"act": pages.READINGS, "name": "\u2699"}]
        feed(drawer)
        page, asked, used = page_of("flight", 316, 620, tools=tools), [], []
        page.asked.connect(asked.append)
        page.used.connect(lambda: used.append(True))
        for act in (pages.FOLLOW, pages.READINGS):
            click(page.strip, page.strip.key_named(act).at.center())
        assert asked == [pages.FOLLOW, pages.READINGS]
        assert len(used) == 1                       # the list the gear opens keeps the focus
        corner = page.strip.mapFromGlobal(page.corner_of(pages.READINGS))
        assert page.strip.rect().adjusted(0, 0, 1, 1).contains(corner)

    def test_what_stopped_a_press_moves_nothing_and_takes_no_click(self, drawer, page_of):
        feed(drawer)
        page = page_of("flight", 316, 620)
        before = page.canvas.geometry(), page._scroll.geometry()
        drawer.controls.press("operator", "quantum")
        page.show_page(cockpit(drawer), [])
        QApplication.processEvents()
        assert page.note.isVisible() and page.note.text() == "You need to be in NAV mode."
        assert page.note.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert page.rect().contains(page.note.geometry())
        assert (page.canvas.geometry(), page._scroll.geometry()) == before
        page.show_page(cockpit(drawer, False), [])
        assert not page.note.isVisible()

    def test_its_own_keys_say_what_they_do(self, advanced):
        """In a tooltip, as the gear of the Ship tab does. No other key has one."""
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        for ident, tip in (("follow:", tr("sco.cockpit_follow_tip")),
                           ("readings:", tr("sco.readings_choose")), ("mode:nav", "")):
            at = key_of(page, ident)[1].at.center().toPoint()
            QApplication.sendEvent(page.strip, QHelpEvent(
                QEvent.Type.ToolTip, at, page.strip.mapToGlobal(at)))
            if tip:
                assert QToolTip.isVisible() and QToolTip.text() == tip, ident
        assert pump_until(lambda: not QToolTip.isVisible(), 2.0)

    def test_nothing_takes_the_keyboard(self, page_of):
        page = page_of("flight", 316, 620)
        assert all(widget.focusPolicy() == Qt.FocusPolicy.NoFocus
                   for widget in (page.strip, page.canvas, page._scroll))

    @pytest.mark.parametrize("theme", [t for t in THEME_CHOICES if t != "app"])
    def test_a_text_shows_on_its_background_in_every_theme(self, qapp, theme):
        """What is on, low or wrong included: 3 to 1 at least, 4.5 for text."""
        look = pages.Look(OverlayColors.for_theme(theme))

        def light(color):
            parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                     for c in (color.redF(), color.greenF(), color.blueF())]
            return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

        def contrast(one, other):
            a, b = sorted((light(one), light(other)), reverse=True)
            return (a + 0.05) / (b + 0.05)

        assert contrast(look.text, look.background) > 4.5
        # The tablet's tabs: the open one's name is on some of the accent color.
        lit = [QColor.fromRgbF(*(one * 0.3 + other * 0.7 for one, other in zip(
            look.accent.getRgbF()[:3], look.background.getRgbF()[:3])))]
        assert contrast(QColor(sco_tablet.tab_color(look._colors)), lit[0]) > 3.5, theme
        assert contrast(look.secondary, look.background) > 4.4, theme
        for color in (look.ok, look.warn, look.bad, look.secondary):
            assert contrast(color, look.background) > 3.0, (theme, color.name())
        for color in (look.accent, look.shield):
            assert contrast(color, look.background) > 2.8, (theme, color.name())
        for fill in (look.warn, look.bad):
            assert contrast(look.on_lit, fill) > 4.5

    def test_the_same_texts_are_not_measured_again(self, drawer, page_of, monkeypatch):
        feed(drawer)
        page = page_of("flight", 874, 607)
        look = page.canvas._look
        before = len(look._measured)
        feed(drawer, replace(SHIP, speed=213.0))
        page.show_page(cockpit(drawer), [])
        assert page.canvas._look is look and 0 < len(look._measured) - before < 12


def mouse(canvas, kind, at: QPointF, button=Qt.MouseButton.LeftButton) -> None:
    QApplication.sendEvent(canvas, QMouseEvent(
        kind, at, QPointF(canvas.mapToGlobal(at.toPoint())), button, button,
        Qt.KeyboardModifier.NoModifier))


def click(canvas, at: QPointF) -> None:
    mouse(canvas, QEvent.Type.MouseButtonPress, at)
    mouse(canvas, QEvent.Type.MouseButtonRelease, at)


# -- the drawer with them -----------------------------------------------------------------------

@pytest.fixture
def advanced(drawer):
    """The drawer with Enable tablet tabs on overlay on, and the controls."""
    drawer.set_sections([name for name in SECTION_ICONS if name not in COCKPIT_FOR])
    drawer.set_controls_allowed(True, True)
    drawer.show()
    yield drawer
    drawer.hide()


def key_of(page, ident):
    return next((canvas, key) for canvas in (page.strip, page.canvas) for key in canvas.keys()
                if key.ident == ident)


# What leaves less on a page for good, not only for as long as the game has less to say.
FOR_GOOD = {
    "another language": lambda drawer: (i18n.set_language("english"), drawer.retranslate_ui()),
    "readings hidden": lambda drawer: drawer.set_hidden_readings(
        {"ship.lights", "ship.shields.faces", "ship.levels.hull", "ship.levels.hydrogen_fuel",
         "ship.levels.quantum_fuel"}),
    "the controls off": lambda drawer: drawer.set_controls_allowed(False, False),
    "another ship": lambda drawer: feed(drawer, PLAIN),
}


class TestTheDrawer:
    @pytest.mark.parametrize("own_window", [False, True])
    @pytest.mark.parametrize("name", PAGES)
    def test_the_feed_ends_with_a_page_open(self, advanced, slot_errors, name, own_window):
        """The drawer's tabs get a frame one after another. A page drawn in
        between had the player of the new one and no reason to show nothing, and
        the app closed as the game did."""
        scene = (None, WALKING) if name == FOOT else (SHIP, PLAYER)
        page = advanced._cockpit[name]
        advanced._following = False
        feed(advanced, *scene)
        if own_window:
            advanced.set_detached_visible(True)
            advanced.detach_section(name, QRect(50, 50, 700, 500))
        else:
            advanced.open_section(name)
        for status, snapshot in ((STATUS_WAITING, None), (STATUS_LIVE, None),
                                 (STATUS_LIVE, TelemetrySnapshot()),
                                 (STATUS_LIVE, TelemetrySnapshot(None, WALKING)),
                                 (STATUS_LIVE, TelemetrySnapshot(SHIP, None))):
            feed(advanced, *scene)
            QApplication.processEvents()
            assert page.isVisible() and page.message == ""
            advanced.set_telemetry(status, snapshot)
            page.grab()
        assert slot_errors == []

    def test_no_letter_over_a_small_line_is_cut_off(self, advanced):
        """Docked, where the two lines stand closer. Stag's Cry lost the foot of its g and y."""
        with real_font("segoeui.ttf", "segoeuib.ttf"):
            feed(advanced, None, replace(WALKING, location=(" ", "gypsy")))     # a line of no ink
            advanced.open_section(FOOT)
            QApplication.processEvents()
            strip = advanced._cockpit[FOOT].strip
            look, font = strip._look, strip._look.font(16, 700, True)
            assert look.compact
            picture = QImage(strip.size(), QImage.Format.Format_ARGB32_Premultiplied)
            picture.fill(Qt.GlobalColor.transparent)
            strip.render(picture, flags=QWidget.RenderFlag.DrawChildren)
            rows = [y for y in range(picture.height())
                    if any(picture.pixelColor(x, y).alpha() > 60
                           for x in range(int(look.text_width("gypsy", font))))]
            tall = QFontMetricsF(font).tightBoundingRect("gypsy").height()
        assert len(rows) >= tall - 1, (rows, tall)

    def test_a_frame_draws_a_page_once(self, advanced, monkeypatch):
        """Once every tab has it, though the Controls tab says so in between."""
        made = []
        monkeypatch.setattr(sco_overlay, "Cockpit", lambda *args: made.append(1) or Cockpit(*args))
        feed(advanced)
        advanced.open_section("flight")
        made.clear()
        feed(advanced, replace(SHIP, gear="deploying", lights_on=False))
        assert advanced._current == "flight" and made == [1]

    @pytest.fixture
    def tall(self, monkeypatch):
        """Nothing of a page is scrolled away."""
        monkeypatch.setattr(sco_overlay, "DRAWER_SIDE_LENGTH", 3.0)

    @pytest.fixture
    def presses(self, advanced):
        """Presses keys of the drawer's pages by their names, by a clock of the
        test's own. Gives what was sent for them."""
        now, sent = [100.0], []
        for page in advanced._cockpit.values():
            page.clock = lambda: now[0]
        advanced.control_pressed.connect(lambda *press: sent.append(press[0]))

        def press(name, *idents, later=0.0) -> list:
            QApplication.processEvents()                            # the player sees it
            now[0] += later
            del sent[:]
            for ident in idents:
                advanced._controls._last = ("", "", 0.0)            # none too soon
                canvas, key = key_of(advanced._cockpit[name], ident)
                click(canvas, key.at.center())
            return list(sent)
        return press

    def test_a_press_meant_for_the_page_before_does_nothing(self, tall, advanced, presses):
        """Auto switch opens another page while the finger is on its way: Doors open may be
        where Fracture was."""
        feed(advanced, SHIP, doing("salvage"))
        advanced.open_section("salvage")
        QApplication.processEvents()
        stood = advanced._cockpit["salvage"].standing()
        feed(advanced)
        assert advanced._current == "flight"
        QApplication.processEvents()
        page = advanced._cockpit["flight"]
        moved = [ident for ident, box in page.standing().items()
                 if set(_at_point(stood, *_middle(box))) - {ident}]
        assert len(moved) > 1 and presses("flight", *moved) == []
        assert presses("flight", *moved, later=pages.SETTLE_S - 0.05) == []
        assert presses("flight", moved[0], later=0.1) == [moved[0].split(":")[0]]
        # One that nothing stood in the place of takes it at once, a page that the
        # player opens too, and so does a window of its own, which shows no other.
        advanced.open_section("mining")
        assert presses("mining", "ship:ping", "scan:narrower") == ["ship", "scan"]
        advanced.set_detached_visible(True)
        advanced.detach_section("flight", QRect(50, 50, 874, 607))
        presses("flight", later=5)
        feed(advanced, SHIP, doing("salvage"))
        assert advanced._current == "salvage"
        assert presses("flight", "weapons:off") == ["weapons"]

    @pytest.mark.parametrize("start, first, to, then", [
        ("salvage", (SHIP, doing("salvage")), "flight", (SHIP, PLAYER)),
        ("flight", (SHIP, PLAYER), "salvage", (SHIP, doing("salvage"))),
        ("mining", (SHIP, doing("mining")),
         "flight", (replace(IDLE, master_mode="nav"), PLAYER)),
        ("flight", (replace(IDLE, master_mode="nav"), PLAYER),
         "mining", (replace(IDLE, master_mode="nav"), doing("mining"))),
        (FOOT, (None, WALKING), "flight", (SHIP, PLAYER)),
        ("flight", (SHIP, PLAYER), FOOT, (None, WALKING)),
        ("flight", (SHIP, PLAYER), "mining", (SHIP, doing("mining"))),
        ("mining", (SHIP, doing("mining")), "salvage", (SHIP, doing("salvage"))),
        ("mining", (SHIP, doing("mining")),
         "flight", (HIT, doing("mining"))),
        ("flight", (IDLE, PLAYER), "flight", (JUMP, PLAYER)),   # Engage where the fire keys were
        # A panel that comes up over the keys, and a block with one less.
        (FOOT, (None, replace(WALKING, contract=None)), FOOT, (None, WALKING)),
        ("flight", (IDLE, PLAYER), "flight", (replace(IDLE, switches=tuple(
            one for one in IDLE.switches if one[0] != "esp")), PLAYER))])
    def test_nowhere_that_a_key_stood_does_another_take_a_press(
            self, tall, advanced, start, first, to, then):
        """Wherever on it, and also the first time that the page opens: what is over it
        had its height only later, and Engage took the press for the landing gear."""
        now = [100.0]
        for page in advanced._cockpit.values():
            page.clock = lambda: now[0]
        advanced._doing = Doing(lambda: now[0])
        feed(advanced, *first)
        advanced.open_section(start)
        for _ in range(3):
            QApplication.processEvents()
        for turn in range(2):                                       # and the second time
            old = advanced._cockpit[start].standing()
            feed(advanced, *then)
            QApplication.processEvents()
            assert advanced._current == to
            page, wrong, spared = advanced._cockpit[to], [], 0
            for ident, (left, top, right, bottom) in old.items():
                for part in (0.03, 0.2, 0.5, 0.8, 0.97):
                    x, y = left + (right - left) * 0.5, top + (bottom - top) * part
                    for canvas in (page.strip, page.canvas):
                        at = QPointF(x, y) - QPointF(canvas.mapTo(page.window(), QPoint(0, 0)))
                        key = canvas._key_at(at)
                        if key is None or key.ident == ident:
                            continue
                        held = canvas.another(key.ident, at)
                        spared += held
                        wrong += [] if held else [(turn, ident, part, key.ident)]
            assert wrong == [] and spared
            now[0] += pages.SETTLE_S + 0.01
            assert not any(page._places.another(ident, *_middle(box), now[0])
                           for ident, box in page.standing().items())
            now[0] += sco_cockpit.FIGHT_S + 1
            feed(advanced, *first)
            advanced.open_section(start) if advanced._current != start else None
            QApplication.processEvents()
            now[0] += 5

    def _held_back(self, page, stood: dict, spot=_middle) -> list:
        """The names of the keys in *stood* where another one is now, and whether that
        takes no press there."""
        found = []
        for ident, box in stood.items():
            for canvas in (page.strip, page.canvas):
                at = QPointF(*spot(box)) - QPointF(canvas.mapTo(page.window(), QPoint(0, 0)))
                key = canvas._key_at(at)
                if key is not None and key.ident != ident:
                    found.append((ident, canvas.another(key.ident, at)))
        return found

    def test_nor_with_two_pages_one_after_the_other(self, tall, advanced, presses):
        """The player begins to mine and is hit: the finger was on its way since before the
        first of them."""
        feed(advanced, SHIP, doing("salvage"))
        advanced.open_section("salvage")
        QApplication.processEvents()
        stood = advanced._cockpit["salvage"].standing()
        feed(advanced, SHIP, doing("mining"))
        presses("mining", later=0.3)
        feed(advanced, HIT, doing("mining"))
        assert advanced._current == "flight"
        QApplication.processEvents()
        held = self._held_back(advanced._cockpit["flight"], stood)
        assert held and all(taken for _ident, taken in held)

    def test_nor_before_it_is_even_painted(self, advanced, presses):
        feed(advanced, None, replace(WALKING, contract=None))
        advanced.open_section(FOOT)
        QApplication.processEvents()
        page = advanced._cockpit[FOOT]
        stood = page.standing()
        feed(advanced, None, WALKING)                               # and no more than that
        held = self._held_back(page, stood)
        assert held and all(taken for _ident, taken in held)

    def test_nor_on_a_page_that_keeps_its_place(self, advanced, presses):
        """Scrolled down it moves by itself, as the lights over the keys go, and with a key
        less among them others move all the same."""
        feed(advanced)
        advanced.open_section("flight")
        QApplication.processEvents()
        page = advanced._cockpit["flight"]
        bar = page._scroll.verticalScrollBar()
        bar.setValue(1000)                                          # to the fire settings
        presses("flight", later=5)
        stood, at = page.standing(), bar.value()
        feed(advanced, replace(SHIP, lights=(), switches=tuple(
            one for one in SHIP.switches if one[0] != "staggered")))
        QApplication.processEvents()
        assert at and bar.value() != at
        assert abs(page.standing()["gimbals:"][1] - stood["gimbals:"][1]) < 1.5
        held = self._held_back(page, {f"{name}:": stood[f"{name}:"] for name in (
            "staggered", "precision", "fade", "lag")})
        assert len(held) == 4 and all(taken for _ident, taken in held)

    def test_nor_as_a_line_comes_over_all_of_the_drawer(self, tall, advanced, presses):
        """The one that names a new blueprint, and as it goes again."""
        feed(advanced)
        advanced.open_section("flight")
        presses("flight", later=5)
        page = advanced._cockpit["flight"]
        for change in (lambda: advanced.notify_new(["Coda Pistol"]), advanced._banner.hide):
            stood = page.standing()
            change()
            for _ in range(3):
                QApplication.processEvents()
            assert abs(page.standing()["gear:"][1] - stood["gear:"][1]) > 10
            for part in (0.1, 0.9):
                held = self._held_back(page, stood, lambda box, part=part: (
                    (box[0] + box[2]) / 2, box[1] + (box[3] - box[1]) * part))
                assert all(taken for _ident, taken in held)
            presses("flight", later=5)

    def test_nor_as_the_game_is_gone_for_a_frame(self, advanced, presses):
        """The page is where it was then, and nobody has scrolled it."""
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        bar = page._scroll.verticalScrollBar()
        QApplication.processEvents()
        bar.setValue(1000)
        presses("flight", later=5)
        stood = page.standing()
        feed(advanced, None, None)
        for _ in range(3):
            QApplication.processEvents()
        assert page.message and not page.canvas.keys()
        feed(advanced)
        for _ in range(3):
            QApplication.processEvents()
        assert bar.value() == 1000 and page.standing() == stood
        feed(advanced, None, None)
        QApplication.processEvents()
        feed(advanced, replace(SHIP, lights=()))            # and back with a line less on it
        QApplication.processEvents()
        held = self._held_back(page, stood)
        assert held and all(taken for _ident, taken in held)

    def test_nor_for_one_that_was_out_of_sight_there(self, advanced, presses):
        """Scrolled away under the ship's modes, which take less room in a vehicle that
        has no SCM and NAV: another key was behind the one for Mining."""
        i18n.set_language("japanese")
        advanced.retranslate_ui()
        rover, seen = replace(SHIP, master_mode=None, master_spooled=None), 0
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        for top in range(400, 460, 6):
            feed(advanced)
            QApplication.processEvents()
            page._scroll.verticalScrollBar().setValue(top)
            presses("flight", later=5)
            stood = page.standing()
            feed(advanced, rover)
            QApplication.processEvents()
            for part in (0.2, 0.5, 0.8):
                held = self._held_back(page, stood, lambda box, part=part: (
                    (box[0] + box[2]) / 2, box[1] + (box[3] - box[1]) * part))
                assert all(taken for _ident, taken in held), top
                seen += len(held)
        assert seen

    def test_a_page_opened_again_takes_a_press_at_once(self, tall, advanced, presses):
        """Whatever stood on it when it last showed."""
        less = replace(IDLE, switches=tuple(
            one for one in IDLE.switches if one[0] != "staggered"))
        feed(advanced, less)
        advanced.open_section("flight")
        assert presses("flight", "precision:") == ["precision"]
        advanced.open_section("salvage")
        feed(advanced, IDLE)
        advanced.open_section("flight")
        assert presses("flight", "precision:", "fade:") == ["precision", "fade"]

    def test_combat_pressed_in_a_fight_makes_flight_the_players_own_page(
            self, advanced, presses):
        """Also where Auto switch had opened it: it stays when the fight is over, as on a
        tablet, and though the game kept the ship in mining."""
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        for pressed in (False, True):
            feed(advanced, SHIP, doing("mining"))
            if advanced._current != "mining":
                advanced.open_section("mining")
            feed(advanced, HIT, doing("mining"))
            assert advanced._current == "flight"
            if pressed:
                assert presses("flight", "operator:combat", later=5) == ["operator"]
            now[0] += sco_cockpit.FIGHT_S + 1
            feed(advanced, SHIP, doing("mining"))
            assert advanced._current == ("flight" if pressed else "mining")

    def test_one_that_only_shows_other_numbers_takes_every_press(self, advanced, presses):
        feed(advanced)
        advanced.open_section("flight")
        for speed in range(100, 130, 3):
            feed(advanced, replace(SHIP, speed=float(speed), g_force=speed / 90))
            assert presses("flight", "lights:", later=0.2) == ["lights"]

    def test_the_wheel_leaves_the_keys_to_the_mouse(self, advanced, presses):
        feed(advanced, None, WALKING)
        advanced.open_section(FOOT)
        QApplication.processEvents()
        page = advanced._cockpit[FOOT]
        for _ in range(4):
            top = page._scroll.verticalScrollBar().value()
            wheel = QWheelEvent(QPointF(9, 9), QPointF(9, 9), QPoint(), QPoint(0, -120),
                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                Qt.ScrollPhase.NoScrollPhase, False)
            QApplication.sendEvent(page._scroll.viewport(), wheel)
            assert page._scroll.verticalScrollBar().value() > top
            seen = [name for name in page.standing() if name.startswith(("foot:", "emote:"))]
            assert presses(FOOT, *seen, later=0.1) == [name.split(":")[0] for name in seen]
        # At the end it moves nothing, and what moves the page next is not the wheel: a
        # line over it goes, and it has room for more than is left to show.
        bar = page._scroll.verticalScrollBar()
        advanced.notify_new(["Coda Pistol"])
        QApplication.processEvents()
        bar.setValue(bar.maximum())
        presses(FOOT, later=5)
        stood, end = page.standing(), bar.value()
        bar.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepAdd)
        advanced._banner.hide()
        for _ in range(3):
            QApplication.processEvents()
        assert bar.value() < end
        for part in (0.1, 0.5, 0.9):
            held = self._held_back(page, stood, lambda box, part=part: (
                (box[0] + box[2]) / 2, box[1] + (box[3] - box[1]) * part))
            assert all(taken for _ident, taken in held)

    def test_a_fight_while_it_is_closed(self, advanced):
        """It opens on Flight in it, and on what fits after it."""
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("mining")
        for opened in (False, True):
            advanced.close_drawer()
            feed(advanced, HIT, doing("mining"))
            if opened:
                advanced.open_last_section()
                assert advanced._current == "flight"
            now[0] += sco_cockpit.FIGHT_S + 1
            feed(advanced, SHIP, doing("mining"))
            if not opened:
                advanced.open_last_section()
            assert advanced._current == "mining"

    def test_nor_one_for_a_key_that_made_room(self, tall, advanced, presses):
        """With one less in their block, those after it are each where the one before
        it was."""
        less = replace(IDLE, switches=tuple(
            one for one in IDLE.switches if one[0] != "staggered"))
        feed(advanced, IDLE)
        advanced.open_section("flight")
        assert presses("flight", "precision:") == ["precision"]
        feed(advanced, less)
        assert presses("flight", "precision:", "fade:") == []
        assert presses("flight", "gimbals:") == ["gimbals"]             # it is before them
        feed(advanced, replace(less, speed=300.0))
        assert presses("flight", "fade:", later=0.3) == []
        assert presses("flight", "precision:", "fade:", later=pages.SETTLE_S) == [
            "precision", "fade"]

    @pytest.mark.parametrize("painted", [True, False])
    def test_a_wheel_that_turns_yet_as_the_page_changes(self, advanced, presses, painted):
        """Its last notch ended the wait, and a press meant for an emote raised the gear."""
        now = [100.0]
        for each in advanced._cockpit.values():
            each.clock = lambda: now[0]

        def wheel(page):
            view = page._scroll.viewport()
            at = QPointF(view.rect().center())
            bar = page._scroll.verticalScrollBar()
            before = bar.value()
            QApplication.sendEvent(view, QWheelEvent(
                at, view.mapToGlobal(at), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
            assert bar.value() > before

        feed(advanced, None, WALKING)
        advanced.open_section(FOOT)
        QApplication.processEvents()
        page = advanced._cockpit[FOOT]
        page._scroll.verticalScrollBar().setValue(page._scroll.verticalScrollBar().maximum())
        QApplication.processEvents()
        stood = page.standing()
        now[0] += 5
        feed(advanced, replace(SHIP, landed=True))                  # they sat down
        assert advanced._current == "flight"
        page = advanced._cockpit["flight"]
        QApplication.processEvents() if painted else page._settle()
        now[0] += 0.05
        wheel(page)
        now[0] += 0.15

        def held(stood) -> list:
            return [back for _ident, back in self._held_back(page, stood)]

        assert len(held(stood)) > 3 and all(held(stood))
        now[0] += pages.SETTLE_S
        assert not any(held(stood))
        # What they scroll themselves is where they put it.
        page._scroll.verticalScrollBar().setValue(240)              # to the keys
        QApplication.processEvents()
        now[0] += 5
        stood = page.standing()
        wheel(page)
        assert held(stood) and not any(held(stood))

    def test_the_wait_starts_as_the_new_page_is_painted(self, tall, advanced, presses):
        """Until then the player sees the one before. A theme that changed with it, as
        Follow my ship does, took 70 ms to draw."""
        now = [100.0]
        for each in advanced._cockpit.values():
            each.clock = lambda: now[0]
        feed(advanced)
        advanced.open_section("flight")
        QApplication.processEvents()
        stood = advanced._cockpit["flight"].standing()
        now[0] += 5
        feed(advanced, SHIP, doing("salvage"))
        page = advanced._cockpit["salvage"]
        now[0] += pages.SETTLE_S - 0.1
        QApplication.processEvents()                                # painted only now
        now[0] += pages.SETTLE_S - 0.1
        held = self._held_back(page, stood)
        assert held and all(back for _ident, back in held)
        now[0] += 0.11
        assert not any(back for _ident, back in self._held_back(page, stood))

    def test_a_click_on_the_line_that_says_why_closes_it(self, advanced):
        """It lies over the power's keys at a page's end: a click on it switched the
        shields off. One that is on its way to a key as it comes goes through."""
        sent, used = [], []
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("mining")
        advanced.control_pressed.connect(lambda *press: sent.append(press))
        advanced.controls_used.connect(lambda: used.append(True))
        page = advanced._cockpit["mining"]
        QApplication.processEvents()
        page._scroll.verticalScrollBar().setValue(page._scroll.verticalScrollBar().maximum())
        QApplication.processEvents()

        def refused():
            click(page.strip, key_of(page, "operator:quantum")[1].at.center())
            QApplication.processEvents()
            assert page.note.isVisible() and page.note.text() == "You need to be in NAV mode."

        def there():
            return page.childAt(over[0])

        def click_there():
            """As the mouse does it, on whatever is there now."""
            used.clear()
            target = there()
            click(target, QPointF(target.mapFrom(page, over[0])))
            assert sent == [] and used                      # the game has its focus back

        refused()
        box = page.note.geometry()
        over = [QPoint(x, y) for x in range(box.left() + 2, box.right() - 2, 3)
                for y in range(box.top() + 2, box.bottom() - 2, 3)
                if page.canvas._key_at(QPointF(page.canvas.mapFrom(page, QPoint(x, y))))]
        assert over and there() is page.canvas
        assert pump_until(lambda: there() is page.note, pages.SETTLE_S + 1)
        click_there()
        assert page.note.text() == advanced.controls.note == ""
        # The second one of a double click is on its way there: nothing shows any more,
        # and it presses nothing. That one switched the shields off.
        assert there() is page.note and not page.note._line.isVisible()
        click_there()
        assert pump_until(lambda: there() is page.canvas, pages.SETTLE_S + 1)
        assert not page.note.isVisible()
        # The next one is as new, in the same words.
        refused()
        assert there() is page.canvas
        # Its time runs out, or it says something else, just before a click on it.
        assert pump_until(lambda: there() is page.note, pages.SETTLE_S + 1)
        old = page.note.geometry()
        advanced.controls._say("Else.")
        QApplication.processEvents()
        assert page.note.text() == "Else." and page.note.geometry().contains(old)
        assert there() is page.note
        advanced.controls._note_timer.timeout.emit()
        QApplication.processEvents()
        assert page.note.text() == ""
        click_there()

    def test_the_page_scrolls_with_the_mouse_on_that_line(self, advanced):
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("mining")
        page = advanced._cockpit["mining"]
        QApplication.processEvents()
        bar = page._scroll.verticalScrollBar()
        assert bar.maximum() > 0 and bar.value() == 0
        advanced.controls.press("operator", "quantum")
        QApplication.processEvents()
        middle = page.note.geometry().center()
        assert pump_until(lambda: page.childAt(middle) is page.note, pages.SETTLE_S + 1)
        at = QPointF(page.note.rect().center())
        QApplication.sendEvent(page.note, QWheelEvent(
            at, QPointF(page.note.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, -120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False))
        assert bar.value() > 0 and page.note.text()

    def test_that_line_comes_up_anew_with_its_page(self, advanced):
        """Auto switch opened it: a click that was on its way to a key goes through."""
        feed(advanced)
        advanced.open_section("flight")
        advanced.controls.press("operator", "quantum")
        note = advanced._cockpit["flight"].note
        through = Qt.WidgetAttribute.WA_TransparentForMouseEvents
        assert pump_until(lambda: not note.testAttribute(through), pages.SETTLE_S + 1)
        advanced.open_section("salvage")
        advanced.open_section("flight")
        QApplication.processEvents()
        assert note.isVisible() and note.testAttribute(through)

    def test_a_scrolled_page_keeps_its_keys_in_place(self, advanced, presses):
        """As the panel over them comes and goes with a contract."""
        alone = replace(WALKING, contract=None)
        feed(advanced, None, alone)
        advanced.open_section(FOOT)
        QApplication.processEvents()
        page = advanced._cockpit[FOOT]
        bar = page._scroll.verticalScrollBar()
        assert bar.maximum() > 200
        for top, moves in ((0, True), (200, False), (bar.maximum(), False)):
            bar.setValue(top)
            presses(FOOT, later=5)
            before = page._boxes(page.canvas)["emote:wave"]
            for player in (PLAYER, WALKING, alone):
                feed(advanced, None, replace(player, locomotion="on_foot", operator_mode=None))
                QApplication.processEvents()
                now = page._boxes(page.canvas)["emote:wave"]
                if player.contract and moves:
                    assert now[1] - before[1] > 40
                else:
                    assert abs(now[1] - before[1]) < 1.5
                if not moves:
                    assert presses(FOOT, "emote:wave") == ["emote"]
            assert bar.value() == top

    def test_and_as_the_ships_modes_come_over_it(self, advanced, presses):
        """A vehicle that has no SCM and NAV has a line less there, in Japanese."""
        rover = replace(ANY, master_mode=None, master_spooled=None)
        i18n.set_language("japanese")
        advanced.retranslate_ui()
        feed(advanced, rover)
        advanced.open_section("flight")
        presses("flight")
        page = advanced._cockpit["flight"]
        page._scroll.verticalScrollBar().setValue(90)
        QApplication.processEvents()
        stood, tall = page.standing()["gear:"], page.strip.height()
        for ship in (ANY, rover):
            feed(advanced, ship)
            QApplication.processEvents()
            assert (page.strip.height() > tall) is (ship is ANY)
            assert abs(page.standing()["gear:"][1] - stood[1]) < 1.5

    def test_and_as_some_of_its_buttons_go(self, advanced):
        """In a ship without Decoupled, Cruise control and VTOL. The page was held by the first
        keys it has, the power's, which stand under all of the buttons here, out of sight: the
        landing gear jumped by a row."""
        less = replace(SHIP, vtol=None, switches=tuple(
            one for one in SHIP.switches if one[0] not in ("decoupled", "cruise")))
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        for top, ship in itertools.product(range(60, 900, 120), (less, SHIP)):  # and come back
            page._scroll.verticalScrollBar().setValue(top)
            QApplication.processEvents()
            seen, stood = page.standing(), page._boxes(page.canvas)
            feed(advanced, ship)
            QApplication.processEvents()
            now = page._boxes(page.canvas)
            moves = [now[ident][1] - box[1] for ident, box in stood.items()
                     if ident in seen and ident in now]
            most = max(sum(abs(by - other) < 1 for other in moves) for by in moves)
            assert sum(abs(by) < 1.5 for by in moves) >= most, (top, moves)

    def test_its_tabs_are_the_pages(self, advanced):
        names = list(SECTION_ICONS)
        first = names.index(PAGES[0])
        assert tuple(names[first:first + len(PAGES)]) == PAGES
        assert [name for name in advanced._handle.sections if name in PAGES] == list(PAGES)
        assert advanced.cockpit_pages() == list(PAGES)
        advanced.set_sections(["minerals", "salvage", "foot"])
        assert advanced.cockpit_pages() == ["salvage", "foot"]
        # Without them a tablet has the ones that Ship and Player stand for.
        advanced.set_sections(["ship"])
        assert advanced.cockpit_pages() == [name for name in PAGES if name != FOOT]
        advanced.set_sections(["player", "minerals"])
        assert advanced.cockpit_pages() == [FOOT]
        assert list(advanced.tablet_pages()) == ["minerals"]

    def test_a_drawer_starts_without_them(self, drawer):
        assert not set(PAGES) & set(drawer._handle.sections)

    @pytest.mark.parametrize("position", ["middle_right", "middle_left", "top_center",
                                          "bottom_center", "bottom_right"])
    def test_every_tab_shows_wherever_it_docks(self, advanced, position):
        """Ten of them are longer than the panel is wide."""
        advanced.set_position(position)
        feed(advanced)
        advanced.open_section("flight")
        QApplication.processEvents()
        handle, panel = advanced._handle.geometry(), advanced._panel.geometry()
        assert advanced.rect().contains(handle) and advanced.rect().contains(panel)
        assert panel.width() == sco_overlay.DRAWER_PANEL_WIDTH
        if handle.width() > handle.height():
            assert abs(handle.center().x() - panel.center().x()) <= 1

    def test_a_page_fills_as_it_shows_and_follows_the_feed(self, advanced):
        feed(advanced)
        page = advanced._cockpit["flight"]
        assert page.canvas._tree is None                    # a hidden one costs nothing
        advanced.open_section("flight")
        assert "212" in texts_of(page.canvas._tree)
        feed(advanced, replace(SHIP, speed=300.0))
        assert "300" in texts_of(page.canvas._tree)
        assert advanced._cockpit["salvage"].canvas._tree is None
        advanced._following = False
        feed(advanced, None, WALKING)
        assert page.message == tr("sco.telemetry_no_ship")

    @pytest.mark.parametrize("size", [(874, 607), (607, 874), (1900, 1000)])
    def test_the_operator_modes_have_their_room_without_scm_and_nav(self, page_of, drawer, size):
        """A vehicle that has only them: they were squeezed into the place of those."""
        def widths(ship):
            feed(drawer, ship, doing("refuel"))
            page = page_of("mining", *size)
            return {key.ident: key.at.width() for key in page.strip.keys()
                    if key.ident.startswith("operator:")}
        both, alone = widths(ANY), widths(replace(ANY, master_mode=None, master_spooled=None))
        assert set(both) == set(alone) and len(both) == 6
        assert all(alone[ident] >= both[ident] for ident in both)

    @pytest.mark.parametrize("class_name, rows", [
        ("NEWM_Ship", [3, 2]), ("DRAK_Vulture", [2, 2]), ("AEGS_Gladius", [3])])
    def test_no_operator_mode_is_left_by_itself(self, engine, page_of, drawer, class_name, rows):
        """In a narrow window and on a phone, where they do not go on one line."""
        feed(drawer, replace(IDLE, class_name=class_name))
        page = page_of("flight", 316, 640)
        tops = [round(key.at.y()) for key in page.strip.keys()
                if key.ident.startswith("operator:")]
        assert [tops.count(top) for top in sorted(set(tops))] == rows
        strip = js(engine, f"cockpit.strip({json.dumps(cockpit(drawer).strip('flight'))}, tap)")
        [modes] = [node for node in strip if node["attrs"].get("data-control") == "operator"]
        assert f"--across: {rows[0]};" in modes["attrs"]["style"]

    def test_a_press_goes_to_the_controls_tab_and_shows_at_once(self, advanced):
        feed(advanced)
        advanced.open_section("flight")
        page, sent = advanced._cockpit["flight"], []
        advanced.control_pressed.connect(lambda *press: sent.append(press))
        canvas, gear = key_of(page, "gear:")
        assert not gear.node["on"]
        click(canvas, gear.at.center())
        assert sent == [("gear", "down")] and key_of(page, "gear:")[1].node["on"]

    def test_with_the_controls_off_there_is_nothing_to_press(self, advanced):
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        assert page.canvas.keys()
        advanced.set_controls_allowed(False, True)
        assert not advanced.tablet_may_press()
        assert not page.canvas.keys()
        assert [key.node["act"] for key in page.strip.keys()] == [pages.FOLLOW, pages.READINGS]

    def test_follow_me(self, advanced):
        """The page changes with what the player does, and only when that does."""
        feed(advanced)
        advanced.open_section("flight")
        feed(advanced, SHIP, doing("salvage"))
        assert advanced._current == "salvage"
        advanced.open_section("mining")                     # picked by hand: it stays
        feed(advanced, replace(SHIP, speed=1.0), doing("salvage"))
        assert advanced._current == "mining"
        feed(advanced, replace(SHIP, master_mode="nav"))
        assert advanced._current == "flight"                # on to where the drive is
        feed(advanced, SHIP, doing("mining"))
        assert advanced._current == "mining"
        # A tab that is no page of it stays, and a closed drawer closed.
        advanced.open_section("minerals")
        feed(advanced, None, WALKING)
        assert advanced._current == "minerals"
        advanced.close_drawer()
        feed(advanced)
        assert not advanced.is_open()
        # One switched off is not gone to, nor one in a window of its own.
        advanced.open_section("flight")
        advanced.set_sections(["flight", "mining", "minerals"])
        feed(advanced, SHIP, doing("salvage"))
        assert advanced._current == "flight"

    def test_follow_me_off_and_on(self, advanced):
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        canvas, follow = key_of(page, "follow:")
        assert follow.node["on"] and AppSettings.get_sco_follow_me()
        click(canvas, follow.at.center())
        assert not AppSettings.get_sco_follow_me() and not key_of(page, "follow:")[1].node["on"]
        feed(advanced, None, WALKING)
        assert advanced._current == "flight"
        canvas, follow = key_of(page, "follow:")
        click(canvas, follow.at.center())
        assert advanced._current == FOOT                    # at once
        assert not BlueprintDrawer()._following is False

    def test_an_operator_mode_opens_its_page(self, advanced):
        feed(advanced, ANY)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        click(page.strip, key_of(page, "operator:mining")[1].at.center())
        assert advanced._current == "mining"
        # One that only says what it needs opens nothing.
        page = advanced._cockpit["mining"]
        click(page.strip, key_of(page, "operator:quantum")[1].at.center())
        assert advanced._current == "mining" and page.note.isVisible()
        # The quantum drive is on Flight.
        feed(advanced, replace(ANY, master_mode="nav"))
        advanced.open_section("salvage")
        page = advanced._cockpit["salvage"]
        click(page.strip, key_of(page, "operator:quantum")[1].at.center())
        assert advanced._current == "flight"

    def test_a_mode_pressed_again_is_left_and_the_page_goes_by_the_ship(self, advanced):
        """It asks for Combat, the mode the ship is in without one, and the page stays until
        that is so. The Combat key itself opens Flight at once."""
        sent = []
        advanced.control_pressed.connect(lambda *press: sent.append(press))
        feed(advanced, ANY)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        click(page.strip, key_of(page, "operator:mining")[1].at.center())
        feed(advanced, ANY, doing("mining"))
        assert advanced._current == "mining"
        page = advanced._cockpit["mining"]
        advanced.controls._last = ("", "", 0.0)             # a while later
        click(page.strip, key_of(page, "operator:mining")[1].at.center())
        assert sent == [("operator", "mining"), ("operator", "combat")]
        assert not key_of(page, "operator:mining")[1].node["on"]
        assert advanced._current == "mining"                # the ship is still in it
        advanced.controls.answered("operator", "combat", True, False)
        feed(advanced, ANY, doing("combat"))
        assert advanced._current == advanced.doing == "flight"
        # Lit all day it sends nothing, and opens its page all the same.
        advanced.open_section("salvage")
        page = advanced._cockpit["salvage"]
        click(page.strip, key_of(page, "operator:combat")[1].at.center())
        assert advanced._current == "flight" and len(sent) == 2

    def test_the_combat_mode_opens_flight_and_that_stays(self, advanced):
        """The ship is in mining for a moment yet."""
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("mining")
        page = advanced._cockpit["mining"]
        click(page.strip, key_of(page, "operator:combat")[1].at.center())
        for mode in ("mining", "combat", "combat"):
            assert advanced._current == "flight"
            feed(advanced, SHIP, doing(mode))
        assert advanced._current == advanced.doing == "flight"

    def test_a_hit_takes_the_player_to_flight_and_back(self, advanced):
        """From Mining, for as long as a fight goes on after the last hit."""
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("mining")
        for ship, wait, page in ((HIT, 0, "flight"), (SHIP, sco_cockpit.FIGHT_S - 1, "flight"),
                                 (HIT, 0, "flight"), (SHIP, sco_cockpit.FIGHT_S - 1, "flight"),
                                 (SHIP, 1, "mining")):
            now[0] += wait
            feed(advanced, ship, doing("mining"))
            assert advanced._current == page

    @pytest.mark.parametrize("before, picked, then, ends_on", [
        ("mining", "salvage", (SHIP, doing("mining")), "salvage"),
        ("mining", None, (SHIP, doing("mining")), "mining"),
        ("mining", "salvage", (SHIP, PLAYER), "flight"),            # they left it meanwhile
        ("combat", "mining", (replace(SHIP, master_mode="nav"), PLAYER), "mining")])
    def test_a_page_picked_in_a_fight_stays_when_that_is_over(
            self, advanced, before, picked, then, ends_on):
        """The player did nothing then. Anything they do counts as ever."""
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        feed(advanced, SHIP, doing(before))
        advanced.open_section("mining" if before == "mining" else "flight")
        feed(advanced, HIT, doing(before))
        assert advanced._current == "flight"
        if picked:
            advanced.open_section(picked)
        now[0] += sco_cockpit.FIGHT_S + 1
        feed(advanced, *then)
        assert advanced._current == ends_on

    @pytest.mark.parametrize("how", ["its tab", "the key for Combat"])
    def test_flight_opened_by_hand_stays_after_a_fight(self, advanced, how):
        """Auto switch goes back only from where it went by itself. The game may keep the ship
        in mining, and that key is meant all the same."""
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("mining")
        page = advanced._cockpit["mining"]
        if how == "its tab":
            advanced.open_section("flight")
        else:
            click(page.strip, key_of(page, "operator:combat")[1].at.center())
        assert advanced._current == "flight"
        for wait, ship in ((5, HIT), (10, SHIP), (sco_cockpit.FIGHT_S, SHIP)):
            now[0] += wait
            feed(advanced, ship, doing("mining"))
            assert advanced._current == "flight"
        feed(advanced, SHIP, doing("salvage"))
        assert advanced._current == "salvage"
        # Closed and opened again it is still the one Auto switch went to.
        feed(advanced, HIT, doing("salvage"))
        assert advanced._current == "flight"
        advanced.close_drawer()
        advanced.open_last_section()
        now[0] += sco_cockpit.FIGHT_S + 1
        feed(advanced, SHIP, doing("salvage"))
        assert advanced._current == "salvage"

    def test_a_fight_with_flight_switched_off_moves_nothing(self, advanced):
        """Nor does it count as gone there: the page that the player picked stays after it."""
        now = [100.0]
        advanced._doing = Doing(lambda: now[0])
        advanced.set_sections(["mining", "salvage"])
        feed(advanced, SHIP, doing("mining"))
        advanced.open_section("salvage")
        for ship, wait in ((HIT, 0), (SHIP, sco_cockpit.FIGHT_S + 1)):
            now[0] += wait
            feed(advanced, ship, doing("mining"))
            assert advanced._current == "salvage"

    def test_the_modes_over_a_page_take_a_press_at_once(self, advanced, presses):
        """They are in the same place on the page before: NAV, and Quantum as Flight
        comes up."""
        feed(advanced, SHIP, doing("salvage"))
        advanced.open_section("salvage")
        feed(advanced, replace(IDLE, master_mode="nav"))
        assert advanced._current == "flight"
        assert presses("flight", "operator:quantum") == ["operator"]

    def test_a_frame_that_fails_leaves_the_pages_drawing(self, advanced, monkeypatch):
        def broken(_snapshot):
            raise RuntimeError("a reading no one thought of")
        with monkeypatch.context() as patch:
            patch.setattr(advanced.info, "set_state", broken)
            with pytest.raises(RuntimeError):
                feed(advanced)
        advanced.open_section("flight")
        feed(advanced, replace(SHIP, speed=300.0))
        assert "300" in texts_of(advanced._cockpit["flight"].canvas._tree)

    @pytest.mark.parametrize("last, following, opens", [
        ("flight", True, FOOT), ("flight", False, "flight"), ("minerals", True, "minerals")])
    def test_it_opens_on_what_the_player_does_now(self, advanced, last, following, opens):
        """Closed on Flight and left the ship, it opened on Not in a ship."""
        advanced._following = following
        feed(advanced)
        advanced.open_section(last)
        advanced.close_drawer()
        feed(advanced, None, WALKING)
        assert not advanced.is_open()
        advanced.open_last_section()
        assert advanced._current == opens
        # A page picked by hand is there again while nothing changed.
        advanced.open_section("salvage")
        advanced.close_drawer()
        feed(advanced, None, WALKING)
        advanced.open_last_section()
        assert advanced._current == "salvage"

    def test_a_click_on_a_pages_scroll_bar_gives_the_focus_back(self, advanced):
        used = []
        advanced.controls_used.connect(lambda: used.append(1))
        feed(advanced)
        advanced.open_section("flight")
        bar = advanced._cockpit["flight"]._scroll.verticalScrollBar()
        bar.setFixedSize(9, 120)
        bar.setRange(0, 100)
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(4, 60))
        assert used
        # The second of two quick ones, which Qt names otherwise, took it again.
        used.clear()
        QTest.mouseDClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(4, 60))
        assert used

    def test_the_gears_list_gives_it_back_as_it_closes(self, advanced):
        """Qt keeps the click beside the list that closes it to itself, and the
        button's release goes to the list."""
        used = []
        advanced.controls_used.connect(lambda: used.append(1))
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        canvas, gear = key_of(page, "readings:")
        mouse(canvas, QEvent.Type.MouseButtonPress, gear.at.center())
        assert advanced.ship._popup.isVisible() and used == []
        assert canvas.held == "readings:"
        advanced.ship._popup.hide()
        assert used == [1] and canvas.held == ""
        # The Ship tab's own gear is none of a page's.
        advanced.ship.open_picker()
        advanced.ship._popup.hide()
        assert used == [1]

    def test_the_gear_picks_the_readings_of_ship_or_player(self, advanced):
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        click(page.strip, key_of(page, "readings:")[1].at.center())
        popup = advanced.ship._popup
        assert popup.isVisible() and advanced.player._popup is None
        # Right under the gear (offscreen puts a window 2 px off).
        corner = page.corner_of(pages.READINGS)
        assert 0 <= popup.y() - corner.y() < 6 and abs(popup.x() + popup.width() - corner.x()) < 6
        popup.hide()
        advanced.set_hidden_readings({"ship.speed.speed"})
        assert "212" not in texts_of(page.canvas._tree)
        feed(advanced, None, WALKING)
        advanced.open_section(FOOT) if advanced._current != FOOT else None
        page = advanced._cockpit[FOOT]
        click(page.strip, key_of(page, "readings:")[1].at.center())
        assert advanced.player._popup.isVisible()
        advanced.player._popup.hide()

    def test_in_a_window_of_its_own(self, advanced):
        """Laid out for it, larger with it, and back as it was."""
        feed(advanced)
        advanced.set_detached_visible(True)
        advanced.set_scale_with_window(True)
        assert advanced.detach_section("flight", QRect(20, 20, 340, 520))
        window, page = advanced._detached["flight"], advanced._cockpit["flight"]
        QApplication.processEvents()
        assert window.scale == 1.0 and page.canvas._shape.narrow
        assert [key.node["act"] for key in page.strip.keys() if "act" in key.node] == [
            pages.READINGS]                                 # there is nothing to follow in it
        window.resize(1900, 1060)
        for _ in range(4):
            QApplication.processEvents()
        feed(advanced)
        QApplication.processEvents()
        assert window.scale == cockpit_scale(1900, 1060) and page.canvas._shape.lying
        assert page.canvas._look.unit == pytest.approx(
            window.scale * page.canvas._shape.drawn / pages.TABLET_PX)
        assert page._scroll.verticalScrollBar().maximum() == 0
        # Auto switch leaves it alone.
        advanced.open_section("salvage")
        feed(advanced, SHIP, doing("mining"))
        assert advanced._current == "mining"
        advanced.attach_section("flight")
        advanced.open_section("flight")
        QApplication.processEvents()
        assert page.canvas._look.unit == pytest.approx(1 / pages.TABLET_PX)

    @pytest.fixture
    def full(self, advanced):
        """``full((1000, 760))``: Flight in a window of its own that large, with everything on
        it in a language of long words."""
        def show(size):
            i18n.set_language("german")
            advanced.retranslate_ui()
            feed(advanced)
            advanced.set_detached_visible(True)
            advanced.detach_section("flight", QRect(5, 5, *size))
            QApplication.processEvents()
            return advanced._cockpit["flight"]
        return show

    @pytest.fixture
    def new_look(self, advanced, page_of):
        """How a page made only now looks, as large as *page* and with the same on it."""
        return lambda page: look_of(page_of(
            page.name, page.width(), page.height(), presses=advanced._game_controls,
            tools=page.strip._tree["tools"]))

    @pytest.mark.parametrize("size, scrolls", [((960, 830), False), ((900, 600), True)],
                             ids=["smaller", "scrolling"])
    @pytest.mark.parametrize("change", FOR_GOOD)
    def test_with_less_on_it_for_good_a_page_is_drawn_as_a_new_one(
            self, advanced, full, new_look, change, size, scrolls):
        """It stayed as small as it had to be in German, or went on scrolling, until its window
        had another size."""
        page = full(size)
        before = look_of(page)
        assert page._drawn < 1 and bool(before[-1]) is scrolls
        FOR_GOOD[change](advanced)
        QApplication.processEvents()
        assert look_of(page) == new_look(page) != before

    def test_and_so_it_is_with_readings_hidden_by_its_own_gear(self, advanced, full, new_look):
        """That opens the Ship tab's list, so this one has them by the time the main window
        hands them to the drawer: nothing was new to it."""
        advanced.readings_changed.connect(advanced.set_hidden_readings)     # the main window
        page, count = full((1000, 760)), advanced.drawn_afresh
        before = look_of(page)
        click(page.strip, key_of(page, "readings:")[1].at.center())
        for name in ("ship.lights", "ship.levels", "ship.shields.faces"):
            advanced.ship._popup.tree._items[name].setCheckState(0, Qt.CheckState.Unchecked)
        advanced.ship._popup.hide()
        QApplication.processEvents()
        assert look_of(page) == new_look(page) != before
        assert advanced.drawn_afresh > count                # by which a tablet hears of it

    def test_what_changes_nothing_leaves_a_page_as_small_as_it_was(
            self, advanced, full, new_look):
        """Or it would come and go with what the game has to say. The main window hands on all
        of the options with each one that changes, and every frame names the ship."""
        page, count = full((1000, 760)), advanced.drawn_afresh
        before, less = look_of(page), replace(SHIP, lights=(), switches=SHIP.switches[:2])
        for again in (lambda: advanced.set_hidden_readings([]),
                      lambda: advanced.set_controls_allowed(True, True),
                      lambda: feed(advanced, None, WALKING)):       # out of it, and in again
            again()
            feed(advanced, less)
            QApplication.processEvents()
            assert look_of(page) == before != new_look(page)
        assert advanced.drawn_afresh == count

    def test_the_game_gets_its_focus_back(self, qapp, english_ui, tmp_profile, monkeypatch):
        """From a click on a page, in the drawer or in a window of its own, whether
        it sends anything or not."""
        overlay = sco_overlay.ScoOverlay()
        drawer, done = overlay.drawer, []
        drawer.set_sections([name for name in SECTION_ICONS if name not in COCKPIT_FOR])
        drawer.set_controls_allowed(True, False)
        drawer.show()
        feed(drawer)
        drawer.open_section("flight")
        monkeypatch.setattr(sco_overlay, "_mouse_button_held", lambda: False)
        monkeypatch.setattr(sco_overlay, "is_game_window", lambda hwnd: hwnd == 77)
        monkeypatch.setattr(sco_overlay, "give_focus_back", lambda hwnd: done.append(hwnd) or True)
        overlay.control_pressed.connect(lambda *press: done.append(press))
        page = drawer._cockpit["flight"]
        for window in ("drawer", "own"):
            if window == "own":
                drawer.set_detached_visible(True)
                drawer.detach_section("flight", QRect(20, 20, 340, 520))
                QApplication.processEvents()
                own = drawer._detached["flight"]
                own.taken_from = 77
                monkeypatch.setattr(own, "isActiveWindow", lambda: True)
            else:
                overlay._focus_before_drawer = 77
            monkeypatch.setattr(drawer, "isActiveWindow", lambda now=window: now == "drawer")
            done.clear()
            click(page.canvas, QPointF(1, 1))
            assert pump_until(lambda: done == [77])
            done.clear()
            canvas, key = key_of(page, "ship:landing")
            click(canvas, key.at.center())
            assert pump_until(lambda: done == [77, ("ship", "landing")]), window
            time.sleep(REPEAT_S)
        overlay._held_timer.stop()
        drawer.hide()

    def test_every_page_is_drawn_again_for_a_theme_and_a_language(self, advanced):
        feed(advanced)
        advanced.open_section("flight")
        page = advanced._cockpit["flight"]
        advanced.apply_colors(OverlayColors.for_theme("light"))
        assert page.canvas._look.light and page.canvas._look.ok.name() == "#00591f"
        i18n.set_language("german")
        advanced.retranslate_ui()
        assert tr("sco.cockpit_altitude") in texts_of(page.canvas._tree)
        assert "Altitude" not in texts_of(page.canvas._tree)


# -- what the window hands the drawer --------------------------------------------------------------

class TestTheSwitch:
    @pytest.mark.parametrize("telemetry, wanted, on", [
        (True, True, True), (True, False, False), (False, True, False)])
    def test_the_pages_take_the_place_of_the_three(self, tmp_profile, telemetry, wanted, on):
        AppSettings.set_sco_read_telemetry(telemetry)
        AppSettings.set_sco_advanced_telemetry(wanted)
        AppSettings.set_sco_game_controls(True)
        prefix = AppSettings.SCO_DRAWER_SECTION_PREFIX
        for name in (*COCKPIT_FOR, "info"):
            AppSettings.set_sco_option(prefix + name, True)
        AppSettings.set_sco_option(prefix + "salvage", False)
        window = MagicMock()
        MainWindow._apply_sco_options(window)
        [options] = window._sco_overlay.set_options.call_args.args
        assert {name for name in COCKPIT_FOR if options[prefix + name]} == (
            set() if on else set(COCKPIT_FOR))
        assert {name for name in PAGES if options[prefix + name]} == (
            set(PAGES) - {"salvage"} if on else set())
        assert options[prefix + "info"]
        window._sco_overlay.drawer.set_controls_allowed.assert_called_once_with(True, False)

    def test_enable_game_telemetry_changes_the_drawers_tabs(self, monkeypatch):
        """Without it they are Ship, Controls and Player again, at once."""
        monkeypatch.setattr("src.utils.user_cfg.set_telemetry_in_installed_channels",
                            lambda on: [])
        window = MagicMock()
        MainWindow._on_read_telemetry_toggled(window, False)
        window._apply_sco_options.assert_called_once_with()
        window._sync_telemetry_reader.assert_called_once_with()

    def test_it_is_off_until_the_player_turns_it_on(self, tmp_profile):
        assert not AppSettings.get_sco_advanced_telemetry()
        assert all(AppSettings.get_sco_option(AppSettings.SCO_DRAWER_SECTION_PREFIX + name)
                   for name in PAGES)


# -- a tablet, all the way to the game and back --------------------------------------------------

def _ask(port, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"} if body is not None else {}
    connection.request(method, path, body=body, headers=headers)
    answer = connection.getresponse()
    data = answer.read()
    connection.close()
    return answer.status, data


class Tablet:
    """A device with a page of the cockpit open, a real drawer behind it."""

    def __init__(self, drawer, view):
        self.drawer, self.view, self.port = drawer, view, view._server.port

    def look(self, page="flight") -> dict:
        """What it gets: its own page and what is over every one."""
        status, body = _ask(self.port, "GET", f"/state?v=0&tabs=cockpit,{page}")
        return json.loads(body)["tabs"] if status == 200 else {}

    def keys(self, page="flight") -> dict:
        """The keys on *page* and over it, by control and choice."""
        tabs = self.look(page)
        return {(key["control"], key.get("choice", "")): key for key in keys_of(
            tabs.get(page), tabs.get("cockpit", {}).get(FOOT if page == FOOT else "ship"))}

    def tap(self, control, choice, kind="press") -> int:
        return _ask(self.port, "POST", "/action", json.dumps(
            {"tab": "cockpit", "path": f"{control}:{choice}", "kind": kind}))[0]


@pytest.fixture
def tablet(drawer, monkeypatch):
    # Any free port of this PC alone, not 8765 on every interface.
    real_start = sco_tablet.TabletServer.start
    monkeypatch.setattr(sco_tablet.TabletServer, "start",
                        lambda self, *args, **kwargs: real_start(self, 0, host="127.0.0.1"))
    view = sco_tablet.TabletView(drawer)
    assert view.start()
    yield Tablet(drawer, view)
    view.stop()


@pytest.fixture
def game():
    game = FakeGame()
    game.start()
    yield game
    game.stop()


class TestATablet:
    def test_a_press_that_waited_too_long_here_is_none(self, tablet):
        """The app can be the one that was busy."""
        sent, now = [], tablet.view._server._clock()
        feed(tablet.drawer)
        tablet.drawer.set_controls_allowed(True, True)
        tablet.drawer.control_pressed.connect(lambda *press: sent.append(press))
        press = {"tab": "cockpit", "path": "gear:down", "kind": "press"}
        tablet.view._take_action({**press, "at": (now - LATE_S - 0.2) * 1000})
        assert sent == []
        tablet.view._take_action({**press, "at": now * 1000})
        assert sent == [("gear", "down")]

    def test_a_change_is_handed_on_once(self, drawer):
        """Not again and again, until the next one."""
        view = sco_tablet.TabletView(drawer)
        assert view._soon.isSingleShot() and view._soon.interval() == sco_tablet.COCKPIT_SOON_MS

    def test_it_may_press_only_while_the_player_says_so(self, tablet):
        """And a page left open can press nothing once it may not."""
        drawer, pressed = feed(tablet.drawer), []
        drawer.control_pressed.connect(lambda *press: pressed.append(press))
        assert pump_until(lambda: tablet.look().get("flight"))
        assert tablet.keys() == {}
        tablet.tap("gear", "down")
        assert not pump_until(lambda: pressed, 0.2)
        drawer.set_controls_allowed(True, True)
        assert pump_until(lambda: ("gear", "") in tablet.keys())
        assert tablet.tap("gear", "down") == 204
        assert pump_until(lambda: pressed == [("gear", "down")])
        for on, on_tablet in ((True, False), (False, True)):
            drawer.set_controls_allowed(on, on_tablet)
            tablet.tap("lights", "off")
            assert not pump_until(lambda: len(pressed) > 1, 0.3)
            assert pump_until(lambda: tablet.keys() == {})

    @pytest.mark.parametrize("control, choice, kind", [
        ("gear", "sideways", "press"), ("eject", "now", "press"), ("", "", "press"),
        ("v_eject", "", "press"), ("gear", "down", "click"), ("gear", "down", "text"),
        ("gear", "off", "press"), ("off", "", "press")])
    def test_nothing_else_is_a_press(self, tablet, control, choice, kind):
        drawer, pressed = feed(tablet.drawer), []
        drawer.set_controls_allowed(True, True)
        drawer.control_pressed.connect(lambda *press: pressed.append(press))
        assert pump_until(lambda: tablet.keys())
        tablet.tap(control, choice, kind)
        assert not pump_until(lambda: pressed, 0.2)

    def test_a_tap_takes_back_only_the_mode_that_it_was_on(self, tablet):
        """The player went on from Mining to Salvage with the game's own key, and the tablet
        had Mining lit for a moment yet."""
        drawer, pressed = feed(tablet.drawer, SHIP, doing("salvage")), []
        drawer.set_controls_allowed(True, True)
        drawer.control_pressed.connect(lambda *press: pressed.append(press))
        assert pump_until(lambda: tablet.keys())
        assert tablet.tap("operator", "off:mining") == 204
        assert not pump_until(lambda: pressed, 0.2)
        tablet.tap("operator", "off:salvage")
        assert pump_until(lambda: pressed == [("operator", "combat")])

    def test_what_the_game_does_not_do_is_greyed_out(self, tablet):
        """It says OK to those, and nothing comes of it: "Doors locked doesn't seem to work",
        "ESP also says the game refused it", and so did the proximity assist. Nothing is sent
        for them any more."""
        drawer, sent = feed(tablet.drawer), []
        drawer.set_controls_allowed(True, True)
        drawer.control_pressed.connect(lambda *press: sent.append(press))
        says = {key["control"]: key["under"] for name in PAGES
                for key in keys_of(cockpit(drawer).page(name)) if key.get("disabled")}
        assert says == dict.fromkeys(CIG_BUGS, "(Disabled, CIG Bug)")
        assert {key["control"] for name in PAGES for key in keys_of(cockpit(drawer).page(name))
                if key.get("under")} == set(CIG_BUGS)
        for control in CIG_BUGS:
            for choice in ("off", "on"):
                assert tablet.tap(control, choice) == 204
        tablet.tap("gsafe", "off")
        assert pump_until(lambda: sent) and sent == [("gsafe", "off")]
        assert not drawer.controls._waiting.keys() & set(CIG_BUGS) and drawer.controls.note == ""
        # What they read is right, so the lamps say nothing of it.
        assert "(Disabled, CIG Bug)" not in texts_of(cockpit(drawer, False).page("flight"))

    def test_a_tap_on_the_line_that_says_why_closes_it_here_too(self, tablet):
        """Or the next refusal in the same words was none, and the page showed nothing."""
        drawer = feed(tablet.drawer)
        drawer.set_controls_allowed(True, True)

        def says(text):                                     # before its own time is over
            return pump_until(lambda: tablet.look().get("cockpit", {}).get("note") == text, 2.0)

        assert says("")
        for _ in range(2):
            tablet.tap("operator", "quantum")
            assert says("You need to be in NAV mode.")
            assert tablet.tap("note", "", "close") == 204
            assert says("") and drawer.controls.note == ""
        # Not by a tablet that may press nothing.
        drawer.controls.press("operator", "quantum")
        drawer.set_controls_allowed(True, False)
        tablet.tap("note", "", "close")
        assert not pump_until(lambda: drawer.controls.note == "", 0.3)

    def test_a_tap_goes_all_the_way_to_the_game_and_back(self, tablet, game):
        """The page, the drawer's desk, the reader, the game's own service, its
        ship, the feed, and the page again."""
        reading = Reading(game)
        drawer, worker = tablet.drawer, reading.worker
        drawer.set_controls_allowed(True, True)
        drawer.control_pressed.connect(worker.press_control)
        worker.control_answered.connect(drawer.controls.answered)
        worker.state_changed.connect(lambda snap: drawer.set_telemetry(STATUS_LIVE, snap))
        game.switches["esp"] = True
        try:
            reading.live()

            def on(control, choice="", page="flight"):
                return tablet.keys(page).get((control, choice), {}).get("on")

            assert pump_until(lambda: on("gear") is False)
            tablet.tap("gear", "down")
            assert pump_until(lambda: on("gear") is True)
            assert pump_until(lambda: reading.snapshot.ship.gear == "deployed")
            # One of every kind of the ship's switches, each read back from the feed.
            for control, page in (("doors", "flight"), ("vtol", "flight"), ("limiter", "flight"),
                                  ("night", "flight"), ("gimbals", "flight"),
                                  ("lag", "flight"), ("decoupled", "flight"),
                                  ("cruise", "flight"), ("gsafe", "flight")):
                # There and back: a switch its first press takes away has no way back.
                for _press in range(2):
                    if control in TOGGLED:                          # no way back that soon
                        assert not pump_until(lambda: False, TOGGLED_S)
                    before = on(control, page=page)
                    tablet.tap(control, "off" if before else "on")
                    assert pump_until(lambda: on(control, page=page) is (not before)), control
                    assert pump_until(lambda: not drawer.controls._waiting), control
                    assert on(control, page=page) is (not before), control
            assert ("wings", "") not in tablet.keys("flight")               # it has none
            # What an assist is set to stays also while it does nothing: without engines
            # here, as in a jump. Its key was gray then, or went out.
            tablet.tap("gsafe", "on")
            assert pump_until(lambda: on("gsafe") is True)
            tablet.tap("engines", "off")
            assert pump_until(lambda: on("engines", "off") is True)
            assert not pump_until(lambda: not on("esp") or not on("gsafe"), 0.3)
            tablet.tap("engines", "on")
            assert pump_until(lambda: on("engines", "on") is True)
            # Decoupled is one action for both ways, and never twice for one tap.
            for wanted in ("on", "off", "on", "off"):
                assert not pump_until(lambda: False, TOGGLED_S)
                tablet.tap("decoupled", wanted)
                assert pump_until(lambda: not drawer.controls._waiting and on(
                    "decoupled", page="flight") is (wanted == "on")), wanted
            # On the ground the game blocks the speed limiter.
            game.landed = True
            assert pump_until(lambda: reading.snapshot.ship.landed is True)
            assert tablet.look()["cockpit"]["note"] == ""
            tablet.tap("limit", "more")
            assert pump_until(lambda: tablet.look()["cockpit"]["note"] == (
                "That doesn't work while landed."))
            game.landed = False
            game.held.clear()
            tablet.tap("limit", "more")
            assert pump_until(lambda: tablet.look()["cockpit"]["note"] == "")
            assert pump_until(lambda: game.held)                # it can be on its way yet
            game.held.clear()
            # A mode, and out of it again by the same key.
            for choice, mode in (("mining", "mining"), (OFF, "combat"), ("salvage", "salvage"),
                                 (OFF, "combat")):
                assert not pump_until(lambda: False, REPEAT_S)      # no double tap
                tablet.tap("operator", choice)
                assert pump_until(lambda: on("operator", mode) is True), choice
                assert pump_until(lambda: not drawer.controls._waiting), choice
                assert reading.snapshot.player.operator_mode == mode
            assert tablet.look()["cockpit"]["note"] == ""
            # Quantum says what it needs, and NAV takes the shields' power with it.
            tablet.tap("operator", "quantum")
            assert pump_until(lambda: tablet.look()["cockpit"]["note"] == (
                "You need to be in NAV mode."))
            tablet.tap("mode", "nav")
            assert pump_until(lambda: on("shields", "off", "mining") is True)
            # The ones held down, for as long as the game wants.
            for control, choice in (("ship", "ping"), ("scan", "scan"), ("limit", "more")):
                before = len(game.held)
                tablet.tap(control, choice)
                assert pump_until(lambda: len(game.held) > before)
            assert game.held == {"v_invoke_ping": 1000, "v_scanning_trigger_scan": 3000,
                                 "v_ifcs_speed_limiter_up": 300}
            assert pump_until(lambda: tablet.look()["cockpit"]["note"] == "")
            # On foot.
            game.in_ship = False
            assert pump_until(lambda: tablet.look()["cockpit"]["doing"] == FOOT)
            tablet.tap("emote", "wave")
            assert pump_until(lambda: game.pressed[-1] == "emote_wave")
            assert pump_until(
                lambda: tablet.look()["flight"] == {"says": tr("sco.telemetry_no_ship")})
        finally:
            reading.stop()

    def test_it_hears_that_a_fight_is_over(self, tablet):
        """So that a page picked meanwhile stays there too (tablet.js)."""
        now, drawer = [100.0], tablet.drawer
        drawer._doing = Doing(lambda: now[0])
        feed(drawer, HIT, doing("mining"))

        def hears(*what):
            return pump_until(lambda: (lambda state: (state.get("doing"), state.get("apart")))(
                tablet.look().get("cockpit", {})) == what)

        assert hears(FIGHT, "mining")
        now[0] += sco_cockpit.FIGHT_S + 1
        feed(drawer, SHIP, doing("mining"))
        assert hears("mining", "mining")

    def test_it_hears_of_a_frame_at_once(self, tablet):
        """Not twice a second, as the other tabs are read."""
        drawer = feed(tablet.drawer)
        assert pump_until(lambda: "212" in texts_of(tablet.look().get("flight")))
        tablet.view._timer.stop()                           # the reading twice a second
        feed(drawer, replace(SHIP, speed=300.0))
        assert pump_until(lambda: "300" in texts_of(tablet.look()["flight"]), 2.0)
        drawer.note_scan(7740, decode_signature(7740), False)
        assert pump_until(lambda: "2 × Tungsten" in texts_of(tablet.look("mining")["mining"]), 2.0)

    def test_it_hears_that_a_page_changed_for_good(self, tablet):
        """By a count, and then it forgets how it had to draw each page (Looks in taps.js): one
        stayed as small there as it had to be in German."""
        def count() -> int:
            return tablet.look().get("cockpit", {}).get("afresh", 0)

        drawer = feed(tablet.drawer)
        drawer.set_controls_allowed(True, True)
        i18n.set_language("german")
        drawer.retranslate_ui()
        assert pump_until(lambda: count() == drawer.drawn_afresh > 0)
        for name, change in FOR_GOOD.items():
            before = count()
            change(drawer)
            drawer.fed.emit()                               # the next frame
            assert pump_until(lambda: count() == drawer.drawn_afresh), name
            assert count() > before, name
        script = (TABLET / "tablet.js").read_text(encoding="utf-8")
        assert "looks.heard((tabs[COCKPIT] || {}).afresh);" in script

    def test_that_count_is_never_one_it_had_before(self, tablet, monkeypatch):
        """A tablet that was left open as the app was started again had the same number of the
        one before. And it comes after the pages it is about, or a page asked for in between
        would find its size for the ones before."""
        drawer = feed(tablet.drawer)
        for _ in range(3):
            drawer._draw_afresh()
        time.sleep(0.02)
        assert BlueprintDrawer().drawn_afresh > drawer.drawn_afresh
        assert pump_until(lambda: tablet.look("flight").get("flight"))
        order, publish = [], tablet.view._server.publish
        monkeypatch.setattr(tablet.view._server, "publish", lambda name, node: (
            order.append(name), publish(name, node)))
        tablet.view._publish_cockpit()
        assert order == [*PAGES, "cockpit"]

    def test_what_the_player_did_long_ago_is_not_kept(self, tablet):
        """A device on Minerals that opens a page again was told of it first, and
        Auto switch took the page that was just picked away."""
        feed(tablet.drawer)
        assert pump_until(lambda: tablet.look().get("cockpit"))
        tablet.view._server._clock = lambda: time.monotonic() + 60
        tablet.view.publish()
        assert tablet.view._server._tabs == {}
        feed(tablet.drawer, SHIP, doing("mining"))
        assert "cockpit" not in tablet.look("salvage")      # and not the old one
        assert pump_until(lambda: tablet.look("salvage").get("cockpit"))
        assert tablet.look("salvage")["cockpit"]["doing"] == "mining"

    def test_the_next_page_is_there_already(self, tablet):
        """All of them are kept while a device shows one, and forgotten after."""
        feed(tablet.drawer)
        assert pump_until(lambda: tablet.look().get("flight"))
        assert set(PAGES) <= set(tablet.view._server._tabs)
        assert tablet.look("salvage")["salvage"]["lines"]
        tablet.view._server._clock = lambda: time.monotonic() + 60
        tablet.view.publish()
        assert not set(PAGES) & set(tablet.view._server._tabs)

    def test_a_page_it_may_not_have_is_gone(self, tablet):
        drawer = feed(tablet.drawer)
        assert pump_until(lambda: tablet.look(FOOT).get(FOOT))
        drawer.set_sections([name for name in SECTION_ICONS if name not in ("player", *PAGES)])
        tablet.view.publish()
        assert FOOT not in tablet.look(FOOT) and "flight" in tablet.look()
        assert [tab["name"] for tab in tablet.view.meta()["tabs"] if tab["cockpit"]] == [
            name for name in PAGES if name != FOOT]

    def test_its_pictures_are_ones_it_can_load(self, tablet):
        """The ship from above, and the maker's logo."""
        feed(tablet.drawer)
        assert pump_until(lambda: tablet.look("flight").get("flight"))
        tabs = tablet.look("flight")
        top = part(tabs["flight"], t="rose")["top"]
        logo = tabs["cockpit"]["ship"]["title"]["logo"]
        assert (top, logo) == ("/img/ship_tops/drak_cutlass_black.webp",
                               "/img/sco_logos/drake.png")
        for url in (top, logo):
            status, body = _ask(tablet.port, "GET", url)
            assert status == 200 and len(body) > 500
        # In the drawer they are files.
        made = Cockpit(tablet.drawer, True, sco_overlay._picture_file)
        assert Path(part(made.page("flight"), t="rose")["top"]).is_file()
        assert Path(made.strip("flight")["title"]["logo"]).is_file()

    def test_a_tap_takes_no_focus(self, tablet):
        """So none is given back: the player may be typing in the drawer."""
        drawer, seen = feed(tablet.drawer), []
        drawer.set_controls_allowed(True, True)
        drawer.control_pressed.connect(lambda *press: seen.append(drawer.controls.by_tablet))
        drawer.controls_used.connect(lambda: seen.append("used"))
        assert pump_until(lambda: tablet.keys())
        tablet.tap("gear", "down")
        assert pump_until(lambda: seen) and seen == [True]
        assert drawer.controls.by_tablet is False

    def test_the_words_around_the_pages(self, tablet):
        """Its tabs in the drawer's words, and the drawer's own tabs after them."""
        meta = tablet.view.meta()
        names = [tab["name"] for tab in meta["tabs"]]
        assert names == [*PAGES, "minerals", "crafting", "finder", "commodity", "info"]
        assert [tab["label"] for tab in meta["tabs"]][:5] == [
            "Flight", "Mining", "Salvage", "On foot", "Minerals"]
        assert meta["texts"]["follow"] == "Auto switch"
        # A browser hyphenates by the page's language.
        assert meta["language"] == "en"
        i18n.set_language("german")
        assert tablet.view.meta()["language"] == "de"
        assert "root.lang = next.language;" in (TABLET / "tablet.js").read_text(encoding="utf-8")
        assert CONTROLS_TAB not in names


def test_a_desk_that_is_not_shown_still_works(drawer):
    """The pages press the Controls tab's own buttons, which need not be there."""
    drawer.set_sections(["minerals"])
    feed(drawer, IDLE)
    for control in STATED:
        assert drawer.controls.there(control), control
    assert not [label for label in drawer.controls.findChildren(QLabel) if label.isVisible()]
