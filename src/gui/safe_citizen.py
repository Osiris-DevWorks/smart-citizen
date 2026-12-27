"""Safe Citizen (5.0.0): the interdiction escape and the voice alerts.

``SafeCitizen`` is built by MainWindow and fed every telemetry snapshot. It
keeps ``safe_citizen.AlertWatch`` (what to say) and ``EscapeSteps`` (where the
escape is), speaks through ``VoicePlayer``, draws the PC's alert
(``SafeCitizenAlert``) and hands the tablets their pop-up through the tablet
view's meta. With no escape up, the same window and pop-up remind the player
to put their helmet on, with their helmet key, while the Oxygen and air
alert's condition holds (``safe_citizen.helmet_need``).

What it never does: press anything. The PC alert has no buttons. A tablet's
Exit Quantum and Power Off buttons each send their one game action
(``game_actions.send_action``) when the player taps them, and the noise step
is the player's own key. Telemetry only moves the steps on and says the
alerts, as CIG's SDK licence allows ("A display may update automatically in
response to telemetry. That update must never trigger a gameplay action.").
"""
from __future__ import annotations

import logging
import time
import wave
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTimer, pyqtSignal

from src.utils import safe_citizen as sc
from src.utils.i18n import tr
from src.utils.settings import AppSettings

logger = logging.getLogger(__name__)

# How often the alert windows, the repeats and a test move on.
TICK_MS = 200
# The interdiction line's own alert id in the player's queue.
INTERDICTION = sc.INTERDICTION


def sound_path(file_name: str) -> str:
    from src.utils.resource_path import get_resource_path
    return get_resource_path(f"{sc.SOUND_DIR}/{file_name}")


def wav_seconds(path: str) -> float:
    """How long the WAV at *path* plays, 0 when it cannot be read."""
    try:
        with wave.open(path, "rb") as clip:
            return clip.getnframes() / float(clip.getframerate() or 1)
    except (OSError, EOFError, wave.Error):
        return 0.0


class VoicePlayer(QObject):
    """Plays the lines one after another (Windows plays one sound at a time):
    each waits for the one before to end, timed by its WAV's length.
    ``finished(alert, ended_at)`` says when an alert's line ended, which
    counts its repeat."""

    finished = pyqtSignal(str, float)

    def __init__(self, play: Optional[Callable[[str], bool]] = None, parent=None):
        super().__init__(parent)
        if play is None:
            from src.gui.sco_overlay import play_sound_file
            play = play_sound_file
        self._play = play
        self._queue: list[tuple[str, list[str]]] = []
        self._playing: Optional[str] = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._ended)
        self.voice = sc.VOICE_DEFAULT

    def clips(self, line: str) -> list[str]:
        """The files to play for *line* in this voice: the beep first for
        the interdiction line. [] with no voice."""
        name = sc.line_file(self.voice, line)
        if name is None:
            return []
        files = [sound_path(name)]
        if line == "interdiction":
            files.insert(0, sound_path(sc.BEEP_FILE))
        return files

    def say(self, alert: str, line: str, first: bool = False) -> None:
        """Queue *line* for *alert* (*first*: ahead of the rest). An alert
        already waiting is replaced by its newer line."""
        files = self.clips(line)
        if not files:
            return
        self._queue = [item for item in self._queue if item[0] != alert]
        if first:
            self._queue.insert(0, (alert, files))
        else:
            self._queue.append((alert, files))
        if self._playing is None:
            self._next()

    def busy(self, alert: str) -> bool:
        return self._playing == alert or any(item[0] == alert for item in self._queue)

    def stop(self) -> None:
        self._queue.clear()
        self._timer.stop()
        self._playing = None

    def _next(self) -> None:
        if not self._queue:
            self._playing = None
            return
        alert, files = self._queue[0]
        path = files.pop(0)
        if not files:
            self._queue.pop(0)
        self._playing = alert
        self._play(path)
        self._timer.start(max(50, int(wav_seconds(path) * 1000)))

    def _ended(self) -> None:
        alert = self._playing
        more = bool(self._queue) and self._queue[0][0] == alert
        if alert is not None and not more:
            self.finished.emit(alert, time.monotonic())
        self._next()


