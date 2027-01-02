"""Flight, Mining, Salvage and On foot in the drawer's landscape (5.0.0, #858): all of a page's
readings in one row, where the drawer is wide and low."""
from __future__ import annotations

from dataclasses import replace

import pytest
from PyQt6.QtCore import QPoint, QRect

from src.gui import theme
from src.gui.sco_cockpit import FOOT, PAGES, fact, in_a_row, line, panel, stack
from src.gui.sco_cockpit_page import Beside, Fact, Figure, Keys, Lamps
from src.gui.sco_overlay import SECTION_ICONS, DrawerSize
from src.gui.sco_telemetry import STATUS_WAITING
from src.utils.sco_scale import LEAST_DRAWN
from src.utils.settings import AppSettings
from tests.layout_languages import LAYOUT_LANGUAGES
from tests.real_font import real_font
from tests.test_sco_cockpit import (
    JUMP, PLAIN, PLAYER, SHIP, SPACE, STATION, WALKING, cockpit, feed, walk,
)
from tests.test_sco_drawer_fits import made, settle  # noqa: F401 (a fixture)
from tests.test_sco_landscape import on_a_1080p_screen  # noqa: F401 (a fixture)

pytestmark = pytest.mark.unit

USUAL = DrawerSize(landscape=True)
LOW = replace(USUAL, lying_height=10)
NARROW = replace(USUAL, lying_width=AppSettings.SCO_LANDSCAPE_WIDTH_MIN)
# What is on a page, with all that the sample ship can have: 30 small lights and every reading.
FULL = {"space": ("flight", SPACE, PLAYER), "planet": ("flight", SHIP, PLAYER),
        "station": ("flight", STATION, PLAYER), "jump": ("flight", JUMP, PLAYER),
        "a small ship": ("flight", PLAIN, PLAYER), "mining": ("mining", SPACE, PLAYER),
        "salvage": ("salvage", SPACE, PLAYER), "on foot": (FOOT, None, WALKING)}


@pytest.fixture(scope="module")
def windows_font(qapp):
    """``made``'s, with nothing of it left behind for the tests after these."""
    with real_font("segoeui.ttf", "segoeuib.ttf"):
        theme.load_maker_fonts()
        yield


def lying(made, language="english", size=USUAL, controls=False):  # noqa: F811
    drawer = made(language)
    drawer.set_sections(list(SECTION_ICONS))
    drawer.set_controls_allowed(controls, controls)
    drawer.set_open_size(size)
    drawer.set_position("top_center")
    return drawer


def show(drawer, name, ship, player):
    """The page with that on it, once it has settled."""
    for _ in range(2):
        feed(drawer, ship, player)
        if drawer._current != name:
            drawer.open_section(name)
        settle()
    return drawer._section_pages[name]


def over(page) -> int:
    """How much of it is out of sight."""
    return page._scroll.verticalScrollBar().maximum()


def places(page) -> dict:
    """Where each panel is, by its title, or by what is on it."""
    return {one.node["title"] or one.kids[0].__class__.__name__ + str(i): one.at
            for i, one in enumerate(page.canvas._part.kids)}


def same(at, other) -> bool:
    """But for the part of a pixel a page's height is rounded up by."""
    return all(abs(one - two) < 0.5 for one, two in zip(at.getRect(), other.getRect()))


@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_all_of_each_shows_as_the_drawer_comes(made, on_a_1080p_screen, language):  # noqa: F811
    drawer, found = lying(made, language), {}
    for what, (name, ship, player) in FULL.items():
        page = show(drawer, name, ship, player)
        if over(page) or page._drawn < LEAST_DRAWN:
            found[what] = over(page), page._drawn
    assert found == {}


