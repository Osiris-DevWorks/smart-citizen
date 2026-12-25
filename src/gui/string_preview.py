"""How a string reads in game, as HTML for the String Editor's preview.

Turns the raw loc-string format the game reads into styled HTML that mirrors
the in-game feel. Patterns:

  ``\\n``            line break (a backslash and an n in the string)
  ``<EM3>X</EM3>``  block-level heading (section dividers)
  ``<EM4>X</EM4>``  inline emphasis (stats / tag values)
  ``~mission(Foo)`` greyed placeholder [Foo] (game substitutes at runtime)

Escape first, then substitute against the escaped tags so raw text containing
< or & can't break rendering. Qt-free.
"""
from __future__ import annotations

import html
import re

from src.utils.i18n import tr
from src.utils.string_groups import LINE_BREAK, MISSION_TOKEN_RE

# What the game marks with EM4, on a dark background and on a light one, and
# what stands in the place of a token.
_HIGHLIGHT, _HIGHLIGHT_ON_LIGHT = "#4a9eff", "#0b5cad"
TOKEN_COLOR = "#888888"
_EM3_RE = re.compile(r"&lt;EM3&gt;(.*?)&lt;/EM3&gt;", re.DOTALL)
_EM4_RE = re.compile(r"&lt;EM4&gt;(.*?)&lt;/EM4&gt;", re.DOTALL)


def highlight_color(light: bool) -> str:
    """The color of what the game highlights, for a *light* theme or a dark one."""
    return _HIGHLIGHT_ON_LIGHT if light else _HIGHLIGHT


def rendered(raw: str, light: bool = False) -> str:
    """*raw* as the game draws it."""
    # Literal backslash-n in the INI → actual line break. Handle the escape
    # sequence as two characters, not a Python newline — the parser reads
    # lines verbatim.
    text = html.escape(raw).replace(LINE_BREAK, "<br>")
    text = _EM3_RE.sub(r'<span style="text-decoration:underline;">\1</span>', text)
    text = _EM4_RE.sub(
        rf'<span style="font-weight:bold;color:{highlight_color(light)};">\1</span>', text)
    return MISSION_TOKEN_RE.sub(
        rf'<span style="color:{TOKEN_COLOR};font-style:italic;">[\1]</span>', text)


def preview_html(
    raw: str, title: str = "", stamp: str | None = None, light: bool = False,
) -> str:
    """The preview of *raw*, under *title* when it is the text of something
    that has one, as a contract's is, for a *light* theme or a dark one.

    If *stamp* is provided, append it to the raw value with two literal line
    breaks first, so the preview shows the same trailing version stamp that
    will be written to the game's global.ini at apply-time. Purely cosmetic on
    this side — the stamp is never persisted into user.ini or the entry, just
    rendered here to give users a faithful in-app preview of what the in-game
    text will look like.
    """
    if stamp:
        raw = (raw or "") + LINE_BREAK * 2 + stamp
    body = (rendered(raw, light) if raw else
            f"<em style='color:{TOKEN_COLOR};'>{tr('strings_tab.preview_empty')}</em>")
    head = (f'<div style="font-size:15pt;margin-bottom:10px;">{rendered(title, light)}</div>'
            if title else "")
    return ('<div style="font-family:Segoe UI,sans-serif;font-size:10pt;line-height:1.4;">'
            f"{head}<div>{body}</div></div>")


def ship_list_html(names: list, picked: int, accent: str, back: str, picked_back: str) -> str:
    """The top of the in-game ship list: *names* in the order it has them, the
    one at *picked* standing out, in the colors given."""
    rows = "".join(
        f'<tr><td width="3" bgcolor="{accent if i == picked else back}"></td>'
        f'<td bgcolor="{picked_back if i == picked else back}" style="padding:6px 10px;">'
        f"{rendered(name)}</td></tr>"
        for i, name in enumerate(names))
    return ('<table width="100%" cellspacing="3" cellpadding="0" style="font-family:'
            f'Segoe UI,sans-serif;font-size:11pt;">{rows}</table>')
