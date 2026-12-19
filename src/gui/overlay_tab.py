"""Overlay tab: start/stop and options for the Smart Citizen Overlay (SCO).

The switches persist through ``AppSettings.get_/set_sco_option``, and the
drawer position, the scan text size and the drawer hotkey through their own
getters and setters; this tab only edits them and says so. ``MainWindow``
owns the overlay itself and keeps the toolbar's Overlay button and this
tab's start button in step. It also owns the game telemetry reader (#636),
which this tab's **Read game telemetry** switch turns on and off (MainWindow
adds or removes the user.cfg lines and starts or stops the reader), and the
drawer's detached tabs (#631), whose saved layouts this tab's **Detached tab layouts**
box lists: Use, Arrange now and Put every tab back are asked of MainWindow,
while Rename and Delete only change the saved list.
"""
from __future__ import annotations

import logging
from typing import Optional

from PyQt6.QtCore import QEvent, QKeyCombination, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSlider, QTabWidget, QVBoxLayout,
    QWidget,
)

from src.gui.combo_box import NoScrollComboBox
from src.gui.global_hotkey import HOTKEY_UNSUPPORTED, hotkey_text, windows_hotkey
from src.gui.sco_telemetry import (
    STATUS_LIVE, STATUS_MESSAGES, STATUS_NO_FEED, STATUS_PASSPHRASE, STATUS_UNREADABLE,
)
from src.gui.theme import get_button_color, get_button_text_color, host_in_scroll_area
from src.utils.i18n import tr
from src.utils.sc_telemetry import PASSPHRASE_MAX_LENGTH, PASTED_SOURCE
from src.utils.sco_layouts import (
    dump_layouts, find_layout, layout_name, parse_layouts, renamed_layout, without_layout,
)
from src.utils.settings import AppSettings

logger = logging.getLogger(__name__)


DRAWER_SECTION_PREFIX = AppSettings.SCO_DRAWER_SECTION_PREFIX
ALERT_PREFIX = AppSettings.SCO_ALERT_PREFIX
SOUND_ALERT = ALERT_PREFIX + "sound"
# The game telemetry tabs (#636): their drawer switches, on their own row,
# with the Choose readings button that picks what each shows (4.0.0).
READINGS_TABS = ("ship", "player", "info")
TELEMETRY_SWITCHES = tuple(DRAWER_SECTION_PREFIX + name for name in READINGS_TABS)
# How far what hangs under a switch sits in, in its box: the scan decoder's
# text size and alerts, the drawer's sections, position and hotkey.
DRAWER_SECTION_INDENT = 22
# The hotkey box's width: room for a long combination such as Ctrl+Alt+Shift+F12.
HOTKEY_EDIT_WIDTH = 170
# A checkbox's indicator plus its gap: a switch's hint lines up with the
# checkbox text above it, not its box.
CHECK_TEXT_INDENT = 22
# The saved layouts list's height: about five rows, then it scrolls.
LAYOUT_LIST_HEIGHT = 110
# The Panel opacity slider's width (#634).
OPACITY_SLIDER_WIDTH = 180