class _ActionTask(QRunnable):
    """Sends one game action off the GUI thread."""

    def __init__(self, action: str, passphrase: Optional[str], done: Callable):
        super().__init__()
        self._action, self._passphrase, self._done = action, passphrase, done

    def run(self) -> None:
        from src.utils.game_actions import ActionResult, STATUS_NO_GAME, send_action
        try:
            result = send_action(self._action, self._passphrase)
        except Exception as error:  # noqa: BLE001 (any failure is shown, not raised)
            result = ActionResult(STATUS_NO_GAME, str(error))
        self._done(result)


class _EvadeTask(QRunnable):
    """Evade Interdiction off the GUI thread: each of *steps*' actions in
    turn, ``EVADE_GAP_S`` apart, stopping at the first the game refuses.
    *done(step, result)* after each. Only a tablet tap starts one."""

    def __init__(self, steps: list, passphrase: Optional[str], done: Callable,
                 sleep: Callable = time.sleep):
        super().__init__()
        self._steps, self._passphrase, self._done = list(steps), passphrase, done
        self._gap_s, self._sleep = sc.EVADE_GAP_S, sleep

    def run(self) -> None:
        from src.utils.game_actions import ActionResult, STATUS_NO_GAME, send_action
        for index, step in enumerate(self._steps):
            if index:
                self._sleep(self._gap_s)
            try:
                result = send_action(sc.STEP_ACTIONS[step], self._passphrase)
            except Exception as error:  # noqa: BLE001 (any failure is shown, not raised)
                result = ActionResult(STATUS_NO_GAME, str(error))
            self._done(step, result)
            if not result.ok:
                return