def test_what_is_in_the_row_and_what_is_under_it(drawer_tree):
    """With nothing to press the small lights are on one line, and there is no more."""
    row, lights = in_a_row(drawer_tree(False, SHIP))
    assert [one["title"] for one in row["panels"]] == ["", "Power", "Weapons"]
    # The fire settings are under the guns, whose own line on decoys stays where it was.
    assert [kid["t"] for kid in row["panels"][2]["kids"]] == ["gun", "gun", "words", "lamps"]
    assert [len(one["kids"][0]["lamps"]) for one in lights["panels"]] == [10, 14]
    assert all(not one["title"] for one in lights["panels"])
    _row, lights = in_a_row(drawer_tree(False, replace(SHIP, lights=())))
    assert [len(one["kids"][0]["lamps"]) for one in lights["panels"]] == [14]
    # With the controls the keys are under both, those for a fight last.
    row, lights, mine, keys, fire = in_a_row(drawer_tree(True, SHIP))
    assert [one["title"] for one in row["panels"]] == ["", "Power", "Weapons"]
    assert [one["title"] for one in mine["panels"]] == ["Flight assists", "Speed limiter"]
    assert keys["panels"][0]["kids"][0]["t"] == "keys"
    assert [one["title"] for one in fire["panels"]] == ["Fire settings"]
    assert "instead" not in fire["panels"][0]
    # Either has the room that the other needs.
    jump = in_a_row(drawer_tree(True, JUMP))[0]["panels"][2]
    assert [one["title"] for one in row["panels"][2]["instead"]] == ["Quantum drive"]
    assert jump["title"] == "Quantum drive" and jump["aside"] == "24 decoys, 8 noise"
    assert [one["title"] for one in jump["instead"]] == ["Weapons"]


def test_a_ship_with_no_guns_keeps_its_fire_settings_in_the_row(drawer_tree):
    """Or the drive would have no place there in SCM, and make one in NAV."""
    for presses in (False, True):
        scm, nav = (in_a_row(drawer_tree(presses, replace(ship, guns=())))[0]["panels"]
                    for ship in (SPACE, JUMP))
        assert [one["title"] for one in scm] == ["", "Power", "Fire settings"]
        assert [one["wide"] for one in scm] == [one["wide"] for one in nav]


def test_on_foot_and_salvage_make_use_of_the_width(drawer_tree):
    body = in_a_row(drawer_tree(False, None, WALKING, FOOT))[0]["panels"][1]
    assert [len(half["kids"]) for half in body["kids"][0]["kids"]] == [4, 4]
    few = panel(3, "Body", [stack(*[fact("Gravity", "1 G")] * 5)], row=7)
    assert in_a_row([line(1, few)])[0]["panels"][0]["kids"] == few["kids"]
    shields = in_a_row(drawer_tree(False, SPACE, PLAYER, "salvage"))[0]["panels"][0]
    assert [kid["t"] for kid in shields["kids"][0]["kids"]] == ["rose", "stack"]


def test_a_tablet_gets_none_of_it(drawer_tree):
    for name in PAGES:
        tree = drawer_tree(True, None if name == FOOT else SHIP,
                           WALKING if name == FOOT else PLAYER, name, turns=False)
        assert not [node for node in walk(tree) if {"row", "holds", "instead"} & set(node)]


@pytest.fixture
def drawer_tree(made, english_ui):  # noqa: F811
    drawer = made("english")

    def tree(presses, ship, player=PLAYER, name="flight", turns=True):
        feed(drawer, ship, player)
        return cockpit(drawer, presses).page(name, turns=turns)["lines"]
    return tree


@pytest.mark.parametrize("controls", [False, True])
def test_the_gear_takes_no_height_in_landscape(made, on_a_1080p_screen, controls):  # noqa: F811
    drawer = lying(made, controls=controls)
    for name, ship, player in (FULL["planet"], FULL["mining"], FULL["salvage"], FULL["on foot"]):
        drawer.set_position("top_center")
        page = show(drawer, name, ship, player)
        gear, strip, area = page.gear.geometry(), page.strip.geometry(), page._scroll.geometry()
        assert gear.left() > strip.right() and gear.bottom() < area.top(), name
        assert gear.right() == page.rect().right() and area.bottom() == page.rect().bottom()
        assert abs(gear.center().y() - strip.center().y()) <= 1
        drawer.set_position("middle_right")                     # upright there
        page = show(drawer, name, ship, player)
        assert page.gear.y() > page._scroll.geometry().bottom() and not page._shape.row
        assert page.strip.width() == page.width()


def test_the_first_line_is_as_low_in_a_high_drawer(made, on_a_1080p_screen):  # noqa: F811
    seen = []
    for size in (USUAL, replace(USUAL, lying_height=50)):
        page = show(lying(made, size=size), *FULL["planet"])
        seen.append((page.gear.size(), page.strip.height()))
    assert page._drawn == 1 and page.height() > 440 and seen[0] == seen[1]


