"""Landscape (5.0.0, #780): the docked drawer wide and low along the top or the bottom of the
screen, corners included, and each of its tabs laid out for that."""
from __future__ import annotations

import json
import re
from dataclasses import replace
from itertools import combinations

import pytest
from PyQt6.QtCore import QPoint, QRect, QSize
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractScrollArea, QApplication, QComboBox, QLabel, QLineEdit, QListWidget,
    QWidget,
)

from src.gui.overlay_tab import OverlayTab
from src.gui.overlay_tab_widgets import ScreenPicture
from src.gui.sco_earnings import EARNINGS_TAB
from src.gui.sco_landscape import (
    FILLED_IN, GEAR_ROOM, LINE_GAP, LIST_GOOD, SHELL, Columns, Groups, Halves, Joined, Lines,
    Room, Squeeze, Strip,
)
from src.gui.sco_overlay import (
    CRAFTING_MODES, LANDSCAPE_LEAST_HEIGHT, LAST_TABS, MINERALS, MINERALS_MODES,
    NARROW_LANDSCAPE_LEAST_HEIGHT, SECTION_ICONS, SETTINGS_TAB, BlueprintDrawer, DrawerSize,
    OverlayColors, drawer_edge,
)
from src.gui.sco_preview import EARNED, PictureDrawer
from src.gui.sco_scale import COLUMN_GAP, HALVES_GAP, DrawerTree, StripBox, TreeColumns
from src.gui.sco_settings import SettingsPage
from src.gui.sco_tablet import Snapshot
from src.gui.sco_telemetry import STATUS_LIVE, STATUS_OFF
from src.utils.earnings import EarningsSummary
from src.utils.sco_scan_area import DEFAULT_AREA
from src.utils.settings import AppSettings
from tests.layout_languages import LAYOUT_LANGUAGES
from tests.test_sco_drawer_fits import made, settle, windows_font  # noqa: F401 (fixtures)
from tests.test_sco_drawer_size import fill
from tests.test_sco_mining import parts as mining_parts  # noqa: F401 (a fixture)

pytestmark = pytest.mark.unit

LYING = ("top_left", "top_center", "top_right", "bottom_left", "bottom_center", "bottom_right")
UPRIGHT = ("middle_left", "middle_right")
SCREEN, TABS = QSize(1920, 1032), QSize(302, 22)
# As narrow and as low as it gets (a narrow one needs more height), as it comes, and wide.
SMALL = DrawerSize(corner_lies=True, lying_width=720, lying_height=10)
LOW = DrawerSize(corner_lies=True, lying_height=10)
USUAL = DrawerSize(corner_lies=True)
WIDE = DrawerSize(corner_lies=True, lying_width=1800, lying_height=50)


@pytest.fixture(autouse=True)
def _own_settings(tmp_profile, english_ui):
    return tmp_profile


# -- the settings and the sums ----------------------------------------------------------------

def test_it_comes_at_the_center_and_not_in_the_corners():
    """Each keeps what the player says, and it has a size of its own."""
    def saved() -> list[bool]:
        return [AppSettings.get_sco_landscape(spot) for spot in (*LYING, *UPRIGHT)]

    assert saved() == [False, True, False] * 2 + [False] * 2
    assert DrawerSize.saved() == DrawerSize() == DrawerSize(340, 70, 50, False, True, 960, 25)
    AppSettings.set_sco_landscape("bottom_left", True)
    assert saved() == [True] * 6 + [False] * 2
    AppSettings.set_sco_landscape("top_center", False)
    assert saved() == [True, False, True] * 2 + [False] * 2
    AppSettings.set_sco_landscape_width(1111)
    AppSettings.set_sco_landscape_height(38)
    assert DrawerSize.saved() == DrawerSize(340, 70, 50, True, False, 1120, 40)
    defaults = AppSettings.profile_default_values()
    assert [defaults[key] for key in (
        AppSettings.SCO_LANDSCAPE, AppSettings.SCO_LANDSCAPE_CENTER,
        AppSettings.SCO_LANDSCAPE_WIDTH, AppSettings.SCO_LANDSCAPE_HEIGHT)] == [
            False, True, 960, 25]


@pytest.mark.parametrize("stored, height, width", [
    (3, 10, 720), (9999, 100, 1800), ("junk", 25, 960), (float("nan"), 25, 960)])
def test_a_stored_size_reads_as_one_the_sliders_have(stored, height, width):
    AppSettings.settings().setValue(AppSettings.SCO_LANDSCAPE_HEIGHT, stored)
    AppSettings.settings().setValue(AppSettings.SCO_LANDSCAPE_WIDTH, stored)
    assert AppSettings.get_sco_landscape_height() == height
    assert AppSettings.get_sco_landscape_width() == width