class SafeCitizen(QObject):
    """Safe Citizen while the app runs. MainWindow hands it the telemetry
    (``set_telemetry``), the settings when they change (``reload_settings``)
    and the tablet view (``set_tablet_view``)."""

    # The card's status on the Safe Citizen tab (a ``safe_citizen_tab.STATUS_*``).
    status_changed = pyqtSignal(str)
    # A tablet's action came back (from the action thread).
    _action_done = pyqtSignal(str, object)
    _evade_done = pyqtSignal(str, object, bool)     # step, result, the last one
    # Whether Windows' text reader could start, once it has been tried.
    reader_checked = pyqtSignal(bool)

    def __init__(self, passphrases: Callable[[], list], channel_dir: Callable[[], Optional[Path]],
                 screen: Callable = lambda: None, colors: Callable = lambda: None,
                 player: Optional[VoicePlayer] = None, game_screen: Optional[Callable] = None,
                 parent=None):
        super().__init__(parent)
        self._passphrases = passphrases
        self._channel_dir = channel_dir
        self._screen = screen
        self._colors = colors
        self.watch = sc.AlertWatch()
        self.escape = sc.EscapeSteps()
        self.player = player or VoicePlayer(parent=self)
        self.player.finished.connect(self._spoken)
        self._alert = None
        self._tablet = None
        self._snapshot = None
        self._live = False
        self._status = ""
        self._sending: Optional[str] = None
        self._note = ""
        self._interdiction_due: Optional[float] = None
        self._keys: dict = {}
        self._helmet_key: Optional[tuple] = None
        self._action_done.connect(self._on_action_done)
        self._evade_done.connect(self._on_evade_done)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._warning_texts: dict = {}
        from src.gui.interdiction_watch import WarningWatch
        from src.utils.windows_ocr import OcrReader
        if game_screen is None:
            from src.gui.game_screen import running_game_screen as game_screen
        self.ocr = OcrReader()
        self.warning_watch = WarningWatch(self.ocr, self.warnings, game_screen,
                                          AppSettings.get_safe_citizen_warning_area, parent=self)
        self.warning_watch.seen.connect(self.interdiction_seen)
        self.warning_watch.reader_checked.connect(self.reader_checked)
        self.reload_settings()

    # -- settings --------------------------------------------------------------

    @property
    def on(self) -> bool:
        return AppSettings.get_safe_citizen_switch(AppSettings.SAFE_CITIZEN_ON)

    @staticmethod
    def switch(key: str) -> bool:
        return AppSettings.get_safe_citizen_switch(key)

    def reload_settings(self) -> None:
        self.watch.set_settings(AppSettings.get_safe_citizen_alerts())
        self.player.voice = AppSettings.get_safe_citizen_voice()
        if not self.on:
            self.player.stop()
            self.watch.reset()
            self.escape.stop()
        self._keys = {}
        self._helmet_key = None
        self._show()
        self._sync_watch()

    def warnings(self) -> list:
        """The warning texts to look for, in English and in the language the
        game shows (its base.ini, read once a file). Called on the text
        reader's thread."""
        from src.utils.interdiction_warning import warning_texts
        try:
            path = AppSettings.get_global_source_base_ini()
        except OSError:
            path = None
        key = str(path) if path is not None else ""
        if key not in self._warning_texts:
            self._warning_texts[key] = warning_texts([path] if path is not None else [])
        return self._warning_texts[key]

    def _sync_watch(self) -> None:
        """Read the warning box while Safe Citizen is on with Watch for
        interdiction, unless telemetry says the player is on foot. It goes on
        reading during an escape, which ``interdiction_seen`` ignores, so a
        warning still up when the escape ends is not a new one."""
        on_foot = self._live and (self._snapshot is None or self._snapshot.ship is None)
        self.warning_watch.set_active(
            self.on and self.switch(AppSettings.SAFE_CITIZEN_WATCH) and not on_foot)

    # -- the telemetry ---------------------------------------------------------

    def set_telemetry(self, status: str, snapshot) -> None:
        """The reader's status and its newest snapshot (None: none yet)."""
        from src.gui.sco_telemetry import STATUS_LIVE
        self._live = status == STATUS_LIVE
        self._snapshot = snapshot if self._live else None
        if not self.on:
            return
        now = time.monotonic()
        for callout in self.watch.take(self._snapshot, now):
            self.player.say(callout.alert, callout.line)
        ship = self._snapshot.ship if self._snapshot is not None else None
        self.escape.take(ship, now)
        self._show()
        self._sync_watch()

    # -- the escape ------------------------------------------------------------

    def interdiction_seen(self) -> None:
        """The warning box showed the interdiction warning
        (``interdiction_watch.WarningWatch``)."""
        if self.on and self.switch(AppSettings.SAFE_CITIZEN_WATCH) and not self.escape.active:
            self._start(test=False)

    def test_alert(self) -> None:
        """The tab's Test alert: the whole escape with no game, each step
        moving on by itself."""
        self._start(test=True)

    def voice_test(self) -> None:
        """The Voice row's Test: the interdiction line once."""
        self.player.say(INTERDICTION + ".test", "interdiction", first=True)

    def _start(self, test: bool) -> None:
        advisor = (AppSettings.get_safe_citizen_advisor_seconds()
                   if self.switch(AppSettings.SAFE_CITIZEN_ADVISOR) else 0)
        ship = self._snapshot.ship if self._snapshot is not None else None
        self.escape.start(time.monotonic(), ship, advisor, test=test)
        self._note = ""
        self._interdiction_due = time.monotonic()
        self._keys = {}
        self._show()
        self._sync_watch()

    def tablet_action(self, path: str) -> None:
        """A tap on a tablet's pop-up: ``step:<step>``. Only the step on now
        sends its action, once."""
        if path == EVADE_PATH:
            self._evade()
            return
        step = path.partition(":")[2] if path.startswith("step:") else ""
        if step not in sc.STEP_ACTIONS or step != self.escape.current or self._sending:
            return
        if self.escape.test:
            self.escape.pressed(step, time.monotonic())
            self._note = tr("safe_citizen.tablet_test_sent")
            self._show()
            return
        passphrases = self._passphrases() or []
        passphrase = passphrases[0][1] if passphrases else None
        self._sending = step
        self._note = tr("safe_citizen.tablet_sending")
        logger.info(f"Safe Citizen: a tablet asked for {sc.STEP_ACTIONS[step]}")
        QThreadPool.globalInstance().start(_ActionTask(
            sc.STEP_ACTIONS[step], passphrase,
            lambda result, s=step: self._action_done.emit(s, result)))
        self._show()

    def _evade(self) -> None:
        """The tablets' Evade Interdiction (Citizen's Watch branch): Exit
        Quantum, then Power Off ``EVADE_GAP_S`` later."""
        steps = self.escape.to_evade()
        if not steps or self._sending:
            return
        if self.escape.test:
            for step in steps:
                self.escape.evaded(step, time.monotonic())
            self._note = tr("safe_citizen.tablet_test_sent")
            self._show()
            return
        passphrases = self._passphrases() or []
        passphrase = passphrases[0][1] if passphrases else None
        self._sending = steps[0]
        self._note = tr(f"safe_citizen.evade_sending_{steps[0]}")
        logger.info("Safe Citizen: a tablet asked to evade (%s)", ", ".join(steps))
        last = steps[-1]
        QThreadPool.globalInstance().start(_EvadeTask(
            steps, passphrase,
            lambda step, result: self._evade_done.emit(step, result, step == last)))
        self._show()

    def _on_evade_done(self, step: str, result, last: bool) -> None:
        if result.ok:
            self.escape.evaded(step, time.monotonic())
            later = [s for s in self.escape.to_evade() if s != step]
            self._sending = None if last or not later else later[0]
            self._note = (tr("safe_citizen.tablet_sent") if self._sending is None
                          else tr(f"safe_citizen.evade_sending_{self._sending}",
                                  key=self._step_keys().get(sc.STEP_NOISE, ("", False))[0]))
        else:
            self._sending = None
            logger.info(f"Safe Citizen: the game answered {result.status} ({result.message})")
            self._note = tr(f"safe_citizen.action_{result.status}"
                            if result.status in ACTION_TEXTS else "safe_citizen.action_failed")
        self._show()

    def _on_action_done(self, step: str, result) -> None:
        self._sending = None
        if result.ok:
            self.escape.pressed(step, time.monotonic())
            self._note = tr("safe_citizen.tablet_sent")
        else:
            logger.info(f"Safe Citizen: the game answered {result.status} ({result.message})")
            self._note = tr(f"safe_citizen.action_{result.status}"
                            if result.status in ACTION_TEXTS else "safe_citizen.action_failed")
        self._show()

    # -- the voice -------------------------------------------------------------

    def _spoken(self, alert: str, ended_at: float) -> None:
        if alert == INTERDICTION:
            repeat = AppSettings.get_safe_citizen_alert_repeat(INTERDICTION)
            self._interdiction_due = ended_at + repeat if repeat else None
        else:
            self.watch.spoken(alert, ended_at)

    def _speak_interdiction(self, now: float) -> None:
        """"Interdiction. Act now." until the steps are done."""
        view = self.escape.view(now)
        speaking = (view.active and view.current is not None
                    and AppSettings.get_safe_citizen_alert_on(INTERDICTION))
        if not speaking:
            self._interdiction_due = None
            return
        if (self._interdiction_due is not None and now >= self._interdiction_due
                and not self.player.busy(INTERDICTION)):
            self._interdiction_due = None
            self.player.say(INTERDICTION, "interdiction", first=True)

    # -- what shows --------------------------------------------------------------

    def set_tablet_view(self, view) -> None:
        self._tablet = view
        if view is not None:
            view.set_safe_citizen(self)

    def _tick(self) -> None:
        now = time.monotonic()
        if self.escape.active:
            self.escape.take(self._snapshot.ship if self._snapshot is not None else None, now)
        self._speak_interdiction(now)
        self._show()
        self._sync_watch()

    def _step_keys(self) -> dict:
        if not self._keys:
            from src.utils.sc_keybinds import step_keys
            try:
                self._keys = step_keys(self._channel_dir())
            except OSError:
                self._keys = {}
        return self._keys

    def _helmet_keys(self) -> tuple:
        """The helmet key in words and whether it is the game's default."""
        if self._helmet_key is None:
            from src.utils.sc_keybinds import DEFAULT_HELMET_KEY, helmet_key
            try:
                self._helmet_key = helmet_key(self._channel_dir())
            except OSError:
                self._helmet_key = (DEFAULT_HELMET_KEY, True)
        return self._helmet_key

    def helmet_need(self) -> Optional[str]:
        """Why the helmet reminder is up now (an ``sc.HELMET_*``), or None."""
        if not self.on or self._snapshot is None:
            return None
        return sc.helmet_need(self._snapshot.player, self.watch.settings)

    def _helmet_level(self) -> int:
        return int(round(self.watch.settings.level(sc.OXYGEN) * 100))

    def _show(self) -> None:
        now = time.monotonic()
        view = self.escape.view(now)
        if view.active and not self._timer.isActive():
            self._timer.start()
        elif not view.active and self._timer.isActive() and self._interdiction_due is None:
            self._timer.stop()
        self._show_alert(view)
        if self._tablet is not None and self._tablet.running:
            self._tablet.publish()
        status = self._status_now(view)
        if status != self._status:
            self._status = status
            self.status_changed.emit(status)

    def _status_now(self, view) -> str:
        from src.gui import safe_citizen_tab as tab
        if not self.on:
            return tab.STATUS_OFF
        if view.active:
            return tab.STATUS_ACTIVE
        return tab.STATUS_ON if self._live else tab.STATUS_NO_TELEMETRY

    def _show_alert(self, view) -> None:
        helmet = self.helmet_need()
        if self._alert is None:
            if not view.active and helmet is None:
                return
            from src.gui.safe_citizen_alert import SafeCitizenAlert
            self._alert = SafeCitizenAlert()
        self._alert.set_colors(self._colors())
        self._alert.advisor_s = self.escape_advisor_s()
        self._alert.set_keys(self._step_keys() if view.active else {},
                             self.switch(AppSettings.SAFE_CITIZEN_SCREEN_KEYS))
        self._alert.set_helmet(helmet, self._helmet_keys()[0] if helmet else "",
                               self._helmet_level())
        self._alert.show_view(view, self._screen())

    @staticmethod
    def escape_advisor_s() -> int:
        return AppSettings.get_safe_citizen_advisor_seconds()

    def tablet_meta(self) -> Optional[dict]:
        """The tablets' pop-up, or None while there is none."""
        view = self.escape.view(time.monotonic())
        if not self.switch(AppSettings.SAFE_CITIZEN_TABLET_STEPS):
            return None
        if not view.active:
            return self._tablet_helmet()
        keys = self._step_keys()
        steps = []
        for step in sc.STEPS:
            state = ("done" if step in view.done else "now" if step == view.current else "next")
            steps.append({"id": step, "label": tr(f"safe_citizen.step_{step}"), "state": state,
                          "button": step in sc.STEP_ACTIONS,
                          "tip": tr("safe_citizen.tablet_done" if state == "done"
                                    else "safe_citizen.tablet_waiting" if state == "next"
                                    else "safe_citizen.tablet_tap" if step in sc.STEP_ACTIONS
                                    else "safe_citizen.tablet_press_key",
                                    key=keys.get(step, ("", False))[0])})
        meta = {"title": tr("safe_citizen.alert_title"), "steps": steps,
                "message": tr(f"safe_citizen.tablet_step_{view.current}",
                              key=keys.get(sc.STEP_NOISE, ("", False))[0])
                if view.current else tr("safe_citizen.hint_done"),
                "note": self._note, "sending": bool(self._sending), "test": view.test,
                "tab": SAFE_TAB}
        if self.escape.to_evade():
            meta["evade"] = {"path": EVADE_PATH, "label": tr("safe_citizen.evade_button"),
                             "tip": tr("safe_citizen.evade_tip", seconds=int(sc.EVADE_GAP_S),
                                       key=keys.get(sc.STEP_NOISE, ("", False))[0])}
        if view.advisor_left is not None:
            meta["advisor"] = {"title": tr("safe_citizen.advisor_title"),
                               "lines": [tr(f"safe_citizen.advisor_{n}") for n in range(1, 5)],
                               "left": view.advisor_left, "total": self.escape_advisor_s(),
                               "closes": tr("safe_citizen.advisor_closes",
                                            seconds=view.advisor_left)}
        return meta

    def _tablet_helmet(self) -> Optional[dict]:
        """The tablets' helmet reminder: the key shown, never pressed (the
        game has no helmet action to send)."""
        need = self.helmet_need()
        if need is None:
            return None
        from src.gui.safe_citizen_alert import helmet_closes
        return {"tab": SAFE_TAB, "helmet": {
            "title": tr(f"safe_citizen.helmet_title_{need}"),
            "message": tr("safe_citizen.helmet_put_on"),
            "key": self._helmet_keys()[0], "label": tr("safe_citizen.helmet_action"),
            "closes": helmet_closes(need, self._helmet_level())}}

    def shut_down(self) -> None:
        self._timer.stop()
        self.warning_watch.shut_down()
        self.ocr.shut_down()
        self.player.stop()
        if self._alert is not None:
            self._alert.hide()
            self._alert.deleteLater()
            self._alert = None


# The game's answers that have their own words on the tablet.
ACTION_TEXTS = ("unknown_action", "map_inactive", "rate_limited", "hold_not_allowed",
                "filtered", "no_game", "refused")
SAFE_TAB = "safe_citizen"
# The tablets' Evade Interdiction button (Citizen's Watch branch).
EVADE_PATH = "evade"
