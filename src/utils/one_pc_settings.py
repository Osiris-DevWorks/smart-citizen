"""The settings that belong to one PC and still come back from a backup (#747).

Export Settings and Smart Sync leave out what belongs to one PC
(``AppSettings.PROFILE_EXCLUDE_KEYS``): the game telemetry switch adds lines to
the game's user.cfg, the tablet view opens a port, the game controls send the
game something, and window places fit one set of screens. Smart Sync never
shares any of it. But a backup is mostly restored on the PC it was made on,
into a fresh portable folder, so Export Settings saves these in a file of their
own in the zip (``settings_profile.ONE_PC_NAME``), and Import Settings asks
about each group before it brings one back
(``src/gui/import_settings_dialog.py``).

A group is in a backup only when it has something to bring back: telemetry and
the tablet view when they were on, the layout when there was one. A switch that
was off in the backup is left as it is here. So an import turns nothing off, and
an empty group never takes what this PC has.

Not in here on purpose: a pasted telemetry passphrase (a key to the player's
game, and backups get shared), the data and cache folders, the main window's
place, and what is Smart Sync's own.

Qt-free.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable

from src.utils.sco_layouts import dump_layouts, parse_detached, parse_layouts, with_layout
from src.utils.sco_scan_area import DEFAULT_AREA, parse_area
from src.utils.settings import AppSettings
from src.utils.window_placement import decode_record

logger = logging.getLogger(__name__)

TELEMETRY = "telemetry"
TABLET = "tablet"
LAYOUT = "layout"
GROUPS = (TELEMETRY, TABLET, LAYOUT)        # the order Import Settings asks in

# Each group's switches, its own first: with that one off there is no group.
SWITCHES = {
    TELEMETRY: (AppSettings.SCO_READ_TELEMETRY, AppSettings.SCO_GAME_CONTROLS),
    TABLET: (AppSettings.SCO_TABLET_VIEW, AppSettings.SCO_TABLET_CONTROLS),
}
# What the layout group holds, all of it kept as text, and whether a text says
# anything. A saved state with no tab in it, say, is nothing to bring back.
_LAYOUT_SAYS = {
    AppSettings.SCO_DETACHED_TABS: lambda text: bool(parse_detached(text).tabs),
    AppSettings.SCO_TAB_LAYOUTS: lambda text: bool(parse_layouts(text)),
    AppSettings.SCO_SCAN_AREA: lambda text: parse_area(text) != DEFAULT_AREA,
    AppSettings.STRING_COLUMN_WIDTHS: lambda text: bool(AppSettings.parse_sizes(text)),
    AppSettings.STRING_EDITOR_SPLIT: lambda text: bool(AppSettings.parse_sizes(text)),
    AppSettings.STRING_NAME_WIDTH: lambda text: bool(AppSettings.parse_sizes(text)),
}
# Where and how the Arrange buttons put the undocked tabs, and the screen the
# drawer docks to, and whether a text is of that kind. They go with a layout but
# are none by themselves.
_LAYOUT_WITH = {
    AppSettings.SCO_ARRANGE_SCREEN: bool,
    AppSettings.SCO_ARRANGE_MODE: bool,
    AppSettings.SCO_DRAWER_SCREEN: lambda text: decode_record(text) is not None,
}
KEYS = frozenset({*_LAYOUT_SAYS, *_LAYOUT_WITH,
                  *(key for keys in SWITCHES.values() for key in keys)})


def checked(raw: Any) -> dict[str, dict[str, Any]]:
    """``{group: {setting: value}}`` with only what this version knows and what
    a group needs to be one. A backup is a file from anywhere: what is not of
    the kind its setting holds is left out. Never raises."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for group, keys in SWITCHES.items():
        values = raw.get(group)
        if isinstance(values, dict) and values.get(keys[0]) is True:
            out[group] = {key: values.get(key) is True for key in keys}
    values = raw.get(LAYOUT)
    if isinstance(values, dict):
        texts = {key: text for key, text in values.items() if isinstance(text, str) and text}
        layout = {key: texts[key] for key, says in _LAYOUT_SAYS.items()
                  if key in texts and says(texts[key])}
        if layout:
            out[LAYOUT] = {**layout, **{key: texts[key] for key, fits in _LAYOUT_WITH.items()
                                        if key in texts and fits(texts[key])}}
    return out


def collect() -> dict[str, dict[str, Any]]:
    """What this PC has of each group, for Export Settings."""
    backend = AppSettings.settings()
    raw: dict[str, dict[str, Any]] = {
        group: {key: bool(backend.value(key, False, type=bool)) for key in keys}
        for group, keys in SWITCHES.items()
    }
    raw[LAYOUT] = {key: str(backend.value(key, "", type=str) or "")
                   for key in (*_LAYOUT_SAYS, *_LAYOUT_WITH)}
    return checked(raw)


def has_game_controls(one_pc: dict[str, dict[str, Any]]) -> bool:
    """Whether the telemetry group brings the game controls with it."""
    return bool(one_pc.get(TELEMETRY, {}).get(AppSettings.SCO_GAME_CONTROLS))


def tablet_gets_controls(one_pc: dict[str, dict[str, Any]], picked: Iterable[str]) -> bool:
    """Whether a tablet can use the game controls once the *picked* groups are
    back: its own switch, the game controls and telemetry are each on, from the
    backup or because they are on here."""
    telemetry = TELEMETRY in one_pc and TELEMETRY in picked
    return bool(
        (one_pc.get(TABLET, {}).get(AppSettings.SCO_TABLET_CONTROLS)
         or AppSettings.get_sco_tablet_controls())
        and (telemetry or AppSettings.get_sco_read_telemetry())
        and ((telemetry and has_game_controls(one_pc)) or AppSettings.get_sco_game_controls()))


def bring_back(one_pc: dict[str, dict[str, Any]], picked: Iterable[str]) -> list[str]:
    """Put the *picked* groups of a backup (as :func:`checked` gives them) into
    this PC's settings, and say which came back.

    A switch that was off in the backup stays as it is here: the question names
    what an import turns on, and says of nothing that it goes off. Saved layouts
    are added to the ones here, the backup's in place of one by the same name. A
    tablet's own switch for the game controls is left as it is when the
    controls stay off: the player was told of a tablet without them, and it would
    let one use them the day they are turned on.
    """
    picked = [group for group in GROUPS if group in one_pc and group in set(picked)]
    with_controls = tablet_gets_controls(one_pc, picked)     # as it stands before anything changes
    backend = AppSettings.settings()
    for group in picked:
        for key, value in one_pc[group].items():
            if value is False or (key == AppSettings.SCO_TABLET_CONTROLS and not with_controls):
                continue
            if key == AppSettings.SCO_TAB_LAYOUTS:
                layouts = parse_layouts(AppSettings.get_sco_tab_layouts())
                for layout in parse_layouts(value):
                    layouts = with_layout(layouts, layout)
                value = dump_layouts(layouts)
            backend.setValue(key, value)
    backend.sync()
    logger.info("Import Settings: brought back what belongs to one PC: %s",
                ", ".join(picked) or "nothing")
    return picked
