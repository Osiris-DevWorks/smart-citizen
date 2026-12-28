"""Safe Citizen's alert on the PC's screen (5.0.0): the interdiction steps
with the player's own keys, then the combat advisor with its countdown. With
no escape up, it reminds the player to put their helmet on, with their helmet
key, while their oxygen is low or the air cannot be breathed.

A window that shows only: no buttons, it takes no click or focus, and every
click goes through it to the game (``WindowTransparentForInput``). It sits at
the top of the screen Star Citizen is on. Its panel, text and heading font
follow the overlay's theme; the red pulse round it and the ring round the key
to press now stay red in every theme, as the overlay's other alert colours do.
"""
from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from src.utils import safe_citizen as sc
from src.utils.i18n import tr

# The alert's own colours, the same in every theme.
ALERT_RED = "#FF5C5C"
DONE_GREEN = "#5CFF8A"
# The glow's pulse and the ring's, a full cycle.
PULSE_MS = 1100
FRAME_MS = 40
# The panel's size against the screen, and its place: the middle of the top.
WIDTH_FRACTION = 0.26
SMALLEST_WIDTH = 380
TOP_FRACTION = 0.08
GLOW = 28            # room round the panel for the glow
PAD = 16
PANEL_ALPHA = 205    # the panel see-through, as the drawer is


def step_label(step: str) -> str:
    return tr(f"safe_citizen.step_{step}")


def helmet_closes(need: Optional[str], level: int) -> str:
    """When the helmet reminder closes, in words."""
    from src.utils.safe_citizen import HELMET_AIR_SHOW_S
    return tr(f"safe_citizen.helmet_closes_{need}", level=level,
              seconds=int(HELMET_AIR_SHOW_S))


def advisor_lines() -> list[str]:
    return [tr(f"safe_citizen.advisor_{n}") for n in range(1, 5)]