def test_it_lies_along_the_top_and_the_bottom_alone():
    corners, center = DrawerSize(corner_lies=True, center_lies=False), DrawerSize()
    spots = (*LYING, *UPRIGHT)
    assert [corners.lies(spot) for spot in spots] == [True, False, True] * 2 + [False] * 2
    assert [center.lies(spot) for spot in spots] == [False, True, False] * 2 + [False] * 2
    assert [corners.edge(spot) for spot in spots] == [
        *["top"] * 3, *["bottom"] * 3, "left", "right"]
    assert [center.edge(spot) for spot in spots] == [
        "left", "top", "right", "left", "bottom", "right", "left", "right"]


@pytest.mark.parametrize("size, screen, panel", [
    (DrawerSize(corner_lies=True), SCREEN, QSize(960, 258)),
    (DrawerSize(corner_lies=True, lying_width=1400, lying_height=50), SCREEN, QSize(1400, 516)),
    # Never too low for a page, which is higher in a narrow one, nor past the screen with its tabs.
    (LOW, SCREEN, QSize(960, LANDSCAPE_LEAST_HEIGHT)),
    (SMALL, SCREEN, QSize(720, NARROW_LANDSCAPE_LEAST_HEIGHT)),
    (LOW, QSize(940, 1032), QSize(940, NARROW_LANDSCAPE_LEAST_HEIGHT)),
    (DrawerSize(corner_lies=True, lying_width=1400, lying_height=100), QSize(1280, 700),
     QSize(1280, 678)),
])
def test_how_large_the_panel_is(size, screen, panel):
    assert [size.panel(spot, screen, TABS) for spot in LYING] == [panel] * len(LYING)
    # At a side it stays the drawer it was.
    side = QSize(22, 302)
    assert size.panel("middle_left", screen, side) == DrawerSize().panel(
        "middle_left", screen, side)


# -- where it docks ---------------------------------------------------------------------------

@pytest.fixture
def drawer(qapp):
    widget = BlueprintDrawer()
    widget.set_open_size(SMALL)
    widget.show_docked()
    widget.open_section(MINERALS)
    yield widget
    widget.hide()
    widget.deleteLater()


@pytest.mark.parametrize("spot", LYING)
def test_it_starts_at_its_corner_open_and_closed(drawer, spot):
    """The tabs too, so that one stays under the pointer as the drawer opens."""
    drawer.set_position(spot)
    screen = drawer.docked_screen().availableGeometry()
    up, side = spot.split("_")
    settle()
    for closed in (False, True):
        if closed:
            drawer.close_drawer()
            settle()
        at, tabs = drawer.geometry(), drawer._handle.geometry().translated(drawer.pos())
        assert (at.top() == screen.top()) if up == "top" else (at.bottom() == screen.bottom())
        for box in (at, tabs):
            assert {"left": box.left() == screen.left(), "right": box.right() == screen.right(),
                    "center": abs(box.center().x() - screen.center().x()) <= 1}[side]
        if not closed:
            assert drawer._panel.size() == QSize(720, NARROW_LANDSCAPE_LEAST_HEIGHT)
            # The tabs are on the panel's inner side.
            assert (tabs.top() > at.top()) == (up == "top")
        else:
            assert at.size() == drawer._handle.size()


def test_the_settings_of_earnings_take_the_tiles_place(made, on_a_1080p_screen):  # noqa: F811
    drawer = made("english")
    drawer.set_open_size(replace(LOW, center_lies=True))
    drawer.set_position("bottom_center")
    show(drawer, "earnings", None)
    earnings = drawer.earnings
    tiles = [*earnings._tiles.values()]
    assert all(tile.isVisible() for tile in tiles)
    earnings.gear.click()
    assert earnings.options.isVisible() and not any(tile.isVisible() for tile in tiles)
    drawer.set_position("middle_left")                      # upright there is room for both
    assert earnings.options.isVisible() and all(tile.isVisible() for tile in tiles)
    drawer.set_position("bottom_center")
    earnings.gear.click()
    assert not earnings.options.isVisible() and all(tile.isVisible() for tile in tiles)


def test_start_and_stop_take_the_same_room(made, on_a_1080p_screen):  # noqa: F811
    drawer = made("french")
    drawer.set_open_size(replace(SMALL, center_lies=True))
    drawer.set_position("bottom_center")
    wide = []
    for figures in (EarningsSummary(), EARNED):
        drawer.earnings.show_earnings(STATUS_LIVE, figures)
        show(drawer, "earnings", None)
        wide.append((drawer.earnings.button.text(), drawer.earnings.tree.width()))
    assert wide[0][0] != wide[1][0] and wide[0][1] == wide[1][1]


def test_at_a_side_it_is_the_drawer_it_was(drawer):
    for spot in UPRIGHT:
        drawer.set_position(spot)
        drawer.set_open_size(DrawerSize())
        upright = drawer.geometry()
        drawer.set_open_size(SMALL)
        assert drawer.geometry() == upright and not drawer.lies


# -- the lines the controls are in ------------------------------------------------------------

def box_of(kind, page, wide, tall=20):
    part = kind(page)
    part.sizeHint = lambda: QSize(wide, tall)
    return part


