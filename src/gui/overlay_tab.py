"""Overlay tab: start, stop and set up the Smart Citizen Overlay (SCO).

From the top: a card that says whether the overlay is on, and what is wrong
when something is, with the start button; the overlay's features, a row each;
what happens when a target mineral is scanned; where the drawer sits and how it
looks, on a small picture of the game's screen; and, folded away, game
telemetry (#636) and the saved layouts (#631).

Every choice is saved here as it is made, through ``AppSettings``, and then
announced. ``MainWindow`` owns the overlay itself, the telemetry reader, the
box that sets the scan area and the watch for Star Citizen: this tab asks for
what they do, and is told how they stand (``set_running``, ``set_status``, which
it asks for while it shows). It never asks Windows anything.
"""
from __future__ import annotations

import logging
from dataclasses import replace
from typing import NamedTuple, Optional

from PyQt6.QtCore import QEvent, QKeyCombination, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QKeySequence, QPalette
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QCheckBox, QDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QScrollArea, QSlider, QStyle, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from src.gui.global_hotkey import HOTKEY_UNSUPPORTED, hotkey_text, windows_hotkey
from src.gui.overlay_tab_widgets import (
    BUTTON_WIDTH, CHECK_TEXT_INDENT, BigPicture, FoldBox, ScreenPicture, TabletViewBox,
    WatchedMineralsDialog, edge_color, icon_pixmap, on_light,
)
from src.gui.sco_detach import screen_label
from src.gui.sco_earnings import EARNINGS_TAB
from src.gui.sco_cockpit import PAGES
from src.gui.sco_icons import draw_clear
from src.gui.sco_preview import PictureDrawer
from src.gui.sco_overlay import (
    ALERTS, COCKPIT_FOR, CONTROLS_TAB, LAST_TABS, LAYOUTS_TAB, MINERALS, SAMPLE_SECONDS,
    SECTION_ICONS, SETTINGS_TAB, DrawerSize,
    kind_name, least_panel_width,
)
from src.gui.sco_telemetry import (
    STATUS_LIVE, STATUS_MESSAGES, STATUS_NO_FEED, STATUS_OFF, STATUS_REFUSED, STATUS_UNREADABLE,
)
from src.gui.tab_pieces import BUTTON_GAP, RowButton, RowPicker, wrapped_tip
from src.gui.theme import (
    get_button_color, get_button_text_color, get_title_color, host_in_scroll_area,
)
from src.utils import sco_themes
from src.utils.i18n import tr
from src.utils.sc_telemetry import PASSPHRASE_MAX_LENGTH, PASTED_SOURCE
from src.utils.sco_layouts import (
    dump_layouts, find_layout, layout_name, parse_detached, parse_layouts, renamed_layout,
    without_layout,
)
from src.utils.sco_scan_area import DEFAULT_AREA
from src.utils.settings import AppSettings

logger = logging.getLogger(__name__)


DRAWER_SECTION_PREFIX = AppSettings.SCO_DRAWER_SECTION_PREFIX
ALERT_PREFIX = AppSettings.SCO_ALERT_PREFIX
SOUND_ALERT = ALERT_PREFIX + "sound"
# The game telemetry tabs (#636): their drawer switches, and the Select readings
# window that picks what each shows (4.0.0).
READINGS_TABS = ("ship", "player", "info")
TELEMETRY_SWITCHES = tuple(DRAWER_SECTION_PREFIX + name for name in READINGS_TABS)
# The Controls tab's (4.1.0), which Enable game controls turns on.
CONTROLS_SWITCH = DRAWER_SECTION_PREFIX + CONTROLS_TAB
# The tabs with nothing to show without telemetry: Info has its clock and timer.
NEED_TELEMETRY = (*TELEMETRY_SWITCHES[:2], CONTROLS_SWITCH,
                  DRAWER_SECTION_PREFIX + EARNINGS_TAB)
# The cockpit's pages (4.1.0), which Enable tablet tabs on overlay has in place of
# those of COCKPIT_FOR: under it in two halves, beside each other with a gap or, in
# a narrow box, one under the other.
PAGE_SWITCHES = tuple(DRAWER_SECTION_PREFIX + name for name in PAGES)
PAGE_ROWS = 2
PAGE_GAP = 24
PAGE_ROW_GAP = 2
LAYOUTS_SWITCH = DRAWER_SECTION_PREFIX + LAYOUTS_TAB
SETTINGS_SWITCH = DRAWER_SECTION_PREFIX + SETTINGS_TAB
# Show Tag Builder tags puts the tags on Crafting's item names, so it sits in
# under Crafting's row and greys out with it.
CRAFTING_SWITCH = DRAWER_SECTION_PREFIX + "crafting"
# The tab that can show a scan's result (#746), and the alert that only the
# text in game has.
MINERALS_SWITCH = DRAWER_SECTION_PREFIX + MINERALS
BIGGER_ALERT = ALERT_PREFIX + "bigger"
# The rows of "Overlay features" that are no drawer tab, and their icons
# (``overlay_tab_widgets.ROW_ICONS`` names; a drawer tab's is its own name).
SHOWS_ICONS = {AppSettings.SCO_SCAN_DECODER: "scan", AppSettings.SCO_DRAWER: "drawer",
               AppSettings.SCO_LIVE_BLUEPRINT_WATCH: "owned"}
# How far the drawer's tabs sit in under its own row.
TAB_INSET = 22
# One row more and the page is too tall for a 1080p screen.
ROW_ICON, ROW_HEIGHT = 18, 25
# The line about a row: the least it may be squeezed to, and the most that one
# may ask for before the picture beside it is made smaller. The scan decoder's
# may wrap more, since its two buttons would take that room from the picture.
ABOUT_WIDTH, ABOUT_WIDTH_MAX = 208, 440
DECODER_ABOUT_WIDTH = 90
# The gap between the two columns.
COLUMN_GAP = 18
# How often the tab asks how the game and the overlay stand while it shows.
STATUS_EVERY_MS = 2000
# How long after the last change made in the drawer the picture follows it.
PICTURE_LATER_MS = 1000
# The card's dot: over the game, waiting for it, and off. The first two, and
# the warnings, have a darker one for a light theme.
DOT_SIZE = 16
DOT_ON, DOT_WAITING, DOT_OFF = ("#5CFF8A", "#2e8b50"), ("#ffb74d", "#b86200"), ("#5c7186",) * 2
WARNING_COLOR = ("#ff9800", "#9c4a00")
# OverlayStatus.hdr: screen_grab.HdrStatus's values, kept here as text so the
# tab needs no Windows code.
HDR_ON, HDR_FAILED = "hdr", "failed"
# How many watched minerals are named before the rest are counted, and how wide
# their line may get before it wraps.
WATCHED_NAMES, WATCHED_WIDTH = 6, 420
# The hotkey box's width: room for a long combination such as Ctrl+Alt+Shift+F12.
HOTKEY_EDIT_WIDTH = 196
# The saved layouts list's height: about five rows, then it scrolls.
LAYOUT_LIST_HEIGHT = 110
# The Transparency slider's width (#634).
TRANSPARENCY_SLIDER_WIDTH = 130
# How wide Overlay height's and Overlay width's are, and as narrow as they get:
# their names are long in some languages.
SIZE_SLIDER_WIDTH, SIZE_SLIDER_LEAST_WIDTH = 100, 40
# The gap before what sits beside a Preview setting's control (Transparency,
# Follow my ship), on top of the layout's own spacing.
BESIDE_GAP = 16


def _add_setting(grid: QGridLayout, row: int, label: QLabel, control: QWidget,
                 *beside: QWidget, end: Optional[QWidget] = None) -> None:
    """One of the Preview's settings on *row* of *grid*: its name in the first
    column, its control in the second, which makes every control there as wide
    as the widest, and *beside* after a gap in the third. So the names, the
    controls and what sits beside them each start at one place. *end* is at the
    right end of the row."""
    grid.addWidget(label, row, 0)
    grid.addWidget(control, row, 1)
    if beside or end is not None:
        line = QHBoxLayout()
        line.addSpacing(BESIDE_GAP)
        for widget in beside:
            line.addWidget(widget)
        line.addStretch()
        if end is not None:
            line.addWidget(end)
        grid.addLayout(line, row, 2)


def hotkey_problem_text(problem: str) -> str:
    """The text for a ``global_hotkey`` problem (``HOTKEY_TAKEN``, ``HOTKEY_UNSUPPORTED``)."""
    return tr(f"overlay.hotkey_{problem}")


def switch_text(name: str) -> str:
    """What one of the overlay's switches is called, here and on the drawer's Settings tab."""
    if name in PAGE_SWITCHES:
        return tr(f"sco.section_{name.removeprefix(DRAWER_SECTION_PREFIX)}")
    return tr(f"overlay.{name}")


def overlay_theme_name(theme: str) -> str:
    """An overlay theme's name in a list: the app's themes as the Config tab
    names them, each maker by its name."""
    if theme == sco_themes.SAME_AS_APP:
        return tr("overlay.theme_same_as_app")
    if theme == sco_themes.NOT_IN_SHIP_OVERLAY:
        return tr("overlay.theme_use_overlay_theme")
    if theme == "scle":
        return tr("config.theme_default")
    if theme in sco_themes.APP_THEMES:
        return tr(f"config.theme_{theme}")
    return sco_themes.theme_name(theme)


def _shown(sequence: str) -> str:
    """Portable text ("Ctrl+Alt+O") as the user's system names it."""
    return QKeySequence.fromString(sequence, QKeySequence.SequenceFormat.PortableText).toString(
        QKeySequence.SequenceFormat.NativeText)


_HELD = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
         | Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.MetaModifier)
# Each modifier key and the modifier it holds (AltGr is Ctrl+Alt on Windows).
_MODIFIER_KEYS = {
    Qt.Key.Key_Control: Qt.KeyboardModifier.ControlModifier,
    Qt.Key.Key_Alt: Qt.KeyboardModifier.AltModifier,
    Qt.Key.Key_Shift: Qt.KeyboardModifier.ShiftModifier,
    Qt.Key.Key_Meta: Qt.KeyboardModifier.MetaModifier,
    Qt.Key.Key_AltGr: Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
}


class HotkeyEdit(QLineEdit):
    """Records one key combination: click it, then press the keys together.

    The key is the Windows virtual key the press reports, not the character
    the keyboard layout makes of it (``global_hotkey.hotkey_text``), so
    Ctrl+Alt+O works where Ctrl+Alt is AltGr and makes "ó", and Ctrl+Shift+1
    where Shift+1 makes "!" (#523). While only modifiers are held it shows
    them ("Ctrl+Alt+"). Every key comes here, Tab and app shortcuts too,
    and nothing can be typed or pasted, so an X at its right end empties it
    (``clear_action``), there while it holds a hotkey, and so does Backspace,
    which is no hotkey by itself, for a player with only a keyboard.
    ``recorded`` carries the new combination as portable text ("" when
    cleared), ``refused`` one ``windows_hotkey`` does not take: a key
    Windows has no hotkey code for (Esc, Enter), a dead key, a symbol
    another key also types, or a key other than an F key or Pause without
    Ctrl, Alt or Win (``global_hotkey.MODIFIERS_NEEDED``).
    """

    recorded = pyqtSignal(str)
    refused = pyqtSignal()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        # Room for a long combination, not a line edit's stock width, which
        # depends on the font and made it wider than the drop-downs above it.
        return QSize(HOTKEY_EDIT_WIDTH, super().sizeHint().height())

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sequence = ""
        self.clear_action = self.addAction(QIcon(), QLineEdit.ActionPosition.TrailingPosition)
        self.clear_action.triggered.connect(self.clear_hotkey)
        self.clear_action.setVisible(False)
        # Its button draws an icon up to a pixel off the box's middle, so the X is drawn here.
        self._clear_button = self.findChild(QToolButton)
        self._clear_button.installEventFilter(self)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setAcceptDrops(False)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if watched is self._clear_button and event.type() == QEvent.Type.Paint:
            draw_clear(watched, self.palette().color(QPalette.ColorRole.Text))
            return True
        return super().eventFilter(watched, event)

    def sequence(self) -> str:
        return self._sequence

    def set_sequence(self, sequence: str) -> None:
        """Show *sequence* (portable text) without announcing it."""
        self._sequence = sequence or ""
        self.clear_action.setVisible(bool(self._sequence))
        self._show(_shown(self._sequence))

    def _show(self, text: str) -> None:
        self.blockSignals(True)
        self.setText(text)
        self.blockSignals(False)

    def event(self, event):
        if event.type() == QEvent.Type.ShortcutOverride:
            # The box takes every key, so no app shortcut fires instead.
            event.accept()
            return True
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Tab,
                                                                    Qt.Key.Key_Backtab):
            self.keyPressEvent(event)                 # a key, not a focus move
            return True
        return super().event(event)

    def keyPressEvent(self, event):  # noqa: N802 (Qt's name)
        own = _MODIFIER_KEYS.get(event.key())
        if own is not None:
            # Qt leaves a modifier key's own modifier out of its press, so
            # it is added back: what is held now, the key included.
            self._show_held((event.modifiers() | own) & _HELD)
            return
        if event.key() == Qt.Key.Key_Backspace and not event.modifiers() & _HELD:
            self.clear_hotkey()
            return
        virtual_key = event.nativeVirtualKey() or self._virtual_key_of(event)
        text = hotkey_text(event.modifiers(), virtual_key) if virtual_key else None
        if text is None:
            self.set_sequence(self._sequence)
            self.refused.emit()
            return
        self.set_sequence(text)
        self.recorded.emit(text)

    def keyReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        own = _MODIFIER_KEYS.get(event.key())
        if own is not None:
            self._show_held(event.modifiers() & ~own & _HELD)   # that key is up now

    def _show_held(self, held: Qt.KeyboardModifier) -> None:
        """Modifiers held with no key yet ("Ctrl+Alt+"), or, when none is
        held any more, the saved combination again."""
        if not held:
            self.set_sequence(self._sequence)
            return
        self._show(QKeySequence(QKeyCombination(held, Qt.Key.Key_A)).toString(
            QKeySequence.SequenceFormat.NativeText)[:-1])

    @staticmethod
    def _virtual_key_of(event) -> int:
        """The virtual key for a press that carries none (another platform,
        or a press sent by code), worked out from Qt's key."""
        try:
            key = Qt.Key(event.key())
        except ValueError:
            return 0
        text = QKeySequence(QKeyCombination(event.modifiers(), key)).toString(
            QKeySequence.SequenceFormat.PortableText)
        keys = windows_hotkey(text)
        return keys[1] if keys else 0

    def clear_hotkey(self) -> None:
        """No hotkey: empty the box and say so with ``recorded("")``."""
        if not self._sequence:
            return
        self.set_sequence("")
        self.recorded.emit("")


