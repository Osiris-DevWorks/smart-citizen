"""4.1.0: the shield ring on the tablet's Ship tab. Each face's percent stands
clear of the ring, at the sides too, where "100 %" is wide, and the ring's box
has the room for it. The page's own ``rose()`` from tablet.js, run in Qt's
JavaScript engine on the arcs the drawer's ``ShieldRose`` hands it."""
import json
import math
import re

import pytest

from src.gui import sco_tablet
from src.gui.sco_telemetry import ShieldRose

pytestmark = [pytest.mark.unit]

RING = 29.5                     # its outer edge: a radius of 27 and half the 5 wide line
# The room "100 %" takes at the page's font size 5: 13.7 wide in Segoe UI, and
# a little more here for a tablet's own font.
WIDE, HIGH = 15, 6.7

# Just enough of a page for rose() to draw on.
FAKE_PAGE = """
var made = (name, attrs = {}) => ({ name, attrs, kids: [], textContent: "",
  setAttribute(key, value) { this.attrs[key] = value; },
  append(...kids) { this.kids.push(...kids); } });
var document = { createElementNS: (ns, name) => made(name) };
var el = made;
"""


@pytest.fixture
def draw(qapp):
    """``draw(4)``: the box ``rose()`` draws for a ship with four faces."""
    from PyQt6.QtQml import QJSEngine

    script = sco_tablet.page_files()["/tablet.js"].decode("utf-8")
    source = re.search(r"^    (rose\(node\) \{.*?^    \}),", script, re.MULTILINE | re.DOTALL)
    engine = QJSEngine()
    loaded = engine.evaluate(f"{FAKE_PAGE} var DRAW = {{ {source.group(1)} }};")
    assert not loaded.isError(), loaded.toString()

    def drawn(faces):
        widget = ShieldRose()
        widget.set_faces((1.0,) * faces)
        node = {"arcs": [[start, span, face, "#64b5f6"]
                         for (start, span), face in zip(widget.arcs(), widget.faces)],
                "color": "#ffffff"}
        box = engine.evaluate(f"JSON.stringify(DRAW.rose({json.dumps(node)}))")
        assert not box.isError(), box.toString()
        return json.loads(box.toString())

    return drawn


def _svg(box):
    [svg] = [kid for kid in box["kids"] if kid["name"] == "svg"]
    return svg


# The game's shields are a bubble (one face) or quadrants (four). Two is here
# because the ring draws any number, and two have no percent at a side.
@pytest.mark.parametrize("faces", [1, 2, 4])
def test_every_percent_is_clear_of_the_ring_and_inside_its_box(draw, faces):
    svg = _svg(draw(faces))
    left, top, width, height = map(float, svg["attrs"]["viewBox"].split())
    percents = [kid for kid in svg["kids"] if kid["name"] == "text"]
    assert [percent["textContent"] for percent in percents] == ["100 %"] * faces
    for percent in percents:
        x, y = float(percent["attrs"]["x"]), float(percent["attrs"]["y"])
        # How far the nearest part of the text is from the middle of the ring.
        nearest = math.hypot(max(abs(x - 40) - WIDE / 2, 0), max(abs(y - 40) - HIGH / 2, 0))
        assert nearest > RING + 1
        assert left <= x - WIDE / 2 and x + WIDE / 2 <= left + width
        assert top <= y - HIGH / 2 and y + HIGH / 2 <= top + height


def test_only_a_ship_with_side_shields_gets_a_wider_box(draw):
    """The others keep the square one, and the style sheet gives the box the
    shape the picture has, or the ring would be drawn small inside it."""
    assert {faces: draw(faces)["attrs"]["style"] for faces in (1, 2, 4)} == {
        1: "--wide: 1", 2: "--wide: 1", 4: "--wide: 1.2"}
    _, _, width, height = map(float, _svg(draw(4))["attrs"]["viewBox"].split())
    assert width / height == pytest.approx(1.2)
    [(_, base)] = [rule for rule in _box_rules() if rule[0] == ".rosebox"]
    assert "aspect-ratio: var(--wide);" in base


def _box_rules():
    """The style sheet's rules for the ring's box, as (selector, declarations)."""
    css = sco_tablet.page_files()["/tablet.css"].decode("utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    return [(selector.strip(), body)
            for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            for selector in selectors.split(",") if selector.strip().endswith(".rosebox")]


def test_a_layout_sizes_the_ring_and_not_its_box():
    """Only the base rule sets the box's width, from the ring's size and the
    room for the percents. A layout that set the width itself would draw the
    ring of a ship with side shields smaller, to fit the percents into it."""
    rules = _box_rules()
    assert len(rules) > 1
    sized = [selector for selector, body in rules if re.search(r"(?<![\w-])width:", body)]
    assert sized == [".rosebox"]
    assert all("--ring:" in body for _, body in rules)