@pytest.fixture
def page(qapp):
    """A page 400 px wide to put parts on, with its margins taken off."""
    widget = QWidget()
    StripBox(widget).setContentsMargins(0, 0, 0, 0)
    widget.resize(400, 200)
    widget.show()
    yield widget
    widget.deleteLater()


def lay(page, plan) -> None:
    """Show all of *page* and have *plan* place it."""
    for part in page.findChildren(QWidget):
        part.show()
    plan.place(page.rect())


def spots(*parts) -> list[tuple[int, int, int]]:
    return [(part.x(), part.y(), part.width()) for part in parts]


def test_groups_share_a_line_until_it_is_full(page):
    a, b, c, d = (box_of(QWidget, page, wide) for wide in (100, 50, 120, 200))
    main = QListWidget(page)
    lay(page, Lines(page, [[a, b], [c], [d]], mains=[main]))
    assert spots(a, b, c, d) == [(0, 0, 100), (106, 0, 50), (172, 0, 120), (0, 26, 200)]
    assert main.geometry() == QRect(0, 52, 400, 148)            # the list gets the rest
    c.hide()
    Lines(page, [[a, b], [c], [d]], mains=[main]).place(page.rect())
    assert spots(d) == [(172, 0, 200)] and main.y() == 26


def test_a_new_line_where_one_is_asked_for(page):
    a, b, end = (box_of(QWidget, page, 60) for _ in range(3))
    lay(page, Lines(page, [[a], None, [b]], mains=[], tucked=[[end]]))
    assert spots(a, b, end) == [(0, 0, 60), (0, 26, 60), (340, 0, 60)]


def test_the_tucked_go_to_the_right_end_of_the_first_line_with_room(page):
    a, b, x, y = (box_of(QWidget, page, wide) for wide in (300, 200, 60, 70))
    lay(page, Lines(page, [[a], [b]], mains=[], tucked=[[x], [y]]))
    assert spots(x, y) == [(254, 26, 60), (330, 26, 70)]
    # With room on none they get one of their own.
    wide = [box_of(QWidget, page, 390) for _ in range(2)]
    lay(page, Lines(page, [[wide[0]]], mains=[], tucked=[[x], [y]]))
    assert spots(x, y) == [(254, 26, 60), (330, 26, 70)]


def test_a_group_too_long_breaks_between_its_units(page):
    parts = [box_of(QWidget, page, 90) for _ in range(6)]
    pairs = [tuple(parts[i:i + 2]) for i in (0, 2, 4)]
    lay(page, Lines(page, [pairs], mains=[]))
    assert spots(*parts) == [(0, 0, 90), (96, 0, 90), (192, 0, 90), (288, 0, 90),
                             (0, 26, 90), (96, 26, 90)]


def test_a_box_takes_what_its_line_leaves_up_to_its_most(page):
    first, box, last = (box_of(QWidget, page, 80), QLineEdit(page), box_of(QWidget, page, 100))
    lay(page, Lines(page, [[first], [Room(box, 60, 150)]], mains=[], tucked=[[last]]))
    across = [(part.x(), part.width()) for part in (first, box, last)]
    assert across == [(0, 80), (96, 150), (300, 100)]
    page.resize(330, 200)
    Lines(page, [[first], [Room(box, 60, 150)]], mains=[], tucked=[[last]]).place(page.rect())
    assert [(part.x(), part.width()) for part in (box, last)] == [(96, 118), (230, 100)]


def test_a_hint_goes_before_a_line_of_the_list_does(page):
    """A box is as wide as what it says while it is empty, but where that takes a line more and
    the list would get too low for it."""
    first, box, main = box_of(QWidget, page, 200), QLineEdit(page), QListWidget(page)
    box.setPlaceholderText("m" * 30)
    hint = Room(box, 60, 60).sizes(hints=True)[0]
    two_lines = 20 + LINE_GAP + box.sizeHint().height() + LINE_GAP
    page.resize(hint + 100, two_lines + LIST_GOOD)
    plan = Lines(page, [[first], [Room(box, 60, 60)]], mains=[main])
    lay(page, plan)
    assert (box.y(), box.width(), main.y()) == (26, hint, 26 + box.height() + LINE_GAP)
    page.resize(hint + 100, two_lines + LIST_GOOD - 1)
    plan.place(page.rect())
    assert box.x() == 216 and 60 <= box.width() == page.width() - 216 < hint
    box.setText("typed")
    assert Room(box, 60, 60).sizes(hints=True) == (hint, hint)  # typing does not move it
    box.setProperty(FILLED_IN, True)
    assert Room(box, 60, 60).sizes(hints=True) == (60, 60)      # but the game's own value does


def test_joined_buttons_are_as_wide_as_the_widest_needs(page):
    row, label = QWidget(page), box_of(QLabel, page, 30)
    buttons = [box_of(QAbstractButtonStub, row, wide) for wide in (40, 70)]
    assert Joined(row, buttons).sizes(True) == (160, 160)
    assert Joined(row, buttons, label).sizes(True) == (196, 196)


class QAbstractButtonStub(QAbstractButton):
    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        pass