def hotkey_problem_text(problem: str) -> str:
    """The text for a ``global_hotkey`` problem (``HOTKEY_TAKEN``, ``HOTKEY_UNSUPPORTED``)."""
    return tr(f"overlay.hotkey_{problem}")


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
    and nothing can be typed or pasted, so the Overlay tab's Clear button
    beside it empties it (``clear_hotkey``).
    ``recorded`` carries the new combination as portable text ("" when
    cleared), ``refused`` one ``windows_hotkey`` does not take: a key
    Windows has no hotkey code for (Esc, Enter), a dead key, a symbol
    another key also types, or a key other than an F key or Pause without
    Ctrl, Alt or Win (``global_hotkey.MODIFIERS_NEEDED``).
    """

    recorded = pyqtSignal(str)
    refused = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sequence = ""
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setAcceptDrops(False)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)

    def sequence(self) -> str:
        return self._sequence

    def set_sequence(self, sequence: str) -> None:
        """Show *sequence* (portable text) without announcing it."""
        self._sequence = sequence or ""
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


class OpacitySlider(QSlider):
    """The Panel opacity slider (#634): steps of
    ``AppSettings.SCO_PANEL_OPACITY_STEP`` across the setting's range, and,
    like ``NoScrollComboBox``, the mouse wheel scrolls the tab unless the
    slider has the focus."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        step = AppSettings.SCO_PANEL_OPACITY_STEP
        self.setRange(AppSettings.SCO_PANEL_OPACITY_MIN, AppSettings.SCO_PANEL_OPACITY_MAX)
        self.setSingleStep(step)
        self.setPageStep(step * 2)
        self.setTickInterval(step * 2)
        self.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # A drag or a groove click can land between steps: snap it.
        self.valueChanged.connect(self._snap)

    def _snap(self, value: int) -> None:
        snapped = AppSettings.clamp_sco_panel_opacity(value)
        if snapped != value:
            self.setValue(snapped)

    def wheelEvent(self, event):  # noqa: N802 (Qt override)
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class ReadingsDialog(QDialog):
    """Choose readings (4.0.0): the Ship, Player and Info tabs' readings to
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
        self._show_all = QPushButton()
        self._show_all.clicked.connect(lambda: self._tabs.currentWidget().show_all())
        row.addWidget(self._show_all)
        row.addStretch()
        self._close = QPushButton()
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

    def set_hidden(self, hidden) -> None:
        for tree in self.trees.values():
            tree.set_hidden(hidden)

    def _on_changed(self, hidden) -> None:
        self.set_hidden(hidden)               # the other tabs' lists keep it too
        self.changed.emit(hidden)


class OverlayTab(QWidget):
    """Start/stop button plus one checkbox per SCO option, in a titled box
    per part: scan decoder, drawer, game telemetry, blueprints from Game.log."""

    overlay_toggled = pyqtSignal(bool)
    options_changed = pyqtSignal()
    # The Panel opacity slider moved (#634): its percent, live while dragged.
    panel_opacity_changed = pyqtSignal(int)
    # The Read game telemetry switch (#636), saved before it is announced.
    read_telemetry_toggled = pyqtSignal(bool)
    # The pasted telemetry passphrase changed (saved before it is announced).
    telemetry_passphrase_changed = pyqtSignal()
    # Detached tab layouts (#631): use a saved layout, save the drawer's
    # detached tabs as one (its name), arrange them (mode, screen key) and
    # put every tab back; layouts_edited after a Rename or Delete.
    layout_use_requested = pyqtSignal(str)
    layout_save_requested = pyqtSignal(str)
    layout_arrange_requested = pyqtSignal(str, str)
    layouts_put_back_requested = pyqtSignal()
    layouts_edited = pyqtSignal()
    # Choose readings changed which readings the Ship, Player and Info tabs
    # show: the whole hidden set (MainWindow saves it).
    readings_changed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._readings_dialog: Optional[ReadingsDialog] = None
        self._checks: dict[str, QCheckBox] = {}
        self._hints: dict[str, QLabel] = {}
        self.setup_ui()

    def setup_ui(self):
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        self._title_label = QLabel()
        self._title_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        layout.addWidget(self._title_label)

        self._desc_label = QLabel()
        self._desc_label.setProperty("role", "secondary")
        self._desc_label.setStyleSheet("font-size: 11px;")
        self._desc_label.setWordWrap(True)
        layout.addWidget(self._desc_label)

        self._start_btn = QPushButton()
        self._start_btn.setCheckable(True)
        self.refresh_styles()
        self._start_btn.toggled.connect(self._on_start_toggled)
        start_row = QHBoxLayout()
        start_row.addWidget(self._start_btn)
        start_row.addStretch()
        layout.addLayout(start_row)

        # One titled box per part, as on the Config and Enhancements tabs
        # (#523): each part's switch first, what hangs under it indented.
        self._groups: dict[str, QGroupBox] = {}
        scan = self._group(layout, "scan_group")
        self._add_switch(scan, AppSettings.SCO_SCAN_DECODER)
        under = self._indented(scan)
        self._size_label, self._size_combo, row = self._picker_row(
            AppSettings.SCO_LABEL_SIZES, AppSettings.get_sco_label_size(),
            AppSettings.set_sco_label_size)
        under.addLayout(row)
        self._alerts_title = QLabel()
        under.addWidget(self._alerts_title)
        under.addLayout(self._switch_row(ALERT_PREFIX))
        self._sound_label, self._sound_combo, row = self._picker_row(
            AppSettings.SCO_ALERT_SOUNDS, AppSettings.get_sco_alert_sound(),
            AppSettings.set_sco_alert_sound)
        self._sound_preview = QPushButton()
        self._sound_preview.clicked.connect(self._preview_sound)
        row.insertWidget(2, self._sound_preview)
        under.addLayout(row)

        drawer = self._group(layout, "drawer_group")
        self._add_switch(drawer, AppSettings.SCO_DRAWER)
        under = self._indented(drawer)
        # The drawer's sections, the game telemetry tabs (#636) on a row of
        # their own, so neither row runs off a narrow window.
        under.addLayout(self._switch_row(DRAWER_SECTION_PREFIX, exclude=TELEMETRY_SWITCHES))
        row = self._switch_row(DRAWER_SECTION_PREFIX, only=TELEMETRY_SWITCHES)
        self._readings_btn = QPushButton()
        self._readings_btn.clicked.connect(self.open_readings)
        row.insertWidget(row.count() - 1, self._readings_btn)
        under.addLayout(row)
        self._add_switch(under, AppSettings.SCO_ITEM_TAGS)
        self._position_label, self._position_combo, row = self._picker_row(
            AppSettings.SCO_DRAWER_POSITIONS, AppSettings.get_sco_drawer_position(),
            AppSettings.set_sco_drawer_position)
        under.addLayout(row)
        under.addLayout(self._opacity_row())
        under.addWidget(self._opacity_hint)
        under.addLayout(self._hotkey_row())
        under.addWidget(self._hotkey_hint)
        under.addWidget(self._hotkey_problem)

        self._build_telemetry_group(layout)

        self._build_layouts_group(layout)

        self._add_switch(self._group(layout, "blueprint_watch_group"),
                         AppSettings.SCO_LIVE_BLUEPRINT_WATCH)

        layout.addStretch()

        for name in (AppSettings.SCO_SCAN_DECODER, AppSettings.SCO_DRAWER, SOUND_ALERT):
            self._checks[name].toggled.connect(self._sync_enabled)
        self._sync_enabled()

        host_in_scroll_area(self, content)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply tr() to every text-bearing widget after a language switch."""
        self._title_label.setText(tr("overlay.title"))
        self._desc_label.setText(tr("overlay.desc"))
        self._sync_start_text()
        for name, box in self._groups.items():
            box.setTitle(tr(f"overlay.{name}"))
        for name, check in self._checks.items():
            check.setText(tr(f"overlay.{name}"))
            hint = tr(f"overlay.{name}_hint")
            if name in self._hints:
                self._hints[name].setText(hint)
            else:
                check.setToolTip(hint)                # a switch in a row: no room under it
        for label, combo, title, item_prefix in (
                (self._position_label, self._position_combo, "overlay.drawer_position",
                 "overlay.position_"),
                (self._size_label, self._size_combo, "overlay.label_size", "overlay.size_"),
                (self._sound_label, self._sound_combo, "overlay.alert_sound_choice",
                 "overlay.sound_")):
            label.setText(tr(title))
            for i in range(combo.count()):
                combo.setItemText(i, tr(f"{item_prefix}{combo.itemData(i)}"))
        self._alerts_title.setText(tr("overlay.alerts_title"))
        self._sound_preview.setText(tr("overlay.sound_preview"))
        self._sound_preview.setToolTip(tr("overlay.sound_preview_hint"))
        self._opacity_label.setText(tr("overlay.panel_opacity"))
        self._opacity_hint.setText(tr("overlay.panel_opacity_hint"))
        self._show_opacity(self._opacity_slider.value())
        self._hotkey_label.setText(tr("overlay.drawer_hotkey"))
        self._hotkey_clear.setText(tr("overlay.drawer_hotkey_clear"))
        self._hotkey_hint.setText(tr("overlay.drawer_hotkey_hint"))
        self._show_hotkey_problem()
        self._readings_btn.setText(tr("overlay.choose_readings"))
        self._readings_btn.setToolTip(tr("overlay.choose_readings_hint"))
        if self._readings_dialog is not None:
            self._readings_dialog.retranslate_ui()
        self._read_telemetry.setText(tr("overlay.read_telemetry"))
        self._read_telemetry_hint.setText(tr("overlay.read_telemetry_hint"))
        self._passphrase_edit.setPlaceholderText(tr("overlay.passphrase_placeholder"))
        self._passphrase_paste.setText(tr("overlay.passphrase_paste"))
        self._passphrase_hint.setText(tr("overlay.passphrase_hint"))
        self._show_telemetry_status()
        self._layouts_hint.setText(tr("overlay.layouts_hint"))
        for button, key in ((self._layout_use, "layout_use"),
                            (self._layout_save, "layout_save_as"),
                            (self._layout_rename, "layout_rename"),
                            (self._layout_delete, "layout_delete"),
                            (self._arrange_btn, "arrange_now"),
                            (self._put_back_btn, "put_all_back")):
            button.setText(tr(f"overlay.{key}"))
        self._arrange_on_label.setText(tr("overlay.arrange_on"))
        self._arrange_as_label.setText(tr("overlay.arrange_as"))
        for i in range(self._arrange_mode_combo.count()):
            self._arrange_mode_combo.setItemText(
                i, tr(f"sco.arrange_{self._arrange_mode_combo.itemData(i)}"))
        self._fill_arrange_screens()          # the game's screen is a translated name
        self.refresh_layouts()

    def open_readings(self) -> None:
        """Choose readings: the Ship, Player and Info lists, in a window of
        their own that stays while the player plays."""
        if self._readings_dialog is None:
            self._readings_dialog = ReadingsDialog(AppSettings.get_sco_hidden_readings(), self)
            self._readings_dialog.changed.connect(self.readings_changed)
        else:
            self._readings_dialog.set_hidden(AppSettings.get_sco_hidden_readings())
        self._readings_dialog.show()
        self._readings_dialog.raise_()

    def set_hidden_readings(self, hidden) -> None:
        """A gear in the drawer changed them: an open Choose readings follows."""
        if self._readings_dialog is not None:
            self._readings_dialog.set_hidden(hidden)

    def refresh_styles(self) -> None:
        """Re-apply the theme's button colours (MainWindow calls this after a
        live theme swap, with its toolbar buttons)."""
        self._start_btn.setStyleSheet(
            f"background-color: {get_button_color('open')}; "
            f"color: {get_button_text_color()}; font-weight: bold; padding: 6px;")

    def set_running(self, running: bool) -> None:
        """Mirror the overlay's state without asking for a change."""
        self._start_btn.blockSignals(True)
        self._start_btn.setChecked(running)
        self._start_btn.blockSignals(False)
        self._sync_start_text()

    def set_option(self, name: str, on: bool) -> None:
        """Mirror a switch changed elsewhere (the SCO drawer) without
        re-saving it or emitting ``options_changed``."""
        check = self._checks[name]
        check.blockSignals(True)
        check.setChecked(on)
        check.blockSignals(False)

    # -- game telemetry (#636) -----------------------------------------------

    def _build_telemetry_group(self, layout: QVBoxLayout) -> None:
        """The Game telemetry box: the Read game telemetry switch (off by
        default, this PC's own), its hint and the reader's status."""
        box = self._group(layout, "telemetry_group")
        self._read_telemetry = QCheckBox()
        self._read_telemetry.setChecked(AppSettings.get_sco_read_telemetry())
        self._read_telemetry.toggled.connect(self._on_read_telemetry_toggled)
        box.addWidget(self._read_telemetry)
        self._read_telemetry_hint = QLabel()
        self._read_telemetry_hint.setProperty("role", "secondary")
        self._read_telemetry_hint.setStyleSheet(
            f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        self._read_telemetry_hint.setWordWrap(True)
        box.addWidget(self._read_telemetry_hint)
        self._telemetry_status_label = QLabel()
        self._telemetry_status_label.setStyleSheet(f"margin-left: {CHECK_TEXT_INDENT}px;")
        self._telemetry_status_label.setWordWrap(True)
        box.addWidget(self._telemetry_status_label)
        self._build_passphrase_row(box)
        self._telemetry_status = "off" if not self._read_telemetry.isChecked() else "waiting"
        self._telemetry_cfg_failed: list = []
        self._telemetry_game_missing = False
        self._passphrase_source = ""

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
        self._passphrase_paste = QPushButton()
        self._passphrase_paste.clicked.connect(self._paste_passphrase)
        line.addWidget(self._passphrase_paste)
        rows.addLayout(line)
        self._passphrase_hint = QLabel()
        self._passphrase_hint.setProperty("role", "secondary")
        self._passphrase_hint.setStyleSheet("font-size: 11px;")
        self._passphrase_hint.setWordWrap(True)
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
        self.read_telemetry_toggled.emit(on)

    def set_telemetry_status(self, status: str, cfg_failed=(), game_missing=False) -> None:
        """Show the reader's status (one of ``sco_telemetry.STATUSES``), the
        user.cfg files the switch could not change, and whether the feed
        leaves out the game's FPS, ping and shard (Star Citizen 4.10, #645)."""
        self._telemetry_status = status
        self._telemetry_cfg_failed = [str(path) for path in cfg_failed]
        self._telemetry_game_missing = bool(game_missing)
        self._show_telemetry_status()

    def _show_telemetry_status(self) -> None:
        text = tr("overlay.telemetry_status",
                  status=tr(f"sco.telemetry_status_{self._telemetry_status}"))
        if self._telemetry_status in (STATUS_NO_FEED, STATUS_UNREADABLE, STATUS_PASSPHRASE):
            text += "\n" + tr(STATUS_MESSAGES[self._telemetry_status])
        if self._telemetry_status == STATUS_LIVE and self._passphrase_source:
            if self._passphrase_source == PASTED_SOURCE:
                text += "\n" + tr("overlay.passphrase_pasted")
            else:
                text += "\n" + tr("overlay.passphrase_from_profile",
                                  channel=self._passphrase_source)
        if self._telemetry_game_missing:
            text += "\n" + tr("sco.telemetry_needs_5_0")
        if self._telemetry_cfg_failed:
            failed = "\n".join(self._telemetry_cfg_failed)
            text += "\n" + tr("overlay.telemetry_cfg_failed", files=failed)
        self._telemetry_status_label.setText(text)
        self._passphrase_row.setVisible(self._telemetry_status == STATUS_PASSPHRASE
                                        or bool(self._passphrase_edit.text()))

    # -- detached tab layouts (#631) -----------------------------------------

    def _build_layouts_group(self, layout: QVBoxLayout) -> None:
        box = self._group(layout, "layouts_group")
        self._layouts_hint = QLabel()
        self._layouts_hint.setProperty("role", "secondary")
        self._layouts_hint.setStyleSheet("font-size: 11px;")
        self._layouts_hint.setWordWrap(True)
        box.addWidget(self._layouts_hint)
        self._layout_list = QListWidget()
        self._layout_list.setFixedHeight(LAYOUT_LIST_HEIGHT)
        self._layout_list.currentItemChanged.connect(lambda *_: self._sync_layout_buttons())
        self._layout_list.itemDoubleClicked.connect(lambda _: self._use_layout())
        box.addWidget(self._layout_list)
        row = QHBoxLayout()
        self._layout_use = QPushButton()
        self._layout_use.clicked.connect(self._use_layout)
        self._layout_save = QPushButton()
        self._layout_save.clicked.connect(self._save_layout)
        self._layout_rename = QPushButton()
        self._layout_rename.clicked.connect(self._rename_layout)
        self._layout_delete = QPushButton()
        self._layout_delete.clicked.connect(self._delete_layout)
        for button in (self._layout_use, self._layout_save, self._layout_rename,
                       self._layout_delete):
            row.addWidget(button)
        row.addStretch()
        box.addLayout(row)
        row = QHBoxLayout()
        self._arrange_on_label, self._arrange_as_label = QLabel(), QLabel()
        self._arrange_screen_combo = NoScrollComboBox()
        self._arrange_screen_combo.currentIndexChanged.connect(self._on_arrange_screen_picked)
        self._arrange_mode_combo = NoScrollComboBox()
        for mode in AppSettings.SCO_ARRANGE_MODES:
            self._arrange_mode_combo.addItem("", mode)
        self._arrange_mode_combo.setCurrentIndex(
            AppSettings.SCO_ARRANGE_MODES.index(AppSettings.get_sco_arrange_mode()))
        self._arrange_mode_combo.currentIndexChanged.connect(
            lambda i: AppSettings.set_sco_arrange_mode(self._arrange_mode_combo.itemData(i)))
        self._arrange_btn = QPushButton()
        self._arrange_btn.clicked.connect(lambda: self.layout_arrange_requested.emit(
            self._arrange_mode_combo.currentData(), self._arrange_screen_combo.currentData()))
        for widget in (self._arrange_on_label, self._arrange_screen_combo,
                       self._arrange_as_label, self._arrange_mode_combo, self._arrange_btn):
            row.addWidget(widget)
        row.addStretch()
        box.addLayout(row)
        row = QHBoxLayout()
        self._put_back_btn = QPushButton()
        self._put_back_btn.clicked.connect(self.layouts_put_back_requested)
        row.addWidget(self._put_back_btn)
        row.addStretch()
        box.addLayout(row)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        # Monitors come and go: the screen list is read each time the tab shows.
        super().showEvent(event)
        self._fill_arrange_screens()

    def _fill_arrange_screens(self) -> None:
        """The screens Arrange can use: the game's first, then each connected
        one, by the name Qt gives it."""
        from src.gui.sco_detach import resolved_screen_key, screen_keys, screen_label
        combo = self._arrange_screen_combo
        saved = resolved_screen_key(AppSettings.get_sco_arrange_screen())
        combo.blockSignals(True)
        combo.clear()
        for key in screen_keys():
            combo.addItem(screen_label(key), key)
        combo.setCurrentIndex(max(combo.findData(saved), 0))
        combo.blockSignals(False)

    def _on_arrange_screen_picked(self, index: int) -> None:
        AppSettings.set_sco_arrange_screen(self._arrange_screen_combo.itemData(index) or "")

    def refresh_layouts(self) -> None:
        """List the saved layouts again (MainWindow calls this whenever the
        drawer saves a layout or moves its detached tabs)."""
        from src.gui.sco_detach import layout_label
        current = self._selected_layout()
        self._layout_list.clear()
        for saved in self._layouts():
            item = QListWidgetItem(layout_label(saved))
            item.setData(Qt.ItemDataRole.UserRole, saved.name)
            self._layout_list.addItem(item)
            if current and saved.name.casefold() == current.casefold():
                self._layout_list.setCurrentItem(item)
        if self._layout_list.count() == 0:
            item = QListWidgetItem(tr("overlay.layouts_empty"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._layout_list.addItem(item)
        self._sync_layout_buttons()

    @staticmethod
    def _layouts() -> list:
        from src.gui.sco_overlay import SECTION_ICONS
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

    def _sync_start_text(self) -> None:
        key = "overlay.stop_btn" if self._start_btn.isChecked() else "overlay.start_btn"
        self._start_btn.setText(tr(key))

    def _on_start_toggled(self, on: bool) -> None:
        self._sync_start_text()
        self.overlay_toggled.emit(on)

    def _on_option_toggled(self, name: str, on: bool) -> None:
        AppSettings.set_sco_option(name, on)
        self.options_changed.emit()

    def _group(self, layout: QVBoxLayout, name: str) -> QVBoxLayout:
        """A titled box (``overlay.<name>``) added to *layout*; returns its layout."""
        box = QGroupBox()
        self._groups[name] = box
        layout.addWidget(box)
        return QVBoxLayout(box)

    @staticmethod
    def _indented(box: QVBoxLayout) -> QVBoxLayout:
        """A layout in *box* for what hangs under its switch, set in."""
        under = QVBoxLayout()
        under.setContentsMargins(DRAWER_SECTION_INDENT, 0, 0, 0)
        box.addLayout(under)
        return under

    def _new_switch(self, name: str) -> QCheckBox:
        check = QCheckBox()
        check.setChecked(AppSettings.get_sco_option(name))
        check.toggled.connect(lambda on, n=name: self._on_option_toggled(n, on))
        self._checks[name] = check
        return check

    def _add_switch(self, box: QVBoxLayout, name: str) -> None:
        """A switch with its hint under it."""
        box.addWidget(self._new_switch(name))
        hint = QLabel()
        hint.setProperty("role", "secondary")
        hint.setStyleSheet(f"font-size: 11px; margin-left: {CHECK_TEXT_INDENT}px;")
        hint.setWordWrap(True)
        box.addWidget(hint)
        self._hints[name] = hint

    def _switch_row(self, prefix: str, only=None, exclude=()) -> QHBoxLayout:
        """The switches named *prefix*..., side by side, in the settings' order
        (their hints become tooltips): only those in *only* when given, and
        none in *exclude*."""
        row = QHBoxLayout()
        for name in AppSettings.SCO_OPTION_SETTING:
            if (name.startswith(prefix) and name not in exclude
                    and (only is None or name in only)):
                row.addWidget(self._new_switch(name))
                row.addSpacing(8)
        row.addStretch()
        return row

    def _picker_row(self, choices: tuple, current: str,
                    save) -> tuple[QLabel, NoScrollComboBox, QHBoxLayout]:
        """A label and a drop-down of *choices* (setting values; their texts
        come from ``retranslate_ui``). A pick is saved with *save* and
        announced with ``options_changed``."""
        label, combo = QLabel(), NoScrollComboBox()
        for choice in choices:
            combo.addItem("", choice)
        combo.setCurrentIndex(choices.index(current))
        combo.currentIndexChanged.connect(lambda index: self._on_pick(save, combo.itemData(index)))
        row = QHBoxLayout()
        row.addWidget(label)
        row.addWidget(combo)
        row.addStretch()
        return label, combo, row

    def _on_pick(self, save, value: str) -> None:
        save(value)
        self.options_changed.emit()

    def _preview_sound(self) -> None:
        """Play the sound picked for the "sound" alert, as a scan would."""
        from src.gui.sco_overlay import play_alert_sound
        play_alert_sound(self._sound_combo.currentData())

    def _opacity_row(self) -> QHBoxLayout:
        """Panel opacity (#634): how solid the drawer and its detached tabs
        are over the game."""
        self._opacity_label = QLabel()
        self._opacity_slider = OpacitySlider()
        self._opacity_slider.setFixedWidth(OPACITY_SLIDER_WIDTH)
        self._opacity_slider.setValue(AppSettings.get_sco_panel_opacity())
        self._opacity_value = QLabel()
        self._opacity_hint = QLabel()
        self._opacity_hint.setProperty("role", "secondary")
        self._opacity_hint.setStyleSheet("font-size: 11px;")
        self._opacity_hint.setWordWrap(True)
        self._opacity_slider.valueChanged.connect(self._on_opacity_moved)
        self._opacity_slider.sliderReleased.connect(self._save_opacity)
        row = QHBoxLayout()
        row.addWidget(self._opacity_label)
        row.addWidget(self._opacity_slider)
        row.addWidget(self._opacity_value)
        row.addStretch()
        return row

    def _show_opacity(self, percent: int) -> None:
        self._opacity_value.setText(tr("overlay.panel_opacity_value", percent=percent))

    def _on_opacity_moved(self, percent: int) -> None:
        """Show and apply each step at once; save once a drag is let go (a
        key press, a wheel step or a groove click saves at once)."""
        if percent != AppSettings.clamp_sco_panel_opacity(percent):
            return                              # OpacitySlider snaps it next
        self._show_opacity(percent)
        self.panel_opacity_changed.emit(percent)
        if not self._opacity_slider.isSliderDown():
            self._save_opacity()

    def _save_opacity(self) -> None:
        AppSettings.set_sco_panel_opacity(self._opacity_slider.value())

    def _hotkey_row(self) -> QHBoxLayout:
        """Drawer hotkey box (one key combination: a key with Ctrl, Alt or
        Win, and Shift if wanted, or an F key or Pause alone), with its hint
        and, when it cannot be used, why."""
        self._hotkey_label = QLabel()
        self._hotkey_edit = HotkeyEdit()
        self._hotkey_edit.setFixedWidth(HOTKEY_EDIT_WIDTH)
        self._hotkey_edit.set_sequence(AppSettings.get_sco_drawer_hotkey())
        self._hotkey_edit.recorded.connect(self._on_hotkey_recorded)
        self._hotkey_edit.refused.connect(lambda: self.set_hotkey_problem(HOTKEY_UNSUPPORTED))
        self._hotkey_hint = QLabel()
        self._hotkey_hint.setProperty("role", "secondary")
        self._hotkey_hint.setStyleSheet("font-size: 11px;")
        self._hotkey_hint.setWordWrap(True)
        self._hotkey_problem = QLabel()
        self._hotkey_problem.setStyleSheet("color: #ff9800; font-size: 11px;")
        self._hotkey_problem.setWordWrap(True)
        self._hotkey_problem.hide()
        self._problem = ""
        # The box takes every key as the hotkey, so this is how it is emptied.
        self._hotkey_clear = QPushButton()
        self._hotkey_clear.clicked.connect(self._hotkey_edit.clear_hotkey)
        row = QHBoxLayout()
        row.addWidget(self._hotkey_label)
        row.addWidget(self._hotkey_edit)
        row.addWidget(self._hotkey_clear)
        row.addStretch()
        return row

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

    def _sync_enabled(self) -> None:
        """Grey out what hangs under a switch that is off (kept, not changed)."""
        decoder_on = self._checks[AppSettings.SCO_SCAN_DECODER].isChecked()
        drawer_on = self._checks[AppSettings.SCO_DRAWER].isChecked()
        for name, check in self._checks.items():
            for prefix, on in ((DRAWER_SECTION_PREFIX, drawer_on), (ALERT_PREFIX, decoder_on)):
                if name.startswith(prefix):
                    check.setEnabled(on)
        for widget in (self._size_label, self._size_combo, self._alerts_title):
            widget.setEnabled(decoder_on)
        # The sound picker hangs under the "Play a sound" switch.
        sound_on = decoder_on and self._checks[SOUND_ALERT].isChecked()
        for widget in (self._sound_label, self._sound_combo, self._sound_preview):
            widget.setEnabled(sound_on)
        for widget in (self._checks[AppSettings.SCO_ITEM_TAGS],
                       self._hints[AppSettings.SCO_ITEM_TAGS],
                       self._position_label, self._position_combo, self._hotkey_label,
                       self._hotkey_edit, self._hotkey_hint):
            widget.setEnabled(drawer_on)
        self._hotkey_clear.setEnabled(drawer_on and bool(self._hotkey_edit.sequence()))
