"""Clears away the overlay windows a test left behind, for the autouse
``no_overlay_window_left_behind`` in ``tests/conftest.py``.

Asked after every test, so it costs nothing where there are none and imports
nothing the test did not.
"""

from __future__ import annotations

import gc
import sys


def overlay_windows() -> list:
    """The overlay's windows there are now: the drawer, the scan label, a tab's
    own window, but not a popup, which goes with the one it belongs to."""
    widgets = sys.modules.get("PyQt6.QtWidgets")
    app = widgets.QApplication.instance() if widgets is not None else None
    return [window for window in (app.topLevelWidgets() if app is not None else ())
            if type(window).__module__.startswith("src.gui.sco_")
            and window.parentWidget() is None]


def _stop_the_overlays_of(windows) -> None:
    """Stop an overlay that still runs. A test that fails before its ``stop()``
    leaves it so, with the failure's traceback holding it, and its timers went
    on calling the deleted drawer: that ended the whole run in the next test,
    with no word on the one that failed."""
    overlay = sys.modules.get("src.gui.sco_overlay")
    if overlay is None:
        return
    # Looking for one goes through every object there is. Most drawers have
    # none, which their signal tells: nobody listens to it.
    drawers = {id(window) for window in windows if isinstance(window, overlay.BlueprintDrawer)
               and window.receivers(window.taking_focus)}
    for thing in gc.get_objects() if drawers else ():
        if (type(thing) is overlay.ScoOverlay and id(getattr(thing, "drawer", None)) in drawers
                and (thing.is_running() or thing.showing_sample())):
            thing.stop()


def delete_overlay_windows(windows) -> None:
    """Delete *windows*, and first stop what would go on using them."""
    from PyQt6 import sip

    _stop_the_overlays_of(windows)
    for window in windows:
        if not sip.isdeleted(window):
            sip.delete(window)