@pytest.mark.parametrize("size", [USUAL, DrawerSize()])
def test_the_gear_is_no_taller_while_it_waits_for_the_game(
        made, on_a_1080p_screen, size):  # noqa: F811
    """It took a third of the height, with the page's message in the middle third."""
    drawer = lying(made, size=size)
    page = show(drawer, *FULL["planet"])
    stood = page.gear.geometry()
    drawer.set_telemetry(STATUS_WAITING, None)
    settle()
    assert page.message and page._message.isVisible()
    assert page.gear.size() == stood.size() and page.gear.x() == stood.x()
    assert page._message.height() > page.height() / 2


@pytest.mark.parametrize("size, controls, what", [
    (USUAL, True, "planet"), (USUAL, True, "mining"), (USUAL, True, "on foot"),
    (LOW, False, "planet")])
def test_what_is_too_much_scrolls_at_its_full_size(
        made, on_a_1080p_screen, size, controls, what):  # noqa: F811
    """The readings come first, and what is pressed is under them."""
    page = show(lying(made, size=size, controls=controls), *FULL[what])
    assert over(page) > 0 and not page._drawn and page.canvas._shape.drawn == 1
    first, *rest = page.canvas._part._lines
    bottom = max(one.at.bottom() for one in first.panels)
    assert rest and all(one.at.top() >= bottom for under in rest for one in under.panels)
    # No buttons between the readings, but the drive's own.
    assert not [one.node["title"] for one in first.panels for part in one.every()
                if isinstance(part, Keys) and one.node["title"] != "Quantum drive"]


@pytest.mark.parametrize("controls", [False, True])
def test_it_is_one_row_in_a_narrow_drawer_too(made, on_a_1080p_screen, controls):  # noqa: F811
    """Where a line of another page goes on two for a long word, and two halves over each other."""
    drawer = lying(made, "german", NARROW, controls)
    long = replace(SPACE, guns=(replace(SPACE.guns[0], name="Gun_" + "W" * 30),))
    for what, (name, ship, player) in {**FULL, "a long gun": ("flight", long, PLAYER)}.items():
        page = show(drawer, name, ship, player)
        first = page.canvas._part._lines[0]
        assert len(first.panels) >= (2 if name == "salvage" else 3), what
        assert len({one.at.top() for one in first.panels}) == 1, what
        for part in (part for one in first.panels for part in one.every()):
            if isinstance(part, Beside):
                assert part.kids[0].at.right() < part.kids[1].at.left(), what


@pytest.mark.parametrize("language", ["english", "french", "german"])
def test_what_is_short_keeps_its_words_and_its_unit_in_a_narrow_drawer(
        made, on_a_1080p_screen, language):  # noqa: F811
    """"Weapons" lost its last letter, and -3.4 m/s was on two lines."""
    page = show(lying(made, language, NARROW), *FULL["planet"])
    readings, power, guns = page.canvas._part._lines[0].panels
    assert guns.at.right() == pytest.approx(page.canvas.width(), abs=0.5)       # all in the row
    for part in (part for part in power.every() if isinstance(part, Fact)):
        look, name = part.look, part._split(part.at.width())[0]
        small = look.fitted(part.node["name"], look.font(16), name)
        assert small.pointSizeF() >= look.font(16).pointSizeF() * 0.75
        assert look.text_width(part.node["name"], small) <= name + 0.5
    numbers = [part for part in readings.every() if isinstance(part, Fact)
               and part.node["text"].endswith((" m", " m/s", " G"))]
    assert len(numbers) == 3
    for part in numbers:
        assert part.look.text_width(part.node["text"], part._bold) <= part._split(
            part.at.width())[1]


@pytest.mark.parametrize("controls", [False, True])
def test_only_what_changes_places_moves_from_scm_to_nav(
        made, on_a_1080p_screen, controls):  # noqa: F811
    drawer = lying(made, controls=controls)
    scm = places(show(drawer, *FULL["space"]))
    nav = places(show(drawer, *FULL["jump"]))
    assert same(scm.pop("Weapons"), nav.pop("Quantum drive"))
    assert ("Fire settings" in scm) is controls
    fire = scm.pop("Fire settings", None)
    assert set(scm) == set(nav) and len(nav) == (6 if controls else 4)
    assert [name for name in nav if not same(scm[name], nav[name])] == []
    if fire is not None:
        assert fire.top() > max(at.bottom() for at in nav.values())