class SettingSlider(QSlider):
    """A slider for a setting that has steps. Like ``NoScrollComboBox``, the
    mouse wheel scrolls the tab unless the slider has the focus."""

    # It is on another step now, and the player is done moving it: a drag was
    # let go, or a key, the wheel or a click beside the handle moved it.
    stepped = pyqtSignal(int)
    settled = pyqtSignal()

    def __init__(self, lowest: int, highest: int, step: int, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(lowest, highest)
        self.setSingleStep(step)
        self.setPageStep(step * 2)
        self.setTickInterval(step * 2)
        self.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # A drag or a groove click can land between steps: snap it.
        self.valueChanged.connect(self._snap)
        self.sliderReleased.connect(self.settled)

    def _snap(self, value: int) -> None:
        step = self.singleStep()
        snapped = min(self.minimum() + round((value - self.minimum()) / step) * step,
                      self.maximum())
        if snapped != value:
            self.setValue(snapped)              # which comes back here
            return
        self.stepped.emit(value)
        if not self.isSliderDown():
            self.settled.emit()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(SIZE_SLIDER_WIDTH, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(SIZE_SLIDER_LEAST_WIDTH, super().minimumSizeHint().height())

    def wheelEvent(self, event):  # noqa: N802 (Qt override)
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class SizeValue(QLabel):
    """What Overlay height or Overlay width stands at, beside its slider. Both
    have the room of the longest text of either, so that the sliders are as long
    as each other and nothing moves as one is dragged."""

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        wide = self.fontMetrics().horizontalAdvance
        digits = max("0123456789", key=wide) * len(str(AppSettings.SCO_LANDSCAPE_WIDTH_MAX))
        return QSize(max(
            wide(tr("overlay.panel_opacity_value", percent=AppSettings.SCO_DRAWER_HEIGHT_MAX)),
            wide(tr("overlay.drawer_width_value", width=digits))), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return self.sizeHint()


class DrawerSizeControls(QObject):
    """Overlay height and Overlay width with their Reset (5.0.0), for the Overlay
    tab and the drawer's Settings tab, which each lay them out. The height is the
    one for where the drawer is docked now, and the width starts where the app's
    language lets it (``least_panel_width``)."""

    # A slider is on another step, or Reset was pressed: ``size`` is new.
    moved = pyqtSignal()
    # And that is saved, which waits for a drag to be let go.
    saved = pyqtSignal()

    def __init__(self, reset: QPushButton, parent=None):
        super().__init__(parent)
        self.height = SettingSlider(
            AppSettings.SCO_DRAWER_HEIGHT_MIN, AppSettings.SCO_DRAWER_HEIGHT_MAX,
            AppSettings.SCO_DRAWER_HEIGHT_STEP)
        self.width = SettingSlider(
            AppSettings.SCO_DRAWER_WIDTH_MIN, AppSettings.SCO_DRAWER_WIDTH_MAX,
            AppSettings.SCO_DRAWER_WIDTH_STEP)
        self.height_value, self.width_value, self.reset = SizeValue(), SizeValue(), reset
        self._enabled = True
        for slider in (self.height, self.width):
            slider.stepped.connect(self._on_stepped)
        # Each saves its own: in a language that needs more room the width shown
        # is not the one the player set.
        self.height.settled.connect(lambda: self._save(height=self.height.value()))
        self.width.settled.connect(lambda: self._save(width=self.width.value()))
        reset.clicked.connect(self._on_reset)
        # Pressed, it greys itself out, and Qt hands its focus on to what comes
        # next: on the Overlay tab the hotkey's box, which takes the next key
        # pressed as the hotkey. So a click never gives it the focus.
        reset.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.retranslate_ui()

    def size(self) -> DrawerSize:
        """The size the sliders stand at, with the others as they are saved."""
        saved = DrawerSize.saved()
        position = AppSettings.get_sco_drawer_position()
        if saved.lies(position):
            return replace(saved, lying_width=self.width.value(),
                           lying_height=self.height.value())
        centered = AppSettings.is_sco_drawer_centered(position)
        return replace(saved, width=self.width.value(),
                       **{"center" if centered else "side": self.height.value()})

    def show_saved(self) -> None:
        """Both as they are saved, with nothing announced and no drag disturbed. In
        landscape they are its own, which go from and to other sizes."""
        saved, position = DrawerSize.saved(), AppSettings.get_sco_drawer_position()
        if saved.lies(position):
            height = (AppSettings.SCO_LANDSCAPE_HEIGHT_MIN, AppSettings.SCO_DRAWER_HEIGHT_MAX,
                      saved.lying_height)
            width = (AppSettings.SCO_LANDSCAPE_WIDTH_MIN, AppSettings.SCO_LANDSCAPE_WIDTH_MAX,
                     saved.lying_width)
        else:
            height = (AppSettings.SCO_DRAWER_HEIGHT_MIN, AppSettings.SCO_DRAWER_HEIGHT_MAX,
                      AppSettings.get_sco_drawer_height(position))
            width = (least_panel_width(), AppSettings.SCO_DRAWER_WIDTH_MAX, saved.width)
        for slider, (least, most, value) in ((self.height, height), (self.width, width)):
            if not slider.isSliderDown():
                slider.blockSignals(True)
                slider.setRange(least, most)
                slider.setValue(value)
                slider.blockSignals(False)
        self._show()

    def follow(self, other: "DrawerSizeControls") -> None:
        """Go to where the other tab's sliders are as they move, with nothing
        announced or saved, but for one that is held."""
        for mine, theirs in ((self.height, other.height), (self.width, other.width)):
            if not mine.isSliderDown():
                mine.blockSignals(True)
                mine.setValue(theirs.value())
                mine.blockSignals(False)
        self._show()

    def set_enabled(self, on: bool) -> None:
        self._enabled = on
        for widget in (self.height, self.height_value, self.width, self.width_value):
            widget.setEnabled(on)
        self._show()

    def retranslate_ui(self) -> None:
        self.reset.setText(tr("config.reset_btn"))
        self.reset.setToolTip(tr("overlay.reset_drawer_size_hint"))
        for value in (self.height_value, self.width_value):
            value.updateGeometry()
        self.show_saved()                       # the least width is the language's

    def _show(self) -> None:
        """What the sliders stand at, and Reset lit while there is something to
        reset."""
        height, width = self.height.value(), self.width.value()
        self.height_value.setText(tr("overlay.panel_opacity_value", percent=height))
        self.width_value.setText(tr("overlay.drawer_width_value", width=width))
        self.reset.setEnabled(self._enabled and (height, width) != self._defaults())

    @staticmethod
    def _lies() -> bool:
        return DrawerSize.saved().lies(AppSettings.get_sco_drawer_position())

    def _defaults(self) -> tuple[int, int]:
        if self._lies():
            return AppSettings.SCO_LANDSCAPE_HEIGHT_DEFAULT, AppSettings.SCO_LANDSCAPE_WIDTH_DEFAULT
        return (AppSettings.get_sco_drawer_height_default(AppSettings.get_sco_drawer_position()),
                AppSettings.SCO_DRAWER_WIDTH_DEFAULT)

    def _on_stepped(self) -> None:
        self._show()
        self.moved.emit()

    def _on_reset(self) -> None:
        """Back to the size the drawer comes with, where it is docked now."""
        if self.reset.hasFocus():               # pressed by a key
            self.height.setFocus()
        self._keep(*self._defaults())
        self.show_saved()
        self.moved.emit()
        self.saved.emit()

    def _keep(self, height: Optional[int] = None, width: Optional[int] = None) -> None:
        """Save what is given, for the drawer as it stands now."""
        lies = self._lies()
        if height is not None and lies:
            AppSettings.set_sco_landscape_height(height)
        elif height is not None:
            AppSettings.set_sco_drawer_height(AppSettings.get_sco_drawer_position(), height)
        if width is not None:
            (AppSettings.set_sco_landscape_width if lies
             else AppSettings.set_sco_drawer_width)(width)

    def _save(self, height: Optional[int] = None, width: Optional[int] = None) -> None:
        self._keep(height, width)
        self.saved.emit()


# How long a drag of Transparency rests before it is saved with the button still down.
DRAG_RESTS_MS = 400


class TransparencySlider(SettingSlider):
    """The Transparency slider (#634), in steps of
    ``AppSettings.SCO_PANEL_OPACITY_STEP``. It says how see-through the drawer
    is and the setting how solid it is, so ``opacity`` and ``set_opacity`` turn
    the one into the other."""

    def __init__(self, parent=None):
        super().__init__(100 - AppSettings.SCO_PANEL_OPACITY_MAX,
                         100 - AppSettings.SCO_PANEL_OPACITY_MIN,
                         AppSettings.SCO_PANEL_OPACITY_STEP, parent)
        # A drag that rests is saved as it is, let go or not: the game can take the
        # mouse, and the button's release with it, and nothing was saved then.
        self._rests = QTimer(self)
        self._rests.setSingleShot(True)
        self._rests.setInterval(DRAG_RESTS_MS)
        self._rests.timeout.connect(self.settled)
        self.stepped.connect(self._on_stepped)
        self.settled.connect(self._rests.stop)

    def _on_stepped(self) -> None:
        if self.isSliderDown():
            self._rests.start()

    def opacity(self) -> int:
        """How solid the drawer is here, in percent, as the setting keeps it."""
        return 100 - self.value()

    def set_opacity(self, percent: int) -> None:
        self.setValue(100 - percent)

    def follow(self, percent: int) -> bool:
        """Go to where the other tab's slider is, with nothing announced or
        saved, unless this one is held. Whether it moved."""
        if self.isSliderDown() or percent == self.opacity():
            return False
        self.blockSignals(True)
        self.set_opacity(percent)
        self.blockSignals(False)
        return True


class ReadingsDialog(QDialog):
    """Select readings (4.0.0): the Ship, Player and Info tabs' readings to
    tick, a tab each, the same lists the drawer's gears open. Every tick is
    announced at once with ``changed`` (the whole hidden set)."""

    changed = pyqtSignal(object)

    def __init__(self, hidden, parent=None):
        super().__init__(parent)
        from src.gui.sco_telemetry import ReadingsTree
        self.setMinimumSize(340, 440)
        layout = QVBoxLayout(self)
        self._tabs = QTabWidget()
        self.trees = {}
        for tab in READINGS_TABS:
            tree = ReadingsTree(tab)
            tree.set_hidden(hidden)
            tree.changed.connect(self._on_changed)
            self._tabs.addTab(tree, "")
            self.trees[tab] = tree
        layout.addWidget(self._tabs)
        row = QHBoxLayout()
        self._show_all = RowButton(BUTTON_WIDTH)
        self._show_all.clicked.connect(lambda: self._tabs.currentWidget().show_all())
        row.addWidget(self._show_all)
        row.addStretch()
        self._close = RowButton(BUTTON_WIDTH)
        self._close.clicked.connect(self.close)
        row.addWidget(self._close)
        layout.addLayout(row)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("overlay.choose_readings_title"))
        for index, tab in enumerate(READINGS_TABS):
            self._tabs.setTabText(index, tr(f"overlay.drawer_{tab}"))
            self.trees[tab].retranslate_ui()
        self._show_all.setText(tr("sco.readings_show_all"))
        self._close.setText(tr("overlay.choose_readings_close"))
        # Wide enough for the three names: a longer language would otherwise
        # put arrows over the last one.
        names = self._tabs.tabBar()
        names.ensurePolished()
        margins = self.layout().contentsMargins()
        self.setMinimumWidth(max(340, names.sizeHint().width() + margins.left() + margins.right()))

    def show_tab(self, tab: str) -> None:
        """Bring *tab*'s list to the front."""
        self._tabs.setCurrentWidget(self.trees[tab])

    def set_hidden(self, hidden) -> None:
        for tree in self.trees.values():
            tree.set_hidden(hidden)

    def _on_changed(self, hidden) -> None:
        self.set_hidden(hidden)               # the other tabs' lists keep it too
        self.changed.emit(hidden)


class OverlayStatus(NamedTuple):
    """How Star Citizen stands, for the card at the top (``set_status``)."""

    screen: Optional[str] = None        # the screen it is on, None while it is not running
    borderless: Optional[bool] = None   # its saved window mode, None when not known
    decoder_stopped: bool = False       # the scan decoder gave up after an error
    hdr: str = "off"                    # screen_grab.HdrStatus value of the game's screen (#770)


def _secondary(px: int = 12) -> QLabel:
    """A dimmed label that wraps."""
    label = QLabel()
    label.setProperty("role", "secondary")
    label.setStyleSheet(f"font-size: {px}px;")
    label.setWordWrap(True)
    return label


def _bold(widget: QWidget) -> None:
    # Through the font, not a style sheet: its width is then known at once.
    font = widget.font()
    font.setBold(True)
    widget.setFont(font)


class OverlayTab(QWidget):
    """The tab (see the module's docstring)."""

    overlay_toggled = pyqtSignal(bool)
    options_changed = pyqtSignal()
    # Transparency moved (#634): how solid the drawer is now, in percent, live
    # while the slider is dragged.
    panel_opacity_changed = pyqtSignal(int)
    # Overlay height or Overlay width moves: the ``DrawerSize`` it stands at. It
    # is saved once the slider is let go.
    drawer_size_changed = pyqtSignal(object)
    # Auto start was changed (saved before it is announced).
    start_mode_changed = pyqtSignal()
    # The tab shows: tell it how the game stands with set_status.
    status_wanted = pyqtSignal()
    # Set scan area: open the box over the game. Reset scan area: put the box
    # back in its usual spot.
    scan_area_requested = pyqtSignal()
    scan_area_reset_requested = pyqtSignal()
    # Preview Overlay: show the sample on the screen, or take it off again.
    sample_requested = pyqtSignal()
    # A drawer tab's name, and whether it gets a window of its own.
    own_window_requested = pyqtSignal(str, bool)
    # The minerals to watch, picked here (saved before they are announced).
    watched_changed = pyqtSignal(object)
    # The Enable game telemetry switch (#636), saved before it is announced.
    read_telemetry_toggled = pyqtSignal(bool)
    # The pasted telemetry passphrase changed (saved before it is announced).
    telemetry_passphrase_changed = pyqtSignal()
    # The Tablet view switch (#654), saved before it is announced.
    tablet_view_toggled = pyqtSignal(bool)
    # Saved layouts (#631): use a saved layout, save the drawer's
    # detached tabs as one (its name), arrange them (mode, screen key) and
    # put every tab back; layouts_edited after a Rename or Delete.
    layout_use_requested = pyqtSignal(str)
    layout_save_requested = pyqtSignal(str)
    layout_arrange_requested = pyqtSignal(str, str)
    layouts_put_back_requested = pyqtSignal()
    layouts_edited = pyqtSignal()
    # Select readings changed which readings the Ship, Player and Info tabs
    # show: the whole hidden set (MainWindow saves it).
    readings_changed = pyqtSignal(object)
    # The Battlestations box's button (5.0.0): link the account, stop waiting
    # for the browser, or unlink.
    battlestations_link_requested = pyqtSignal()
    battlestations_cancel_requested = pyqtSignal()
    battlestations_unlink_requested = pyqtSignal()
    # The Preview picture's own drawer (``sco_preview``), for MainWindow to fill with
    # what the player's lists.
    fill_wanted = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._readings_dialog: Optional[ReadingsDialog] = None
        self._watched_dialog: Optional[WatchedMineralsDialog] = None
        self._big_picture: Optional[BigPicture] = None
        # The real drawer that paints the one on the picture, once something needs
        # it, and whether it lists what the player's own does now.
        self._picture_drawer: Optional[PictureDrawer] = None
        self._picture_filled = False
        # A change made in the drawer (refresh_picture_soon): the picture waits
        # for the last of them, and for this tab to show.
        self._picture_late = False
        self._picture_later = QTimer(self)
        self._picture_later.setSingleShot(True)
        self._picture_later.setInterval(PICTURE_LATER_MS)
        self._picture_later.timeout.connect(self._draw_late_picture)
        self._checks: dict[str, QCheckBox] = {}
        self._abouts: dict[str, QLabel] = {}
        self._gears: dict[str, QToolButton] = {}
        self._places: dict[str, RowPicker] = {}
        self._telemetry_links: dict[str, QPushButton] = {}
        self._watched = AppSettings.get_sco_watched_minerals()
        self._status = OverlayStatus()
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(STATUS_EVERY_MS)
        self._status_timer.timeout.connect(self.status_wanted)
        self.setup_ui()
        # A monitor plugged in or out while the tab shows changes its lists.
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._fill_screens)
        app.screenRemoved.connect(self._fill_screens)

    def setup_ui(self):
        content = self._content = QWidget()
        content.installEventFilter(self)
        self._page = QVBoxLayout(content)
        self._page.setContentsMargins(16, 12, 16, 10)
        self._page.setSpacing(10)
        self._page.addWidget(self._build_status_card())

        # Two columns side by side, or under each other where the window is too
        # narrow for both (_arrange).
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._columns.setSpacing(COLUMN_GAP)
        self._switches = QWidget()
        rows = QVBoxLayout(self._switches)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(10)
        self._shows_box = self._build_shows_box()
        rows.addWidget(self._shows_box, 1)
        self._alerts_box = self._build_alerts_box()
        rows.addWidget(self._alerts_box)
        self._columns.addWidget(self._switches, 1)
        self._looks_box = self._build_looks_box()
        self._columns.addWidget(self._looks_box)
        self._page.addLayout(self._columns)

        # Game telemetry and Tablet view (#654: the drawer's tabs on a tablet on
        # this network) side by side, so the page still fits a 1080p screen.
        folds = self._folds = QHBoxLayout()
        folds.setSpacing(COLUMN_GAP)
        self._telemetry_box = self._build_telemetry_box()
        folds.addWidget(self._telemetry_box, 1, Qt.AlignmentFlag.AlignTop)
        self.tablet_box = TabletViewBox()
        self.tablet_box.toggled.connect(self.tablet_view_toggled)
        self.tablet_box.controls_toggled.connect(lambda _on: self.options_changed.emit())
        folds.addWidget(self.tablet_box, 1, Qt.AlignmentFlag.AlignTop)
        self._page.addLayout(folds)
        # Saved layouts and Battlestations side by side, as the two above.
        folds = QHBoxLayout()
        folds.setSpacing(COLUMN_GAP)
        self._layouts_box = self._build_layouts_box()
        folds.addWidget(self._layouts_box, 1, Qt.AlignmentFlag.AlignTop)
        self._battlestations_box = self._build_battlestations_box()
        folds.addWidget(self._battlestations_box, 1, Qt.AlignmentFlag.AlignTop)
        self._page.addLayout(folds)
        self._page.addStretch()

        self._safety = _secondary()
        self._safety.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                             | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self._safety.linkActivated.connect(self._toggle_safety_full)
        self._page.addWidget(self._safety)
        self._safety_full = _secondary()
        self._safety_full.hide()
        self._page.addWidget(self._safety_full)

        for name in (AppSettings.SCO_SCAN_DECODER, AppSettings.SCO_DRAWER, SOUND_ALERT,
                     LAYOUTS_SWITCH, SETTINGS_SWITCH, *self._places):
            self._checks[name].toggled.connect(self._sync_enabled)

        host_in_scroll_area(self, content)
        self.refresh_styles()
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply tr() to every text-bearing widget after a language switch."""
        for box, key in ((self._shows_box, "shows_group"), (self._alerts_box, "alerts_group"),
                         (self._looks_box, "looks_group"), (self._telemetry_box, "telemetry_group"),
                         (self._layouts_box, "layouts_group"),
                         (self._battlestations_box, "battlestations_group")):
            box.setTitle(tr(f"overlay.{key}"))
        self._battlestations_hint.setText(tr("overlay.battlestations_hint"))
        self._show_battlestations()
        self.tablet_box.retranslate_ui()
        for name, check in self._checks.items():
            check.setText(switch_text(name))
            check.setToolTip(tr(f"overlay.{name}_hint"))
        for name, about in self._abouts.items():
            about.setText(tr(f"overlay.{name}_about"))
            about.setToolTip(tr(f"overlay.{name}_hint"))
        self._show_decoder_about()
        for combo, prefix in ((self._start_when, "start"), (self._size_combo, "size"),
                              (self._sound_combo, "sound"),
                              (self._result_place_combo, "result_place")):
            for i in range(combo.count()):
                combo.setItemText(i, tr(f"overlay.{prefix}_{combo.itemData(i)}"))
        for combo in self._places.values():
            combo.setItemText(0, tr("overlay.place_drawer"))
            combo.setItemText(1, tr("overlay.place_window"))
            combo.setToolTip(tr("overlay.place_hint"))
        for link in self._telemetry_links.values():
            link.setToolTip(tr("overlay.needs_telemetry_hint"))
        self._sync_telemetry_links()
        for gear in self._gears.values():
            gear.setToolTip(tr("overlay.choose_readings"))
            gear.setAccessibleName(tr("overlay.choose_readings"))
        for widget, key in (
                (self._start_when_label, "start_when"), (self._set_area_btn, "set_scan_area"),
                (self._reset_area_btn, "reset_scan_area"),
                (self._result_place_label, "result_place"),
                (self._watching_label, "watching"), (self._watch_btn, "watch_choose"),
                (self._sound_preview, "sound_preview"),
                (self._size_label, "label_size"), (self._transparency_label, "transparency"),
                (self._theme_label, "theme"), (self._follow_ship, "theme_follow_ship"),
                (self._not_in_ship_label, "theme_not_in_ship"),
                (self._scale_with_window, "scale_with_window"),
                (self._landscape, "landscape"),
                (self._screen_label, "drawer_screen"),
                (self._height_label, "drawer_height"), (self._width_label, "drawer_width"),
                (self._hotkey_label, "drawer_hotkey"),
                (self._read_telemetry, "read_telemetry"),
                (self._read_telemetry_hint, "read_telemetry_hint"),
                (self._advanced, "advanced_telemetry"),
                (self._advanced_hint, "advanced_telemetry_hint"),
                (self._game_controls, "game_controls"),
                (self._game_controls_hint, "game_controls_hint"),
                (self._passphrase_paste, "passphrase_paste"),
                (self._passphrase_hint, "passphrase_hint"),
                (self._layouts_hint, "layouts_hint"), (self._layout_use, "layout_use"),
                (self._layout_save, "layout_save_as"), (self._layout_rename, "layout_rename"),
                (self._layout_delete, "layout_delete"), (self._arrange_btn, "arrange_now"),
                (self._put_back_btn, "put_all_back"), (self._arrange_on_label, "arrange_on"),
                (self._arrange_as_label, "arrange_as"), (self._safety_full, "desc")):
            widget.setText(tr(f"overlay.{key}"))
        for widget, key in (
                (self._start_when, "start_when_hint"), (self._start_when_label, "start_when_hint"),
                (self._set_area_btn, "set_scan_area_hint"),
                (self._reset_area_btn, "reset_scan_area_hint"),
                (self._result_place_label, "result_place_hint"),
                (self._result_place_combo, "result_place_hint"),
                (self._sound_preview, "sound_preview_hint"),
                (self._transparency_label, "transparency_hint"),
                (self._transparency_slider, "transparency_hint"),
                (self._hotkey_label, "drawer_hotkey_hint"),
                (self._hotkey_edit, "drawer_hotkey_hint"), (self._sample_btn, "show_sample_hint"),
                (self._theme_label, "theme_hint"), (self._theme_combo, "theme_hint"),
                (self._follow_ship, "theme_follow_ship_hint"),
                (self._not_in_ship_label, "theme_not_in_ship_hint"),
                (self._not_in_ship_combo, "theme_not_in_ship_hint"),
                (self._scale_with_window, "scale_with_window_hint"),
                (self._landscape, "landscape_hint"),
                (self._screen_label, "drawer_screen_hint"),
                (self._screen_combo, "drawer_screen_hint"),
                (self._height_label, "drawer_height_hint"),
                (self.size_controls.height, "drawer_height_hint"),
                (self._width_label, "drawer_width_hint"),
                (self.size_controls.width, "drawer_width_hint")):
            widget.setToolTip(tr(f"overlay.{key}"))
        self._hotkey_edit.setPlaceholderText(tr("overlay.hotkey_placeholder"))
        self._hotkey_edit.clear_action.setText(tr("overlay.drawer_hotkey_clear"))  # its tip too
        self._passphrase_edit.setPlaceholderText(tr("overlay.passphrase_placeholder"))
        for i in range(self._arrange_mode_combo.count()):
            self._arrange_mode_combo.setItemText(
                i, tr(f"sco.arrange_{self._arrange_mode_combo.itemData(i)}"))
        self._name_themes()
        self._picture.retranslate_ui()
        if self._picture_drawer is not None:
            self._picture_drawer.retranslate_ui()
        self._show_transparency(self._transparency_slider.value())
        self.size_controls.retranslate_ui()
        self._fit_sample_btn()
        self._show_hotkey_problem()
        self._show_safety()
        self._show_watched()
        self._show_telemetry_status()
        for dialog in (self._readings_dialog, self._watched_dialog, self._big_picture):
            if dialog is not None:
                dialog.retranslate_ui()
        self._fill_screens()                  # the game's screen is a translated name
        self.refresh_layouts()
        self._show_hdr()
        self._sync_start_text()
        self._sync_enabled()
        self._arrange()

    def refresh_styles(self) -> None:
        """Re-apply the theme's colors (MainWindow calls this after a live
        theme swap, with its toolbar buttons)."""
        self._start_btn.setStyleSheet(
            f"background-color: {get_button_color('open')}; "
            f"color: {get_button_text_color()}; font-weight: bold; font-size: 14px; "
            f"padding: 8px 18px;")
        greyed, edge = self._greyed().name(), edge_color(self.palette())
        # A dimmed label has one color on or off; these grey out with their row.
        for label in self._abouts.values():
            label.setStyleSheet("QLabel { font-size: 12px; }"
                                f" QLabel:disabled {{ color: {greyed}; }}")
        # It says to click it, so it has to look like a box.
        self._hotkey_edit.setStyleSheet(
            f"QLineEdit {{ border: 1px solid {edge}; border-radius: 3px; padding: 3px 6px; }}"
            f" QLineEdit:focus {{ border-color: {get_title_color()}; }}")
        for fold in (self._telemetry_box, self.tablet_box, self._layouts_box,
                     self._battlestations_box):
            fold.refresh_styles()
        warning = self._shade(WARNING_COLOR)
        self._status_warning.setStyleSheet(f"font-size: 12px; color: {warning};")
        self._show_hdr()
        self._hotkey_problem.setStyleSheet(f"font-size: 11px; color: {warning};")
        for link in self._telemetry_links.values():
            link.setStyleSheet(f"color: {warning}; border: none; padding: 3px 2px;"
                               " text-decoration: underline;")
        self._show_safety()
        self._sync_icons()
        self._show_status()
        self.refresh_picture()

    # -- the shape of the page -----------------------------------------------

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._arrange()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        # What a part needs is known only once it has shown with its own font,
        # after the first resize, and changes with its text.
        if watched is self._content and event.type() == QEvent.Type.LayoutRequest:
            self._arrange()
        return super().eventFilter(watched, event)

    def _line_up(self) -> None:
        """The two scan area buttons and the lists under them are one width,
        what the widest of them needs, so that their edges line up. Show
        result's is wider where its own choices need it."""
        ends = self._set_area_btn, self._reset_area_btn, *self._places.values()
        width = max(control.sizeHint().width() for control in ends)
        for control in ends:
            control.setMinimumWidth(width)
        places = self._result_place_combo
        places.setMinimumWidth(max(width, places.sizeHint().width()))

    def _arrange(self) -> None:
        """Both columns side by side while the picture keeps its smallest size
        beside the switches, else under them. The picture takes the room the
        switches leave, so the lines about them stay on one line for longest.
        The sound's controls drop under the other alerts where need be."""
        self._line_up()
        # Each box works out what it needs now, and the page after them. Left
        # to itself Qt can ask the page first, which then stayed as wide as its
        # boxes had been, with a scroll bar under it.
        for box in (self._shows_box, self._alerts_box, self._switches, self._looks_box,
                    self._advanced_tabs, self._telemetry_box, self.tablet_box):
            box.layout().activate()
        self._page.activate()
        side, under = QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.TopToBottom
        margins, looks = self._page.contentsMargins(), self._looks_box.layout()
        # As if the scroll bar showed, so that it coming or going changes
        # nothing here (which could make it come and go without end).
        room = (self.width() - margins.left() - margins.right()
                - self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))
        inside, frame = looks.contentsMargins(), self._looks_box.contentsMargins()
        around = inside.left() + inside.right() + frame.left() + frame.right()
        # What the controls under the picture need, in any language.
        items = [looks.itemAt(i) for i in range(looks.count())]
        least = max(ScreenPicture.SMALLEST, *(
            item.minimumSize().width() for item in items if item.widget() is not self._picture))
        # Each half of the alerts by itself: the column's own minimum still
        # says what it was before they last changed places.
        halves = [self._alert_lines.itemAt(i).minimumSize().width() for i in range(2)]
        switches = max(self._shows_box.minimumSizeHint().width(), max(halves) + around)
        beside = room - COLUMN_GAP - switches - around
        if beside < least:
            self._columns.setDirection(under)
            self._picture.set_width(room - around)
            left = room
        else:
            longest = max(about.fontMetrics().horizontalAdvance(about.text())
                          for about in self._abouts.values())
            self._columns.setDirection(side)
            self._picture.set_width(
                max(least, beside - max(0, min(longest, ABOUT_WIDTH_MAX) - ABOUT_WIDTH)))
            left = room - COLUMN_GAP - around - max(least, self._picture.width())
        one_line = sum(halves) + max(self._alert_lines.spacing(), 0) + around
        self._alert_lines.setDirection(side if one_line <= left else under)
        self._arrange_folds(room)

    def _arrange_folds(self, room: int) -> None:
        """Game telemetry and Tablet view side by side while there is room, and
        the two halves of the advanced tabs too. Where there is not, those give
        way first. Only from sizes that neither changes, or the page would go
        from one to the other and back without end."""
        side, under = QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.TopToBottom
        box, tabs = self._telemetry_box, self._page_halves
        items = [box.rows.itemAt(i) for i in range(box.rows.count())]
        others = max(item.minimumSize().width() for item in items
                     if item.widget() is not self._advanced_tabs) if box.is_open() else 0
        both = one = 0
        if not self._advanced_tabs.isHidden():
            halves = [tabs.itemAt(i).minimumSize().width() for i in range(tabs.count())]
            both = CHECK_TEXT_INDENT + sum(halves) + PAGE_GAP
            one = CHECK_TEXT_INDENT + max(halves)
        around = sum(margins.left() + margins.right() for margins in (
            box.contentsMargins(), box.layout().contentsMargins(), box.rows.contentsMargins()))
        beside = room - COLUMN_GAP - self.tablet_box.minimumSizeHint().width()
        boxes = side if max(others, one) + around <= beside else under
        left = beside if boxes == side else room
        halves = side if max(others, both) + around <= left else under
        self._folds.setDirection(boxes)
        if tabs.direction() != halves:
            tabs.setDirection(halves)
            tabs.setSpacing(PAGE_GAP if halves == side else PAGE_ROW_GAP)

    def _scroll_to(self, widget: QWidget) -> None:
        """Bring *widget* into view, once the page has made room for it."""
        self._in_view = widget
        QTimer.singleShot(0, self._show_in_view)

    def _show_in_view(self) -> None:
        self.findChild(QScrollArea).ensureWidgetVisible(self._in_view)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        # Monitors come and go: the screen lists are read each time the tab shows.
        super().showEvent(event)
        if self._picture_drawer is not None and (self._picture_late or not self._picture_filled):
            self.refresh_picture()
        self._want_picture_drawer()
        self._fill_screens()
        self._status_timer.start()
        self.status_wanted.emit()

    def hideEvent(self, event):  # noqa: N802 (Qt's name)
        self._status_timer.stop()
        super().hideEvent(event)

    def _show_safety(self) -> None:
        self._safety.setText(
            f"{tr('overlay.safety')} &nbsp; <a href='#' style='color: {get_title_color()}'>"
            f"{tr('overlay.safety_more')}</a>")

    def _toggle_safety_full(self, _link: str = "") -> None:
        self._safety_full.setVisible(self._safety_full.isHidden())
        if not self._safety_full.isHidden():
            self._scroll_to(self._safety_full)

    # -- the card: how the overlay and the game stand -------------------------

    def _build_status_card(self) -> QFrame:
        self._card = QFrame()
        self._card.setObjectName("overlayStatus")
        row = QHBoxLayout(self._card)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(14)
        self._dot = QLabel()
        self._dot.setFixedSize(DOT_SIZE, DOT_SIZE)
        row.addWidget(self._dot)
        words = QVBoxLayout()
        words.setSpacing(2)
        self._status_title = QLabel()
        self._status_title.setStyleSheet("font-weight: bold; font-size: 16px;")
        self._status_title.setWordWrap(True)
        self._status_warning = _secondary()
        for label in (self._status_title, self._status_warning):
            words.addWidget(label)
        row.addLayout(words, 1)
        self._start_when_label = QLabel()
        row.addWidget(self._start_when_label)
        self._start_when = self._picker(
            AppSettings.SCO_START_MODES, AppSettings.get_sco_start_mode(),
            self._on_start_mode_picked)
        row.addWidget(self._start_when)
        self._start_btn = QPushButton()
        self._start_btn.setCheckable(True)
        self._start_btn.setMinimumSize(160, 42)
        self._start_btn.toggled.connect(self._on_start_toggled)
        row.addWidget(self._start_btn)
        return self._card

    def set_running(self, running: bool) -> None:
        """Mirror the overlay's state without asking for a change."""
        self._start_btn.blockSignals(True)
        self._start_btn.setChecked(running)
        self._start_btn.blockSignals(False)
        self._sync_start_text()
        self._show_status()

    def set_status(self, status: OverlayStatus) -> None:
        """How the game stands now (the answer to ``status_wanted``)."""
        if status != self._status:
            self._status = status
            self._show_status()
            self._show_hdr()

    def _show_hdr(self) -> None:
        """The HDR line beside Show result: hidden without HDR, a plain line
        while the readers read in HDR, the warning colour when they cannot."""
        hdr = self._status.hdr
        self._hdr_line.setVisible(hdr in (HDR_ON, HDR_FAILED))
        if hdr not in (HDR_ON, HDR_FAILED):
            return
        failed = hdr == HDR_FAILED
        self._hdr_line.setText(tr("overlay.hdr_failed" if failed else "overlay.hdr_on"))
        self._hdr_line.setToolTip(wrapped_tip(tr("overlay.hdr_hint")))
        # The secondary role's colour, or the warning's on a failure.
        self._hdr_line.setProperty("role", "" if failed else "secondary")
        self._hdr_line.setStyleSheet(
            f"font-size: 12px; color: {self._shade(WARNING_COLOR)};" if failed
            else "font-size: 12px;")
        self._hdr_line.style().unpolish(self._hdr_line)
        self._hdr_line.style().polish(self._hdr_line)

    def _show_status(self) -> None:
        status, running = self._status, self._start_btn.isChecked()
        in_game = running and status.screen is not None
        dot = DOT_ON if in_game else DOT_WAITING if running else DOT_OFF
        self._dot.setStyleSheet(
            f"border-radius: {DOT_SIZE // 2}px; background: {self._shade(dot)};")
        edge, fill = (("#359f5b", "rgba(60, 170, 100, 26)") if in_game
                      else (edge_color(self.palette()), "rgba(90, 135, 180, 24)"))
        self._card.setStyleSheet("QFrame#overlayStatus { border-radius: 6px;"
                                 f" border: 1px solid {edge}; background: {fill}; }}")
        if not running:
            title = tr("overlay.status_off")
        elif not in_game:
            title = tr("overlay.status_waiting")
        elif status.screen and len(QApplication.screens()) > 1:
            title = tr("overlay.status_on_screen", screen=screen_label(status.screen))
        else:
            title = tr("overlay.status_on")
        self._status_title.setText(title)
        warnings = []
        if running and status.decoder_stopped and self._is_on(AppSettings.SCO_SCAN_DECODER):
            warnings.append(tr("sco.decoder_stopped"))
        if status.borderless is False:
            warnings.append(tr("overlay.status_not_borderless"))
        self._status_warning.setText("\n".join(warnings))
        self._status_warning.setVisible(bool(warnings))

    def _sync_start_text(self) -> None:
        key = "overlay.stop_btn" if self._start_btn.isChecked() else "overlay.start_btn"
        self._start_btn.setText(tr(key))

    def _on_start_toggled(self, on: bool) -> None:
        self._sync_start_text()
        self._show_status()
        self.overlay_toggled.emit(on)

    def _on_start_mode_picked(self, mode: str) -> None:
        AppSettings.set_sco_start_mode(mode)
        self.start_mode_changed.emit()

    # -- the overlay's features ----------------------------------------------

    def _build_shows_box(self) -> QGroupBox:
        box = QGroupBox()
        grid = QGridLayout(box)
        grid.setContentsMargins(12, 8, 12, 8)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(2)
        grid.setColumnStretch(1, 1)
        self._add_row(grid, AppSettings.SCO_SCAN_DECODER, self._area_controls(),
                      about_width=DECODER_ABOUT_WIDTH)
        self._add_result_place_row(grid)
        self._add_row(grid, AppSettings.SCO_DRAWER)
        for name in (*SECTION_ICONS, *LAST_TABS):
            if name in PAGES:
                continue                        # under Enable tablet tabs on overlay
            self._add_row(grid, DRAWER_SECTION_PREFIX + name,
                          self._tab_controls(name) if name in SECTION_ICONS else None,
                          inset=TAB_INSET)
            if DRAWER_SECTION_PREFIX + name == CRAFTING_SWITCH:
                self._add_tab_option(grid, AppSettings.SCO_ITEM_TAGS)
        self._add_row(grid, AppSettings.SCO_LIVE_BLUEPRINT_WATCH)
        grid.setRowStretch(grid.rowCount(), 1)
        return box

    def _add_row(self, grid: QGridLayout, name: str, end: Optional[QWidget] = None,
                 inset: int = 0, about_width: int = ABOUT_WIDTH) -> None:
        """One thing that shows in game: its switch, with an icon and a name, a
        line about it (never under *about_width*), and *end* at the end of the
        row."""
        row = grid.rowCount()
        check = self._new_switch(name)
        check.setIconSize(QSize(ROW_ICON, ROW_ICON))
        _bold(check)
        cell = QHBoxLayout()
        cell.setContentsMargins(inset, 0, 0, 0)
        cell.addWidget(check)
        grid.addLayout(cell, row, 0)
        about = self._abouts[name] = _secondary()
        about.setMinimumWidth(about_width)
        # In one cell, so that each line has all the room its own row's end
        # leaves, whatever the other rows end in.
        line = QHBoxLayout()
        line.setSpacing(grid.horizontalSpacing())
        line.addWidget(about, 1)
        if end is not None:
            line.addWidget(end)
        grid.addLayout(line, row, 1)
        grid.setRowMinimumHeight(row, ROW_HEIGHT)

    def _add_tab_option(self, grid: QGridLayout, name: str) -> None:
        """A switch for how the drawer tab above it shows, in under that tab's
        row: no icon and no line of its own, since its tooltip says it all.
        It spans both columns, so a long name never widens the first."""
        row = grid.rowCount()
        cell = QHBoxLayout()
        cell.setContentsMargins(2 * TAB_INSET, 0, 0, 0)
        cell.addWidget(self._new_switch(name))
        cell.addStretch()
        grid.addLayout(cell, row, 0, 1, 2)
        grid.setRowMinimumHeight(row, ROW_HEIGHT)

    def _area_controls(self) -> QWidget:
        """The end of the scan decoder's row: Set scan area and Reset."""
        self._set_area_btn, self._reset_area_btn = QPushButton(), QPushButton()
        controls = QWidget()
        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for button, asks in ((self._set_area_btn, self.scan_area_requested),
                             (self._reset_area_btn, self.scan_area_reset_requested)):
            button.setStyleSheet(f"font-weight: bold; padding: 3px {BUTTON_GAP}px;")
            button.clicked.connect(asks)
            row.addWidget(button)
        return controls

    def _add_result_place_row(self, grid: QGridLayout) -> None:
        """Under the scan decoder's row, inset as a tab's row is: where its
        result shows (in game, on the Minerals tab or both, #746), in a list
        under Reset. On the decoder's own row it made the page too wide for a
        small window."""
        row = grid.rowCount()
        self._result_place_label = QLabel()
        cell = QHBoxLayout()
        cell.setContentsMargins(TAB_INSET, 0, 0, 0)
        cell.addWidget(self._result_place_label)
        grid.addLayout(cell, row, 0)
        self._result_place_combo = self._picker(
            AppSettings.SCO_RESULT_PLACES, AppSettings.get_sco_result_place(),
            self._on_result_place_picked)
        line = QHBoxLayout()
        # Whether the screen readers read the game's screen in HDR (#770):
        # only while it has HDR on, in the warning colour when they cannot.
        self._hdr_line = _secondary()
        self._hdr_line.setWordWrap(False)
        self._hdr_line.hide()
        line.addWidget(self._hdr_line)
        line.addStretch(1)
        line.addWidget(self._result_place_combo)
        grid.addLayout(line, row, 1)
        grid.setRowMinimumHeight(row, ROW_HEIGHT)

    def _on_result_place_picked(self, place: str) -> None:
        AppSettings.set_sco_result_place(place)
        self._sync_enabled()
        self.options_changed.emit()

    def _shows_in_tab(self) -> bool:
        """Whether a scan's result shows on the Minerals tab, if there is one."""
        return (self._result_place_combo.currentData() != AppSettings.SCO_RESULT_PLACE_HUD
                and self._is_on(AppSettings.SCO_DRAWER) and self._is_on(MINERALS_SWITCH))

    def _shows_on_hud(self) -> bool:
        """Whether it shows below the number: with no Minerals tab to show it on
        it does, whatever is picked."""
        return (self._result_place_combo.currentData() != AppSettings.SCO_RESULT_PLACE_TAB
                or not self._shows_in_tab())

    def _show_decoder_about(self) -> None:
        """The scan decoder's line says where its result shows."""
        self._abouts[AppSettings.SCO_SCAN_DECODER].setText(tr(
            "overlay.scan_decoder_about" if self._shows_on_hud()
            else "overlay.scan_decoder_about_tab"))

    def _tab_controls(self, name: str) -> QWidget:
        """The end of a drawer tab's row: whether it sits in the drawer or in a
        window of its own, for the tabs with readings to choose a gear, and for
        one that shows only telemetry what it needs while that is off."""
        switch = DRAWER_SECTION_PREFIX + name
        controls = QWidget()
        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addStretch()
        if name in READINGS_TABS:
            gear = self._gears[switch] = QToolButton()
            gear.setAutoRaise(True)
            gear.setCursor(Qt.CursorShape.PointingHandCursor)
            gear.clicked.connect(lambda _on, n=name: self.open_readings(n))
            row.addWidget(gear)
        if switch in NEED_TELEMETRY:
            link = self._telemetry_links[switch] = QPushButton()
            link.setFlat(True)
            link.setCursor(Qt.CursorShape.PointingHandCursor)
            link.clicked.connect(self.show_telemetry)
            row.addWidget(link)
        combo = self._places[switch] = RowPicker()
        combo.addItem("", False)
        combo.addItem("", True)
        combo.currentIndexChanged.connect(
            lambda index, n=name: self.own_window_requested.emit(n, bool(index)))
        row.addWidget(combo)
        return controls

    def _show_places(self) -> None:
        """Which drawer tabs have a window of their own, from the saved state."""
        out = parse_detached(AppSettings.get_sco_detached_tabs(), set(SECTION_ICONS)).tabs
        for switch, combo in self._places.items():
            combo.blockSignals(True)
            combo.setCurrentIndex(int(switch.removeprefix(DRAWER_SECTION_PREFIX) in out))
            combo.blockSignals(False)

    def open_readings(self, tab: str = READINGS_TABS[0]) -> None:
        """Select readings, on *tab*'s list: the Ship, Player and Info lists in
        a window of their own that stays while the player plays."""
        if self._readings_dialog is None:
            self._readings_dialog = ReadingsDialog(AppSettings.get_sco_hidden_readings(), self)
            self._readings_dialog.changed.connect(self.readings_changed)
        else:
            self._readings_dialog.set_hidden(AppSettings.get_sco_hidden_readings())
        self._readings_dialog.show_tab(tab)
        self._readings_dialog.show()
        self._readings_dialog.raise_()

    def set_hidden_readings(self, hidden) -> None:
        """A gear in the drawer changed them: an open Select readings follows."""
        if self._readings_dialog is not None:
            self._readings_dialog.set_hidden(hidden)
        self.refresh_picture()

    # -- when a watched mineral is scanned -----------------------------------

    def _build_alerts_box(self) -> QGroupBox:
        box = QGroupBox()
        rows = QVBoxLayout(box)
        rows.setContentsMargins(12, 8, 12, 8)
        rows.setSpacing(6)
        line = QHBoxLayout()
        self._watching_label = QLabel()
        line.addWidget(self._watching_label)
        self._watching = QLabel()
        _bold(self._watching)
        self._watching.setWordWrap(True)
        line.addWidget(self._watching)
        line.addSpacing(6)
        self._watch_btn = RowButton(BUTTON_WIDTH)
        self._watch_btn.clicked.connect(self.open_watched)
        line.addWidget(self._watch_btn)
        line.addStretch(1)
        rows.addLayout(line)
        # The sound's own controls go under the rest where the column is too
        # narrow for all of them (_arrange).
        self._alert_lines = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        line = QHBoxLayout()
        for name in AppSettings.SCO_OPTION_SETTING:
            if name == SOUND_ALERT:
                line.addStretch()
                self._alert_lines.addLayout(line)
                line = QHBoxLayout()
            if name.startswith(ALERT_PREFIX):
                line.addWidget(self._new_switch(name))
                line.addSpacing(8)
        self._sound_combo = self._picker(
            AppSettings.SCO_ALERT_SOUNDS, AppSettings.get_sco_alert_sound(),
            lambda sound: self._save_pick(AppSettings.set_sco_alert_sound, sound))
        line.addWidget(self._sound_combo)
        self._sound_preview = RowButton(BUTTON_WIDTH)
        self._sound_preview.clicked.connect(self._preview_sound)
        line.addWidget(self._sound_preview)
        line.addStretch()
        self._alert_lines.addLayout(line, 1)    # the room left over goes after it
        rows.addLayout(self._alert_lines)
        return box

    def _show_watched(self) -> None:
        names = sorted((kind_name(kind) for kind in self._watched), key=str.casefold)
        text = ", ".join(names[:WATCHED_NAMES]) or tr("overlay.watching_none")
        if len(names) > WATCHED_NAMES:
            text = tr("overlay.watching_more", names=text, count=len(names) - WATCHED_NAMES)
        self._watching.setText(text)
        # One line up to a point, then it wraps: left to itself, a label that
        # can wrap asks for less than its text takes.
        self._watching.setMinimumWidth(min(
            self._watching.fontMetrics().horizontalAdvance(text) + 4, WATCHED_WIDTH))

    def open_watched(self) -> None:
        """Select: the minerals to watch, in a window of their own."""
        if self._watched_dialog is None:
            self._watched_dialog = WatchedMineralsDialog(self._watched, self)
            self._watched_dialog.changed.connect(self._on_watched_picked)
        self._watched_dialog.show()
        self._watched_dialog.raise_()

    def _on_watched_picked(self, watched: set) -> None:
        AppSettings.set_sco_watched_minerals(watched)
        self._watched = set(watched)
        self._show_watched()
        self.refresh_picture()
        self.watched_changed.emit(set(watched))

    def set_watched(self, watched) -> None:
        """Ticked in the drawer: show them here too."""
        self._watched = set(watched)
        self._show_watched()
        self.refresh_picture()
        if self._watched_dialog is not None:
            self._watched_dialog.set_watched(self._watched)

    def _preview_sound(self) -> None:
        """Play the sound picked for the "sound" alert, as a scan would."""
        from src.gui.sco_overlay import play_alert_sound
        play_alert_sound(self._sound_combo.currentData())

    # -- where it sits and how it looks --------------------------------------

    def _build_looks_box(self) -> QGroupBox:
        box = QGroupBox()
        rows = QVBoxLayout(box)
        rows.setContentsMargins(12, 8, 12, 8)
        rows.setSpacing(7)
        self._picture_hint = _secondary()
        # Preview Overlay is beside what the picture says, so that the box has no
        # line under its settings for one button.
        self._sample_btn = QPushButton()
        self._sample_btn.setStyleSheet(f"font-weight: bold; padding: 5px {BUTTON_GAP}px;")
        self._sample_btn.clicked.connect(self.sample_requested)
        self._sample_left = 0
        top = QHBoxLayout()
        top.addWidget(self._picture_hint, 1)
        top.addWidget(self._sample_btn)
        rows.addLayout(top)
        self._picture = ScreenPicture()
        self._picture.position_picked.connect(self._on_position_picked)
        self._picture.clicked.connect(self._open_big_picture)
        rows.addWidget(self._picture)
        # Scan text size, the theme rows and the hotkey: their names in one
        # column and their controls in the next, so that they line up.
        settings = QGridLayout()
        settings.setColumnStretch(2, 1)
        self._size_label = QLabel()
        self._size_combo = self._picker(
            AppSettings.SCO_LABEL_SIZES, AppSettings.get_sco_label_size(),
            lambda size: self._save_pick(AppSettings.set_sco_label_size, size))
        self._transparency_label = QLabel()
        self._transparency_slider = TransparencySlider()
        self._transparency_slider.setFixedWidth(TRANSPARENCY_SLIDER_WIDTH)
        self._transparency_slider.set_opacity(AppSettings.get_sco_panel_opacity())
        self._transparency_slider.stepped.connect(self._on_transparency_moved)
        self._transparency_slider.settled.connect(self._save_opacity)
        self._transparency_value = QLabel()
        _add_setting(settings, 0, self._size_label, self._size_combo, self._transparency_label,
                     self._transparency_slider, self._transparency_value)
        self._build_theme_rows(settings, 1)
        # The screen the drawer docks to (#680). Which edge of it is the
        # picture's circles.
        self._screen_label = QLabel()
        self._screen_combo = RowPicker()
        self._screen_combo.currentIndexChanged.connect(self._on_screen_picked)
        self._screen_combo.activated.connect(self._on_screen_picked)
        _add_setting(settings, 3, self._screen_label, self._screen_combo)
        self._build_size_block(settings, 3)
        self._build_hotkey_row(settings, 4)
        rows.addLayout(settings)
        rows.addWidget(self._hotkey_problem)
        rows.addStretch()
        return box

    def _build_size_block(self, settings: QGridLayout, row: int) -> None:
        """How large the docked drawer opens (5.0.0), beside *row* and the row
        under it of *settings*, Overlay screen's and the hotkey's: Overlay height
        over Overlay width, and at the right end the Reset of both. Two rows of
        their own made the page too tall for a 1080p screen."""
        self._height_label, self._width_label = QLabel(), QLabel()
        controls = self.size_controls = DrawerSizeControls(RowButton(BUTTON_WIDTH), self)
        block = QGridLayout()
        for under, (label, slider, value) in enumerate((
                (self._height_label, controls.height, controls.height_value),
                (self._width_label, controls.width, controls.width_value))):
            slider.setMaximumWidth(TRANSPARENCY_SLIDER_WIDTH)
            for column, widget in enumerate((label, slider, value)):
                block.addWidget(widget, under, column)
        block.addWidget(controls.reset, 0, 3, 2, 1, Qt.AlignmentFlag.AlignRight)
        # The sliders take the room there is up to that, then the gap before Reset.
        block.setColumnStretch(1, 100)
        block.setColumnStretch(3, 1)
        beside = QHBoxLayout()
        beside.addSpacing(BESIDE_GAP)
        beside.addLayout(block)
        settings.addLayout(beside, row, 2, 2, 1)
        controls.moved.connect(self._on_drawer_size_moved)
        controls.saved.connect(self.options_changed)

    def _on_drawer_size_moved(self) -> None:
        self.refresh_picture()
        self.drawer_size_changed.emit(self.size_controls.size())

    def _build_theme_rows(self, settings: QGridLayout, row: int) -> None:
        """The overlay theme (#715): its own pick, Follow my ship, and the
        theme when not in a ship, as rows *row* and *row* + 1 of *settings*.
        Scale tabs with window size when undocked sits under Follow my ship."""
        self._theme_label = QLabel()
        self._theme_combo = self._picker(
            sco_themes.THEME_CHOICES, AppSettings.get_sco_theme(),
            lambda theme: self._save_pick(AppSettings.set_sco_theme, theme))
        self._follow_ship = QCheckBox()
        self._follow_ship.setChecked(AppSettings.get_sco_theme_follow_ship())
        self._follow_ship.toggled.connect(self._on_follow_ship_toggled)
        # Landscape (#780) is for the two sliders two rows down: their Reset is
        # under it.
        self._landscape = QCheckBox()
        self._landscape.setChecked(AppSettings.get_sco_landscape())
        self._landscape.toggled.connect(self._on_landscape_toggled)
        _add_setting(settings, row, self._theme_label, self._theme_combo, self._follow_ship,
                     end=self._landscape)
        self._not_in_ship_label = QLabel()
        self._not_in_ship_combo = self._picker(
            sco_themes.NOT_IN_SHIP_CHOICES, AppSettings.get_sco_theme_not_in_ship(),
            lambda theme: self._save_pick(AppSettings.set_sco_theme_not_in_ship, theme))
        self._scale_with_window = QCheckBox()
        self._scale_with_window.setChecked(AppSettings.get_sco_scale_with_window())
        self._scale_with_window.toggled.connect(self._on_scale_with_window_toggled)
        _add_setting(settings, row + 1, self._not_in_ship_label, self._not_in_ship_combo,
                     self._scale_with_window)

    def _on_follow_ship_toggled(self, on: bool) -> None:
        AppSettings.set_sco_theme_follow_ship(on)
        self._sync_enabled()
        self.options_changed.emit()

    def _on_landscape_toggled(self, on: bool) -> None:
        AppSettings.set_sco_landscape(on)
        self.size_controls.show_saved()         # landscape's own, or the upright one's
        self.refresh_picture()
        self.options_changed.emit()

    def _on_scale_with_window_toggled(self, on: bool) -> None:
        AppSettings.set_sco_scale_with_window(on)
        self.options_changed.emit()

    def _name_themes(self) -> None:
        """The theme lists' texts."""
        for combo in (self._theme_combo, self._not_in_ship_combo):
            for i in range(combo.count()):
                combo.setItemText(i, overlay_theme_name(combo.itemData(i)))

    def _on_position_picked(self, position: str) -> None:
        AppSettings.set_sco_drawer_position(position)
        self.size_controls.show_saved()         # the height it has there
        self._sync_enabled()                    # and the picture
        self.options_changed.emit()

    def _open_big_picture(self) -> None:
        """A click on the picture: the same, larger, in a window of its own."""
        if self._big_picture is None:
            self._big_picture = BigPicture(self)
            self._big_picture.picture.position_picked.connect(self._on_position_picked)
        self._build_picture_drawer()
        self._big_picture.open_on(self.screen())
        self.refresh_picture()

    def _want_picture_drawer(self) -> None:
        """The picture shows the drawer as it comes without a real one. For
        anything else it gets one, once the page has shown: that takes a third
        of a second to build."""
        if self.isVisible() and self._picture.wants_real():
            QTimer.singleShot(0, self._build_picture_drawer)

    def _build_picture_drawer(self) -> None:
        if self._picture_drawer is None:
            self._picture_drawer = PictureDrawer()
            self.refresh_picture()

    def refill_picture(self) -> None:
        """What the drawer lists has changed (MainWindow says so, after a load
        and with the Owned set): asked for again once a picture shows."""
        self._picture_filled = False
        if self.isVisible() or self._big_picture is not None and self._big_picture.isVisible():
            self.refresh_picture()

    def refresh_picture(self) -> None:
        """Draw the picture as the overlay is set now, and light Reset scan
        area while there is something to reset (MainWindow calls this after the
        scan area changed)."""
        area = AppSettings.get_sco_scan_area()
        decoder_on = self._is_on(AppSettings.SCO_SCAN_DECODER)
        self._reset_area_btn.setEnabled(decoder_on and area != DEFAULT_AREA)
        if self._picture_later.isActive() and self._picture_drawer is not None:
            return
        self._picture_late = False
        advanced = self._is_advanced()
        in_drawer = [
            name for name in (*SECTION_ICONS, *LAST_TABS)
            if self._is_on(DRAWER_SECTION_PREFIX + name)
            and (name != CONTROLS_TAB or self._game_controls.isChecked())
            and name not in (COCKPIT_FOR if advanced else PAGES)
            and not (name in SECTION_ICONS
                     and self._places[DRAWER_SECTION_PREFIX + name].currentData())]
        pictures = [self._picture]
        if self._big_picture is not None and self._big_picture.isVisible():
            pictures.append(self._big_picture.picture)
        drawer = self._picture_drawer
        if drawer is not None and not self._picture_filled:
            self._picture_filled = True
            self.fill_wanted.emit(drawer)
        for picture in pictures:
            picture.real = drawer
            picture.show_settings(
                position=AppSettings.get_sco_drawer_position(),
                opacity=self._transparency_slider.opacity(), size=self._size_combo.currentData(),
                area=area, tabs=in_drawer, decoder=decoder_on,
                drawer=self._is_on(AppSettings.SCO_DRAWER), theme=self._theme_combo.currentData(),
                on_hud=self._shows_on_hud(), in_tab=decoder_on and self._shows_in_tab(),
                watched=self._watched,
                alerts=[name for name in ALERTS if self._is_on(ALERT_PREFIX + name)],
                telemetry=self._read_telemetry.isChecked(),
                controls=self._game_controls.isChecked(), drawer_size=self.size_controls.size())
        self._want_picture_drawer()

    def refresh_picture_soon(self) -> None:
        """refresh_picture for a change made in the drawer. A real drawer takes
        0.3 s to paint the picture, which nobody sees behind the game and which
        held up the drawer at each tick."""
        self._picture_later.start()
        self.refresh_picture()

    def _draw_late_picture(self) -> None:
        if self._picture_drawer is None:
            return                              # drawn at once, by hand
        if not self.isVisible():
            self._picture_late = True           # as it shows again
        elif self.window().isMinimized():
            self._picture_later.start()         # Qt says nothing as it comes back
        else:
            self.refresh_picture()

    def set_sample_left(self, seconds: int) -> None:
        """The seconds the preview has left, as each one goes by, and 0 once it
        is gone: the button counts them down."""
        self._sample_left = seconds
        self._show_sample_text()

    def _show_sample_text(self) -> None:
        left = self._sample_left
        self._sample_btn.setText(tr("overlay.hide_sample", seconds=left) if left
                                 else tr("overlay.show_sample"))

    def _fit_sample_btn(self) -> None:
        """As wide as the longest thing it says, so that nothing on the tab
        moves when the preview starts, counts down or ends."""
        button, widths = self._sample_btn, []
        for text in (tr("overlay.show_sample"),
                     tr("overlay.hide_sample", seconds=SAMPLE_SECONDS)):
            button.setText(text)
            widths.append(button.sizeHint().width())
        button.setMinimumWidth(max(widths))
        self._show_sample_text()

    def _show_transparency(self, percent: int) -> None:
        self._transparency_value.setText(tr("overlay.panel_opacity_value", percent=percent))

    def _on_transparency_moved(self, percent: int) -> None:
        """Show and apply each step at once. It is saved as the slider settles."""
        self._show_transparency(percent)
        self._fade_pictures()
        self.panel_opacity_changed.emit(self._transparency_slider.opacity())

    def show_opacity(self, percent: int) -> None:
        """The slider on the drawer's Settings tab moves: this one goes with it."""
        if self._transparency_slider.follow(percent):
            self._show_transparency(self._transparency_slider.value())
            self._fade_pictures()

    def _fade_pictures(self) -> None:
        """What the drawer lies on in the picture goes with each step. Its cards wait until
        the slider rests: a real drawer styles all it has for them."""
        opacity, pictures = self._transparency_slider.opacity(), [self._picture]
        if self._big_picture is not None and self._big_picture.isVisible():
            pictures.append(self._big_picture.picture)
        if any([picture.show_opacity(opacity) for picture in pictures]):
            self.refresh_picture_soon()

    def _save_opacity(self) -> None:
        AppSettings.set_sco_panel_opacity(self._transparency_slider.opacity())

    def _build_hotkey_row(self, settings: QGridLayout, row: int) -> None:
        """The keys that open the drawer (one combination: a key with Ctrl, Alt
        or Win, and Shift if wanted, or an F key or Pause alone), as row *row*
        of *settings*, and, when they cannot be used, why (put under it by the
        caller)."""
        self._hotkey_label = QLabel()
        self._hotkey_edit = HotkeyEdit()
        # Never narrower than its size hint, and as wide as the drop-downs
        # above it where they are wider.
        self._hotkey_edit.setMinimumWidth(HOTKEY_EDIT_WIDTH)
        self._hotkey_edit.set_sequence(AppSettings.get_sco_drawer_hotkey())
        self._hotkey_edit.recorded.connect(self._on_hotkey_recorded)
        self._hotkey_edit.refused.connect(lambda: self.set_hotkey_problem(HOTKEY_UNSUPPORTED))
        self._hotkey_problem = _secondary()
        self._hotkey_problem.hide()
        self._problem = ""
        _add_setting(settings, row, self._hotkey_label, self._hotkey_edit)

    def _on_hotkey_recorded(self, sequence: str) -> None:
        AppSettings.set_sco_drawer_hotkey(sequence)
        self.set_hotkey_problem("")
        self._sync_enabled()
        self.options_changed.emit()

    def set_hotkey_problem(self, problem: str) -> None:
        """Why the drawer hotkey is not in use (``global_hotkey.HOTKEY_TAKEN`` or
        ``HOTKEY_UNSUPPORTED``, each naming an ``overlay.hotkey_*`` text), or ""."""
        self._problem = problem
        self._show_hotkey_problem()

    def _show_hotkey_problem(self) -> None:
        if self._problem:
            self._hotkey_problem.setText(hotkey_problem_text(self._problem))
        self._hotkey_problem.setVisible(bool(self._problem))

    # -- the switches and pickers --------------------------------------------

    def _is_on(self, name: str) -> bool:
        return self._checks[name].isChecked()

    def _new_switch(self, name: str) -> QCheckBox:
        check = QCheckBox()
        check.setChecked(AppSettings.get_sco_option(name))
        check.toggled.connect(lambda on, n=name: self._on_option_toggled(n, on))
        self._checks[name] = check
        return check

    def _on_option_toggled(self, name: str, on: bool) -> None:
        AppSettings.set_sco_option(name, on)
        self.options_changed.emit()

    def set_option(self, name: str, on: bool) -> None:
        """Mirror a switch changed elsewhere (the SCO drawer) without
        re-saving it or emitting ``options_changed``."""
        check = self._checks[name]
        check.blockSignals(True)
        check.setChecked(on)
        check.blockSignals(False)
        self._sync_enabled()

    def refresh_settings(self) -> None:
        """Show what the drawer's Settings tab changed: every setting it has,
        as it is saved now, with nothing saved again or announced."""
        self._picture_later.start()             # as in refresh_picture_soon
        ticks = [(check, AppSettings.get_sco_option(name)) for name, check in self._checks.items()]
        ticks += [(self._follow_ship, AppSettings.get_sco_theme_follow_ship()),
                  (self._scale_with_window, AppSettings.get_sco_scale_with_window()),
                  (self._landscape, AppSettings.get_sco_landscape()),
                  (self._advanced, AppSettings.get_sco_advanced_telemetry())]
        picks = [(self._result_place_combo, AppSettings.get_sco_result_place()),
                 (self._sound_combo, AppSettings.get_sco_alert_sound()),
                 (self._size_combo, AppSettings.get_sco_label_size()),
                 (self._theme_combo, AppSettings.get_sco_theme()),
                 (self._not_in_ship_combo, AppSettings.get_sco_theme_not_in_ship())]
        slider = self._transparency_slider
        controls = [slider, *(widget for widget, _value in ticks + picks)]
        for widget in controls:
            widget.blockSignals(True)
        for check, on in ticks:
            check.setChecked(on)
        for combo, choice in picks:
            combo.setCurrentIndex(combo.findData(choice))
        slider.set_opacity(AppSettings.get_sco_panel_opacity())
        for widget in controls:
            widget.blockSignals(False)
        self._show_transparency(slider.value())
        self.size_controls.show_saved()
        self._sync_enabled()

    @staticmethod
    def _picker(choices: tuple, current: str, picked) -> RowPicker:
        """A drop-down of *choices* (setting values; their texts come from
        ``retranslate_ui``), which hands the one picked to *picked*."""
        combo = RowPicker()
        for choice in choices:
            combo.addItem("", choice)
        combo.setCurrentIndex(choices.index(current))
        combo.currentIndexChanged.connect(lambda index: picked(combo.itemData(index)))
        return combo

    def _save_pick(self, save, value: str) -> None:
        save(value)
        self.refresh_picture()
        self.options_changed.emit()

    def _sync_enabled(self) -> None:
        """Grey out what hangs under a switch that is off (kept, not changed),
        and show the rest of the tab as the switches stand."""
        decoder_on = self._is_on(AppSettings.SCO_SCAN_DECODER)
        drawer_on = self._is_on(AppSettings.SCO_DRAWER)
        # The tabs that the cockpit's pages take the place of now.
        away = ({DRAWER_SECTION_PREFIX + name for name in COCKPIT_FOR}
                if self._is_advanced() else set())
        for name, check in self._checks.items():
            for prefix, on in ((DRAWER_SECTION_PREFIX, drawer_on), (ALERT_PREFIX, decoder_on)):
                if name.startswith(prefix):
                    check.setEnabled(on and name not in away)
        for name, about in self._abouts.items():
            about.setEnabled(name not in away
                             and (drawer_on or not name.startswith(DRAWER_SECTION_PREFIX)))
        for switch, combo in self._places.items():
            combo.setEnabled(drawer_on and self._is_on(switch))
        for switch, gear in self._gears.items():
            # What one of those hides is hidden on the pages too, whether or not
            # its own tab was on.
            gear.setEnabled(drawer_on and (self._is_on(switch) or switch in away))
        for widget in (self._set_area_btn, self._watching_label, self._watching, self._watch_btn):
            widget.setEnabled(decoder_on)
        for widget in (self._result_place_label, self._result_place_combo):
            widget.setEnabled(decoder_on and drawer_on and self._is_on(MINERALS_SWITCH))
        for widget in (self._size_label, self._size_combo, self._checks[BIGGER_ALERT]):
            widget.setEnabled(decoder_on and self._shows_on_hud())
        self._show_decoder_about()
        # The sound picker hangs under the "Play sound" switch.
        for widget in (self._sound_combo, self._sound_preview):
            widget.setEnabled(decoder_on and self._is_on(SOUND_ALERT))
        for widget in (self._screen_label, self._screen_combo, self._hotkey_label,
                       self._hotkey_edit, self._height_label, self._width_label):
            widget.setEnabled(drawer_on)
        self.size_controls.set_enabled(drawer_on)
        self._landscape.setEnabled(drawer_on and AppSettings.can_sco_drawer_lie(
            AppSettings.get_sco_drawer_position()))
        # Without the drawer the picture has no circles, and still opens larger.
        self._picture_hint.setText(tr(
            "overlay.picture_hint" if drawer_on else "overlay.picture_enlarge"))
        self._checks[AppSettings.SCO_ITEM_TAGS].setEnabled(
            drawer_on and self._is_on(CRAFTING_SWITCH))
        following = self._follow_ship.isChecked()
        for widget in (self._not_in_ship_label, self._not_in_ship_combo):
            widget.setEnabled(following)
        self._sample_btn.setEnabled(decoder_on or drawer_on)
        self._sync_telemetry_links()
        self._sync_icons()
        self.refresh_picture()
        self._show_status()

    def _is_advanced(self) -> bool:
        """Whether the drawer has the cockpit's pages now."""
        return self._read_telemetry.isChecked() and self._advanced.isChecked()

    def _sync_telemetry_links(self) -> None:
        """Ship and Player have nothing to show without telemetry, and Controls
        nothing without Enable game controls either, so while what a tab needs
        is off its row says so in place of where the tab sits. So it does while
        the cockpit's pages are there instead of it."""
        reading, sending = self._read_telemetry.isChecked(), self._game_controls.isChecked()
        advanced = self._is_advanced()
        for switch in (self._advanced, self._game_controls):
            switch.setEnabled(reading)
        self._advanced_tabs.setVisible(advanced)
        self.tablet_box.set_controls_allowed(reading and sending)
        for switch, link in self._telemetry_links.items():
            away = advanced and switch.removeprefix(DRAWER_SECTION_PREFIX) in COCKPIT_FOR
            why = ("advanced_on" if away
                   else "needs_controls" if switch == CONTROLS_SWITCH and not sending
                   else "" if reading else "needs_telemetry")
            link.setText(tr(f"overlay.{why}") if why else "")
            link.setVisible(bool(why))
            self._places[switch].setVisible(not why)
            if switch in self._gears:           # what is hidden is on neither
                self._gears[switch].setVisible(not why or away)

    def _shade(self, pair: tuple) -> str:
        """The one of a (bright, dark) pair of colors that shows on this theme."""
        return pair[on_light(self.palette())]

    def _greyed(self) -> QColor:
        return self.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText)

    def _sync_icons(self) -> None:
        """Each row's icon, in the theme's accent while it is on."""
        accent, greyed = QColor(get_title_color()), self._greyed()
        for name in (*self._abouts, *PAGE_SWITCHES):
            check = self._checks[name]
            lit = check.isChecked() and check.isEnabled()
            icon = SHOWS_ICONS.get(name, name.removeprefix(DRAWER_SECTION_PREFIX))
            check.setIcon(QIcon(icon_pixmap(icon, accent if lit else greyed, ROW_ICON)))
        for gear in self._gears.values():
            gear.setIcon(QIcon(icon_pixmap("gear", accent if gear.isEnabled() else greyed,
                                           ROW_ICON)))

    # -- game telemetry (#636) -----------------------------------------------

    def _build_telemetry_box(self) -> FoldBox:
        """Game telemetry, folded: the Enable game telemetry switch (off by
        default, this PC's own), its hint and the reader's status, and under
        them Enable game controls and Enable tablet tabs on overlay with its tabs
        (4.1.0, both off by default too)."""
        box = FoldBox()
        self._read_telemetry = QCheckBox()
        self._read_telemetry.setChecked(AppSettings.get_sco_read_telemetry())
        self._read_telemetry.toggled.connect(self._on_read_telemetry_toggled)
        box.rows.addWidget(self._read_telemetry)
        self._read_telemetry_hint = _secondary(11)
        self._read_telemetry_hint.setStyleSheet(
            f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        box.rows.addWidget(self._read_telemetry_hint)
        self._telemetry_status_label = QLabel()
        self._telemetry_status_label.setStyleSheet(f"margin-left: {CHECK_TEXT_INDENT}px;")
        self._telemetry_status_label.setWordWrap(True)
        box.rows.addWidget(self._telemetry_status_label)
        self._build_passphrase_row(box.rows)
        self._game_controls = QCheckBox()
        self._game_controls.setChecked(AppSettings.get_sco_game_controls())
        self._game_controls.toggled.connect(self._on_game_controls_toggled)
        box.rows.addWidget(self._game_controls)
        self._game_controls_hint = _secondary(11)
        self._game_controls_hint.setStyleSheet(
            f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        box.rows.addWidget(self._game_controls_hint)
        self._build_advanced(box.rows)
        self._telemetry_status = "off" if not self._read_telemetry.isChecked() else "waiting"
        self._telemetry_cfg_failed: list = []
        self._passphrase_source = ""
        return box

    def _build_advanced(self, box: QVBoxLayout) -> None:
        """Enable tablet tabs on overlay, and while it is on a switch for each of
        the tabs that brings, with where it sits."""
        self._advanced = QCheckBox()
        self._advanced.setChecked(AppSettings.get_sco_advanced_telemetry())
        self._advanced.toggled.connect(self._on_advanced_toggled)
        box.addWidget(self._advanced)
        self._advanced_hint = _secondary(11)
        self._advanced_hint.setStyleSheet(f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        box.addWidget(self._advanced_hint)
        self._advanced_tabs = QWidget()
        halves = self._page_halves = QHBoxLayout(self._advanced_tabs)
        halves.setContentsMargins(CHECK_TEXT_INDENT, 0, 0, 0)
        halves.setSpacing(PAGE_GAP)
        for first in range(0, len(PAGES), PAGE_ROWS):
            half = QGridLayout()
            # Its own both ways: a layout with none takes that of the one it is in.
            half.setHorizontalSpacing(PAGE_GAP // 2)
            half.setVerticalSpacing(PAGE_ROW_GAP)
            half.setColumnStretch(1, 1)
            for row, page in enumerate(PAGES[first:first + PAGE_ROWS]):
                check = self._new_switch(DRAWER_SECTION_PREFIX + page)
                check.setIconSize(QSize(ROW_ICON, ROW_ICON))
                half.addWidget(check, row, 0)
                half.addWidget(self._tab_controls(page), row, 1)
                half.setRowMinimumHeight(row, ROW_HEIGHT)
            # One with fewer rows keeps them beside the other's.
            half.setRowStretch(PAGE_ROWS, 1)
            halves.addLayout(half, 1)
        box.addWidget(self._advanced_tabs)

    def show_telemetry(self) -> None:
        """Requires game telemetry, Replaced by the new tabs, or Requires game
        controls: unfold the switch that is about."""
        self._telemetry_box.set_open(True)
        (self._read_telemetry if not self._read_telemetry.isChecked()
         else self._advanced if self._is_advanced() else self._game_controls).setFocus()
        self._scroll_to(self._telemetry_box)

    def _build_passphrase_row(self, box: QVBoxLayout) -> None:
        """The passphrase box, shown when Star Citizen refuses the one in
        its profile, or while a pasted one is saved (so it can be changed or
        emptied)."""
        self._passphrase_row = QWidget()
        rows = QVBoxLayout(self._passphrase_row)
        rows.setContentsMargins(CHECK_TEXT_INDENT, 0, 0, 0)
        line = QHBoxLayout()
        self._passphrase_edit = QLineEdit()
        self._passphrase_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._passphrase_edit.setMaxLength(PASSPHRASE_MAX_LENGTH)
        self._passphrase_edit.setText(AppSettings.get_sco_telemetry_passphrase())
        self._passphrase_edit.editingFinished.connect(self._save_passphrase)
        line.addWidget(self._passphrase_edit, 1)
        self._passphrase_paste = RowButton(BUTTON_WIDTH)
        self._passphrase_paste.clicked.connect(self._paste_passphrase)
        line.addWidget(self._passphrase_paste)
        rows.addLayout(line)
        self._passphrase_hint = _secondary(11)
        rows.addWidget(self._passphrase_hint)
        box.addWidget(self._passphrase_row)
        self._passphrase_row.setVisible(bool(self._passphrase_edit.text()))

    def _paste_passphrase(self) -> None:
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip() if clipboard is not None else ""
        if text:
            self._passphrase_edit.setText(text[:PASSPHRASE_MAX_LENGTH])
            self._save_passphrase()

    def _save_passphrase(self) -> None:
        value = self._passphrase_edit.text().strip()
        if value == AppSettings.get_sco_telemetry_passphrase():
            return
        AppSettings.set_sco_telemetry_passphrase(value)
        self.telemetry_passphrase_changed.emit()

    def set_passphrase_source(self, source: str) -> None:
        """Where the passphrase the game took came from: a channel's name
        (its profile), ``sc_telemetry.PASTED_SOURCE``, or "" for none."""
        self._passphrase_source = source or ""
        self._show_telemetry_status()

    def _on_read_telemetry_toggled(self, on: bool) -> None:
        AppSettings.set_sco_read_telemetry(on)
        # The Ship, Player and Info tabs show only telemetry and are off by
        # default, so turning the feed on turns them on with it; each can
        # still be turned off. Turning the feed off leaves them as they are.
        if on:
            for name in TELEMETRY_SWITCHES:
                self._checks[name].setChecked(True)
        self._sync_enabled()
        self._show_telemetry_status()
        self.read_telemetry_toggled.emit(on)

    def _on_advanced_toggled(self, on: bool) -> None:
        AppSettings.set_sco_advanced_telemetry(on)
        self._sync_enabled()
        self.options_changed.emit()

    def _on_game_controls_toggled(self, on: bool) -> None:
        """Enable game controls: its tab comes with it, as the telemetry tabs
        come with Enable game telemetry, and can still be turned off."""
        AppSettings.set_sco_game_controls(on)
        if on:
            self._checks[CONTROLS_SWITCH].setChecked(True)
        self._sync_telemetry_links()
        self.refresh_picture()
        self.options_changed.emit()

    def set_telemetry_status(self, status: str, cfg_failed=()) -> None:
        """Show the reader's status (one of ``sco_telemetry.STATUSES``) and the
        user.cfg files the switch could not change. A passphrase the game
        refused unfolds the box to paste one."""
        if status == STATUS_REFUSED != self._telemetry_status:
            self._telemetry_box.set_open(True)
        self._telemetry_status = status
        self._telemetry_cfg_failed = [str(path) for path in cfg_failed]
        self._show_telemetry_status()

    def _show_telemetry_status(self) -> None:
        now = tr(f"sco.telemetry_status_{self._telemetry_status}")
        if not self._read_telemetry.isChecked():
            summary = tr("overlay.telemetry_summary_off")
        elif self._telemetry_status == STATUS_OFF:          # on, with the overlay off
            summary = tr("overlay.telemetry_summary_on")
        else:
            summary = now
        self._telemetry_box.set_summary(summary)
        text = tr("overlay.telemetry_status", status=now)
        if self._telemetry_status in (STATUS_NO_FEED, STATUS_UNREADABLE, STATUS_REFUSED):
            text += "\n" + tr(STATUS_MESSAGES[self._telemetry_status])
        if self._telemetry_status == STATUS_LIVE and self._passphrase_source:
            if self._passphrase_source == PASTED_SOURCE:
                text += "\n" + tr("overlay.passphrase_pasted")
            else:
                text += "\n" + tr("overlay.passphrase_from_profile",
                                  channel=self._passphrase_source)
        if self._telemetry_cfg_failed:
            failed = "\n".join(self._telemetry_cfg_failed)
            text += "\n" + tr("overlay.telemetry_cfg_failed", files=failed)
        self._telemetry_status_label.setText(text)
        self._passphrase_row.setVisible(self._telemetry_status == STATUS_REFUSED
                                        or bool(self._passphrase_edit.text()))

    # -- the Battlestations account link (5.0.0) -------------------------------

    BS_UNLINKED, BS_WAITING, BS_LINKED = "unlinked", "waiting", "linked"

    def _build_battlestations_box(self) -> FoldBox:
        """Link the player's Battlestations account, so the Resolver uses the
        mining loadout they saved there. Folded; its line says who is linked."""
        box = FoldBox()
        self._battlestations_hint = _secondary(11)
        box.rows.addWidget(self._battlestations_hint)
        line = QHBoxLayout()
        self._battlestations_label = QLabel()
        self._battlestations_label.setWordWrap(True)
        line.addWidget(self._battlestations_label, 1)
        self._battlestations_btn = RowButton(BUTTON_WIDTH)
        self._battlestations_btn.clicked.connect(self._on_battlestations_clicked)
        line.addWidget(self._battlestations_btn)
        box.rows.addLayout(line)
        self._battlestations_problem = _secondary(11)
        self._battlestations_problem.hide()
        box.rows.addWidget(self._battlestations_problem)
        name = AppSettings.get_battlestations_name()
        self._battlestations_state = self.BS_LINKED if (
            name or AppSettings.get_battlestations_token()) else self.BS_UNLINKED
        self._battlestations_name = name
        self._battlestations_failure = ""
        return box

    def set_battlestations(self, state: str, name: str = "", failure: str = "") -> None:
        """Show the link as it stands: ``BS_UNLINKED``, ``BS_WAITING`` (for
        the browser) or ``BS_LINKED`` as *name*. *failure* is why the last
        try did not link (``battlestations.LinkError.reason``), "" for none."""
        self._battlestations_state = state
        self._battlestations_name = name
        self._battlestations_failure = failure
        self._show_battlestations()

    def _show_battlestations(self) -> None:
        state = self._battlestations_state
        if state == self.BS_LINKED:
            name = self._battlestations_name or "?"
            text = tr("overlay.battlestations_linked", name=name)
            button = tr("overlay.battlestations_unlink")
        elif state == self.BS_WAITING:
            text = tr("overlay.battlestations_waiting")
            button = tr("overlay.battlestations_cancel")
        else:
            text = tr("overlay.battlestations_not_linked")
            button = tr("overlay.battlestations_link")
        self._battlestations_box.set_summary(text)
        self._battlestations_label.setText(text)
        self._battlestations_btn.setText(button)
        failure = self._battlestations_failure
        self._battlestations_problem.setVisible(bool(failure) and state == self.BS_UNLINKED)
        if failure:
            self._battlestations_problem.setText(
                tr(f"overlay.battlestations_failed_{failure}")
                if failure in ("denied", "timeout", "expired", "network", "unlinked")
                else tr("overlay.battlestations_failed_network"))

    def _on_battlestations_clicked(self) -> None:
        if self._battlestations_state == self.BS_LINKED:
            self.battlestations_unlink_requested.emit()
        elif self._battlestations_state == self.BS_WAITING:
            self.battlestations_cancel_requested.emit()
        else:
            self.battlestations_link_requested.emit()

    # -- saved layouts (#631) ------------------------------------------------

    def _build_layouts_box(self) -> FoldBox:
        """The saved layouts of tabs in windows of their own, folded."""
        fold = FoldBox()
        box = fold.rows
        self._layouts_hint = _secondary(11)
        box.addWidget(self._layouts_hint)
        self._layout_list = QListWidget()
        self._layout_list.setFixedHeight(LAYOUT_LIST_HEIGHT)
        self._layout_list.currentItemChanged.connect(lambda *_: self._sync_layout_buttons())
        self._layout_list.itemDoubleClicked.connect(lambda _: self._use_layout())
        box.addWidget(self._layout_list)
        row = QHBoxLayout()
        self._layout_use = RowButton(BUTTON_WIDTH)
        self._layout_use.clicked.connect(self._use_layout)
        self._layout_save = RowButton(BUTTON_WIDTH)
        self._layout_save.clicked.connect(self._save_layout)
        self._layout_rename = RowButton(BUTTON_WIDTH)
        self._layout_rename.clicked.connect(self._rename_layout)
        self._layout_delete = RowButton(BUTTON_WIDTH)
        self._layout_delete.clicked.connect(self._delete_layout)
        for button in (self._layout_use, self._layout_save, self._layout_rename,
                       self._layout_delete):
            row.addWidget(button)
        row.addStretch()
        box.addLayout(row)
        row = QHBoxLayout()
        self._arrange_on_label, self._arrange_as_label = QLabel(), QLabel()
        self._arrange_screen_combo = RowPicker()
        self._arrange_screen_combo.activated.connect(self._on_arrange_screen_picked)
        self._arrange_mode_combo = RowPicker()
        for mode in AppSettings.SCO_ARRANGE_MODES:
            self._arrange_mode_combo.addItem("", mode)
        self._arrange_mode_combo.setCurrentIndex(
            AppSettings.SCO_ARRANGE_MODES.index(AppSettings.get_sco_arrange_mode()))
        self._arrange_mode_combo.currentIndexChanged.connect(
            lambda i: AppSettings.set_sco_arrange_mode(self._arrange_mode_combo.itemData(i)))
        self._arrange_btn = RowButton(BUTTON_WIDTH)
        self._arrange_btn.clicked.connect(lambda: self.layout_arrange_requested.emit(
            self._arrange_mode_combo.currentData(), self._arrange_screen_combo.currentData()))
        for widget in (self._arrange_on_label, self._arrange_screen_combo,
                       self._arrange_as_label, self._arrange_mode_combo, self._arrange_btn):
            row.addWidget(widget)
        row.addStretch()
        box.addLayout(row)
        row = QHBoxLayout()
        self._put_back_btn = RowButton(BUTTON_WIDTH)
        self._put_back_btn.clicked.connect(self.layouts_put_back_requested)
        row.addWidget(self._put_back_btn)
        row.addStretch()
        box.addLayout(row)
        return fold

    def _fill_screens(self) -> None:
        """The screens the drawer can dock to and Arrange can use: the game's
        first, then each connected one, by the name Qt gives it. A saved one
        that is not connected stays saved, and reads as the game's meanwhile,
        which is where the drawer is then."""
        from src.gui import sco_detach
        own = sco_detach.picked_screen(AppSettings.get_sco_drawer_screen(), None)
        monitors = [("", "", own is None)] + [
            (screen.name(), sco_detach.monitor_text(screen), screen is own)
            for screen in sco_detach._screens()]
        arrange = sco_detach.resolved_screen_key(AppSettings.get_sco_arrange_screen())
        names = [(key, key, key == arrange) for key in sco_detach.screen_keys()]
        for combo, choices in ((self._screen_combo, monitors),
                               (self._arrange_screen_combo, names)):
            combo.blockSignals(True)
            combo.clear()
            for name, value, picked in choices:
                combo.addItem(screen_label(name), value)
                if picked:
                    combo.setCurrentIndex(combo.count() - 1)
            combo.blockSignals(False)

    def _on_screen_picked(self, index: int) -> None:
        """Save the drawer's screen, if it is another one. A saved monitor that is
        gone reads as the game's screen, so picking that one changes nothing in
        the list, but it is how to let go of the monitor (``activated``)."""
        monitor = self._screen_combo.itemData(index)
        if monitor != AppSettings.get_sco_drawer_screen():
            self._save_pick(AppSettings.set_sco_drawer_screen, monitor)

    def _on_arrange_screen_picked(self, index: int) -> None:
        """Save Arrange's, on ``activated`` for the same reason."""
        AppSettings.set_sco_arrange_screen(self._arrange_screen_combo.itemData(index) or "")

    def refresh_layouts(self) -> None:
        """List the saved layouts again, and which tabs have a window of their
        own (MainWindow calls this whenever the drawer saves a layout or moves
        its detached tabs)."""
        from src.gui.sco_detach import layout_label
        current = self._selected_layout()
        self._layout_list.clear()
        for saved in self._layouts():
            item = QListWidgetItem(layout_label(saved))
            item.setData(Qt.ItemDataRole.UserRole, saved.name)
            self._layout_list.addItem(item)
            if current and saved.name.casefold() == current.casefold():
                self._layout_list.setCurrentItem(item)
        count = self._layout_list.count()
        self._layouts_box.set_summary(tr("overlay.layouts_summary", count=count) if count
                                      else tr("overlay.layouts_summary_none"))
        if count == 0:
            item = QListWidgetItem(tr("overlay.layouts_empty"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._layout_list.addItem(item)
        self._sync_layout_buttons()
        self._show_places()
        self.refresh_picture()

    @staticmethod
    def _layouts() -> list:
        return parse_layouts(AppSettings.get_sco_tab_layouts(), set(SECTION_ICONS))

    def _selected_layout(self) -> str:
        item = self._layout_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) or "" if item is not None else ""

    def _sync_layout_buttons(self) -> None:
        picked = bool(self._selected_layout())
        for button in (self._layout_use, self._layout_rename, self._layout_delete):
            button.setEnabled(picked)

    def _use_layout(self) -> None:
        name = self._selected_layout()
        if name:
            self.layout_use_requested.emit(name)

    def _ask_name(self, text: str = "") -> str:
        name, ok = QInputDialog.getText(self, tr("overlay.layout_name_title"),
                                        tr("overlay.layout_name_prompt"), text=text)
        return layout_name(name) if ok else ""

    def _confirm_replace(self, name: str) -> bool:
        answer = QMessageBox.question(
            self, tr("overlay.layout_replace_title"),
            tr("overlay.layout_replace_body", name=name))
        return answer == QMessageBox.StandardButton.Yes

    def _save_layout(self) -> None:
        name = self._ask_name()
        if not name:
            return
        if find_layout(self._layouts(), name) is not None and not self._confirm_replace(name):
            return
        self.layout_save_requested.emit(name)

    def _rename_layout(self) -> None:
        old = self._selected_layout()
        if not old:
            return
        new = self._ask_name(old)
        if not new or new == old:
            return
        layouts = self._layouts()
        taken = find_layout(layouts, new)
        if taken is not None and taken.name.casefold() != old.casefold() \
                and not self._confirm_replace(new):
            return
        AppSettings.set_sco_tab_layouts(dump_layouts(renamed_layout(layouts, old, new)))
        self.refresh_layouts()
        self.layouts_edited.emit()

    def _delete_layout(self) -> None:
        name = self._selected_layout()
        if not name:
            return
        answer = QMessageBox.question(self, tr("overlay.layout_delete_title"),
                                      tr("overlay.layout_delete_body", name=name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        AppSettings.set_sco_tab_layouts(dump_layouts(without_layout(self._layouts(), name)))
        self.refresh_layouts()
        self.layouts_edited.emit()
