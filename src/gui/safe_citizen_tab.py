"""The main window's Safe Citizen tab (5.0.0): its settings and how it stands.

A card on top (on or off, and why it waits), then three boxes: Interdiction
escape (watch for the warning and its Set area box, the steps on tablets, the
keys on this screen,
the combat advisor and its time), Voice (which voice, and a Test that plays
the interdiction alert), and Alerts (each one's switch, repeat, a "low"
alert's level and the shield and hull stages). Every change is saved here at
once and announced with ``changed``; ``SafeCitizen`` (``src/gui/safe_citizen.py``)
reads the settings again.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QBoxLayout, QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from src.gui.tab_pieces import (
    BUSY, GOOD, IDLE, WAITING, RowBox, RowButton, RowPicker, RowTick, StatusCard,
    row_about, row_name, style_card_button,
)
from src.gui.theme import host_in_scroll_area
from src.utils import safe_citizen as sc
from src.utils.i18n import tr
from src.utils.settings import AppSettings

# Each alert row's icon.
ALERT_ICONS = {
    sc.INTERDICTION: "shaders", sc.MISSILE: "shaders", sc.SHIELDS: "theme", sc.HULL: "theme",
    sc.FAULTS: "reset", sc.QUANTUM_INTERRUPTED: "channel", sc.COUNTERMEASURES: "cache",
    sc.FUEL: "cache", sc.BOOST: "updates", sc.OXYGEN: "sync", sc.HEALTH: "backup",
}
# The escape box's switches, with their icons, in order.
ESCAPE_SWITCHES = (
    (AppSettings.SAFE_CITIZEN_WATCH, "watch", "preview"),
    (AppSettings.SAFE_CITIZEN_TABLET_STEPS, "tablet_steps", "tray"),
    (AppSettings.SAFE_CITIZEN_SCREEN_KEYS, "screen_keys", "font"),
    (AppSettings.SAFE_CITIZEN_ADVISOR, "advisor", "tour"),
)
# The window is two columns from this wide, one under the other below it.
TWO_COLUMNS_FROM = 1100

# How things stand, for the card (``set_status``).
STATUS_ON = "on"
STATUS_OFF = "off"
STATUS_NO_TELEMETRY = "no_telemetry"
STATUS_WAITING = "waiting"
STATUS_ACTIVE = "active"


VOLUME_SLIDER_WIDTH = 130


class VolumeSlider(QSlider):
    """The voice's Volume, 0 to 100 percent in ``safe_citizen.VOLUME_STEP``s.
    Like ``NoScrollComboBox``, the mouse wheel scrolls the tab unless the
    slider has the focus."""

    # The mouse let go of it, after a click on its bar as after a drag. Qt's own
    # sliderReleased is for a drag alone.
    let_go = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 100)
        self.setSingleStep(sc.VOLUME_STEP)
        self.setPageStep(sc.VOLUME_STEP * 4)
        self.setTickInterval(sc.VOLUME_STEP * 4)
        self.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # A drag or a groove click can land between steps: snap it.
        self.valueChanged.connect(self._snap)

    def _snap(self, value: int) -> None:
        snapped = sc.clamp_volume(value)
        if snapped != value:
            self.setValue(snapped)

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt override)
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.let_go.emit()

    def wheelEvent(self, event):  # noqa: N802 (Qt override)
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class SafeCitizenTab(QWidget):
    changed = pyqtSignal()
    test_alert_requested = pyqtSignal()
    voice_test_requested = pyqtSignal()
    warning_area_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._status = STATUS_OFF
        self._reader_missing = False
        self._names: dict[str, QLabel] = {}
        self._abouts: dict[str, QLabel] = {}
        self._ticks: dict[str, RowTick] = {}
        self._repeats: dict[str, RowPicker] = {}
        self._levels: dict[str, RowPicker] = {}
        self._stage_ticks: dict[tuple, QCheckBox] = {}
        self.setup_ui()

    # -- building ----------------------------------------------------------

    def setup_ui(self) -> None:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(16, 12, 16, 10)
        page.setSpacing(10)
        page.addWidget(self._build_card())
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        self._escape_box = self._build_escape_box()
        left.addWidget(self._escape_box)
        self._voice_box = self._build_voice_box()
        left.addWidget(self._voice_box)
        left.addStretch()
        self._columns.addLayout(left, 1)
        self._alerts_box = self._build_alerts_box()
        self._columns.addWidget(self._alerts_box, 1)
        page.addLayout(self._columns)
        self._footer = QLabel()
        self._footer.setProperty("role", "secondary")
        self._footer.setWordWrap(True)
        page.addWidget(self._footer)
        page.addStretch()
        host_in_scroll_area(self, content)
        self._sync_enabled()
        self.refresh_styles()
        self.retranslate_ui()

    def _build_card(self) -> StatusCard:
        self._card = StatusCard()
        self._title = QLabel()
        self._title.setStyleSheet("font-weight: bold; font-size: 16px;")
        self._title.setWordWrap(True)
        self._says = QLabel()
        self._says.setProperty("role", "secondary")
        self._says.setWordWrap(True)
        self._card.words.addWidget(self._title)
        self._card.words.addWidget(self._says)
        self.test_btn = QPushButton()
        self.test_btn.clicked.connect(self.test_alert_requested)
        self._card.buttons.addWidget(self.test_btn)
        self.on_btn = QPushButton()
        self.on_btn.clicked.connect(self._on_turn)
        self._card.buttons.addWidget(self.on_btn)
        return self._card

    def _tick(self, on: bool, slot) -> RowTick:
        tick = RowTick()
        tick.setChecked(on)
        tick.toggled.connect(slot)
        return tick

    def _picker(self, values, labels, current, slot) -> RowPicker:
        picker = RowPicker()
        for value in values:
            picker.addItem("", value)
        picker.setCurrentIndex(max(0, picker.findData(current)))
        picker.currentIndexChanged.connect(lambda _i, p=picker: slot(p.currentData()))
        picker.labels = labels   # retranslate_ui names the items
        return picker

    def _build_escape_box(self) -> RowBox:
        box = RowBox()
        for key, name, icon in ESCAPE_SWITCHES:
            self._names[name], self._abouts[name] = row_name(), row_about()
            tick = self._ticks[name] = self._tick(
                AppSettings.get_safe_citizen_switch(key),
                lambda on, k=key: self._save_switch(k, on))
            controls = [tick]
            if name == "watch":
                self.warning_area = RowButton(70)
                self.warning_area.clicked.connect(self.warning_area_requested)
                controls.insert(0, self.warning_area)
            if name == "advisor":
                self.advisor_time = self._picker(
                    sc.ADVISOR_CHOICES, "seconds", AppSettings.get_safe_citizen_advisor_seconds(),
                    self._save_advisor_time)
                controls.insert(0, self.advisor_time)
            box.add_row(icon, self._names[name], self._abouts[name], *controls)
        return box

    def _build_voice_box(self) -> RowBox:
        box = RowBox()
        self._names["voice"], self._abouts["voice"] = row_name(), row_about()
        self.voice = self._picker(sc.VOICE_CHOICES, "voices", AppSettings.get_safe_citizen_voice(),
                                  self._save_voice)
        self.voice_test = RowButton(70)
        self.voice_test.clicked.connect(self.voice_test_requested)
        box.add_row("language", self._names["voice"], self._abouts["voice"], self.voice,
                    self.voice_test)
        self._names["volume"], self._abouts["volume"] = row_name(), row_about()
        self.volume = VolumeSlider()
        self.volume.setFixedWidth(VOLUME_SLIDER_WIDTH)
        self.volume.setValue(AppSettings.get_safe_citizen_volume())
        self.volume_value = QLabel()
        self.volume_value.setMinimumWidth(40)
        self.volume.valueChanged.connect(self._on_volume_moved)
        # Let go of the slider: the Test line plays at the new volume.
        self.volume.let_go.connect(self._test_volume)
        box.add_row("volume", self._names["volume"], self._abouts["volume"], self.volume,
                    self.volume_value)
        return box

    def _build_alerts_box(self) -> RowBox:
        box = RowBox()
        stages = {sc.SHIELDS: (sc.SHIELD_STAGES, AppSettings.get_safe_citizen_shield_stages()),
                  sc.HULL: (sc.HULL_STAGES, AppSettings.get_safe_citizen_hull_stages())}
        for alert in sc.ALERT_IDS:
            name = f"alert_{alert}"
            self._names[name], self._abouts[name] = row_name(), row_about()
            middle: QWidget = self._abouts[name]
            if alert in stages:
                middle = QWidget()
                line = QHBoxLayout(middle)
                line.setContentsMargins(0, 0, 0, 0)
                line.setSpacing(10)
                line.addWidget(self._abouts[name])
                allowed, ticked = stages[alert]
                for stage in allowed:
                    check = self._stage_ticks[(alert, stage)] = QCheckBox()
                    check.setStyleSheet("font-size: 12px;")
                    check.setChecked(stage in ticked)
                    check.toggled.connect(lambda _on, a=alert: self._save_stages(a))
                    line.addWidget(check)
                line.addStretch()
            controls = []
            if alert in sc.LEVEL_DEFAULT:
                self._levels[alert] = self._picker(
                    sc.LEVEL_CHOICES, "percent", AppSettings.get_safe_citizen_alert_level(alert),
                    lambda value, a=alert: self._save_level(a, value))
                controls.append(self._levels[alert])
            self._repeats[alert] = self._picker(
                sc.REPEAT_CHOICES, "repeat", AppSettings.get_safe_citizen_alert_repeat(alert),
                lambda value, a=alert: self._save_repeat(a, value))
            controls.append(self._repeats[alert])
            self._ticks[name] = self._tick(AppSettings.get_safe_citizen_alert_on(alert),
                                           lambda on, a=alert: self._save_alert_on(a, on))
            controls.append(self._ticks[name])
            box.add_row(ALERT_ICONS[alert], self._names[name], middle, *controls)
        return box

    # -- words -------------------------------------------------------------

    def retranslate_ui(self) -> None:
        self._escape_box.setTitle(tr("safe_citizen.escape_group"))
        self._voice_box.setTitle(tr("safe_citizen.voice_group"))
        self._alerts_box.setTitle(tr("safe_citizen.alerts_group"))
        for name in self._names:
            self._names[name].setText(tr(f"safe_citizen.{name}"))
            self._abouts[name].setText(tr(f"safe_citizen.{name}_about"))
        for picker in (self.advisor_time, self.voice, *self._repeats.values(),
                       *self._levels.values()):
            self._name_items(picker)
        for (alert, stage), check in self._stage_ticks.items():
            check.setText(tr("safe_citizen.stage_down") if stage == "down"
                          else tr("safe_citizen.stage_percent", percent=stage))
        if self._reader_missing:
            self._abouts["watch"].setText(tr("safe_citizen.reader_missing"))
        self.warning_area.setText(tr("safe_citizen.warning_area"))
        self.warning_area.setToolTip(tr("safe_citizen.warning_area_hint"))
        self.volume_value.setText(tr("safe_citizen.stage_percent", percent=self.volume.value()))
        self.voice_test.setText(tr("safe_citizen.voice_test"))
        self.voice_test.setToolTip(tr("safe_citizen.voice_test_hint"))
        self.test_btn.setText(tr("safe_citizen.test_alert"))
        self.test_btn.setToolTip(tr("safe_citizen.test_alert_hint"))
        self._footer.setText(tr("safe_citizen.footer"))
        self._show_status()

    @staticmethod
    def _name_items(picker: RowPicker) -> None:
        for index in range(picker.count()):
            value = picker.itemData(index)
            if picker.labels == "seconds":
                text = tr("safe_citizen.seconds", seconds=value)
            elif picker.labels == "voices":
                text = tr(f"safe_citizen.voice_{value}")
            elif picker.labels == "percent":
                text = tr("safe_citizen.stage_percent", percent=value)
            else:
                text = (tr("safe_citizen.repeat_once") if value == 0
                        else tr("safe_citizen.repeat_every", seconds=value))
            picker.setItemText(index, text)

    def refresh_styles(self) -> None:
        for box in (self._escape_box, self._voice_box, self._alerts_box):
            box.refresh_styles()
        self._card.refresh_styles()
        self._show_status()

    # -- how it stands -----------------------------------------------------

    def set_reader_missing(self, missing: bool) -> None:
        """Windows has no text reader for the player's languages: the watch
        row says so in place of what it does."""
        self._reader_missing = missing
        self._abouts["watch"].setText(tr("safe_citizen.reader_missing" if missing
                                         else "safe_citizen.watch_about"))

    def set_status(self, status: str) -> None:
        """One of the ``STATUS_*`` values, from ``SafeCitizen``."""
        if status != self._status:
            self._status = status
            self._show_status()

    def _show_status(self) -> None:
        on = AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON)
        status = self._status if on else STATUS_OFF
        self._title.setText(tr("safe_citizen.title_on" if on else "safe_citizen.title_off"))
        self._says.setText(tr(f"safe_citizen.status_{status}"))
        self._card.set_look({STATUS_ON: GOOD, STATUS_ACTIVE: BUSY, STATUS_WAITING: WAITING,
                             STATUS_NO_TELEMETRY: WAITING}.get(status, IDLE))
        self.on_btn.setText(tr("safe_citizen.turn_off" if on else "safe_citizen.turn_on"))
        style_card_button(self.on_btn, not on)
        style_card_button(self.test_btn, False)

    def refresh_settings(self) -> None:
        """Show what the overlay's Settings tab changed (on or off, the voice,
        its volume and each alert), with nothing saved again or announced."""
        self.voice.blockSignals(True)
        self.voice.setCurrentIndex(self.voice.findData(AppSettings.get_safe_citizen_voice()))
        self.voice.blockSignals(False)
        self.volume.blockSignals(True)
        self.volume.setValue(AppSettings.get_safe_citizen_volume())
        self.volume.blockSignals(False)
        self.volume_value.setText(tr("safe_citizen.stage_percent", percent=self.volume.value()))
        for alert in sc.ALERT_IDS:
            tick = self._ticks[f"alert_{alert}"]
            tick.blockSignals(True)
            tick.setChecked(AppSettings.get_safe_citizen_alert_on(alert))
            tick.blockSignals(False)
        self._sync_enabled()
        self._show_status()

    # -- saving ------------------------------------------------------------

    def _on_turn(self) -> None:
        on = not AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON)
        AppSettings.set_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON, on)
        self._show_status()
        self.changed.emit()

    def _save_switch(self, key: str, on: bool) -> None:
        AppSettings.set_safe_citizen_switch(key, on)
        self._sync_enabled()
        self.changed.emit()

    def _save_advisor_time(self, seconds: int) -> None:
        AppSettings.set_safe_citizen_advisor_seconds(seconds)
        self.changed.emit()

    def _on_volume_moved(self, value: int) -> None:
        if value != sc.clamp_volume(value):
            return                              # VolumeSlider has put it on a step
        self.volume_value.setText(tr("safe_citizen.stage_percent", percent=value))
        AppSettings.set_safe_citizen_volume(value)
        self.changed.emit()

    def _test_volume(self) -> None:
        if self.voice_test.isEnabled():
            self.voice_test_requested.emit()

    def _save_voice(self, voice: str) -> None:
        AppSettings.set_safe_citizen_voice(voice)
        self._sync_enabled()
        self.changed.emit()

    def _save_alert_on(self, alert: str, on: bool) -> None:
        AppSettings.set_safe_citizen_alert_on(alert, on)
        self._sync_enabled()
        self.changed.emit()

    def _save_repeat(self, alert: str, seconds: int) -> None:
        AppSettings.set_safe_citizen_alert_repeat(alert, seconds)
        self.changed.emit()

    def _save_level(self, alert: str, percent: int) -> None:
        AppSettings.set_safe_citizen_alert_level(alert, percent)
        self.changed.emit()

    def _save_stages(self, alert: str) -> None:
        allowed = sc.SHIELD_STAGES if alert == sc.SHIELDS else sc.HULL_STAGES
        ticked = [stage for stage in allowed if self._stage_ticks[(alert, stage)].isChecked()]
        if alert == sc.SHIELDS:
            AppSettings.set_safe_citizen_shield_stages(ticked)
        else:
            AppSettings.set_safe_citizen_hull_stages(ticked)
        self.changed.emit()

    def _sync_enabled(self) -> None:
        """A row's pickers only while its switch is on."""
        self.advisor_time.setEnabled(self._ticks["advisor"].isChecked())
        self.warning_area.setEnabled(self._ticks["watch"].isChecked())
        speaks = self.voice.currentData() != sc.VOICE_NONE
        self.voice_test.setEnabled(speaks)
        self.volume.setEnabled(speaks)
        for alert in sc.ALERT_IDS:
            on = self._ticks[f"alert_{alert}"].isChecked()
            self._repeats[alert].setEnabled(on)
            if alert in self._levels:
                self._levels[alert].setEnabled(on)
        for (alert, _stage), check in self._stage_ticks.items():
            check.setEnabled(self._ticks[f"alert_{alert}"].isChecked())

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        wide = event.size().width() >= TWO_COLUMNS_FROM
        direction = (QBoxLayout.Direction.LeftToRight if wide
                     else QBoxLayout.Direction.TopToBottom)
        if self._columns.direction() != direction:
            self._columns.setDirection(direction)

    def ticked(self, name: str) -> Optional[bool]:
        """A row's switch, for tests."""
        tick = self._ticks.get(name)
        return tick.isChecked() if tick is not None else None


__all__ = ["SafeCitizenTab", "STATUS_ON", "STATUS_OFF", "STATUS_NO_TELEMETRY",
           "STATUS_WAITING", "STATUS_ACTIVE", "Qt"]
