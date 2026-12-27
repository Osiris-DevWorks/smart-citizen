"""Citizen's Watch's settings on the Overlay tab (own branch): sharing
reports, the two alerts, the severity mode with its Custom values, and how
many reports this session sent. The tab's own switch and its place (drawer
or window) sit above these, made by ``OverlayTab`` as for any drawer tab.
Every change is saved at once (``AppSettings.set_citizens_watch``) and
``changed`` tells MainWindow."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from src.gui.tab_pieces import RowPicker
from src.utils import citizens_watch as cw
from src.utils import danger_score as ds
from src.utils.i18n import tr
from src.utils.settings import AppSettings

# Custom's boxes: the setting, its least, its most and its step.
CUSTOM_FIELDS = (("fade", 0.01, 2.0, 0.05), ("medium_at", 0.1, 50.0, 0.5),
                 ("high_at", 0.1, 100.0, 0.5), ("quiet_after_min", 1.0, 1440.0, 5.0))
CUSTOM_LABELS = {"fade": "watch_fade", "medium_at": "watch_medium_at",
                 "high_at": "watch_high_at", "quiet_after_min": "watch_quiet_after"}


def _secondary() -> QLabel:
    label = QLabel()
    label.setProperty("role", "secondary")
    label.setStyleSheet("font-size: 11px;")
    label.setWordWrap(True)
    return label


class WatchSettings(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        state = AppSettings.get_citizens_watch()
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        self.share = QCheckBox()
        self.share.setChecked(bool(state["share"]))
        self.share.toggled.connect(lambda on: self._save(share=bool(on)))
        rows.addWidget(self.share)
        self._share_hint = _secondary()
        rows.addWidget(self._share_hint)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(0, 1)
        self._labels: dict[str, QLabel] = {}
        self.pickers: dict[str, RowPicker] = {}
        for row, (key, choices) in enumerate((
                ("alert_quantum", cw.ALERT_CHOICES), ("alert_here", cw.ALERT_CHOICES),
                ("severity", cw.SEVERITY_MODES))):
            label = self._labels[key] = QLabel()
            label.setWordWrap(True)
            picker = self.pickers[key] = RowPicker()
            for choice in choices:
                picker.addItem("", choice)
            current = state[key] if state[key] in choices else choices[0]
            picker.setCurrentIndex(choices.index(current))
            picker.currentIndexChanged.connect(
                lambda _i, k=key: self._save(**{k: self.pickers[k].currentData()}))
            grid.addWidget(label, row, 0)
            grid.addWidget(picker, row, 1, Qt.AlignmentFlag.AlignRight)
        rows.addLayout(grid)
        self._severity_hint = _secondary()
        rows.addWidget(self._severity_hint)

        self._custom = QWidget()
        custom = QGridLayout(self._custom)
        custom.setContentsMargins(12, 0, 0, 0)
        custom.setHorizontalSpacing(8)
        self.boxes: dict[str, QDoubleSpinBox] = {}
        for index, (key, low, high, step) in enumerate(CUSTOM_FIELDS):
            label = self._labels[key] = QLabel()
            box = self.boxes[key] = QDoubleSpinBox()
            box.setRange(low, high)
            box.setSingleStep(step)
            box.setDecimals(2)
            box.setValue(float(state["custom"][key]))
            box.valueChanged.connect(self._on_custom)
            custom.addWidget(label, index // 2, (index % 2) * 2)
            custom.addWidget(box, index // 2, (index % 2) * 2 + 1)
        rows.addWidget(self._custom)
        line = QHBoxLayout()
        self._sent = _secondary()
        line.addWidget(self._sent)
        rows.addLayout(line)
        self._sent_count = 0
        self._sync()
        self.retranslate_ui()

    def _save(self, **changes) -> None:
        AppSettings.set_citizens_watch(**changes)
        self._sync()
        self.changed.emit()

    def _on_custom(self) -> None:
        values = {key: box.value() for key, box in self.boxes.items()}
        clamped = ds.Severity(**values).clamped().__dict__
        self._save(custom=clamped)

    def _sync(self) -> None:
        self._custom.setVisible(self.pickers["severity"].currentData() == cw.SEVERITY_CUSTOM)

    def set_sent(self, count: int) -> None:
        self._sent_count = count
        self._sent.setText(tr("overlay.watch_sent", n=count))

    def summary(self) -> str:
        if self.share.isChecked():
            return tr("overlay.watch_summary_on", n=self._sent_count)
        return tr("overlay.watch_summary_off")

    def retranslate_ui(self) -> None:
        self.share.setText(tr("overlay.watch_share"))
        self.share.setToolTip(tr("overlay.watch_share_hint"))
        self._share_hint.setText(tr("overlay.watch_share_hint"))
        self._labels["alert_quantum"].setText(tr("overlay.watch_alert_quantum"))
        self._labels["alert_here"].setText(tr("overlay.watch_alert_here"))
        self._labels["severity"].setText(tr("overlay.watch_severity"))
        for key in ("alert_quantum", "alert_here"):
            picker = self.pickers[key]
            for i in range(picker.count()):
                picker.setItemText(i, tr(f"overlay.watch_alert_{picker.itemData(i)}"))
        picker = self.pickers["severity"]
        for i in range(picker.count()):
            picker.setItemText(i, tr(f"overlay.watch_severity_{picker.itemData(i)}"))
        self._severity_hint.setText(tr("overlay.watch_severity_hint"))
        for key, name in CUSTOM_LABELS.items():
            self._labels[key].setText(tr(f"overlay.{name}"))
        self.set_sent(self._sent_count)
