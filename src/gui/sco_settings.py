"""The drawer's **Settings** tab (5.0.0): the overlay's settings in game, so that turning a tab
on or off, or making the drawer easier to see through, needs no alt-tab.

It has only what the running overlay takes at once. What Star Citizen reads as it starts (Enable
game telemetry's lines in user.cfg, everything in global.ini) is not here, and neither is what
would take this tab away (the drawer's own switch and this tab's), send the drawer to another
screen, or give something access to the game or this PC (game controls, the tablet view).

``SettingsPage`` saves a change through ``AppSettings`` as it is made and then announces it, as
the Overlay and Safe Citizen tabs do. ``MainWindow`` hands it on to the overlay and to those
tabs, and calls ``refresh`` after a change made there. Like Layouts it is no section: it never
leaves the drawer, and a tablet, which anyone on the network can open, never has it.
"""
from __future__ import annotations

from typing import Callable, Iterable, Optional

from PyQt6.QtCore import QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider, QVBoxLayout,
    QWidget,
)

from src.gui.combo_box import NarrowComboBox, WheelOnlyWithFocus
from src.gui.enhancements_widgets import WrappingCheckBox
from src.gui.overlay_tab import (
    ALERT_PREFIX, BIGGER_ALERT, CONTROLS_SWITCH, CRAFTING_SWITCH, DRAWER_SECTION_PREFIX,
    LAYOUTS_SWITCH, MINERALS_SWITCH, NEED_TELEMETRY, SHOWS_ICONS, SOUND_ALERT, WARNING_COLOR,
    DrawerSizeControls, TransparencySlider, overlay_theme_name, switch_text,
)
from src.gui.overlay_tab_widgets import icon_pixmap
from src.gui.safe_citizen_tab import VolumeSlider
from src.gui.sco_cockpit import PAGES
from src.gui.sco_overlay import (
    ALERTS, COCKPIT_FOR, DEFAULT_OVERLAY_COLORS, SECTION_ICONS, OverlayColors, switched_on,
)
from src.gui.sco_landscape import Groups, Halves, Strip
from src.gui.sco_scale import ArrowButton, StripBox
from src.gui.wrap_layout import WrapLayout
from src.utils import safe_citizen as sc
from src.utils import sco_themes
from src.utils.i18n import tr
from src.utils.sco_scan_area import DEFAULT_AREA
from src.utils.settings import AppSettings

# How far a group's rows sit in under its heading, and what hangs under a row under that row.
GROUP_INSET, ROW_INSET = 18, 22
# The lists and the slider: all as wide, unless a longer choice needs more.
CONTROL_WIDTH = 148
# The tick box, as the drawer's style sheet draws the others, and a row's icon.
BOX, ICON = 12, 16
# The line that says what a tab needs.
NOTE_PX = 11