def test_what_is_under_the_list_shares_its_width_for_the_least_height(
        windows_font, page):  # noqa: F811
    """A short text beside a long one: each as wide as makes the two of them lowest."""
    short, long, main = QLabel("word " * 14, page), QLabel("word " * 40, page), QListWidget(page)
    for label in (short, long):
        label.setWordWrap(True)
    lay(page, Lines(page, [], mains=[main], under=[short, long]))
    lines = [label.height() // label.fontMetrics().lineSpacing() for label in (short, long)]
    assert max(lines) < long.heightForWidth(184) // long.fontMetrics().lineSpacing()
    assert long.geometry().right() == 399 and max(short.geometry().bottom(),
                                                  long.geometry().bottom()) == 199
    assert main.geometry().bottom() == min(short.y(), long.y()) - LINE_GAP - 1


def test_a_picker_with_its_list_open_hangs_down_and_leaves_what_is_under_it(page):
    first, picker, last, main = (box_of(QWidget, page, 80), box_of(QWidget, page, 80, 190),
                                 box_of(QWidget, page, 390), QListWidget(page))
    lay(page, Lines(page, [[first, picker], [last]], mains=[main]))
    assert (first.y(), picker.y(), picker.height()) == (0, 0, 174)
    assert last.geometry() == QRect(0, 180, 390, 20)
    assert not main.width()                                     # no room for a list now


def test_a_wider_page_has_more_columns_of_its_list(page):
    """Four at most as in a window of its own, but one more for each upright drawer's width past
    that, or a list across a whole screen would be mostly gaps."""
    main = TreeColumns(DrawerTree, page)
    plan = Lines(page, [], mains=[main])
    lay(page, plan)
    for wide, columns in ((720, 2), (1200, 4), (1690, 4), (1700, 5), (2560, 7)):
        plan.place(QRect(0, 0, wide, 200))
        assert main._most == columns, wide


def test_columns_beside_each_other(page):
    """One takes the width the others leave, a part the height its column has left, and what
    comes after None is at the bottom."""
    top, grows, a, b, low, away = (box_of(QWidget, page, 50, tall)
                                   for tall in (30, 10, 20, 40, 50, 20))
    lay(page, Columns(page, [(lambda width: width // 4, [top, grows]), (None, [a, b, None, low])],
                      growing=[grows], away=[away]))
    right = 100 + COLUMN_GAP
    assert [part.geometry() for part in (top, grows, a, b, low)] == [
        QRect(0, 0, 100, 30), QRect(0, 36, 100, 164), QRect(right, 0, 300 - COLUMN_GAP, 20),
        QRect(right, 26, 300 - COLUMN_GAP, 40), QRect(right, 150, 300 - COLUMN_GAP, 50)]
    assert away.size().isEmpty()


def test_a_page_too_tall_for_its_room_squeezes_and_lets_go(page):
    """One way after the other, and last it lays its parts out in lower columns."""
    part, low, saved, turned = box_of(QWidget, page, 50, 100), box_of(QWidget, page, 50), {}, []

    def squeeze(name: str, much: int) -> Squeeze:
        def turn(tight: bool) -> None:
            turned.append((name, tight))
            saved[name] = much if tight else 0
            part.sizeHint = lambda: QSize(50, 74 - sum(saved.values()))
        return Squeeze(turn, lambda: much)
    part.sizeHint = lambda: QSize(50, 74)
    plan = Columns(page, [(None, [part, low])], squeezes=[squeeze("a", 20), squeeze("b", 10)],
                   lower=[(lambda _width: 100, [low]), (None, [part])])
    lay(page, plan)
    for height, tall, beside in ((100, 74, False), (99, 54, False), (80, 54, False),
                                 (79, 44, False), (70, 44, False), (69, 44, True),
                                 (79, 44, False), (99, 54, False), (100, 74, False)):
        turned.clear()
        for _again in range(2):                                 # and never to and fro
            plan.place(QRect(0, 0, 400, height))
        assert (part.height(), part.x() > 0) == (tall, beside), height
        assert len(turned) <= 1
    plan.place(QRect(0, 0, 400, 50))
    turned.clear()
    plan.stop()
    assert turned == [("a", False), ("b", False)]


def test_the_settings_groups_and_the_lines_of_the_longest(page):
    one, two, three = (box_of(QWidget, page, 50, tall) for tall in (60, 30, 50))
    plan = Groups(lambda _width: [([one], 2), ([two, three], 1)])
    lay(page, plan)
    third = (400 - 2 * COLUMN_GAP) // 3
    assert spots(one, two, three) == [(0, 0, 2 * third + COLUMN_GAP),
                                      (2 * (third + COLUMN_GAP), 0, third),
                                      (2 * (third + COLUMN_GAP), 30 + LINE_GAP, third)]
    assert plan.height_for(400) == 80 + LINE_GAP
    two.minimumSizeHint = lambda: QSize(third + 40, 0)          # its texts need more
    plan.place(page.rect())
    assert one.width() == 2 * third + COLUMN_GAP - 40 and two.width() == third + 40

    holder = QWidget(page)
    rows = StripBox(holder)
    rows.setSpacing(4)
    lines = [box_of(QWidget, holder, 40, 20) for _ in range(5)]
    for line in lines:
        rows.addWidget(line)
    halves = Halves(rows)
    lay(page, halves)
    half = (400 - HALVES_GAP) // 2
    assert spots(*lines) == [(0, 0, half), (0, 24, half), (0, 48, half),
                             (half + HALVES_GAP, 0, half), (half + HALVES_GAP, 24, half)]
    assert halves.height_for(400) == 68


def test_a_strip_gives_the_layouts_back(page):
    inner = QWidget(page)
    inside = StripBox(inner)
    turned = []
    plan = Lines(page, [], mains=[], shells=[inner])
    strip = Strip(page, plan, turned=turned.append)
    before = page.layout().minimumSize(), page.layout().sizeHint()
    page.layout().addWidget(inner)
    strip.set_on(True)
    strip.set_on(True)
    assert (page.layout().plan, inside.plan) == (plan, SHELL)
    assert page.layout().minimumSize() == QSize()               # it never holds the drawer open
    strip.set_on(False)
    assert page.layout().plan is inside.plan is None and turned == [True, False]
    assert page.layout().itemAt(0).widget() is inner and before[0] == page.layout().minimumSize()


# -- every tab --------------------------------------------------------------------------------

def modes(name: str) -> tuple:
    return {MINERALS: MINERALS_MODES, "crafting": CRAFTING_MODES}.get(name, (None,))


def show(drawer, name: str, mode) -> QWidget:
    if drawer._current != name:
        drawer.open_section(name)
    if mode:
        getattr(drawer, f"set_{name}_mode")(mode)
    settle()
    return drawer._section_pages[name]


def settle_inside() -> None:
    """A change on one of the Resolver's pages goes up to the tab one part at a time."""
    for _ in range(3):
        settle()


def tablet_page(drawer, page: QWidget) -> str:
    """What the tablet view has of *page*. A row's id is another one each time its list is
    filled, and time goes on."""
    return re.sub(r"\d+", "0", json.dumps(Snapshot(drawer.colors).page_node(page), default=str))


def in_a_list(part: QWidget, page: QWidget) -> bool:
    parent = part.parentWidget()
    while parent is not None and parent is not page:
        if isinstance(parent, (QAbstractScrollArea, QComboBox, QLineEdit)):
            return True
        parent = parent.parentWidget()
    return False


def out_of_place(page: QWidget) -> list[str]:
    """What on *page* is past its edge, lies over something else or has less room than it
    needs. What a list holds scrolls."""
    kinds = (QLabel, QAbstractButton, QLineEdit, QComboBox, QAbstractScrollArea)
    found, places = [], []
    found += [f"{type(part).__name__} is past the edge" for part in page.findChildren(QWidget)
              if part.isVisible() and not part.size().isEmpty() and not in_a_list(part, page)
              and not page.rect().contains(QRect(part.mapTo(page, QPoint()), part.size()))]
    for part in page.findChildren(QWidget):
        if (not isinstance(part, kinds) or not part.isVisible() or in_a_list(part, page)
                or isinstance(part, QLabel) and not part.text() and part.pixmap().isNull()):
            continue
        name = f"{type(part).__name__} {part.text()[:30] if hasattr(part, 'text') else ''}"
        at = QRect(part.mapTo(page, QPoint()), part.size())
        if at.isEmpty():
            if not isinstance(part, QAbstractScrollArea):
                found.append(f"{name} is not to be seen")
            continue
        if isinstance(part, QAbstractButton) and part.minimumSizeHint().width() > part.width() + 1:
            found.append(f"{name} is too narrow")
        if isinstance(part, QLabel) and part.height() < (
                part.heightForWidth(part.width()) if part.wordWrap() else 0):
            found.append(f"{name} is too low")
        if isinstance(part, QLabel) and not part.wordWrap() and (
                part.sizeHint().width() > part.width() + 1):
            found.append(f"{name} is cut off")
        places.append((part, name, at))
    gear, area = getattr(page, "_gear", None), getattr(page, "_scroll", None)
    for (part, name, at), (under, other, there) in combinations(places, 2):
        both = at.intersected(there)
        if (min(both.width(), both.height()) > 2 and {part, under} != {gear, area}
                and not part.isAncestorOf(under) and not under.isAncestorOf(part)):
            found.append(f"{name} lies over {other}")
    if gear is not None and gear.isVisible():       # in the area's corner, but on no reading
        found += [f"the gear lies over {label.text()[:30]}" for label in area.findChildren(QLabel)
                  if label.isVisible() and label.text() and gear.geometry().intersects(
                      QRect(label.mapTo(page, QPoint()), label.size()))]
    return found


@pytest.fixture
def on_a_1080p_screen(monkeypatch):
    """The tests' own is 800 px wide, less than the drawer is as it comes."""
    real = DrawerSize.panel
    monkeypatch.setattr(DrawerSize, "panel",
                        lambda size, spot, _screen, tabs: real(size, spot, SCREEN, tabs))


@pytest.mark.parametrize("look, size", [                        # the second has wide letters
    ("scle", SMALL), ("consolidated", SMALL), ("consolidated", LOW), ("consolidated", USUAL),
    ("consolidated", WIDE),
], ids=["small", "small-wide letters", "low", "usual", "wide"])
@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_every_tab_fits(made, on_a_1080p_screen, language, look, size):  # noqa: F811
    drawer = made(language, look)
    drawer.set_open_size(size)
    drawer.set_position("top_left")
    for group in drawer.settings_page.groups:
        group.set_open(True)
    wrong = {}

    def look_at_all(when: str) -> None:
        for name in (*SECTION_ICONS, *LAST_TABS):
            for mode in modes(name):
                page = show(drawer, name, mode)
                wrong[when, name, mode] = out_of_place(page)
        settings = page._area.widget()                          # the last one, and it scrolls
        wrong[when, SETTINGS_TAB, "in it"] = out_of_place(settings)

    look_at_all("with nothing on them")
    fill(drawer)
    # With its graph, and the net of a good trader's day.
    drawer.earnings.show_earnings(STATUS_LIVE, replace(EARNED, earned=99_999_999))
    look_at_all("filled")
    drawer.earnings.net_per_hour.setChecked(True)
    drawer.earnings.gear.setChecked(True)
    wrong["with the net per hour and the settings", "earnings", None] = out_of_place(
        show(drawer, "earnings", None))
    drawer.earnings.gear.setChecked(False)
    drawer.commodity.set_telemetry("Levski", "Hull A", 184_250)
    wrong["the game's", "commodity", None] = out_of_place(show(drawer, "commodity", None))
    drawer.set_telemetry(STATUS_OFF, None)
    for name in ("ship", "player", "info"):
        wrong["telemetry off", name, None] = out_of_place(show(drawer, name, None))
    assert drawer._panel.width() == size.lying_width
    assert {where: what for where, what in wrong.items() if what} == {}


@pytest.mark.parametrize("size", [SMALL, LOW], ids=["small", "low"])
@pytest.mark.parametrize("language", LAYOUT_LANGUAGES)
def test_a_loadout_with_three_lasers_fits_as_low_as_it_gets(
        made, mining_parts, on_a_1080p_screen, language, size):  # noqa: F811
    drawer = made(language)
    drawer.set_open_size(replace(size, center_lies=True))
    drawer.set_position("bottom_center")
    drawer.set_mining_parts(mining_parts)
    page, rock = show(drawer, MINERALS, "break"), drawer.break_section
    for name, value in (("mass", "42000"), ("resistance", "31"), ("instability", "60")):
        rock._fields[name].setText(value)
    # While it is low, so that two more heads come up in a page squeezed already.
    rock._ship_pick.setCurrentIndex(rock._ship_pick.findData("ARGO_MOLE"))
    laser = max(mining_parts.lasers_for(2), key=lambda one: one.slots)
    modules = [module.key for module in mining_parts.module_list()][:laser.slots]
    rock._set_loadout([{"laser": laser.key, "modules": modules}] * 3)
    settle_inside()
    assert len(rock._pick_widgets) == 3 and out_of_place(page) == []
    assert len({label.y() for _icon, label in rock._heads}) == 1
    for _icon, label in rock._heads:                            # a longer name than any there is
        label.setText("Head number 1\n12,345")
    settle_inside()
    assert out_of_place(page) == []
    rock.refresh()
    settle_inside()
    on_tablet = tablet_page(drawer, page)
    drawer.set_position("middle_left")
    settle_inside()
    assert tablet_page(drawer, page) == on_tablet
    drawer.set_position("bottom_center")
    rock._stack.setCurrentIndex(1)
    settle_inside()
    assert out_of_place(page) == []
    boxes = [box for box, _modules in rock._pick_widgets]
    assert len({box.mapTo(page, QPoint()).y() for box in boxes}) == 1       # side by side
    assert len({box.mapTo(page, QPoint()).x() for box in boxes}) == 3


def test_earnings_before_a_session_says_so_at_the_top(made, on_a_1080p_screen):  # noqa: F811
    """Its card is as high as the page, with nothing in the graph's place yet."""
    drawer = made("english")
    drawer.set_open_size(WIDE)
    drawer.set_position("top_left")
    page = show(drawer, EARNINGS_TAB, None)
    page.show_earnings(STATUS_OFF, EarningsSummary())
    settle()
    lines = [label.geometry() for label in (page._net_caption, page._net, page._message)]
    assert lines[-1].bottom() < page._card.height() / 2
    assert all(below.top() - above.bottom() < 10 for above, below in zip(lines, lines[1:]))


def test_the_gear_makes_way_for_the_readings(made):  # noqa: F811
    """It is in the corner while the last column leaves that free, and beside them all where it
    does not, but where they would have to scroll for that."""
    drawer = made("english")
    drawer.set_open_size(SMALL)
    drawer.set_position("top_center")
    ship = show(drawer, "ship", None)
    plan, blocks, room = ship.layout().plan, ship._body, QRect(0, 0, 906, 200)
    free = room.height() - ship._gear.sizeHint().height()
    for last, narrower, over in (
            (free, free, True), (free + 1, room.height(), False), (free + 1, 999, True)):
        blocks.heights = lambda width, last=last, narrower=narrower: [0] * (
            len(blocks.shown()) - 1) + [last if width > (906 - GEAR_ROOM) // 2 else narrower]
        plan.place(QRect(room))
        gear, area = ship._gear.geometry(), ship._scroll.geometry()
        assert gear.right() == room.right() and room.contains(area) and blocks.columns == 2
        assert (area == room and gear.bottom() == room.bottom()) if over else (
            gear.top() == room.top() and gear.left() > area.right())


def test_a_reading_that_comes_and_goes_moves_no_columns(made):  # noqa: F811
    """A tab goes on in one more column where a new reading takes it, and stays there as that
    goes again."""
    drawer = made("english")
    drawer.set_open_size(SMALL)
    drawer.set_position("top_center")
    ship = show(drawer, "ship", None)
    plan, blocks, took = ship.layout().plan, ship._body, []
    blocks.least_width = lambda: 278
    shown = len(blocks.shown())
    low, high = (200 // -(-shown // columns) - 8 for columns in (2, 3))
    assert high > low
    for tall in (low, high, low, high):
        blocks.heights = lambda _width, tall=tall: [tall] * shown
        plan.place(QRect(0, 0, 906, 200))
        took.append(blocks.columns)
    assert took == [2, 3, 3, 3]
    ship.resize(ship.width() + 1, ship.height())                # another size, looked at anew
    blocks.heights = lambda _width: [low] * shown
    plan.place(QRect(0, 0, 906, 200))
    assert blocks.columns == 2


# -- and back ---------------------------------------------------------------------------------

def geometry(page: QWidget) -> dict:
    """Where each part that shows is. (Their order is no matter: it is what lies on top.)"""
    return {part: QRect(part.mapTo(page, QPoint()), part.size())
            for part in page.findChildren(QWidget) if part.isVisibleTo(page)}


@pytest.mark.parametrize("size", [SMALL, LOW], ids=["small", "low"])
def test_upright_again_nothing_has_moved(made, on_a_1080p_screen, size):  # noqa: F811
    """Each tab as it was before, down to a list's columns, and the tablet view the same page
    all along."""
    drawer = made("english")
    fill(drawer)
    drawer.set_position("top_left")
    drawer.set_open_size(DrawerSize(side=100))

    def read(tablet: bool) -> dict:
        found = {}
        for name in SECTION_ICONS:
            for mode in modes(name):
                page = show(drawer, name, mode)
                found[name, mode] = tablet_page(drawer, page) if tablet else geometry(page)
        return found

    read(False)                             # shown once, a tab can be narrower until it is resized
    drawer.set_open_size(DrawerSize())
    before, on_tablet = read(False), read(True)
    drawer.set_open_size(size)
    lying = read(False)
    assert {where for where in before if before[where] == lying[where]} <= {
        (name, None) for name in ("flight", "mining", "salvage", "foot")}
    assert read(True) == on_tablet
    drawer.set_open_size(DrawerSize())
    assert read(False) == before


def test_a_tab_of_its_own_stands_up(made):  # noqa: F811
    drawer = made("english")
    drawer.set_open_size(SMALL)
    drawer.set_position("bottom_right")
    page = show(drawer, "commodity", None)
    assert page.layout().plan is not None
    drawer.detach_section("commodity", QRect(50, 50, 420, 500))
    settle()
    assert page.layout().plan is None and page._panes.side.layout().plan is None
    drawer.set_position("middle_left")                          # turned meanwhile
    drawer.set_position("bottom_right")
    assert page.layout().plan is None
    drawer.attach_section("commodity")
    assert page.layout().plan is not None
    assert out_of_place(show(drawer, "commodity", None)) == []


# -- the option -------------------------------------------------------------------------------

@pytest.fixture(params=[OverlayTab, SettingsPage])
def place(request, qapp):
    """The two places that have it: the tick, and what announces a change."""
    widget = request.param()
    if isinstance(widget, OverlayTab):
        widget.tick, widget.said = widget._landscape, widget.options_changed
        widget.move_to = widget._on_position_picked
    else:
        widget.changed.connect(widget.refresh)                  # as the window has it
        widget.tick, widget.said = widget.ticks["landscape"], widget.changed
        picker = widget.pickers["drawer_position"]
        widget.move_to = lambda spot: picker.setCurrentIndex(picker.findData(spot))
    yield widget
    widget.deleteLater()


def test_the_tick_is_the_one_for_where_it_docks(place):
    said = []
    place.said.connect(lambda: said.append(
        AppSettings.get_sco_landscape(AppSettings.get_sco_drawer_position())))
    assert not place.tick.isEnabled() and not place.tick.isChecked()    # it comes at middle right
    assert place.tick.text() == "Landscape"

    def shown() -> list[bool]:
        """What it says at each place, with nothing saved by going there."""
        found = []
        for spot in LYING:
            place.move_to(spot)
            assert place.tick.isEnabled(), spot
            found.append(place.tick.isChecked())
        return found

    assert shown() == [False, True, False] * 2
    said.clear()
    place.tick.setChecked(True)                                         # at the bottom right
    assert said == [True] and shown() == [True] * 6
    place.move_to("top_center")
    place.tick.setChecked(False)
    assert shown() == [True, False, True] * 2
    place.move_to("middle_left")
    assert not place.tick.isEnabled() and not place.tick.isChecked()


def test_the_sliders_and_reset_are_for_the_drawer_as_it_stands(place):
    controls = place.size_controls

    def shown() -> tuple:
        return tuple((slider.minimum(), slider.maximum(), slider.value())
                     for slider in (controls.height, controls.width))

    place.move_to("top_right")
    assert shown() == ((25, 100, 70), (280, 680, 340))
    place.tick.setChecked(True)
    assert shown() == ((10, 100, 25), (720, 1800, 960)) and not controls.reset.isEnabled()
    controls.height.setValue(40)
    controls.width.setValue(1200)
    assert DrawerSize.saved() == controls.size() == DrawerSize(340, 70, 50, True, True, 1200, 40)
    place.move_to("middle_left")
    assert shown() == ((25, 100, 70), (280, 680, 340))
    controls.width.setValue(500)
    place.move_to("bottom_center")
    assert shown() == ((10, 100, 40), (720, 1800, 1200))
    controls.reset.click()
    assert DrawerSize.saved() == DrawerSize(500, 70, 50, True, True, 960, 25)


def test_no_size_beside_the_sliders_is_cut_off(windows_font, place):  # noqa: F811
    place.move_to("top_center")
    place.resize(1500, 900)
    place.show()
    controls = place.size_controls
    values = {controls.height: controls.height_value, controls.width: controls.width_value}
    for slider, value in values.items():
        for at in range(slider.minimum(), slider.maximum() + 1, slider.singleStep()):
            slider.setValue(at)
            assert str(at) in value.text()
            assert value.fontMetrics().horizontalAdvance(value.text()) <= value.sizeHint().width()
    settle()
    assert all(value.width() >= value.sizeHint().width() for value in values.values())
    place.hide()


def test_the_tab_greys_it_out_without_the_drawer(qapp):
    AppSettings.set_sco_drawer_position("top_center")
    tab = OverlayTab()
    assert tab._landscape.isEnabled()
    tab._checks[AppSettings.SCO_DRAWER].setChecked(False)
    assert not tab._landscape.isEnabled()
    tab.deleteLater()


@pytest.mark.parametrize("spot", ["top_left", "bottom_center", "bottom_right"])
def test_the_picture_shows_it_where_it_docks(qapp, spot):
    picture, real = ScreenPicture(), PictureDrawer()
    picture.show_settings(position=spot, opacity=70, size="medium", area=DEFAULT_AREA,
                          tabs=(MINERALS,), decoder=True, drawer=True, drawer_size=DrawerSize(
                              corner_lies=True))
    assert picture.wants_real()                                 # no hand draws that one
    picture.real = real
    drawn = picture._real_drawer(drawer_edge(spot, True), 1080).deviceIndependentSize().toSize()
    assert abs(drawn.width() - 960) <= 1
    assert abs(drawn.height() - 270 - round(22 * ScreenPicture.TABS_LARGER)) <= 1
    real.deleteLater()


def test_every_place_follows_the_others(tmp_path, monkeypatch):
    from tests.gui_window import build_main_window, retire_main_window
    window = build_main_window(tmp_path, monkeypatch, AppSettings.UI_MODE_ADVANCED)
    try:
        AppSettings.set_sco_option("drawer_settings", True)
        AppSettings.set_sco_drawer_position("bottom_left")
        window._ready_sco_overlay()
        window._apply_sco_options()
        tab, drawer = window.overlay_tab, window._sco_overlay.drawer
        page = drawer.settings_page
        assert not drawer.lies
        tab.refresh_settings()
        tab._landscape.setChecked(True)
        assert drawer.lies and page.ticks["landscape"].isChecked()
        assert page.size_controls.width.value() == 960
        page.size_controls.height.setValue(60)
        assert tab.size_controls.height.value() == 60 and drawer._open_size.lying_height == 60
        page.ticks["landscape"].setChecked(False)
        assert not drawer.lies and not tab._landscape.isChecked()
        assert tab.size_controls.width.value() == 340
    finally:
        retire_main_window(window)


def test_a_theme_leaves_it_lying(made):  # noqa: F811
    drawer = made("english")
    drawer.set_open_size(SMALL)
    drawer.set_position("top_right")
    drawer.apply_colors(OverlayColors.for_theme("drake"))
    drawer.retranslate_ui()
    QApplication.processEvents()
    assert out_of_place(show(drawer, "ship", None)) == [] and drawer.lies
