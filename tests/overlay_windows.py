"""Clears away the overlay windows a test left behind, for the autouse
``no_overlay_window_left_behind`` in ``tests/conftest.py``.

Asked around every test, so it imports nothing the test did not, and goes through
the overlay's own widgets alone, each noted as it is made. A look through every
window there is took longer with each main window that a test before had left. In
one process, as GitHub runs them all, that was 0.1 s a test by the end and five
minutes altogether.
"""

from __future__ import annotations

import gc
import sys
from weakref import WeakSet

# Every widget of the overlay's own classes there is.
_NOTED: WeakSet = WeakSet()


def _is_the_overlays(widget) -> bool:
    return type(widget).__module__.startswith("src.gui.sco_")


def _note_them() -> None:
    """Once a test has loaded Qt's widgets: note those of the overlay that there are,
    and from then on each one as it is made."""
    widgets = sys.modules.get("PyQt6.QtWidgets")
    if widgets is None or "__init__" in vars(widgets.QWidget):
        return
    make = widgets.QWidget.__init__

    def make_and_note(self, *args, **kwargs):
        make(self, *args, **kwargs)
        if _is_the_overlays(self):
            _NOTED.add(self)

    widgets.QWidget.__init__ = make_and_note
    if widgets.QApplication.instance() is not None:
        _NOTED.update(filter(_is_the_overlays, widgets.QApplication.allWidgets()))


def overlay_windows() -> list:
    """The overlay's windows there are now: the drawer, the scan label, a tab's
    own window, but not a popup, which goes with the one it belongs to."""
    _note_them()
    if not _NOTED:
        return []
    from PyQt6 import sip

    return [widget for widget in _NOTED
            if not sip.isdeleted(widget) and widget.parentWidget() is None]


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