class SafeCitizenAlert(QWidget):
    """Draws an ``EscapeView``; ``show_view`` with an inactive view hides it."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.view = sc.EscapeView()
        self.keys: dict[str, tuple[str, bool]] = {}
        self.show_keys = True
        self.advisor_s = sc.ADVISOR_DEFAULT
        # The helmet reminder: why it is up (an ``sc.HELMET_*``, None: not up),
        # the key and the Oxygen alert's level in percent.
        self.helmet: Optional[str] = None
        self.helmet_key = ""
        self.helmet_level = sc.LEVEL_DEFAULT[sc.OXYGEN]
        self._colors = None
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self.update)

    # -- what it shows ---------------------------------------------------------

    def set_colors(self, colors) -> None:
        """An ``sco_overlay.OverlayColors``."""
        self._colors = colors
        self.update()

    def set_keys(self, keys: dict, show: bool) -> None:
        """Each step's key text (``sc_keybinds.step_keys``) and whether to show them."""
        self.keys, self.show_keys = dict(keys), show
        self.update()

    def set_helmet(self, need: Optional[str], key: str = "", level: int = 0) -> None:
        """The helmet reminder (``sc.helmet_need``'s answer, None: not up), the
        helmet key ("" for none shown) and the Oxygen alert's level. Shown
        by the next ``show_view``, behind an escape."""
        self.helmet, self.helmet_key = need, key
        self.helmet_level = level or sc.LEVEL_DEFAULT[sc.OXYGEN]

    @property
    def helmet_up(self) -> bool:
        """Whether the helmet reminder is what shows."""
        return self.helmet is not None and not self.view.active

    def show_view(self, view: sc.EscapeView, screen=None) -> None:
        self.view = view
        if not view.active and self.helmet is None:
            self._timer.stop()
            self.hide()
            return
        self._place(screen)
        if not self.isVisible():
            self.show()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def _place(self, screen) -> None:
        screen = screen or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.geometry()
        width = max(SMALLEST_WIDTH, int(area.width() * WIDTH_FRACTION)) + 2 * GLOW
        height = self._panel_height(width - 2 * GLOW) + 2 * GLOW
        x = area.x() + (area.width() - width) // 2
        y = area.y() + int(area.height() * TOP_FRACTION) - GLOW
        if self.geometry().getRect() != (x, y, width, height):
            self.setGeometry(x, y, width, height)

    # -- drawing ---------------------------------------------------------------

    def _fonts(self) -> tuple[QFont, QFont, QFont]:
        base = QFont(self.font())
        base.setPointSizeF(max(10.0, base.pointSizeF() * 1.25))
        heading = QFont(base)
        colors = self._colors
        if colors is not None and colors.heading_font:
            heading.setFamily(colors.heading_font)
            heading.setItalic(colors.heading_italic)
        heading.setWeight(QFont.Weight(colors.heading_weight if colors else 700))
        heading.setPointSizeF(base.pointSizeF() * 1.5 * (colors.heading_scale if colors else 1.0))
        small = QFont(base)
        small.setPointSizeF(base.pointSizeF() * 0.85)
        return heading, base, small

    def _panel_height(self, width: int) -> int:
        heading, base, small = self._fonts()
        lh, lb, ls = (QFontMetricsF(f).height() for f in (heading, base, small))
        if self.helmet_up:
            return int(PAD + lh + 8 + lb + 6 + 8 + ls + PAD)
        if self.view.advisor_left is not None:
            body = sum(self._wrapped_height(text, base, width - 2 * PAD - 24)
                       for text in advisor_lines()) + 8 * 4
            return int(PAD + lh + 8 + body + 14 + ls + PAD)
        return int(PAD + lh + 8 + 3 * (lb + 14) + ls + 4 + PAD)

    @staticmethod
    def _wrapped_height(text: str, font: QFont, width: int) -> float:
        rect = QFontMetricsF(font).boundingRect(
            QRectF(0, 0, width, 10000), int(Qt.TextFlag.TextWordWrap), text)
        return rect.height()

    def _phase(self) -> float:
        """0 to 1 and back, over ``PULSE_MS``."""
        return 0.5 - 0.5 * math.cos(2 * math.pi * (self._clock.elapsed() % PULSE_MS) / PULSE_MS)

    def paintEvent(self, _event):  # noqa: N802 (Qt's name)
        colors = self._colors
        background = QColor(colors.background if colors else "#0d1826")
        text = QColor(colors.text if colors else "#e8f1f7")
        secondary = QColor(colors.secondary if colors else "#8fa9bb")
        accent = QColor(colors.accent if colors else "#4fd7e8")
        advising = self.view.advisor_left is not None and not self.helmet_up
        edge = accent if advising else QColor(ALERT_RED)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QRectF(self.rect()).adjusted(GLOW, GLOW, -GLOW, -GLOW)
        # The glow: rings of the edge colour fading out, pulsing (still for the advisor).
        strength = 0.35 if advising else 0.35 + 0.5 * self._phase()
        for step in range(GLOW, 0, -2):
            glow = QColor(edge)
            glow.setAlphaF(strength * (1 - step / GLOW) ** 2 * 0.6)
            painter.setPen(QPen(glow, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(panel.adjusted(-step, -step, step, step), 6 + step, 6 + step)
        background.setAlpha(PANEL_ALPHA)
        painter.setBrush(background)
        painter.setPen(QPen(edge, 1))
        painter.drawRoundedRect(panel, 6, 6)
        heading, base, small = self._fonts()
        x, y, width = panel.left() + PAD, panel.top() + PAD, panel.width() - 2 * PAD
        painter.setFont(heading)
        painter.setPen(edge)
        title = tr(f"safe_citizen.helmet_title_{self.helmet}" if self.helmet_up
                   else "safe_citizen.advisor_title" if advising else "safe_citizen.alert_title")
        if self.view.test and not self.helmet_up:
            title = tr("safe_citizen.alert_test_title", title=title)
        lh = QFontMetricsF(heading).height()
        painter.drawText(QRectF(x, y, width, lh), int(Qt.AlignmentFlag.AlignLeft), title)
        y += lh + 8
        if self.helmet_up:
            self._paint_helmet(painter, x, y, width, base, small, text, secondary)
        elif advising:
            self._paint_advisor(painter, x, y, width, base, small, text, secondary, accent)
        else:
            self._paint_steps(painter, x, y, width, base, small, text, secondary)
        painter.end()

    def _paint_steps(self, painter, x, y, width, base, small, text, secondary) -> None:
        lb = QFontMetricsF(base).height()
        done = set(self.view.done)
        for number, step in enumerate(sc.STEPS, 1):
            now = step == self.view.current
            color = QColor(DONE_GREEN) if step in done else text if now else secondary
            painter.setFont(base)
            painter.setPen(color)
            mark = "✓ " if step in done else ""
            row = QRectF(x, y, width, lb + 6)
            painter.drawText(row, int(Qt.AlignmentFlag.AlignVCenter),
                             f"{mark}{number}. {step_label(step)}")
            key = self.keys.get(step, ("", False))[0]
            if self.show_keys and key:
                self._paint_key(painter, row, key, QColor(ALERT_RED) if now else color, now)
            y += lb + 14
        hint = tr(f"safe_citizen.hint_{self.view.current}" if self.view.current
                  else "safe_citizen.hint_done")
        painter.setFont(small)
        painter.setPen(secondary)
        painter.drawText(QRectF(x, y - 2, width, QFontMetricsF(small).height() + 4),
                         int(Qt.AlignmentFlag.AlignLeft), hint)

    def _paint_helmet(self, painter, x, y, width, base, small, text, secondary) -> None:
        lb = QFontMetricsF(base).height()
        painter.setFont(base)
        painter.setPen(text)
        row = QRectF(x, y, width, lb + 6)
        painter.drawText(row, int(Qt.AlignmentFlag.AlignVCenter), tr("safe_citizen.helmet_put_on"))
        if self.show_keys and self.helmet_key:
            self._paint_key(painter, row, self.helmet_key, QColor(ALERT_RED), True)
        painter.setFont(small)
        painter.setPen(secondary)
        closes = helmet_closes(self.helmet, self.helmet_level)
        painter.drawText(QRectF(x, y + lb + 14, width, QFontMetricsF(small).height() + 4),
                         int(Qt.AlignmentFlag.AlignLeft), closes)

    def _paint_key(self, painter, row: QRectF, key: str, color: QColor, ring: bool) -> None:
        metrics = QFontMetricsF(painter.font())
        chip = QRectF(0, 0, metrics.horizontalAdvance(key) + 14, row.height())
        chip.moveTopRight(QPointF(row.right(), row.top()))
        if ring:
            spread = 10 * (self._clock.elapsed() % PULSE_MS) / PULSE_MS
            halo = QColor(ALERT_RED)
            halo.setAlphaF(0.8 * (1 - spread / 10))
            painter.setPen(QPen(halo, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(chip.adjusted(-spread, -spread, spread, spread), 3 + spread,
                                    3 + spread)
        painter.setPen(QPen(color, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(chip, 3, 3)
        painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), key)

    def _paint_advisor(self, painter, x, y, width, base, small, text, secondary, accent) -> None:
        painter.setFont(base)
        painter.setPen(text)
        for number, line in enumerate(advisor_lines(), 1):
            height = self._wrapped_height(line, base, int(width - 24))
            painter.drawText(QRectF(x, y, 24, height), int(Qt.AlignmentFlag.AlignLeft),
                             f"{number}.")
            painter.drawText(QRectF(x + 24, y, width - 24, height),
                             int(Qt.TextFlag.TextWordWrap), line)
            y += height + 8
        left = self.view.advisor_left or 0
        bar = QRectF(x, y, width, 6)
        path = QPainterPath()
        path.addRoundedRect(bar, 3, 3)
        track = QColor(text)
        track.setAlphaF(0.1)
        painter.fillPath(path, track)
        filled = QPainterPath()
        share = min(1.0, left / max(1, self.advisor_s))
        filled.addRoundedRect(QRectF(x, y, width * share, 6), 3, 3)
        painter.fillPath(filled, accent)
        painter.setFont(small)
        painter.setPen(secondary)
        painter.drawText(QRectF(x, y + 8, width, QFontMetricsF(small).height() + 2),
                         int(Qt.AlignmentFlag.AlignLeft),
                         tr("safe_citizen.advisor_closes", seconds=left))


__all__ = ["SafeCitizenAlert", "ALERT_RED", "advisor_lines", "helmet_closes", "step_label"]