def test_a_figures_name_is_beside_its_unit_where_both_go(made, on_a_1080p_screen):  # noqa: F811
    drawer = lying(made)
    page = show(drawer, *FULL["planet"])
    speed = next(part for part in page.canvas._part.every() if isinstance(part, Figure))
    assert speed._said(speed.at.width()) == ("m/s Speed", "")
    assert speed._said(speed.at.width() / 3) == ("m/s", "Speed")        # no room for both
    one_line = speed.height(speed.at.width())
    assert speed.height(speed.at.width() / 3) > one_line * 1.3
    drawer.set_position("middle_right")
    page = show(drawer, *FULL["planet"])
    speed = next(part for part in page.canvas._part.every() if isinstance(part, Figure))
    assert speed._said(speed.at.width()) == ("m/s", "Speed")


def test_the_long_names_get_more_of_the_lights_line(made, on_a_1080p_screen):  # noqa: F811
    page = show(lying(made), *FULL["planet"])
    warnings, others = [panel for panel in page.canvas._part.kids
                        if isinstance(panel.kids[0], Lamps) and not panel.node["title"]]
    assert warnings.at.top() == others.at.top()
    assert others.at.width() > 2 * warnings.at.width()


def picture(page):
    return page.grab(QRect(QPoint(0, 0), page.size())).toImage()


@pytest.mark.parametrize("what", ["planet", "mining", "salvage", "on foot"])
def test_upright_and_by_itself_it_is_what_it_was(made, on_a_1080p_screen, what):  # noqa: F811
    """One that never lay, and one that did and stands up again, in the drawer and in a window."""
    name, ship, player = FULL[what]
    seen = []
    for turns in (False, True):
        drawer = made("english")
        drawer.set_sections(list(SECTION_ICONS))
        drawer.set_position("top_center")
        if turns:
            drawer.set_open_size(USUAL)
            assert show(drawer, name, ship, player)._shape.row
            drawer.set_open_size(DrawerSize())
        page = show(drawer, name, ship, player)
        drawn = [picture(page)]
        if turns:
            drawer.set_open_size(USUAL)
            show(drawer, name, ship, player)
        drawer.detach_section(name, QRect(50, 50, 900, 300))
        drawer.set_detached_visible(True)
        feed(drawer, ship, player)
        settle()
        assert not page._shape.row and page.width() > 800 and page.height() < 300
        drawn.append(picture(page))
        if turns:                               # and it lies again once it is back
            drawer.attach_section(name)
            assert show(drawer, name, ship, player)._shape.row
        seen.append(drawn)
    assert seen[0] == seen[1]


@pytest.mark.parametrize("what", ["planet", "salvage"])
def test_turned_while_the_game_says_nothing_it_is_right_at_once(
        made, on_a_1080p_screen, what):  # noqa: F811
    """How it was drawn the other way up, smaller or scrolling, was kept until the next frame."""
    sizes, seen = (DrawerSize(), USUAL), {}
    for size in sizes:
        drawer = lying(made, size=size)
        seen[size] = picture(show(drawer, *FULL[what]))
    page = drawer._section_pages[FULL[what][0]]
    for size in sizes:
        drawer.set_open_size(size)
        settle()
        assert page._shape.row is size.landscape
        assert picture(page) == seen[size]


def test_a_page_told_to_lie_does_so_in_a_window_of_the_same_size(
        made, on_a_1080p_screen):  # noqa: F811
    page = show(lying(made, size=DrawerSize()), *FULL["planet"])
    page.lie(True)
    assert page._shape.row and page.canvas._part.look.row
    page.lie(False)
    assert not page._shape.row and not page.canvas._part.look.row


def test_the_line_on_a_press_is_at_the_bottom_with_no_gear_under_it(
        made, on_a_1080p_screen):  # noqa: F811
    page = show(lying(made, controls=True), *FULL["planet"])
    page.note.says("Nothing to see")
    page._place_note()
    assert page.height() - page.note.geometry().bottom() < page.gear.height()