class SettingTick(WrappingCheckBox):
    """A tick box in the drawer, whose text goes on to the next line where the width runs out,
    in the overlay's own colors."""

    # The drawer is narrower than the Enhancements tab, and its rows are closer.
    NARROWEST, LOWEST, STEP = 120, 22, 20

    def __init__(self, inset: int = 0, parent=None):
        super().__init__("", marks=False, inset=inset, parent=parent)
        self.colors: OverlayColors = DEFAULT_OVERLAY_COLORS
        self.icon_name = ""

    def set_colors(self, colors: OverlayColors) -> None:
        self.colors = colors
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        box, text = self._drawn()
        on, lit = self.isChecked(), self.isEnabled()
        painter = QPainter(self)
        color = QColor(self.colors.text if lit else self.colors.secondary)
        accent = QColor(self.colors.accent if lit else self.colors.secondary)
        square = QRect(box.left(), box.center().y() - BOX // 2 + 2, BOX - 1, BOX - 1)
        painter.setPen(accent if on else color)
        painter.setBrush(accent if on else Qt.BrushStyle.NoBrush)
        painter.drawRect(square)
        if self.icon_name:
            icon = icon_pixmap(
                self.icon_name, QColor(self.colors.accent if on and lit else self.colors.secondary),
                ICON)
            painter.drawPixmap(self._inset + self.STEP, square.center().y() - ICON // 2 + 1, icon)
        painter.setPen(color)
        painter.drawText(text.adjusted(0, 0, 2, 0), self._FLAGS, self.text())
        painter.end()


class SettingPicker(WheelOnlyWithFocus, NarrowComboBox):
    """A list on the page. Nothing here ever has the focus, so the wheel over it scrolls the
    page and never changes it."""

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return super().minimumSizeHint().expandedTo(QSize(CONTROL_WIDTH, 0))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return self.sizeHint()


class GroupHeading(QLabel):
    """A group's name, which opens and closes it as its arrow does."""

    clicked = pyqtSignal()

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt's name)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class SettingsGroup(QWidget):
    """Some of the settings under a heading. Open or closed, it stays so while the app runs."""

    def __init__(self, title_key: str, is_open: bool):
        super().__init__()
        self.title_key = title_key
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(3)
        line = QHBoxLayout()
        line.setSpacing(2)
        self.arrow = ArrowButton(is_open)
        self.arrow.clicked.connect(lambda: self.set_open(self._body.isHidden()))
        line.addWidget(self.arrow)
        self.heading = GroupHeading()
        self.heading.setCursor(Qt.CursorShape.PointingHandCursor)
        self.heading.clicked.connect(self.arrow.click)
        line.addWidget(self.heading, 1)
        column.addLayout(line)
        self._body = QWidget()
        self.rows = StripBox(self._body)
        self.rows.setContentsMargins(GROUP_INSET, 0, 0, 4)
        self.rows.setSpacing(3)
        column.addWidget(self._body)
        self._body.setHidden(not is_open)

    def is_open(self) -> bool:
        return not self._body.isHidden()

    def set_open(self, is_open: bool) -> None:
        self._body.setHidden(not is_open)
        self.arrow.set_open(is_open)

    def add_line(self, first: QWidget, *others: QWidget, inset: int = 0) -> None:
        """A line of the group. *first* takes the room the *others* leave, which go on to the
        next line where they do not fit beside it. A tick by itself wraps its own text."""
        line = QWidget()
        line.setContentsMargins(inset, 0, 0, 0)         # a WrapLayout has none of its own
        row = WrapLayout(line, gap=6, line_gap=2) if others else QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        if others:
            # Never narrower than its text: a WrapLayout gives nothing a second line of its own.
            first.setSizePolicy(QSizePolicy.Policy.MinimumExpanding,
                                first.sizePolicy().verticalPolicy())
        for widget in (first, *others):
            row.addWidget(widget)
        self.rows.addWidget(line)


class SettingsPage(QWidget):
    """The tab (see the module's docstring)."""

    # An overlay setting was changed, and saved.
    changed = pyqtSignal()
    # Transparency moves: how solid the drawer is now, in percent. Saved once it is let go.
    opacity_moved = pyqtSignal(int)
    # A Safe Citizen setting was changed, and saved.
    safe_citizen_changed = pyqtSignal()
    # Volume was let go: Safe Citizen's test line plays, as on its own tab.
    voice_test_requested = pyqtSignal()
    scan_area_requested = pyqtSignal()
    scan_area_reset_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colors = DEFAULT_OVERLAY_COLORS
        # The overlay's switches by their names (AppSettings.SCO_OPTION_SETTING), the other
        # ticks and the lists by their own, with what each list's choices are called.
        self.switches: dict[str, SettingTick] = {}
        self.ticks: dict[str, SettingTick] = {}
        self.alerts: dict[str, SettingTick] = {}
        self.pickers: dict[str, SettingPicker] = {}
        self._named: dict[str, Callable[[str], str]] = {}
        self._labels: dict[str, QLabel] = {}
        self.notes: dict[str, QLabel] = {}
        # What sets each tick's text.
        self._texts: dict[SettingTick, Callable[[], str]] = {}

        content = QWidget()
        column = StripBox(content)
        column.setContentsMargins(0, 0, 4, 0)
        column.setSpacing(5)
        self.groups = (self._features(), self._target_minerals(), self._safe_citizen(),
                       self._appearance())         # always the last
        for group in self.groups:
            column.addWidget(group)
        column.addStretch(1)
        self._area = QScrollArea()
        self._area.setWidgetResizable(True)
        self._area.setFrameShape(QFrame.Shape.NoFrame)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setWidget(content)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 4, 0, 0)
        page.addWidget(self._area)
        self.retranslate_ui()
        self.refresh()

    def strip(self) -> Strip:
        """The tab in the drawer's landscape: the groups side by side, the longest
        of them in two columns itself."""
        features, minerals, safe_citizen, looks = self.groups

        def shares(width: int):
            if width >= 1200:
                return [([features], 2), ([minerals], 1), ([safe_citizen], 1), ([looks], 1)]
            if width >= 860:
                return [([features], 2), ([minerals, safe_citizen], 1), ([looks], 1)]
            return [([features], 2), ([minerals, safe_citizen, looks], 1)]
        return Strip(self._area.widget(), Groups(shares),
                     inner=[(features.rows, Halves(features.rows))])

    # -- building it ----------------------------------------------------------

    def _features(self) -> SettingsGroup:
        """The Overlay tab's Overlay features, in its order."""
        group = SettingsGroup("overlay.shows_group", True)
        group.add_line(self._switch(AppSettings.SCO_SCAN_DECODER))
        group.add_line(*self._pick("result_place", AppSettings.SCO_RESULT_PLACES,
                                   AppSettings.set_sco_result_place), inset=ROW_INSET)
        self.set_area_btn, self.reset_area_btn = QPushButton(), QPushButton()
        self.set_area_btn.clicked.connect(self.scan_area_requested)
        self.reset_area_btn.clicked.connect(self.scan_area_reset_requested)
        self.reset_area_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        group.add_line(self.set_area_btn, self.reset_area_btn, inset=ROW_INSET)
        for name in SECTION_ICONS:
            switch = DRAWER_SECTION_PREFIX + name
            tick = self._switch(switch)
            if switch in NEED_TELEMETRY:
                self.notes[switch] = QLabel()
                group.add_line(tick, self.notes[switch])
            else:
                group.add_line(tick)
            if switch == CRAFTING_SWITCH:
                group.add_line(self._switch(AppSettings.SCO_ITEM_TAGS), inset=ROW_INSET)
        group.add_line(self._switch(LAYOUTS_SWITCH))
        group.add_line(self._switch(AppSettings.SCO_LIVE_BLUEPRINT_WATCH))
        group.add_line(self._tick("advanced_telemetry", AppSettings.set_sco_advanced_telemetry))
        return group

    def _target_minerals(self) -> SettingsGroup:
        group = SettingsGroup("overlay.alerts_group", False)
        for name in ALERTS:
            tick = self._switch(ALERT_PREFIX + name)
            if ALERT_PREFIX + name == SOUND_ALERT:
                group.add_line(tick, self._list(
                    "sound", AppSettings.SCO_ALERT_SOUNDS,
                    lambda sound: self._save(AppSettings.set_sco_alert_sound, sound),
                    lambda sound: tr(f"overlay.sound_{sound}")))
            else:
                group.add_line(tick)
        return group

    def _appearance(self) -> SettingsGroup:
        group = SettingsGroup("config.appearance_group", False)
        group.add_line(*self._pick("theme", sco_themes.THEME_CHOICES, AppSettings.set_sco_theme,
                                   overlay_theme_name))
        group.add_line(self._tick("theme_follow_ship", AppSettings.set_sco_theme_follow_ship))
        group.add_line(*self._pick("theme_not_in_ship", sco_themes.NOT_IN_SHIP_CHOICES,
                                   AppSettings.set_sco_theme_not_in_ship, overlay_theme_name))
        self.transparency = TransparencySlider()
        self.transparency.valueChanged.connect(self._on_transparency_moved)
        self.transparency.sliderReleased.connect(self._save_opacity)
        self._percent = QLabel()
        group.add_line(self._label("transparency"), self._beside(self.transparency, self._percent))
        group.add_line(*self._pick(
            "drawer_position", AppSettings.SCO_DRAWER_POSITIONS,
            AppSettings.set_sco_drawer_position, lambda spot: tr(f"overlay.position_{spot}")))
        group.add_line(self._tick("landscape", AppSettings.set_sco_landscape))
        # How large the drawer opens. It takes the size once a slider is let go:
        # at the left edge a wider drawer would take the slider out from under
        # the pointer.
        controls = self.size_controls = DrawerSizeControls(QPushButton(), self)
        group.add_line(self._label("drawer_height"),
                       self._beside(controls.height, controls.height_value))
        group.add_line(self._label("drawer_width"),
                       self._beside(controls.width, controls.width_value))
        controls.reset.setFixedWidth(CONTROL_WIDTH)
        group.add_line(QWidget(), controls.reset)
        controls.saved.connect(self.changed)
        group.add_line(*self._pick("label_size", AppSettings.SCO_LABEL_SIZES,
                                   AppSettings.set_sco_label_size,
                                   lambda size: tr(f"overlay.size_{size}")))
        group.add_line(self._tick("scale_with_window", AppSettings.set_sco_scale_with_window))
        return group

    @staticmethod
    def _beside(slider: QSlider, value: QLabel) -> QWidget:
        """A slider with what it stands at, as wide together as a list."""
        both = QWidget()
        both.setFixedWidth(CONTROL_WIDTH)
        line = QHBoxLayout(both)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(slider, 1)
        line.addWidget(value)
        return both

    def _safe_citizen(self) -> SettingsGroup:
        group = self.safe_citizen_group = SettingsGroup("tabs.safe_citizen", False)
        self.safe_citizen_on = self._safe_tick("safe_citizen.title_on", self._turn_safe_citizen)
        group.add_line(self.safe_citizen_on)
        label = self._labels["safe_citizen.voice"] = QLabel()
        self.voice = self._list("voice", sc.VOICE_CHOICES, self._save_voice,
                                lambda voice: tr(f"safe_citizen.voice_{voice}"))
        group.add_line(label, self.voice)
        label = self._labels["safe_citizen.volume"] = QLabel()
        self.volume, self._volume_percent = VolumeSlider(), QLabel()
        self.volume.valueChanged.connect(self._save_volume)
        self.volume.let_go.connect(self.voice_test_requested)
        group.add_line(label, self._beside(self.volume, self._volume_percent))
        for alert in sc.ALERT_IDS:
            self.alerts[alert] = self._safe_tick(
                f"safe_citizen.alert_{alert}", lambda on, a=alert: self._save_alert(a, on))
            group.add_line(self.alerts[alert])
        return group

    def _new_tick(self, text: Callable[[], str], toggled: Callable[[bool], None]) -> SettingTick:
        tick = SettingTick()
        self._texts[tick] = text
        tick.toggled.connect(toggled)
        return tick

    def _switch(self, name: str) -> SettingTick:
        """One of the overlay's switches, by its text on the Overlay tab."""
        tick = self.switches[name] = self._new_tick(
            lambda: switch_text(name), lambda on: self._save_switch(name, on))
        section = name.removeprefix(DRAWER_SECTION_PREFIX)
        icon = SHOWS_ICONS.get(name, section if section != name else "")
        if icon:
            # Its width counts, though paintEvent draws one in the overlay's colors.
            tick.icon_name = icon
            tick.setIcon(QIcon(icon_pixmap(icon, QColor(self._colors.accent), ICON)))
        return tick

    def _tick(self, name: str, save: Callable[[bool], None]) -> SettingTick:
        """A tick that is no switch of the overlay's, by its text on the Overlay tab."""
        tick = self.ticks[name] = self._new_tick(
            lambda: tr(f"overlay.{name}"), lambda on: self._save(save, on))
        return tick

    def _safe_tick(self, key: str, toggled: Callable[[bool], None]) -> SettingTick:
        return self._new_tick(lambda: tr(key), toggled)

    def _label(self, name: str) -> QLabel:
        label = self._labels[f"overlay.{name}"] = QLabel()
        return label

    def _list(self, name: str, choices: Iterable[str], picked: Callable[[str], None],
              named: Callable[[str], str]) -> SettingPicker:
        """A list of *choices* (setting values), which hands the one picked to *picked*.
        *named* gives each one's text."""
        picker = self.pickers[name] = SettingPicker()
        self._named[name] = named
        for choice in choices:
            picker.addItem("", choice)
        picker.currentIndexChanged.connect(lambda index: picked(picker.itemData(index)))
        return picker

    def _pick(self, name: str, choices: Iterable[str], save: Callable[[str], None],
              named: Optional[Callable[[str], str]] = None) -> tuple[QLabel, SettingPicker]:
        """A setting of the overlay's with a list: its name and the list."""
        return self._label(name), self._list(
            name, choices, lambda choice: self._save(save, choice),
            named or (lambda choice: tr(f"overlay.{name}_{choice}")))

    # -- how it stands --------------------------------------------------------

    def refresh(self) -> None:
        """Show every setting as it is saved now, and announce none."""
        shown = switched_on()
        for name, tick in self.switches.items():
            self._set(tick, tick.setChecked, shown[name])
        telemetry = AppSettings.get_sco_read_telemetry()
        for name, on in (
                ("advanced_telemetry", telemetry and AppSettings.get_sco_advanced_telemetry()),
                ("theme_follow_ship", AppSettings.get_sco_theme_follow_ship()),
                ("scale_with_window", AppSettings.get_sco_scale_with_window()),
                ("landscape", AppSettings.get_sco_landscape())):
            self._set(self.ticks[name], self.ticks[name].setChecked, on)
        for name, choice in (
                ("result_place", AppSettings.get_sco_result_place()),
                ("sound", AppSettings.get_sco_alert_sound()),
                ("theme", AppSettings.get_sco_theme()),
                ("theme_not_in_ship", AppSettings.get_sco_theme_not_in_ship()),
                ("drawer_position", AppSettings.get_sco_drawer_position()),
                ("label_size", AppSettings.get_sco_label_size()),
                ("voice", AppSettings.get_safe_citizen_voice())):
            picker = self.pickers[name]
            self._set(picker, picker.setCurrentIndex, picker.findData(choice))
        if not self.transparency.isSliderDown():
            self._set(self.transparency, self.transparency.set_opacity,
                      AppSettings.get_sco_panel_opacity())
        self._set(self.volume, self.volume.setValue, AppSettings.get_safe_citizen_volume())
        self._show_percent()
        self.size_controls.show_saved()
        # Off under Features in Config, Safe Citizen does nothing, whatever its switch says.
        self.safe_citizen_group.setVisible(
            AppSettings.get_feature_on(AppSettings.FEATURE_SAFE_CITIZEN))
        self._set(self.safe_citizen_on, self.safe_citizen_on.setChecked,
                  AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON))
        for alert, tick in self.alerts.items():
            self._set(tick, tick.setChecked, AppSettings.get_safe_citizen_alert_on(alert))
        self._sync_enabled()

    @staticmethod
    def _set(widget: QWidget, put: Callable, value) -> None:
        widget.blockSignals(True)
        put(value)
        widget.blockSignals(False)

    def _sync_enabled(self) -> None:
        """Grey out what does nothing now, as the Overlay tab does, and say what a tab needs.
        One that needs something can still be turned off, never on."""
        telemetry = AppSettings.get_sco_read_telemetry()
        advanced = self.ticks["advanced_telemetry"].isChecked()
        for names, there in ((COCKPIT_FOR, not advanced), (PAGES, advanced)):
            for name in names:
                self.switches[DRAWER_SECTION_PREFIX + name].parentWidget().setVisible(there)
        for switch, note in self.notes.items():
            needs = ("needs_controls" if switch == CONTROLS_SWITCH
                     and not AppSettings.get_sco_game_controls()
                     else "" if telemetry else "needs_telemetry")
            note.setText(tr(f"overlay.{needs}") if needs else "")
            note.setVisible(bool(needs))
            tick = self.switches[switch]
            tick.setEnabled(not needs or tick.isChecked())
        self.ticks["advanced_telemetry"].setEnabled(telemetry)
        self.ticks["advanced_telemetry"].setToolTip(
            "" if telemetry else tr("overlay.needs_telemetry"))
        decoder, minerals = (self.switches[name].isChecked() for name in (
            AppSettings.SCO_SCAN_DECODER, MINERALS_SWITCH))
        on_hud = (not minerals or self.pickers["result_place"].currentData()
                  != AppSettings.SCO_RESULT_PLACE_TAB)
        self._enable(decoder and minerals, "result_place")
        self._enable(decoder and on_hud, "label_size")
        self._enable(self.ticks["theme_follow_ship"].isChecked(), "theme_not_in_ship")
        self.ticks["landscape"].setEnabled(AppSettings.can_sco_drawer_lie(
            self.pickers["drawer_position"].currentData()))
        self.set_area_btn.setEnabled(decoder)
        self.reset_area_btn.setEnabled(
            decoder and AppSettings.get_sco_scan_area() != DEFAULT_AREA)
        self.switches[AppSettings.SCO_ITEM_TAGS].setEnabled(
            self.switches[CRAFTING_SWITCH].isChecked())
        for name in ALERTS:
            self.switches[ALERT_PREFIX + name].setEnabled(decoder)
        self.switches[BIGGER_ALERT].setEnabled(decoder and on_hud)
        self.pickers["sound"].setEnabled(decoder and self.switches[SOUND_ALERT].isChecked())
        safe = self.safe_citizen_on.isChecked()
        for widget in (self._labels["safe_citizen.voice"], self.voice, *self.alerts.values()):
            widget.setEnabled(safe)
        speaks = safe and self.voice.currentData() != sc.VOICE_NONE
        for widget in (self._labels["safe_citizen.volume"], self.volume, self._volume_percent):
            widget.setEnabled(speaks)

    def _enable(self, on: bool, name: str) -> None:
        self._labels[f"overlay.{name}"].setEnabled(on)
        self.pickers[name].setEnabled(on)

    def _show_percent(self) -> None:
        self._percent.setText(tr("overlay.panel_opacity_value", percent=self.transparency.value()))
        self._volume_percent.setText(tr("safe_citizen.stage_percent", percent=self.volume.value()))

    # -- a change here --------------------------------------------------------

    def _save(self, save: Callable, value) -> None:
        save(value)
        self._sync_enabled()
        self.changed.emit()

    def _save_switch(self, name: str, on: bool) -> None:
        self._save(lambda value: AppSettings.set_sco_option(name, value), on)

    def _on_transparency_moved(self, _percent: int) -> None:
        opacity = self.transparency.opacity()
        if opacity != AppSettings.clamp_sco_panel_opacity(opacity):
            return                              # TransparencySlider snaps it next
        self._show_percent()
        self.opacity_moved.emit(opacity)
        # A click beside the handle moves it with no drag, so nothing is let go.
        if not self.transparency.isSliderDown():
            self._save_opacity()

    def _save_opacity(self) -> None:
        self._save(AppSettings.set_sco_panel_opacity, self.transparency.opacity())

    def _turn_safe_citizen(self, on: bool) -> None:
        AppSettings.set_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON, on)
        self._sync_enabled()
        self.safe_citizen_changed.emit()

    def _save_voice(self, voice: str) -> None:
        AppSettings.set_safe_citizen_voice(voice)
        self._sync_enabled()
        self.safe_citizen_changed.emit()

    def _save_volume(self, percent: int) -> None:
        if percent != sc.clamp_volume(percent):
            return                              # VolumeSlider has put it on a step
        self._show_percent()
        AppSettings.set_safe_citizen_volume(percent)
        self.safe_citizen_changed.emit()

    def _save_alert(self, alert: str, on: bool) -> None:
        AppSettings.set_safe_citizen_alert_on(alert, on)
        self.safe_citizen_changed.emit()

    # -- its words and colors -------------------------------------------------

    def retranslate_ui(self) -> None:
        for group in self.groups:
            group.heading.setText(tr(group.title_key))
            group.arrow.setAccessibleName(tr(group.title_key))
        for tick, text in self._texts.items():
            tick.setText(text())
            tick.updateGeometry()
        for key, label in self._labels.items():
            label.setText(tr(key))
        for name, picker in self.pickers.items():
            for index in range(picker.count()):
                picker.setItemText(index, self._named[name](picker.itemData(index)))
            picker.updateGeometry()
        self.set_area_btn.setText(tr("overlay.set_scan_area"))
        self.set_area_btn.setToolTip(tr("overlay.set_scan_area_hint"))
        self.reset_area_btn.setText(tr("overlay.reset_scan_area"))
        self.reset_area_btn.setToolTip(tr("overlay.reset_scan_area_hint"))
        self._show_percent()
        self.size_controls.retranslate_ui()
        self._sync_enabled()

    def apply_colors(self, colors: OverlayColors) -> None:
        self._colors = colors
        for tick in self._texts:
            tick.set_colors(colors)
        for group in self.groups:
            group.heading.setStyleSheet(
                f"QLabel {{ color: {colors.accent}; {colors.heading_css()} }}")
        warning = WARNING_COLOR[QColor(colors.background).lightness() > 127]
        for note in self.notes.values():
            note.setStyleSheet(f"QLabel {{ color: {warning}; font-size: {NOTE_PX}px; }}")
