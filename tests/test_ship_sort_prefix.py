"""What stands in front of a favorite ship's name (``ship_sort_prefix``): reading
it back, whatever wrote it, and putting it there so the game lists the ships in
the player's order."""
import itertools
from types import SimpleNamespace

import pytest

from src.utils.ship_sort_prefix import (
    MARKER, MARKERS, NUMBER, SPACES, fronts, is_favorite, sorts_as, split_ship_name,
)

pytestmark = pytest.mark.unit


def _split(text, markers="*", stock="Gladius"):
    ship = SimpleNamespace(custom_value=text, original_value=stock)
    found = split_ship_name(text, markers, stock)
    assert is_favorite(ship, markers) == found[0]
    return found


class TestReading:
    @pytest.mark.parametrize("text, front, name", [
        ("*Gladius", "*", "Gladius"), (" Gladius", " ", "Gladius"),
        ("   Gladius", "   ", "Gladius"),
        ("01-Gladius", "01-", "Gladius"), ("142-Gladius", "142-", "Gladius"),
        # What versions before 5.0.0 wrote, by a marker or a space.
        ("*01-Gladius", "*01-", "Gladius"), (" 01-Gladius", " 01-", "Gladius"),
        ("*", "*", ""), ("05-", "05-", ""),
    ])
    def test_a_favorite(self, text, front, name):
        assert _split(text) == (True, front, name)

    @pytest.mark.parametrize("text", [
        "", "Gladius", "1-Gladius", "05Gladius", "+Gladius",
        # Names that start with digits (#142), and a player's own like them.
        "300i", "890 Jump", "85X", "990", "890-Jump"])
    def test_no_favorite(self, text):
        assert _split(text) == (False, "", text)

    def test_a_marked_ship_keeps_the_digits_of_its_name(self):
        assert _split("*300i")[2] == "300i"
        assert _split("*05-300i")[2] == "300i"

    def test_every_marker_reads_back(self):
        """And takes nothing from a number. None is a digit or a letter, which a
        name can start with."""
        assert (MARKERS[0], MARKERS[-1], len(MARKERS)) == ("!", "@", 22)
        for marker in MARKERS:
            assert _split(f"{marker}Gladius", marker) == (True, marker, "Gladius")
            assert _split("01-Gladius", marker) == (True, "01-", "Gladius")

    def test_more_than_one_marker_counts(self):
        """The one picked now, and those that names from before can have."""
        for text in ("!Gladius", "*Gladius", "*01-Gladius"):
            assert _split(text, "!*")[2] == "Gladius"

    @pytest.mark.parametrize("digit, text, stock, front", [
        ("3", "3Gladius", "Gladius", "3"), ("3", "3My Gladius", "Gladius", "3"),
        ("4", "405-Gladius", "Gladius", "405-"), ("3", " 3Gladius", "Gladius", " 3"),
        ("3", "3300i", "300i", "3"), ("3", "3300i Mine", "300i", "3"),
        ("3", "3F8C Mine", "Anvil F8C", "3"),
        # The digit is the name's own.
        ("3", "300i Mine", "300i", ""), ("3", "300i Mine", "Origin 300i", ""),
        ("8", "890-Jump", "890 Jump", ""), ("8", "85X", "", ""),
        ("3", "3rd Gladius", "Gladius", ""), ("3", "3 Gladius", "Gladius", ""),
        ("3", "3", "Gladius", ""), ("3", "3iGladius", "Gladius", ""), ("8", "8Mine", "9T", ""),
        ("3", "  300i Mine", "300i", "  "),
    ])
    def test_a_digit_that_an_older_version_had_as_the_marker(self, digit, text, stock, front):
        """A marker in front of the ship's name, and never a part of it."""
        assert _split(text, "*" + digit, stock) == (bool(front), front, text[len(front):])


def _listed(names, style, marker="*"):
    """What the game's list makes of *names*, the favorites from the top."""
    texts = [front + name for front, name in zip(fronts(names, style, marker), names)]
    return [split_ship_name(text, marker, "")[2] for text in sorted(texts, key=sorts_as)]


class TestWriting:
    SHIPS = ["RSI Galaxy", "anvil Asgard", "300i", "MISC Prospector"]

    @pytest.mark.parametrize("style", [NUMBER, SPACES])
    def test_every_order_is_the_games(self, style):
        for names in map(list, itertools.permutations(self.SHIPS)):
            assert _listed(names, style) == names

    def test_by_number(self):
        assert fronts(["B", "A"], NUMBER, "*") == ["01-", "02-"]

    def test_a_hundred_numbers_have_three_digits(self):
        """Or 100 would stand between 10 and 11."""
        names = [f"Ship {n}" for n in range(100)]
        assert fronts(names, NUMBER, "*")[::99] == ["001-", "100-"]
        assert _listed(names, NUMBER) == names
        assert fronts(names[1:], NUMBER, "*")[-1] == "99-"

    def test_by_marker(self):
        assert fronts(["A", "B"], MARKER, "!") == ["!", "!"]

    @pytest.mark.parametrize("names, spaces", [
        (["A", "B", "C"], [1, 1, 1]), (["B", "A", "C"], [2, 1, 1]), (["C", "B", "A"], [3, 2, 1]),
        (["A", "C", "B"], [2, 2, 1]), (["a", "B"], [1, 1]), (["A", "A"], [1, 1]), ([], [])])
    def test_as_few_spaces_as_the_order_needs(self, names, spaces):
        assert [len(front) for front in fronts(names, SPACES, "*")] == spaces
