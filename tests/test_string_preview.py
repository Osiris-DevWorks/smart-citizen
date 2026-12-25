"""How a string reads in game, for the String Editor's preview (4.0.1)."""
import pytest

from src.gui.string_preview import highlight_color, preview_html, rendered, ship_list_html
from src.utils.i18n import set_language

pytestmark = pytest.mark.unit


def test_the_games_codes_become_what_they_mean():
    assert rendered("One\\nTwo") == "One<br>Two"
    assert rendered("<EM3>REWARDS</EM3>") == (
        '<span style="text-decoration:underline;">REWARDS</span>')
    assert rendered("<EM4>Rep:</EM4> 5") == (
        f'<span style="font-weight:bold;color:{highlight_color(False)};">Rep:</span> 5')
    assert ">[Location]</span>" in rendered("At ~mission(Location|Address).")


def test_text_that_looks_like_html_stays_text():
    assert rendered("a < b & <b>c</b>") == "a &lt; b &amp; &lt;b&gt;c&lt;/b&gt;"
    assert "<img" not in preview_html("x", title="<img src='y'>")


def test_a_light_theme_gets_a_blue_that_can_be_read_on_it():
    assert highlight_color(True) != highlight_color(False)
    html = preview_html("<EM4>a</EM4>", title="<EM4>b</EM4>", light=True)
    assert html.count(highlight_color(True)) == 2 and highlight_color(False) not in html


def test_a_title_stands_over_its_text():
    html = preview_html("The text", title="The title")
    assert html.index("The title") < html.index("The text")
    assert preview_html("The text").count("<div") == 2     # the whole, and the text


def test_a_stamp_ends_the_text():
    assert "The text<br><br>[Edited]" in preview_html("The text", stamp="[Edited]")


def test_a_string_with_no_text_says_so_in_the_apps_language(english_ui):
    """It said so in English on every language."""
    assert ">(empty)</em>" in preview_html("")
    set_language("german")
    assert ">(leer)</em>" in preview_html("") and "(empty)" not in preview_html("")


def test_the_ship_list_marks_the_one_picked():
    html = ship_list_html(["*01-Gladius", "*Carrack"], 1, "#111111", "#222222", "#333333")
    first, second = html.split("</tr>")[:2]
    assert "*01-Gladius" in first and "#333333" not in first and "#111111" not in first
    assert "*Carrack" in second and "#333333" in second and "#111111" in second
